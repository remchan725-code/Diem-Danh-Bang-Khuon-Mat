-- One-time provisioning by the migration owner. Abort if this role already exists.
-- No password or direct table access. Use pg_cron background workers for local QA.
BEGIN;
CREATE ROLE faceid_maintenance LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 2;
GRANT USAGE ON SCHEMA faceid_security, cron TO faceid_maintenance;
GRANT EXECUTE ON FUNCTION faceid_security.maintain() TO faceid_maintenance;
COMMIT;
