import assert from 'node:assert/strict'

export async function testFaces({page,sql,login,authUrl,photo:realPhoto,gatewayKey}){
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 page.setDefaultTimeout(realPhoto?45000:10000)
 const jpg=await page.evaluate(()=>document.createElement('canvas').toDataURL('image/jpeg'))
 const fixture=id=>`INSERT INTO yeucaudangkykhuonmat(sinh_vien_id,so_anh,vector_version,vector_khuon_mat_tam,anh_xem_truoc_base64,ghi_chu_sinh_vien)
 VALUES (${id},1,'qa',decode('01','hex'),'v1:'||repeat('A',64),'<b>QA</b>');`
 sql(`INSERT INTO nguoidunghethong(user_id,email,ho_ten,vai_tro)
 SELECT id,email,'An','sinh_vien' FROM auth.users WHERE email='student@example.com';
 UPDATE sinhvien SET user_id=(SELECT id FROM auth.users WHERE email='student@example.com') WHERE id=1;
 ${fixture(2)}`)
 const deny=(who,id,reason='QA test')=>sql(`SET ROLE authenticated;
 SELECT set_config('request.jwt.claims','{"sub":"${sql("select id from auth.users where email='"+who+"@example.com'")}"}',false);
 DO $$ BEGIN
  BEGIN
   PERFORM rpc_duyet_yeu_cau_khuon_mat(${id},'tu_choi','${reason}');
  EXCEPTION WHEN raise_exception THEN RETURN;
  END;
  RAISE EXCEPTION 'unexpected success';
 END $$;`)
 deny('teacher',1)
 function denyPreview(role,id,secret){
  sql(`BEGIN;
   SELECT set_config('request.jwt.claims',json_build_object('sub',id)::text,true)
   FROM auth.users WHERE email='${role}@example.com';
   SET LOCAL ROLE authenticated;
   SET LOCAL "request.headers"='{"x-face-submit":"${secret}"}';
   DO $$ BEGIN
     BEGIN
       PERFORM face_review_data(${id});
     EXCEPTION WHEN insufficient_privilege THEN RETURN;
     END;
     RAISE EXCEPTION 'Unexpected preview access';
   END $$; ROLLBACK;`)
 }
 if(process.argv.includes('--serverless')){
  sql(`BEGIN;
   SELECT set_config('request.jwt.claims',json_build_object('sub',id)::text,true)
   FROM auth.users WHERE email='student@example.com';
   SET LOCAL ROLE authenticated;
   DO $$ BEGIN
     BEGIN
       PERFORM face_submission_create(1,'',1,0.96,'v1:'||repeat('A',64),repeat('ab',2828));
     EXCEPTION WHEN insufficient_privilege THEN RETURN;
     END;
     RAISE EXCEPTION 'Direct submission was allowed';
   END $$;
   ROLLBACK;`)
 }
 let calls=0
 // Stub only FastAPI inference and insertion. Verify the real local GoTrue session.
 if(realPhoto)page.on('response',r=>{
  if(r.url().endsWith('/api/v1/yeu-cau-khuon-mat')&&r.request().method()==='POST'&&r.ok())calls++
 })
 else await page.route('**/api/v1/yeu-cau-khuon-mat',async route=>{
  const req=route.request()
  const res=await fetch(authUrl+'/user',{headers:{authorization:req.headers().authorization}})
  const body=await new Response(req.postDataBuffer(),{headers:{'Content-Type':req.headers()['content-type']}}).formData()
  if((await res.json()).email!=='student@example.com'||body.get('sinh_vien_id')!=='1'||body.getAll('anh').length!==1||body.get('ghi_chu')!=='QA')return route.fulfill({status:403})
  calls++
  sql(fixture(1))
  await route.fulfill({json:{trang_thai:'cho_duyet'}})
 })
 if(!realPhoto)await page.route('**/api/v1/yeu-cau-khuon-mat?review=*',route=>route.fulfill({json:{image:jpg}}))
 async function open(role){
  await login(role)
  await page.click('#faces')
 }
 async function logout(){
  await page.click('#logout')
  await page.waitForSelector('[type=email]')
 }
 async function send(){
  const photo={name:'qa.jpg',mimeType:'image/jpeg',buffer:realPhoto??Buffer.from(jpg.split(',')[1],'base64')}
  await page.fill('#faceForm [name=ghi_chu]','QA')
  await page.check('#faceForm [type=checkbox]')
  await page.setInputFiles('#faceForm [type=file]',Array(6).fill(photo))
  await page.click('#faceForm [type=submit]')
  assert.match(await page.innerText('#faceForm [role=alert]'),/1 đến 5/)
  await page.setInputFiles('#faceForm [type=file]',photo)
  await page.click('#faceForm [type=submit]')
  await page.waitForSelector('#faceList .cho_duyet')
  if(realPhoto)assert.equal(sql(`SELECT count(*) FROM yeucaudangkykhuonmat WHERE sinh_vien_id=1
   AND trang_thai='cho_duyet' AND vector_tho_tam IS NULL AND vector_khuon_mat_tam IS NOT NULL
   AND confidence_trung_binh>=0.9 AND anh_xem_truoc_base64 LIKE 'v1:%'`),'1')
  assert.equal(await page.locator('#faceForm').count(),0)
 }
 await page.setViewportSize({width:375,height:812})
 await open('student')
 await page.evaluate(()=>{
  navigator.mediaDevices.getUserMedia=async()=>{
   const canvas=document.createElement('canvas')
   window.qaStream=canvas.captureStream(5)
   setTimeout(()=>canvas.getContext('2d').fillRect(0,0,100,100),100)
   return window.qaStream
  }
 })
 await page.click('#openCamera')
 await page.waitForFunction(()=>document.querySelector('#faceForm video').videoWidth>0)
 await page.click('#takePhoto')
 await page.waitForSelector('#capturedPhoto canvas')
 assert.equal(await page.evaluate(()=>document.querySelector('[type=file]').files[0].type),'image/png')
 await page.click('#clearPhotos')
 assert.equal(await page.evaluate(()=>document.querySelector('[type=file]').files.length),0)
 await page.click('#takePhoto')
 await page.waitForSelector('#capturedPhoto canvas')
 if(process.argv.includes('--synthetic')||!realPhoto){
  await page.fill('#faceForm [name=ghi_chu]','QA')
  await page.check('#faceForm [type=checkbox]')
  await page.click('#faceForm [type=submit]')
  await page.waitForSelector('#faceList .cho_duyet')
 }else{
  await page.click('#faces')
  await send()
 }
 await page.waitForFunction(()=>window.qaStream.getTracks()[0].readyState==='ended')
 assert.equal(await page.locator('[data-request]').count(),1)
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
 await page.click('[data-request="2"]')
 await page.waitForSelector('.faces dialog[open]')
 assert.equal(await page.locator('.faces dialog img,.faces dialog [value=da_duyet]').count(),0)
 await page.click('#faceClose')
 deny('student',2)
 denyPreview('admin',2,'wrong-gateway')
 if(gatewayKey){
  denyPreview('student',2,gatewayKey)
  denyPreview('teacher',1,gatewayKey)
 }
 deny('admin',2,'ab')
 const localProbe=gatewayKey&&process.argv.includes('--synthetic')
 async function sessionProbe(){
  const {api,token}=await page.evaluate(()=>({api:window.qaApi,token:JSON.parse(sessionStorage.getItem(Object.keys(sessionStorage).find(k=>k.endsWith('-auth')))).access_token}))
  assert.equal(new URL(api).hostname,'127.0.0.1')
  return async review=>(await fetch(api+'/api/v1/yeu-cau-khuon-mat'+(review?'?review=2':''),{
   headers:{Authorization:'Bearer '+token},method:review?'GET':'POST'})).status
 }
 const probe=localProbe&&await sessionProbe()
 if(probe)assert.equal(await probe(false),409)
 await logout()
 if(probe)assert.equal(await probe(false),401)
 await open('teacher')
 if(localProbe){
  const review=await sessionProbe()
  await logout()
  assert.equal(await review(true),401)
  await open('teacher')
 }
 await page.click('[data-request="2"]')
 assert.equal(await page.locator('[data-request="1"]').count(),0)
 await page.waitForSelector('#facePreview img')
 assert.match(await page.innerText('.faces dialog'),/QA1/)
 assert(await page.isDisabled('button[value=da_duyet]'))
 await page.click('button[value=tu_choi]')
 assert.match(await page.innerText('.faces dialog [role=alert]'),/5 ký tự/)
 await page.fill('[name=reason]','Chụp lại ảnh')
 await page.click('button[value=tu_choi]')
 await page.waitForSelector('#faceList .tu_choi')
 deny('admin',2)
 await logout()
 await open('student')
 await page.click('[data-request="2"]')
 await page.getByText(/Phản hồi · Chụp lại ảnh/).waitFor()
 await page.click('#faceClose')
 await send()
 await logout()
 await page.setViewportSize({width:1366,height:800})
 await open('admin')
 await page.waitForSelector('[data-request="3"]')
 assert.equal(await page.locator('[data-request]').count(),3)
 await page.selectOption('#faceFilter','cho_duyet')
 await page.fill('#faceSearch','SV1')
 assert.equal(await page.locator('[data-request]').count(),1)
 await page.click('[data-request="3"]')
 await page.check('[name=verified]')
 await page.click('button[value=da_duyet]')
 await page.waitForSelector('#faceList p')
 assert.equal(sql('SELECT count(*) FROM sinhvien WHERE id=1 AND vector_tho IS NULL AND vector_khuon_mat IS NOT NULL'),'1')
 assert.equal(sql('SELECT count(*) FROM yeucaudangkykhuonmat WHERE id IN (2,3) AND anh_xem_truoc_base64 IS NULL AND vector_tho_tam IS NULL AND vector_khuon_mat_tam IS NULL'),'2')
 assert.equal(sql("SELECT count(*) FROM nhatkyquantri WHERE hanh_dong IN ('DUYET_KHUON_MAT_SV','TU_CHOI_KHUON_MAT_SV')"),'2')
 assert.equal(calls,2)
 await logout()
 await open('student')
 await page.fill('#faceForm [name=ghi_chu]','ab')
 await page.setInputFiles('#faceForm [type=file]',{name:'qa.jpg',mimeType:'image/jpeg',buffer:Buffer.from(jpg.split(',')[1],'base64')})
 await page.check('#faceForm [type=checkbox]')
 await page.click('#faceForm [type=submit]')
 assert.match(await page.innerText('#faceForm [role=alert]'),/5 ký tự/)
 assert.equal(sql("SELECT has_column_privilege('authenticated','yeucaudangkykhuonmat','anh_xem_truoc_base64','select')"),'f')
 if(realPhoto)assert.equal(sql("SELECT count(*) FROM nhatkyquantri WHERE hanh_dong='XEM_ANH_DOI_CHIEU'"),'2')
 sql("UPDATE yeucaudangkykhuonmat SET tao_luc=now()-interval '15 days' WHERE id=1")
 if(gatewayKey)denyPreview('admin',1,gatewayKey)
 deny('admin',1)
 assert.equal(sql("SELECT face_private.expire_requests()"),'1')
 assert.equal(sql("SELECT face_private.expire_requests()"),'0')
 assert.equal(sql("SELECT count(*) FROM sinhvien WHERE vector_khuon_mat IS NOT NULL"),'1')
 page.once('dialog',d=>d.accept())
 await page.click('#faceRevoke')
 await page.waitForSelector('#faceRevoke',{state:'detached'})
 await page.waitForSelector('#faceForm')
 assert.equal(sql('SELECT count(*) FROM sinhvien WHERE vector_khuon_mat IS NOT NULL'),'0')
 assert.equal(sql("SELECT count(*) FROM nhatkyquantri WHERE hanh_dong='THU_HOI_MAU'"),'1')
 assert.deepEqual(errors,[])
 console.log('Face requests, role scope, review, cleanup and audit OK')
}
