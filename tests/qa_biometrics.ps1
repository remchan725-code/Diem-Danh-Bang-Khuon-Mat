$ErrorActionPreference="Stop"
$env:FACEID_QA_PASSWORD=[guid]::NewGuid().ToString()
$pg=docker run -v ((Resolve-Path FaceID-Database).Path+':/schema:ro') -d --rm -e "POSTGRES_PASSWORD=$env:FACEID_QA_PASSWORD" -p 127.0.0.1::5432 --tmpfs /var/lib/postgresql/data pgvector/pgvector:pg16
if($pg -notmatch '^[a-f0-9]{64}$'){throw 'Container unavailable'}
try {
 $env:FACEID_QA_PORT=(docker port $pg 5432).Split(':')[-1]
 for($i=0;$i -lt 40;$i++){docker exec $pg pg_isready -h 127.0.0.1 -U postgres | Out-Null;if($LASTEXITCODE -eq 0){break}; Start-Sleep -Milliseconds 400}
 docker exec $pg psql -U postgres -c 'create extension vector;'
 docker exec $pg createdb -U postgres faceid_privacy_qa
 @'
CREATE ROLE anon; CREATE ROLE authenticated;
CREATE SCHEMA auth;
CREATE TABLE auth.users(id uuid primary key,email text,email_confirmed_at timestamptz,deleted_at timestamptz,banned_until timestamptz);
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT NULL::uuid $$;
SET client_min_messages TO warning;
\i /schema/schema_postgres.sql
\i /schema/migration_admin_from_8.psql
\i /schema/face_submit.sql
'@ |docker exec -i $pg psql -XqAt -v ON_ERROR_STOP=1 -U postgres faceid_privacy_qa
 if($LASTEXITCODE -ne 0){throw 'Setup failed'}
 $env:FACEID_MIGRATION_FIXTURE='disposable'
 .venv/Scripts/python.exe -m unittest discover -s tests -p test_biometric_privacy.py
 if($LASTEXITCODE -ne 0){throw 'Test failed'}
 .venv/Scripts/python.exe -m unittest discover -s tests -p test_teacher_auth.py
 if($LASTEXITCODE -ne 0){throw 'Attendance test failed'}
}finally{
 docker stop $pg | Out-Null
 $env:FACEID_QA_PORT=$null
 $env:FACEID_QA_PASSWORD=$null
 $env:FACEID_MIGRATION_FIXTURE=$null
}
