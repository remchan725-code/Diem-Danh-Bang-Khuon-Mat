import {db,demo,clearSession,rememberSession,endRecovery,load,records,save,read} from './data'
import {createIcons,ScanFace,CalendarDays,Search,Pencil,LogOut,RefreshCw,Users,Check,Clock,Minus} from 'lucide'
const icons=()=>createIcons({icons:{ScanFace,CalendarDays,Search,Pencil,LogOut,RefreshCw,Users,Check,Clock,Minus}})
const $=s=>document.querySelector(s)
const main=$('main'), dialog=$('dialog'), toast=$('[role=status]')
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;')
const icon=name=>'<i data-lucide="'+name+'"></i>'
const brand='<strong>'+icon('scan-face')+' FaceID</strong>'
const labels={co_mat:'Có mặt',tre:'Đi trễ',vang:'Vắng'}
let profile,session,rows,user,timer,filter='',query=''
function notice(message){
 toast.textContent=message;toast.hidden=false
 clearTimeout(timer);timer=setTimeout(()=>toast.hidden=true,4500)
}
async function startAuth(){
 const params=new URLSearchParams(location.hash.slice(1))
 if(!params.has('access_token')&&!params.has('error')&&!new URLSearchParams(location.search).has('error')){
  try{
   const {session:active}=await read(db.auth.getSession())
   if(!active)return login()
   user=(await read(db.auth.getUser())).user
   if(!user?.email_confirmed_at||user.id!==active.user.id)throw Error()
   return refresh(undefined,true)
  }catch{
   login()
   notice('Không xác minh được phiên. Hãy đăng nhập lại.')
   return
  }
 }
 history.replaceState(null,'',location.pathname)
 try{
 const access_token=params.get('access_token'),refresh_token=params.get('refresh_token')
 if(!access_token||!refresh_token)throw Error()
 await read(db.auth.setSession({access_token,refresh_token}))
 user=(await read(db.auth.getUser())).user
 if(!user?.email_confirmed_at)throw Error()
 }catch{
 endRecovery(false)
 login()
 notice('Liên kết không hợp lệ hoặc đã hết hạn. Hãy yêu cầu liên kết mới.')
 return
 }
 main.innerHTML=`<form class="login">${brand}<h1>Đặt mật khẩu</h1><b>${esc(user.email)}</b>
 <label>Mật khẩu mới (ít nhất 12 ký tự)<input type="password" minlength="12" required autocomplete="new-password"></label>
 <label>Nhập lại mật khẩu<input type="password" required autocomplete="new-password"></label>
 <button class="primary">Lưu mật khẩu</button></form>`
 icons()
 $('form').onsubmit=async e=>{
 e.preventDefault()
 const [first,second,submit]=e.target.elements
 if(first.value!==second.value)return notice('Hai mật khẩu chưa khớp.')
 submit.disabled=true
 try{
 await read(db.auth.updateUser({password:first.value}))
 endRecovery(true)
 notice('Đã lưu mật khẩu.')
 await refresh(undefined,true)
 }catch{notice('Không lưu được mật khẩu. Kiểm tra mật khẩu hoặc yêu cầu liên kết mới.')}
 finally{submit.disabled=false}
 }
}
function login(){
 const reason=sessionStorage.getItem('faceid-session-message')
 if(reason){sessionStorage.removeItem('faceid-session-message');notice(reason)}
 main.innerHTML=`<form class="login">${brand}<h1>Đăng nhập</h1><p>Hệ thống điểm danh dành cho sinh viên, giảng viên và quản trị viên.</p><label>Email<input type="email" required autocomplete="username"></label><label>Mật khẩu<input type="password" required autocomplete="current-password"></label><label class="remember"><input id="remember" type="checkbox">Ghi nhớ đăng nhập trên máy cá nhân</label><button class="primary">Đăng nhập</button></form>`
 $('form').insertAdjacentHTML('beforeend','<button type="button" id="recover">Gửi liên kết đặt mật khẩu</button>')
 $('#recover').onclick=async e=>{
 const email=$('[type=email]')
 if(!email.reportValidity())return
 const button=e.currentTarget
 button.disabled=true
 try{
 await read(db.auth.resetPasswordForEmail(email.value.trim(),{redirectTo:location.origin+'/'}))
 notice('Nếu tài khoản hợp lệ, hãy kiểm tra hộp thư.')
 }catch{notice('Chưa gửi được thư. Vui lòng thử lại sau.')}
 finally{button.disabled=false}
 }
 icons()
 $('form').onsubmit=async e=>{
 e.preventDefault()
 const [email,password,remember,button]=e.target.elements
 rememberSession(remember.checked)
 button.disabled=true
 try{
 user=(await read(db.auth.signInWithPassword({email:email.value,password:password.value}))).user
 await refresh(undefined,true)
 }catch{notice('Không thể đăng nhập. Kiểm tra tài khoản và kết nối.')}
 finally{button.disabled=false}
 }
}
async function refresh(id,home=false){
 main.innerHTML='<p>Đang tải dữ liệu…</p>'
 try{
 profile=await load(user)
 if(profile.blocked){
  main.innerHTML=`<article><h1>Chưa thể truy cập</h1><p>${esc(profile.blocked)}</p><button id="logout">Đăng xuất</button></article>`
  $('#logout').onclick=logout
  return
 }
 if(!demo)await watchSession(notice)
 if(!demo)profile.sessions.sort((a,b)=>b.ngay.localeCompare(a.ngay)||a.gio_bat_dau.localeCompare(b.gio_bat_dau))
 session=profile.sessions.find(s=>s.id===id)??(profile.student?null:profile.sessions[0])
 rows=!home&&session&&!profile.student?await records(session.id):[]
 render(home)
 }catch(error){
 if(handleDenial(error))return
 main.innerHTML='<p>Không tải được dữ liệu. Kiểm tra quyền truy cập và cấu hình cơ sở dữ liệu.</p><button>Tải lại</button>'
 $('button').onclick=()=>location.reload()
 }
}
const time=t=>t?.slice(0,5)||'—'
const name=r=>r.sinhvien?.ho_ten||'Sinh viên #'+r.sinh_vien_id
import {students} from './students'
import {teachers} from './teachers'
import {accounts} from './accounts'
import {dashboard} from './dashboard'
import {reports} from './reports'
import {faces} from './faces'
import {audit} from './audit'
import {security,watchSession,closeSession,handleDenial} from './security'
import {classroom} from './classroom'
import {schedule,editSession,locked} from './sessions'
async function logout(){
 await closeSession()
 try{await db.auth.signOut({scope:'local'})}finally{clearSession();location.reload()}
}
function staffBook(){
 return `<section><h1>Sổ điểm danh</h1><button id="reload">${icon('refresh-cw')} Làm mới</button></section>
 ${session?`<section class="schedule">${icon('calendar-days')}<select aria-label="Ca học" id="sessions">${profile.sessions.map(s=>`<option value="${s.id}" ${s===session?'selected':''}>${esc(s.lophoc?.ten_lop)} · ${s.ngay.split('-').reverse().join('/')} · ${time(s.gio_bat_dau)} – ${time(s.gio_ket_thuc)} · ${esc(s.phong_hoc)}</option>`).join('')}</select>
 ${profile.move?'<button id="move">'+icon('pencil')+' Dời ca</button>':''}</section>
 <div class="stats">${Object.entries({'':'Bản ghi',...labels}).map(([k,label],i)=>`<button data-filter="${k}">${icon(['users','check','clock','minus'][i])}${label}<em>${rows.filter(r=>!k||r.trang_thai===k).length}</em></button>`).join('')}</div>
 <div class="panel"><section><h2>Danh sách điểm danh</h2><label class="search">${icon('search')}<input type="search" placeholder="Tìm tên hoặc mã sinh viên" aria-label="Tìm sinh viên"></label></section>
 <div class="scroll"><table><thead><tr><th>Sinh viên</th><th>Mã sinh viên</th><th>Đầu giờ</th><th>Cuối giờ</th><th>Trạng thái</th><th></th></tr></thead><tbody></tbody></table></div></div>`:'<p>Chưa có ca học được phân công.</p>'}`
}
function render(home){
 const tabs={classroom:['Lớp học',classroom],schedule:['Ca học',schedule],students:['Sinh viên',students],teachers:['Giảng viên',teachers]}
 const visible=profile.student?['schedule']:['classroom','schedule','students']
 if(profile.admin){
  tabs.accounts=['Tài khoản',accounts]
  visible.push('teachers','accounts')
 }
 if(!profile.student){
  tabs.audit=['Nhật ký',audit]
  visible.push('audit')
 }
 tabs.reports=['Thống kê',reports]
 visible.push('reports')
 if(!demo){
  tabs.faces=['Khuôn mặt',faces]
  visible.push('faces')
  tabs.security=['Bảo mật',security]
  visible.push('security')
 }
 filter=query=''
 main.innerHTML=`<header>${brand}<span>${demo?'Dữ liệu mẫu':profile.admin?'Quản trị viên':profile.student?'Sinh viên':'Giảng viên'}</span><b>${esc(profile.ho_ten)}</b>
 ${demo?'':'<button id="sync">Đồng bộ email</button><button id="logout">Đăng xuất</button>'}</header>
 <nav><button id="dashboard" aria-pressed="${home}">Tổng quan</button><button id="book" aria-pressed="${!home}">${profile.student?'Điểm danh của tôi':'Sổ điểm danh'}</button>
 ${visible.map(id=>`<button id="${id}">${tabs[id][0]}</button>`).join('')}</nav>
 <article>${home||profile.student?'':staffBook()}</article>`
 $('#dashboard').onclick=()=>refresh(undefined,true)
 $('#book').onclick=()=>refresh(profile.student?undefined:session?.id)
 for(const id of visible){
  const show=tabs[id][1]
  $('#'+id).onclick=()=>{
   document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-pressed',b.id===id))
   $('article').replaceWith(document.createElement('article'))
   show({esc,notice,dialog,userId:user?.id,student:profile.student,admin:profile.admin,move:profile.move,openBook:refresh})
  }
 }
 if(home)dashboard({esc,userId:user?.id,student:profile.student,admin:profile.admin,openBook:refresh},profile)
 else if(profile.student)personalBook()
 else $('#reload').onclick=()=>refresh(session?.id)
 if(!demo){
 $('#logout').onclick=logout
 $('#sync').onclick=async()=>{
 try{
 const result=await read(db.rpc('sync_auth_user_email'))
 if(typeof result!=='boolean')throw Error()
 notice(result?'Đã cập nhật email':'Không có email được cập nhật')
 }catch{notice('Không thể đồng bộ email')}
 }
 }
 icons()
 if(home||profile.student||!session)return
 $('#sessions').onchange=e=>refresh(Number(e.target.value))
 if($('#move')){
  $('#move').disabled=!!locked(session)
  $('#move').title=locked(session)
  $('#move').onclick=()=>editSession({esc,notice,dialog},profile.sessions,[],session,()=>refresh(session.id))
 }
 $('input').oninput=e=>{query=e.target.value.trim().toLowerCase();table()}
 document.querySelectorAll('[data-filter]').forEach(b=>b.onclick=()=>{filter=b.dataset.filter;table()})
 table()
}
function personalBook(){
 const {student,classes,history,sessions}=profile
 const bySession=new Map(history.map(r=>[r.ca_hoc_id,r]))
 $('article').innerHTML=`<section><h1>Điểm danh của tôi</h1><button id="reload">Làm mới</button></section>
 <p><b>${esc(student.ma_sv)}</b> · Khóa ${esc(student.khoa||'—')} · ${student.co_vector_khuon_mat?'Đã đăng ký':'Chưa đăng ký'} khuôn mặt</p>
 <section class="schedule"><select id="myClass" aria-label="Lớp học phần"><option value="">Tất cả lớp (${classes.length})</option>
 ${classes.map(c=>`<option value="${c.id}">${esc(c.ten_lop)}</option>`).join('')}</select>
 ${session?'<button id="allSessions">Xem tất cả ca</button>':''}</section>
 <div class="stats" id="myStats"></div>
 <div class="panel"><div class="scroll"><table><thead><tr><th>Lớp học phần</th><th>Ngày học</th><th>Giờ học</th><th>Đầu giờ</th><th>Cuối giờ</th><th>Trạng thái</th></tr></thead><tbody></tbody></table></div></div>
 <p>Chỉ tính những ca đã có bản ghi. Ca chưa ghi nhận không tự động tính vắng.</p>`
 function draw(selected){
  const group=$('#myClass').value
  const list=sessions.filter(s=>(!selected||s.id===selected.id)&&(!group||s.lop_id===Number(group)))
  const entries=list.map(s=>bySession.get(s.id)).filter(Boolean)
  $('#myStats').innerHTML=Object.entries({'':'Bản ghi',...labels}).map(([key,title])=>
   `<section class="panel">${title}<em>${entries.filter(r=>!key||r.trang_thai===key).length}</em></section>`).join('')
  $('tbody').innerHTML=list.map(s=>{
   const r=bySession.get(s.id)
   const mark=value=>value?'Đã ghi nhận':'—'
   return `<tr><td>${esc(s.lophoc?.ten_lop)}</td><td>${s.ngay.split('-').reverse().join('/')}</td>
    <td>${time(s.gio_bat_dau)} – ${time(s.gio_ket_thuc)}</td><td>${mark(r?.dau_gio)}</td><td>${mark(r?.cuoi_gio)}</td>
    <td>${r?`<span class="${esc(r.trang_thai)}">${labels[r.trang_thai]??'Chưa xác định'}</span>`:'Chưa ghi nhận'}</td></tr>`
  }).join('')||'<tr><td colspan="6">Chưa có ca học.</td></tr>'
 }
 $('#reload').onclick=()=>refresh(session?.id)
 if(session){
  $('#myClass').value=session.lop_id
  $('#allSessions').onclick=()=>refresh()
 }
 $('#myClass').onchange=()=>{session=null;$('#allSessions')?.remove();draw()}
 draw(session)
}
function table(){
 document.querySelectorAll('[data-filter]').forEach(b=>b.setAttribute('aria-pressed',filter===b.dataset.filter))
 const mark=yes=>yes?'<span class="tick" aria-label="Đã ghi nhận">✓</span>':'—'
 $('tbody').innerHTML=rows.filter(r=>(!filter||filter===r.trang_thai)&&(name(r)+' '+(r.sinhvien?.ma_sv??'')).toLowerCase().includes(query)).map(r=>`<tr><td><b>${esc(name(r))}</b></td><td>${esc(r.sinhvien?.ma_sv||'—')}</td><td>${mark(r.dau_gio)}</td><td>${mark(r.cuoi_gio)}</td><td><span class="${r.trang_thai}">${labels[r.trang_thai]}</span></td><td>${profile.edit?`<button data-id="${r.id}" aria-label="Sửa ${esc(name(r))}">${icon('pencil')}</button>`:''}</td></tr>`).join('')||'<tr><td colspan="6">Không có bản ghi phù hợp.</td></tr>'
 document.querySelectorAll('[data-id]').forEach(b=>b.onclick=()=>openForm(rows.find(r=>r.id===Number(b.dataset.id))))
 icons()
}
function openForm(row){
 dialog.innerHTML=`<form><h2>${esc(name(row))}</h2>
 <label>Trạng thái<select name="trang_thai">${Object.entries(labels).map(([k,v])=>`<option value="${k}" ${row.trang_thai===k?'selected':''} ${k!=='vang'&&!(row.dau_gio&&row.cuoi_gio)?'disabled':''}>${v}</option>`).join('')}</select></label>
 <label>Lý do<input name="reason" required pattern=".*\\S.*"></label><small></small><section><button type="button">Hủy</button><button class="primary">Lưu thay đổi</button></section></form>`
 dialog.showModal()
 $('dialog button').onclick=()=>dialog.close()
 dialog.oncancel=e=>{if($('.primary').disabled)e.preventDefault()}
 $('dialog form').onsubmit=async e=>{
 e.preventDefault()
 const {reason,...fields}=Object.fromEntries(new FormData(e.target))
 const buttons=dialog.querySelectorAll('button')
 buttons.forEach(b=>b.disabled=true)
 try{
 const changed=await save(row,fields,reason.trim())
 dialog.close()
 notice(changed?(demo?'Đã cập nhật dữ liệu mẫu':'Đã lưu thay đổi'):'Dữ liệu không thay đổi')
 await refresh(session.id)
 }catch(error){
 $('small').textContent=({'42501':'Bạn không có quyền thao tác.','22023':'Kiểm tra dữ liệu. Chỉ sửa sau khi chốt đủ hai lượt.'})[error.code]||'Chưa xác minh được kết quả. Tải lại trước khi thử lại.'
 }finally{buttons.forEach(b=>b.disabled=false)}
 }
}
if(demo)refresh(undefined,true)
else if(db){
 db.auth.onAuthStateChange((event,active)=>{
  if(profile&&(event==='SIGNED_OUT'||(active&&active.user.id!==user?.id)))location.reload()
 })
 startAuth()
}
else main.textContent='Thiếu URL hoặc khóa công khai Supabase.'

