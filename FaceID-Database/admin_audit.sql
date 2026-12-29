-- Run after the administration tables and RLS policies are installed.
REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON public.nhatkyquantri FROM PUBLIC,anon,authenticated;
CREATE INDEX IF NOT EXISTS idx_nhatkyquantri_time_id ON public.nhatkyquantri(thoi_gian DESC,id DESC);

CREATE OR REPLACE FUNCTION public.rpc_nhat_ky_quan_tri(
    p_action text DEFAULT '', p_query text DEFAULT '', p_page int DEFAULT 1
) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path='' AS $$
DECLARE
    needle text := lower(btrim(coalesce(p_query,'')));
    page_size constant integer := 20;
    result jsonb;
BEGIN
    IF public.is_dev_admin() IS NOT TRUE THEN
        RAISE EXCEPTION 'Admin required' USING ERRCODE='42501';
    END IF;
    IF p_page IS NULL OR p_page<1 OR length(needle)>200 THEN
        RAISE EXCEPTION 'Invalid filters' USING ERRCODE='22023';
    END IF;
    WITH matches AS NOT MATERIALIZED (
        SELECT n.id,n.thoi_gian,n.nguoi_thuc_hien,u.email,u.ho_ten,n.hanh_dong,
               n.doi_tuong,n.doi_tuong_id,n.ly_do,n.thong_tin_thay_doi
          FROM public.nhatkyquantri n
          LEFT JOIN public.nguoidunghethong u ON u.user_id=n.nguoi_thuc_hien
         WHERE (coalesce(p_action,'')='' OR n.hanh_dong=p_action)
           AND (needle='' OR strpos(lower(u.email),needle)>0 OR strpos(lower(n.ly_do),needle)>0)
    ), items AS (
        SELECT * FROM matches ORDER BY thoi_gian DESC,id DESC
         LIMIT page_size OFFSET (p_page::bigint-1)*page_size
    )
    SELECT jsonb_build_object(
        'total',(SELECT count(*) FROM matches),'size',page_size,
        'actions',ARRAY(SELECT DISTINCT hanh_dong FROM public.nhatkyquantri ORDER BY hanh_dong),
        'rows',coalesce((SELECT jsonb_agg(i ORDER BY i.thoi_gian DESC,i.id DESC) FROM items i),'[]'::jsonb)
    ) INTO result;
    RETURN result;
END $$;
REVOKE ALL ON FUNCTION public.rpc_nhat_ky_quan_tri(text,text,int) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION public.rpc_nhat_ky_quan_tri(text,text,int) TO authenticated;
