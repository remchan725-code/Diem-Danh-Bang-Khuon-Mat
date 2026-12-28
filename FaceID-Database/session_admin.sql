-- Apply in one transaction after class_admin.sql. Retain rpc_doi_ca_hoc's role checks.
CREATE SCHEMA IF NOT EXISTS faceid_private;
REVOKE ALL ON SCHEMA faceid_private FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA faceid_private TO authenticated;
REVOKE INSERT, UPDATE, DELETE ON public.cahoc FROM PUBLIC, anon, authenticated;
CREATE INDEX IF NOT EXISTS idx_cahoc_ngay ON public.cahoc(ngay);

CREATE OR REPLACE FUNCTION faceid_private.guard_schedule()
RETURNS trigger LANGUAGE plpgsql SET search_path='' AS $$
DECLARE
    current_vn timestamp;
    conflict text;
BEGIN
    -- Serialize schedule and assignment checks, including concurrent inserts in different classes.
    PERFORM pg_advisory_xact_lock(692401, 1);
    current_vn := clock_timestamp() AT TIME ZONE 'Asia/Ho_Chi_Minh';
    IF TG_TABLE_NAME = 'phanconggiangvien' THEN
        IF EXISTS (
            SELECT FROM public.cahoc a JOIN public.cahoc b ON b.ngay=a.ngay AND b.lop_id<>a.lop_id
            JOIN public.phanconggiangvien p ON p.lop_id=b.lop_id
            WHERE a.lop_id=NEW.lop_id AND p.giang_vien_id=NEW.giang_vien_id AND p.id<>NEW.id
              AND a.ngay+coalesce(a.gio_ket_thuc,time '24:00')>current_vn
              AND b.ngay+coalesce(b.gio_ket_thuc,time '24:00')>current_vn
              AND a.gio_bat_dau<coalesce(b.gio_ket_thuc,time '24:00')
              AND b.gio_bat_dau<coalesce(a.gio_ket_thuc,time '24:00')
        ) THEN RAISE EXCEPTION 'teacher_overlap' USING ERRCODE='23P01'; END IF;
        RETURN NEW;
    END IF;

    IF TG_OP <> 'INSERT' THEN
        IF OLD.ngay + OLD.gio_bat_dau <= current_vn THEN
            RAISE EXCEPTION 'started_session' USING ERRCODE='P4001';
        END IF;
        IF EXISTS (SELECT FROM public.dotdiemdanh WHERE ca_hoc_id=OLD.id)
           OR EXISTS (SELECT FROM public.lichsudiemdanh WHERE ca_hoc_id=OLD.id)
           OR EXISTS (SELECT FROM public.nhatkyxacthuc WHERE ca_hoc_id=OLD.id) THEN
            RAISE EXCEPTION 'attendance_exists' USING ERRCODE='P4002';
        END IF;
        IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    END IF;
    IF NOT isfinite(NEW.ngay) OR NEW.gio_ket_thuc IS NULL OR NEW.gio_bat_dau>=NEW.gio_ket_thuc THEN
        RAISE EXCEPTION 'invalid_session' USING ERRCODE='22023';
    END IF;
    IF NEW.ngay + NEW.gio_bat_dau <= current_vn THEN
        RAISE EXCEPTION 'past_session' USING ERRCODE='P4001';
    END IF;
    SELECT min(CASE
        WHEN c.lop_id=NEW.lop_id THEN 'class_overlap'
        WHEN c.hinh_thuc='tai_lop' AND NEW.hinh_thuc='tai_lop'
          AND lower(btrim(c.phong_hoc))=nullif(lower(btrim(NEW.phong_hoc)),'') THEN 'room_overlap'
        WHEN EXISTS (SELECT FROM public.phanconggiangvien a
                     JOIN public.phanconggiangvien b USING(giang_vien_id)
                     WHERE a.lop_id=c.lop_id AND b.lop_id=NEW.lop_id) THEN 'teacher_overlap'
    END) INTO conflict
    FROM public.cahoc c WHERE c.ngay=NEW.ngay AND c.id<>NEW.id
      AND c.gio_bat_dau<NEW.gio_ket_thuc
      AND NEW.gio_bat_dau<coalesce(c.gio_ket_thuc,time '24:00');
    IF conflict IS NOT NULL THEN
        RAISE EXCEPTION '%', conflict USING ERRCODE='23P01';
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS check_session_schedule ON public.cahoc;
CREATE TRIGGER check_session_schedule BEFORE INSERT OR UPDATE OR DELETE ON public.cahoc
FOR EACH ROW EXECUTE FUNCTION faceid_private.guard_schedule();
DROP TRIGGER IF EXISTS check_teacher_schedule ON public.phanconggiangvien;
CREATE TRIGGER check_teacher_schedule BEFORE INSERT OR UPDATE OF giang_vien_id,lop_id
ON public.phanconggiangvien FOR EACH ROW EXECUTE FUNCTION faceid_private.guard_schedule();

CREATE OR REPLACE FUNCTION faceid_private.manage_session(
    action text, session_id int, class_id int, day_of_class date,
    starts time, ends time, room text, delivery text, kind text, reason text
) RETURNS int LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
    actor uuid := auth.uid();
    item public.cahoc;
BEGIN
    PERFORM 1 FROM public.nguoidunghethong
    WHERE user_id=actor AND is_active AND vai_tro='dev_admin' FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Admin required' USING ERRCODE='42501'; END IF;
    IF action='THEM_CA_HOC' AND class_id IS NOT NULL AND day_of_class IS NOT NULL
       AND starts IS NOT NULL AND ends IS NOT NULL AND delivery IN ('tai_lop','truc_tuyen')
       AND kind IN ('lich_goc','hoc_bu') THEN
        INSERT INTO public.cahoc(lop_id,ngay,gio_bat_dau,gio_ket_thuc,phong_hoc,hinh_thuc,loai_ca)
        VALUES(class_id,day_of_class,starts,ends,nullif(btrim(room),''),delivery,kind)
        RETURNING * INTO item;
    ELSIF action='XOA_CA_HOC' AND reason ~ '[^[:space:]]' THEN
        DELETE FROM public.cahoc WHERE id=session_id RETURNING * INTO item;
        IF NOT FOUND THEN RAISE EXCEPTION 'Missing session' USING ERRCODE='P0002'; END IF;
    ELSE
        RAISE EXCEPTION 'Invalid session request' USING ERRCODE='22023';
    END IF;
    INSERT INTO public.nhatkyquantri(nguoi_thuc_hien,hanh_dong,doi_tuong,doi_tuong_id,ly_do,thong_tin_thay_doi)
    VALUES(actor,action,'CaHoc',item.id::text,nullif(btrim(reason),''),to_jsonb(item));
    RETURN item.id;
END $$;

CREATE OR REPLACE FUNCTION public.rpc_quan_ly_ca_hoc(
    p_action text, p_ca_hoc_id int DEFAULT NULL, p_lop_id int DEFAULT NULL, p_ngay date DEFAULT NULL,
    p_gio_bat_dau time DEFAULT NULL, p_gio_ket_thuc time DEFAULT NULL, p_phong_hoc text DEFAULT NULL,
    p_hinh_thuc text DEFAULT 'tai_lop', p_loai_ca text DEFAULT 'lich_goc', p_ly_do text DEFAULT NULL
) RETURNS int LANGUAGE sql SECURITY INVOKER SET search_path='' AS $$
    SELECT faceid_private.manage_session($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
$$;
REVOKE ALL ON FUNCTION faceid_private.guard_schedule(), faceid_private.manage_session,
    public.rpc_quan_ly_ca_hoc FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION faceid_private.manage_session, public.rpc_quan_ly_ca_hoc TO authenticated;
