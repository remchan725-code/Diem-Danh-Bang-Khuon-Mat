-- Install after admin_audit.sql. Keep raw table SELECT restricted to administrators.
CREATE INDEX IF NOT EXISTS idx_audit_parent ON public.nhatkyquantri(doi_tuong_id)
 WHERE doi_tuong='NhatKyQuanTri';

-- Resolve only known teaching events. Never infer a past class from current student membership.
CREATE OR REPLACE VIEW faceid_private.audit_scope AS
WITH origins AS (
 SELECT n.*, CASE WHEN n.doi_tuong='NhatKyQuanTri' THEN parent.id ELSE n.id END AS root_id
 FROM public.nhatkyquantri n
 LEFT JOIN public.nhatkyquantri parent ON n.doi_tuong='NhatKyQuanTri' AND parent.id::text=n.doi_tuong_id
), scoped AS (
 SELECT n.*,r.hanh_dong AS original_action,
 CASE
  WHEN r.doi_tuong='LopHoc' AND r.hanh_dong IN ('THEM_LOP','SUA_LOP','XOA_LOP','GHI_DANH','HUY_GHI_DANH') THEN r.doi_tuong_id
  WHEN r.doi_tuong='CaHoc' AND r.hanh_dong IN ('THEM_CA_HOC','XOA_CA_HOC') THEN r.thong_tin_thay_doi->>'lop_id'
  WHEN r.doi_tuong='CaHoc' AND r.hanh_dong='DOI_CA_HOC' THEN c.lop_id::text
  WHEN r.doi_tuong='LichSuDiemDanh' AND r.hanh_dong='DIEU_CHINH_DIEM_DANH' THEN c.lop_id::text
 END AS class_key
 FROM origins n JOIN public.nhatkyquantri r ON r.id=n.root_id
 LEFT JOIN public.lichsudiemdanh h ON r.doi_tuong='LichSuDiemDanh' AND h.id::text=r.doi_tuong_id
 LEFT JOIN public.cahoc c ON c.id::text=CASE WHEN r.doi_tuong='CaHoc' THEN r.doi_tuong_id ELSE h.ca_hoc_id::text END
)
SELECT s.*,l.id AS lop_id,l.ten_lop,me.vai_tro='dev_admin' AS admin,
       s.nguoi_thuc_hien=me.user_id AS mine,
       s.id=s.root_id AND (me.vai_tro='dev_admin' OR p.lop_id IS NOT NULL) AS can_note,
       s.id=s.root_id AND (me.vai_tro='dev_admin' OR (p.lop_id IS NOT NULL AND s.nguoi_thuc_hien=me.user_id AND
          CASE s.hanh_dong WHEN 'DOI_CA_HOC' THEN config.cho_phep_doi_ca
            WHEN 'DIEU_CHINH_DIEM_DANH' THEN config.cho_phep_chinh_sua_diem_danh ELSE false END)) AS can_correct,
       p.lop_id IS NOT NULL AS assigned
FROM scoped s
JOIN public.nguoidunghethong me ON me.user_id=auth.uid() AND me.is_active
LEFT JOIN public.lophoc l ON l.id::text=s.class_key
LEFT JOIN public.phanconggiangvien p ON p.lop_id=l.id AND p.giang_vien_id=me.user_id
LEFT JOIN public.cauhinhquyengiangvien config ON config.id=1
WHERE me.vai_tro='dev_admin' OR (me.vai_tro='giang_vien' AND
 (p.lop_id IS NOT NULL OR (s.nguoi_thuc_hien=me.user_id AND
   (s.original_action IN ('DOI_CA_HOC','DIEU_CHINH_DIEM_DANH') OR (s.id<>s.root_id AND s.class_key IS NOT NULL)))));
REVOKE ALL ON faceid_private.audit_scope FROM PUBLIC,anon,authenticated;

CREATE OR REPLACE FUNCTION faceid_private.audit_report(
 p_action text,p_query text,p_page int,p_mine boolean,p_class int,p_export boolean
) RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path='' AS $$
DECLARE
 result jsonb;
 needle text:=lower(btrim(coalesce(p_query,'')));
BEGIN
 IF NOT EXISTS(SELECT FROM public.nguoidunghethong WHERE user_id=auth.uid() AND is_active
               AND vai_tro IN ('dev_admin','giang_vien')) THEN
  RAISE EXCEPTION 'Access denied' USING ERRCODE='42501';
 END IF;
 IF p_page IS NULL OR p_page<1 OR length(needle)>200 THEN
  RAISE EXCEPTION 'Invalid filters' USING ERRCODE='22023';
 END IF;
 WITH visible AS MATERIALIZED (
  SELECT a.id,a.thoi_gian,a.hanh_dong,a.doi_tuong,a.doi_tuong_id,a.ly_do,a.thong_tin_thay_doi,
         a.root_id,a.lop_id,a.ten_lop,a.can_note,a.can_correct,a.mine,a.assigned,
         CASE WHEN a.admin OR a.mine THEN a.nguoi_thuc_hien END AS nguoi_thuc_hien,
         CASE WHEN a.admin OR a.mine THEN u.email END AS email,u.ho_ten
  FROM faceid_private.audit_scope a LEFT JOIN public.nguoidunghethong u ON u.user_id=a.nguoi_thuc_hien
  WHERE (NOT p_export OR a.admin OR a.assigned)
 ), matches AS (
  SELECT * FROM visible WHERE (NOT p_mine OR mine) AND (p_class IS NULL OR lop_id=p_class)
   AND (coalesce(p_action,'')='' OR hanh_dong=p_action)
   AND (needle='' OR strpos(lower(email),needle)>0 OR strpos(lower(ly_do),needle)>0)
 ), items AS (
  SELECT * FROM matches ORDER BY thoi_gian DESC,id DESC
  LIMIT CASE WHEN p_export THEN NULL ELSE 20 END OFFSET CASE WHEN p_export THEN 0 ELSE (p_page::bigint-1)*20 END
 )
 SELECT jsonb_build_object('total',(SELECT count(*) FROM matches),'size',20,
  'actions',ARRAY(SELECT DISTINCT hanh_dong FROM visible ORDER BY hanh_dong),
  'classes',ARRAY(SELECT DISTINCT jsonb_build_object('id',lop_id,'name',ten_lop) FROM visible WHERE lop_id IS NOT NULL),
  'rows',coalesce((SELECT jsonb_agg(to_jsonb(i)||jsonb_build_object('notes',
    ARRAY(SELECT jsonb_build_object('id',v.id,'action',v.hanh_dong,'author',v.ho_ten,'time',v.thoi_gian,'text',v.ly_do)
          FROM visible v WHERE v.root_id=i.id AND v.id<>i.id AND NOT p_export ORDER BY v.id))
    ORDER BY i.thoi_gian DESC,i.id DESC) FROM items i),'[]'::jsonb)) INTO result;
 RETURN result;
END $$;

CREATE OR REPLACE FUNCTION faceid_private.append_audit(p_id int,p_action text,p_text text)
RETURNS int LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
 item faceid_private.audit_scope%ROWTYPE;
 new_id int;
BEGIN
 PERFORM 1 FROM public.nguoidunghethong WHERE user_id=auth.uid() AND is_active FOR SHARE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Access denied' USING ERRCODE='42501'; END IF;
 IF p_action IS NULL OR p_action NOT IN ('GIAI_TRINH','DINH_CHINH') OR
    coalesce(p_text,'') !~ '[^[:space:]]' OR length(p_text)>2000 THEN
  RAISE EXCEPTION 'Invalid note' USING ERRCODE='22023';
 END IF;
 PERFORM 1 FROM public.phanconggiangvien WHERE giang_vien_id=auth.uid() FOR SHARE;
 PERFORM 1 FROM public.cauhinhquyengiangvien WHERE id=1 FOR SHARE;
 SELECT * INTO item FROM faceid_private.audit_scope WHERE id=p_id;
 IF NOT FOUND OR item.can_note IS NOT TRUE OR (p_action='DINH_CHINH' AND item.can_correct IS NOT TRUE) THEN
  RAISE EXCEPTION 'Access denied' USING ERRCODE='42501';
 END IF;
 INSERT INTO public.nhatkyquantri(nguoi_thuc_hien,hanh_dong,doi_tuong,doi_tuong_id,ly_do,thong_tin_thay_doi)
 VALUES(auth.uid(),p_action,'NhatKyQuanTri',p_id::text,btrim(p_text),jsonb_build_object('original_action',item.hanh_dong))
 RETURNING id INTO new_id;
 RETURN new_id;
END $$;

CREATE OR REPLACE FUNCTION public.rpc_bao_cao_nhat_ky(p_action text DEFAULT '',p_query text DEFAULT '',
 p_page int DEFAULT 1,p_mine boolean DEFAULT false,p_class int DEFAULT NULL,p_export boolean DEFAULT false)
RETURNS jsonb LANGUAGE sql STABLE SECURITY INVOKER SET search_path='' AS $$
 SELECT faceid_private.audit_report(p_action,p_query,p_page,p_mine,p_class,p_export);
$$;
CREATE OR REPLACE FUNCTION public.rpc_bo_sung_nhat_ky(p_id int,p_action text,p_text text)
RETURNS int LANGUAGE sql SECURITY INVOKER SET search_path='' AS $$
 SELECT faceid_private.append_audit(p_id,p_action,p_text);
$$;
REVOKE ALL ON FUNCTION public.rpc_bao_cao_nhat_ky(text,text,int,boolean,int,boolean),
 public.rpc_bo_sung_nhat_ky(int,text,text),faceid_private.audit_report(text,text,int,boolean,int,boolean),
 faceid_private.append_audit(int,text,text) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION public.rpc_bao_cao_nhat_ky(text,text,int,boolean,int,boolean),
 public.rpc_bo_sung_nhat_ky(int,text,text),faceid_private.audit_report(text,text,int,boolean,int,boolean),
 faceid_private.append_audit(int,text,text) TO authenticated;
