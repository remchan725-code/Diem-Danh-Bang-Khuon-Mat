import {demo,load,pages,records} from './data'

const labels={co_mat:'Có mặt',tre:'Đi trễ',vang:'Vắng'}
const rate=t=>t.total?Math.round(1000*(t.co_mat+t.tre)/t.total)/10:null
export const percent=t=>t.total?rate(t).toLocaleString('vi-VN')+'%':'—'
const empty=()=>({total:0,co_mat:0,tre:0,vang:0})
function count(t,r){
 t.total++
 t[r.trang_thai]++
}
export function summarize(rows,byPerson){
 const total=empty(),groups=new Map()
 for(const r of rows){
  const key=byPerson?r.sinh_vien_id:r.session.lop_id
  if(!groups.has(key))groups.set(key,{...empty(),name:byPerson?
   [r.sinhvien?.ma_sv,r.sinhvien?.ho_ten].filter(Boolean).join(' · ')||'SV #'+key:r.className})
  count(groups.get(key),r)
  count(total,r)
 }
 return {total,groups:[...groups.values()].sort((a,b)=>a.name.localeCompare(b.name,'vi'))}
}

export async function fetchRows(ctx,initial){
 // Re-read the active role and class assignments under the current Auth session.
 const p=initial??await load({id:ctx.userId})
 if(p.blocked||p.admin!==ctx.admin||p.student?.id!==ctx.student?.id)throw Error('scope')
 const sessions=new Map(p.sessions.map(s=>[s.id,s]))
 const entries=demo?(await Promise.all(p.sessions.map(async s=>
  records(s.id).map(r=>({...r,ca_hoc_id:s.id,sinh_vien_id:r.id}))))).flat():
  p.student?p.history:await pages('lichsudiemdanh','id,ca_hoc_id,sinh_vien_id,sinhvien(ho_ten,ma_sv),trang_thai,dau_gio,cuoi_gio')
 const rows=[]
 for(const r of entries){
  const session=sessions.get(r.ca_hoc_id)
  if(!session)continue
  rows.push({...r,session,className:session.lophoc?.ten_lop||'Lớp #'+session.lop_id,
   sinhvien:p.student||r.sinhvien,sinh_vien_id:p.student?.id??r.sinh_vien_id})
 }
 rows.sort((a,b)=>b.session.ngay.localeCompare(a.session.ngay)||
  b.session.gio_bat_dau.localeCompare(a.session.gio_bat_dau)||a.id-b.id)
 // Classes without sessions are selectable too. Supabase RLS scopes the list.
 const classes=demo?p.sessions.map(s=>({id:s.lop_id,ten_lop:s.lophoc?.ten_lop})):
  p.classes??await pages('lophoc','id,ten_lop')
 return {rows,sessions:p.sessions,classes:new Map(classes.map(c=>[String(c.id),c.ten_lop]))}
}

const detail=['Ngày','Giờ bắt đầu','Lớp học phần','Mã sinh viên','Họ tên','Đầu giờ','Cuối giờ','Trạng thái']
const mark=b=>b?'Có':'Không'
const fields=r=>[r.session.ngay,r.session.gio_bat_dau.slice(0,5),r.className,r.sinhvien?.ma_sv??'',
 r.sinhvien?.ho_ten??'—',mark(r.dau_gio),mark(r.cuoi_gio),labels[r.trang_thai]]
const summaryHeaders=person=>[person?'Sinh viên':'Lớp học phần','Bản ghi',...Object.values(labels),'Chuyên cần']
const totals=t=>[t.total,t.co_mat,t.tre,t.vang]
function sheet(sheet,data,widths){
 return {sheet,stickyRowsCount:1,columns:widths.map(width=>({width})),
  data:data.map((line,i)=>line.map(value=>i?value:{value,fontWeight:'bold',backgroundColor:'#DAF3ED'}))}
}
async function makeFile(rows,format,person){
 const lines=[detail,...rows.map(fields)]
 if(format==='xlsx'){
  const {default:write}=await import('write-excel-file/browser')
  const {total,groups}=summarize(rows,person)
  const summary=[summaryHeaders(person),...[...groups,{...total,name:'Tổng cộng'}].map(g=>
   [g.name,...totals(g),{value:rate(g)/100,type:Number,format:'0.0%'}])]
  return write([sheet('Tổng hợp',summary,[38,14,14,14,14,18]),sheet('Chi tiết',lines,[16,16,28,21,30,13,13,16])]).toBlob()
 }
 const cell=value=>{
  const text=String(value)
  const safe=/^\s*[=+@-]|^[\t\r\n]/.test(text)?"'"+text:text
  return '"'+safe.replaceAll('"','""')+'"'
 }
 return new Blob(['\uFEFF',lines.map(row=>row.map(cell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'})
}

export function reports(ctx){
 const {esc,student,admin}=ctx
 const root=document.querySelector('article')
 root.className='reports'
 root.innerHTML=`<section><h1>Thống kê điểm danh</h1><button id="reportReload">Làm mới</button></section>
 <p>${admin?'Toàn hệ thống':student?'Cá nhân · '+esc(student.ma_sv):'Các lớp đang phụ trách'} · Chỉ tính ca có bản ghi. Chuyên cần = (có mặt + đi trễ) / tổng bản ghi.</p>
 <fieldset><label>Lớp học phần<select id="reportClass"><option value="">Tất cả lớp</option></select></label>
 <label>Từ ngày<input type="date" id="reportFrom"></label><label>Đến ngày<input type="date" id="reportTo"></label>
 ${student?'':'<label>Tìm sinh viên<input id="reportQuery" type="search" placeholder="Tên hoặc mã sinh viên"></label>'}
 <button id="reportClear">Xóa lọc</button></fieldset>
 <div class="reportActions"><label>Tổng hợp theo <select id="reportGroup"><option value="class">Lớp học phần</option>${student?'':'<option value="student">Sinh viên</option>'}</select></label>
 <button data-export="csv">Xuất CSV</button><button class="primary" data-export="xlsx">Xuất Excel</button></div>
 <p aria-live="polite" id="reportMessage"></p><div id="reportBody"></div>`
 const $=s=>root.querySelector(s)
 const body=$('#reportBody'),message=$('#reportMessage'),group=$('#reportGroup')
 const cls=$('#reportClass'),from=$('#reportFrom'),to=$('#reportTo'),query=$('#reportQuery')
 const exports=root.querySelectorAll('[data-export]')
 let data,page=0
 const size=20
 function draw(){
  const invalid=from.value&&to.value&&from.value>to.value
  const term=query?.value.trim().toLowerCase()||''
  const rows=invalid?[]:data.rows.filter(r=>(!cls.value||String(r.session.lop_id)===cls.value)&&
   (!from.value||r.session.ngay>=from.value)&&(!to.value||r.session.ngay<=to.value)&&
   (!term||[r.sinhvien?.ma_sv,r.sinhvien?.ho_ten].some(v=>v?.toLowerCase().includes(term))))
  exports.forEach(b=>b.disabled=!rows.length)
  message.textContent=invalid?'Ngày kết thúc phải từ ngày bắt đầu trở đi.':rows.length?'':'Không có bản ghi phù hợp trong phạm vi của bạn.'
  const person=group.value==='student'
  const {total,groups}=summarize(rows,person)
  const table=(title,heads,items)=>`<div class="panel"><section><h2>${title}</h2></section>
   <div class="scroll"><table><thead><tr>${heads.map(h=>'<th>'+h+'</th>').join('')}</tr></thead><tbody>
   ${items.map(line=>'<tr>'+line.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')}</tbody></table></div></div>`
  body.innerHTML=`<div class="reportStats">${['Bản ghi',...Object.values(labels),'Chuyên cần'].map((h,i)=>
   '<div class="panel">'+h+'<b>'+[...totals(total),percent(total)][i]+'</b></div>').join('')}</div>`
  if(!rows.length)return rows
  body.insertAdjacentHTML('beforeend',table('Tổng hợp',summaryHeaders(person),groups.map(g=>[g.name,...totals(g),percent(g)]))+
   table('Chi tiết · '+rows.length+' bản ghi',detail,rows.slice(page*size,(page+1)*size).map(fields)))
  if(rows.length>size){
   body.insertAdjacentHTML('beforeend',`<section><button id="reportPrev" ${page?'':'disabled'}>Trước</button>Trang ${page+1} / ${Math.ceil(rows.length/size)}<button id="reportNext" ${(page+1)*size>=rows.length?'disabled':''}>Sau</button></section>`)
   $('#reportPrev').onclick=()=>{page--;draw()}
   $('#reportNext').onclick=()=>{page++;draw()}
  }
  return rows
 }
 function reset(){page=0;draw()}
 async function refresh(format){
  const selected=cls.value
  const controls=root.querySelectorAll('button,input,select')
  controls.forEach(b=>b.disabled=true)
  body.replaceChildren()
  message.textContent='Đang kiểm tra quyền và tải dữ liệu…'
  data=null
  try{
   data=await fetchRows(ctx)
   if(!root.isConnected)return
   cls.replaceChildren(new Option('Tất cả lớp',''))
   for(const [id,name] of data.classes)cls.add(new Option(name,id))
   if(selected&&!data.classes.has(selected))throw Error('scope')
   cls.value=selected
   page=0
   const rows=draw()
   if(format&&rows.length){
    exports.forEach(b=>b.disabled=true)
    const file=await makeFile(rows,format,group.value==='student')
    if(!root.isConnected)return
    const link=document.createElement('a')
    link.href=URL.createObjectURL(file)
    link.download='diem-danh-'+new Date().toISOString().slice(0,10)+'.'+format
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),30000)
   }
  }catch{
   data=null
   cls.replaceChildren(new Option('Tất cả lớp',''))
   body.replaceChildren()
   message.textContent='Không thể tải hoặc xuất báo cáo. Hãy kiểm tra quyền truy cập và làm mới.'
  }finally{
   controls.forEach(b=>b.disabled=!data&&b.id!=='reportReload')
   exports.forEach(b=>b.disabled=!data||!body.querySelector('table'))
  }
 }
 $('fieldset').oninput=group.onchange=reset
 $('#reportClear').onclick=()=>{cls.value=from.value=to.value='';if(query)query.value='';reset()}
 $('#reportReload').onclick=()=>refresh()
 exports.forEach(b=>b.onclick=()=>refresh(b.dataset.export))
 refresh()
}
