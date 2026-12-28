import {db,demo,read,pages,loadSessions,save,sampleSessions} from './data'
import {loadClasses} from './classroom'

const vnZone='Asia/Ho_Chi_Minh'
const clock=new Intl.DateTimeFormat('sv-SE',{timeZone:vnZone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'})
function now(){
 const p=Object.fromEntries(clock.formatToParts(new Date()).map(part=>[part.type,part.value]))
 return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second}`
}
const date=d=>d.split('-').reverse().join('/')
const time=t=>t?.replace(/^(\d\d:\d\d):00$/,'$1')||'—'
const stamp=(s,t)=>s.ngay+' '+(t.length===5?t+':00':t)
const period=s=>date(s.ngay)+' · '+time(s.gio_bat_dau)+' – '+time(s.gio_ket_thuc)
const room=s=>s.phong_hoc?.trim().toLowerCase()
const errors={
 class_overlap:'Lớp đã có ca trong khoảng giờ này.',
 room_overlap:'Phòng đã được dùng cho một ca trực tiếp trùng giờ.',
 teacher_overlap:'Giảng viên được phân công đã có ca trùng giờ ở lớp khác.',
 P4001:'Chỉ được thay đổi ca chưa bắt đầu và chọn thời gian trong tương lai.',
 P4002:'Ca đã có đợt điểm danh, lịch sử hoặc nhật ký xác thực.',
 P0002:'Ca không còn tồn tại. Hãy tải lại lịch.',
 '42501':'Bạn không có quyền thao tác. Kiểm tra quyền dời ca và phân công.',
 '23503':'Có dữ liệu liên kết hoặc lớp đã thay đổi. Hãy tải lại lịch.',
 '23505':'Lớp đã có ca bắt đầu vào giờ này.',
 '22023':'Kiểm tra ngày giờ, lý do và dữ liệu điểm danh của ca.',
 PGRST202:'Cơ sở dữ liệu chưa cập nhật chức năng quản lý ca học.'
}

export function locked(s){
 if(stamp(s,s.gio_bat_dau)<=now())return 'Ca đã bắt đầu'
 if(s.dotdiemdanh?.length)return 'Đã có đợt điểm danh'
 return ''
}

function validate(s,rows){
 if(stamp(s,s.gio_bat_dau)>=stamp(s,s.gio_ket_thuc))return 'Giờ kết thúc phải sau giờ bắt đầu.'
 if(stamp(s,s.gio_bat_dau)<=now())return errors.P4001
 for(const other of rows){
  if(other.id===s.id||other.ngay!==s.ngay||
    stamp(other,other.gio_bat_dau)>=stamp(s,s.gio_ket_thuc)||
    stamp(s,s.gio_bat_dau)>=stamp(other,other.gio_ket_thuc||'24:00'))continue
  if(other.lop_id===s.lop_id)return errors.class_overlap
  if(s.hinh_thuc==='tai_lop'&&other.hinh_thuc==='tai_lop'&&room(s)&&room(other)===room(s))return errors.room_overlap
 }
 return ''
}

async function change(row,values,classes,remove){
 const {reason,...fields}=values
 if(row&&!remove)return save(row,fields,reason.trim())
 if(demo){
  if(remove)sampleSessions.splice(sampleSessions.indexOf(row),1)
  else sampleSessions.push({...fields,id:Math.max(203,...sampleSessions.map(s=>s.id))+1,
    dotdiemdanh:[],lophoc:{ten_lop:classes.find(c=>c.id===fields.lop_id).ten_lop}})
  return true
 }
 const args=remove?{p_action:'XOA_CA_HOC',p_ca_hoc_id:row.id,p_ly_do:reason.trim()}:
   {p_action:'THEM_CA_HOC',...Object.fromEntries(Object.entries(fields).map(([key,v])=>['p_'+key,v]))}
 const id=await read(db.rpc('rpc_quan_ly_ca_hoc',args))
 if(!Number.isInteger(id))throw Error()
 return true
}

export function editSession(ctx,rows,classes,row,refresh,remove=false,selected=''){
 const {dialog,notice,esc}=ctx
 if(row&&locked(row))return notice(locked(row))
 const title=remove?'Xóa ca học':row?'Dời ca học':'Tạo ca học'
 dialog.innerHTML=`<form class="sessionForm"><h2>${title}</h2>
 ${row?`<b>${esc(row.lophoc?.ten_lop)} · ${period(row)}</b>`:
 `<label>Lớp học<select name="lop_id" required>${classes.map(c=>`<option value="${c.id}" ${String(c.id)===selected?'selected':''}>${esc(c.ten_lop)}</option>`).join('')}</select></label>`}
 ${remove?'<div>Ca này sẽ bị xóa khỏi lịch. Không thể hoàn tác.</div>':`
 <label>Ngày học (giờ Việt Nam)<input name="ngay" type="date" required min="${now().slice(0,10)}" value="${row?.ngay||now().slice(0,10)}"></label>
 <div class="timePair">${['gio_bat_dau','gio_ket_thuc'].map((key,i)=>`<label>${i?'Kết thúc':'Bắt đầu'}<input type="time" step="any" required name="${key}" value="${row?.[key]||''}"></label>`).join('')}</div>`}
 ${row?'<label>Lý do<input required name="reason"></label>':`
 <label>Hình thức<select name="hinh_thuc"><option value="tai_lop">Tại lớp</option><option value="truc_tuyen">Trực tuyến</option></select></label>
 <label>Phòng học<input name="phong_hoc" placeholder="Ví dụ A301"></label>
 <label>Loại ca<select name="loai_ca"><option value="lich_goc">Lịch gốc</option><option value="hoc_bu">Học bù</option></select></label>`}
 <small role="alert"></small><section><button type="button">Hủy</button><button class="primary">${row&&!remove?'Lưu thay đổi':title}</button></section></form>`
 const form=dialog.querySelector('form'), msg=form.querySelector('small')
 const submit=form.querySelector('.primary')
 form.querySelector('button').onclick=()=>dialog.close()
 dialog.oncancel=e=>{if(submit.disabled)e.preventDefault()}
 if(!row)form.elements.hinh_thuc.onchange=()=>{form.elements.phong_hoc.closest('label').hidden=form.elements.hinh_thuc.value==='truc_tuyen'}
 form.onsubmit=async e=>{
  e.preventDefault()
  const values=Object.fromEntries(new FormData(form))
  if(row&&!values.reason.trim()){msg.textContent='Vui lòng nhập lý do.';return}
  if(!row){
   values.lop_id=Number(values.lop_id)
   values.phong_hoc=values.hinh_thuc==='tai_lop'?values.phong_hoc.trim():''
  }
  msg.textContent=(row&&locked(row))||(!remove&&validate({...row,...values},rows))||''
  if(msg.textContent)return
  const controls=[...form.elements]
  controls.forEach(el=>el.disabled=true)
  try{
   const changed=await change(row,values,classes,remove)
   dialog.close()
   notice(!changed?'Dữ liệu không thay đổi':remove?'Đã xóa ca học':row?'Đã dời ca học':'Đã tạo ca học')
   await refresh(values)
  }catch(err){
   msg.textContent=errors[err.message]||errors[err.code]||'Chưa xác minh được kết quả. Tải lại lịch trước khi thử lại.'
  }finally{controls.forEach(el=>el.disabled=false)}
 }
 dialog.showModal()
}

function round(s,kind){
 const r=s.dotdiemdanh?.find(d=>d.loai===kind)
 if(!r||(!r.mo_luc&&!r.dong_luc&&r.trang_thai!=='mo'&&!demo))return '<div class="round">Chưa mở</div>'
 const opened=r.trang_thai==='mo'
 const event=(label,t)=>t?`<div>${label} ${new Date(t).toLocaleString('vi-VN',{timeZone:vnZone,dateStyle:'short',timeStyle:'short'})}</div>`:''
 return `<div class="round"><b class="${opened?'tick':''}">${opened?'Đang mở':'Đã đóng'}</b>${event('Mở',r.mo_luc)}${event('Đóng',r.dong_luc)}</div>`
}

export async function schedule(ctx,selected='',day=''){
 const {esc,admin,move,openBook,student}=ctx
 const root=document.querySelector('article')
 root.className='sessionPage'
 root.innerHTML='<p>Đang tải lịch…</p>'
 const $=s=>root.querySelector(s)
 let rows,classes
 try{[rows,classes]=await Promise.all([loadSessions(),student?pages('lophoc','id,ten_lop'):loadClasses()])}
 catch{
  root.innerHTML='<p>Không tải được lịch ca học.</p><button>Thử lại</button>'
  $('button').onclick=()=>schedule(ctx,selected,day)
  return
 }
 if(!root.isConnected)return
 root.innerHTML=`<section><h1>Ca học</h1><button id="reloadSchedule">Làm mới</button>${admin?'<button class="primary" id="addSession">+ Tạo ca học</button>':''}</section>
 <p>Giờ Việt Nam · Ca đã bắt đầu chỉ được xem.${move||student?'':' Quản trị viên chưa bật quyền dời ca cho giảng viên.'}</p>
 <div class="panel"><section><select aria-label="Lọc theo lớp" id="classFilter"><option value="">Tất cả lớp</option>${classes.map(c=>`<option value="${c.id}">${esc(c.ten_lop)}</option>`).join('')}</select>
 <input aria-label="Lọc theo ngày" type="date" id="dayFilter" value="${day}"><button id="clearSchedule">Xóa lọc</button><b id="sessionCount"></b></section>
 <div id="sessionList"></div></div>`
 $('#classFilter').value=classes.some(c=>String(c.id)===selected)?selected:''
 const reload=()=>schedule(ctx,$('#classFilter').value,$('#dayFilter').value)
 $('#reloadSchedule').onclick=reload
 if(admin){
  $('#addSession').disabled=!classes.length
  if(!classes.length)$('p').textContent='Hãy tạo lớp học trước khi xếp lịch.'
  $('#addSession').onclick=()=>editSession(ctx,rows,classes,null,values=>schedule(ctx,String(values.lop_id)),false,$('#classFilter').value)
 }
 function draw(){
  const today=now(),classId=$('#classFilter').value,day=$('#dayFilter').value
  const start=s=>stamp(s,s.gio_bat_dau)
  const filtered=rows.filter(s=>(!classId||s.lop_id===Number(classId))&&(!day||s.ngay===day))
  filtered.sort((a,b)=>(start(a)<=today)-(start(b)<=today)||(start(a)>today?1:-1)*start(a).localeCompare(start(b)))
  $('#sessionCount').textContent=filtered.length+' ca'
  $('#sessionList').innerHTML=filtered.map(s=>{
   const reason=locked(s)
   const state=start(s)>today?'Sắp tới':stamp(s,s.gio_ket_thuc||'24:00')>today?'Đang diễn ra':'Đã kết thúc'
   return `<div class="sessionRow" data-session="${s.id}">
    <div><b>${period(s)}</b><div>${state} · ${s.loai_ca==='hoc_bu'?'Học bù':'Lịch gốc'}</div></div>
    <div><b>${esc(s.lophoc?.ten_lop)}</b><div>${s.hinh_thuc==='truc_tuyen'?'Trực tuyến':'Tại lớp · '+esc(s.phong_hoc||'Chưa xếp phòng')}</div></div>
    <div>Đầu giờ${round(s,'dau_gio')}</div><div>Cuối giờ${round(s,'cuoi_gio')}</div>
    <div class="sessionActions"><button data-action="book">${student?'Điểm danh của tôi':'Xem sổ'}</button>
     ${!move&&!admin?'':reason?`<div>${reason}</div>`:(move?'<button data-action="move">Dời ca</button>':'')+(admin?'<button data-action="remove">Xóa</button>':'')}</div></div>`
  }).join('')||'<p>Không có ca học phù hợp.</p>'
 }
 $('#sessionList').onclick=e=>{
  const btn=e.target.closest('button')
  if(!btn)return
  const row=rows.find(s=>s.id===Number(btn.closest('[data-session]').dataset.session))
  if(btn.dataset.action==='book')return openBook(row.id)
  const afterChange=values=>schedule(ctx,$('#classFilter').value,$('#dayFilter').value&&values.ngay||'')
  editSession(ctx,rows,classes,row,afterChange,btn.dataset.action==='remove')
 }
 $('#clearSchedule').onclick=()=>{$('#classFilter').value=$('#dayFilter').value='';draw()}
 $('#classFilter').onchange=$('#dayFilter').onchange=draw
 draw()
}
