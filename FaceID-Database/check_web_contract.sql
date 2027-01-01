-- Read-only RPC compatibility check. No calls to application functions.
-- Check the row for the intended build. This does not verify keys or backups.
WITH required(scope, signature, argument_names) AS (VALUES
    ('both','face_submission_profile()',''),
    ('both','rpc_duyet_yeu_cau_khuon_mat(integer,text,text)','p_yeu_cau_id,p_quyet_dinh,p_ly_do'),
    ('both','rpc_quan_ly_tai_khoan(text,uuid,integer,text,text)','p_action,p_user_id,p_student_id,p_email,p_name'),
    ('both','rpc_quan_ly_giang_vien(text,uuid,text,integer)','p_action,p_user_id,p_ho_ten,p_lop_id'),
    ('10','face_submission_create(integer,text,integer,real[],numeric,text,text)','p_student,p_note,p_count,p_vector,p_score,p_preview,p_cipher'),
    ('10.1','face_submission_create(integer,text,integer,numeric,text,text)','p_student,p_note,p_count,p_score,p_preview,p_cipher'),
    ('10.1','face_review_data(integer)','p_request'),
    ('10.1','face_revoke_self()',''),
    ('10.1','rpc_lien_ket_email(text,integer,text,uuid)','p_email,p_student_id,p_ho_ten,p_expected_id'),
    ('10.1','rpc_nhat_ky_xac_thuc(integer,integer,text,text,date,date,text,integer,boolean)','p_class,p_session,p_result,p_reason,p_from,p_to,p_query,p_page,p_export')
), checks AS (
    SELECT version, signature,
        CASE WHEN p.oid IS NULL THEN 'missing'
             WHEN coalesce(array_to_string(p.proargnames,','),'') <> argument_names THEN 'arguments'
             WHEN NOT has_function_privilege('authenticated',p.oid,'EXECUTE') THEN 'no authenticated access'
             WHEN has_function_privilege('anon',p.oid,'EXECUTE') THEN 'anonymous access'
        END AS issue
    FROM (VALUES ('10'),('10.1')) builds(version)
    JOIN required ON scope IN ('both', version)
    LEFT JOIN pg_catalog.pg_proc p ON p.oid=to_regprocedure('public.' || signature)
    UNION ALL
    SELECT '10.1','old face_submission_create',
        CASE WHEN to_regprocedure('public.face_submission_create(integer,text,integer,real[],numeric,text,text)') IS NOT NULL
             THEN 'legacy endpoint present' END
)
SELECT version, bool_and(issue IS NULL) AS rpc_ok,
    coalesce(string_agg(signature || ' - ' || issue, ', ' ORDER BY signature),'') AS problems
FROM checks GROUP BY version ORDER BY version;
