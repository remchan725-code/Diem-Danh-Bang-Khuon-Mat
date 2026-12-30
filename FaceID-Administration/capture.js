// Keep captured photos in the same file input as uploaded photos.
export function enableCapture(form){
 const input=form.elements.anh,open=form.querySelector('#openCamera')
 const video=form.querySelector('video'),panel=video.parentElement
 const message=form.querySelector('[role=alert]'),take=form.querySelector('#takePhoto')
 let stream,observer
 function stop(){
  observer?.disconnect()
  stream?.getTracks().forEach(track=>track.stop())
  video.srcObject=stream=null
  panel.hidden=true
  open.hidden=false
  open.disabled=false
  window.removeEventListener('pagehide',stop)
 }
 open.onclick=async()=>{
  open.disabled=true
  message.textContent=''
  try{
   stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'user'},audio:false})
   if(!form.isConnected||form.querySelector('[type=submit]').disabled)return stop()
   observer=new MutationObserver(()=>{if(!form.isConnected)stop()})
   observer.observe(document.body,{childList:true,subtree:true})
   window.addEventListener('pagehide',stop)
   stream.getVideoTracks()[0].onended=stop
   video.srcObject=stream
   open.hidden=true
   panel.hidden=false
   await video.play()
  }catch{
   stop()
   message.textContent='Không mở được camera. Kiểm tra quyền camera hoặc chọn ảnh có sẵn.'
  }
 }
 form.querySelector('#stopCamera').onclick=stop
 take.onclick=()=>{
  if(!video.videoWidth||!video.videoHeight)return
  if(input.files.length>=5){
   message.textContent='Đã đủ 5 ảnh. Chọn lại ảnh nếu muốn thay đổi.'
   return
  }
  const canvas=document.createElement('canvas')
  canvas.width=video.videoWidth
  canvas.height=video.videoHeight
  canvas.getContext('2d').drawImage(video,0,0)
  const current=stream
  canvas.toBlob(blob=>{
   if(!blob||current!==stream||!form.isConnected||input.files.length>=5)return
   const files=new DataTransfer()
   for(const f of input.files)files.items.add(f)
   files.items.add(new File([blob],'camera-'+Date.now()+'.jpg',{type:'image/jpeg'}))
   input.files=files.files
   message.textContent='Đã chọn '+input.files.length+' ảnh.'
  },'image/jpeg',0.92)
 }
 return stop
}
