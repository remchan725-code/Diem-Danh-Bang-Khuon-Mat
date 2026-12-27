import {createClient} from '@supabase/supabase-js'
const url=import.meta.env.VITE_SUPABASE_URL
const key=import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
export const demo=!url&&!key
export const db=url&&key?createClient(url,key,{auth:{persistSession:false,detectSessionInUrl:false}}):null

const sessions=[['CNTT 01','07:30','09:30'],['CNTT 02','10:00','12:00'],['CNTT 03','13:30','15:30']].map(([ten_lop,start,end],i)=>({
 id:201+i,lophoc:{ten_lop},ngay:'2026-12-27',gio_bat_dau:start,gio_ket_thuc:end,phong_hoc:'A'+(301+i)
}))
const samples=sessions.map((s,k)=>['Nguyễn Minh Anh','Trần Quốc Bảo','Lê Khánh Chi','Phạm Tiến Dũng','Đỗ Thu Hà','Vũ Hoàng Long','Bùi Nhật Minh','Hoàng Gia Hân','Trần Hải Nam','Lý Ngọc Mai'].slice(k===2?10:k*2).map((ho_ten,i)=>({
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
 const rows=await read(filter(db.from(table).select(columns)).order(order).range(all.length,all.length+499))
 all.push(...rows)
 if(rows.length<500)return all
 }
}
export async function load(user){
 if(demo)return {ho_ten:'Nguyễn Hoài An',admin:true,move:true,edit:true,sessions}
 const profile=await read(db.from('nguoidunghethong').select('ho_ten,vai_tro').eq('user_id',user.id).eq('is_active',true).single())
 const admin=profile.vai_tro==='dev_admin'
 if(!admin&&profile.vai_tro!=='giang_vien')throw Error()
 const rights=admin?null:await read(db.from('cauhinhquyengiangvien').select('cho_phep_doi_ca,cho_phep_chinh_sua_diem_danh').eq('id',1).maybeSingle())
 return {...profile,admin,move:admin||rights?.cho_phep_doi_ca,edit:admin||rights?.cho_phep_chinh_sua_diem_danh,
 sessions:await pages('cahoc','id,ngay,gio_bat_dau,gio_ket_thuc,phong_hoc,lophoc(ten_lop)')}
}
export function records(id){
 return demo?samples[id-201]:pages('lichsudiemdanh','id,sinh_vien_id,sinhvien(ho_ten,ma_sv),dau_gio,cuoi_gio,trang_thai',q=>q.eq('ca_hoc_id',id))
}
export async function save(row,fields,reason){
 const move='ngay' in fields
 if(demo){
 if(move&&samples[row.id-201].length)throw {code:"22023"};
 const changed=Object.keys(fields).some(k=>row[k]!==fields[k])
 Object.assign(row,fields)
 return changed
 }
 const result=await read(move?db.rpc('rpc_doi_ca_hoc',{p_ca_hoc_id:row.id,p_ngay_moi:fields.ngay,p_gio_bat_dau_moi:fields.gio_bat_dau,p_gio_ket_thuc_moi:fields.gio_ket_thuc,p_ly_do:reason}):
 db.rpc('rpc_dieu_chinh_diem_danh',{p_diem_danh_id:row.id,p_trang_thai_moi:fields.trang_thai,p_ly_do:reason}))
 if(result?.id!==row.id||typeof result.changed!=='boolean')throw Error()
 return result.changed
}

