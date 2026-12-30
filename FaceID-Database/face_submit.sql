-- Only the digest of the random server credential is stored here.
CREATE SCHEMA IF NOT EXISTS face_private;
REVOKE ALL ON SCHEMA face_private FROM PUBLIC, anon, authenticated;
CREATE TABLE IF NOT EXISTS face_private.gateway (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    digest bytea NOT NULL CHECK (octet_length(digest)=32)
);
REVOKE ALL ON face_private.gateway FROM PUBLIC, anon, authenticated;
ALTER TABLE face_private.gateway ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.face_submission_profile()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = ''
AS $$
    SELECT jsonb_build_object(
        'id',s.id,
        'replacing',s.vector_tho IS NOT NULL OR s.vector_khuon_mat IS NOT NULL,
        'pending',EXISTS(SELECT FROM public.yeucaudangkykhuonmat y
                         WHERE y.sinh_vien_id=s.id AND y.trang_thai='cho_duyet'))
    FROM public.sinhvien s JOIN public.nguoidunghethong u USING(user_id)
    WHERE u.user_id=auth.uid() AND u.is_active AND u.vai_tro='sinh_vien'
$$;

CREATE OR REPLACE FUNCTION public.face_submission_create(
    p_student integer, p_note text, p_count integer, p_vector real[],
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
        OR p_score NOT BETWEEN 0.9 AND 1 OR cardinality(p_vector) IS DISTINCT FROM 512
        OR coalesce(p_preview,'') NOT LIKE 'data:image/jpeg;base64,%'
        OR length(p_preview)>200000 OR coalesce(length(p_cipher),0) NOT BETWEEN 100 AND 10000
        OR p_cipher !~ '^[0-9a-f]+$'
        OR length(p_note)>500 OR (replacing AND length(btrim(coalesce(p_note,'')))<5)
    THEN RAISE invalid_parameter_value; END IF;
    INSERT INTO public.yeucaudangkykhuonmat
        (sinh_vien_id,vector_tho_tam,vector_khuon_mat_tam,vector_version,so_anh,
         confidence_trung_binh,anh_xem_truoc_base64,ghi_chu_sinh_vien,trang_thai)
    VALUES (p_student,p_vector::public.vector,decode(p_cipher,'hex'),'insightface_buffalo_l_v1',
        p_count,p_score,p_preview,nullif(btrim(p_note),''),'cho_duyet')
    RETURNING id INTO request_id;
    RETURN jsonb_build_object('id',request_id,'trang_thai','cho_duyet');
END;
$$;
REVOKE ALL ON FUNCTION public.face_submission_profile(),
    public.face_submission_create(integer,text,integer,real[],numeric,text,text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.face_submission_profile(),
    public.face_submission_create(integer,text,integer,real[],numeric,text,text) TO authenticated;
