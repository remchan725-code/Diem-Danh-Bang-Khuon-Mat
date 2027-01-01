import {db,demo,read} from './data'

export const RESULT_LABELS={
 chap_nhan:'Chấp nhận',
 tu_choi:'Từ chối',
 khong_xac_dinh:'Không xác định'
}

export const REASON_LABELS={
 khong_dat_pad:'Không đạt chống giả mạo (PAD)',
 khong_du_giong:'Không đủ giống (vượt ngưỡng 0,4)',
 khong_ro_danh_tinh:'Trùng điểm đối sánh (mập mờ)',
 anh_mo:'Ảnh mờ',
 anh_loi:'Ảnh thiếu/quá sáng',
 khong_tim_thay_ung_vien:'Chưa có mẫu trong lớp',
 loi_tham_chieu_db:'Lỗi tham chiếu dữ liệu'
}

const clock=new Intl.DateTimeFormat('vi-VN',{dateStyle:'short',timeStyle:'medium',timeZone:'Asia/Ho_Chi_Minh'})
const vnDay=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Ho_Chi_Minh'})
const formatTime=value=>clock.format(new Date(value))
const formatDate=iso=>iso?iso.split('-').reverse().join('/'):'—'
const formatScore=value=>value==null?'—':Number(value).toFixed(4)
const resultLabel=code=>Object.hasOwn(RESULT_LABELS,code)?RESULT_LABELS[code]:code
const reasonLabel=code=>!code?'—':(Object.hasOwn(REASON_LABELS,code)?REASON_LABELS[code]:code)
const sessionLabel=r=>`${r.ten_lop||'Lớp #'+(r.lop_id??'?')} · ${formatDate(r.ngay)} · ${(r.gio_bat_dau||'').slice(0,5)}–${(r.gio_ket_thuc||'').slice(0,5)}`

function demoRows(){
 const base=Date.now()
 const today=vnDay.format(new Date(base))
 const prev=vnDay.format(new Date(base-86400000))
 return [
  {id:905,thoi_gian:new Date(base-60000).toISOString(),ca_hoc_id:201,lop_id:1,ten_lop:'CNTT 01',ngay:today,gio_bat_dau:'07:30:00',gio_ket_thuc:'09:30:00',sinh_vien_id:1,ma_sv:'SV24001',ho_ten:'Nguyễn Minh Anh',ket_qua:'chap_nhan',ly_do_tu_choi:null,diem_khuon_mat:0.2415,diem_song:0.9821,model_version:'insightface_buffalo_l_v1',device_id:'demo-pc-01',request_id:'11111111-1111-4111-8111-111111111101'},
  {id:904,thoi_gian:new Date(base-180000).toISOString(),ca_hoc_id:201,lop_id:1,ten_lop:'CNTT 01',ngay:today,gio_bat_dau:'07:30:00',gio_ket_thuc:'09:30:00',sinh_vien_id:null,ma_sv:null,ho_ten:null,ket_qua:'tu_choi',ly_do_tu_choi:'khong_dat_pad',diem_khuon_mat:null,diem_song:0.0312,model_version:'insightface_buffalo_l_v1',device_id:'demo-pc-01',request_id:'11111111-1111-4111-8111-111111111102'},
  {id:903,thoi_gian:new Date(base-300000).toISOString(),ca_hoc_id:201,lop_id:1,ten_lop:'CNTT 01',ngay:today,gio_bat_dau:'07:30:00',gio_ket_thuc:'09:30:00',sinh_vien_id:2,ma_sv:'SV24002',ho_ten:'Trần Quốc Bảo',ket_qua:'tu_choi',ly_do_tu_choi:'khong_du_giong',diem_khuon_mat:0.5318,diem_song:0.8940,model_version:'insightface_buffalo_l_v1',device_id:'demo-pc-01',request_id:'11111111-1111-4111-8111-111111111103'},
  {id:902,thoi_gian:new Date(base-420000).toISOString(),ca_hoc_id:202,lop_id:2,ten_lop:'CNTT 02',ngay:prev,gio_bat_dau:'10:00:00',gio_ket_thuc:'12:00:00',sinh_vien_id:null,ma_sv:null,ho_ten:null,ket_qua:'tu_choi',ly_do_tu_choi:'anh_mo',diem_khuon_mat:null,diem_song:null,model_version:'insightface_buffalo_l_v1',device_id:'demo-pc-02',request_id:'11111111-1111-4111-8111-111111111104'},
  {id:901,thoi_gian:new Date(base-540000).toISOString(),ca_hoc_id:202,lop_id:2,ten_lop:'CNTT 02',ngay:prev,gio_bat_dau:'10:00:00',gio_ket_thuc:'12:00:00',sinh_vien_id:null,ma_sv:null,ho_ten:null,ket_qua:'khong_xac_dinh',ly_do_tu_choi:'khong_tim_thay_ung_vien',diem_khuon_mat:null,diem_song:null,model_version:'insightface_buffalo_l_v1',device_id:'demo-pc-02',request_id:'11111111-1111-4111-8111-111111111105'}
 ]
}

function queryDemo(params){
 const all=demoRows()
 const needle=(params.p_query||'').trim().toLowerCase()
 const matches=all.filter(r=>{
  const day=vnDay.format(new Date(r.thoi_gian))
  if(params.p_class&&r.lop_id!==params.p_class)return false
  if(params.p_session&&r.ca_hoc_id!==params.p_session)return false
  if(params.p_result&&r.ket_qua!==params.p_result)return false
  if(params.p_reason&&r.ly_do_tu_choi!==params.p_reason)return false
  if(params.p_from&&day<params.p_from)return false
  if(params.p_to&&day>params.p_to)return false
  if(needle&&![r.ma_sv,r.ho_ten,r.device_id,r.request_id,r.ly_do_tu_choi].join(' ').toLowerCase().includes(needle))return false
  return true
 })
 const size=20,offset=params.p_export?0:(params.p_page-1)*size
 const rows=params.p_export?matches:matches.slice(offset,offset+size)
 const classes=[...new Map(all.map(r=>[r.lop_id,{id:r.lop_id,name:r.ten_lop}])).values()]
 const sessions=[...new Map(all.filter(r=>!params.p_class||r.lop_id===params.p_class)
  .map(r=>[r.ca_hoc_id,{id:r.ca_hoc_id,lop_id:r.lop_id,ten_lop:r.ten_lop,ngay:r.ngay,gio_bat_dau:r.gio_bat_dau,gio_ket_thuc:r.gio_ket_thuc}])).values()]
 const reasons=[...new Set(all.map(r=>r.ly_do_tu_choi).filter(Boolean))].sort()
 return {
  total:matches.length,size,
  summary:{
   total:matches.length,
   chap_nhan:matches.filter(r=>r.ket_qua==='chap_nhan').length,
   tu_choi:matches.filter(r=>r.ket_qua==='tu_choi').length,
   khong_xac_dinh:matches.filter(r=>r.ket_qua==='khong_xac_dinh').length,
   pad_blocked:matches.filter(r=>r.ly_do_tu_choi==='khong_dat_pad').length
  },
  classes,sessions,reasons,rows
 }
}

function downloadAuthCSV(rows){
 const cell=value=>{
  const text=String(value??'')
  const safe=/^\s*[=+@-]|^[\t\r\n]/.test(text)?"'"+text:text
  return '"'+safe.replaceAll('"','""')+'"'
 }
 const lines=[
  ['ID','Thời gian (Việt Nam)','Lớp','Ca học','Mã SV','Họ tên','Kết quả','Lý do','Khoảng cách cosine','Điểm sống PAD','Mô hình','Thiết bị','Request ID'],
  ...rows.map(r=>[
   r.id,formatTime(r.thoi_gian),r.ten_lop,sessionLabel(r),r.ma_sv??'',r.ho_ten??'',
   resultLabel(r.ket_qua),reasonLabel(r.ly_do_tu_choi),formatScore(r.diem_khuon_mat),
   formatScore(r.diem_song),r.model_version,r.device_id??'',r.request_id
  ])
 ]
 const file=new Blob(['\uFEFF',lines.map(line=>line.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'})
 const link=document.createElement('a')
 link.href=URL.createObjectURL(file)
 link.download='nhat-ky-xac-thuc-'+new Date().toISOString().slice(0,10)+'.csv'
 link.click()
 setTimeout(()=>URL.revokeObjectURL(link.href),30000)
}

export function renderAuthLogs(container,{admin,esc,dialog,notice}){
 container.innerHTML=`
 <p>Giờ Việt Nam · ${demo?'Dữ liệu mẫu chế độ phát triển. ':''}${admin?'Toàn hệ thống.':'Chỉ hiển thị các lớp bạn đang phụ trách.'} Bản ghi xác thực chỉ đọc; khoảng cách cosine càng nhỏ càng giống (ngưỡng ≤ 0,40), điểm PAD càng gần 1 càng giống người thật.</p>
 <div class="authStats" id="authLogStats">
  <div class="panel">Tổng lượt quét<b id="authStatTotal">—</b></div>
  <div class="panel">Chấp nhận<b id="authStatOk">—</b></div>
  <div class="panel">Từ chối<b id="authStatReject">—</b><small id="authStatPad">PAD chặn: —</small></div>
  <div class="panel">Không xác định<b id="authStatUnknown">—</b></div>
 </div>
 <div class="panel">
 <form id="authLogFilters">
  <input type="search" id="authLogQuery" maxlength="200" aria-label="Tìm mã SV, họ tên, thiết bị hoặc mã yêu cầu" placeholder="Tìm mã SV, tên, thiết bị, request ID">
  <select id="authLogClass" aria-label="Lọc theo lớp"><option value="">Tất cả lớp</option></select>
  <select id="authLogSession" aria-label="Lọc theo ca học"><option value="">Tất cả ca học</option></select>
  <select id="authLogResult" aria-label="Lọc theo kết quả">
   <option value="">Tất cả kết quả</option>
   <option value="chap_nhan">Chấp nhận</option>
   <option value="tu_choi">Từ chối</option>
   <option value="khong_xac_dinh">Không xác định</option>
  </select>
  <select id="authLogReason" aria-label="Lọc theo lý do"><option value="">Tất cả lý do</option></select>
  <label>Từ ngày<input type="date" id="authLogFrom"></label>
  <label>Đến ngày<input type="date" id="authLogTo"></label>
  <button type="button" id="authLogExport">Xuất CSV</button>
  <button type="button" id="authLogClear">Xóa bộ lọc</button>
 </form>
 <div class="scroll"><table id="authLogTable"><thead><tr>
  <th>Thời gian</th><th>Lớp / Ca học</th><th>Sinh viên</th><th>Kết quả &amp; Lý do</th><th>Cosine / PAD</th><th>Chi tiết</th>
 </tr></thead><tbody></tbody></table></div>
 <footer><b id="authLogCounter" aria-live="polite"></b><button id="authPrev">Trước</button><button id="authNext">Sau</button></footer></div>`

 const $=s=>container.querySelector(s)
 const body=$('#authLogTable tbody'),counter=$('#authLogCounter')
 const query=$('#authLogQuery'),cls=$('#authLogClass'),sess=$('#authLogSession')
 const res=$('#authLogResult'),reason=$('#authLogReason'),from=$('#authLogFrom'),to=$('#authLogTo')
 let page=1,serial=0,timer,rows=[]

 function buildParams(number,exporting=false){
  return {
   p_class:Number(cls.value)||null,
   p_session:Number(sess.value)||null,
   p_result:res.value,
   p_reason:reason.value,
   p_from:from.value||null,
   p_to:to.value||null,
   p_query:query.value.trim(),
   p_page:number,
   p_export:exporting
  }
 }

 const fetchReport=(number,exporting=false)=>{
  const params=buildParams(number,exporting)
  return demo?Promise.resolve(queryDemo(params)):read(db.rpc('rpc_nhat_ky_xac_thuc',params))
 }

 $('#authLogExport').onclick=async e=>{
  if(from.value&&to.value&&from.value>to.value)return notice('Ngày bắt đầu phải nhỏ hơn hoặc bằng ngày kết thúc.')
  const button=e.currentTarget
  button.disabled=true
  try{
   const data=await fetchReport(1,true)
   if(!container.isConnected)return
   if(!data.rows.length)return notice('Không có bản ghi xác thực phù hợp để xuất.')
   downloadAuthCSV(data.rows)
  }catch{notice('Không xuất được nhật ký xác thực. Kiểm tra quyền và thử lại.')}
  finally{button.disabled=false}
 }

 function updateSummary(summary){
  $('#authStatTotal').textContent=summary?String(summary.total):'—'
  $('#authStatOk').textContent=summary?String(summary.chap_nhan):'—'
  $('#authStatReject').textContent=summary?String(summary.tu_choi):'—'
  $('#authStatPad').textContent=summary?`PAD chặn: ${summary.pad_blocked}`:'PAD chặn: —'
  $('#authStatUnknown').textContent=summary?String(summary.khong_xac_dinh):'—'
 }

 function load(number,delay=0){
  clearTimeout(timer)
  if(from.value&&to.value&&from.value>to.value){
   counter.textContent='Ngày bắt đầu phải nhỏ hơn hoặc bằng ngày kết thúc.'
   body.replaceChildren()
   updateSummary(null)
   $('#authPrev').disabled=$('#authNext').disabled=true
   return
  }
  const ticket=++serial
  $('#authPrev').disabled=$('#authNext').disabled=true
  counter.textContent='Đang tải…'
  body.replaceChildren()
  rows=[]
  timer=setTimeout(async()=>{
   if(!container.isConnected)return
   try{
    const data=await fetchReport(number)
    if(!container.isConnected||serial!==ticket)return
    const selectedClass=cls.value
    cls.replaceChildren(new Option('Tất cả lớp',''))
    for(const c of data.classes)cls.add(new Option(c.name,c.id))
    cls.value=selectedClass

    const selectedSession=sess.value
    sess.replaceChildren(new Option('Tất cả ca học',''))
    for(const s of data.sessions)sess.add(new Option(sessionLabel(s),s.id))
    sess.value=[...sess.options].some(o=>o.value===selectedSession)?selectedSession:''

    const selectedReason=reason.value
    reason.replaceChildren(new Option('Tất cả lý do',''))
    for(const code of data.reasons)reason.add(new Option(reasonLabel(code),code))
    reason.value=selectedReason

    updateSummary(data.summary)
    page=number
    rows=data.rows
    body.innerHTML=rows.map((r,i)=>{
     const badge=r.ket_qua==='chap_nhan'?'co_mat':r.ket_qua==='tu_choi'?'vang':'tre'
     const studentText=r.ma_sv?`<b>${esc(r.ho_ten||'—')}</b><div>${esc(r.ma_sv)}</div>`:'<span>Chưa định danh</span>'
     return `<tr>
      <td>#${r.id}<div>${formatTime(r.thoi_gian)}</div></td>
      <td><b>${esc(r.ten_lop||'—')}</b><div>${formatDate(r.ngay)} · ${(r.gio_bat_dau||'').slice(0,5)}–${(r.gio_ket_thuc||'').slice(0,5)}</div></td>
      <td>${studentText}</td>
      <td><span class="${badge}">${esc(resultLabel(r.ket_qua))}</span>${r.ly_do_tu_choi?`<div>${esc(reasonLabel(r.ly_do_tu_choi))}</div>`:''}</td>
      <td><div>Cosine: <b>${formatScore(r.diem_khuon_mat)}</b></div><div>PAD: <b>${formatScore(r.diem_song)}</b></div></td>
      <td><button data-auth-row="${i}" aria-label="Xem bản ghi xác thực số ${r.id}">Xem</button></td>
     </tr>`
    }).join('')
    counter.textContent=data.total?`${data.total} bản ghi · Trang ${page}/${Math.ceil(data.total/data.size)}`:'Không có bản ghi xác thực phù hợp.'
    $('#authPrev').disabled=page<=1
    $('#authNext').disabled=page*data.size>=data.total
   }catch(err){
    if(ticket!==serial)return
    updateSummary(null)
    counter.textContent=err.code==='42501'
     ?'Bạn không có quyền xem nhật ký xác thực.'
     :'Không tải được nhật ký xác thực. Hãy kiểm tra migration SQL (auth_logs.sql) hoặc thử làm mới.'
   }
  },delay)
 }

 query.oninput=()=>load(1,250)
 cls.onchange=()=>{sess.value='';load(1)}
 sess.onchange=res.onchange=reason.onchange=from.onchange=to.onchange=()=>load(1)
 $('#authLogFilters').onsubmit=e=>{e.preventDefault();load(1)}
 $('#authLogClear').onclick=()=>{
  query.value=cls.value=sess.value=res.value=reason.value=from.value=to.value=''
  load(1)
 }
 $('#authPrev').onclick=()=>load(page-1)
 $('#authNext').onclick=()=>load(page+1)

 body.onclick=e=>{
  const button=e.target.closest('button[data-auth-row]')
  if(!button)return
  const r=rows[Number(button.dataset.authRow)]
  if(!r)return
  dialog.innerHTML=`<div id="authLogDetail"><section><h2>Xác thực #${r.id}</h2><button type="button">Đóng</button></section>
   <p>${formatTime(r.thoi_gian)} · Giờ Việt Nam</p>
   <b>Lớp và ca học</b><p>${esc(sessionLabel(r))} (Ca #${r.ca_hoc_id})</p>
   <b>Sinh viên</b><p>${r.ma_sv?`${esc(r.ho_ten)} · ${esc(r.ma_sv)} (Hồ sơ #${r.sinh_vien_id})`:'Chưa định danh'}</p>
   <b>Kết quả</b><p>${esc(resultLabel(r.ket_qua))} (${esc(r.ket_qua)})${r.ly_do_tu_choi?`<br>Lý do: ${esc(reasonLabel(r.ly_do_tu_choi))} (${esc(r.ly_do_tu_choi)})`:''}</p>
   <b>Chỉ số AI</b><p>Khoảng cách cosine: <b>${formatScore(r.diem_khuon_mat)}</b> (càng nhỏ càng giống, ngưỡng ≤ 0,40)<br>Điểm sống PAD: <b>${formatScore(r.diem_song)}</b> (càng gần 1 càng giống người thật; — khi tắt PAD hoặc ảnh lỗi)</p>
   <b>Thông số kỹ thuật</b><p>Mô hình: ${esc(r.model_version)}<br>Thiết bị: ${esc(r.device_id||'Không ghi nhận')}<br>Request ID: <code>${esc(r.request_id)}</code></p>
   <p class="authNote">Lưu ý: Khoảng cách và điểm chống giả mạo chỉ hỗ trợ đối soát kỹ thuật, không dùng đơn lẻ để kết luận gian lận.</p>
  </div>`
  const close=dialog.querySelector('button')
  dialog.oncancel=null
  close.onclick=()=>dialog.close()
  dialog.showModal()
 }

 load(1)
 return ()=>load(1)
}
