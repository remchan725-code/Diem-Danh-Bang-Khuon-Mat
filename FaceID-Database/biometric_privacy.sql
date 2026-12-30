-- Apply inside one transaction AFTER rekey verification. Requires face_submit.sql.
-- Legacy columns must be empty. Even an old app cannot reintroduce cleartext.
ALTER TABLE public.sinhvien ADD CONSTRAINT face_no_raw CHECK (vector_tho IS NULL);
ALTER TABLE public.yeucaudangkykhuonmat
  ADD CONSTRAINT face_no_raw_pending CHECK (vector_tho_tam IS NULL),
  ADD CONSTRAINT face_preview_sealed CHECK (
    CASE WHEN trang_thai='cho_duyet' THEN
      vector_khuon_mat_tam IS NOT NULL AND anh_xem_truoc_base64 IS NOT NULL
      AND anh_xem_truoc_base64 ~ '^v1:[A-Za-z0-9+/]{40,}={0,2}$'
    ELSE vector_khuon_mat_tam IS NULL AND anh_xem_truoc_base64 IS NULL END);
COMMENT ON COLUMN public.yeucaudangkykhuonmat.anh_xem_truoc_base64 IS
  'v1: base64(nonce || AES-GCM ciphertext and tag). Server-only until review or expiry.';
REVOKE SELECT(anh_xem_truoc_base64) ON public.yeucaudangkykhuonmat FROM PUBLIC,anon,authenticated;
CREATE OR REPLACE VIEW public.v_yeu_cau_khuon_mat_an_toan WITH (security_invoker=true) AS
 SELECT id,sinh_vien_id,vector_version,so_anh,confidence_trung_binh,
        NULL::text AS anh_xem_truoc_base64,ghi_chu_sinh_vien,trang_thai,
        nguoi_duyet,ly_do_duyet,tao_luc,duyet_luc,public.yeu_cau_co_vector(id) AS co_vector_tam
 FROM public.yeucaudangkykhuonmat;

DROP FUNCTION public.face_submission_create(integer,text,integer,real[],numeric,text,text);
CREATE OR REPLACE FUNCTION public.face_submission_create(
    p_student integer, p_note text, p_count integer,
    p_score numeric, p_preview text, p_cipher text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
AS $$
DECLARE
    secret text := current_setting('request.headers',true)::jsonb->>'x-face-submit';
    replacing boolean;
    request_id integer;
BEGIN
    IF secret IS NULL OR NOT EXISTS (SELECT FROM face_private.gateway
        WHERE digest=sha256(convert_to(secret,'UTF8'))) THEN
        RAISE insufficient_privilege;
    END IF;
    SELECT s.vector_tho IS NOT NULL OR s.vector_khuon_mat IS NOT NULL INTO replacing
    FROM public.sinhvien s JOIN public.nguoidunghethong u USING(user_id)
    WHERE s.id=p_student AND u.user_id=auth.uid() AND u.is_active AND u.vai_tro='sinh_vien'
    FOR SHARE OF s,u;
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    IF p_count IS NULL OR p_count NOT BETWEEN 1 AND 5 OR p_score IS NULL
        OR p_score NOT BETWEEN 0.9 AND 1
        OR coalesce(p_preview,'') !~ '^v1:[A-Za-z0-9+/]{40,}={0,2}$'
        OR length(p_preview)>200000 OR coalesce(length(p_cipher),0) <> 5656
        OR p_cipher !~ '^[0-9a-f]+$'
        OR length(p_note)>500 OR (replacing AND length(btrim(coalesce(p_note,'')))<5)
    THEN RAISE invalid_parameter_value; END IF;
    INSERT INTO public.yeucaudangkykhuonmat
        (sinh_vien_id,vector_khuon_mat_tam,vector_version,so_anh,
         confidence_trung_binh,anh_xem_truoc_base64,ghi_chu_sinh_vien,trang_thai)
    VALUES (p_student,decode(p_cipher,'hex'),'insightface_buffalo_l_v1',
        p_count,p_score,p_preview,nullif(btrim(p_note),''),'cho_duyet')
    RETURNING id INTO request_id;
    RETURN jsonb_build_object('id',request_id,'trang_thai','cho_duyet');
END;
$$;
REVOKE ALL ON FUNCTION public.face_submission_profile(),
    public.face_submission_create(integer,text,integer,numeric,text,text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.face_submission_profile(),
    public.face_submission_create(integer,text,integer,numeric,text,text) TO authenticated;
CREATE OR REPLACE FUNCTION rpc_duyet_yeu_cau_khuon_mat(
    p_yeu_cau_id INT,
    p_quyet_dinh TEXT,
    p_ly_do TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
    v_req YeuCauDangKyKhuonMat%ROWTYPE;
    v_ma_sv TEXT;
    v_is_admin BOOLEAN;
BEGIN
    IF p_quyet_dinh IS NULL OR p_quyet_dinh NOT IN ('da_duyet', 'tu_choi') THEN
        RAISE EXCEPTION 'Quyết định không hợp lệ: % (chỉ nhận da_duyet hoặc tu_choi).', p_quyet_dinh;
    END IF;

    IF p_quyet_dinh = 'tu_choi' AND (p_ly_do IS NULL OR length(btrim(p_ly_do)) < 5) THEN
        RAISE EXCEPTION 'Bắt buộc nhập lý do từ chối (tối thiểu 5 ký tự) để sinh viên biết cách chụp lại.';
    END IF;

    -- Same lock order as self-revocation.
    PERFORM 1 FROM SinhVien WHERE id=(SELECT sinh_vien_id FROM YeuCauDangKyKhuonMat WHERE id=p_yeu_cau_id) FOR UPDATE;
    SELECT * INTO v_req
    FROM YeuCauDangKyKhuonMat
    WHERE id = p_yeu_cau_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Không tìm thấy yêu cầu đăng ký khuôn mặt ID: %', p_yeu_cau_id;
    END IF;

    IF v_req.tao_luc <= now()-interval '14 days' OR v_req.trang_thai <> 'cho_duyet' THEN
        RAISE EXCEPTION 'Yêu cầu #% đã được xử lý trước đó (trạng thái: %).', p_yeu_cau_id, v_req.trang_thai;
    END IF;

    -- Kiểm tra quyền: chỉ dev_admin hoặc giảng viên phụ trách lớp học phần của sinh viên đó
    v_is_admin := is_dev_admin();
    IF (v_is_admin OR giang_vien_phu_trach_sinh_vien(v_req.sinh_vien_id)) IS NOT TRUE THEN
        RAISE EXCEPTION 'Bạn không có quyền duyệt mẫu khuôn mặt của sinh viên này.';
    END IF;

    SELECT ma_sv INTO v_ma_sv FROM SinhVien WHERE id = v_req.sinh_vien_id;

    IF p_quyet_dinh = 'da_duyet' THEN
        IF v_req.vector_khuon_mat_tam IS NULL THEN
            RAISE EXCEPTION 'Yêu cầu #% chưa có dữ liệu vector sinh trắc học hợp lệ từ AI Core.', p_yeu_cau_id;
        END IF;

        -- Chốt vector chính thức sang SinhVien
        UPDATE SinhVien
        SET vector_tho = NULL,
            vector_khuon_mat = v_req.vector_khuon_mat_tam,
            vector_version = v_req.vector_version,
            vector_updated_at = CURRENT_TIMESTAMP
        WHERE id = v_req.sinh_vien_id;
    END IF;

    -- Xóa ngay ảnh đối chiếu tạm và vector tạm để bảo vệ dữ liệu sinh trắc học
    UPDATE YeuCauDangKyKhuonMat
    SET trang_thai = p_quyet_dinh,
        nguoi_duyet = auth.uid(),
        ly_do_duyet = CASE WHEN p_ly_do IS NOT NULL AND btrim(p_ly_do) <> '' THEN btrim(p_ly_do) ELSE NULL END,
        duyet_luc = CURRENT_TIMESTAMP,
        vector_tho_tam = NULL,
        vector_khuon_mat_tam = NULL,
        anh_xem_truoc_base64 = NULL
    WHERE id = p_yeu_cau_id;

    INSERT INTO NhatKyQuanTri (
        nguoi_thuc_hien, hanh_dong, doi_tuong, doi_tuong_id, ly_do, thong_tin_thay_doi
    ) VALUES (
        auth.uid(),
        CASE WHEN p_quyet_dinh = 'da_duyet' THEN 'DUYET_KHUON_MAT_SV' ELSE 'TU_CHOI_KHUON_MAT_SV' END,
        'YeuCauDangKyKhuonMat',
        p_yeu_cau_id::TEXT,
        COALESCE(NULLIF(btrim(p_ly_do), ''), 'Xác nhận đúng danh tính sinh viên và kích hoạt mẫu khuôn mặt'),
        jsonb_build_object(
            'sinh_vien_id', v_req.sinh_vien_id,
            'ma_sv', v_ma_sv,
            'quyet_dinh', p_quyet_dinh,
            'so_anh', v_req.so_anh,
            'confidence_trung_binh', v_req.confidence_trung_binh
        )
    );

    RETURN jsonb_build_object(
        'success', TRUE,
        'quyet_dinh', p_quyet_dinh,
        'sinh_vien_id', v_req.sinh_vien_id
    );
END;
$$;

CREATE FUNCTION public.face_review_data(p_request integer)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
    r public.yeucaudangkykhuonmat%ROWTYPE;
    secret text := current_setting('request.headers',true)::jsonb->>'x-face-submit';
BEGIN
    IF NOT EXISTS (SELECT FROM face_private.gateway WHERE digest=sha256(convert_to(secret,'UTF8')))
    THEN RAISE insufficient_privilege; END IF;
    SELECT * INTO r FROM public.yeucaudangkykhuonmat
      WHERE id=p_request AND trang_thai='cho_duyet' AND tao_luc>now()-interval '14 days'
      FOR SHARE;
    IF NOT FOUND OR (public.is_dev_admin() OR public.giang_vien_phu_trach_sinh_vien(r.sinh_vien_id)) IS NOT TRUE
    THEN RAISE insufficient_privilege; END IF;
    INSERT INTO public.nhatkyquantri(nguoi_thuc_hien,hanh_dong,doi_tuong,doi_tuong_id)
      VALUES(auth.uid(),'XEM_ANH_DOI_CHIEU','YeuCauDangKyKhuonMat',r.id::text);
    RETURN jsonb_build_object('preview',r.anh_xem_truoc_base64,'student',r.sinh_vien_id,
                              'cipher',encode(r.vector_khuon_mat_tam,'hex'));
END $$;

CREATE FUNCTION public.face_revoke_self()
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE sid integer;
BEGIN
    SELECT s.id INTO sid FROM public.sinhvien s JOIN public.nguoidunghethong u USING(user_id)
     WHERE u.user_id=auth.uid() AND u.is_active AND u.vai_tro='sinh_vien' FOR UPDATE OF s;
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
    UPDATE public.yeucaudangkykhuonmat SET trang_thai='tu_choi',ly_do_duyet='Sinh viên đã thu hồi',
        duyet_luc=now(),vector_khuon_mat_tam=NULL,anh_xem_truoc_base64=NULL
      WHERE sinh_vien_id=sid AND trang_thai='cho_duyet';
    IF NOT FOUND AND NOT EXISTS (SELECT FROM public.sinhvien WHERE id=sid AND vector_khuon_mat IS NOT NULL)
      THEN RETURN false; END IF;
    UPDATE public.sinhvien SET vector_khuon_mat=NULL,vector_version=NULL,vector_updated_at=NULL WHERE id=sid;
    INSERT INTO public.nhatkyquantri(nguoi_thuc_hien,hanh_dong,doi_tuong,doi_tuong_id)
      VALUES(auth.uid(),'THU_HOI_MAU','SinhVien',sid::text);
    RETURN true;
END $$;
REVOKE ALL ON FUNCTION public.face_review_data(integer),public.face_revoke_self() FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION public.face_review_data(integer),public.face_revoke_self() TO authenticated;

CREATE FUNCTION face_private.expire_requests()
RETURNS integer LANGUAGE plpgsql SET search_path='' AS $$
DECLARE n integer;
BEGIN
    UPDATE public.yeucaudangkykhuonmat SET trang_thai='tu_choi',ly_do_duyet='Hết hạn sau 14 ngày',
        duyet_luc=now(),vector_khuon_mat_tam=NULL,anh_xem_truoc_base64=NULL
      WHERE trang_thai='cho_duyet' AND tao_luc<=now()-interval '14 days';
    GET DIAGNOSTICS n = ROW_COUNT;
    RETURN n;
END $$;
REVOKE ALL ON FUNCTION face_private.expire_requests() FROM PUBLIC,anon,authenticated;
SELECT face_private.expire_requests();
