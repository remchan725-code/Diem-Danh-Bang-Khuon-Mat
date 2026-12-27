-- Run after student_admin.sql and teacher_admin.sql.
CREATE OR REPLACE FUNCTION public.rpc_danh_sach_lop()
RETURNS TABLE(id int,ten_lop text,so_sv bigint,so_ca bigint,giang_vien text[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=''
AS $$
    SELECT l.id,l.ten_lop::text,
      (SELECT count(*) FROM public.lophoc_sinhvien m WHERE m.lop_id=l.id),
      (SELECT count(*) FROM public.cahoc c WHERE c.lop_id=l.id),
      ARRAY(SELECT u.ho_ten FROM public.phanconggiangvien p
            JOIN public.nguoidunghethong u ON u.user_id=p.giang_vien_id
            WHERE p.lop_id=l.id AND u.is_active AND u.vai_tro='giang_vien'
            ORDER BY u.ho_ten,u.user_id)
    FROM public.lophoc l
    WHERE public.is_dev_admin() OR public.giang_vien_co_lop(l.id)
    ORDER BY l.id
$$;

CREATE OR REPLACE FUNCTION public.rpc_quan_ly_lop(
    p_action text, p_lop_id int, p_ten_lop text DEFAULT NULL, p_sinh_vien_id int DEFAULT NULL
) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=''
AS $$
DECLARE
    actor uuid := auth.uid();
    old_name text;
    primary_id int;
    details jsonb;
BEGIN
    PERFORM 1 FROM public.nguoidunghethong
    WHERE user_id=actor AND vai_tro='dev_admin' AND is_active FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Admin required' USING ERRCODE='42501';
    END IF;
    IF p_action IN ('GHI_DANH','HUY_GHI_DANH') THEN
        SELECT lop_id INTO STRICT primary_id FROM public.sinhvien WHERE id=p_sinh_vien_id FOR UPDATE;
        IF p_action='GHI_DANH' THEN
            INSERT INTO public.lophoc_sinhvien(lop_id,sinh_vien_id)
            VALUES(p_lop_id,p_sinh_vien_id) ON CONFLICT (lop_id,sinh_vien_id) DO NOTHING;
        ELSE
            IF primary_id=p_lop_id THEN
                RAISE EXCEPTION 'Cannot remove primary class' USING ERRCODE='22023';
            END IF;
            DELETE FROM public.lophoc_sinhvien WHERE lop_id=p_lop_id AND sinh_vien_id=p_sinh_vien_id;
        END IF;
        IF NOT FOUND THEN RETURN false; END IF;
        details := jsonb_build_object('sinh_vien_id',p_sinh_vien_id);
    ELSIF p_action IN ('SUA_LOP','XOA_LOP') THEN
        SELECT ten_lop INTO STRICT old_name FROM public.lophoc WHERE id=p_lop_id FOR UPDATE;
        IF p_action='SUA_LOP' THEN
            p_ten_lop := btrim(p_ten_lop);
            IF coalesce(p_ten_lop,'') !~ '[^[:space:]]' OR length(p_ten_lop)>25 THEN
                RAISE EXCEPTION 'Invalid class name' USING ERRCODE='22023';
            END IF;
            IF old_name=p_ten_lop THEN RETURN false; END IF;
            PERFORM pg_advisory_xact_lock(hashtext(lower(p_ten_lop)));
            IF EXISTS(SELECT FROM public.lophoc WHERE id<>p_lop_id AND lower(ten_lop)=lower(p_ten_lop)) THEN
                RAISE EXCEPTION 'Duplicate class name' USING ERRCODE='23505';
            END IF;
            UPDATE public.lophoc SET ten_lop=p_ten_lop WHERE id=p_lop_id;
        ELSE
            -- Foreign keys protect students, enrolments, sessions and assignments.
            DELETE FROM public.lophoc WHERE id=p_lop_id;
            p_ten_lop := NULL;
        END IF;
        details := jsonb_build_object('truoc',old_name,'sau',p_ten_lop);
    ELSE
        RAISE EXCEPTION 'Invalid action' USING ERRCODE='22023';
    END IF;
    INSERT INTO public.nhatkyquantri(nguoi_thuc_hien,hanh_dong,doi_tuong,doi_tuong_id,thong_tin_thay_doi)
    VALUES(actor,p_action,'LopHoc',p_lop_id::text,details);
    RETURN true;
END $$;
REVOKE ALL ON FUNCTION public.rpc_danh_sach_lop(),public.rpc_quan_ly_lop(text,int,text,int) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.rpc_danh_sach_lop(),public.rpc_quan_ly_lop(text,int,text,int) TO authenticated;
REVOKE INSERT,UPDATE,DELETE ON public.lophoc,public.lophoc_sinhvien FROM authenticated;
