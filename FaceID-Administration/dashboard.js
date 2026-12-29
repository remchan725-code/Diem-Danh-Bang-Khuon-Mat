import {db,demo} from './data'
import {fetchRows,summarize,percent} from './reports'

const zone='Asia/Ho_Chi_Minh'
const localTime=date=>new Intl.DateTimeFormat('sv-SE',{timeZone:zone,dateStyle:'short',timeStyle:'medium'}).format(date)
async function count(table,filter=q=>q){
 const {count,error}=await filter(db.from(table).select('*',{head:true,count:'exact'}))
 if(error||count==null)throw error||Error('count')
 return count
}

export async function dashboard(ctx,initial){
 const root=document.querySelector('article')
 const {admin,student,esc}=ctx
 const $=s=>root.querySelector(s)
 root.className='overview'
 root.innerHTML='<p role="status">Đang tải tổng quan…</p>'
 try{
  const [data,students,teachers]=await Promise.all([
   fetchRows(ctx,initial),
   admin&&!demo?count('v_sinh_vien_an_toan'):null,
   admin&&!demo?count('nguoidunghethong',q=>q.eq('vai_tro','giang_vien').eq('is_active',true)):null
  ])
  if(!root.isConnected)return
  const {rows,classes,sessions}=data
  const {total:t,groups}=summarize(rows,false)
  const [today,now]=localTime(new Date()).split(' ')
  const date=d=>d.split('-').reverse().join('/')
  const ordered=[...sessions].sort((a,b)=>a.ngay.localeCompare(b.ngay)||a.gio_bat_dau.localeCompare(b.gio_bat_dau))
  const daily=ordered.filter(s=>s.ngay===today)
  const next=ordered.filter(s=>s.ngay>today)
  const people=new Set(rows.map(r=>r.sinh_vien_id)).size
  const cards=admin?[['Hồ sơ sinh viên',students??people],['Giảng viên hoạt động',teachers??'—'],['Lớp học phần',classes.size],['Ca hôm nay',daily.length]]:
   student?[['Lớp đã ghi danh',classes.size],['Ca hôm nay',daily.length],['Lượt đi trễ',t.tre],['Lượt vắng',t.vang]]:
   [['Lớp phụ trách',classes.size],['Ca dạy hôm nay',daily.length],['SV có bản ghi',people],['Lượt vắng',t.vang]]
  const scope=admin?'Toàn hệ thống':student?'Cá nhân · '+esc(student.ma_sv):'Lớp được phân công'
  const legend=[['Có mặt',t.co_mat],['Đi trễ',t.tre],['Vắng',t.vang]]
  const arc=n=>t.total?100*n/t.total:0
  const schedule=s=>{
   const start=s.gio_bat_dau.slice(0,5),end=s.gio_ket_thuc.slice(0,5)
   const state=s.ngay!==today?date(s.ngay):now<s.gio_bat_dau?'Sắp tới':now<s.gio_ket_thuc?'Đang học':'Đã xong'
   return `<button data-lesson="${esc(s.id)}"><b>${start} – ${end}</b>
    <div>${esc(classes.get(String(s.lop_id))||s.lophoc?.ten_lop)}<p>${esc(s.phong_hoc||'Chưa có phòng')}</p></div>
    <span>${state}</span></button>`
  }
  const absences=(student?groups:summarize(rows,true).groups).filter(g=>g.vang).sort((a,b)=>b.vang-a.vang)
  const attention=student?'Lớp có lượt vắng':'Sinh viên vắng nhiều nhất'
  const alerts=absences.slice(0,5).map(g=>`<div class="dashLine"><b>${esc(g.name)}</b><span class="vang">${g.vang} lượt vắng</span></div>`).join('')
  const byClass=groups.sort((a,b)=>b.total-a.total).slice(0,6).map(g=>
   `<div class="dashLine"><div>${esc(g.name)}<p>${g.total} bản ghi</p></div><meter min="0" max="${g.total}" value="${g.total-g.vang}" aria-label="Chuyên cần ${esc(g.name)}"></meter><b>${percent(g)}</b></div>`).join('')
  root.innerHTML=`<section><div><h1>Tổng quan</h1><p>${scope} · ${date(today)} · Giờ Việt Nam</p></div>
   <button id="dashRefresh">Làm mới</button></section>
   <div class="dashMetrics">${cards.map(([label,value])=>`<div class="panel">${label}<b>${value}</b></div>`).join('')}</div>
   <div class="dashGrid">
    <div class="panel"><section><h2>Chuyên cần</h2><button data-go="reports">Thống kê →</button></section>
     <div class="dashChart">
      <div class="dashRing" style="--on:${arc(t.co_mat)}%;--late:${arc(t.co_mat+t.tre)}%;--rest:${t.total?'#cb5262':'#e3ebf0'}"><b>${percent(t)}</b></div>
      <div>${legend.map(([label,n])=>`<div class="dashLine"><i></i>${label}<b>${n}</b></div>`).join('')}</div>
     </div>
     <p>Tất cả ${t.total} bản ghi · Đi trễ được tính có tham dự. Ca chưa ghi nhận không tính vắng.</p></div>
    <div class="panel"><section><h2>${student?'Lịch học':admin?'Lịch hệ thống':'Lịch dạy'} hôm nay</h2><button data-go="schedule">Ca học →</button></section>
     <div class="dashList">${daily.map(schedule).join('')||'<p>Hôm nay không có ca học.</p>'}
      ${next.length?'<h3>Ca tiếp theo sau hôm nay</h3>'+schedule(next[0]):''}</div></div>
    <div class="panel"><h2>Chuyên cần theo lớp</h2><p>Tối đa 6 lớp có nhiều bản ghi nhất</p>${byClass||'<p>Chưa có bản ghi điểm danh.</p>'}</div>
    <div class="panel"><h2>${attention}</h2>
     ${student&&t.vang?'<p>Bạn có '+t.vang+' lượt vắng. Hãy kiểm tra lại lịch sử từng lớp.</p>':''}
     ${alerts||(t.total?'<p>Chưa ghi nhận lượt vắng.</p>':'<p>Chưa có dữ liệu để đánh giá.</p>')}
     <button data-go="book">${student?'Điểm danh của tôi':'Sổ điểm danh'} →</button></div>
   </div>`
  $('#dashRefresh').onclick=()=>dashboard(ctx)
  root.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>document.getElementById(b.dataset.go).click())
  root.querySelectorAll('[data-lesson]').forEach(b=>b.onclick=()=>ctx.openBook(Number(b.dataset.lesson)))
 }catch{
  if(!root.isConnected)return
  root.innerHTML='<p role="alert">Không tải được tổng quan. Hãy kiểm tra kết nối và quyền truy cập.</p><button>Thử lại</button>'
  $('button').onclick=()=>dashboard(ctx)
 }
}
