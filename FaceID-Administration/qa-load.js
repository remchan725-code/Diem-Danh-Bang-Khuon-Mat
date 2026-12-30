import assert from 'node:assert/strict'
import {unzipSync,strFromU8} from 'fflate'

// Only called by qa-auth.js with its disposable Docker database and local API.
export async function measureReports({page,sql,password,report,file}){
 assert.equal(new URL(page.url()).hostname,'127.0.0.1')
 page.setDefaultTimeout(60000)
 sql(`DELETE FROM lichsudiemdanh WHERE id=1;
 INSERT INTO sinhvien(ma_sv,ho_ten,lop_id)
 SELECT 'LOAD'||n,'QA '||n,1+(n-1)/50 FROM generate_series(1,100) n;
 INSERT INTO nguoidunghethong(user_id,email,ho_ten,vai_tro)
 SELECT id,email,'QA 1','sinh_vien' FROM auth.users WHERE email='student@example.com';
 UPDATE sinhvien SET user_id=(SELECT id FROM auth.users WHERE email='student@example.com') WHERE ma_sv='LOAD1';
 INSERT INTO cahoc(lop_id,ngay,gio_bat_dau,gio_ket_thuc)
 SELECT l,current_date+10+n,'08:00','09:00'
 FROM generate_series(1,2) l CROSS JOIN generate_series(0,99) n;
 INSERT INTO lichsudiemdanh(ca_hoc_id,sinh_vien_id,trang_thai,dau_gio,cuoi_gio)
 SELECT c.id,s.id,CASE WHEN n=0 THEN 'vang' WHEN n=1 THEN 'tre' ELSE 'co_mat' END,n<>0,n<>0
 FROM cahoc c JOIN sinhvien s ON s.lop_id=c.lop_id
 CROSS JOIN LATERAL (SELECT (c.ngay-current_date)%10 AS n) cycle
 WHERE s.ma_sv LIKE 'LOAD%' AND c.ngay>=current_date+10;`)
 const errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 for(const [role,size] of [['admin',10000],['teacher',5000],['student',100]]){
  const ms={}
  async function measure(name,action){
   const start=performance.now()
   const result=await action()
   ms[name]=Math.round(performance.now()-start)
   console.log(role,name,ms[name],'ms')
   return result
  }
  await page.fill('[type=email]',role+'@example.com')
  await page.fill('[type=password]',password)
  await measure('loginDashboard',async()=>{
   await page.click('.primary')
   await page.waitForSelector('.dashRing')
  })
  const expected=[size*8/10,size/10,size/10].map(String)
  assert.deepEqual(await page.locator('.dashChart .dashLine b').allTextContents(),expected)
  assert.equal(await page.textContent('.dashRing b'),'90%')
  await measure('report',report)
  assert.deepEqual(await page.locator('.reportStats b').allTextContents(),[String(size),...expected,'90%'])
  await measure('nextPage',()=>page.click('#reportNext'))
  assert.ok((await page.innerText('#reportBody')).includes('Trang 2 / '+size/20))
  const csv=await measure('csv',()=>file('csv'))
  const lines=csv.toString().split('\r\n').slice(1)
  assert.equal(lines.length,size)
  const pairs=new Set()
  for(const line of lines){
   const [,day,group,code]=line.match(/^"([^"]+)","08:00","QA([12])","LOAD(\d+)"/)??[]
   assert.ok(day&&Number(code)>=1&&Number(code)<=100)
   assert.equal(group,Number(code)<=50?'1':'2')
   if(role==='teacher')assert.equal(group,'1')
   if(role==='student')assert.equal(code,'1')
   pairs.add(day+'/'+code)
  }
  assert.equal(pairs.size,size)
  const excel=await measure('xlsx',()=>file('xlsx'))
  const xml=strFromU8(unzipSync(excel)['xl/worksheets/sheet2.xml'])
  assert.equal(xml.match(/<row\b/g)?.length,size+1)
  assert.deepEqual(errors,[])
  console.log(JSON.stringify({role,size,ms}))
  await page.click('#logout')
  await page.waitForSelector('[type=email]')
 }
}
