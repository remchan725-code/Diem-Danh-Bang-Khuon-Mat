-- Install after account_admin.sql and teacher_admin.sql in one transaction.
CREATE OR REPLACE FUNCTION faceid_private.link_auth_email(
    p_email text, p_student_id int, p_ho_ten text, p_expected_id uuid
) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
    target uuid;
BEGIN
    PERFORM 1 FROM public.nguoidunghethong
    WHERE user_id=auth.uid() AND vai_tro='dev_admin' AND is_active FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Admin required' USING ERRCODE='42501';
    END IF;
    IF (p_student_id IS NULL) = (p_ho_ten IS NULL) THEN
        RAISE EXCEPTION 'Choose one role' USING ERRCODE='22023';
    END IF;
    BEGIN
        SELECT id INTO STRICT target FROM auth.users
        WHERE lower(email)=lower(btrim(p_email)) AND btrim(email)<>''
          AND email_confirmed_at IS NOT NULL AND deleted_at IS NULL
          AND (banned_until IS NULL OR banned_until<=now()) FOR SHARE;
    EXCEPTION WHEN no_data_found OR too_many_rows THEN
        RAISE EXCEPTION 'Check verified email' USING ERRCODE='PT422';
    END;
    IF p_expected_id IS NOT NULL AND p_expected_id<>target THEN
        RAISE EXCEPTION 'Account mismatch' USING ERRCODE='PT422';
    END IF;
    IF p_student_id IS NOT NULL THEN
        RETURN faceid_private.manage_account('LIEN_KET_SV',target,p_student_id,p_email,NULL);
    END IF;
    RETURN public.rpc_quan_ly_giang_vien('THEM_GV',target,p_ho_ten,NULL);
END $$;

CREATE OR REPLACE FUNCTION public.rpc_lien_ket_email(
    p_email text, p_student_id int DEFAULT NULL, p_ho_ten text DEFAULT NULL,
    p_expected_id uuid DEFAULT NULL
) RETURNS boolean LANGUAGE sql SECURITY INVOKER SET search_path='' AS $$
    SELECT faceid_private.link_auth_email(p_email,p_student_id,p_ho_ten,p_expected_id);
$$;
REVOKE ALL ON FUNCTION faceid_private.link_auth_email(text,int,text,uuid),
    public.rpc_lien_ket_email(text,int,text,uuid) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION faceid_private.link_auth_email(text,int,text,uuid),
    public.rpc_lien_ket_email(text,int,text,uuid) TO authenticated;

