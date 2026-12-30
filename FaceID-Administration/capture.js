// Keep captured photos in the same file input as uploaded photos.
export function enableCapture(form){
 const input=form.elements.anh,open=form.querySelector('#openCamera')
 const video=form.querySelector('video'),panel=video.parentElement
 const message=form.querySelector('[role=alert]'),take=form.querySelector('#takePhoto')
 const submit=form.querySelector('[type=submit]'),preview=form.querySelector('#capturedPhoto')
 let stream,observer,encoding=false
 input.onchange=()=>{
  preview.hidden=true
  preview.querySelector('canvas').width=0
  message.textContent=''
 }
 form.querySelector('#clearPhotos').onclick=()=>{input.value='';input.onchange()}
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
   take.disabled=true
   stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'user',
    width:{ideal:1280},height:{ideal:720}},audio:false})
   if(!form.isConnected||form.querySelector('[type=submit]').disabled)return stop()
   observer=new MutationObserver(()=>{if(!form.isConnected)stop()})
   observer.observe(document.body,{childList:true,subtree:true})
   window.addEventListener('pagehide',stop)
   stream.getVideoTracks()[0].onended=stop
   video.srcObject=stream
   open.hidden=true
   panel.hidden=false
   await video.play()
   if(stream){
    take.disabled=false
    message.textContent='Nhìn thẳng, giữ mặt ở giữa khung và tránh ánh sáng từ phía sau.'
   }
  }catch{
   stop()
   message.textContent='Không mở được camera. Kiểm tra quyền camera hoặc chọn ảnh có sẵn.'
  }
 }
 form.querySelector('#stopCamera').onclick=stop
 take.onclick=async()=>{
  if(encoding||!stream||!video.videoWidth||!video.videoHeight||video.readyState<2){
   message.textContent='Camera chưa sẵn sàng. Hãy chờ hình ảnh ổn định rồi chụp lại.'
   return
  }
  if(input.files.length>=5){
   message.textContent='Đã đủ 5 ảnh. Chọn lại ảnh nếu muốn thay đổi.'
   return
  }
  const canvas=document.createElement('canvas')
  canvas.width=video.videoWidth
  canvas.height=video.videoHeight
  const current=stream
  encoding=take.disabled=submit.disabled=input.disabled=true
  try{
   canvas.getContext('2d').drawImage(video,0,0)
   const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'))
   if(current!==stream||!form.isConnected)return
   if(!blob?.size)throw Error()
   const files=new DataTransfer()
   for(const f of input.files)files.items.add(f)
   files.items.add(new File([blob],'camera-'+Date.now()+'.png',{type:'image/png'}))
   input.files=files.files
   const thumb=preview.querySelector('canvas')
   thumb.width=320
   thumb.height=Math.round(canvas.height*320/canvas.width)
   thumb.getContext('2d').drawImage(canvas,0,0,thumb.width,thumb.height)
   preview.hidden=false
   message.textContent='Đã chọn '+input.files.length+' ảnh. Kiểm tra ảnh vừa chụp trước khi gửi.'
  }catch{
   message.textContent='Không lưu được ảnh từ webcam. Hãy chụp lại hoặc chọn ảnh có sẵn.'
  }finally{
   encoding=take.disabled=submit.disabled=input.disabled=false
  }
 }
 return stop
}
