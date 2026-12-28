import {db,demo,read,sampleSessions} from './data'

export const classes=sampleSessions.map(s=>({id:s.lop_id,...s.lophoc}))
export const sample=[{id:1,ma_sv:'SV24001',ho_ten:'Nguyễn Minh Anh',lop_id:1,khoa:'K24',co_vector_khuon_mat:true,groups:new Set([1])}]

export async function loadClasses(){
 if(demo)return classes.map(c=>({...c,so_sv:sample.filter(s=>s.groups.has(c.id)).length,so_ca:sampleSessions.filter(s=>s.lop_id===c.id).length,giang_vien:[]}))
 const rows=[]
 for(;;){
  const batch=await read(db.rpc('rpc_danh_sach_lop').order('id').range(rows.length,rows.length+499))
  rows.push(...batch)
  if(batch.length<500)return rows
 }
}

async function save(action,id,name,row){
 if(!demo){
  const result=action==='THEM_LOP'
   ?await read(db.rpc('rpc_quan_ly_sinh_vien',{p_action:action,p_ho_ten:name}))
   :await read(db.rpc('rpc_quan_ly_lop',{p_action:action,p_lop_id:id,p_ten_lop:name,p_sinh_vien_id:row?.id}))
  if(action==='THEM_LOP'? !Number.isInteger(result):typeof result!=='boolean')throw Error()
  return result
 }
 if(row){
  if(action==='GHI_DANH')row.groups.add(id)
  else if(id!==row.lop_id)row.groups.delete(id)
  return true
 }
 if(name&&classes.some(c=>c.id!==id&&c.ten_lop.toLowerCase()===name.toLowerCase()))throw {code:'23505'}
 if(action==='THEM_LOP')classes.push({id:Math.max(0,...classes.map(c=>c.id))+1,ten_lop:name})
 if(action==='SUA_LOP'){
  classes.find(c=>c.id===id).ten_lop=name
  sampleSessions.filter(s=>s.lop_id===id).forEach(s=>s.lophoc.ten_lop=name)
 }
 if(action==='XOA_LOP'){
  if(sample.some(s=>s.groups.has(id))||sampleSessions.some(s=>s.lop_id===id))throw {code:'23503'}
  classes.splice(classes.findIndex(c=>c.id===id),1)
 }
 return true
}

function promptChange({dialog,notice},title,fields,submit,refresh){
 dialog.innerHTML=`<form><h2>${title}</h2>${fields}<small role="alert"></small>
 <section><button type="button">Hủy</button><button class="primary">Xác nhận</button></section></form>`
 const form=dialog.querySelector('form')
 form.querySelector('button').onclick=()=>dialog.close()
 dialog.oncancel=e=>{if(form.querySelector('.primary').disabled)e.preventDefault()}
 form.onsubmit=async e=>{
  e.preventDefault()
  const values=new FormData(form)
  const controls=[...form.elements]
  controls.forEach(c=>c.disabled=true)
  try{
   const changed=await submit(values)
   dialog.close()
   notice(!changed?'Dữ liệu không thay đổi':demo?'Đã cập nhật dữ liệu mẫu':'Đã lưu thay đổi')
   await refresh()
  }catch(err){
   form.querySelector('small').textContent=({'23503':'Không thể thực hiện. Kiểm tra sinh viên, ca học và phân công của lớp.',
    '23505':'Tên lớp đã tồn tại.','42501':'Cần quyền quản trị.','22023':'Kiểm tra tên lớp. Không được hủy lớp chính.',
    P0002:'Dữ liệu không còn tồn tại.'})[err.code]||'Chưa xác minh được kết quả. Hãy tải lại danh sách.'
  }finally{controls.forEach(c=>c.disabled=false)}
 }
 dialog.showModal()
}

export function enrollment(ctx,row,groups,refresh){
 const {esc}=ctx
 const options=groups.filter(c=>c.id!==row.lop_id).map(c=>
  `<option value="${c.id}">${row.groups.has(c.id)?'Hủy ghi danh':'Ghi danh'} · ${esc(c.ten_lop)} (#${c.id})</option>`).join('')
 if(!options)return ctx.notice('Chưa có lớp khác. Hãy thêm lớp học trước.')
 promptChange(ctx,'Lớp học phần',`<b>${esc(row.ho_ten)} · ${esc(row.ma_sv)}</b>
 <label>Thao tác<select name="id" required><option value="">Chọn lớp và thao tác</option>${options}</select></label>
 <div>Lớp chính được giữ nguyên. Hủy ghi danh không xóa lịch sử điểm danh.</div>`,values=>{
  const id=Number(values.get('id'))
  return save(row.groups.has(id)?'HUY_GHI_DANH':'GHI_DANH',id,null,row)
 },refresh)
}

export async function classroom(ctx){
 const {admin,esc}=ctx
 const root=document.querySelector('article')
 root.className='directory'
 root.textContent='Đang tải lớp học…'
 let rows
 try{rows=await loadClasses()}catch{
  root.textContent='Không tải được danh sách. Chọn lại Lớp học để thử lại.'
  return
 }
 if(!root.isConnected)return
 root.innerHTML=`<section><h1>Lớp học</h1>${admin?'<button id="addClass" class="primary">Thêm lớp</button>':''}</section>
 <div class="panel"><section><input type="search" aria-label="Tìm lớp" placeholder="Tìm lớp hoặc giảng viên"><b></b></section><div class="classList"></div></div>`
 const search=root.querySelector('input')
 const panel=root.querySelector('.classList')
 function draw(){
  const filtered=rows.filter(c=>[c.ten_lop,...c.giang_vien].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()))
  root.querySelector('.panel b').textContent=filtered.length+' lớp'
  panel.innerHTML=filtered.map(c=>`<div class="teacherRow" data-class="${c.id}">
   <div><b>${esc(c.ten_lop)}</b><div>${c.so_sv} sinh viên · ${c.so_ca} ca học</div></div>
   <div>${esc(c.giang_vien.join(', ')||'Chưa có giảng viên đang hoạt động')}</div>
   ${admin?'<div class="actions"><button data-action="SUA_LOP">Đổi tên</button><button data-action="XOA_LOP">Xóa lớp</button></div>':''}
   </div>`).join('')||'<p>Không có lớp phù hợp.</p>'
 }
 search.oninput=draw
 draw()
 if(!admin)return
 function edit(action,c){
  const remove=action==='XOA_LOP'
  promptChange(ctx,remove?'Xóa lớp':c?'Đổi tên lớp':'Thêm lớp',
   remove?`<div>Xóa vĩnh viễn lớp <b>${esc(c.ten_lop)}</b>? Chỉ xóa được lớp trống chưa có phân công hoặc ca học.</div>`:
   `<label>Tên lớp<input name="name" required maxlength="25" value="${esc(c?.ten_lop)}"></label>`,
   values=>save(action,c?.id,values.get('name')?.trim()),()=>classroom(ctx))
 }
 root.querySelector('#addClass').onclick=()=>edit('THEM_LOP')
 panel.onclick=e=>{
  if(e.target.dataset.action)edit(e.target.dataset.action,rows.find(c=>c.id===Number(e.target.closest('[data-class]').dataset.class)))
 }
}
