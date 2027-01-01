-- Requires migration_teacher_sessions.sql. Set db-pre-request to
-- faceid_security.guard in PostgREST (see docs/bao-mat-phien.md).
BEGIN;
CREATE SCHEMA IF NOT EXISTS faceid_security;
REVOKE ALL ON SCHEMA faceid_security FROM PUBLIC;
GRANT USAGE ON SCHEMA faceid_security TO anon, authenticated;
ALTER TABLE public.phiengiangvien ADD COLUMN IF NOT EXISTS concurrent_login boolean NOT NULL DEFAULT false;

-- Private maintenance only. NULL scope is reserved for administrators and the DB owner.
CREATE OR REPLACE FUNCTION faceid_security.reconcile(scope_id uuid)
RETURNS integer LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
DECLARE changed integer;
BEGIN
    WITH missing AS (
        SELECT p.id FROM public.phiengiangvien p
        WHERE p.ended_at IS NULL AND (scope_id IS NULL OR p.user_id=scope_id)
          AND NOT EXISTS (SELECT FROM auth.sessions a WHERE a.id=p.auth_session AND a.user_id=p.user_id)
        ORDER BY p.id FOR UPDATE OF p SKIP LOCKED
    )
    UPDATE public.phiengiangvien p SET ended_at=clock_timestamp(),ended_by=p.id,system_reason='auth_end'
    FROM missing m WHERE p.id=m.id AND p.ended_at IS NULL;
    GET DIAGNOSTICS changed = ROW_COUNT;
    RETURN changed;
END $$;
REVOKE ALL ON FUNCTION faceid_security.reconcile(uuid) FROM PUBLIC, anon, authenticated;

-- AFTER INSERT skips desktop heartbeats which use ON CONFLICT DO NOTHING.
CREATE OR REPLACE FUNCTION faceid_security.mark_concurrent() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.user_id::text,119));
    IF EXISTS (SELECT 1 FROM public.phiengiangvien p JOIN auth.sessions a
        ON a.id=p.auth_session AND a.user_id=p.user_id WHERE p.user_id=NEW.user_id
        AND p.id<>NEW.id AND p.ended_at IS NULL AND p.last_seen>=now()-interval '2 minutes') THEN
        UPDATE public.phiengiangvien SET concurrent_login=true WHERE id=NEW.id;
    END IF;
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION faceid_security.mark_concurrent() FROM PUBLIC;
DROP TRIGGER IF EXISTS mark_concurrent ON public.phiengiangvien;
CREATE TRIGGER mark_concurrent AFTER INSERT ON public.phiengiangvien
FOR EACH ROW EXECUTE FUNCTION faceid_security.mark_concurrent();

CREATE OR REPLACE FUNCTION faceid_security.guard() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
    claims jsonb := nullif(current_setting('request.jwt.claims',true),'')::jsonb;
    sid uuid := (claims->>'session_id')::uuid;
BEGIN
    IF claims->>'role' IS DISTINCT FROM 'authenticated' THEN RETURN; END IF;
    IF sid IS NULL OR auth.uid() IS NULL OR NOT EXISTS (
        SELECT 1 FROM auth.sessions WHERE id=sid AND user_id=auth.uid()
    ) OR EXISTS (
        SELECT 1 FROM public.phiengiangvien WHERE auth_session=sid
        AND (ended_at IS NOT NULL OR user_id<>auth.uid())
    ) THEN
        RAISE SQLSTATE 'PT403' USING MESSAGE='FACEID_SESSION_ENDED';
    END IF;
    PERFORM set_config('faceid.checked_session',sid::text,true);
END $$;
REVOKE ALL ON FUNCTION faceid_security.guard() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION faceid_security.guard() TO anon, authenticated;

CREATE OR REPLACE FUNCTION faceid_security.manage(
    op text, device text, target uuid, term text, kind text, page_no int
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE
    owner_id uuid := auth.uid();
    sid uuid := (current_setting('request.jwt.claims',true)::jsonb->>'session_id')::uuid;
    mine uuid;
    admin boolean;
    affected uuid;
    concurrent boolean;
    summary jsonb;
    retention_days CONSTANT integer := 90;
BEGIN
    IF owner_id IS NULL OR sid IS NULL OR current_setting('faceid.checked_session',true)
        IS DISTINCT FROM sid::text THEN
        RAISE EXCEPTION 'Missing session check' USING ERRCODE='42501';
    END IF;
    SELECT vai_tro='dev_admin' INTO admin FROM public.nguoidunghethong
        WHERE user_id=owner_id AND is_active FOR SHARE;
    IF NOT FOUND THEN RAISE SQLSTATE 'PT403' USING MESSAGE='FACEID_ACCOUNT_DISABLED'; END IF;
    IF op IS NULL OR op NOT IN ('check','list','revoke','logout') OR page_no IS NULL
       OR page_no NOT BETWEEN 0 AND 100000 OR length(term)>100 OR kind IS NULL
       OR kind NOT IN ('sessions','all','login','logout','revoke','alert','auth_end','idle','due') THEN
        RAISE EXCEPTION 'Invalid session request' USING ERRCODE='22023';
    END IF;
    IF kind='due' AND NOT admin THEN
        RAISE SQLSTATE 'PT403' USING MESSAGE='Admin only';
    END IF;
    SELECT id INTO mine FROM public.phiengiangvien WHERE auth_session=sid;
    IF mine IS NULL THEN
        INSERT INTO public.phiengiangvien(user_id,auth_session,platform)
        SELECT owner_id,sid,'Web · ' || CASE WHEN device IN ('Windows','macOS','Linux','iOS','Android')
            THEN device ELSE 'Khác' END
        ON CONFLICT(auth_session) DO NOTHING;
        SELECT id INTO mine FROM public.phiengiangvien WHERE auth_session=sid;
    END IF;
    IF op='logout' THEN target := mine; END IF;
    IF op IN ('logout','revoke') THEN
        IF target IS NULL OR (op='revoke' AND target=mine) THEN
            RAISE SQLSTATE 'PT409' USING MESSAGE='Use local logout';
        END IF;
        PERFORM 1 FROM public.phiengiangvien WHERE id IN (mine,target)
            AND (admin OR user_id=owner_id) ORDER BY id FOR UPDATE;
    END IF;
    UPDATE public.phiengiangvien SET last_seen=now() WHERE id=mine AND user_id=owner_id
        AND ended_at IS NULL AND last_seen < now()-interval '15 seconds';
    PERFORM 1 FROM public.phiengiangvien WHERE id=mine AND user_id=owner_id AND ended_at IS NULL FOR SHARE;
    IF NOT FOUND THEN RAISE SQLSTATE 'PT403' USING MESSAGE='FACEID_SESSION_ENDED'; END IF;
    IF op IN ('logout','revoke') THEN
        UPDATE public.phiengiangvien SET ended_at=clock_timestamp(),ended_by=mine
        WHERE id=target AND (user_id=owner_id OR admin) AND ended_at IS NULL RETURNING id INTO affected;
        IF affected IS NULL THEN RAISE SQLSTATE 'PT404' USING MESSAGE='Session unavailable'; END IF;
        RETURN jsonb_build_object('closed',true);
    END IF;
    PERFORM faceid_security.reconcile(CASE WHEN admin AND op='list' THEN NULL ELSE owner_id END);
    SELECT EXISTS(SELECT 1 FROM public.phiengiangvien WHERE user_id=owner_id AND id<>mine
        AND ended_at IS NULL AND last_seen>=now()-interval '2 minutes') INTO concurrent;
    IF op='check' THEN RETURN jsonb_build_object('concurrent',concurrent); END IF;
    WITH scoped AS (
        SELECT p.*,coalesce(u.ho_ten,'Tài khoản đã gỡ') AS ho_ten,u.email,u.vai_tro,
               p.ended_at<=now()-make_interval(days=>retention_days) AS due,
               a.user_id AS actor_uid, v.ho_ten AS actor_name
        FROM public.phiengiangvien p LEFT JOIN public.nguoidunghethong u ON u.user_id=p.user_id
        LEFT JOIN public.phiengiangvien a ON a.id=p.ended_by
        LEFT JOIN public.nguoidunghethong v ON v.user_id=a.user_id
        WHERE admin OR p.user_id=owner_id
    ), items AS (
        SELECT s.*,e.action,e.at_time FROM scoped s
        CROSS JOIN LATERAL (VALUES
            ('sessions',CASE WHEN s.ended_at IS NULL THEN s.last_seen END),
            ('login',s.started_at),
            (coalesce(s.system_reason,CASE WHEN s.ended_by=s.id THEN 'logout' ELSE 'revoke' END),s.ended_at)
        ) e(action,at_time)
        WHERE e.at_time IS NOT NULL AND (kind=e.action OR (kind='all' AND e.action<>'sessions')
            OR (kind='idle' AND e.action='sessions' AND s.last_seen<=now()-interval '24 hours')
            OR (kind='due' AND s.due AND e.action IN ('logout','revoke','auth_end'))
            OR (kind='alert' AND s.concurrent_login AND e.action='login'))
        AND strpos(lower(concat_ws(' ',s.ho_ten,s.email,s.platform,left(s.id::text,8))),lower(coalesce(term,'')))>0
    ), subset AS (
        SELECT * FROM items ORDER BY at_time DESC,id,action LIMIT 15 OFFSET page_no*15
    )
    SELECT jsonb_build_object(
        'recent',count(*) FILTER (WHERE ended_at IS NULL AND last_seen>=now()-interval '2 minutes'),
        'idle',count(*) FILTER (WHERE ended_at IS NULL AND last_seen<=now()-interval '24 hours'),
        'retention_days',retention_days,
        'due',CASE WHEN admin THEN count(*) FILTER (WHERE due) END,
        'alerts',count(*) FILTER (WHERE concurrent_login AND started_at>=now()-interval '24 hours'),
        'revoked',count(*) FILTER (WHERE ended_at IS NOT NULL AND ended_by<>id AND ended_at>=now()-interval '24 hours'),
        'total',(SELECT count(*) FROM items),
        'rows',coalesce((SELECT jsonb_agg(jsonb_build_object(
            'id',id,'name',ho_ten,'email',email,'role',vai_tro,'platform',platform,
            'action',action,'at',at_time,'current',id=mine,'alert',concurrent_login,
            'recent',last_seen>=now()-interval '2 minutes',
            'idle',last_seen<=now()-interval '24 hours',
            'actor',CASE WHEN action='revoke' THEN CASE WHEN actor_uid=owner_id THEN 'Bạn'
                WHEN admin THEN actor_name ELSE 'Quản trị viên' END END
        ) ORDER BY at_time DESC,id,action) FROM subset),'[]'::jsonb)
    ) INTO summary FROM scoped;
    RETURN summary;
END $$;
REVOKE ALL ON FUNCTION faceid_security.manage(text,text,uuid,text,text,int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION faceid_security.manage(text,text,uuid,text,text,int) TO authenticated;

CREATE OR REPLACE FUNCTION public.rpc_bao_mat(op text DEFAULT 'check', device text DEFAULT '',
    target uuid DEFAULT NULL, term text DEFAULT '', kind text DEFAULT 'sessions', page_no int DEFAULT 0)
RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path='' AS $$
    SELECT faceid_security.manage(op,device,target,term,kind,page_no)
$$;
REVOKE ALL ON FUNCTION public.rpc_bao_mat(text,text,uuid,text,text,int) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION public.rpc_bao_mat(text,text,uuid,text,text,int) TO authenticated;
NOTIFY pgrst, 'reload schema';
COMMIT;
