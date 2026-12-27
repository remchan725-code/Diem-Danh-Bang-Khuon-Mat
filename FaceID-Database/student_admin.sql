-- Apply after migration_admin_from_8.psql.
CREATE OR REPLACE FUNCTION public.rpc_quan_ly_sinh_vien(
    p_action text, p_id integer DEFAULT NULL, p_ma_sv text DEFAULT NULL,
    p_ho_ten text DEFAULT NULL, p_lop_id integer DEFAULT NULL, p_khoa text DEFAULT NULL
) RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
AS $$
DECLARE
    actor uuid := auth.uid();
    old_row public.sinhvien%ROWTYPE;
    target_id int;
    target_type text := 'SinhVien';
BEGIN
    PERFORM 1 FROM public.nguoidunghethong
    WHERE user_id=actor AND is_active AND vai_tro='dev_admin' FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Admin required' USING ERRCODE='42501';
    END IF;
    p_ma_sv := btrim(p_ma_sv);
    p_ho_ten := btrim(p_ho_ten);
    p_khoa := nullif(btrim(p_khoa),'');
    IF p_action IS NULL OR p_action NOT IN ('THEM_LOP','THEM_SV','SUA_SV','XOA_SV') THEN
        RAISE EXCEPTION 'Invalid action' USING ERRCODE='22023';
    END IF;
    IF p_action IN ('SUA_SV','XOA_SV') THEN
        SELECT * INTO STRICT old_row FROM public.sinhvien WHERE id=p_id FOR UPDATE;
        target_id := old_row.id;
        IF old_row.ma_sv IS DISTINCT FROM p_ma_sv THEN
            RAISE EXCEPTION 'Student code mismatch' USING ERRCODE='22023';
        END IF;
    END IF;
    IF p_action='XOA_SV' THEN
        IF old_row.user_id IS NOT NULL OR old_row.vector_tho IS NOT NULL OR old_row.vector_khuon_mat IS NOT NULL
           OR EXISTS (SELECT FROM public.yeucaudangkykhuonmat WHERE sinh_vien_id=p_id)
           OR EXISTS (SELECT FROM public.lophoc_sinhvien WHERE sinh_vien_id=p_id AND lop_id<>old_row.lop_id) THEN
            RAISE EXCEPTION 'Linked student' USING ERRCODE='23503';
        END IF;
        -- Other references (attendance, queue and verification logs) are protected by FKs.
        DELETE FROM public.sinhvien WHERE id=p_id;
    ELSIF p_action='THEM_LOP' THEN
        IF coalesce(p_ho_ten,'') !~ '[^[:space:]]' OR length(p_ho_ten)>25 THEN
            RAISE EXCEPTION 'Invalid class' USING ERRCODE='22023';
        END IF;
        PERFORM pg_advisory_xact_lock(hashtext(lower(p_ho_ten)));
        IF EXISTS (SELECT FROM public.lophoc WHERE lower(ten_lop)=lower(p_ho_ten)) THEN
            RAISE EXCEPTION 'Duplicate class' USING ERRCODE='23505';
        END IF;
        INSERT INTO public.lophoc(ten_lop) VALUES(p_ho_ten) RETURNING id INTO target_id;
        target_type := 'LopHoc';
    ELSE
        IF coalesce(p_ma_sv,'') !~ '^[^[:space:]]{1,50}$' OR coalesce(p_ho_ten,'') !~ '[^[:space:]]'
           OR length(p_ho_ten)>150 OR length(p_khoa)>50 OR p_lop_id IS NULL THEN
            RAISE EXCEPTION 'Invalid student' USING ERRCODE='22023';
        END IF;
        IF p_action='THEM_SV' THEN
            INSERT INTO public.sinhvien(ma_sv,ho_ten,lop_id,khoa)
            VALUES(p_ma_sv,p_ho_ten,p_lop_id,p_khoa) RETURNING id INTO target_id;
        ELSE
            UPDATE public.sinhvien SET ho_ten=p_ho_ten,lop_id=p_lop_id,khoa=p_khoa WHERE id=p_id;
        END IF;
    END IF;
    INSERT INTO public.nhatkyquantri(nguoi_thuc_hien,hanh_dong,doi_tuong,doi_tuong_id,thong_tin_thay_doi)
    VALUES(actor,p_action,target_type,target_id::text,jsonb_build_object('lop_truoc',old_row.lop_id,'lop_sau',p_lop_id));
    RETURN target_id;
END $$;
REVOKE ALL ON FUNCTION public.rpc_quan_ly_sinh_vien(text,int,text,text,int,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.rpc_quan_ly_sinh_vien(text,int,text,text,int,text) TO authenticated;
REVOKE DELETE ON public.sinhvien FROM authenticated;
