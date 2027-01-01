-- Optional. Install after web_security.sql with pg_cron enabled in this database.
-- Reapplying under the same owner updates the named job.
SELECT cron.schedule('faceid-security-maintenance','*/5 * * * *',
    'SELECT faceid_security.maintain()');
