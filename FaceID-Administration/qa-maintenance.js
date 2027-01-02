// Disposable PostgreSQL. Mixed mode uses in-process FastAPI with synthetic sessions.
import {execFileSync,spawn} from 'node:child_process'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
import {resolve} from 'node:path'
import {setTimeout as delay} from 'node:timers/promises'
import assert from 'node:assert/strict'

const docker=(...args)=>execFileSync('docker',args,{encoding:'utf8'}).trim()
const mixed=process.argv.includes('--mixed')
const password=crypto.randomUUID()
const pg=docker('run','--rm','-d',...(mixed?['-p','127.0.0.1::5432','-v','/var/lib/postgresql/data']:['--tmpfs','/var/lib/postgresql/data']),
 '-v',resolve('../FaceID-Database')+':/schema:ro','-e','POSTGRES_HOST_AUTH_METHOD=scram-sha-256',
 '-e','POSTGRES_PASSWORD='+password,'--entrypoint','bash','pgvector/pgvector:pg16','-ec',
 `apt-get update -qq
 apt-get install -y -qq --no-install-recommends postgresql-16-cron
 ${mixed?'':'exec '}docker-entrypoint.sh postgres -c listen_addresses=${mixed?'*':'127.0.0.1'} -c shared_preload_libraries=pg_cron -c cron.database_name=postgres -c cron.use_background_workers=on${mixed?' & wait $! || true; exec sleep infinity':''}`)
const sql=input=>execFileSync('docker',['exec','-i',pg,'psql','-XqAt','-v','ON_ERROR_STOP=1','-U','postgres'],
 {input,encoding:'utf8'}).trim()
async function until(fn,seconds=20){
 for(let i=0;i<seconds;i++){if(fn())return;await delay(1000)}
 throw Error('QA timeout')
}
try{
 await until(()=>docker('exec',pg,'bash','-c','pg_isready -h 127.0.0.1 -U postgres || true').includes('accepting'),120)
 sql(String.raw`CREATE EXTENSION pg_cron;
 CREATE ROLE anon; CREATE ROLE authenticated;
 CREATE SCHEMA auth;
 CREATE TABLE auth.sessions(id uuid PRIMARY KEY,user_id uuid);
 \i /schema/migration_teacher_sessions.sql
 \i /schema/web_security.sql
 \i /schema/security_maintenance_role.sql
 INSERT INTO phiengiangvien(user_id,auth_session,platform) VALUES(gen_random_uuid(),gen_random_uuid(),'QA');
 SET ROLE faceid_maintenance;
 \i /schema/security_schedule.sql
 \i /schema/security_schedule.sql`)
 const job="jobname='faceid-security-maintenance'"
 assert.equal(sql("SELECT username FROM cron.job WHERE "+job),'faceid_maintenance')
 assert.equal(sql("SELECT schedule FROM cron.job WHERE "+job),'*/5 * * * *')
 sql("SELECT cron.alter_job(jobid, schedule := '2 seconds') FROM cron.job WHERE "+job)
 await until(()=>sql("SELECT count(*) FROM cron.job_run_details WHERE status='succeeded'")>=2)
 assert.equal(sql("SELECT count(*) FROM phiengiangvien WHERE system_reason='auth_end'"),'1')
 assert.equal(sql("SELECT report->>'closed' FROM faceid_security.maintenance"),'0')
 if(process.argv.includes('--reliability'))await reliability(job)
 if(mixed)await mixedLoad(job)
 sql("SET ROLE faceid_maintenance; SELECT cron.unschedule('faceid-security-maintenance')")
 assert.equal(sql("SELECT count(*) FROM cron.job WHERE "+job),'0')
 console.log('pg_cron OK: one named job, automatic reconciliation without logins, repeat run, unschedule')
}finally{
 docker('stop','-t','3',pg)
}

async function mixedLoad(job){
 sql("SELECT cron.alter_job(jobid, active := false) FROM cron.job WHERE "+job)
 await delay(3000)
 await until(()=>sql("SELECT count(*) FROM cron.job_run_details WHERE end_time IS NULL")==='0')
 sql(String.raw`\i /schema/schema_postgres.sql`)
 seedHistory()
 const port=docker('port',pg,'5432').split(':').at(-1)
 const python=resolve(process.platform==='win32'?'../.venv/Scripts/python.exe':'../.venv/bin/python')
 const child=spawn(python,['-u','../tests/qa_mixed.py',port],{
  windowsHide:true,stdio:['pipe','pipe','inherit'],env:{...process.env,DB_PASSWORD:password,PYTHONIOENCODING:'utf-8'}})
 const exit=once(child,'exit')
 let restarted=false, paused=false, resumed=false
 try{
  for await(const line of createInterface({input:child.stdout})){
   if(line==='PAUSE'){
    assert.ok(restarted && !paused && !resumed)
    docker('pause',pg)
    paused=true
    child.stdin.write('PAUSED\n')
    continue
   }
   if(line==='RESUME'){
    assert.ok(paused)
    docker('unpause',pg)
    paused=false
    resumed=true
    child.stdin.end('READY\n')
    continue
   }
   if(line!=='RESTART'){console.log(line);continue}
   assert.equal(restarted,false)
   restarted=true
   docker('exec','-u','postgres',pg,'pg_ctl','-D','/var/lib/postgresql/data','restart','-m','immediate','-w','-l','/tmp/restart.log')
   child.stdin.write('READY\n')
  }
  assert.equal((await exit)[0],0)
  assert.ok(restarted && resumed)
 }finally{
  if(child.exitCode===null)child.kill()
  if(paused)docker('unpause',pg)
 }
}

// Keep an independent transaction open until the competing worker has returned.
async function whileLocked(statement,check){
 const child=spawn('docker',['exec','-i',pg,'psql','-XqAt','-v','ON_ERROR_STOP=1','-U','postgres'],
  {windowsHide:true,stdio:['pipe','pipe','inherit']})
 const exit=once(child,'exit')
 const ready=once(child.stdout,'data',{signal:AbortSignal.timeout(10000)})
 try{
  child.stdin.write("BEGIN; "+statement+";\n\\echo locked\n")
  await ready
  assert.equal(sql("SELECT count(*) FROM pg_stat_activity WHERE state='idle in transaction'"),'1')
  check()
 }finally{
  child.stdin.end('COMMIT;\n')
  assert.equal((await exit)[0],0)
 }
}

async function reliability(job){
 const role='SET ROLE faceid_maintenance; SET statement_timeout=15000; '
 const run=()=>sql(role+'SELECT faceid_security.maintain()')
 const snapshot=()=>JSON.parse(sql('SELECT report FROM faceid_security.maintenance'))
 const insert="INSERT INTO phiengiangvien(user_id,auth_session,platform) VALUES(gen_random_uuid(),gen_random_uuid(),'offline')"
 const pause=async active=>{
  sql('SELECT cron.alter_job(jobid, active := '+active+') FROM cron.job WHERE '+job)
  await delay(3000)
  if(!active)await until(()=>sql("SELECT count(*) FROM cron.job_run_details WHERE end_time IS NULL")==='0')
 }
 await pause(false)
 assert.equal(sql(role+`SELECT rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
   OR has_function_privilege('faceid_security.reconcile(uuid)','execute')
   OR has_schema_privilege('faceid_security','create')
   OR EXISTS(SELECT FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
       WHERE n.nspname IN ('auth','public','faceid_security') AND c.relkind='r'
       AND has_table_privilege(c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE'))
   FROM pg_roles WHERE rolname=current_user`),'f')
 sql(role+`DO $$ BEGIN
    BEGIN PERFORM 1 FROM public.phiengiangvien; RAISE EXCEPTION 'unexpected read';
    EXCEPTION WHEN insufficient_privilege THEN NULL; END;
    BEGIN UPDATE public.phiengiangvien SET ended_at=NULL WHERE false; RAISE EXCEPTION 'unexpected write';
    EXCEPTION WHEN insufficient_privilege THEN NULL; END;
 END $$;`)
 console.log('Restricted scheduler: direct reads/writes denied')
 sql(insert)
 const previous=sql('SELECT attempted_at FROM faceid_security.maintenance')
 await delay(3000)
 assert.equal(sql('SELECT attempted_at FROM faceid_security.maintenance'),previous)
 // An enabled schedule can also fail. Simulate a lost grant before restoring it.
 sql('REVOKE EXECUTE ON FUNCTION faceid_security.maintain() FROM faceid_maintenance')
 await pause(true)
 await until(()=>sql("SELECT count(*) FROM cron.job_run_details WHERE status='failed' AND return_message LIKE '%permission denied%'")>0)
 assert.equal(sql('SELECT attempted_at FROM faceid_security.maintenance'),previous)
 assert.equal(sql('SELECT count(*) FROM phiengiangvien WHERE ended_at IS NULL'),'1')
 sql('GRANT EXECUTE ON FUNCTION faceid_security.maintain() TO faceid_maintenance')
 await until(()=>sql("SELECT count(*) FROM phiengiangvien WHERE ended_at IS NULL")==='0')
 await pause(false)
 assert.equal(sql("SELECT count(*) FROM phiengiangvien WHERE system_reason='auth_end'"),'2')
 console.log('Paused schedule, failed run and recovery after permission restored OK')

 const before=sql('SELECT attempted_at FROM faceid_security.maintenance')
 await whileLocked("SET ROLE faceid_maintenance; SELECT faceid_security.maintain()",()=>{
  assert.equal(run(),'busy')
  assert.equal(sql('SELECT attempted_at FROM faceid_security.maintenance'),before)
 })
 sql(insert)
 await whileLocked("SELECT id FROM phiengiangvien WHERE ended_at IS NULL FOR UPDATE",()=>{
  assert.equal(run(),'ok')
  assert.equal(snapshot().pending,1)
  assert.equal(snapshot().closed,0)
 })
 assert.equal(run(),'ok')
 assert.equal(snapshot().pending,0)
 assert.equal(snapshot().closed,1)
 console.log('Overlapping job skipped, locked row retried')
 benchmark(role,snapshot)
}

function seedHistory(){
 // Historical import into this disposable fixture only. Keep the FK and checks enabled.
 sql(`BEGIN;
  ALTER TABLE phiengiangvien DISABLE TRIGGER mark_concurrent;
  INSERT INTO phiengiangvien(id,user_id,auth_session,platform,started_at,last_seen,ended_at,ended_by)
  SELECT md5(i::text)::uuid,md5((i%10000)::text)::uuid,gen_random_uuid(),'load',
    now()-interval '120 days',now()-interval '110 days',
    CASE WHEN i<=150000 THEN now()-interval '100 days' WHEN i<=198000 THEN now()-interval '5 days' END,
    CASE WHEN i=150001 THEN md5('1')::uuid WHEN i<=198000 THEN md5(i::text)::uuid END
  FROM generate_series(1,200000) i;
  INSERT INTO auth.sessions SELECT auth_session,user_id FROM phiengiangvien
  WHERE id=md5('1')::uuid OR (platform='load' AND ended_at IS NULL AND id IN
   (SELECT id FROM phiengiangvien WHERE platform='load' AND ended_at IS NULL ORDER BY id LIMIT 1000));
  COMMIT;
  ALTER TABLE phiengiangvien ENABLE TRIGGER mark_concurrent;
  ANALYZE phiengiangvien; ANALYZE auth.sessions;`)
}

function benchmark(role,snapshot){
 seedHistory()
 const times=[]
 for(let i=0;i<6;i++){
  assert.equal(sql(role+'SELECT faceid_security.maintain()'),'ok')
  assert.deepEqual(snapshot(),{closed:i===0?1000:0,pending:0,due:150000,auth_live:1,referenced:1,held:1})
  times.push(Number(sql('SELECT round(extract(epoch FROM success_at-attempted_at)*1000,2) FROM faceid_security.maintenance')))
 }
 assert.equal(sql("SELECT count(*) FROM phiengiangvien WHERE platform='load'"),'200000')
 assert.equal(sql("SELECT count(*) FROM phiengiangvien WHERE ended_at IS NULL"),'1000')
 console.log('200000 synthetic sessions, 150000 due, 1000 closed once. DB ms:',times,
  'repeat median:',times.slice(1).sort((a,b)=>a-b)[2])
}
