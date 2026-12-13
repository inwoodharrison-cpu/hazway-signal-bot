import * as T from './three.module.min.js'
import {buildHall} from './hall.js'
import {buildRings} from './rings.js'
import {navigation} from './camera.js'
import {inspector} from './inspector.js'

const paths={
  home:'M3 11 12 3l9 8M5 10v10h5v-6h4v6h5V10',
  outside:'M12 2 2 7v10l10 5 10-5V7L12 2M2 7l10 5 10-5M12 12v10',
  pan:'M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3M19 9l3 3-3 3',
  minus:'M5 12h14',plus:'M5 12h14M12 5v14',
  expand:'M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6',
  shrink:'M3 9h6V3M15 3v6h6M21 15h-6v6M9 21v-6H3',
  prev:'M15 5l-7 7 7 7',next:'M9 5l7 7-7 7',close:'M6 6l12 12M18 6 6 18',
  council:'M2 8l10-5 10 5H2M5 11v6M12 11v6M19 11v6M2 20h20'
}
const icon=k=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[k]+'"/></svg>'

export function mount(root,source,onFailure){
  const el=s=>root.querySelector(s),team=root.closest('#team'),view=el('#viewport')
  const canvas=el('canvas'),hint=el('#guide'),tip=el('#hoverAgent'),quote=el('#quote')
  const action=k=>el('[data-action="'+k+'"]')
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches
  let data=source(),mode=null,active,focused=null,returnPose=null,visible=false
  let userMoved=false,meeting=false,started=0,following=false,seen=null,lastTime=0,clock=0
  let raf=0,dirty=true,disabled=false,autoFrame=true
  const context=canvas.getContext('webgl2',{antialias:navigator.hardwareConcurrency>4,alpha:false,powerPreference:'high-performance'})
  if(!context)throw new Error('WebGL 2 unavailable')
  const info=context.getExtension('WEBGL_debug_renderer_info')
  const software=info&&/swiftshader|llvmpipe|software/i.test(context.getParameter(info.UNMASKED_RENDERER_WEBGL))
  const renderer=new T.WebGLRenderer({canvas,context})
  const camera=new T.PerspectiveCamera(48,1,.035,125)
  const ray=new T.Raycaster(),cursor=new T.Vector2()
  const cache={},keys=Object.keys(data.agents)
  const panel=inspector(root,data)
  const nav=navigation(T,canvas,camera,{pick,inspect,hover,invalidate:()=>{dirty=true;autoFrame=false}})
  for(const b of root.querySelectorAll('[data-action]')){
    b.title=b.getAttribute('aria-label')
    b.innerHTML=icon(b.dataset.action)+b.textContent
  }
  action('outside').insertAdjacentHTML('beforeend','<span>Outside</span>')
  function size(){
    const w=view.clientWidth,h=view.clientHeight
    if(!w||!h||!mode)return
    lastWidth=w;lastHeight=h
    const ratio=Math.min(devicePixelRatio,2,Math.sqrt((software?780000:2200000)/(w*h)))
    if(renderer.getPixelRatio()!==ratio)renderer.setPixelRatio(ratio)
    renderer.setSize(w,h,false)
    camera.aspect=w/h;camera.updateProjectionMatrix()
    if(autoFrame){nav.home(mode==='rings',0);autoFrame=true}
    else if(focused)nav.focus(active.focus(focused),focused==='council',720)
    dirty=true
  }
  let lastWidth=0,lastHeight=0
  const resize=new ResizeObserver(()=>{
    if(lastWidth!==view.clientWidth||lastHeight!==view.clientHeight)size()
  })
  resize.observe(view)
  new IntersectionObserver(([e])=>{visible=e.isIntersecting;dirty=true;start()}).observe(root)
  function pick(e){
    const r=canvas.getBoundingClientRect()
    cursor.set((e.clientX-r.left)/r.width*2-1,1-(e.clientY-r.top)/r.height*2)
    ray.setFromCamera(cursor,camera)
    const hit=ray.intersectObjects(active.targets,false).find(h=>h.object.visible)
    return hit?.object.userData.key
  }
  function hover(k,e){
    tip.hidden=!k
    active?.highlight?.(k)
    dirty=true
    if(!k)return
    const r=canvas.getBoundingClientRect()
    tip.textContent=k==='council'?'Council · trade briefing':data.agents[k].name+' · '+data.agents[k].status
    tip.style.left=Math.max(2,Math.min(r.width-tip.offsetWidth-6,e.clientX-r.left+14))+'px'
    tip.style.top=Math.max(2,e.clientY-r.top-40)+'px'
  }
  function guide(){
    const touch=matchMedia('(pointer:coarse)').matches
    const head=meeting?'Council meeting  ·  ':action('pan').getAttribute('aria-pressed')==='true'?'Pan mode  ·  ':''
    hint.textContent=head+(focused?'Choose another agent or close to return':touch?'Drag to orbit · Pinch to zoom · Tap to inspect':'Drag to orbit    ·    Scroll to zoom    ·    Select '+(mode==='rings'?'an agent':'a screen'))
    action('council').classList.toggle('active',meeting)
  }
  function syncExpanded(){
    const full=team.classList.contains('expanded'),b=action('expand')
    b.innerHTML=icon(full?'shrink':'expand')
    b.title=full?'Exit expanded view':'Expand view'
    b.setAttribute('aria-label',b.title)
  }
  function expand(){
    team.classList.toggle('expanded')
    syncExpanded()
    if(!team.classList.contains('expanded'))team.scrollIntoView({block:'center'})
  }
  function close(restore=true){
    focused=null
    panel(null,data)
    if(restore&&returnPose)nav.pose(returnPose)
    returnPose=null
    guide()
  }
  function inspect(key){
    following=false
    hover(null)
    if(!focused)returnPose=nav.snapshot()
    focused=key
    panel(key,data)
    size()
    nav.focus(active.focus(key),key==='council')
    guide()
  }
  function meet(){
    if(disabled)return
    if(mode!=='floor')team.querySelector('[data-v=floor]').click()
    data=source()
    if(!data.council){inspect('council');return}
    seen=meetingID(data.council)
    close(false)
    size()
    meeting=true
    started=performance.now()
    following=true;userMoved=false
    nav.pose({center:new T.Vector3(0,1,0),yaw:-.32,pitch:.72,radius:Math.min(38,Math.max(16,21/camera.aspect))},900)
    refresh()
    guide()
  }
  function meetingID(c){return c&&[c.t,c.side,c.entry,c.strat,c.sim].join('|')}
  function refresh(){
    if(!mode||disabled)return
    data=source()
    active.update(data)
    panel(focused,data)
    const stale=!data.receivedAt||Date.now()-data.receivedAt>12000
    const tag=stale?'OFFLINE':data.sim?'SIM':data.preview?'DEMO':'XAUUSD'
    const fields=[[tag,data.price],['Bias',data.bias],['Market',data.market]]
    if(!quote.childElementCount)for(const _ of fields)quote.insertAdjacentHTML('beforeend','<span><small></small><strong></strong></span>')
    fields.forEach(([label,value],i)=>{
      const node=quote.children[i]
      node.firstChild.textContent=label
      node.lastChild.textContent=value
    })
    const c=data.council
    const id=meetingID(c)
    if(!c&&meeting){following=meeting=false;guide()}
    const fresh=c&&!stale&&Date.now()-Date.parse(c.t)<120000
    if(mode==='rings')action('council').classList.toggle('active',!!fresh)
    if(id&&id!==seen&&mode==='floor'&&visible&&!stale){
      seen=id
      if(fresh){
        // Never pull the camera away while someone is reading a log.
        if(!focused){meet();return}
        meeting=true;started=performance.now();following=false;userMoved=true;guide()
      }
    }
    dirty=true
  }
  function show(name){
    if(disabled)return
    mode=name
    close(false)
    following=meeting=false
    if(!mode)return
    if(!cache[mode]){
      const scene=new T.Scene()
      const build=mode==='floor'?buildHall:buildRings
      cache[mode]={scene,...build(T,scene,keys,()=>{dirty=true})}
    }
    active=cache[mode]
    if(software)active.scene.environment=null
    action('outside').hidden=mode==='rings'
    hover(null);syncExpanded();guide()
    autoFrame=true
    size()
    refresh()
    start()
  }
  function fail(err){
    disabled=true
    resize.disconnect()
    clearInterval(timer)
    renderer.dispose()
    onFailure(err)
  }
  const timer=setInterval(()=>{if(visible&&!document.hidden){try{refresh()}catch(e){fail(e)}}},1600)
  function start(){
    if(!raf&&mode&&visible&&!disabled&&!document.hidden)raf=requestAnimationFrame(render)
  }
  function render(now){
    raf=0
    if(!mode||!visible||document.hidden||disabled)return
    try{
      const since=now-started
      if(meeting&&following&&since>9600){
        following=false
        nav.pose({center:new T.Vector3(0,1.85,-2.8),yaw:0,pitch:.2,radius:Math.max(8.2,7.25/camera.aspect)},1900)
      }
      if(meeting&&since>36000){
        meeting=false;guide()
        if(!focused&&!userMoved){nav.home(false,1100);autoFrame=true}
      }
      if(dirty||((!reduced&&!software)||meeting)&&now-lastTime>(software?145:40)){
        clock=now/1000
        lastTime=now
        dirty=nav.apply(now)
        active.animate(clock,camera,meeting,focused)
        renderer.render(active.scene,camera)
        el('#studioMessage').hidden=true
      }
      start()
    }catch(e){fail(e)}
  }
  document.addEventListener('visibilitychange',()=>{if(!document.hidden){refresh();start()}})
  canvas.addEventListener('webglcontextlost',()=>fail(new Error('WebGL context lost')))
  for(const event of ['wheel','pointerdown','keydown'])canvas.addEventListener(event,()=>{following=false;userMoved=true})
  el('#agentPick').onchange=e=>{if(e.target.value)inspect(e.target.value)}
  root.onclick=e=>{
    const b=e.target.closest('[data-action]')
    if(!b)return
    following=false
    userMoved=true
    const cmd=b.dataset.action
    switch(cmd){
      case 'home':close(false);nav.home(mode==='rings');autoFrame=true;break
      case 'outside':close(false);nav.outside();break
      case 'expand':expand();break
      case 'close':close();canvas.focus({preventScroll:true});break
      case 'plus':nav.zoom(.78);break
      case 'minus':nav.zoom(1.28);break
      case 'pan':b.setAttribute('aria-pressed',nav.panMode());guide();break
      case 'prev':case 'next':inspect(keys[(keys.indexOf(focused)+(cmd==='prev'?-1:1)+keys.length)%keys.length]);break
      case 'council':if(mode==='rings')team.querySelector('[data-v=floor]').click();inspect('council');break
      case 'gather':meet();break
    }
  }
  document.addEventListener('keydown',e=>{
    if(e.key!=='Escape'||disabled)return
    if(!mode){if(team.classList.contains('expanded'))team.querySelector('#exitGrid').click();return}
    if(focused)close()
    else if(team.classList.contains('expanded'))expand()
  })
  return {show,meet}
}
