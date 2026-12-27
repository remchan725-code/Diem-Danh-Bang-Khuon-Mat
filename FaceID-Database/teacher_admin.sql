CREATE OR REPLACE FUNCTION public.rpc_quan_ly_giang_vien(
    p_action text, p_user_id uuid, p_ho_ten text DEFAULT NULL, p_lop_id int DEFAULT NULL
) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
AS $$
DECLARE
    actor uuid := auth.uid();
    teacher public.nguoidunghethong%ROWTYPE;
    verified_email text;
BEGIN
    PERFORM 1 FROM public.nguoidunghethong
    WHERE user_id=actor AND vai_tro='dev_admin' AND is_active FOR SHARE;
    IF NOT FOUND OR actor=p_user_id THEN
        RAISE EXCEPTION 'Admin required' USING ERRCODE='42501';
    END IF;
    p_ho_ten := btrim(p_ho_ten);
    IF p_action IN ('THEM_GV','SUA_GV') AND
        (coalesce(p_ho_ten,'') !~ '[^[:space:]]' OR length(p_ho_ten)>150) THEN
        RAISE EXCEPTION 'Invalid name' USING ERRCODE='22023';
    END IF;
    IF p_action='THEM_GV' THEN
        SELECT email INTO verified_email FROM auth.users
        WHERE id=p_user_id AND email_confirmed_at IS NOT NULL AND btrim(email)<>''
          AND deleted_at IS NULL AND (banned_until IS NULL OR banned_until<=now());
        IF NOT FOUND OR EXISTS (SELECT FROM public.sinhvien WHERE user_id=p_user_id) THEN
            RAISE EXCEPTION 'Invalid account' USING ERRCODE='P0002';
        END IF;
        INSERT INTO public.nguoidunghethong(user_id,email,ho_ten,vai_tro)
        VALUES(p_user_id,verified_email,p_ho_ten,'giang_vien');
    ELSE
        SELECT * INTO STRICT teacher FROM public.nguoidunghethong
        WHERE user_id=p_user_id AND vai_tro='giang_vien' FOR UPDATE;
        CASE p_action
        WHEN 'SUA_GV' THEN
            IF teacher.ho_ten=p_ho_ten THEN RETURN false; END IF;
            UPDATE public.nguoidunghethong SET ho_ten=p_ho_ten,updated_at=now() WHERE user_id=p_user_id;
        WHEN 'KHOA_GV','MO_GV' THEN
            IF teacher.is_active=(p_action='MO_GV') THEN RETURN false; END IF;
            UPDATE public.nguoidunghethong SET is_active=(p_action='MO_GV'),updated_at=now() WHERE user_id=p_user_id;
        WHEN 'PHAN_CONG' THEN
            IF NOT teacher.is_active OR p_lop_id IS NULL THEN
                RAISE EXCEPTION 'Inactive or missing class' USING ERRCODE='22023';
            END IF;
            INSERT INTO public.phanconggiangvien(giang_vien_id,lop_id,nguoi_phan_cong)
            VALUES(p_user_id,p_lop_id,actor) ON CONFLICT (giang_vien_id,lop_id) DO NOTHING;
            IF NOT FOUND THEN RETURN false; END IF;
        WHEN 'THU_HOI' THEN
            DELETE FROM public.phanconggiangvien WHERE giang_vien_id=p_user_id AND lop_id=p_lop_id;
            IF NOT FOUND THEN RETURN false; END IF;
        ELSE RAISE EXCEPTION 'Invalid action' USING ERRCODE='22023';
        END CASE;
    END IF;
    INSERT INTO public.nhatkyquantri(nguoi_thuc_hien,hanh_dong,doi_tuong,doi_tuong_id,thong_tin_thay_doi)
    VALUES(actor,p_action,'GiangVien',p_user_id::text,
      CASE WHEN p_action IN ('PHAN_CONG','THU_HOI') THEN jsonb_build_object('lop_id',p_lop_id)
      ELSE jsonb_build_object('active_before',teacher.is_active) END);
    RETURN true;
END $$;
REVOKE ALL ON FUNCTION public.rpc_quan_ly_giang_vien(text,uuid,text,int) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.rpc_quan_ly_giang_vien(text,uuid,text,int) TO authenticated;
REVOKE INSERT, UPDATE, DELETE ON public.nguoidunghethong,public.phanconggiangvien FROM authenticated;
