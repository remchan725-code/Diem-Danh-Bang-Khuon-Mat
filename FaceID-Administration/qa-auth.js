import {execFileSync} from 'node:child_process'
import {randomUUID} from 'node:crypto'
import {setTimeout as delay} from 'node:timers/promises'
import assert from 'node:assert/strict'
import {resolve} from 'node:path'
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
let browser,server
docker('network','create',net)
try{
 const pg=start('db','pgvector/pgvector:pg16',{POSTGRES_PASSWORD:password},
 ['-v',resolve('../FaceID-Database')+':/schema:ro'])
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
 INSERT INTO nguoidunghethong(user_id,email,ho_ten,vai_tro)
 SELECT id,email,email,CASE WHEN email='teacher@example.com' THEN 'giang_vien' ELSE 'dev_admin' END FROM auth.users WHERE email NOT IN ('second@example.com','student@example.com');
 INSERT INTO lophoc(ten_lop) VALUES ('QA1'),('QA2');
 INSERT INTO sinhvien(ma_sv,ho_ten,lop_id) VALUES ('SV1','An',1),('SV2','Binh',2);
 INSERT INTO phanconggiangvien(giang_vien_id,lop_id) SELECT id,1 FROM auth.users WHERE email='teacher@example.com';
 INSERT INTO cahoc(lop_id,ngay,gio_bat_dau,gio_ket_thuc) SELECT id,current_date+3,'08:00','09:00' FROM lophoc ORDER BY id;
 INSERT INTO dotdiemdanh(ca_hoc_id,loai,trang_thai,dong_luc) VALUES (1,'dau_gio','dong',now()),(1,'cuoi_gio','dong',now());
 INSERT INTO lichsudiemdanh(ca_hoc_id,sinh_vien_id,trang_thai,dau_gio,cuoi_gio) VALUES(1,1,'co_mat',true,true);
 UPDATE cauhinhquyengiangvien SET cho_phep_chinh_sua_diem_danh=true,cho_phep_doi_ca=false;`)
 const rest=start('rest','postgrest/postgrest:v12.2.12',{
 PGRST_DB_URI:'postgres://gateway:'+password+'@db:5432/postgres',PGRST_DB_SCHEMAS:'public',
 PGRST_DB_ANON_ROLE:'anon',PGRST_JWT_SECRET:secret},['-p','127.0.0.1::3000'])
 const restUrl=endpoint(rest,3000)
 await ready(async()=> (await fetch(restUrl)).ok)
 const proxy=(target)=>({target,rewrite:path=>path.replace(/^\/(auth|rest)\/v1/,'')})
 server=await createServer({envDir:false,define:{
 'import.meta.env.VITE_SUPABASE_URL':'window.location.origin',
 'import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY':'"local-qa"'
 },server:{host:'127.0.0.1',proxy:{'/auth/v1':proxy(authUrl),'/rest/v1':proxy(restUrl)}}})
 await server.listen()
 browser=await chromium.launch({channel:'msedge'})
 const page=await browser.newPage()
 page.setDefaultTimeout(6000)
 page.on('response',r=>{if(r.status()>=400)console.log(r.status(),new URL(r.url()).pathname)})
 page.on('pageerror',e=>console.error(e.message))
 async function login(role,credential=password){
 await page.fill('[type=email]',role+'@example.com')
 await page.fill('[type=password]',credential)
 await page.click('.primary')
 await page.waitForSelector(role==='student'?'#myStats':'#sessions')
 }
 await page.goto(server.resolvedUrls.local[0])
 await login('teacher')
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
 await page.click('nav button:first-child')
 await page.waitForSelector('#sessions')
 assert.equal(await page.locator('#teachers').count(),0)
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
 await page.waitForSelector('#sessions')
 await page.click('#logout')
 await login('admin',replacement)
 assert.equal(await page.locator('#sessions option').count(),2)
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
 await page.fill('[name=p_user_id]',uid)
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
 const book=(lop,start,room)=>fetch(restUrl+'/rpc/rpc_quan_ly_ca_hoc',{
  method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+access_token},
  body:JSON.stringify({p_action:'THEM_CA_HOC',p_lop_id:lop,p_ngay:day,
   p_gio_bat_dau:start,p_gio_ket_thuc:'15:00',p_phong_hoc:room})
 })
 const results=await Promise.all([book(1,'13:00','A303'),book(2,'14:00',' a303 ')])
 assert.equal(results.filter(r=>r.ok).length,1)
 assert.equal((await results.find(r=>!r.ok).json()).message,'room_overlap')
 assert.equal(sql("SELECT count(*) FROM cahoc WHERE lower(phong_hoc)='a303'"),'1')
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
 sql(`UPDATE sinhvien SET user_id='${student}' WHERE id=1`)
 assert.equal(asUser(student,'SELECT ma_sv FROM v_sinh_vien_an_toan'),'SV1')
 assert.equal(asUser(student,'SELECT sinh_vien_id FROM lichsudiemdanh'),'1')
 assert.equal(asUser(student,'SELECT count(*) FROM cahoc WHERE lop_id=2'),'0')
 asUser(student,`DO $$ BEGIN
  PERFORM rpc_dieu_chinh_diem_danh(1,'vang','QA');
  RAISE EXCEPTION 'Student changed attendance';
 EXCEPTION WHEN insufficient_privilege THEN NULL; END $$`)
 await page.setViewportSize({width:375,height:800})
 await login('student')
 assert.equal(await page.locator('header span').textContent(),'Sinh viên')
 assert.equal(await page.locator('nav button').count(),2)
 assert.equal(await page.locator('#myStats em').first().textContent(),'1')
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
 console.log('Shared login, student isolation, Auth, RLS, RPC, students, teachers, classes, enrollment, schedule, concurrent booking and audit OK')
}finally{
 try{
 await browser?.close()
 await server?.close()
 }finally{
 for(const id of containers.reverse())try{docker('stop','-t','2',id)}catch{}
 docker('network','rm',net)
 }
}
