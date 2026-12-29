import {db,demo,pages,read} from './data'

const roles={dev_admin:'Quản trị viên',giang_vien:'Giảng viên',sinh_vien:'Sinh viên'}
const actions={LIEN_KET_SV:'Liên kết sinh viên',SUA_TEN_TK:'Sửa tên tài khoản',KHOA_TK:'Khóa',MO_TK:'Mở khóa'}

export async function accounts(ctx,term=''){
 const {admin,esc,dialog,userId,notice}=ctx
 const root=document.querySelector('article')
 const $=s=>root.querySelector(s)
 root.className='directory accounts'
 if(!admin||demo){
  root.textContent='Cần đăng nhập bằng tài khoản quản trị viên trên Supabase.'
  return
 }
 root.textContent='Đang tải tài khoản…'
 let users,students
 try{
  ;[users,students]=await Promise.all([
   pages('nguoidunghethong','user_id,email,ho_ten,vai_tro,is_active,created_at',q=>q,'user_id'),
   pages('v_sinh_vien_an_toan','id,ma_sv,ho_ten,user_id')
  ])
 }catch{
  root.textContent='Không tải được tài khoản. Chọn lại tab Tài khoản để thử lại.'
  return
 }
 if(!root.isConnected)return
 const linked=new Map(students.filter(s=>s.user_id).map(s=>[s.user_id,s]))
 const available=students.filter(s=>!s.user_id)
 root.innerHTML=`<section><h1>Tài khoản</h1><button class="primary" id="linkStudent">Liên kết sinh viên</button></section>
 <details><summary>Hướng dẫn cấp tài khoản</summary>
 Mời người dùng trong Supabase Authentication → Users. Sau khi họ xác nhận email, đối chiếu danh tính và sao chép UUID.
 Với sinh viên, chọn hồ sơ có sẵn bên dưới. Với giảng viên, mở tab Giảng viên. Không yêu cầu người dùng gửi mật khẩu.</details>
 <div class="panel"><section><input type="search" aria-label="Tìm tài khoản" placeholder="Tên, email, vai trò hoặc mã SV"><b></b></section>
 <div id="accountList"></div></div>`
 const search=$('input')
 search.value=term
 function draw(){
  const query=search.value.trim().toLowerCase()
  let count=0
  $('#accountList').innerHTML=users.map((u,i)=>{
   const student=linked.get(u.user_id)
   if(![u.ho_ten,u.email,roles[u.vai_tro],student?.ma_sv,u.user_id].join(' ').toLowerCase().includes(query))return ''
   count++
   const button=action=>`<button data-account="${i}" data-action="${action}">${actions[action]}</button>`
   return `<div class="teacherRow">
    <div><b>${esc(u.ho_ten)}</b><div>${esc(u.email)}</div><div>Tạo ngày ${new Date(u.created_at).toLocaleDateString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'})}</div></div>
    <div>${roles[u.vai_tro]}<span class="${u.is_active?'co_mat':'vang'}">${u.is_active?'Hoạt động':'Đã khóa'}</span>
    ${u.vai_tro==='sinh_vien'?`<div>${esc(student?.ma_sv||'Chưa liên kết')}</div>`:''}</div>
    <div>${u.user_id===userId?'Tài khoản của bạn':
     (u.vai_tro==='sinh_vien'&&!student&&u.is_active?button('LIEN_KET_SV'):'')+
     button('SUA_TEN_TK')+button(u.is_active?'KHOA_TK':'MO_TK')}</div></div>`
  }).join('')||'<p>Không tìm thấy tài khoản.</p>'
  $('.panel b').textContent=count+' tài khoản'
 }
 search.oninput=draw
 $('#linkStudent').onclick=()=>open('LIEN_KET_SV')
 $('#accountList').onclick=e=>{
  const {action,account}=e.target.dataset
  if(action)open(action,users[account])
 }
 draw()
 function open(action,u){
  const link=action==='LIEN_KET_SV'
  if(link&&!available.length)return notice('Chưa có hồ sơ trống. Hãy kiểm tra tab Sinh viên.')
  dialog.innerHTML=`<form id="accountForm"><h2>${actions[action]}</h2>
   ${link?`<label>UUID Supabase Auth<input name="p_user_id" required maxlength="36" value="${esc(u?.user_id)}" ${u?'readonly':''}></label>
   <label>Email đã xác nhận<input type="email" name="p_email" required value="${esc(u?.email)}"></label>
   <label>Hồ sơ sinh viên<select name="p_student_id" required><option value="">Chọn mã và họ tên</option>
   ${available.map(s=>`<option value="${s.id}">${esc(s.ma_sv)} · ${esc(s.ho_ten)}</option>`).join('')}</select></label>
   <label><input type="checkbox" required> Tôi đã đối chiếu chủ tài khoản với hồ sơ này và xác nhận cấp quyền xem điểm danh cá nhân.</label>`:
   `<div>${esc(u.ho_ten)} · ${esc(u.email)} · ${roles[u.vai_tro]}</div>
   ${action==='SUA_TEN_TK'?`<label>Tên hiển thị<input name="p_name" required maxlength="150" value="${esc(u.ho_ten)}"></label>Hồ sơ sinh viên giữ nguyên tên gốc.`:
    action==='KHOA_TK'?'Ngừng quyền truy cập hệ thống điểm danh. Dữ liệu vẫn được giữ lại.':'Khôi phục quyền truy cập theo vai trò hiện tại.'}`}
   <small role="alert"></small><section><button type="button">Hủy</button><button class="primary">Xác nhận</button></section></form>`
  const form=dialog.querySelector('form')
  const cancel=form.querySelector('button')
  cancel.onclick=()=>dialog.close()
  dialog.oncancel=e=>{if(cancel.disabled)e.preventDefault()}
  form.onsubmit=async e=>{
   e.preventDefault()
   const params={p_action:action,p_user_id:u?.user_id}
   for(const [key,value] of new FormData(form))params[key]=key==='p_student_id'?Number(value):value.trim()
   for(const c of form.elements)c.disabled=true
   try{
    const changed=await read(db.rpc('rpc_quan_ly_tai_khoan',params))
    if(typeof changed!=='boolean')throw Error()
    dialog.close()
    notice(changed?'Đã lưu tài khoản':'Tài khoản không thay đổi')
    await accounts(ctx,link?'':search.value)
   }catch(err){
    form.querySelector('small').textContent=({
     '42501':'Không được phép thay đổi tài khoản này.',
     '22P02':'UUID không đúng định dạng.',
     '22023':'Kiểm tra lại tên hiển thị.',
     '23505':'Hồ sơ, tài khoản hoặc email đã được liên kết. Tải lại danh sách.',
     PT409:'Kiểm tra vai trò, email và trạng thái hoạt động của tài khoản.',
     PT422:'Kiểm tra UUID, email và tình trạng xác nhận trong Supabase Auth.',
     P0002:'Không tìm thấy tài khoản. Tải lại danh sách.'
    })[err.code]||'Chưa xác minh được kết quả. Chọn lại tab Tài khoản để kiểm tra.'
   }finally{for(const c of form.elements)c.disabled=false}
  }
  dialog.showModal()
 }
}
