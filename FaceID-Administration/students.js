import {db,demo,pages,read} from './data'

const classes=[{id:1,ten_lop:'CNTT 01'}]
const sample=[{id:1,ma_sv:'SV24001',ho_ten:'Nguyễn Minh Anh',lop_id:1,khoa:'K24',co_vector_khuon_mat:true}]
let nextId=2
async function save(action,fields){
 if(!demo){
  const id=await read(db.rpc('rpc_quan_ly_sinh_vien',{p_action:action,...fields}))
  if(!Number.isInteger(id))throw Error()
  return
 }
 const {p_id:id,p_ma_sv:ma_sv,p_ho_ten:ho_ten,p_lop_id:lop_id,p_khoa:khoa}=fields
 if(action==='THEM_LOP'){
  if(classes.some(c=>c.ten_lop.toLowerCase()===ho_ten.toLowerCase()))throw {code:'23505'}
  classes.push({id:nextId++,ten_lop:ho_ten})
  return
 }
 const row=sample.find(s=>s.id===id)
 if(action==='XOA_SV'){
  if(row.co_vector_khuon_mat)throw {code:'23503'}
  sample.splice(sample.indexOf(row),1)
 }else if(row)Object.assign(row,{ho_ten,lop_id,khoa})
 else{
  if(sample.some(s=>s.ma_sv===ma_sv))throw {code:'23505'}
  sample.push({id:nextId++,ma_sv,ho_ten,lop_id,khoa})
 }
}

export async function students(ctx){
 const {esc,notice,dialog}=ctx
 const root=document.querySelector('article')
 const $=s=>root.querySelector(s)
 const nav=document.querySelector('nav')
 nav.querySelector('button').setAttribute('aria-pressed',false)
 nav.querySelector('#students').setAttribute('aria-pressed',true)
 root.className='directory'
 root.innerHTML='<p>Đang tải danh sách…</p>'
 let list,groups
 try{
  ;[list,groups]=demo?[sample,classes]:await Promise.all([
   pages('v_sinh_vien_an_toan','id,ma_sv,ho_ten,lop_id,khoa,co_vector_khuon_mat'),
   pages('lophoc','id,ten_lop')
  ])
 }catch{
  root.textContent='Không tải được danh sách. Chọn lại mục Sinh viên để thử lại.'
  return
 }
 if(!root.isConnected)return
 const names=new Map(groups.map(c=>[c.id,c.ten_lop]))
 const options=groups.map(c=>`<option value="${c.id}">${esc(c.ten_lop)}</option>`).join('')
 root.innerHTML=`<section><h1>Sinh viên</h1><button id="newClass">Thêm lớp</button>
 <button class="primary" id="newStudent" ${groups.length?'':'disabled'}>Thêm sinh viên</button></section>
 <div class="panel"><section><input type="search" aria-label="Tìm sinh viên" placeholder="Tìm tên hoặc mã sinh viên">
 <select aria-label="Lọc theo lớp"><option value="">Tất cả lớp</option>${options}</select><b id="total"></b></section>
 <div class="scroll"><table><thead><tr><th>Họ tên</th><th>Mã sinh viên</th><th>Lớp chính</th><th>Khóa</th><th>Khuôn mặt</th><th>Thao tác</th></tr></thead><tbody></tbody></table></div>
 <p hidden></p></div>`
 const normalize=value=>value.toLowerCase().normalize('NFD').replace(/\p{M}/gu,'').replaceAll('đ','d')
 function draw(){
  const term=normalize($('input').value.trim())
  const rows=list.filter(r=>(!$('select').value||r.lop_id===Number($('select').value))&&normalize(r.ho_ten+' '+r.ma_sv).includes(term))
  $('#total').textContent=rows.length+' sinh viên'
  $('p').hidden=!!rows.length
  $('p').textContent=!groups.length?'Thêm lớp đầu tiên để bắt đầu nhập sinh viên.':list.length?'Không tìm thấy sinh viên phù hợp.':'Chưa có sinh viên.'
  $('tbody').innerHTML=rows.map(r=>`<tr><td><b>${esc(r.ho_ten)}</b></td><td>${esc(r.ma_sv)}</td><td>${esc(names.get(r.lop_id))}</td><td>${esc(r.khoa||'—')}</td>
  <td>${r.co_vector_khuon_mat?'<span class="co_mat">Đã đăng ký</span>':'Chưa đăng ký'}</td>
  <td><button data-edit="${r.id}">Sửa</button><button data-delete="${r.id}">Xóa</button></td></tr>`).join('')
 }
 $('input').oninput=draw
 $('select').onchange=draw
 $('#newClass').onclick=()=>form('THEM_LOP','Thêm lớp')
 $('#newStudent').onclick=()=>form('THEM_SV','Thêm sinh viên')
 $('tbody').onclick=e=>{
  const {edit,delete:remove}=e.target.dataset
  const row=list.find(r=>r.id===Number(edit||remove))
  if(row)form(edit?'SUA_SV':'XOA_SV',edit?'Sửa sinh viên':'Xóa sinh viên',row)
 }
 draw()
 function form(action,title,row){
  const isClass=action==='THEM_LOP',remove=action==='XOA_SV'
  dialog.innerHTML=`<form><h2>${title}</h2>
  ${remove?`<p>Xóa vĩnh viễn hồ sơ <b>${esc(row.ho_ten)} (${esc(row.ma_sv)})</b>?</p>`:
  isClass?'<label>Tên lớp<input name="p_ho_ten" maxlength="25" required></label>':
  `<label>Mã sinh viên<input required name="p_ma_sv" maxlength="50" value="${esc(row?.ma_sv)}" ${row?'readonly':''}></label>
  <label>Họ tên<input required name="p_ho_ten" maxlength="150" value="${esc(row?.ho_ten)}"></label>
  <label>Lớp chính<select required name="p_lop_id">${options}</select></label>
  ${row?'<div>Đổi lớp chính vẫn giữ lớp cũ trong danh sách lớp học phần.</div>':''}
  <label>Khóa<input name="p_khoa" maxlength="50" value="${esc(row?.khoa)}"></label>`}
  <small role="alert"></small><section><button type="button">Hủy</button><button class="primary">${remove?'Xác nhận xóa':'Lưu'}</button></section></form>`
  const f=dialog.querySelector('form')
  if(f.elements.p_lop_id)f.elements.p_lop_id.value=row?.lop_id||$('select').value||groups[0].id
  f.querySelector('button').onclick=()=>dialog.close()
  dialog.oncancel=e=>{if(f.querySelector('.primary').disabled)e.preventDefault()}
  f.onsubmit=async e=>{
   e.preventDefault()
   const fields=Object.fromEntries([...new FormData(f)].map(([k,v])=>[k,v.trim()]))
   if(row)Object.assign(fields,{p_id:row.id,p_ma_sv:row.ma_sv})
   if(fields.p_lop_id)fields.p_lop_id=Number(fields.p_lop_id)
   const buttons=f.querySelectorAll('button')
   buttons.forEach(b=>b.disabled=true)
   try{
    if(!remove&&(!fields.p_ho_ten||(!isClass&&!/^\S+$/.test(fields.p_ma_sv))))throw {code:'22023'}
    await save(action,fields)
    dialog.close()
    notice(demo?'Đã cập nhật dữ liệu mẫu':'Đã lưu thay đổi')
    await students(ctx)
   }catch(error){
    f.querySelector('small').textContent=({'23505':isClass?'Tên lớp đã tồn tại.':'Mã sinh viên đã tồn tại.',
     '23503':remove?'Không thể xóa hồ sơ đã có dữ liệu liên kết.':'Lớp không còn tồn tại.',
     '42501':'Bạn không có quyền quản trị.','22023':'Kiểm tra họ tên và mã sinh viên. Mã không được chứa khoảng trắng.'})[error.code]||'Chưa xác nhận được kết quả. Tải lại danh sách trước khi thử lại.'
   }finally{buttons.forEach(b=>b.disabled=false)}
  }
  dialog.showModal()
 }
}
