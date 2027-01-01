import assert from 'node:assert/strict'

export async function testSecurity({page,sql,login,password,browser,restUrl,securityApi}){
 sql(`INSERT INTO nguoidunghethong(user_id,email,ho_ten,vai_tro)
 SELECT id,email,'SV QA','sinh_vien' FROM auth.users WHERE email='student@example.com';
 UPDATE sinhvien SET user_id=(SELECT id FROM auth.users WHERE email='student@example.com') WHERE id=1;`)
 await login('admin')
 async function open(role){
  const tab=await browser.newPage({viewport:{width:375,height:812}})
  tab.setDefaultTimeout(8000)
  await tab.goto(page.url())
  await tab.fill('[type=email]',role+'@example.com')
  await tab.fill('[type=password]',password)
  await tab.click('.primary')
  await tab.click('#security')
  await tab.waitForSelector('#secResults tbody tr')
  assert(await tab.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  const rows=await tab.innerText('#secResults')
  assert.ok(rows.includes(role+'@example.com'))
  assert.ok(!rows.includes('admin@example.com'))
  return tab
 }
 async function revoke(tab,button){
  await button.click()
  await tab.click('dialog .primary')
  await tab.waitForSelector('#secResults tbody tr')
 }
 const teacher=await open('teacher'),student=await open('student'),other=await open('teacher')
 assert.equal(await student.locator('#secResults tbody tr').count(),1)
 assert.equal(await other.locator('#secResults tbody tr').count(),2)
 assert.equal(await other.locator('.secWarn').count(),1)
 await page.click('#security')
 await page.waitForSelector('#secResults tbody tr')
 assert.equal(await page.locator('#secResults tbody tr').count(),4)
 const target=role=>page.locator('#secResults tbody tr').filter({hasText:role+'@example.com'}).locator('button')
 const studentId=await target('student').getAttribute('data-revoke')
 const session=tab=>tab.evaluate(()=>JSON.parse(sessionStorage.getItem(Object.keys(sessionStorage).find(k=>k.endsWith('-auth')))))
 const {access_token,refresh_token}=await session(student)
 const teacherToken=(await session(teacher)).access_token
 const api=(jwt,path,method='GET')=>fetch(securityApi+path,{method,headers:{Authorization:'Bearer '+jwt,'X-FaceID-Platform':'Windows'}})
 const face='/yeu-cau-khuon-mat'
 assert.equal((await api(teacherToken,'/lop-hoc')).status,200)
 assert.equal((await api(teacherToken,face+'?review=999')).status,403)
 // Missing form fields must only reach validation for an authorized session.
 assert.equal((await api(access_token,face,'POST')).status,422)
 let token=access_token
 const call=body=>fetch(restUrl+(body?'/rpc/rpc_bao_mat':'/nguoidunghethong?select=ho_ten'),{
  headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},method:body?'POST':'GET',body:JSON.stringify(body)})
 assert.equal((await call()).status,200)
 assert.equal((await call({op:'revoke',target:studentId})).status,409)
 assert.equal((await call({op:'revoke',target:await target('teacher').first().getAttribute('data-revoke')})).status,404)
 const list=await (await call({op:'list'})).json()
 assert.equal(list.total,1)
 assert.doesNotMatch(JSON.stringify(list),/auth_session|teacher@example|admin@example/)
 await teacher.context().setOffline(true)
 await revoke(other,other.locator('[data-revoke]'))
 assert.equal((await api(teacherToken,'/lop-hoc')).status,401)
 assert.equal((await api(teacherToken,face+'?review=999')).status,401)
 await teacher.context().setOffline(false)
 await teacher.waitForSelector('.login')
 await revoke(page,target('student'))
 assert.equal((await api(token,face,'POST')).status,401)
 assert.equal((await call()).status,403)
 assert.equal((await call({op:'list'})).status,403)
 const rotated=await fetch(new URL('/auth/v1/token?grant_type=refresh_token',page.url()),{
  method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({refresh_token})})
 assert.equal(rotated.status,200)
 token=(await rotated.json()).access_token
 assert.equal((await call()).status,403)
 assert.equal((await api(token,face,'POST')).status,401)
 const signIn=async role=>{
  const res=await fetch(new URL('/auth/v1/token?grant_type=password',page.url()),{
   method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:role+'@example.com',password})})
  assert.equal(res.status,200)
  return (await res.json()).access_token
 }
 const desktop=await signIn('teacher')
 assert.equal((await api(desktop,'/lop-hoc')).status,200)
 await other.click('#secRefresh')
 await other.waitForSelector('[data-revoke]')
 assert.equal(await other.locator('.secWarn').count(),2)
 await revoke(other,other.locator('[data-revoke]'))
 assert.equal(sql("SELECT count(*) FROM phiengiangvien WHERE platform='Windows' AND ended_at IS NOT NULL"),'1')
 assert.equal((await api(desktop,'/lop-hoc')).status,401)
 await student.reload()
 await student.waitForSelector('.login')
 await page.selectOption('#secKind','revoke')
 await page.waitForSelector('#secResults tbody tr')
 assert.equal(await page.locator('#secResults tbody tr').count(),3)
 await page.fill('#secSearch input','student')
 await page.press('#secSearch input','Enter')
 await page.waitForSelector('#secResults tbody tr')
 assert.equal(await page.locator('#secResults tbody tr').count(),1)
 assert.match(await page.innerText('#secResults'),/student@example.com/)
 await other.click('#logout')
 await other.waitForSelector('.login')
 assert.equal(sql('select count(*) from phiengiangvien where ended_by=id'),'1')
 const admin=await signIn('admin')
 assert.equal((await api(admin,'/dang-ky-sinh-vien','POST')).status,422)
 await page.click('#security')
 await page.waitForSelector('[data-revoke]')
 await revoke(page,target('admin'))
 assert.equal((await api(admin,'/dang-ky-sinh-vien','POST')).status,401)
 assert.equal((await api(admin,face+'?review=999')).status,401)
 const fresh=await signIn('teacher')
 assert.equal((await api(fresh,'/phien/dang-xuat','POST')).status,200)
 assert.equal((await fetch(restUrl+'/nguoidunghethong?select=ho_ten',{headers:{Authorization:'Bearer '+fresh}})).status,403)
 const authOnly=await signIn('teacher')
 assert.equal((await api(authOnly,'/lop-hoc')).status,200)
 const signedOut=await fetch(new URL('/auth/v1/logout?scope=local',page.url()),{
  method:'POST',headers:{Authorization:'Bearer '+authOnly}})
 assert.ok(signedOut.ok)
 assert.equal((await api(authOnly,'/lop-hoc')).status,401)
 assert.equal((await fetch(restUrl+'/nguoidunghethong?select=ho_ten',{headers:{Authorization:'Bearer '+authOnly}})).status,403)
 const reconnect=await signIn('teacher')
 const devices=async()=> {
  const res=await api(reconnect,'/phien')
  assert.equal(res.status,200)
  return res.json()
 }
 const initial=await devices()
 assert.equal(initial.sessions.length,1)
 assert.equal(initial.events.filter(e=>e.action==='auth_end').length,1)
 assert.equal((await devices()).events.filter(e=>e.action==='auth_end').length,1)
 const live=initial.sessions[0].id
 sql(`UPDATE phiengiangvien SET started_at=now()-interval '100 days',last_seen=now()-interval '24 hours'
      WHERE id='${live}';
      UPDATE phiengiangvien SET started_at=now()-interval '100 days',last_seen=now()-interval '95 days',
        ended_at=now()-interval '90 days' WHERE system_reason='auth_end';
      UPDATE phiengiangvien SET started_at=now()-interval '100 days',last_seen=now()-interval '92 days',
        ended_at=now()-interval '89 days' WHERE id='${studentId}';`)
 const rpc=async kind=>fetch(restUrl+'/rpc/rpc_bao_mat',{method:'POST',
  headers:{Authorization:'Bearer '+reconnect,'Content-Type':'application/json'},body:JSON.stringify({op:'list',kind})})
 assert.equal((await rpc('due')).status,403)
 await page.selectOption('#secKind','idle')
 await page.waitForSelector('#secResults tbody tr')
 assert.match(await page.innerText('#secResults'),/Mất tín hiệu từ 24 giờ/)
 assert.match(await page.innerText('#secPolicy'),/Có 1 phiên đã đóng từ 90 ngày/)
 assert.equal((await devices()).sessions[0].idle,false)
 assert.equal((await devices()).sessions[0].id,live)
 await page.click('#secRefresh')
 await page.getByText('Không có kết quả',{exact:true}).waitFor()
 await page.selectOption('#secKind','due')
 await page.waitForSelector('#secResults tbody tr')
 assert.equal(await page.locator('#secResults tbody tr').count(),1)
 assert.match(await page.innerText('#secResults'),/Phiên Auth đã kết thúc/)
 assert.equal(await page.locator('[data-revoke]').count(),0)
 assert.equal(sql(`SELECT count(*) FROM phiengiangvien WHERE id='${studentId}' AND ended_at IS NOT NULL`),'1')
 const personal=await (await rpc('sessions')).json()
 assert.equal(personal.due,null)
 assert.equal(personal.idle,0)
 assert.equal(personal.maintenance,null)
 assert.match(await page.innerText('#secMaintenance'),/Chưa ghi nhận/)
 assert.equal(sql(`SELECT bool_or(has_function_privilege(r,'faceid_security.maintain()','EXECUTE')
   OR has_table_privilege(r,'faceid_security.maintenance','SELECT'))
   FROM unnest(ARRAY['authenticated','anon']) r`),'f')
 // One due session is both an active Auth record and a reference from another row.
 sql(`UPDATE phiengiangvien SET ended_at=now()-interval '91 days' WHERE id='${studentId}';
      INSERT INTO phiengiangvien(user_id,auth_session,platform,ended_by,ended_at)
      SELECT user_id,gen_random_uuid(),'QA','${studentId}',now() FROM phiengiangvien WHERE id='${studentId}';`)
 const count=()=>sql('SELECT count(*) FROM phiengiangvien')
 const beforeMaintenance=count()
 assert.equal(sql('SELECT faceid_security.maintain()'),'ok')
 const report=()=>JSON.parse(sql('SELECT report FROM faceid_security.maintenance'))
 assert.deepEqual(report(),{closed:0,pending:0,due:2,auth_live:1,referenced:1,held:1})
 const refreshPanel=async pattern=>{
  await page.click('#secRefresh')
  await page.locator('#secMaintenance').filter({hasText:pattern}).waitFor()
 }
 await refreshPanel(/Trong 2 phiên đến hạn, 1 phiên cần giữ lại/)
 assert.match(await page.innerText('#secResults'),/Còn phiên Auth · Có nhật ký tham chiếu/)
 assert.match(await page.innerText('#secResults'),/Chưa thấy ràng buộc/)
 // Simulate an unavailable dependency on the disposable database only.
 assert.equal(sql(`BEGIN;
   ALTER TABLE auth.sessions RENAME TO sessions_qa_unavailable;
   SELECT faceid_security.maintain();
   ALTER TABLE auth.sessions_qa_unavailable RENAME TO sessions;
   COMMIT;`),'failed')
 await refreshPanel(/Bảo trì thất bại/)
 assert.equal(report().held,1)
 assert.equal(sql('SELECT faceid_security.maintain()'),'ok')
 sql("UPDATE faceid_security.maintenance SET success_at=now()-interval '16 minutes'")
 await refreshPanel(/Đã quá 15 phút/)
 assert.equal(count(),beforeMaintenance)
 assert.equal((await (await rpc('sessions')).json()).maintenance,null)
 const resumed=await open('student')
 assert.equal(await resumed.locator('#secMaintenance').count(),0)
 assert.equal(await resumed.locator('#secKind option[value=due]').count(),0)
 const before=(await session(resumed)).access_token
 await resumed.clock.setFixedTime(new Date(Date.now()+70000))
 await resumed.context().setOffline(true)
 await resumed.evaluate(()=>window.dispatchEvent(new Event('online')))
 await resumed.waitForSelector('#sessionLock')
 assert.equal(await resumed.locator('main,dialog').count(),0)
 await resumed.context().setOffline(false)
 await resumed.waitForSelector('.dashRing')
 assert.equal(before===(await session(resumed)).access_token,true)
 console.log('Security OK: 3 roles, FastAPI, Web, refresh, Auth reconciliation, idle recovery, offline lock and retention')
}
