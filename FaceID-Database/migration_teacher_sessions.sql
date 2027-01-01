-- Apply after schema_postgres.sql using the backend database owner.
-- Retain closed sessions: deleting one can allow a refreshed token to reopen it.
CREATE TABLE IF NOT EXISTS PhienGiangVien (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL,
    auth_session uuid NOT NULL UNIQUE,
    platform text NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    last_seen timestamptz NOT NULL DEFAULT now(),
    ended_at timestamptz,
    ended_by uuid REFERENCES PhienGiangVien(id),
    CHECK ((ended_at IS NULL) = (ended_by IS NULL))
);
CREATE INDEX IF NOT EXISTS phien_gv_recent ON PhienGiangVien(user_id, last_seen DESC);
ALTER TABLE PhienGiangVien ADD COLUMN IF NOT EXISTS system_reason text
    CHECK (system_reason IS NULL OR (system_reason='auth_end'
           AND ended_at IS NOT NULL AND ended_by=id));
CREATE INDEX IF NOT EXISTS phien_open_seen ON PhienGiangVien(last_seen) WHERE ended_at IS NULL;
ALTER TABLE PhienGiangVien ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON PhienGiangVien FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON PhienGiangVien FROM anon;
    END IF;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON PhienGiangVien FROM authenticated;
    END IF;
END $$;
