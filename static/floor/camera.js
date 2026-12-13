// Pointer capture keeps one continuous gesture when the cursor leaves the canvas.
export function navigation(T,canvas,camera,{pick,inspect,hover,invalidate}){
  const points=new Map(), clamp=T.MathUtils.clamp
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches
  const center=new T.Vector3()
  let yaw=0,pitch=0,radius=10,rings=false,flight=null,panMode=false,press=null
  const snapshot=()=>({center:center.clone(),yaw,pitch,radius})
  function pose(dest,ms=620){
    flight={from:snapshot(),dest,start:performance.now(),ms:reduced?0:ms}
    flight.dest.yaw=yaw+Math.atan2(Math.sin(dest.yaw-yaw),Math.cos(dest.yaw-yaw))
    invalidate()
  }
  function apply(now){
    if(flight){
      const {from,dest,start,ms}=flight,t=ms?clamp((now-start)/ms,0,1):1
      const k=t*t*(3-2*t)
      center.lerpVectors(from.center,dest.center,k)
      yaw=T.MathUtils.lerp(from.yaw,dest.yaw,k)
      pitch=T.MathUtils.lerp(from.pitch,dest.pitch,k)
      radius=T.MathUtils.lerp(from.radius,dest.radius,k)
      if(t>=1)flight=null
    }
    camera.position.setFromSphericalCoords(radius,Math.PI/2-pitch,yaw).add(center)
    camera.lookAt(center)
    camera.updateMatrixWorld()
    return !!flight
  }
  function home(isRings=rings,ms=600){
    rings=isRings
    camera.fov=rings?30:48
    camera.updateProjectionMatrix()
    const aspect=camera.aspect
    pose(rings?{center:new T.Vector3(0,0,1.05),radius:Math.max(7.85,10.1/aspect)/Math.tan(Math.PI/12),pitch:aspect<1?1.09:.79,yaw:0}:
      {center:new T.Vector3(0,1.48,0),radius:Math.min(36,Math.max(13.8,6+18/aspect)),pitch:aspect<1?.335:.228,yaw:0},ms)
  }
  function outside(){
    pose({center:new T.Vector3(0,.8,0),radius:Math.min(46,Math.max(24,27/camera.aspect)),yaw:-.57,pitch:.8})
  }
  function focus(at,board=false,ms=720){
    const r= rings?Math.max(8,6.4/camera.aspect):board?Math.max(4.4,6.65/camera.aspect):Math.max(1.91,1.64/camera.aspect)
    pose({center:at.clone(),yaw:rings?yaw:0,pitch:rings?.86:board?.075:.22,radius:r},ms)
  }
  function rotate(dx,dy){
    flight=null
    yaw-=dx*.006
    pitch=clamp(pitch+dy*.005,rings?.48:.04,1.48)
    invalidate()
  }
  function pan(dx,dy){
    flight=null
    const m=2*radius*Math.tan(camera.fov*Math.PI/360)/canvas.clientHeight
    const h=-dx*m,d=-dy*m/Math.max(.46,Math.sin(pitch))
    center.x=clamp(center.x+h*Math.cos(yaw)+d*Math.sin(yaw),-10,10)
    center.z=clamp(center.z-h*Math.sin(yaw)+d*Math.cos(yaw),-10,10)
    invalidate()
  }
  function zoom(factor){
    flight=null
    radius=clamp(radius*factor,rings?4:.88,rings?Math.max(60,46/camera.aspect):52)
    invalidate()
  }
  canvas.onwheel=e=>{
    e.preventDefault()
    zoom(Math.exp(clamp(e.deltaY*(e.deltaMode? .045:.0016),-.48,.48)))
  }
  function pinch(){
    const [a,b]=points.values()
    return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.max(10,Math.hypot(a.x-b.x,a.y-b.y))}
  }
  const pos=e=>({x:e.clientX,y:e.clientY})
  canvas.oncontextmenu=e=>e.preventDefault()
  canvas.onpointerdown=e=>{
    if(points.size>=2)return
    canvas.focus({preventScroll:true})
    canvas.setPointerCapture(e.pointerId)
    points.set(e.pointerId,pos(e))
    press=points.size===1&&e.button===0?pos(e):null
    hover(null)
    canvas.style.cursor='grabbing'
  }
  canvas.onpointermove=e=>{
    const prev=points.get(e.pointerId)
    if(!prev){
      if(!points.size&&e.pointerType==='mouse'){
        const key=pick(e)
        canvas.style.cursor=key?'pointer':panMode?'move':'grab'
        hover(key,e)
      }
      return
    }
    if(press&&Math.hypot(e.clientX-press.x,e.clientY-press.y)<6)return
    press=null
    const pair=points.size===2&&pinch()
    points.set(e.pointerId,pos(e))
    if(pair){
      const next=pinch()
      zoom(pair.d/next.d)
      pan(next.x-pair.x,next.y-pair.y)
    }else{
      const change=panMode||e.shiftKey||e.buttons===2?pan:rotate
      change(e.clientX-prev.x,e.clientY-prev.y)
    }
  }
  function end(e){
    if(!points.delete(e.pointerId))return
    const tap=press&&e.type==='pointerup'&&Math.hypot(e.clientX-press.x,e.clientY-press.y)<6
    press=null
    canvas.style.cursor=panMode?'move':'grab'
    if(tap){
      const k=pick(e)
      if(k)inspect(k)
    }
  }
  canvas.onpointercancel=canvas.onlostpointercapture=canvas.onpointerup=end
  canvas.onpointerleave=()=>hover(null)
  canvas.onkeydown=e=>{
    const arrow={ArrowRight:[-32,0],ArrowLeft:[32,0],ArrowUp:[0,30],ArrowDown:[0,-30]}[e.key]
    if(arrow)(e.shiftKey||panMode?pan:rotate)(...arrow)
    else if(['+','=','-'].includes(e.key))zoom(e.key==='-'?1.2:1/1.2)
    else return
    e.preventDefault()
  }
  return {apply,home,focus,zoom,outside,pose,snapshot,panMode:()=>panMode=!panMode}
}
