import {db,demo,read} from './data'

const titles={
 THEM_LOP:'Thêm lớp',SUA_LOP:'Sửa lớp',XOA_LOP:'Xóa lớp',GHI_DANH:'Ghi danh',HUY_GHI_DANH:'Hủy ghi danh',
 THEM_SV:'Thêm sinh viên',SUA_SV:'Sửa sinh viên',XOA_SV:'Xóa sinh viên',LIEN_KET_SV:'Liên kết sinh viên',
 THEM_GV:'Liên kết giảng viên',SUA_GV:'Sửa giảng viên',KHOA_GV:'Khóa giảng viên',MO_GV:'Mở khóa giảng viên',
 PHAN_CONG:'Phân công',THU_HOI:'Thu hồi phân công',CAP_NHAT_QUYEN_GV:'Đổi quyền giảng viên',
 THEM_CA_HOC:'Tạo ca học',DOI_CA_HOC:'Dời ca học',XOA_CA_HOC:'Xóa ca học',
 DIEU_CHINH_DIEM_DANH:'Điều chỉnh điểm danh',KHOA_TK:'Khóa tài khoản',MO_TK:'Mở khóa tài khoản',SUA_TEN_TK:'Sửa tên tài khoản'
}
const title=code=>Object.hasOwn(titles,code)?titles[code]:code
const clock=new Intl.DateTimeFormat('vi-VN',{dateStyle:'short',timeStyle:'medium',timeZone:'Asia/Ho_Chi_Minh'})
const timestamp=r=>clock.format(new Date(r.thoi_gian))
const target=r=>r.doi_tuong+(r.doi_tuong_id==null?'':' · '+r.doi_tuong_id)

export function audit({admin,esc,dialog}){
 const root=document.querySelector('article')
 if(!admin||demo){
  root.textContent='Cần đăng nhập bằng tài khoản quản trị viên trên Supabase.'
  return
 }
 root.className='audit'
 root.innerHTML=`<section><h1>Nhật ký quản trị</h1><button id="auditReload">Làm mới</button></section>
 <p>Giờ Việt Nam · Tên và email theo tài khoản hiện tại.</p>
 <div class="panel">
 <form id="auditFilters">
 <input type="search" maxlength="200" aria-label="Tìm theo email hoặc lý do" placeholder="Tìm theo email hoặc lý do">
 <select aria-label="Lọc hành động"><option value="">Tất cả hành động</option></select>
 <button type="button" id="auditClear">Xóa bộ lọc</button></form>
 <div class="scroll"><table><thead><tr><th>Thời gian</th><th>Người thực hiện</th><th>Hành động</th><th>Đối tượng</th><th>Lý do</th><th>Chi tiết</th></tr></thead><tbody></tbody></table></div>
 <footer><b aria-live="polite"></b><button id="prev">Trước</button><button id="next">Sau</button></footer></div>`
 const $=s=>root.querySelector(s)
 const query=$('input'),action=$('select'),body=$('tbody'),counter=$('footer b')
 let page=1,serial=0,timer,rows=[]
 function load(number,delay=0){
  clearTimeout(timer)
  const ticket=++serial
  $('#prev').disabled=$('#next').disabled=true
  counter.textContent='Đang tải…'
  body.replaceChildren()
  rows=[]
  timer=setTimeout(async()=>{
   if(!root.isConnected)return
   try{
    const data=await read(db.rpc('rpc_nhat_ky_quan_tri',{p_action:action.value,p_query:query.value.trim(),p_page:number}))
    if(!root.isConnected||serial!==ticket)return
    const selected=action.value
    action.replaceChildren(new Option('Tất cả hành động',''))
    for(const code of data.actions)action.add(new Option(title(code),code))
    action.value=selected
    page=number
    rows=data.rows
    body.innerHTML=rows.map((r,i)=>`<tr>
     <td>${timestamp(r)}</td><td><b>${esc(r.ho_ten||'Chưa có tên')}</b><div>${esc(r.email||r.nguoi_thuc_hien)}</div></td>
     <td><b>${esc(title(r.hanh_dong))}</b></td><td>${esc(target(r))}</td><td>${esc(r.ly_do||'—')}</td>
     <td><button data-row="${i}" aria-label="Xem nhật ký số ${r.id}">Xem</button></td></tr>`).join('')
    counter.textContent=data.total?`${data.total} bản ghi · Trang ${page}/${Math.ceil(data.total/data.size)}`:'Không có bản ghi phù hợp.'
    $('#prev').disabled=page<=1
    $('#next').disabled=page*data.size>=data.total
   }catch(err){
    if(ticket!==serial)return
    counter.textContent=err.code==='42501'?'Bạn không có quyền xem nhật ký.':'Không tải được nhật ký. Hãy thử làm mới.'
   }
  },delay)
 }
 query.oninput=()=>load(1,250)
 action.onchange=()=>load(1)
 $('#auditFilters').onsubmit=e=>{e.preventDefault();load(1)}
 $('#auditClear').onclick=()=>{query.value=action.value='';load(1)}
 $('#auditReload').onclick=()=>load(1)
 $('#prev').onclick=()=>load(page-1)
 $('#next').onclick=()=>load(page+1)
 body.onclick=e=>{
  const button=e.target.closest('button[data-row]')
  if(!button)return
  const r=rows[button.dataset.row]
  dialog.innerHTML=`<div id="auditDetail"><section><h2>Nhật ký #${r.id}</h2><button>Đóng</button></section>
   <p>${timestamp(r)} · Giờ Việt Nam</p>
   <b>Người thực hiện</b><p>${esc(r.ho_ten)} ${esc(r.email)}<br>${esc(r.nguoi_thuc_hien)}</p>
   <b>Hành động</b><p>${esc(title(r.hanh_dong))} · ${esc(r.hanh_dong)}</p>
   <b>Đối tượng</b><p>${esc(target(r))}</p><b>Lý do</b><p>${esc(r.ly_do||'Không ghi lý do')}</p>
   <b>Dữ liệu thay đổi</b><pre></pre></div>`
  dialog.querySelector('pre').textContent=r.thong_tin_thay_doi==null?'Không có dữ liệu chi tiết':JSON.stringify(r.thong_tin_thay_doi,null,2)
  dialog.oncancel=null
  dialog.querySelector('button').onclick=()=>dialog.close()
  dialog.showModal()
 }
 load(1)
}
