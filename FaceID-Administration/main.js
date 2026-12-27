import {db,demo,load,records,save,read} from './data'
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
 if(!params.has('access_token')&&!params.has('error')&&!new URLSearchParams(location.search).has('error'))return login()
 history.replaceState(null,'',location.pathname)
 try{
 const access_token=params.get('access_token'),refresh_token=params.get('refresh_token')
 if(!access_token||!refresh_token)throw Error()
 await read(db.auth.setSession({access_token,refresh_token}))
 user=(await read(db.auth.getUser())).user
 if(!user?.email_confirmed_at)throw Error()
 }catch{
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
 notice('Đã lưu mật khẩu.')
 await refresh()
 }catch{notice('Không lưu được mật khẩu. Kiểm tra mật khẩu hoặc yêu cầu liên kết mới.')}
 finally{submit.disabled=false}
 }
}
function login(){
 main.innerHTML=`<form class="login">${brand}<h1>Đăng nhập</h1><label>Email<input type="email" required autocomplete="username"></label><label>Mật khẩu<input type="password" required autocomplete="current-password"></label><button class="primary">Đăng nhập</button></form>`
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
 const [email,password,button]=e.target.elements
 button.disabled=true
 try{
 user=(await read(db.auth.signInWithPassword({email:email.value,password:password.value}))).user
 await refresh()
 }catch{notice('Không thể đăng nhập. Kiểm tra tài khoản và kết nối.')}
 finally{button.disabled=false}
 }
}
async function refresh(id){
 main.innerHTML='<p>Đang tải dữ liệu…</p>'
 try{
 profile=await load(user)
 profile.sessions.sort((a,b)=>b.ngay.localeCompare(a.ngay)||a.gio_bat_dau.localeCompare(b.gio_bat_dau))
 session=profile.sessions.find(s=>s.id===id)??profile.sessions[0]
 rows=session?await records(session.id):[]
 render()
 }catch{
 main.innerHTML='<p>Không tải được dữ liệu. Kiểm tra quyền truy cập và cấu hình cơ sở dữ liệu.</p><button>Tải lại</button>'
 $('button').onclick=()=>location.reload()
 }
}
const time=t=>t?.slice(0,5)||'—'
const name=r=>r.sinhvien?.ho_ten||'Sinh viên #'+r.sinh_vien_id
import {students} from './students'
import {teachers} from './teachers'
import {classroom} from './classroom'
function render(){
 filter=query=''
 main.innerHTML=`<header>${brand}<span>${demo?'Dữ liệu mẫu':profile.admin?'Quản trị viên':'Giảng viên'}</span><b>${esc(profile.ho_ten)}</b>
 ${demo?'':'<button id="sync">Đồng bộ email</button><button id="logout">Đăng xuất</button>'}</header>
 <article><section><h1>Sổ điểm danh</h1><button id="reload">${icon('refresh-cw')} Làm mới</button></section>
 ${session?`<section class="schedule">${icon('calendar-days')}<select aria-label="Ca học" id="sessions">${profile.sessions.map(s=>`<option value="${s.id}" ${s===session?'selected':''}>${esc(s.lophoc?.ten_lop)} · ${s.ngay.split('-').reverse().join('/')} · ${time(s.gio_bat_dau)} – ${time(s.gio_ket_thuc)} · ${esc(s.phong_hoc)}</option>`).join('')}</select>
 ${profile.move?'<button id="move">'+icon('pencil')+' Dời ca</button>':''}</section>
 <div class="stats">${Object.entries({'':'Bản ghi',...labels}).map(([k,label],i)=>`<button data-filter="${k}">${icon(['users','check','clock','minus'][i])}${label}<em>${rows.filter(r=>!k||r.trang_thai===k).length}</em></button>`).join('')}</div>
 <div class="panel"><section><h2>Danh sách điểm danh</h2><label class="search">${icon('search')}<input type="search" placeholder="Tìm tên hoặc mã sinh viên" aria-label="Tìm sinh viên"></label></section>
 <div class="scroll"><table><thead><tr><th>Sinh viên</th><th>Mã sinh viên</th><th>Đầu giờ</th><th>Cuối giờ</th><th>Trạng thái</th><th></th></tr></thead><tbody></tbody></table></div></div>`:'<p>Chưa có ca học được phân công.</p>'}</article>`
 {
 $('article').insertAdjacentHTML('beforebegin','<nav><button aria-pressed="true">Sổ điểm danh</button><button id="classroom">Lớp học</button><button id="students">Sinh viên</button></nav>')
 $('nav button').onclick=()=>refresh(session?.id)
 if(profile.admin)$('nav').insertAdjacentHTML('beforeend','<button id="teachers">Giảng viên</button>')
 for(const [id,show] of Object.entries(profile.admin?{students,teachers,classroom}:{students,classroom})){
  $('#'+id).onclick=()=>{
   document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-pressed',b.id===id))
   $('article').replaceWith(document.createElement('article'))
   show({esc,notice,dialog,admin:profile.admin})
  }
 }
 }
 $('#reload').onclick=()=>refresh(session?.id)
 if(!demo){
 $('#logout').onclick=async()=>{try{await db.auth.signOut({scope:'local'})}finally{location.reload()}}
 $('#sync').onclick=async()=>{
 try{
 const result=await read(db.rpc('sync_auth_user_email'))
 if(typeof result!=='boolean')throw Error()
 notice(result?'Đã cập nhật email':'Không có email được cập nhật')
 }catch{notice('Không thể đồng bộ email')}
 }
 }
 icons()
 if(!session)return
 $('#sessions').onchange=e=>refresh(Number(e.target.value))
 if($('#move'))$('#move').onclick=()=>openForm(session,true)
 $('input').oninput=e=>{query=e.target.value.trim().toLowerCase();table()}
 document.querySelectorAll('[data-filter]').forEach(b=>b.onclick=()=>{filter=b.dataset.filter;table()})
 table()
}
function table(){
 document.querySelectorAll('[data-filter]').forEach(b=>b.setAttribute('aria-pressed',filter===b.dataset.filter))
 const mark=yes=>yes?'<span class="tick" aria-label="Đã ghi nhận">✓</span>':'—'
 $('tbody').innerHTML=rows.filter(r=>(!filter||filter===r.trang_thai)&&(name(r)+' '+(r.sinhvien?.ma_sv??'')).toLowerCase().includes(query)).map(r=>`<tr><td><b>${esc(name(r))}</b></td><td>${esc(r.sinhvien?.ma_sv||'—')}</td><td>${mark(r.dau_gio)}</td><td>${mark(r.cuoi_gio)}</td><td><span class="${r.trang_thai}">${labels[r.trang_thai]}</span></td><td>${profile.edit?`<button data-id="${r.id}" aria-label="Sửa ${esc(name(r))}">${icon('pencil')}</button>`:''}</td></tr>`).join('')||'<tr><td colspan="6">Không có bản ghi phù hợp.</td></tr>'
 document.querySelectorAll('[data-id]').forEach(b=>b.onclick=()=>openForm(rows.find(r=>r.id===Number(b.dataset.id)),false))
 icons()
}
function openForm(row,move){
 dialog.innerHTML=`<form><h2>${move?'Dời ca học':esc(name(row))}</h2>
 ${move?`<label>Ngày<input required name="ngay" type="date" value="${row.ngay}"></label>${['gio_bat_dau','gio_ket_thuc'].map((k,i)=>`<label>${i?'Kết thúc':'Bắt đầu'}<input required name="${k}" type="time" step="any" value="${row[k]||''}"></label>`).join('')}`:
 `<label>Trạng thái<select name="trang_thai">${Object.entries(labels).map(([k,v])=>`<option value="${k}" ${row.trang_thai===k?'selected':''} ${k!=='vang'&&!(row.dau_gio&&row.cuoi_gio)?'disabled':''}>${v}</option>`).join('')}</select></label>`}
 <label>Lý do<input name="reason" required pattern=".*\\S.*"></label><small></small><section><button type="button">Hủy</button><button class="primary">Lưu thay đổi</button></section></form>`
 dialog.showModal()
 $('dialog button').onclick=()=>dialog.close()
 dialog.oncancel=e=>{if($('.primary').disabled)e.preventDefault()}
 $('dialog form').onsubmit=async e=>{
 e.preventDefault()
 const {reason,...fields}=Object.fromEntries(new FormData(e.target))
 if(move&&fields.gio_bat_dau>=fields.gio_ket_thuc){$('small').textContent='Giờ kết thúc phải sau giờ bắt đầu.';return}
 const buttons=dialog.querySelectorAll('button')
 buttons.forEach(b=>b.disabled=true)
 try{
 const changed=await save(row,fields,reason.trim())
 dialog.close()
 notice(changed?(demo?'Đã cập nhật dữ liệu mẫu':'Đã lưu thay đổi'):'Dữ liệu không thay đổi')
 await refresh(session.id)
 }catch(error){
 $('small').textContent=({'42501':'Bạn không có quyền thao tác.','22023':'Kiểm tra dữ liệu. Chỉ dời ca chưa mở và chưa có lịch sử, chỉ sửa sau khi chốt đủ hai lượt.','23505':'Lịch bị trùng.'})[error.code]||'Chưa xác minh được kết quả. Tải lại trước khi thử lại.'
 }finally{buttons.forEach(b=>b.disabled=false)}
 }
}
if(demo)refresh()
else if(db)startAuth()
else main.textContent='Thiếu URL hoặc khóa công khai Supabase.'

