import {db,clearSession,read} from './data'
import './security.css'

const device=['Android','iOS','Windows','macOS','Linux'].find((_,i)=>
 [/Android/,/iPhone|iPad|iPod/,/Windows/,/Macintosh/,/Linux/][i].test(navigator.userAgent))
const request=(op,args={})=>read(db.rpc('rpc_bao_mat',{op,device,...args}).abortSignal(AbortSignal.timeout(8000)))
let timer,lastOK,warned=false,checking=false,closing=false

function end(message){
 if(closing)return
 closing=true
 clearInterval(timer)
 clearSession()
 document.querySelector('dialog')?.close()
 document.querySelector('main')?.replaceChildren()
 sessionStorage.setItem('faceid-session-message',message)
 location.replace(location.pathname)
}
export function handleDenial(error){
 if(!['FACEID_SESSION_ENDED','FACEID_ACCOUNT_DISABLED'].includes(error?.message)&&error?.code!=='PGRST301')return false
 end('Phiên đã kết thúc hoặc quyền truy cập đã thay đổi. Hãy đăng nhập lại.')
 return true
}
export async function closeSession(){
 closing=true
 clearInterval(timer)
 try{await request('logout')}catch{/* Always clear the local session. */}
}
export async function watchSession(notice){
 if(timer)return
 let locked=false
 function lock(){
  if(locked||closing)return
  locked=true
  document.querySelector('#stopCamera')?.click()
  document.querySelector('dialog')?.close()
  const panel=document.createElement('article')
  panel.id='sessionLock'
  panel.innerHTML='<h1>Đã khóa màn hình</h1><p>Chưa thể xác minh phiên. Hệ thống sẽ kiểm tra lại khi có mạng.</p><section><button>Thử lại</button><button>Đăng xuất trên máy này</button></section>'
  const [retry,leave]=panel.querySelectorAll('button')
  retry.onclick=check
  leave.onclick=()=>end('Đã đăng xuất trên máy này.')
  document.body.replaceChildren(panel)
  retry.focus()
 }
 function update(result){
  lastOK=Date.now()
  if(result.concurrent&&!warned)notice('Có phiên khác vừa hoạt động. Hãy kiểm tra mục Bảo mật.')
  warned=result.concurrent
 }
 update(await request('check'))
 async function check(){
  if(closing||checking)return
  checking=true
  try{
   const result=await request('check')
   if(closing)return
   if(locked){location.reload();return}
   update(result)
  }
  catch(error){
   if(!handleDenial(error)&&Date.now()-lastOK>=60000)lock()
  }finally{checking=false}
 }
 timer=setInterval(check,15000)
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)check()})
 window.addEventListener('online',check)
}

const roles={dev_admin:'Quản trị viên',giang_vien:'Giảng viên',sinh_vien:'Sinh viên'}
const events={login:'Mở phiên',logout:'Đăng xuất',revoke:'Thu hồi',auth_end:'Phiên Auth đã kết thúc'}
const date=new Intl.DateTimeFormat('vi-VN',{dateStyle:'short',timeStyle:'medium',timeZone:'Asia/Ho_Chi_Minh'})
function maintenanceMessage(state){
 if(!state)return 'Chưa ghi nhận lượt bảo trì nào. Kiểm tra lịch chạy trên máy chủ.'
 const time=value=>date.format(new Date(value))
 const lines=[]
 if(state.error)lines.push(`Bảo trì thất bại lúc ${time(state.attempted)} (mã ${state.error}).`)
 if(!state.success)return lines.join(' ')+' Chưa có báo cáo thành công.'
 if(state.stale)lines.push('Đã quá 15 phút chưa có lượt thành công.')
 const r=state.report
 lines.push(`Lần thành công gần nhất lúc ${time(state.success)} (giờ Việt Nam). Đã đóng ${r.closed} phiên không còn trong Auth.`)
 if(r.pending)lines.push(`Còn ${r.pending} phiên chờ đối soát lại.`)
 lines.push(`Trong ${r.due} phiên đến hạn, ${r.held} phiên cần giữ lại. Có ${r.auth_live} phiên còn trong Auth và ${r.referenced} phiên được nhật ký khác tham chiếu. Hai nhóm có thể trùng nhau.`)
 return lines.join(' ')
}

export function security({esc,notice,dialog,admin}){
 const root=document.querySelector('article')
 root.className='security'
 root.innerHTML=`<section><h1>${admin?'Bảo mật hệ thống':'Bảo mật tài khoản'}</h1><button id="secRefresh">Làm mới</button></section>
 <div class="secStats"></div>
 <p id="secPolicy"></p>
 ${admin?'<aside id="secMaintenance" hidden><b>Bảo trì tự động</b><p></p></aside>':''}
 <p>Cảnh báo khi mở phiên trong lúc một phiên khác của cùng tài khoản vừa hoạt động trong 2 phút qua. Hai phiên có thể cùng trên một máy.</p>
 <div class="panel">
 <form id="secSearch"><select id="secKind" aria-label="Loại hoạt động">
 <option value="sessions">Phiên chưa đóng</option><option value="all">Toàn bộ nhật ký</option>
 <option value="alert">Cảnh báo</option><option value="login">Mở phiên</option>
 <option value="idle">Mất tín hiệu từ 24 giờ</option><option value="auth_end">Phiên Auth đã kết thúc</option>
 <option value="logout">Đăng xuất</option><option value="revoke">Thu hồi</option>
 ${admin?'<option value="due">Nhật ký đến hạn</option>':''}</select>
 <input type="search" aria-label="Tìm phiên" placeholder="Tên, email, thiết bị hoặc mã phiên" maxlength="100"><button>Tìm</button></form>
 <div class="scroll" id="secResults"></div>
 <section><span id="secCount" aria-live="polite"></span><button id="secPrev">Trước</button><button id="secNext">Sau</button></section></div>`
 const $=s=>root.querySelector(s)
 let page=0,seq=0,term=''
 function row(r){
  const reasons=[r.hold?.auth&&'Còn phiên Auth',r.hold?.reference&&'Có nhật ký tham chiếu'].filter(Boolean)
  const hold=r.hold?'<small class="secWarn">'+(reasons.join(' · ')||'Chưa thấy ràng buộc')+'</small>':''
  const status=r.action==='sessions'?(r.idle?'<strong class="secWarn">Mất tín hiệu từ 24 giờ</strong>':r.recent?'Vừa hoạt động':'Chưa có tín hiệu mới'):events[r.action]
  return `<tr><td><b>${esc(r.name)}</b><small>${esc(r.email)}${roles[r.role]?' · '+roles[r.role]:''}</small></td>
  <td>${esc(r.platform)}<small>${esc(r.id.slice(0,8))}${r.current?' · Phiên này':''}</small></td>
  <td>${status}${r.actor?' · '+esc(r.actor):''}${hold}${r.alert&&['login','sessions'].includes(r.action)?'<small class="secWarn">Có phiên đồng thời khi mở</small>':''}</td>
  <td>${date.format(new Date(r.at))}</td>
  <td>${!r.current&&r.action==='sessions'?' <button data-revoke="'+esc(r.id)+'">Thu hồi</button>':''}</td></tr>`
 }
 async function load(){
  const id=++seq,kind=$('#secKind').value
  $('#secResults').replaceChildren()
  if(admin)$('#secMaintenance').hidden=true
  $('#secCount').textContent='Đang tải…'
  $('#secPrev').disabled=$('#secNext').disabled=true
  try{
   const data=await request('list',{kind,term,page_no:page})
   if(id!==seq||!root.isConnected)return
   if(!data.rows.length&&page){page=0;return load()}
   if(admin){
    const panel=$('#secMaintenance')
    panel.querySelector('p').textContent=maintenanceMessage(data.maintenance)
    panel.classList.toggle('attention',!data.maintenance||!!data.maintenance.error||
     data.maintenance.stale||!!data.maintenance.report?.pending)
    panel.hidden=false
   }
   $('.secStats').innerHTML=`<div>Hoạt động · 2 phút<b>${data.recent}</b></div><div>Mất tín hiệu ≥ 24 giờ<b>${data.idle}</b></div><div>Mở đồng thời · 24 giờ<b>${data.alerts}</b></div><div>Thu hồi · 24 giờ<b>${data.revoked}</b></div>`
   $('#secPolicy').textContent='Phiên mất tín hiệu vẫn có thể kết nối lại nếu còn quyền.'+
    (admin?` Có ${data.due} phiên đã đóng từ ${data.retention_days} ngày trở lên. Chọn “Nhật ký đến hạn” để xem. Hệ thống chưa tự xóa dữ liệu.`:'')
   $('#secResults').innerHTML=data.rows.length?`<table><thead><tr><th>Tài khoản</th><th>Thiết bị</th><th>Hoạt động</th><th>${kind==='sessions'?'Lần cuối':'Thời điểm'} (VN)</th><th></th></tr></thead><tbody>${data.rows.map(row).join('')}</tbody></table>`:''
   $('#secCount').textContent=data.total?`${page*15+1}–${page*15+data.rows.length} / ${data.total}`:'Không có kết quả'
   $('#secPrev').disabled=!page
   $('#secNext').disabled=(page+1)*15>=data.total
   root.querySelectorAll('[data-revoke]').forEach(b=>b.onclick=()=>confirmClose(data.rows.find(r=>r.id===b.dataset.revoke)))
  }catch(error){
   if(!handleDenial(error)&&id===seq)$('#secCount').textContent='Không tải được phiên. Hãy thử lại.'
  }
 }
 function confirmClose(r){
  dialog.innerHTML=`<h2>Thu hồi phiên?</h2><p>${esc(r.email)} · ${esc(r.platform)} · ${esc(r.id.slice(0,8))}</p><p>Phiên này sẽ mất quyền truy cập dữ liệu điểm danh. Chủ tài khoản có thể đăng nhập lại.</p><section><button>Hủy</button><button class="primary">Thu hồi</button></section>`
  dialog.querySelector('button').onclick=()=>dialog.close()
  dialog.querySelector('.primary').onclick=async()=>{
   dialog.close()
   try{await request('revoke',{target:r.id});notice('Đã thu hồi phiên.')}
   catch(error){if(!handleDenial(error))notice('Chưa thể thu hồi. Hãy kiểm tra lại danh sách.')}
   if(root.isConnected)load()
  }
  dialog.showModal()
 }
 $('#secSearch').onsubmit=e=>{e.preventDefault();page=0;term=$('#secSearch input').value.trim();load()}
 $('#secKind').onchange=()=>$('#secSearch').requestSubmit()
 $('#secRefresh').onclick=load
 $('#secPrev').onclick=()=>{page--;load()}
 $('#secNext').onclick=()=>{page++;load()}
 load()
}
