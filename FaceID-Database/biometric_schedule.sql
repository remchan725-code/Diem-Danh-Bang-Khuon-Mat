-- Requires pg_cron on the target database. Run as the maintenance role.
SELECT cron.schedule('faceid-expire-14-days','*/5 * * * *',
    'SELECT face_private.expire_requests()');
