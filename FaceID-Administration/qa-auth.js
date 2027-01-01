import {execFileSync,spawn} from 'node:child_process'
import {createInterface} from 'node:readline'
import {readFileSync} from 'node:fs'
import {randomUUID} from 'node:crypto'
import {setTimeout as delay} from 'node:timers/promises'
import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {unzipSync,strFromU8} from 'fflate'
import {chromium} from '@playwright/test'
import {createServer} from 'vite'

const net = 'faceqa-'+randomUUID()
const secret = randomUUID()+randomUUID()
const password = randomUUID()
const docker = (...args)=>execFileSync('docker',args,{encoding:'utf8'}).trim()
const containers=[]
function start(name,image,env,opts=[]){
 const id=docker('run','-d','--rm','--network',net,'--network-alias',name,
  ...opts,...Object.entries(env).flatMap(([k,v])=>['-e',k+'='+v]),image)
 containers.push(id)
 return id
}
async function ready(check){
 for(let i=0;i<60;i++){
  try{if(await check())return}catch{}
  await delay(500)
 }
 throw Error('QA service unavailable')
}
function endpoint(id,port){
 return 'http://'+docker('port',id,String(port))
}
const synthetic=process.argv.includes('--synthetic')
const securityQA=process.argv.includes('--security')
if(securityQA&&process.argv.some(arg=>['--ai','--preview','--serverless','--faces','--synthetic'].includes(arg)))throw Error('Isolated security test only')
const realAI=process.argv.includes('--ai')||synthetic
const gatewayKey=process.argv.includes('--serverless')?randomUUID():''
const photo=synthetic?Buffer.from('synthetic'):realAI?readFileSync(process.env.FACEID_QA_IMAGE):null
const preview=process.argv.includes('--preview')
if(preview&&(synthetic||!realAI||!process.argv.includes('--faces')))throw Error('Preview requires face AI QA')
let browser,server,stack,closeGateway
docker('network','create',net)
try{
 const pg=start('db','pgvector/pgvector:pg16',{POSTGRES_PASSWORD:password},
 ['-v',resolve('../FaceID-Database')+':/schema:ro',...(realAI||securityQA?['-p','127.0.0.1::5432','--tmpfs','/var/lib/postgresql/data']:[])])
 await ready(()=>docker('exec',pg,'pg_isready','-h','127.0.0.1','-U','postgres').includes('accepting'))
 const sql=input=>execFileSync('docker',['exec','-i',pg,'psql','-XqAt','-v','ON_ERROR_STOP=1','-U','postgres'],{input,encoding:'utf8'}).trim()
 sql(`CREATE ROLE anon;
 CREATE ROLE authenticated;
 CREATE ROLE gateway LOGIN PASSWORD '${password}' NOINHERIT;
 GRANT anon, authenticated TO gateway;
 CREATE SCHEMA auth;
 CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS
 $$ SELECT (current_setting('request.jwt.claims',true)::jsonb->>'sub')::uuid $$;
 GRANT USAGE ON SCHEMA auth TO authenticated;`)
 const auth=start('auth','supabase/gotrue:v2.177.0',{
 GOTRUE_API_HOST:'0.0.0.0',GOTRUE_API_PORT:'9999',API_EXTERNAL_URL:'http://localhost',
 GOTRUE_SITE_URL:'http://localhost',GOTRUE_DB_DRIVER:'postgres',
 GOTRUE_DB_DATABASE_URL:'postgres://postgres:'+password+'@db:5432/postgres?sslmode=disable&search_path=auth',
 GOTRUE_JWT_SECRET:secret,GOTRUE_JWT_AUD:'authenticated',GOTRUE_JWT_DEFAULT_GROUP_NAME:'authenticated',
 GOTRUE_EXTERNAL_EMAIL_ENABLED:'true',GOTRUE_MAILER_AUTOCONFIRM:'true'
 },['-p','127.0.0.1::9999'])
 const authUrl=endpoint(auth,9999)
 await ready(async()=> (await fetch(authUrl+'/health')).ok)
 for(const email of ['teacher@example.com','admin@example.com','second@example.com','student@example.com']){
 const response=await fetch(authUrl+'/signup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email,password})})
 assert.equal(response.status,200)
 }
 sql(String.raw`SET client_min_messages=warning;
 \i /schema/schema_postgres.sql
 DROP TABLE YeuCauDangKyKhuonMat;
 ALTER TABLE SinhVien DROP COLUMN user_id;
 \i /schema/migration_admin_from_8.psql
 \i /schema/migration_teacher_sessions.sql
 \i /schema/web_security.sql
 INSERT INTO nguoidunghethong(user_id,email,ho_ten,vai_tro)
 SELECT id,email,email,CASE WHEN email='teacher@example.com' THEN 'giang_vien' ELSE 'dev_admin' END FROM auth.users WHERE email NOT IN ('second@example.com','student@example.com');
 INSERT INTO lophoc(ten_lop) VALUES ('QA1'),('QA2');
 INSERT INTO sinhvien(ma_sv,ho_ten,lop_id) VALUES ('SV1','An',1),('SV2','Binh',2);
 INSERT INTO phanconggiangvien(giang_vien_id,lop_id) SELECT id,1 FROM auth.users WHERE email='teacher@example.com';
 INSERT INTO cahoc(lop_id,ngay,gio_bat_dau,gio_ket_thuc) SELECT id,current_date+3,'08:00','09:00' FROM lophoc ORDER BY id;
 INSERT INTO dotdiemdanh(ca_hoc_id,loai,trang_thai,dong_luc) VALUES (1,'dau_gio','dong',now()),(1,'cuoi_gio','dong',now());
 INSERT INTO lichsudiemdanh(ca_hoc_id,sinh_vien_id,trang_thai,dau_gio,cuoi_gio) VALUES(1,1,'co_mat',true,true);
 UPDATE cauhinhquyengiangvien SET cho_phep_chinh_sua_diem_danh=true,cho_phep_doi_ca=false;`)
 if(process.argv.includes('--faces'))sql(String.raw`\i /schema/face_submit.sql
 BEGIN;
 \i /schema/biometric_privacy.sql
 COMMIT;
 INSERT INTO face_private.gateway(digest) VALUES(sha256(convert_to('${gatewayKey||randomUUID()}','UTF8')));`)
 const rest=start('rest','postgrest/postgrest:v12.2.12',{
 PGRST_DB_PRE_REQUEST:'faceid_security.guard',
 PGRST_DB_URI:'postgres://gateway:'+password+'@db:5432/postgres',PGRST_DB_SCHEMAS:'public',
 PGRST_DB_ANON_ROLE:'anon',PGRST_JWT_SECRET:secret},['-p','127.0.0.1::3000'])
 const restUrl=endpoint(rest,3000)
 await ready(async()=> (await fetch(restUrl)).ok)
 const proxy=(target)=>({target,rewrite:path=>path.replace(/^\/(auth|rest)\/v1/,'')})
 server=await createServer({envDir:false,define:{
 'import.meta.env.VITE_FACE_API_URL':realAI?'window.qaApi':'window.location.origin',
 'import.meta.env.VITE_SUPABASE_URL':'window.location.origin',
 'import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY':'"local-qa"'
 },server:{host:'127.0.0.1',proxy:{'/auth/v1':proxy(authUrl),'/rest/v1':proxy(restUrl)}}})
 await server.listen()
 const python=resolve(process.platform==='win32'?'../.venv/Scripts/python.exe':'../.venv/bin/python')
 const qa=preview?await import('./qa-preview.js'):null
 const certificate=qa?.qaCertificate(python)
 browser=await chromium.launch({channel:'msedge',args:preview?['--ignore-certificate-errors-spki-list='+certificate.pin]:[]})
 const context=await browser.newContext()
 const page=await context.newPage()
 let securityApi
 if(realAI||securityQA){
  const ports=[authUrl,endpoint(pg,5432),server.resolvedUrls.local[0]].map(url=>new URL(url).port)
  stack=spawn(python,['-u','../tests/face_stack.py',...ports],{
   env:{...process.env,QA_SECURITY:securityQA?'1':'',QA_SYNTHETIC:synthetic?'1':'',QA_FACE_SUBMIT:gatewayKey,DB_PASSWORD:password,PYTHONIOENCODING:'utf-8'},windowsHide:true,stdio:['pipe','pipe','inherit']
  })
  const api=await new Promise((resolve,reject)=>{
   const timer=setTimeout(()=>reject(Error('AI startup timeout')),120000)
   stack.once('error',reject)
   stack.once('exit',()=>{clearTimeout(timer);reject(Error('AI stopped'))})
   createInterface({input:stack.stdout}).on('line',line=>{
    if(/^QA_API=http:\/\/127\.0\.0\.1:\d+$/.test(line)){clearTimeout(timer);resolve(line.slice(7))}
   })
  })
  if(securityQA)securityApi=api+'/api/v1'
  else if(preview){
   closeGateway=await qa.previewTest({page,api,authUrl,restUrl,tls:certificate.tls})
  }else await page.addInitScript(url=>{window.qaApi=url},api)
 }
 page.setDefaultTimeout(6000)
 page.on('response',r=>{if(r.status()>=400)console.log(r.status(),new URL(r.url()).pathname)})
 page.on('pageerror',e=>console.error(e.message))
 async function login(role,credential=password){
 await page.fill('[type=email]',role+'@example.com')
 await page.fill('[type=password]',credential)
 await page.click('.primary')
 await page.waitForSelector('.dashRing')
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
 if(role==='student'){
  assert.equal(await page.locator('.dashChart b').last().textContent(),'0')
  assert.doesNotMatch(await page.innerText('.overview'),/PEER|SV2|Giảng viên hoạt động/)
  assert.match(await page.innerText('.overview'),/Tất cả 1 bản ghi/)
 }
 if(role==='teacher')assert.doesNotMatch(await page.innerText('.overview'),/QA2|SV2|Giảng viên hoạt động/)
 if(role==='admin')assert.match(await page.innerText('.overview'),/Giảng viên hoạt động/)
 await page.click('#book')
 await page.waitForSelector(role==='student'?'#myStats':'#sessions')
 }
 async function report(){
  await page.click('#reports')
  await page.waitForSelector('#reportBody table')
 }
 async function file(format){
  const pending=page.waitForEvent('download')
  await page.click('[data-export='+format+']')
  const download=await pending
  assert.ok(download.suggestedFilename().endsWith('.'+format))
  const chunks=[]
  for await(const chunk of await download.createReadStream())chunks.push(chunk)
  return Buffer.concat(chunks)
 }
 if(!preview)await page.goto(server.resolvedUrls.local[0])
 if(process.argv.includes('--security')){
  const {testSecurity}=await import('./qa-security.js')
  await testSecurity({page,sql,login,password,browser,restUrl,securityApi})
 }else if(process.argv.includes('--faces')){
  const {testFaces}=await import('./qa-faces.js')
  await testFaces({page,sql,login,authUrl,photo,gatewayKey})
 }else if(process.argv.includes('--load')){
  const {measureReports}=await import('./qa-load.js')
  await measureReports({page,sql,password,report,file})
 }else{
 await login('teacher')
 await page.reload()
 await page.waitForSelector('.dashRing')
 assert.equal(await page.evaluate(()=>Object.keys(localStorage).some(k=>k.endsWith('-auth'))),false)
 await page.click('#book')
 await report()
 assert.equal(await page.locator('#reportClass option').count(),2)
 const teacherCsv=(await file('csv')).toString()
 assert.ok(teacherCsv.includes('SV1')&&!teacherCsv.includes('SV2')&&!teacherCsv.includes('QA2'))
 await page.click('#schedule')
 await page.waitForSelector('[data-session="1"]')
 assert.equal(await page.locator('[data-session]').count(),1)
 assert.equal(await page.locator('#addSession,.sessionActions [data-action=move],.sessionActions [data-action=remove]').count(),0)
 assert.match(await page.locator('.sessionPage').innerText(),/chưa bật quyền/)
 assert.equal(await page.locator('.round').count(),2)
 await page.click('#classroom')
 await page.waitForSelector('[data-class="1"]')
 assert.equal(await page.locator('[data-class]').count(),1)
 assert.equal(await page.locator('#addClass,[data-action]').count(),0)
 await page.click('#students')
 await page.getByText('SV1',{exact:true}).waitFor()
 assert.equal(await page.locator('tbody tr').count(),1)
 assert.equal(await page.locator('#newStudent,[data-edit],[data-enroll]').count(),0)
 await page.click('#book')
 await page.waitForSelector('#sessions')
 assert.equal(await page.locator('#teachers').count(),0)
 assert.equal(await page.locator('#audit').count(),1)
 sql(`BEGIN;
 SELECT set_config('request.jwt.claims',json_build_object('sub',id)::text,true)
 FROM auth.users WHERE email='teacher@example.com';
 SET LOCAL ROLE authenticated;
 DO $$ BEGIN
   PERFORM public.rpc_quan_ly_lop('GHI_DANH',1,null,2);
   RAISE EXCEPTION 'Teacher enrollment unexpectedly succeeded';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END $$;
 DO $$ BEGIN
   PERFORM public.rpc_quan_ly_sinh_vien('THEM_LOP',p_ho_ten=>'Denied');
   RAISE EXCEPTION 'Teacher write unexpectedly succeeded';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END $$;
 ROLLBACK;`)
 assert.equal(await page.locator('#sessions option').count(),1)
 assert.equal(await page.locator('#move').count(),0)
 await page.getByText('SV1',{exact:true}).waitFor()
 await page.click('[data-id="1"]')
 await page.selectOption('dialog select','tre')
 await page.fill('[name=reason]','QA teacher')
 await page.click('.primary')
 await page.waitForSelector('tbody .tre')
 sql('UPDATE cauhinhquyengiangvien SET cho_phep_chinh_sua_diem_danh=false')
 await page.click('#reload')
 await page.waitForSelector('tbody .tre')
 assert.equal(await page.locator('[data-id]').count(),0)
 await page.click('#logout')
 const session=await fetch(authUrl+'/token?grant_type=password',{
  method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({email:'admin@example.com',password})
 })
 assert.equal(session.status,200)
 const {access_token,refresh_token}=await session.json()
 const hash=new URLSearchParams({access_token,refresh_token,type:'recovery'})
 await page.evaluate(fragment=>{location.hash=fragment},hash.toString())
 await page.reload()
 await page.waitForSelector('[autocomplete="new-password"]')
 assert.equal(new URL(page.url()).hash,'')
 const replacement=randomUUID()
 for(const field of await page.locator('[autocomplete="new-password"]').all())await field.fill(replacement)
 await page.click('.primary')
 await page.waitForSelector('.dashRing')
 await page.click('#logout')
 await page.check('#remember')
 await login('admin',replacement)
 assert(await page.evaluate(()=>Object.keys(localStorage).some(k=>k.endsWith('-auth'))))
 const remembered=await page.context().newPage()
 await remembered.goto(server.resolvedUrls.local[0])
 await remembered.waitForSelector('.dashRing',{timeout:10000})
 assert.match(await remembered.innerText('.overview'),/Giảng viên hoạt động/)
 await remembered.close()
 await page.reload()
 await page.waitForSelector('.dashRing')
 await page.click('#book')
 await page.waitForSelector('#sessions')
 assert.equal(await page.locator('#sessions option').count(),2)
 sql("INSERT INTO lophoc(id,ten_lop) VALUES(9901,'QA no sessions')")
 sql("INSERT INTO lichsudiemdanh(ca_hoc_id,sinh_vien_id,trang_thai) VALUES(2,2,'vang'); UPDATE sinhvien SET ho_ten='=QA' WHERE id=2")
 await page.click('#dashboard')
 await page.waitForSelector('.dashRing')
 assert.deepEqual(await page.locator('.dashMetrics b').allTextContents(),['2','1','3','0'])
 assert.equal(await page.textContent('.dashRing b'),'50%')
 assert.match(await page.innerText('.overview'),/SV2/)
 await page.click('[data-go=reports]')
 await page.waitForSelector('#reportBody table')
 assert.deepEqual(await page.locator('.reportStats b').allTextContents(),['2','0','1','1','50%'])
 await page.selectOption('#reportClass','9901')
 assert.deepEqual(await page.locator('.reportStats b').allTextContents(),['0','0','0','0','—'])
 for(const format of ['csv','xlsx'])assert.ok(await page.locator('[data-export='+format+']').isDisabled())
 await page.click('#reportReload')
 await page.waitForSelector('.reportStats')
 assert.equal(await page.inputValue('#reportClass'),'9901')
 await page.click('#reportClear')
 sql("DELETE FROM lophoc WHERE id=9901")
 await page.selectOption('#reportGroup','student')
 const workbook=unzipSync(await file('xlsx'))
 const xml=Object.keys(workbook).filter(k=>k.endsWith('.xml')).map(k=>strFromU8(workbook[k])).join('')
 assert.ok(xml.includes('Tổng hợp')&&xml.includes('Chi tiết')&&xml.includes('SV1')&&xml.includes('SV2')&&xml.includes('=QA')&&!xml.includes('<f>'))
 await page.selectOption('#reportClass','2')
 const adminCsv=(await file('csv')).toString()
 assert.ok(adminCsv.includes("'=QA")&&!adminCsv.includes('SV1'))
 await page.fill('#reportFrom','2030-01-02')
 await page.fill('#reportTo','2030-01-01')
 assert.ok(await page.locator('[data-export=csv]').isDisabled())
 await page.click('#reportClear')
 await page.fill('#reportQuery','sv1')
 assert.equal(await page.locator('.reportStats b').last().textContent(),'100%')
 sql("DELETE FROM lichsudiemdanh WHERE ca_hoc_id=2; UPDATE sinhvien SET ho_ten='Binh' WHERE id=2")
 await page.click('#book')
 await page.selectOption('#sessions','2')
 await page.click('#move')
 await page.fill('[name=gio_ket_thuc]','09:30')
 await page.fill('[name=reason]','QA admin')
 await page.click('.primary')
 await page.waitForSelector('dialog',{state:'hidden'})
 await page.waitForFunction(()=>document.querySelector('#sessions option:checked')?.textContent.includes('09:30'))
 assert.equal(sql("SELECT gio_ket_thuc FROM cahoc WHERE id=2"),'09:30:00')
 assert.equal(sql("SELECT trang_thai FROM lichsudiemdanh WHERE id=1"),'tre')
 assert.equal(sql(`SELECT string_agg(email||':'||hanh_dong||':'||ly_do,',' ORDER BY email)
 FROM nhatkyquantri n JOIN auth.users u ON n.nguoi_thuc_hien=u.id`),
 'admin@example.com:DOI_CA_HOC:QA admin,teacher@example.com:DIEU_CHINH_DIEM_DANH:QA teacher')
 await page.click('#students')
 await page.click('#newClass')
 await page.fill('[name=p_ho_ten]','QA3')
 await page.click('dialog .primary')
 await page.waitForSelector('dialog',{state:'hidden'})
 async function add(){
  await page.click('#newStudent')
  await page.fill('[name=p_ma_sv]','SV3')
  await page.fill('[name=p_ho_ten]','Đỗ Anh')
  await page.selectOption('[name=p_lop_id]',{label:'QA3'})
  await page.click('dialog .primary')
 }
 await add()
 await page.getByText('SV3',{exact:true}).waitFor()
 await add()
 await page.getByText('Mã sinh viên đã tồn tại.').waitFor()
 await page.keyboard.press('Escape')
 await page.fill('[type=search]','do anh')
 assert.equal(await page.locator('tbody tr').count(),1)
 await page.click('[data-edit]')
 await page.fill('[name=p_khoa]','K25')
 await page.click('dialog .primary')
 await page.getByText('K25',{exact:true}).waitFor()
 await page.setViewportSize({width:375,height:800})
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
 await page.click('[data-delete="1"]')
 await page.click('dialog .primary')
 await page.getByText('Không thể xóa hồ sơ đã có dữ liệu liên kết.').waitFor()
 await page.keyboard.press('Escape')
 await page.selectOption('.directory select',{label:'QA3'})
 await page.click('[data-delete]')
 await page.click('dialog .primary')
 await page.waitForSelector('dialog',{state:'hidden'})
 assert.equal(sql("SELECT count(*) FROM sinhvien"),'2')
 assert.equal(sql("SELECT count(*) FROM nhatkyquantri"),'6')
 const uid=sql("select id from auth.users where email='second@example.com'")
 await page.click('#teachers')
 async function submitTeacher(){
  await page.click('dialog .primary')
  await page.waitForSelector('dialog',{state:'hidden'})
  await page.waitForSelector('.teacherRow')
 }
 await page.click('#linkTeacher')
 await page.fill('[name=p_email]','SECOND@example.com')
 await page.fill('[name=p_ho_ten]','Đức Anh')
 await submitTeacher()
 await page.fill('.faculty input','duc anh')
 assert.equal(await page.locator('.teacherRow').count(),1)
 await page.click('[data-op=SUA_GV]')
 await page.fill('[name=p_ho_ten]','Đức Anh QA')
 await submitTeacher()
 await page.click('[data-op=PHAN_CONG]')
 await page.selectOption('[name=p_lop_id]','2')
 await submitTeacher()
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
 const admin=sql("select id from auth.users where email='admin@example.com'")
 function asUser(id,query){
  return sql(`BEGIN; SET LOCAL ROLE authenticated; SET LOCAL "request.jwt.claims"='{"sub":"${id}"}'; ${query}; ROLLBACK;`)
 }
 const scope=()=>asUser(uid,'SELECT id FROM lophoc')
 assert.equal(scope(),'2')
 assert.equal(asUser(admin,`SELECT rpc_quan_ly_giang_vien('PHAN_CONG','${uid}',null,2)`),'f')
 asUser(uid,`DO $$ BEGIN
   PERFORM rpc_quan_ly_giang_vien('KHOA_GV','${admin}');
   RAISE EXCEPTION 'Teacher administration allowed';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END $$`)
 await page.click('[data-op=KHOA_GV]')
 await submitTeacher()
 assert.equal(scope(),'')
 await page.click('[data-op=MO_GV]')
 await submitTeacher()
 assert.equal(scope(),'2')
 await page.click('[data-op=THU_HOI]')
 await page.selectOption('[name=p_lop_id]','2')
 await submitTeacher()
 assert.equal(scope(),'')
 assert.equal(sql(`SELECT count(*) FROM nhatkyquantri WHERE nguoi_thuc_hien='${admin}' AND doi_tuong_id='${uid}'`),'6')
 await page.click('#classroom')
 await page.waitForSelector('[data-class="1"]')
 assert.match(await page.locator('[data-class="1"]').innerText(),/1 sinh viên · 1 ca học/)
 await page.click('[data-class="1"] [data-action=XOA_LOP]')
 await page.click('dialog .primary')
 await page.waitForSelector('dialog small:not(:empty)')
 await page.keyboard.press('Escape')
 async function confirmClass(){
  await page.click('dialog .primary')
  await page.waitForSelector('dialog',{state:'hidden'})
  await page.waitForSelector('.classList')
 }
 await page.click('#addClass')
 await page.fill('dialog input','QA4')
 await confirmClass()
 await page.click('[data-class="4"] [data-action=SUA_LOP]')
 await page.fill('dialog input','QA4B')
 await confirmClass()
 await page.getByText('QA4B',{exact:true}).waitFor()
 await page.click('#students')
 async function toggleGroup(){
  await page.click('[data-enroll="1"]')
  assert.equal(await page.locator('dialog option[value="1"]').count(),0)
  await page.selectOption('dialog select','4')
  await page.click('dialog .primary')
  await page.waitForSelector('dialog',{state:'hidden'})
  await page.waitForSelector('[data-enroll="1"]')
 }
 await toggleGroup()
 await page.selectOption('.directory select','4')
 assert.equal(await page.locator('tbody tr').count(),1)
 assert.match(await page.locator('tbody').innerText(),/QA4B/)
 assert.equal(asUser(admin,"select rpc_quan_ly_lop('GHI_DANH',4,null,1)"),'f')
 asUser(admin,`DO $$ BEGIN
   PERFORM rpc_quan_ly_lop('HUY_GHI_DANH',1,null,1);
   RAISE EXCEPTION 'Primary class removed';
 EXCEPTION WHEN invalid_parameter_value THEN NULL; END $$`)
 await toggleGroup()
 await page.click('#classroom')
 await page.click('[data-class="4"] [data-action=XOA_LOP]')
 await confirmClass()
 assert.equal(sql('SELECT count(*) FROM lophoc WHERE id=4'),'0')
 assert.equal(sql('SELECT count(*) FROM nhatkyquantri'),'17')
 await page.click('#schedule')
 await page.waitForSelector('#addSession')
 await page.click('#addSession')
 const day=sql("SELECT (current_date+6)::text")
 await page.selectOption('dialog [name=lop_id]','2')
 await page.fill('dialog [name=ngay]',day)
 await page.fill('dialog [name=gio_bat_dau]','11:00')
 await page.fill('dialog [name=gio_ket_thuc]','12:00')
 await page.fill('dialog [name=phong_hoc]','A301')
 await page.selectOption('dialog [name=loai_ca]','hoc_bu')
 await page.click('dialog .primary')
 const added=page.locator('[data-session]').filter({hasText:'A301'})
 await added.waitFor()
 assert.match(await added.innerText(),/Học bù/)
 await added.locator('[data-action=move]').click()
 await page.fill('[name=gio_ket_thuc]','12:45')
 await page.fill('[name=reason]','QA dời')
 await page.click('dialog .primary')
 await added.getByText(/12:45/).waitFor()
 await added.locator('[data-action=remove]').click()
 await page.fill('[name=reason]','QA xóa')
 await page.click('dialog .primary')
 await page.waitForSelector('dialog',{state:'hidden'})
 await page.waitForSelector('#addSession')
 assert.equal(sql('SELECT count(*) FROM cahoc'),'2')
 assert.equal(sql('SELECT count(*) FROM nhatkyquantri'),'20')
 // Race two independent requests. Neither client can rely on the preflight check.
 // The earlier recovery session was signed out. Use the current administrator session.
 const activeToken=await page.evaluate(()=>JSON.parse(localStorage.getItem(Object.keys(localStorage).find(k=>k.endsWith('-auth')))).access_token)
 const book=(lop,start,room)=>fetch(restUrl+'/rpc/rpc_quan_ly_ca_hoc',{
  method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+activeToken},
  body:JSON.stringify({p_action:'THEM_CA_HOC',p_lop_id:lop,p_ngay:day,
   p_gio_bat_dau:start,p_gio_ket_thuc:'15:00',p_phong_hoc:room})
 })
 const results=await Promise.all([book(1,'13:00','A303'),book(2,'14:00',' a303 ')])
 assert.equal(results.filter(r=>r.ok).length,1)
 assert.equal((await results.find(r=>!r.ok).json()).message,'room_overlap')
 assert.equal(sql("SELECT count(*) FROM cahoc WHERE lower(phong_hoc)='a303'"),'1')
 await page.click('#logout')
 await page.waitForSelector('#remember')
 assert.equal(await page.evaluate(()=>Object.keys(localStorage).some(k=>k.endsWith('-auth'))),false)
 await login('admin',replacement)
 await page.click('#teachers')
 await page.click('#permissions')
 const saveRights=page.locator('#teacherRights .primary')
 const switchMove=page.locator('#teacherRights [name=move]')
 const switchEdit=page.locator('#teacherRights [name=edit]')
 assert.equal(await switchMove.isChecked(),false)
 assert.equal(await switchEdit.isChecked(),false)
 assert.equal(await saveRights.isDisabled(),true)
 await switchMove.check()
 const version=sql('select updated_at from cauhinhquyengiangvien')
 await saveRights.click()
 await page.waitForSelector('#teacherRights',{state:'hidden'})
 assert.equal(sql("select updated_by from cauhinhquyengiangvien"),admin)
 assert.equal(sql("select thong_tin_thay_doi->'after'->>'cho_phep_doi_ca' from nhatkyquantri where hanh_dong='CAP_NHAT_QUYEN_GV'"),'true')
 await page.click('#permissions')
 await page.waitForSelector('#teacherRights')
 assert.equal(await switchMove.isChecked(),true)
 assert.ok((await page.textContent('#lastChange')).includes(admin))
 await switchEdit.check()
 assert.equal(sql(`BEGIN; SET LOCAL "request.jwt.claims"='{"sub":"${admin}"}';
 SELECT rpc_cap_nhat_quyen_giang_vien(false,true,updated_at) FROM cauhinhquyengiangvien; COMMIT;`),'t')
 const conflict=page.waitForResponse(r=>r.url().endsWith('/rpc/rpc_cap_nhat_quyen_giang_vien'))
 await saveRights.click()
 assert.equal((await conflict).status(),409)
 await page.getByText(/Quyền đã thay đổi/).waitFor()
 await page.click('#teacherRights button[type=button]')
 assert.equal(asUser(admin,'select rpc_cap_nhat_quyen_giang_vien(false,true,updated_at) from cauhinhquyengiangvien'),'f')
 assert.equal(sql("select count(*) from nhatkyquantri where hanh_dong='CAP_NHAT_QUYEN_GV'"),'2')
 await page.click('#logout')
 await login('teacher')
 assert.equal(await page.locator('#move').count(),0)
 await page.selectOption('#sessions','1')
 await page.waitForSelector('[data-id="1"]')
 await page.click('#logout')
 const student=sql("select id from auth.users where email='student@example.com'")
 sql(`INSERT INTO nguoidunghethong(user_id,email,ho_ten,vai_tro)
  VALUES ('${student}','student@example.com','An','sinh_vien');
  INSERT INTO sinhvien(ma_sv,ho_ten,lop_id) VALUES ('PEER','Peer',1);
  INSERT INTO lichsudiemdanh(ca_hoc_id,sinh_vien_id,trang_thai,dau_gio,cuoi_gio)
  SELECT 1,id,'co_mat',true,true FROM sinhvien WHERE ma_sv='PEER'`)
 await page.fill('[type=email]','student@example.com')
 await page.fill('[type=password]',password)
 await page.click('.primary')
 await page.getByText(/chưa liên kết hồ sơ/).waitFor()
 await page.click('#logout')
 await login('admin',replacement)
 await page.click('#accounts')
 const studentRow=page.locator('#accountList .teacherRow').filter({hasText:'student@example.com'})
 await studentRow.locator('[data-action=LIEN_KET_SV]').click()
 await page.selectOption('[name=p_student_id]','1')
 await page.check('#accountForm [type=checkbox]')
 await page.fill('[name=p_email]','wrong@example.com')
 const invalidLink=page.waitForResponse(r=>r.url().endsWith('/rpc/rpc_lien_ket_email'))
 await page.click('#accountForm .primary')
 assert.equal((await invalidLink).status(),422)
 await page.locator('#accountForm small').filter({hasText:'Email'}).waitFor()
 assert.equal(sql('select count(user_id) from sinhvien where id=1'),'0')
 await page.fill('[name=p_email]','student@example.com')
 await page.click('#accountForm .primary')
 await studentRow.getByText('SV1',{exact:true}).waitFor()
 for(const action of ['KHOA_TK','MO_TK','SUA_TEN_TK']){
  await studentRow.locator('[data-action='+action+']').click()
  if(action==='SUA_TEN_TK')await page.fill('[name=p_name]','An QA')
  await page.click('#accountForm .primary')
  await studentRow.getByText(({KHOA_TK:'Đã khóa',MO_TK:'Hoạt động',SUA_TEN_TK:'An QA'})[action],{exact:true}).waitFor()
 }
 const signup=await fetch(authUrl+'/signup',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({email:'peer@example.com',password})})
 assert.equal(signup.status,200)
 const peer=sql("select id from auth.users where email='peer@example.com'")
 const peerId=sql("select id from sinhvien where ma_sv='PEER'")
 await page.setViewportSize({width:375,height:800})
 await page.click('#linkStudent')
 assert.equal(await page.locator('[name=p_user_id]').count(),0)
 await page.fill('[name=p_email]','peer@example.com')
 await page.selectOption('[name=p_student_id]',peerId)
 await page.check('#accountForm [type=checkbox]')
 await page.click('#accountForm .primary')
 await page.getByText('peer@example.com',{exact:true}).waitFor()
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
 assert.equal(sql("select count(*) from nhatkyquantri where hanh_dong='LIEN_KET_SV'"),'2')
 assert.equal(asUser(peer,'select ma_sv from v_sinh_vien_an_toan'),'PEER')
 // The audit tab is read-only, including for administrators.
 const auditCount=sql('select count(*) from nhatkyquantri')
 assert.equal(asUser(admin,"select has_table_privilege('nhatkyquantri','INSERT,UPDATE,DELETE,TRUNCATE')"),'f')
 for(const actor of [student,uid]){
  assert.equal(asUser(actor,'select count(*) from nhatkyquantri'),'0')
  asUser(actor,`DO $$ BEGIN
    PERFORM rpc_nhat_ky_quan_tri();
    RAISE EXCEPTION 'Unauthorized audit access';
   EXCEPTION WHEN insufficient_privilege THEN NULL; END $$`)
 }
 await page.click('#audit')
 const auditRows=page.locator('.audit tbody tr')
 await auditRows.nth(19).waitFor()
 assert.equal(await auditRows.count(),20)
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
 await page.click('#next')
 await page.locator('.audit footer b').filter({hasText:'Trang 2/'}).waitFor()
 await page.click('#prev')
 await auditRows.nth(19).waitFor()
 await page.fill('#auditFilters input[type=search]','TEACHER@EXAMPLE.COM')
 await page.getByText('QA teacher',{exact:true}).waitFor()
 assert.equal(await auditRows.count(),1)
 await page.selectOption('#auditFilters select','DOI_CA_HOC')
 await page.getByText('Không có bản ghi phù hợp.',{exact:true}).waitFor()
 await page.fill('#auditFilters input[type=search]','qa admin')
 await page.getByText('QA admin',{exact:true}).waitFor()
 await auditRows.locator('button').click()
 assert.match(await page.textContent('#auditDetail pre'),/truoc/)
 assert.ok((await page.textContent('#auditDetail')).includes(admin))
 await page.click('#auditDetail button')
 await page.setViewportSize({width:1366,height:800})
 await page.click('#auditClear')
 await auditRows.nth(19).waitFor()
 assert.equal(await page.locator('#auditFilters select').first().inputValue(),'')
 assert.equal(sql('select count(*) from nhatkyquantri'),auditCount)
 // Seed two AI verification log rows (class 1 accepted, class 2 PAD-blocked) and test Mục 14 viewer.
 assert.equal(asUser(admin,"select has_table_privilege('nhatkyxacthuc','INSERT,UPDATE,DELETE,TRUNCATE')"),'f')
 sql(`insert into nhatkyxacthuc(ca_hoc_id,sinh_vien_id,ket_qua,ly_do_tu_choi,diem_khuon_mat,diem_song,model_version,device_id,request_id)
  values (1,1,'chap_nhan',NULL,0.2210,0.9610,'insightface_buffalo_l_v1','qa-cam-1','20000000-0000-4000-8000-000000000001'),
         (2,NULL,'tu_choi','khong_dat_pad',NULL,0.0420,'insightface_buffalo_l_v1','qa-cam-2','20000000-0000-4000-8000-000000000002')`)
 await page.click('#auditTabAuth')
 await page.locator('#authLogTable tbody tr').nth(1).waitFor()
 assert.equal(await page.textContent('#authStatTotal'),'2')
 assert.equal(await page.textContent('#authStatPad'),'PAD chặn: 1')
 await page.selectOption('#authLogReason','khong_dat_pad')
 await page.locator('#authLogCounter').filter({hasText:'1 bản ghi'}).waitFor()
 await page.click('#authLogTable tbody button')
 await page.waitForSelector('#authLogDetail')
 assert.match(await page.textContent('#authLogDetail'),/0\.0420/)
 await page.click('#authLogDetail button')
 await page.click('#auditTabAdmin')
 asUser(admin,`DO $$ BEGIN
   PERFORM rpc_quan_ly_tai_khoan('LIEN_KET_SV','${uid}',2,'second@example.com');
   RAISE EXCEPTION 'Teacher linked as student';
 EXCEPTION WHEN SQLSTATE 'PT409' THEN NULL; END $$`)
 asUser(admin,`DO $$ BEGIN
   PERFORM rpc_quan_ly_tai_khoan('LIEN_KET_SV','${student}',2,'student@example.com');
   RAISE EXCEPTION 'Duplicate link accepted';
 EXCEPTION WHEN unique_violation THEN NULL; END $$`)
 for(const actor of [student,uid]){
  asUser(actor,`DO $$ BEGIN
    PERFORM rpc_lien_ket_email('missing@example.com',1);
    RAISE EXCEPTION 'Email lookup allowed';
   EXCEPTION WHEN insufficient_privilege THEN NULL; END $$`)
 }
 for(const actor of [student,uid,admin]){
  asUser(actor,`DO $$ BEGIN
    PERFORM rpc_quan_ly_tai_khoan('KHOA_TK','${admin}');
    RAISE EXCEPTION 'Unauthorized account change';
   EXCEPTION WHEN insufficient_privilege THEN NULL; END $$`)
 }
 await page.click('#logout')
 for(const actor of [student,uid,admin]){
  asUser(actor,`DO $$ BEGIN
    UPDATE cauhinhquyengiangvien SET cho_phep_doi_ca=true;
    RAISE EXCEPTION 'Direct settings update allowed';
   EXCEPTION WHEN insufficient_privilege THEN NULL; END $$`)
  if(actor!==admin)asUser(actor,`DO $$ BEGIN
    PERFORM rpc_cap_nhat_quyen_giang_vien(true,true,'${version}');
    RAISE EXCEPTION 'Non-admin changed permissions';
   EXCEPTION WHEN insufficient_privilege THEN NULL; END $$`)
 }
 const teacher=sql("select id from auth.users where email='teacher@example.com'")
 const source=sql("select id from nhatkyquantri where ly_do='QA teacher'")
 const original=()=>sql(`select to_jsonb(n) from nhatkyquantri n where id=${source}`)
 const beforeNote=original()
 const denyAudit=(user,expr)=>asUser(user,`DO $$ BEGIN
  PERFORM ${expr};
  RAISE EXCEPTION 'Unexpected audit access';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END $$`)
 denyAudit(student,'rpc_bao_cao_nhat_ky()')
 denyAudit(student,'rpc_nhat_ky_xac_thuc()')
 denyAudit(student,`rpc_bo_sung_nhat_ky(${source},'GIAI_TRINH','test')`)
 assert.equal(asUser(teacher,"select rpc_bao_cao_nhat_ky('LIEN_KET_SV')->>'total'"),'0')
 const forbidden=sql("select min(id) from nhatkyquantri where hanh_dong='LIEN_KET_SV'")
 denyAudit(teacher,`rpc_bo_sung_nhat_ky(${forbidden},'GIAI_TRINH','test')`)
 await login('teacher')
 await page.click('#audit')
 await page.getByText('QA teacher',{exact:true}).waitFor()
 asUser(admin,`DO $$ BEGIN
  PERFORM rpc_bo_sung_nhat_ky(${forbidden},'DINH_CHINH','QA admin correction');
  IF NOT EXISTS (SELECT FROM nhatkyquantri WHERE doi_tuong='NhatKyQuanTri' AND doi_tuong_id='${forbidden}' AND ly_do='QA admin correction')
    THEN RAISE EXCEPTION 'Missing admin correction'; END IF;
 END $$`)
 assert.equal(asUser(teacher,"select rpc_bao_cao_nhat_ky(p_class=>2)->>'total'"),'0')
 assert.ok(Number(asUser(teacher,"select rpc_bao_cao_nhat_ky(p_class=>1)->>'total'"))>0)
 assert.equal(asUser(teacher,"select rpc_bao_cao_nhat_ky(p_query=>'admin@example.com')->>'total'"),'0')
 await page.check('#mine')
 await page.getByText('QA teacher',{exact:true}).waitFor()
 await auditRows.filter({hasText:'QA teacher'}).locator('button').click()
 await page.selectOption('#auditNote select','DINH_CHINH')
 await page.fill('#auditNote textarea','=QA correction')
 await page.click('#auditNote button')
 await page.getByText('=QA correction',{exact:true}).waitFor()
 await auditRows.filter({hasText:'QA teacher'}).locator('button').click()
 await page.locator('.note').filter({hasText:'=QA correction'}).waitFor()
 await page.fill('#auditNote textarea','QA explanation')
 await page.click('#auditNote button')
 await page.getByText('QA explanation',{exact:true}).waitFor()
 assert.equal(original(),beforeNote)
 const downloaded=page.waitForEvent('download')
 await page.click('#auditExport')
 const csv=await (await downloaded).createReadStream()
 let output=''
 csv.setEncoding('utf8')
 for await(const part of csv)output+=part
 assert.ok(output.includes("'=QA correction")&&!output.includes('LIEN_KET_SV'))
 await page.click('#auditTabAuth')
 await page.locator('#authLogCounter').filter({hasText:'1 bản ghi'}).waitFor()
 assert.equal(await page.textContent('#authStatTotal'),'1')
 assert.equal(await page.textContent('#authStatPad'),'PAD chặn: 0')
 assert.equal(asUser(teacher,"select rpc_nhat_ky_xac_thuc(p_class=>2)->>'total'"),'0')
 await page.click('#auditTabAdmin')
 sql('update cauhinhquyengiangvien set cho_phep_chinh_sua_diem_danh=false')
 denyAudit(teacher,`rpc_bo_sung_nhat_ky(${source},'DINH_CHINH','disabled')`)
 await report()
 sql(`delete from phanconggiangvien where giang_vien_id='${teacher}'`)
 await page.click('[data-export=csv]')
 await page.getByText(/Không có bản ghi phù hợp/).waitFor()
 assert.equal(await page.locator('#reportBody table').count(),0)
 assert.ok(await page.locator('[data-export=csv]').isDisabled())
 denyAudit(teacher,`rpc_bo_sung_nhat_ky(${source},'GIAI_TRINH','revoked')`)
 await page.click('#dashboard')
 await page.waitForSelector('.dashRing')
 assert.deepEqual(await page.locator('.dashMetrics b').allTextContents(),['0','0','0','0'])
 assert.equal(await page.textContent('.dashRing b'),'—')
 assert.doesNotMatch(await page.innerText('.overview'),/QA1|PEER|SV1/)
 assert.equal(asUser(teacher,"select rpc_bao_cao_nhat_ky(p_export=>true)->>'total'"),'0')
 assert.equal(asUser(teacher,"select rpc_nhat_ky_xac_thuc()->>'total'"),'0')
 assert.equal(asUser(teacher,"select rpc_bao_cao_nhat_ky(p_mine=>true)->>'total'"),'3')
 await page.click('#logout')
 assert.equal(asUser(student,'SELECT ma_sv FROM v_sinh_vien_an_toan'),'SV1')
 assert.equal(asUser(student,'SELECT sinh_vien_id FROM lichsudiemdanh'),'1')
 assert.equal(asUser(student,'SELECT count(*) FROM cahoc WHERE lop_id=2'),'0')
 asUser(student,`DO $$ BEGIN
  PERFORM rpc_dieu_chinh_diem_danh(1,'vang','QA');
  RAISE EXCEPTION 'Student changed attendance';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END $$`)
 await page.setViewportSize({width:375,height:800})
 await login('student')
 sql("UPDATE lichsudiemdanh SET trang_thai='vang' WHERE id=1")
 await page.click('#dashboard')
 await page.getByText(/Bạn có 1 lượt vắng/).waitFor()
 assert.equal(await page.textContent('.dashRing b'),'0%')
 assert.doesNotMatch(await page.innerText('.overview'),/PEER|SV2/)
 sql("UPDATE lichsudiemdanh SET trang_thai='tre' WHERE id=1")
 await page.click('#dashRefresh')
 await page.waitForSelector('.dashRing')
 assert.equal(await page.textContent('.dashRing b'),'100%')
 assert.equal(await page.getByText(/Bạn có 1 lượt vắng/).count(),0)
 await page.click('[data-go=book]')
 await page.waitForSelector('#myStats')
 assert.equal(await page.locator('#accounts').count(),0)
 assert.equal(await page.locator('#audit').count(),0)
 assert.equal(await page.locator('header span').textContent(),'Sinh viên')
 assert.deepEqual(await page.locator('nav button').evaluateAll(items=>items.map(item=>item.id)),
  ['dashboard','book','schedule','reports','faces','security'])
 assert.equal(await page.locator('#myStats em').first().textContent(),'1')
 await report()
 assert.equal(await page.locator('#reportQuery').count(),0)
 assert.equal(await page.locator('.reportStats b').first().textContent(),'1')
 const studentCsv=(await file('csv')).toString()
 assert.ok(studentCsv.includes('SV1')&&!studentCsv.includes('PEER')&&!studentCsv.includes('SV2'))
 assert.equal(await page.locator('#students,#teachers,#move,#classroom,[data-id]').count(),0)
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
 await page.click('#schedule')
 await page.locator('[data-session="1"]').waitFor()
 assert.equal(await page.locator('#addSession,[data-action=move],[data-action=remove]').count(),0)
 await page.click('[data-session="1"] [data-action=book]')
 await page.waitForSelector('#myStats')
 assert.equal(await page.locator('tbody tr').count(),1)
 sql(`BEGIN; SET LOCAL "request.jwt.claims"='{"sub":"${admin}"}'; UPDATE nguoidunghethong SET is_active=false WHERE user_id='${student}'; COMMIT;`)
 await page.click('#reload')
 await page.getByText(/ngừng hoạt động/).waitFor()
 assert.equal(asUser(student,'select count(*) from lichsudiemdanh'),'0')
 console.log('Role dashboards, shared login, student isolation, Auth, RLS, RPC, students, teachers, classes, enrollment, schedule, concurrent booking and audit OK')
 }
}finally{
 closeGateway?.()
 stack?.kill()
 try{
 await browser?.close()
 await server?.close()
 }finally{
 for(const id of containers.reverse())try{docker('stop','-t','2',id)}catch{}
 docker('network','rm',net)
 }
}
