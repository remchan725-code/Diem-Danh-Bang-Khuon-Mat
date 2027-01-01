-- Install after audit_scope.sql. Keep raw NhatKyXacThuc SELECT restricted to administrators.
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.nhatkyxacthuc FROM PUBLIC, anon, authenticated;
CREATE INDEX IF NOT EXISTS idx_nhatkyxacthuc_time_id ON public.nhatkyxacthuc(thoi_gian DESC, id DESC);

CREATE OR REPLACE FUNCTION faceid_private.auth_log_report(
    p_class int DEFAULT NULL,
    p_session int DEFAULT NULL,
    p_result text DEFAULT '',
    p_reason text DEFAULT '',
    p_from date DEFAULT NULL,
    p_to date DEFAULT NULL,
    p_query text DEFAULT '',
    p_page int DEFAULT 1,
    p_export boolean DEFAULT false
) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    role_name text;
    res_filter text := btrim(coalesce(p_result, ''));
    reason_filter text := btrim(coalesce(p_reason, ''));
    needle text := lower(btrim(coalesce(p_query, '')));
    page_size constant integer := 20;
    result jsonb;
BEGIN
    SELECT vai_tro INTO role_name
    FROM public.nguoidunghethong
    WHERE user_id = auth.uid() AND is_active;
    IF role_name IS NULL OR role_name NOT IN ('dev_admin', 'giang_vien') THEN
        RAISE EXCEPTION 'Access denied' USING ERRCODE = '42501';
    END IF;

    IF p_page IS NULL OR p_page < 1 OR length(needle) > 200
       OR length(reason_filter) > 64
       OR (res_filter <> '' AND res_filter NOT IN ('chap_nhan', 'tu_choi', 'khong_xac_dinh'))
       OR (p_from IS NOT NULL AND p_to IS NOT NULL AND p_from > p_to) THEN
        RAISE EXCEPTION 'Invalid filters' USING ERRCODE = '22023';
    END IF;

    WITH allowed_classes AS MATERIALIZED (
        SELECT l.id, l.ten_lop
        FROM public.lophoc l
        WHERE role_name = 'dev_admin'
           OR EXISTS (
               SELECT 1 FROM public.phanconggiangvien p
               WHERE p.lop_id = l.id AND p.giang_vien_id = auth.uid()
           )
    ), visible AS MATERIALIZED (
        SELECT n.id, n.thoi_gian, n.ca_hoc_id, c.lop_id, ac.ten_lop,
               c.ngay, c.gio_bat_dau, c.gio_ket_thuc,
               n.sinh_vien_id, s.ma_sv, s.ho_ten,
               n.ket_qua, n.ly_do_tu_choi, n.diem_khuon_mat, n.diem_song,
               n.model_version, n.device_id, n.request_id,
               (n.thoi_gian AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS ngay_vn
        FROM public.nhatkyxacthuc n
        JOIN public.cahoc c ON c.id = n.ca_hoc_id
        JOIN allowed_classes ac ON ac.id = c.lop_id
        LEFT JOIN public.sinhvien s ON s.id = n.sinh_vien_id
    ), matches AS MATERIALIZED (
        SELECT * FROM visible
        WHERE (p_class IS NULL OR lop_id = p_class)
          AND (p_session IS NULL OR ca_hoc_id = p_session)
          AND (res_filter = '' OR ket_qua = res_filter)
          AND (reason_filter = '' OR ly_do_tu_choi = reason_filter)
          AND (p_from IS NULL OR ngay_vn >= p_from)
          AND (p_to IS NULL OR ngay_vn <= p_to)
          AND (
              needle = ''
              OR strpos(lower(coalesce(ma_sv, '')), needle) > 0
              OR strpos(lower(coalesce(ho_ten, '')), needle) > 0
              OR strpos(lower(coalesce(device_id, '')), needle) > 0
              OR strpos(lower(request_id::text), needle) > 0
              OR strpos(lower(coalesce(ly_do_tu_choi, '')), needle) > 0
          )
    ), items AS (
        SELECT id, thoi_gian, ca_hoc_id, lop_id, ten_lop, ngay, gio_bat_dau, gio_ket_thuc,
               sinh_vien_id, ma_sv, ho_ten, ket_qua, ly_do_tu_choi, diem_khuon_mat, diem_song,
               model_version, device_id, request_id
        FROM matches
        ORDER BY thoi_gian DESC, id DESC
        LIMIT CASE WHEN p_export THEN NULL ELSE page_size END
        OFFSET CASE WHEN p_export THEN 0 ELSE (p_page::bigint - 1) * page_size END
    )
    SELECT jsonb_build_object(
        'total', (SELECT count(*) FROM matches),
        'size', page_size,
        'summary', jsonb_build_object(
            'total', (SELECT count(*) FROM matches),
            'chap_nhan', (SELECT count(*) FROM matches WHERE ket_qua = 'chap_nhan'),
            'tu_choi', (SELECT count(*) FROM matches WHERE ket_qua = 'tu_choi'),
            'khong_xac_dinh', (SELECT count(*) FROM matches WHERE ket_qua = 'khong_xac_dinh'),
            'pad_blocked', (SELECT count(*) FROM matches WHERE ly_do_tu_choi = 'khong_dat_pad')
        ),
        'classes', coalesce((
            SELECT jsonb_agg(jsonb_build_object('id', ac.id, 'name', ac.ten_lop) ORDER BY ac.ten_lop, ac.id)
            FROM allowed_classes ac
        ), '[]'::jsonb),
        'sessions', coalesce((
            SELECT jsonb_agg(
                jsonb_build_object(
                    'id', s.ca_hoc_id, 'lop_id', s.lop_id, 'ten_lop', s.ten_lop,
                    'ngay', s.ngay, 'gio_bat_dau', s.gio_bat_dau, 'gio_ket_thuc', s.gio_ket_thuc
                ) ORDER BY s.ngay DESC, s.gio_bat_dau DESC, s.ca_hoc_id DESC
            )
            FROM (
                SELECT DISTINCT ca_hoc_id, lop_id, ten_lop, ngay, gio_bat_dau, gio_ket_thuc
                FROM visible
                WHERE p_class IS NULL OR lop_id = p_class
            ) s
        ), '[]'::jsonb),
        'reasons', coalesce((
            SELECT jsonb_agg(r.ly_do_tu_choi ORDER BY r.ly_do_tu_choi)
            FROM (SELECT DISTINCT ly_do_tu_choi FROM visible WHERE ly_do_tu_choi IS NOT NULL) r
        ), '[]'::jsonb),
        'rows', coalesce((
            SELECT jsonb_agg(to_jsonb(i) ORDER BY i.thoi_gian DESC, i.id DESC)
            FROM items i
        ), '[]'::jsonb)
    ) INTO result;
    RETURN result;
END $$;

CREATE OR REPLACE FUNCTION public.rpc_nhat_ky_xac_thuc(
    p_class int DEFAULT NULL,
    p_session int DEFAULT NULL,
    p_result text DEFAULT '',
    p_reason text DEFAULT '',
    p_from date DEFAULT NULL,
    p_to date DEFAULT NULL,
    p_query text DEFAULT '',
    p_page int DEFAULT 1,
    p_export boolean DEFAULT false
) RETURNS jsonb LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
    SELECT faceid_private.auth_log_report(
        p_class, p_session, p_result, p_reason, p_from, p_to, p_query, p_page, p_export
    );
$$;

REVOKE ALL ON FUNCTION
    public.rpc_nhat_ky_xac_thuc(int, int, text, text, date, date, text, int, boolean),
    faceid_private.auth_log_report(int, int, text, text, date, date, text, int, boolean)
FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION
    public.rpc_nhat_ky_xac_thuc(int, int, text, text, date, date, text, int, boolean),
    faceid_private.auth_log_report(int, int, text, text, date, date, text, int, boolean)
TO authenticated;
