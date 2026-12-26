-- Bản tương thích theo snapshot 25/11. Nạp trong giao dịch migration_admin_from_8.psql.
CREATE OR REPLACE FUNCTION public.prevent_role_escalation()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
AS $$
BEGIN
    IF NEW.user_id IS DISTINCT FROM OLD.user_id THEN
        RAISE EXCEPTION 'Không thể đổi UUID tài khoản' USING ERRCODE = '42501';
    END IF;
    IF (NEW.vai_tro, NEW.is_active) IS DISTINCT FROM (OLD.vai_tro, OLD.is_active)
       AND (auth.uid() IS NULL OR auth.uid() = OLD.user_id OR NOT public.is_dev_admin()) THEN
        RAISE EXCEPTION 'Chỉ quản trị viên được đổi quyền tài khoản khác' USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_prevent_role_escalation ON public.nguoidunghethong;
CREATE TRIGGER trg_prevent_role_escalation BEFORE UPDATE ON public.nguoidunghethong
FOR EACH ROW EXECUTE FUNCTION public.prevent_role_escalation();

-- Chỉ đồng bộ từ Auth về hồ sơ hiện hữu. Không tạo trigger trên auth.users.
CREATE OR REPLACE FUNCTION public.sync_auth_user_email()
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
AS $$
BEGIN
    UPDATE public.nguoidunghethong u SET email = a.email, updated_at = CURRENT_TIMESTAMP
    FROM auth.users a
    WHERE a.id = auth.uid() AND u.user_id = a.id AND u.is_active
      AND a.email_confirmed_at IS NOT NULL AND btrim(a.email) <> ''
      AND u.email IS DISTINCT FROM a.email;
    RETURN FOUND;
END $$;

CREATE OR REPLACE FUNCTION public.rpc_doi_ca_hoc(
    p_ca_hoc_id integer, p_ngay_moi date, p_gio_bat_dau_moi time without time zone,
    p_gio_ket_thuc_moi time without time zone, p_ly_do text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
AS $$
DECLARE
    ca public.cahoc%ROWTYPE;
    actor uuid := auth.uid();
    role_name text;
BEGIN
    SELECT vai_tro INTO role_name FROM public.nguoidunghethong
    WHERE user_id = actor AND is_active FOR SHARE;
    IF role_name = 'giang_vien' THEN
        PERFORM 1 FROM public.cauhinhquyengiangvien
        WHERE id = 1 AND cho_phep_doi_ca FOR SHARE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Chưa bật quyền đổi ca' USING ERRCODE = '42501';
        END IF;
        SELECT c.* INTO ca FROM public.cahoc c JOIN public.phanconggiangvien p ON p.lop_id = c.lop_id
        WHERE c.id = p_ca_hoc_id AND p.giang_vien_id = actor FOR UPDATE OF c FOR SHARE OF p;
    ELSIF role_name = 'dev_admin' THEN
        SELECT * INTO ca FROM public.cahoc WHERE id = p_ca_hoc_id FOR UPDATE;
    END IF;
    IF ca.id IS NULL THEN
        RAISE EXCEPTION 'Không có quyền đổi ca này' USING ERRCODE = '42501';
    END IF;
    IF p_ly_do IS NULL OR p_ly_do !~ '[^[:space:]]' OR p_ngay_moi IS NULL
       OR NOT isfinite(p_ngay_moi) OR p_gio_bat_dau_moi IS NULL
       OR p_gio_ket_thuc_moi IS NULL OR p_gio_bat_dau_moi >= p_gio_ket_thuc_moi THEN
        RAISE EXCEPTION 'Ngày, giờ hoặc lý do không hợp lệ' USING ERRCODE = '22023';
    END IF;
    IF EXISTS (SELECT FROM public.dotdiemdanh WHERE ca_hoc_id = ca.id
               AND (trang_thai = 'mo' OR mo_luc IS NOT NULL OR dong_luc IS NOT NULL))
       OR EXISTS (SELECT FROM public.lichsudiemdanh WHERE ca_hoc_id = ca.id) THEN
        RAISE EXCEPTION 'Ca đã điểm danh' USING ERRCODE = '22023';
    END IF;
    IF (ca.ngay, ca.gio_bat_dau, ca.gio_ket_thuc)
       IS NOT DISTINCT FROM (p_ngay_moi, p_gio_bat_dau_moi, p_gio_ket_thuc_moi) THEN
        RETURN jsonb_build_object('id', ca.id, 'changed', false);
    END IF;
    UPDATE public.cahoc SET ngay = p_ngay_moi, gio_bat_dau = p_gio_bat_dau_moi,
        gio_ket_thuc = p_gio_ket_thuc_moi WHERE id = ca.id;
    INSERT INTO public.nhatkyquantri(nguoi_thuc_hien, hanh_dong, doi_tuong, doi_tuong_id,
                                    ly_do, thong_tin_thay_doi)
    VALUES (actor, 'DOI_CA_HOC', 'CaHoc', ca.id::text, btrim(p_ly_do),
            jsonb_build_object('truoc', jsonb_build_array(ca.ngay, ca.gio_bat_dau, ca.gio_ket_thuc),
                               'sau', jsonb_build_array(p_ngay_moi,p_gio_bat_dau_moi,p_gio_ket_thuc_moi)));
    RETURN jsonb_build_object('id', ca.id, 'changed', true);
END $$;

CREATE OR REPLACE FUNCTION public.rpc_dieu_chinh_diem_danh(
    p_diem_danh_id integer, p_trang_thai_moi text, p_ly_do text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
AS $$
DECLARE
    actor uuid := auth.uid();
    role_name text;
    ca_id integer;
    old_status text;
    both_present boolean;
BEGIN
    SELECT vai_tro INTO role_name FROM public.nguoidunghethong
    WHERE user_id = actor AND is_active FOR SHARE;
    IF role_name = 'giang_vien' THEN
        PERFORM 1 FROM public.cauhinhquyengiangvien
        WHERE id = 1 AND cho_phep_chinh_sua_diem_danh FOR SHARE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Chưa bật quyền điều chỉnh điểm danh' USING ERRCODE = '42501';
        END IF;
        SELECT c.id INTO ca_id FROM public.cahoc c
        JOIN public.lichsudiemdanh h ON h.ca_hoc_id = c.id
        JOIN public.phanconggiangvien p ON p.lop_id = c.lop_id
        WHERE h.id = p_diem_danh_id AND p.giang_vien_id = actor FOR SHARE OF c, p;
    ELSIF role_name = 'dev_admin' THEN
        SELECT c.id INTO ca_id FROM public.cahoc c JOIN public.lichsudiemdanh h ON h.ca_hoc_id = c.id
        WHERE h.id = p_diem_danh_id FOR SHARE OF c;
    END IF;
    IF ca_id IS NULL THEN
        RAISE EXCEPTION 'Không có quyền sửa bản ghi này' USING ERRCODE = '42501';
    END IF;
    IF p_ly_do IS NULL OR p_ly_do !~ '[^[:space:]]' OR p_trang_thai_moi IS NULL
       OR p_trang_thai_moi NOT IN ('co_mat','tre','vang') THEN
        RAISE EXCEPTION 'Trạng thái hoặc lý do không hợp lệ' USING ERRCODE = '22023';
    END IF;
    IF (SELECT count(*) FROM public.dotdiemdanh WHERE ca_hoc_id = ca_id
        AND trang_thai = 'dong' AND dong_luc IS NOT NULL) <> 2 THEN
        RAISE EXCEPTION 'Chưa chốt đủ hai lượt' USING ERRCODE = '22023';
    END IF;
    SELECT trang_thai, dau_gio AND cuoi_gio INTO STRICT old_status, both_present FROM public.lichsudiemdanh
    WHERE id = p_diem_danh_id AND ca_hoc_id = ca_id FOR UPDATE;
    IF NOT both_present AND p_trang_thai_moi <> 'vang' THEN
        RAISE EXCEPTION 'Thiếu mốc điểm danh phải tính vắng' USING ERRCODE = '22023';
    END IF;
    IF old_status = p_trang_thai_moi THEN
        RETURN jsonb_build_object('id', p_diem_danh_id, 'changed', false);
    END IF;
    -- Giữ nguyên bằng chứng hai lượt khi sửa kết quả thủ công.
    UPDATE public.lichsudiemdanh SET trang_thai = p_trang_thai_moi, is_synced = false
    WHERE id = p_diem_danh_id;
    INSERT INTO public.nhatkyquantri(nguoi_thuc_hien, hanh_dong, doi_tuong, doi_tuong_id,
                                    ly_do, thong_tin_thay_doi)
    VALUES (actor, 'DIEU_CHINH_DIEM_DANH', 'LichSuDiemDanh', p_diem_danh_id::text, btrim(p_ly_do),
            jsonb_build_object('truoc', old_status, 'sau', p_trang_thai_moi));
    RETURN jsonb_build_object('id', p_diem_danh_id, 'changed', true);
END $$;

REVOKE EXECUTE ON FUNCTION public.prevent_role_escalation(), public.sync_auth_user_email(),
    public.rpc_doi_ca_hoc(int,date,time,time,text), public.rpc_dieu_chinh_diem_danh(int,text,text)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.sync_auth_user_email(), public.rpc_doi_ca_hoc(int,date,time,time,text),
    public.rpc_dieu_chinh_diem_danh(int,text,text) TO authenticated;
