import {db,pages,read} from './data'
import {enableCapture} from './capture'

const view='v_yeu_cau_khuon_mat_an_toan'
const labels={cho_duyet:'Chờ duyệt',da_duyet:'Đã duyệt',tu_choi:'Từ chối'}
const stamp=value=>new Date(value).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',dateStyle:'short',timeStyle:'short'})
function uploadUrl(){
 if(import.meta.env.PROD&&!import.meta.env.VITE_FACE_API_URL)return location.origin+'/api/v1/yeu-cau-khuon-mat'
 try{
  const url=new URL(import.meta.env.VITE_FACE_API_URL)
  const local=['localhost','127.0.0.1','[::1]'].includes(url.hostname)
  if(url.protocol==='https:'||(local&&url.protocol==='http:'))return url.origin+'/api/v1/yeu-cau-khuon-mat'
 }catch{}
}

// Keep multipart requests below the Vercel limit even for five camera photos.
async function preparePhoto(file,limit){
 if(file.size<=limit)return file
 const image=await createImageBitmap(file)
 try{
  const canvas=document.createElement('canvas')
  for(const edge of [1600,1280,960]){
   const scale=Math.min(1,edge/Math.max(image.width,image.height))
   canvas.width=Math.max(1,Math.round(image.width*scale))
   canvas.height=Math.max(1,Math.round(image.height*scale))
   canvas.getContext('2d').drawImage(image,0,0,canvas.width,canvas.height)
   const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',0.9))
   if(blob&&blob.size<=limit)return blob
  }
  throw Error('size')
 }finally{image.close()}
}

export function faces({student,admin,userId,esc,notice}){
 const root=document.querySelector('article')
 root.className='faces'
 root.innerHTML=`<section><h1>Đăng ký khuôn mặt</h1><button id="faceReload">Làm mới</button></section>
 <p>${student?'Hồ sơ của bạn · '+esc(student.ma_sv):admin?'Toàn hệ thống':'Sinh viên thuộc các lớp bạn phụ trách'}</p>
 <div id="faceUpload"></div><div id="facePrivacy"></div>
 <section class="faceFilters"><h2>Yêu cầu đăng ký</h2>
 ${student?'':'<input type="search" id="faceSearch" aria-label="Tìm sinh viên" placeholder="Tên hoặc mã sinh viên">'}
 <select id="faceFilter" aria-label="Trạng thái yêu cầu"><option value="">Tất cả trạng thái</option>
 ${Object.entries(labels).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></section>
 <div class="panel" id="faceList" aria-live="polite"></div><dialog aria-label="Chi tiết yêu cầu"></dialog>`
 const $=s=>root.querySelector(s)
 const list=$('#faceList'),upload=$('#faceUpload'),dialog=$('dialog'),reload=$('#faceReload')
 const endpoint=uploadUrl()
 let rows=[],people=new Map(),busy=false
 const name=id=>{
  const p=people.get(id)
  return p?p.ma_sv+' · '+p.ho_ten:'Hồ sơ #'+id
 }
 function draw(){
  const state=$('#faceFilter').value,term=$('#faceSearch')?.value.trim().toLowerCase()||''
  const shown=rows.filter(r=>(!state||state===r.trang_thai)&&name(r.sinh_vien_id).toLowerCase().includes(term))
  list.innerHTML=shown.map(r=>`<div class="faceRow">
   <div><b>${student?'Yêu cầu #'+r.id:esc(name(r.sinh_vien_id))}</b>
   <small>${stamp(r.tao_luc)} · ${r.so_anh} ảnh</small></div>
   <span class="${esc(r.trang_thai)}">${labels[r.trang_thai]}</span>
   <button data-request="${r.id}">${!student&&r.trang_thai==='cho_duyet'?'Xét duyệt':'Chi tiết'}</button></div>`).join('')||'<p>Không có yêu cầu phù hợp.</p>'
 }
 async function refresh(){
  if(busy)return
  busy=reload.disabled=true
  rows=[]
  upload.replaceChildren()
  list.textContent='Đang tải yêu cầu…'
  try{
   const [requests,profiles]=await Promise.all([
    pages(view,'id,sinh_vien_id,so_anh,trang_thai,tao_luc',q=>student?q.eq('sinh_vien_id',student.id):q),
    student?[await read(db.from('v_sinh_vien_an_toan').select('id,ma_sv,ho_ten,co_vector_khuon_mat').eq('id',student.id).single())]:pages('v_sinh_vien_an_toan','id,ma_sv,ho_ten')
   ])
   people=new Map(profiles.map(p=>[p.id,p]))
   rows=requests.reverse()
   draw()
   if(student){
    const pending=rows.some(r=>r.trang_thai==='cho_duyet')
    submission(pending)
    const privacy=$('#facePrivacy')
    privacy.replaceChildren()
    if(people.get(student.id).co_vector_khuon_mat||pending){
     privacy.innerHTML='<p>Yêu cầu chưa xét duyệt sẽ tự hủy sau 14 ngày.</p><button id="faceRevoke">Thu hồi dữ liệu khuôn mặt</button>'
     $('#faceRevoke').onclick=async()=>{
      if(busy||!confirm('Xóa mẫu đang dùng và hủy mọi yêu cầu đang chờ của bạn? Bạn sẽ cần đăng ký lại để điểm danh bằng khuôn mặt. Lịch sử điểm danh vẫn được giữ.'))return
      busy=reload.disabled=true
      try{
       await read(db.rpc('face_revoke_self'))
       notice('Đã thu hồi dữ liệu khuôn mặt.')
      }catch{notice('Chưa xác minh được kết quả thu hồi. Hãy kiểm tra lại hồ sơ.')}
      finally{busy=reload.disabled=false}
      if(root.isConnected)await refresh()
     }
    }
   }
  }catch{list.textContent='Không tải được yêu cầu. Kiểm tra quyền truy cập và bấm Làm mới.'}
  finally{busy=reload.disabled=false}
 }
 function submission(pending){
  if(pending||!endpoint){
   upload.textContent=pending?'Bạn đã gửi mẫu. Hãy đợi kết quả trước khi gửi lại.':'Chưa cấu hình máy chủ nhận ảnh. Vui lòng liên hệ quản trị viên.'
   return
  }
  const replacing=people.get(student.id).co_vector_khuon_mat
  upload.innerHTML=`<form class="panel" id="faceForm">
   <h2>Gửi mẫu khuôn mặt</h2>
   <label>Chọn 1–5 ảnh JPEG hoặc PNG, mỗi ảnh chỉ có bạn
   <input type="file" name="anh" multiple required accept="image/jpeg,image/png"></label>
   <button type="button" id="openCamera">Mở camera</button>
   <div id="capturedPhoto" hidden><canvas style="max-width:100%;height:auto"></canvas>
   <button type="button" id="clearPhotos">Bỏ ảnh đã chọn</button></div>
   <div hidden><video muted playsinline></video><section><button type="button" id="takePhoto">Chụp ảnh</button>
   <button type="button" id="stopCamera">Tắt camera</button></section></div>
   <label>${replacing?'Lý do cập nhật mẫu (ít nhất 5 ký tự)':'Ghi chú (không bắt buộc)'}<input name="ghi_chu" maxlength="500" ${replacing?'required':''}></label>
   <label class="faceConfirm"><input type="checkbox" required>Tôi đồng ý gửi ảnh để tạo mẫu điểm danh cho đề tài nghiên cứu. Hệ thống có thể thu nhỏ ảnh trước khi gửi. Ảnh thu nhỏ đầu tiên được mã hóa để người duyệt đối chiếu và xóa khi xử lý hoặc hết hạn 14 ngày. Khi được duyệt, mẫu mới sẽ thay thế mẫu cũ.</label>
   <div role="alert"></div><button type="submit" class="primary">Gửi yêu cầu</button></form>`
  const form=$('#faceForm')
  const stopCamera=enableCapture(form)
  form.onsubmit=async event=>{
   event.preventDefault()
   if(busy)return
   const files=[...form.elements.anh.files],msg=form.querySelector('[role=alert]')
   if(!files.length||files.length>5||files.some(f=>!f.size||!['image/jpeg','image/png'].includes(f.type))){
    msg.textContent='Hãy chọn từ 1 đến 5 ảnh JPEG hoặc PNG hợp lệ.'
    return
   }
   const body=new FormData(form)
   if(replacing&&Array.from(body.get('ghi_chu').trim()).length<5){
    msg.textContent='Nhập lý do cập nhật mẫu tối thiểu 5 ký tự.'
    return
   }
   stopCamera()
   body.set('sinh_vien_id',student.id)
   busy=reload.disabled=true
   for(const el of form.elements)el.disabled=true
   msg.textContent='Đang xử lý ảnh…'
   let update=false
   try{
    body.delete('anh')
    try{
     for(const file of files){
      const photo=await preparePhoto(file,Math.floor(4100000/files.length))
      body.append('anh',photo,photo.type==='image/png'?'face.png':'face.jpg')
     }
    }catch{
     msg.textContent='Không thể đọc hoặc thu nhỏ ảnh. Hãy chọn ảnh JPEG hoặc PNG nhỏ hơn.'
     return
    }
    const {data:{session}}=await db.auth.getSession()
    if(!root.isConnected||session?.user.id!==userId)throw Error()
    const res=await fetch(endpoint,{method:'POST',headers:{Authorization:'Bearer '+session.access_token},
     body,redirect:'error',signal:AbortSignal.timeout(150000)})
    if(res.status===409){
     notice('Đã có yêu cầu chờ duyệt.')
     update=true
    }else if(res.ok&&(await res.json()).trang_thai==='cho_duyet'){
     notice('Đã gửi mẫu để xét duyệt.')
     update=true
    }else if(res.status===400||res.status===422){
     const {detail}=await res.json().catch(()=>null)??{}
     msg.textContent=typeof detail==='string'&&detail.length<=200?detail:'Yêu cầu chưa hợp lệ. Hãy kiểm tra ảnh và thông tin đã nhập.'
    }
    else if(res.status===413)msg.textContent='Ảnh quá lớn. Hãy gửi ít ảnh hơn.'
    else if(res.status===429)msg.textContent='Máy chủ đang bận. Hãy thử lại sau ít phút.'
    else if([401,403].includes(res.status))msg.textContent='Hãy đăng nhập lại và kiểm tra liên kết hồ sơ.'
    else throw Error()
   }catch{msg.textContent='Chưa xác nhận được kết quả. Hãy làm mới lịch sử trước khi gửi lại.'}
   finally{
    busy=reload.disabled=false
    for(const el of form.elements)el.disabled=false
   }
   if(update&&root.isConnected)await refresh()
  }
 }
 dialog.onclose=()=>dialog.replaceChildren()
 list.onclick=async e=>{
  const id=Number(e.target.dataset.request)
  if(!id||busy)return
  busy=reload.disabled=true
  try{
   const cols='id,sinh_vien_id,so_anh,trang_thai,tao_luc,duyet_luc,ghi_chu_sinh_vien,ly_do_duyet,confidence_trung_binh'
   const r=await read(db.from(view).select(student?cols:cols+',co_vector_tam').eq('id',id).single())
   const groups=student?[]:await pages('lophoc_sinhvien','id,lophoc(ten_lop)',q=>q.eq('sinh_vien_id',r.sinh_vien_id))
   if(!root.isConnected)return
   const review=!student&&r.trang_thai==='cho_duyet'
   let image
   if(review&&endpoint){
    try{
     const {data:{session}}=await db.auth.getSession()
     if(session?.user.id!==userId)throw Error()
     const res=await fetch(endpoint+'?review='+id,{headers:{Authorization:'Bearer '+session.access_token},
      cache:'no-store',redirect:'error',signal:AbortSignal.timeout(30000)})
     if(res.ok)image=(await res.json()).image
    }catch{image=null}
    if(!root.isConnected)return
   }
   dialog.innerHTML=`<form><section><h2>Yêu cầu #${id}</h2><button type="button" id="faceClose">Đóng</button></section>
    <b>${esc(name(r.sinh_vien_id))}</b>
    ${student?'':'<div>Lớp · '+esc(groups.map(g=>g.lophoc?.ten_lop).filter(Boolean).join(', ')||'Chưa có lớp trong phạm vi xem')+'</div>'}
    ${r.confidence_trung_binh==null?'':'<div>Độ tin cậy phát hiện khuôn mặt · '+(100*r.confidence_trung_binh).toFixed(1)+'%</div>'}
    <div>${labels[r.trang_thai]} · ${stamp(r.tao_luc)} · ${r.so_anh} ảnh</div>
    ${r.ghi_chu_sinh_vien?'<div>Ghi chú · '+esc(r.ghi_chu_sinh_vien)+'</div>':''}
    ${r.duyet_luc?'<div>Đã xử lý · '+stamp(r.duyet_luc)+'</div>':''}
    ${r.ly_do_duyet?'<div>Phản hồi · '+esc(r.ly_do_duyet)+'</div>':''}
    ${review?`<div id="facePreview">Không mở được ảnh. Kiểm tra quyền hoặc hạn 14 ngày của yêu cầu.</div>
    <label>Phản hồi cho sinh viên<input name="reason" maxlength="500" placeholder="Từ chối cần ít nhất 5 ký tự"></label>
    <label class="faceConfirm"><input type="checkbox" name="verified" disabled>Tôi đã đối chiếu đúng sinh viên và xác nhận kích hoạt mẫu mới.</label>
    <div role="alert"></div><section><button type="button" value="tu_choi">Từ chối</button>
    <button type="button" class="primary" value="da_duyet" disabled>Phê duyệt</button></section>`:''}</form>`
   $('#faceClose').onclick=()=>dialog.close()
   dialog.showModal()
   if(!review)return
   const form=dialog.querySelector('form'),check=form.elements.verified
   const approve=form.querySelector('[value=da_duyet]')
   if(image?.startsWith('data:image/jpeg;base64,')){
    const img=new Image()
    img.alt='Ảnh đối chiếu'
    img.onload=()=>{check.disabled=!r.co_vector_tam}
    img.onerror=()=>img.replaceWith('Không đọc được ảnh đối chiếu.')
    $('#facePreview').replaceChildren(img)
    img.src=image
   }
   check.onchange=()=>{approve.disabled=!check.checked}
   form.onsubmit=event=>event.preventDefault()
   for(const button of form.querySelectorAll('button[value]'))button.onclick=async event=>{
    event.preventDefault()
    const decision=button.value,reason=form.elements.reason.value.trim()
    const msg=form.querySelector('[role=alert]')
    if(busy||!decision||decision==='da_duyet'&&(check.disabled||!check.checked))return
    if(decision==='tu_choi'&&Array.from(reason).length<5){
     msg.textContent='Nhập lý do từ chối tối thiểu 5 ký tự.'
     return
    }
    busy=true
    dialog.oncancel=e=>e.preventDefault()
    for(const el of form.elements)el.disabled=true
    try{
     const result=await read(db.rpc('rpc_duyet_yeu_cau_khuon_mat',{p_yeu_cau_id:id,p_quyet_dinh:decision,p_ly_do:reason||null}))
     if(!result?.success)throw Error()
     notice(decision==='da_duyet'?'Đã kích hoạt mẫu khuôn mặt.':'Đã từ chối yêu cầu.')
    }catch{notice('Không thể xử lý. Kiểm tra quyền và trạng thái mới nhất.')}
    finally{
     busy=false
     dialog.oncancel=null
     dialog.close()
     await refresh()
    }
   }
  }catch{notice('Không thể xem yêu cầu. Hãy làm mới danh sách.')}
  finally{busy=reload.disabled=false}
 }
 $('#faceFilter').onchange=draw
 if(!student)$('#faceSearch').oninput=draw
 reload.onclick=refresh
 refresh()
}
