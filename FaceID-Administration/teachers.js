import {db,demo,pages,read} from './data'

const titles={THEM_GV:'Liên kết giảng viên',SUA_GV:'Sửa họ tên',KHOA_GV:'Khóa',MO_GV:'Mở khóa',PHAN_CONG:'Phân công',THU_HOI:'Thu hồi'}
const normalize=s=>s.trim().toLowerCase().normalize('NFD').replace(/\p{M}/gu,'').replaceAll('đ','d')

export async function teachers(ctx,term=''){
 const {esc,dialog,notice}=ctx
 const root=document.querySelector('article')
 const $=s=>root.querySelector(s)
 root.className='directory faculty'
 if(demo){
  root.textContent='Quản lý giảng viên cần kết nối Supabase Auth.'
  return
 }
 root.innerHTML='<p>Đang tải giảng viên…</p>'
 let people,classes,links
 try{
  ;[people,classes,links]=await Promise.all([
   pages('nguoidunghethong','user_id,ho_ten,email,is_active',q=>q.eq('vai_tro','giang_vien'),'user_id'),
   pages('lophoc','id,ten_lop'),
   pages('phanconggiangvien','id,giang_vien_id,lop_id')
  ])
 }catch{
  root.textContent='Không tải được danh sách. Chọn lại Giảng viên để thử lại.'
  return
 }
 if(!root.isConnected)return
 const assigned=new Map(people.map(t=>[t.user_id,new Set()]))
 for(const link of links)assigned.get(link.giang_vien_id)?.add(link.lop_id)
 const names=new Map(classes.map(c=>[c.id,c.ten_lop]))
 root.innerHTML=`<section><h1>Giảng viên</h1><button id="permissions">Quyền chung</button><button class="primary" id="linkTeacher">Liên kết giảng viên</button></section>
 <div class="panel"><section><input type="search" aria-label="Tìm giảng viên" placeholder="Tìm tên, email hoặc lớp"><b></b></section>
 <div class="teacherList"></div></div>`
 const button=(action,i,extra='')=>`<button data-op="${action}" data-index="${i}" ${extra}>${titles[action]}</button>`
 function draw(){
  const query=normalize($('input').value)
  let count=0
  $('.teacherList').innerHTML=people.map((t,i)=>{
   const ids=[...assigned.get(t.user_id)]
   const labels=ids.map(id=>names.get(id)||'#'+id)
   if(!normalize([t.ho_ten,t.email,...labels].join(' ')).includes(query))return ''
   count++
   return `<div class="teacherRow"><div><b>${esc(t.ho_ten)}</b>
   <span class="${t.is_active?'co_mat':'vang'}">${t.is_active?'Hoạt động':'Đã khóa'}</span>
   <div>${esc(t.email)}</div></div>
   <div>${esc(labels.join(', ')||'Chưa phân công')}</div>
   <div class="actions">${button('SUA_GV',i)}
   ${t.is_active&&classes.some(c=>!assigned.get(t.user_id).has(c.id))?button('PHAN_CONG',i):''}
   ${ids.length?button('THU_HOI',i):''}
   ${button(t.is_active?'KHOA_GV':'MO_GV',i)}</div></div>`
  }).join('')||`<p>${people.length?'Không tìm thấy giảng viên.':'Chưa có giảng viên. Liên kết tài khoản Auth đã xác nhận email để bắt đầu.'}</p>`
  $('.panel section b').textContent=count+' giảng viên'
 }
 $('input').value=term
 $('input').oninput=draw
 $('#linkTeacher').onclick=()=>open('THEM_GV')
 $('#permissions').onclick=()=>openPermissions(ctx,root)
 $('.teacherList').onclick=e=>{
  const {op,index}=e.target.dataset
  if(op)open(op,people[index])
 }
 draw()

 function open(action,t){
  const linking=action==='THEM_GV'
  const assigning=action==='PHAN_CONG'||action==='THU_HOI'
  const options=assigning?classes.filter(c=>assigned.get(t.user_id).has(c.id)===(action==='THU_HOI')):[]
  dialog.innerHTML=`<form><h2>${titles[action]}</h2>
  ${linking?'<label>Email đã xác nhận<input type="email" name="p_email" required autocomplete="off"></label><div>Kiểm tra đúng địa chỉ email. Thao tác này cấp quyền giảng viên.</div>':
    `<div><b>${esc(t.ho_ten)}</b><br>${esc(t.email)}</div>`}
  ${linking||action==='SUA_GV'?`<label>Họ tên<input name="p_ho_ten" required maxlength="150" value="${esc(t?.ho_ten)}"></label>`:''}
  ${assigning?`<label>Lớp học<select required name="p_lop_id"><option value="">Chọn lớp</option>${options.map(c=>`<option value="${c.id}">${esc(c.ten_lop)} (#${c.id})</option>`).join('')}</select></label>`:''}
  ${action==='KHOA_GV'?'Khóa quyền truy cập hệ thống điểm danh và giữ lại phân công.':''}
  ${action==='MO_GV'?'Khôi phục quyền trên các lớp còn được phân công.':''}
  <small role="alert"></small><section><button type="button">Hủy</button><button class="primary">Xác nhận</button></section></form>`
  const form=dialog.querySelector('form')
  form.querySelector('button').onclick=()=>dialog.close()
  dialog.oncancel=e=>{if(form.querySelector('.primary').disabled)e.preventDefault()}
  form.onsubmit=async e=>{
   e.preventDefault()
   const params=linking?{}:{p_action:action,p_user_id:t?.user_id}
   for(const [k,v] of new FormData(form))params[k]=k==='p_lop_id'?Number(v):v.trim()
   const controls=form.querySelectorAll('button,input,select')
   controls.forEach(c=>c.disabled=true)
   try{
    const changed=await read(db.rpc(linking?'rpc_lien_ket_email':'rpc_quan_ly_giang_vien',params))
    if(typeof changed!=='boolean')throw Error()
    dialog.close()
    notice(changed?'Đã lưu thay đổi':'Dữ liệu không thay đổi')
    await teachers(ctx,linking?'':$('input').value)
   }catch(err){
    form.querySelector('small').textContent=({'42501':'Không có quyền thực hiện.','23505':'Tài khoản hoặc email đã được liên kết.',
     '23P01':'Giảng viên đã có ca trùng giờ ở lớp khác.','22P02':'UUID không đúng định dạng.','22023':'Kiểm tra họ tên, lớp và trạng thái tài khoản.',
     PT422:'Email không tồn tại hoặc chưa được xác nhận.',P0002:'Kiểm tra tài khoản, vai trò và trạng thái xác nhận email.'})[err.code]||'Chưa xác minh được kết quả. Tải lại danh sách trước khi thử lại.'
   }finally{controls.forEach(c=>c.disabled=false)}
  }
  dialog.showModal()
 }
}

async function openPermissions({dialog,notice},root){
 const trigger=root.querySelector('#permissions')
 trigger.disabled=true
 let current
 try{
  current=await read(db.from('cauhinhquyengiangvien')
   .select('cho_phep_doi_ca,cho_phep_chinh_sua_diem_danh,updated_at,updated_by').eq('id',1).single())
 }catch{
  notice('Không tải được quyền giảng viên. Vui lòng thử lại.')
  return
 }finally{trigger.disabled=false}
 if(!root.isConnected||dialog.open)return
 dialog.innerHTML=`<form id="teacherRights"><h2>Quyền giảng viên</h2>
 <div>Áp dụng cho tất cả giảng viên trong các lớp được phân công. Tắt cả hai quyền để chỉ cho phép xem.</div>
 <label>Dời ca học tương lai<input type="checkbox" role="switch" name="move"></label>
 <label>Điều chỉnh điểm danh<input type="checkbox" role="switch" name="edit"></label>
 <div id="lastChange"></div><small role="alert"></small>
 <section><button type="button">Hủy</button><button class="primary" disabled>Lưu quyền</button></section></form>`
 const form=dialog.querySelector('form')
 const {move,edit}=form.elements
 const save=form.querySelector('.primary')
 move.checked=current.cho_phep_doi_ca
 edit.checked=current.cho_phep_chinh_sua_diem_danh
 const when=new Date(current.updated_at).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'})
 form.querySelector('#lastChange').textContent=current.updated_by?
  'Cập nhật lúc '+when+' (giờ Việt Nam) bởi tài khoản '+current.updated_by:'Cấu hình ban đầu · '+when+' (giờ Việt Nam)'
 form.onchange=()=>{save.disabled=move.checked===current.cho_phep_doi_ca&&edit.checked===current.cho_phep_chinh_sua_diem_danh}
 form.querySelector('button').onclick=()=>dialog.close()
 dialog.oncancel=e=>{if(move.disabled)e.preventDefault()}
 form.onsubmit=async e=>{
  e.preventDefault()
  if(save.disabled)return
  for(const control of form.elements)control.disabled=true
  try{
   const changed=await read(db.rpc('rpc_cap_nhat_quyen_giang_vien',{
    p_move:move.checked,p_edit:edit.checked,p_version:current.updated_at
   }))
   if(typeof changed!=='boolean')throw Error()
   dialog.close()
   notice(changed?'Đã cập nhật quyền giảng viên':'Quyền không thay đổi')
  }catch(err){
   form.querySelector('small').textContent=err.code==='PT409'?'Quyền đã thay đổi. Mở lại để xem cấu hình mới.':
    err.code==='42501'?'Bạn không có quyền thực hiện.':'Chưa xác minh được kết quả. Mở lại để kiểm tra.'
   const close=form.querySelector('button')
   close.disabled=false
   close.textContent='Đóng'
   dialog.oncancel=null
  }
 }
 dialog.showModal()
}
