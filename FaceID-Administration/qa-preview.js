import {createServer} from 'node:https'
import {randomUUID,X509Certificate,createHash} from 'node:crypto'
import {execFileSync} from 'node:child_process'

// The key and certificate live only in this process. Trust only this public key
// in the disposable Edge profile, never in the system certificate store.
export function qaCertificate(python){
 const tls=JSON.parse(execFileSync(python,['../tests/qa_certificate.py'],{encoding:'utf8'}))
 const spki=new X509Certificate(tls.cert).publicKey.export({format:'der',type:'spki'})
 return {tls,pin:createHash('sha256').update(spki).digest('base64')}
}

export async function previewTest({page,authUrl,restUrl,api,tls}){
 const key=randomUUID()
 const preview=new URL(process.env.FACEID_QA_PREVIEW)
 const origin=preview.origin
 if(!/^https:\/\/diem-danh-bang-khuon-[a-z0-9]+-to-doi-vibe-code\.vercel\.app$/.test(origin))throw Error('Unexpected Preview origin')
 const local='https://127.0.0.1:37418'
 const gateway=createServer(tls,async(req,res)=>{
  const deny=(code=403)=>{res.writeHead(code,{'Cache-Control':'no-store'});res.end()}
  try{
   if(req.headers.origin!==origin)return deny()
   const url=new URL(req.url,'http://localhost')
   const path=url.pathname
   const method=req.method==='OPTIONS'?req.headers['access-control-request-method']:req.method
   let target
   if(method==='POST'&&['/auth/v1/token','/auth/v1/logout'].includes(path))target=authUrl+path.slice(8)
   if(['GET','HEAD'].includes(method)&&/^\/rest\/v1\/(nguoidunghethong|lophoc|lophoc_sinhvien|v_sinh_vien_an_toan|v_yeu_cau_khuon_mat_an_toan|cahoc|cauhinhquyengiangvien|lichsudiemdanh)$/.test(path))target=restUrl+path.slice(8)
   if(method==='POST'&&['/rest/v1/rpc/rpc_duyet_yeu_cau_khuon_mat','/rest/v1/rpc/face_revoke_self'].includes(path))target=restUrl+path.slice(8)
   if(['GET','POST'].includes(method)&&path==='/api/v1/yeu-cau-khuon-mat')target=api+path
   if(!target)return deny()
   res.setHeader('access-control-allow-origin',origin)
   res.setHeader('access-control-allow-private-network','true')
   res.setHeader('access-control-allow-methods','GET, HEAD, POST, OPTIONS')
   res.setHeader('access-control-allow-headers','apikey,authorization,x-client-info,x-supabase-api-version,accept-profile,content-profile,content-type,prefer,range,range-unit,x-qa-gate')
   res.setHeader('access-control-expose-headers','content-range')
   if(req.method==='OPTIONS')return deny(204)
   if(req.headers['x-qa-gate']!==key)return deny()
   const headers={}
   for(const k of ['authorization','accept','content-type','prefer','range','range-unit'])if(req.headers[k])headers[k]=req.headers[k]
   const chunks=[]
   let bytes=0
   for await(const chunk of req){
    bytes+=chunk.length
    if(bytes>2*1024*1024)return deny(413)
    chunks.push(chunk)
   }
   const result=await fetch(target+url.search,{method,headers,redirect:'error',
    body:bytes?Buffer.concat(chunks):undefined,signal:AbortSignal.timeout(60000)})
   res.setHeader('cache-control','no-store')
   for(const k of ['content-range','content-type'])if(result.headers.has(k))res.setHeader(k,result.headers.get(k))
   res.writeHead(result.status)
   res.end(Buffer.from(await result.arrayBuffer()))
   if(path.startsWith('/api/')||path.includes('/rpc/')||!result.ok)console.log('Gateway',method,path,result.status)
  }catch{if(!res.headersSent)deny(502);else res.destroy()}
 })
 await new Promise((ok,fail)=>gateway.once('error',fail).listen(37418,'127.0.0.1',ok))
 const close=()=>{gateway.close();gateway.closeAllConnections()}
 try{
  await page.context().grantPermissions(['local-network-access'],{origin})
  await page.route('**/*',async route=>{
   const req=route.request(),url=new URL(req.url())
   if(url.origin===local)return route.continue({headers:{...req.headers(),'x-qa-gate':key}})
   if(url.origin===origin&&req.method()==='GET'&&['document','script','stylesheet','image','font'].includes(req.resourceType()))return route.continue()
   return route.abort()
  })
  page.on('requestfailed',r=>console.log('failed',new URL(r.url()).pathname,r.failure()?.errorText))
  await page.goto(preview.href,{waitUntil:'domcontentloaded'}).catch(()=>{throw Error('Preview unavailable')})
  await page.locator('[type=email]').waitFor({timeout:10000})
  console.log('Preview',origin,await page.title())
  return close
 }catch(e){close();throw e}
}
