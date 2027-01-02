param([switch]$AttendanceLoad, [switch]$GpuStress, [ValidateRange(0,3600)][int]$SoakSeconds=0,
      [switch]$NetworkSync, [switch]$LongOutage,
      [ValidateRange(1,16)][int]$Rate=4,
      [ValidateSet('mock','cpu','dml','cuda')][string]$AiDevice='mock')
$ErrorActionPreference="Stop"
if($GpuStress -and ($AiDevice -notin @('dml','cuda') -or !$SoakSeconds)){
 throw 'Use -GpuStress with -AiDevice dml or cuda and -SoakSeconds'
}
if($AiDevice -ne 'mock' -and !$SoakSeconds){throw 'Specify -SoakSeconds with -AiDevice'}
$originalPoolSize=$env:FACE_SCAN_POOL_SIZE
$env:FACE_SCAN_POOL_SIZE='0'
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
 # Verify both API generations against the same isolated database.
 $checks = @'
\i /schema/check_web_contract.sql
BEGIN;
\i /schema/biometric_privacy.sql
\i /schema/check_web_contract.sql
ROLLBACK;
'@ | docker exec -i $pg psql -XqAt -v ON_ERROR_STOP=1 -U postgres faceid_privacy_qa
 if($LASTEXITCODE -ne 0){throw 'Web RPC check failed'}
 # Ignore the migration's count of expired requests.
 $checks = @($checks | Where-Object { $_ -match '^10(\.1)?\|' })
 if($checks.Count -ne 4 -or
    $checks[0] -ne '10|t|' -or $checks[1] -notlike '10.1|f|*' -or
    $checks[2] -notlike '10|f|*' -or $checks[3] -ne '10.1|t|'){
    throw "Unexpected web RPC compatibility: $checks"
 }
 Write-Output 'Web RPC compatibility checks passed for 10 and 10.1'
 $env:FACEID_MIGRATION_FIXTURE='disposable'
 .venv/Scripts/python.exe -m unittest discover -s tests -p test_biometric_privacy.py
 if($LASTEXITCODE -ne 0){throw 'Test failed'}
 .venv/Scripts/python.exe -m unittest discover -s tests -p test_teacher_auth.py
 if($LASTEXITCODE -ne 0){throw 'Attendance test failed'}
 if($NetworkSync){
   .venv/Scripts/python.exe tests/qa_network_sync.py
   if($LASTEXITCODE -ne 0){throw 'Network sync test failed'}
 }elseif($LongOutage){
   .venv/Scripts/python.exe tests/qa_network_sync.py NetworkSync.test_long_outage
   if($LASTEXITCODE -ne 0){throw 'Long outage test failed'}
 }
 if($AttendanceLoad -or $SoakSeconds){
   $extraArgs = @()
   if($GpuStress){$extraArgs += @('--gpu-stress','--rate',$Rate)}
   .venv/Scripts/python.exe tests/qa_attendance_load.py --seconds $SoakSeconds --ai-device $AiDevice @extraArgs
   if($LASTEXITCODE -ne 0){throw 'Attendance load test failed'}
 }
}finally{
 $env:FACE_SCAN_POOL_SIZE=$originalPoolSize
 docker stop $pg | Out-Null
 $env:FACEID_QA_PORT=$null
 $env:FACEID_QA_PASSWORD=$null
 $env:FACEID_MIGRATION_FIXTURE=$null
}
