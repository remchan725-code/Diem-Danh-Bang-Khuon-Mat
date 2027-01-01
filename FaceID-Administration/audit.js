import {db,demo,read} from './data'
import {renderAuthLogs} from './auth_logs'

const titles={
 GIAI_TRINH:'Giải trình',DINH_CHINH:'Đính chính',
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
function downloadCSV(rows){
 const cell=value=>{
  const text=String(value??'')
  const safe=/^\s*[=+@-]|^[\t\r\n]/.test(text)?"'"+text:text
  return '"'+safe.replaceAll('"','""')+'"'
 }
 const lines=[['ID','Thời gian (Việt Nam)','Họ tên','Email','Lớp','Hành động','Đối tượng','Lý do','ID gốc','Dữ liệu JSON'],
  ...rows.map(r=>[r.id,timestamp(r),r.ho_ten,r.email,r.ten_lop,r.hanh_dong,target(r),r.ly_do,r.root_id,JSON.stringify(r.thong_tin_thay_doi)])]
 const file=new Blob(['\uFEFF',lines.map(line=>line.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'})
 const link=document.createElement('a')
 link.href=URL.createObjectURL(file)
 link.download='nhat-ky-'+new Date().toISOString().slice(0,10)+'.csv'
 link.click()
 setTimeout(()=>URL.revokeObjectURL(link.href),30000)
}
const target=r=>r.doi_tuong+(r.doi_tuong_id==null?'':' · '+r.doi_tuong_id)

export function audit(ctx){
 const {admin,student,esc,dialog,notice}=ctx
 const root=document.querySelector('article')
 if(student){
  root.textContent='Cần đăng nhập bằng tài khoản quản trị viên hoặc giảng viên trên Supabase.'
  return
 }
 root.className='audit'
 root.innerHTML=`<section><h1>Nhật ký</h1>
  <div class="subtabs" role="tablist" aria-label="Loại nhật ký">
   <button type="button" id="auditTabAdmin" role="tab" aria-selected="true" aria-pressed="true">Quản trị</button>
   <button type="button" id="auditTabAuth" role="tab" aria-selected="false" aria-pressed="false">Xác thực AI</button>
  </div>
  <button id="auditReload">Làm mới</button></section>
  <div id="auditView"></div>`

 const $=s=>root.querySelector(s)
 const view=$('#auditView'),tabAdmin=$('#auditTabAdmin'),tabAuth=$('#auditTabAuth')
 let activeTab='admin',reloadCurrent=()=>{}

 function renderAdminAudit(container){
  if(demo){
   container.innerHTML='<p>Nhật ký quản trị cần đăng nhập bằng tài khoản quản trị viên hoặc giảng viên trên Supabase. Chuyển sang mục <b>Xác thực AI</b> để xem giao diện mẫu.</p>'
   return ()=>{}
  }
  container.innerHTML=`
  <p>Giờ Việt Nam · ${admin?'Tên và email theo tài khoản hiện tại.':'Bạn xem được lớp đang phụ trách và lịch sử cá nhân. CSV chỉ gồm lớp đang phụ trách.'}</p>
  <div class="panel">
  <form id="auditFilters">
  <input type="search" maxlength="200" aria-label="Tìm theo email hoặc lý do" placeholder="Tìm theo email hoặc lý do">
  <select aria-label="Lọc hành động"><option value="">Tất cả hành động</option></select>
  <select id="auditClass" aria-label="Lọc lớp"><option value="">Tất cả lớp</option></select>
  <label><input type="checkbox" id="mine">Thao tác của tôi</label>
  <button type="button" id="auditExport">Xuất CSV</button>
  <button type="button" id="auditClear">Xóa bộ lọc</button></form>
  <div class="scroll"><table><thead><tr><th>Thời gian</th><th>Người thực hiện</th><th>Hành động</th><th>Đối tượng</th><th>Lý do</th><th>Chi tiết</th></tr></thead><tbody></tbody></table></div>
  <footer><b aria-live="polite"></b><button id="prev">Trước</button><button id="next">Sau</button></footer></div>`
  const q=s=>container.querySelector(s)
  const query=q('input'),action=q('select'),body=q('tbody'),counter=q('footer b')
  let page=1,serial=0,timer,rows=[]
  const report=(number,exporting=false)=>read(db.rpc('rpc_bao_cao_nhat_ky',{
   p_action:action.value,p_query:query.value.trim(),p_page:number,p_mine:q('#mine').checked,
   p_class:Number(q('#auditClass').value)||null,p_export:exporting
  }))
  q('#auditExport').onclick=async e=>{
   const button=e.currentTarget
   button.disabled=true
   try{
    const data=await report(1,true)
    if(!container.isConnected)return
    if(!data.rows.length)return notice('Không có bản ghi được phép xuất theo bộ lọc này.')
    downloadCSV(data.rows)
   }catch{notice('Không xuất được nhật ký. Kiểm tra quyền và thử lại.')}
   finally{button.disabled=false}
  }
  function load(number,delay=0){
   clearTimeout(timer)
   const ticket=++serial
   q('#prev').disabled=q('#next').disabled=true
   counter.textContent='Đang tải…'
   body.replaceChildren()
   rows=[]
   timer=setTimeout(async()=>{
    if(!container.isConnected)return
    try{
     const data=await report(number)
     if(!container.isConnected||serial!==ticket)return
     const selected=action.value
     action.replaceChildren(new Option('Tất cả hành động',''))
     for(const code of data.actions)action.add(new Option(title(code),code))
     action.value=selected
     const group=q('#auditClass'),selectedClass=group.value
     group.replaceChildren(new Option('Tất cả lớp',''))
     for(const c of data.classes.sort((a,b)=>a.name.localeCompare(b.name,'vi')))group.add(new Option(c.name,c.id))
     group.value=selectedClass
     page=number
     rows=data.rows
     body.innerHTML=rows.map((r,i)=>`<tr>
      <td>#${r.id}<div>${timestamp(r)}</div></td><td><b>${esc(r.ho_ten||'Chưa có tên')}</b><div>${esc(r.email||r.nguoi_thuc_hien)}</div></td>
      <td><b>${esc(title(r.hanh_dong))}</b>${r.notes.length?`<div>${r.notes.length} bổ sung</div>`:''}</td><td>${esc(target(r))}<div>${esc(r.ten_lop)}</div></td><td>${esc(r.ly_do||'—')}</td>
      <td><button data-row="${i}" aria-label="Xem nhật ký số ${r.id}">Xem</button></td></tr>`).join('')
     counter.textContent=data.total?`${data.total} bản ghi · Trang ${page}/${Math.ceil(data.total/data.size)}`:'Không có bản ghi phù hợp.'
     q('#prev').disabled=page<=1
     q('#next').disabled=page*data.size>=data.total
    }catch(err){
     if(ticket!==serial)return
     counter.textContent=err.code==='42501'?'Bạn không có quyền xem nhật ký.':'Không tải được nhật ký. Hãy thử làm mới.'
    }
   },delay)
  }
  query.oninput=()=>load(1,250)
  action.onchange=q('#auditClass').onchange=q('#mine').onchange=()=>load(1)
  q('#auditFilters').onsubmit=e=>{e.preventDefault();load(1)}
  q('#auditClear').onclick=()=>{query.value=action.value=q('#auditClass').value='';q('#mine').checked=false;load(1)}
  q('#prev').onclick=()=>load(page-1)
  q('#next').onclick=()=>load(page+1)
  body.onclick=e=>{
   const button=e.target.closest('button[data-row]')
   if(!button)return
   const r=rows[button.dataset.row]
   dialog.innerHTML=`<div id="auditDetail"><section><h2>Nhật ký #${r.id}</h2><button>Đóng</button></section>
    <p>${timestamp(r)} · Giờ Việt Nam</p>
    <b>Người thực hiện</b><p>${esc(r.ho_ten)} ${esc(r.email)}<br>${esc(r.nguoi_thuc_hien)}</p>
    <b>Hành động</b><p>${esc(title(r.hanh_dong))} · ${esc(r.hanh_dong)}</p>
    <b>Đối tượng</b><p>${esc(target(r))}</p><b>Lý do</b><p>${esc(r.ly_do||'Không ghi lý do')}</p>
    <b>Dữ liệu thay đổi</b><pre></pre>
    ${r.notes.map(n=>`<div class="note"><b>#${n.id} · ${esc(title(n.action))}</b> · ${esc(n.author)} · ${clock.format(new Date(n.time))}<p>${esc(n.text)}</p></div>`).join('')}
    ${r.can_note?`<form id="auditNote">
    <label>Loại bổ sung<select name="kind"><option value="GIAI_TRINH">Giải trình</option>${r.can_correct?'<option value="DINH_CHINH">Đính chính</option>':''}</select></label>
    <label>Nội dung<textarea name="note" rows="3" required maxlength="2000"></textarea></label>
    <div>Bản ghi bổ sung không thể sửa hoặc xóa trên web. Dữ liệu gốc và kết quả điểm danh giữ nguyên.${r.assigned||r.lop_id?' Giảng viên phụ trách lớp có thể đọc nội dung này.':''}</div>
    <small role="alert"></small><button class="primary">Lưu bổ sung</button></form>`:''}</div>`
   dialog.querySelector('pre').textContent=r.thong_tin_thay_doi==null?'Không có dữ liệu chi tiết':JSON.stringify(r.thong_tin_thay_doi,null,2)
   const close=dialog.querySelector('button'),form=dialog.querySelector('form')
   dialog.oncancel=e=>{if(close.disabled)e.preventDefault()}
   close.onclick=()=>dialog.close()
   if(form)form.onsubmit=async event=>{
    event.preventDefault()
    const text=form.elements.note.value.trim(),error=form.querySelector('small')
    if(!text)return error.textContent='Hãy nhập nội dung.'
    if(close.disabled)return
    close.disabled=true
    for(const control of form.elements)control.disabled=true
    try{
     const id=await read(db.rpc('rpc_bo_sung_nhat_ky',{p_id:r.id,p_action:form.elements.kind.value,p_text:text}))
     dialog.close()
     notice('Đã lưu bản ghi #'+id+' cho nhật ký #'+r.id)
     load(1)
    }catch(err){
     error.textContent=err.code==='42501'?'Quyền đã thay đổi. Hãy đóng và tải lại nhật ký.':'Chưa xác minh được kết quả. Kiểm tra nhật ký trước khi thử lại.'
    }finally{close.disabled=false}
   }
   dialog.showModal()
  }
  load(1)
  return ()=>load(1)
 }

 function show(tab){
  activeTab=tab
  const isAdmin=tab==='admin'
  tabAdmin.setAttribute('aria-selected',String(isAdmin))
  tabAdmin.setAttribute('aria-pressed',String(isAdmin))
  tabAuth.setAttribute('aria-selected',String(!isAdmin))
  tabAuth.setAttribute('aria-pressed',String(!isAdmin))
  view.replaceChildren()
  reloadCurrent=isAdmin?renderAdminAudit(view):renderAuthLogs(view,ctx)
 }

 tabAdmin.onclick=()=>{if(activeTab!=='admin')show('admin')}
 tabAuth.onclick=()=>{if(activeTab!=='auth')show('auth')}
 $('#auditReload').onclick=()=>reloadCurrent()
 show('admin')
}
