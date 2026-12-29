-- Run after session_admin.sql in a transaction. Keep the definer outside public.
CREATE OR REPLACE FUNCTION faceid_private.manage_account(
    p_action text, p_user_id uuid, p_student_id int, p_email text, p_name text
) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
    actor uuid := auth.uid();
    account public.nguoidunghethong%ROWTYPE;
    student_name text;
    verified_email text;
    changes jsonb;
BEGIN
    PERFORM 1 FROM public.nguoidunghethong
     WHERE user_id=actor AND is_active AND vai_tro='dev_admin' FOR SHARE;
    IF NOT FOUND OR actor=p_user_id THEN
        RAISE EXCEPTION 'Admin required or self change' USING ERRCODE='42501';
    END IF;

    IF p_action='LIEN_KET_SV' THEN
        SELECT email INTO verified_email FROM auth.users
         WHERE id=p_user_id AND email_confirmed_at IS NOT NULL AND deleted_at IS NULL
           AND (banned_until IS NULL OR banned_until<=now())
           AND btrim(email)<>'' AND lower(email)=lower(btrim(p_email)) FOR SHARE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Check verified Auth email and UUID' USING ERRCODE='PT422';
        END IF;
        SELECT ho_ten INTO student_name FROM public.sinhvien
         WHERE id=p_student_id AND user_id IS NULL FOR UPDATE;
        IF NOT FOUND OR EXISTS (SELECT FROM public.sinhvien WHERE user_id=p_user_id) THEN
            RAISE EXCEPTION 'Profile unavailable' USING ERRCODE='23505';
        END IF;
        SELECT * INTO account FROM public.nguoidunghethong WHERE user_id=p_user_id FOR UPDATE;
        IF NOT FOUND THEN
            INSERT INTO public.nguoidunghethong(user_id,email,ho_ten,vai_tro)
            VALUES(p_user_id,verified_email,student_name,'sinh_vien');
        ELSIF account.vai_tro<>'sinh_vien' OR NOT account.is_active
              OR lower(account.email)<>lower(verified_email) THEN
            RAISE EXCEPTION 'Incompatible account' USING ERRCODE='PT409';
        END IF;
        UPDATE public.sinhvien SET user_id=p_user_id WHERE id=p_student_id;
        changes:=jsonb_build_object('sinh_vien_id',p_student_id,'created',account.user_id IS NULL);
    ELSE
        SELECT * INTO STRICT account FROM public.nguoidunghethong WHERE user_id=p_user_id FOR UPDATE;
        CASE p_action
        WHEN 'KHOA_TK','MO_TK' THEN
            IF account.is_active=(p_action='MO_TK') THEN RETURN false; END IF;
            UPDATE public.nguoidunghethong SET is_active=(p_action='MO_TK'),updated_at=now()
             WHERE user_id=p_user_id;
            changes:=jsonb_build_object('active_before',account.is_active,'active_after',p_action='MO_TK');
        WHEN 'SUA_TEN_TK' THEN
            p_name:=btrim(p_name);
            IF coalesce(p_name,'') !~ '[^[:space:]]' OR length(p_name)>150 THEN
                RAISE EXCEPTION 'Invalid name' USING ERRCODE='22023';
            END IF;
            IF account.ho_ten=p_name THEN RETURN false; END IF;
            UPDATE public.nguoidunghethong SET ho_ten=p_name,updated_at=now() WHERE user_id=p_user_id;
            changes:=jsonb_build_object('name_before',account.ho_ten,'name_after',p_name);
        ELSE RAISE EXCEPTION 'Unknown action' USING ERRCODE='22023';
        END CASE;
    END IF;
    INSERT INTO public.nhatkyquantri(nguoi_thuc_hien,hanh_dong,doi_tuong,doi_tuong_id,thong_tin_thay_doi)
    VALUES(actor,p_action,'NguoiDungHeThong',p_user_id::text,changes);
    RETURN true;
END $$;

CREATE OR REPLACE FUNCTION public.rpc_quan_ly_tai_khoan(
    p_action text, p_user_id uuid, p_student_id int DEFAULT NULL,
    p_email text DEFAULT NULL, p_name text DEFAULT NULL
) RETURNS boolean LANGUAGE sql SECURITY INVOKER SET search_path='' AS $$
    SELECT faceid_private.manage_account(p_action,p_user_id,p_student_id,p_email,p_name);
$$;
REVOKE ALL ON FUNCTION faceid_private.manage_account(text,uuid,int,text,text),
    public.rpc_quan_ly_tai_khoan(text,uuid,int,text,text) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION faceid_private.manage_account(text,uuid,int,text,text),
    public.rpc_quan_ly_tai_khoan(text,uuid,int,text,text) TO authenticated;
