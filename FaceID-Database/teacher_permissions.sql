-- Apply in one transaction after session_admin.sql (creates faceid_private).
REVOKE INSERT, UPDATE, DELETE ON public.cauhinhquyengiangvien FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION faceid_private.set_teacher_permissions(
    p_move boolean, p_edit boolean, p_version timestamptz
) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
    actor uuid := auth.uid();
    prior public.cauhinhquyengiangvien%ROWTYPE;
    saved public.cauhinhquyengiangvien%ROWTYPE;
BEGIN
    PERFORM 1 FROM public.nguoidunghethong
      WHERE user_id=actor AND is_active AND vai_tro='dev_admin' FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Admin required' USING ERRCODE='42501';
    END IF;
    IF p_move IS NULL OR p_edit IS NULL OR p_version IS NULL THEN
        RAISE EXCEPTION 'Missing settings' USING ERRCODE='22023';
    END IF;
    SELECT * INTO STRICT prior FROM public.cauhinhquyengiangvien WHERE id=1 FOR UPDATE;
    IF prior.updated_at IS DISTINCT FROM p_version THEN
        RAISE EXCEPTION 'Stale settings' USING ERRCODE='PT409';
    END IF;
    IF (prior.cho_phep_doi_ca,prior.cho_phep_chinh_sua_diem_danh)=(p_move,p_edit) THEN
        RETURN false;
    END IF;
    UPDATE public.cauhinhquyengiangvien
       SET cho_phep_doi_ca=p_move, cho_phep_chinh_sua_diem_danh=p_edit,
           updated_by=actor, updated_at=greatest(clock_timestamp(),prior.updated_at+interval '1 microsecond')
     WHERE id=1 RETURNING * INTO saved;
    INSERT INTO public.nhatkyquantri(nguoi_thuc_hien,hanh_dong,doi_tuong,doi_tuong_id,thong_tin_thay_doi)
    VALUES(actor,'CAP_NHAT_QUYEN_GV','CauHinhQuyenGiangVien','1',
           jsonb_build_object('before',to_jsonb(prior),'after',to_jsonb(saved)));
    RETURN true;
END $$;

CREATE OR REPLACE FUNCTION public.rpc_cap_nhat_quyen_giang_vien(
    p_move boolean, p_edit boolean, p_version timestamptz
) RETURNS boolean LANGUAGE sql SECURITY INVOKER SET search_path='' AS $$
    SELECT faceid_private.set_teacher_permissions(p_move,p_edit,p_version);
$$;
REVOKE ALL ON FUNCTION faceid_private.set_teacher_permissions(boolean,boolean,timestamptz),
    public.rpc_cap_nhat_quyen_giang_vien(boolean,boolean,timestamptz) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION faceid_private.set_teacher_permissions(boolean,boolean,timestamptz),
    public.rpc_cap_nhat_quyen_giang_vien(boolean,boolean,timestamptz) TO authenticated;
