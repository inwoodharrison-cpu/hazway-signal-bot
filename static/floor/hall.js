import {buildOffice} from './office.js'
import {buildStations} from './stations.js'
import {buildBoardroom} from './boardroom.js'
import {buildCrew} from './crew.js'
import {drawBriefing} from './briefing.js'

// One common material environment. The skyline is a cylindrical panorama, so
// even when zoomed all the way out the camera can never hit the backdrop.
function lighting(T,scene,invalidate){
  const sky=new T.TextureLoader().load('/static/floor/london.webp',invalidate)
  sky.colorSpace=T.SRGBColorSpace
  sky.wrapS=T.MirroredRepeatWrapping
  const dome=new T.Mesh(new T.SphereGeometry(82,48,24),new T.ShaderMaterial({
    side:T.BackSide,depthWrite:false,uniforms:{city:{value:sky}},
    vertexShader:`varying vec3 ray;void main(){
      ray=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
    }`,
    fragmentShader:`uniform sampler2D city;varying vec3 ray;
    void main(){
      vec3 d=normalize(ray);
      float v=.526+asin(d.y)*2.05;
      vec2 uv=vec2(.5+atan(d.x,-d.z)*.63662,v);
      vec3 sky=texture2D(city,uv).rgb;
      vec3 outer=vec3(.002,.006,.013);
      float fade=smoothstep(.001,.21,v)*(1.-smoothstep(.86,.999,v));
      gl_FragColor=vec4(mix(outer,sky*.85,fade),1.);
      #include <colorspace_fragment>
    }`
  }))
  dome.renderOrder=-3
  scene.add(dome)
  // Procedural soft boxes for metallic highlights, avoiding an external HDRI.
  const c=document.createElement('canvas')
  c.width=512;c.height=256
  const g=c.getContext('2d'),gradient=g.createLinearGradient(0,0,0,256)
  for(const [y,color] of [[0,'#545669'],[.4,'#838da0'],[.48,'#2b374f'],[.57,'#171a23'],[1,'#353137']])gradient.addColorStop(y,color)
  g.fillStyle=gradient;g.fillRect(0,0,512,256)
  for(let i=0;i<12;i++){
    g.fillStyle=i%2?'#fff0d6':'#d1e7ff'
    g.fillRect(42*i,65,29,6)
    if(i%3===0)g.fillRect(42*i,96,12,45)
  }
  const env=new T.CanvasTexture(c);env.mapping=T.EquirectangularReflectionMapping;env.colorSpace=T.SRGBColorSpace
  scene.environment=env
  scene.environmentIntensity=.64
  scene.add(new T.HemisphereLight(0xfff1de,0x827e94,1.05))
  function lamp(x,y,z,color,power){
    const l=new T.DirectionalLight(color,power)
    l.position.set(x,y,z);scene.add(l)
  }
  lamp(4,8,3,0xffdfb0,1.34)
  lamp(-6,4,-7,0x9fcaff,1.9)
  return dome
}

function monitor(ctx,agent,tf,cs,top){
  const {name,code,status,color,note,lines}=agent
  const ink='#dcecff', mint='#51f0c1', gold='#f7cc81', red='#ff667b'
  const rect=(x,y,w,h,c)=>{ctx.fillStyle=c;ctx.fillRect(x,y,w,h)}
  function label(txt,x,y,size,c=ink,bold=600,limit=495){
    ctx.fillStyle=c;ctx.font=bold+' '+size+'px monospace'
    ctx.fillText(txt,x,y,limit)
  }
  const bg=ctx.createLinearGradient(0,0,0,256)
  bg.addColorStop(0,top?'#102544':'#152539')
  bg.addColorStop(1,'#040b16')
  rect(0,0,512,256,bg)
  rect(0,0,512,4,top?'#5faed6':color)
  if(top){
    label('XAUUSD   /   '+tf,14,33,20,gold)
    const price=cs.at(-1)?.close
    if(!Number.isFinite(price)){label('Waiting for candles',38,146,23);return}
    label(price.toFixed(2),375,34,24)
    const lo=Math.min(...cs.map(v=>v.low)),hi=Math.max(...cs.map(v=>v.high))
    const y=v=>52+165*(hi-v)/(hi-lo||1),step=438/cs.length
    for(let i=0;i<=4;i++){
      rect(10,52+i*41,440,1,'#32445b')
      label((hi-(hi-lo)*i/4).toFixed(1),452,56+i*41,14,'#9cbbcd')
    }
    for(let i=0;i<7;i++)rect(10+i*73,45,1,180,'#23334b')
    cs.forEach((v,i)=>{
      const col=v.open<=v.close?mint:red, x=12+(i+.5)*step
      rect(x-1,y(v.high),2,Math.max(1,y(v.low)-y(v.high)),col)
      rect(x-step*.34,y(Math.max(v.open,v.close)),step*.68,Math.max(2,Math.abs(y(v.close)-y(v.open))),col)
    })
    const last=cs.at(-1)
    label('O '+last.open.toFixed(2)+'   H '+last.high.toFixed(2)+'   L '+last.low.toFixed(2),15,245,17,'#b1d8ea')
  }else{
    rect(12,16,98,40,gold)
    label(code,21,46,28,'#071324')
    label(name,124,45,27,ink,700,375)
    rect(13,73,10,10,color)
    label(status,33,84,19,color)
    let line='',row=0
    ctx.font='500 21px monospace'
    for(const word of note.split(/\s+/)){
      if(line&&ctx.measureText(line+word).width>472){
        label(line,14,119+row++*27,21,ink,500);line=''
        if(row===3)break
      }
      line+=word+' '
    }
    if(line)label(line,14,119+row*27,21,ink,500)
    rect(14,190,485,1,'#50657d')
    lines.slice(0,2).forEach((line,i)=>label(line.slice(0,46),14,215+23*i,17,'#93bad2',500))
  }
}
export function buildHall(T,scene,keys,invalidate){
  const dome=lighting(T,scene,invalidate)
  // Cutaway edges remain visible when the camera clears the roof.
  for(const [height,depth,color] of [[-.23,.44,0x202d3c],[-.054,.029,0xd69a58],[-.442,.012,0x9d7045]]){
    const plinth=new T.Mesh(new T.BoxGeometry(24.01,depth,22.01),new T.MeshBasicMaterial({color}))
    plinth.position.y=height;scene.add(plinth)
  }
  const shell=buildOffice(T,scene),room=buildBoardroom(T,scene)
  const banks=[],seats=[],targets=[],displays=[]
  const glass=new T.PlaneGeometry(1.1,.535)
  function panel(key,geo,w,h,x,y,z){
    const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h
    const map=new T.CanvasTexture(canvas);map.colorSpace=T.SRGBColorSpace;map.anisotropy=4
    const mesh=new T.Mesh(geo,new T.MeshBasicMaterial({map}))
    mesh.position.set(x,y,z);mesh.userData.key=key
    targets.push(mesh);scene.add(mesh)
    return {map,ctx:canvas.getContext('2d'),key,mesh}
  }
  const board=panel('council',new T.PlaneGeometry(5.25,2.25),1400,600,0,2.48,-5.29)
  // Rows from the front to the back. The pipeline starts nearest the aisle.
  for(const z of [5,0,-5])for(const side of [-1,1]){
    banks.push({x:side*6.25,z})
    for(let i=0;i<4;i++){
      const x=side*(4.45+i*1.2),index=seats.length,key=keys[index]
      const seat={x,z,key,meetingZ:((z/5+1)*4+i-5.5)*.69}
      seats.push(seat)
      const tf=[5,15,60,1,240][index%5]
      displays.push({...panel(key,glass,512,256,x,1.71,z+.003),tf})
      displays.push(panel(key,glass,512,256,x,1.13,z+.003))
    }
  }
  buildStations(T,scene,banks)
  const crew=buildCrew(T,scene,seats)
  targets.push(...crew.targets)
  const edge=new T.LineSegments(new T.EdgesGeometry(new T.PlaneGeometry(1.124,1.146)),new T.LineBasicMaterial({color:0xffda86}))
  edge.visible=false;scene.add(edge)
  function highlight(key){
    const s=seats.find(s=>s.key===key)
    edge.visible=!!s
    if(s)edge.position.set(s.x,1.42,s.z+.01)
  }
  function update(data){
    crew.update(data)
    const boardHash=JSON.stringify([data.price,data.bias,data.market,data.council,data.sim,data.preview])
    if(boardHash!==board.hash){
      board.hash=boardHash;drawBriefing(board.ctx,data,data.council);board.map.needsUpdate=true
    }
    const charts={}
    for(const d of displays){
      const a=data.agents[d.key]
      const cs=d.tf?(charts[d.tf]??=(data.series[d.tf]||[]).slice(-48)):null
      const hash=JSON.stringify(d.tf?[cs.length,cs.at(-1)]:[a.status,a.note,a.lines])
      if(hash===d.hash)continue
      d.hash=hash
      monitor(d.ctx,a,d.tf>=60?'H'+d.tf/60:'M'+d.tf,cs,!!d.tf)
      d.map.needsUpdate=true
    }
  }
  function animate(t,camera,meeting,key){
    const p=camera.position
    dome.position.copy(p)
    shell.ceiling.visible=p.y<5.85
    shell.back.visible=p.z>-9.7
    shell.left.visible=p.x>-10.8
    shell.right.visible=p.x<10.8
    room.back.visible=p.z>-5.26
    board.mesh.visible=room.back.visible
    room.left.visible=p.x>-3.18
    room.right.visible=p.x<3.18
    crew.animate(t,meeting,key)
  }
  function focus(key){
    const s=seats.find(s=>s.key===key)
    return s?new T.Vector3(s.x,1.42,s.z):new T.Vector3(0,2.48,-5.29)
  }
  return {targets,update,animate,focus,highlight}
}
