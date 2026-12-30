import {createClient} from '@supabase/supabase-js'
const url=import.meta.env.VITE_SUPABASE_URL
const key=import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
export const demo=import.meta.env.DEV&&!url&&!key
const sessionKey=url?'faceid-'+new URL(url).host+'-auth':''
const recovery=new URLSearchParams(location.hash.slice(1)).has('access_token')
let remember=false
let temporary=recovery?new Map():null
export function rememberSession(value){
 remember=value
}
export function clearSession(){
 for(const store of [sessionStorage,localStorage])store.removeItem(sessionKey)
}
const storage={
 getItem(k){
  if(temporary)return temporary.get(k)??null
  const tab=sessionStorage.getItem(k)
  if(tab!==null)return tab
  const saved=localStorage.getItem(k)
  if(saved&&k===sessionKey)remember=true
  return saved
 },
 setItem(k,v){
  if(temporary){temporary.set(k,v);return}
  const dest=remember?localStorage:sessionStorage
  dest.setItem(k,v)
  if(k===sessionKey)(remember?sessionStorage:localStorage).removeItem(k)
 },
 removeItem(k){
  if(temporary){temporary.delete(k);return}
  localStorage.removeItem(k)
  sessionStorage.removeItem(k)
 }
}
export function endRecovery(success){
 const value=temporary?.get(sessionKey)
 temporary=null
 remember=false
 if(success&&value)storage.setItem(sessionKey,value)
}
export const db=url&&key?createClient(url,key,{auth:{storage,storageKey:sessionKey,persistSession:true,autoRefreshToken:true,detectSessionInUrl:false}}):null

export const sampleSessions=[['CNTT 01','07:30','09:30'],['CNTT 02','10:00','12:00'],['CNTT 03','13:30','15:30']].map(([ten_lop,start,end],i)=>({
 id:201+i,lop_id:i+1,lophoc:{ten_lop},ngay:new Date(Date.now()+(i===2?3:-2)*86400000).toISOString().slice(0,10),
 gio_bat_dau:start,gio_ket_thuc:end,phong_hoc:'A'+(301+i),hinh_thuc:'tai_lop',loai_ca:'lich_goc',
 dotdiemdanh:i===2?[]:['dau_gio','cuoi_gio'].map(loai=>({loai,trang_thai:'dong',giang_vien_id:'demo'}))
}))
const samples=sampleSessions.map((s,k)=>['Nguyễn Minh Anh','Trần Quốc Bảo','Lê Khánh Chi','Phạm Tiến Dũng','Đỗ Thu Hà','Vũ Hoàng Long','Bùi Nhật Minh','Hoàng Gia Hân','Trần Hải Nam','Lý Ngọc Mai'].slice(k===2?10:k*2).map((ho_ten,i)=>({
 id:101+i+k*10,sinhvien:{ho_ten,ma_sv:'SV'+(24001+i+k*10)},dau_gio:true,cuoi_gio:i!==4,trang_thai:i===4?'vang':i===2?'tre':'co_mat'
})))
export async function read(query){
 const {data,error}=await query
 if(error) throw error
 return data
}
export async function pages(table,columns,filter=q=>q,order='id'){
 const all=[]
 for(;;){
 const query=filter(db.from(table).select(columns)).order(order)
 // Avoid rescanning earlier attendance records under RLS on each page.
 if(table==='lichsudiemdanh'&&order==='id'&&columns.split(',').includes('id')){
  if(all.length)query.gt('id',all.at(-1).id)
  query.limit(500)
 }else query.range(all.length,all.length+499)
 const rows=await read(query)
 all.push(...rows)
 if(rows.length<500)return all
 }
}
export async function load(user){
 if(demo)return {ho_ten:'Nguyễn Hoài An',admin:true,move:true,edit:true,sessions:sampleSessions}
 const profile=await read(db.from('nguoidunghethong').select('ho_ten,vai_tro').eq('user_id',user.id).eq('is_active',true).maybeSingle())
 if(!profile)return {blocked:'Tài khoản chưa được phân quyền hoặc đã ngừng hoạt động.'}
 if(profile.vai_tro==='sinh_vien'){
  const student=await read(db.from('v_sinh_vien_an_toan')
   .select('id,ma_sv,ho_ten,khoa,co_vector_khuon_mat').eq('user_id',user.id).maybeSingle())
  if(!student)return {blocked:'Tài khoản chưa liên kết hồ sơ sinh viên. Vui lòng liên hệ quản trị viên.'}
  const [sessions,classes,history]=await Promise.all([
   loadSessions(),pages('lophoc','id,ten_lop'),
   pages('lichsudiemdanh','id,ca_hoc_id,dau_gio,cuoi_gio,trang_thai',q=>q.eq('sinh_vien_id',student.id))
  ])
  return {...profile,ho_ten:student.ho_ten,student,admin:false,move:false,edit:false,sessions,classes,history}
 }
 const admin=profile.vai_tro==='dev_admin'
 if(!admin&&profile.vai_tro!=='giang_vien')throw Error()
 const rights=admin?null:await read(db.from('cauhinhquyengiangvien').select('cho_phep_doi_ca,cho_phep_chinh_sua_diem_danh').eq('id',1).maybeSingle())
 return {...profile,admin,move:admin||rights?.cho_phep_doi_ca,edit:admin||rights?.cho_phep_chinh_sua_diem_danh,
 sessions:await loadSessions()}
}
export function loadSessions(){
 return demo?sampleSessions:pages('cahoc','id,lop_id,ngay,gio_bat_dau,gio_ket_thuc,phong_hoc,hinh_thuc,loai_ca,lophoc(ten_lop),dotdiemdanh(loai,trang_thai,mo_luc,dong_luc)')
}
export function records(id){
 return demo?(samples[id-201]??[]):pages('lichsudiemdanh','id,sinh_vien_id,sinhvien(ho_ten,ma_sv),dau_gio,cuoi_gio,trang_thai',q=>q.eq('ca_hoc_id',id))
}
export async function save(row,fields,reason){
 const move='ngay' in fields
 if(demo){
 if(move&&samples[row.id-201]?.length)throw {code:"22023"};
 const changed=Object.keys(fields).some(k=>row[k]!==fields[k])
 Object.assign(row,fields)
 return changed
 }
 const result=await read(move?db.rpc('rpc_doi_ca_hoc',{p_ca_hoc_id:row.id,p_ngay_moi:fields.ngay,p_gio_bat_dau_moi:fields.gio_bat_dau,p_gio_ket_thuc_moi:fields.gio_ket_thuc,p_ly_do:reason}):
 db.rpc('rpc_dieu_chinh_diem_danh',{p_diem_danh_id:row.id,p_trang_thai_moi:fields.trang_thai,p_ly_do:reason}))
 if(result?.id!==row.id||typeof result.changed!=='boolean')throw Error()
 return result.changed
}

