// Android skeletons use two-bone IK. The feet plant along each metre-based
// route, and one reversible clock per seat supports interrupted convocations.
export function buildCrew(T, scene, seats) {
  const PI=Math.PI, TAU=2*PI
  const clamp=x=>Math.max(0,Math.min(1,x))
  const mix=(a,b,x)=>a+(b-a)*x
  function ease(x){ x=clamp(x); return x*x*(3-2*x) }
  const scratch=new T.Matrix4(), base=new T.Matrix4(), head=new T.Matrix4()
  const up=new T.Vector3(0,1,0)
  const vec=(...a)=>new T.Vector3(...a)
  const pos=vec(), scale=vec(), rot=new T.Quaternion(), euler=new T.Euler()
  const mat=new T.MeshStandardMaterial({roughness:.36,metalness:.31})
  const lens=new T.MeshStandardMaterial({color:0x0a1723,metalness:.68,roughness:.14})
  const glow=new T.MeshBasicMaterial({toneMapped:false})
  const graphite=0x242b36, carbon=0x121820, titanium=0x8b99a9
  const porcelain=0xe2e4e2, trim=0x545e6b
  const batches=[]
  function batch(geo,material=mat){
    const b={geo,material,count:0,mesh:null}
    batches.push(b)
    return b
  }

  // Profiles are [height, half width, half depth, forward offset].
  function loft(profile, sides=14, arc=PI) {
    const p=[], indices=[]
    for (let j=0;j<profile.length;j++){
      const [y,w,d,f=0]=profile[j]
      for(let i=0;i<=sides;i++) {
        const a=arc*(2*i/sides-1)
        p.push(w*Math.sin(a),y,-f-d*Math.cos(a))
        if(j>0 && i<sides){
          const k=(j-1)*(sides+1)+i
          indices.push(k,k+sides+1,k+1,k+1,k+sides+1,k+sides+2)
        }
      }
    }
    const g=new T.BufferGeometry()
    g.setAttribute('position',new T.Float32BufferAttribute(p,3))
    g.setIndex(indices)
    g.computeVertexNormals()
    return g
  }
  const oval=batch(new T.SphereGeometry(.5,10,7))
  const segment=batch(new T.CylinderGeometry(.44,.51,1,9,1,true))
  const disk=batch(new T.CylinderGeometry(.5,.5,1,10))
  const plate=batch(new T.BoxGeometry()), strip=batch(plate.geo,glow)
  const led=batch(disk.geo,glow)
  const jacket=batch(loft([
    [.033,.10,.066],[.09,.15,.10],[.19,.135,.09],[.29,.157,.108],
    [.395,.197,.126],[.464,.188,.109],[.503,.123,.088],[.51,.032,.035]
  ]))
  const helmet=batch(loft([
    [-.134,.015,.023,.058],[-.126,.05,.065,.041],[-.078,.084,.092,.022],
    [-.032,.094,.113,.005],[.037,.097,.12],[.082,.090,.106,-.006],
    [.112,.061,.08,-.005],[.13,.029,.043],[.134,.001,.001]
  ],18))
  const visor=batch(loft([[-.062,.093,.112,.014],[-.046,.1,.118,.012],
    [.021,.103,.127,.002],[.038,.1,.124,.001]],14,1.48),lens)
  const optical=batch(loft([[-.015,.104,.131,.003],[-.006,.104,.131,.003]],10,1.13),glow)
  const stamp=document.createElement('canvas')
  stamp.width=stamp.height=64
  const c=stamp.getContext('2d'),g=c.createRadialGradient(32,32,0,32,32,32)
  g.addColorStop(0,'#000d');g.addColorStop(.5,'#0006');g.addColorStop(1,'#0000')
  c.fillStyle=g;c.fillRect(0,0,64,64)
  const shadow=batch(new T.PlaneGeometry(),new T.MeshBasicMaterial({
    map:new T.CanvasTexture(stamp),transparent:true,depthWrite:false,toneMapped:false
  }))

  // The same pose routine counts parts once, then fills preallocated buffers.
  let frame, fade=0, initializing=true
  function part(b,color,x=0,y=0,z=0,w=1,h=1,d=1,rx=0,ry=0,rz=0) {
    const i=b.count++
    if(!b.mesh) return
    if(rx!==null) rot.setFromEuler(euler.set(rx,ry,rz))
    scratch.compose(pos.set(x,y,z),rot,scale.set(w,h,d)).premultiply(frame)
    b.mesh.setMatrixAt(i,scratch)
    b.fade.setX(i,fade)
    if(initializing || b.material===glow) b.mesh.setColorAt(i,colorPool.setHex(color))
  }
  const colorPool=new T.Color()
  const delta=vec(), axis=vec(), elbow=vec(), knee=vec()
  const a=vec(), b=vec()
  function bone(from,to,width,col,geometry=segment) {
    delta.subVectors(to,from)
    const length=delta.length()
    rot.setFromUnitVectors(up,delta.normalize())
    part(geometry,col,(from.x+to.x)/2,(from.y+to.y)/2,(from.z+to.z)/2,
      width,length,width,null)
  }
  function hinge(from,to,pole,len,out) {
    delta.subVectors(to,from)
    const bend=Math.sqrt(Math.max(0,len*len-delta.lengthSq()*.25))
    delta.normalize()
    axis.copy(pole).addScaledVector(delta,-delta.dot(pole)).normalize()
    return out.lerpVectors(from,to,.5).addScaledVector(axis,bend)
  }
  const pole=vec()
  function pose(agent,seconds,focusedKey) {
    const {seat,side,path,phase}=agent
    const light=agent.time>=agent.duration+1.1 ? agent.voteColor : agent.light
    const {x,z,key,meetingZ}=seat
    const t=agent.time
    const length=path.length
    const progress=clamp((t-.64)/agent.duration)
    const distance=progress*length
    const rise=ease((t-.03)/.55)
    const arrive=ease((t-.64-agent.duration)/.65)
    const walk=rise-arrive
    const stride=ease(distance/.29)*ease((length-distance)/.29)
    const step=distance/1.42
    const motion=seconds*1.7+phase
    const lean=Math.sin(motion*.7)
    const at=path.at(distance)
    const prev=path.at(distance-.2), next=path.at(distance+.2)
    // Local -Z points towards the workstation, or across the table.
    const bearing=Math.atan2(Math.abs(next.x-prev.x), prev.z-next.z)
    const yaw=side*mix((bearing-ease(reverse)*PI)*ease(t/.7),PI/2,arrive)
    const standing=.954-.021*Math.cos(TAU*step*2)*stride
    const hip=mix(.578,standing,walk)
    fade=ease(1.27-Math.abs(arrive-.50)*3)
    const bodyX=mix(mix(x,at.x,rise),side*1.48,ease((arrive-.40)*5))
    const bodyZ=mix(mix(z+.95,at.z,rise),meetingZ,arrive)
    const hidden=focusedKey===key && t<.3
    // Hide the entire instance outside the room while inspecting its monitors.
    base.makeRotationY(yaw).setPosition(bodyX,hidden?-10:0,bodyZ)
    frame=base
    const sway=(.017*Math.sin(TAU*step)*stride)+(.009*Math.sin(motion*.61)*(1-walk))
    const tilt=.125*(1-walk)+.017*lean
    agent.target.position.set(sway,hip+.42,-.043).applyMatrix4(base)
    part(shadow,0xffffff,0,.012,0,.85,1.02,1,-PI/2)
    part(oval,carbon,0,hip+.014,0,.32,.18,.21)
    part(jacket,graphite,0,hip,0,1,1,1,-tilt,0,-sway*2)
    const shoulderZ=-tilt*.46
    part(disk,carbon,sway,hip+.524,shoulderZ,.101,.132,.101)
    part(disk,titanium,sway,hip+.536,shoulderZ,.106,.02,.106)
    part(plate,trim,sway,hip+.352,shoulderZ+.116,.055,.217,.015,-tilt)
    part(strip,light,sway,hip+.39,shoulderZ+.127,.012,.095,.007,-tilt)
    part(strip,light,sway-.1,hip+.407,shoulderZ-.108,.045,.009,.012,-tilt)
    const torso=hip+.451+.004*lean
    for (const sign of [-1,1]) {
      // Walking and seated leg poses share the knee solver.
      const u=(step+(sign===1?.5:0))%1
      const swing=u<.5?0:Math.sin((u-.5)*TAU)
      const footZ=u<.5 ? -.355+u*1.42 : .355-.71*ease((u-.5)*2)
      const ankleY=.096+stride*swing*.137
      const ankleZ=mix(-.48,footZ*stride*(1-2*reverse),walk)
      a.set(sign*.089,hip,0)
      b.set(sign*.111,ankleY,ankleZ)
      hinge(a,b,pole.set(.016*sign,.25,-1),.46,knee)
      bone(a,knee,.146,graphite)
      part(oval,carbon,knee.x,knee.y,knee.z,.132,.127,.136)
      bone(knee,b,.106,trim)
      part(oval,carbon,b.x,b.y-.028,b.z-.058,.128,.119,.282,-.26*swing*stride)
      part(shadow,0xffffff,b.x,.013,b.z-.059,.27,.38,1,-PI/2)

      const beat=TAU*step
      const typing=Number(agent.working)*(1-arrive)*(1-walk)*Math.pow(Math.max(0,Math.sin(seconds*8.8+phase+sign)),3)
      const deskZ=sign>0 && phase>2 ? -.544 : -.571
      const deskX=sign>0 && phase>2 ? .23 : sign*.093-.051
      const handZ=mix(mix(deskZ,-.576,arrive),-.042+sign*.258*Math.cos(beat)*stride,walk)
      const handY=mix(.844+.008*typing,.898+.036*stride,walk)
      a.set(sway+sign*.196,torso,shoulderZ)
      b.set(mix(mix(deskX,sign*.16,arrive),sign*.247,walk),handY,handZ)
      hinge(a,b,pole.set(sign*.21,-.7,1),.307,elbow)
      bone(a,elbow,.112,graphite)
      part(oval,trim,a.x,a.y,a.z,.142,.135,.148)
      part(disk,carbon,a.x+sign*.062,a.y,a.z,.079,.012,.079,0,0,PI/2)
      part(led,light,a.x+sign*.07,a.y,a.z,.033,.004,.033,0,0,PI/2)
      part(oval,carbon,elbow.x,elbow.y,elbow.z,.103,.095,.103)
      bone(elbow,b,.092,titanium)
      part(oval,carbon,b.x,b.y,b.z,.078,.069,.073)
      part(oval,trim,b.x,b.y-.021-.03*walk,b.z-.045,.083,.048,.134,-.26-walk*.69)
      for(let n=-1;n<=1;n++) {
        part(oval,porcelain,b.x+.024*n,b.y-.038-.067*walk+.004*typing,
          b.z-.102+.018*walk,.018,.019,.071,-.02-walk*1.02)
      }
    }
    const pitch=-(.086+.039*Math.sin(motion*.94))*(1-walk)+arrive*.098
    const glance=(.17+arrive*.17)*Math.sin(motion*.56)*(1-walk)
    head.makeRotationFromEuler(euler.set(pitch,glance,-sway*2,'YXZ'))
    head.setPosition(sway,hip+.669+.004*lean,shoulderZ-.028).premultiply(base)
    frame=head
    part(helmet,porcelain)
    part(visor,0xffffff)
    part(optical,light)
    part(plate,carbon,0,.009,.119,.081,.035,.011)
    part(strip,light,0,.009,.126,.064,.009,.003)
    for(const sign of [-1,1]) {
      part(disk,carbon,sign*.096,-.016,.007,.095,.02,.095,0,0,PI/2)
      part(disk,titanium,sign*.107,-.016,.007,.072,.006,.072,0,0,PI/2)
      part(led,light,sign*.112,-.016,.007,.042,.005,.042,0,0,PI/2)
    }
  }

  function route(seat,side) {
    const {x,z,meetingZ}=seat
    const initial=x-side*.574, aisle=z+1.95, lane=side*2.38
    const points=[
      [initial,z+.911],[initial,aisle],[lane,aisle],[lane,meetingZ],[side*2.12,meetingZ]
    ]
    const edges=[]
    let length=0
    for(let i=1;i<points.length;i++){
      const [x1,z1]=points[i-1],[x2,z2]=points[i]
      const dist=Math.hypot(x2-x1,z2-z1)
      if(!dist)continue
      edges.push({start:length,end:length+dist,x1,z1,x2,z2})
      length+=dist
    }
    function point(d){
      const k=edges.find(k=>k.end>=d)||edges[edges.length-1]
      const u=clamp((d-k.start)/(k.end-k.start))
      return {x:mix(k.x1,k.x2,u),z:mix(k.z1,k.z2,u)}
    }
    function at(d){
      const p=point(d-.15),q=point(d+.15),r=point(d)
      return {x:.25*(p.x+q.x+2*r.x),z:.25*(p.z+q.z+2*r.z)}
    }
    return {length,at}
  }

  const targets=[]
  const proxyShape=new T.CapsuleGeometry(.198,.39,3,7)
  const proxyMaterial=new T.MeshBasicMaterial({visible:false})
  let end=0, clock=0, last=null, reverse=0
  const agents=seats.map((seat,i)=>{
    const side=Math.sign(seat.x),path=route(seat,side)
    const target=new T.Mesh(proxyShape,proxyMaterial)
    target.userData.key=seat.key
    targets.push(target)
    scene.add(target)
    const duration=path.length/1.36, delay=.29*(i%4)+.12*(i%3)+(seat.z>0 ? .65 : 0)
    end=Math.max(end,duration+delay+1.29)
    return {seat,side,path,target,duration,delay,time:0,working:false,
      light:i%4===0?0xffbd59:0x72ebe8,phase:i*2.39996%TAU}
  })
  if (!agents.length) return {targets,animate(){}}
  pose(agents[0],0,null)
  for (const batch of batches){
    const n=batch.count*agents.length
    const mesh=new T.InstancedMesh(batch.geo.clone(),batch.material,n)
    mesh.instanceMatrix.setUsage(T.DynamicDrawUsage)
    mesh.name='Hazway crew'
    mesh.frustumCulled=false
    batch.fade=new T.InstancedBufferAttribute(new Float32Array(n),1).setUsage(T.DynamicDrawUsage)
    mesh.geometry.setAttribute('arrival',batch.fade)
    batch.mesh=mesh
    scene.add(mesh)
  }
  // Short digital dissolve across the tightly spaced chair backs.
  for (const material of [mat,lens,glow,shadow.material]){
    material.onBeforeCompile=shader=>{
      shader.vertexShader='attribute float arrival; varying float vArrival;\n'+shader.vertexShader
        .replace('#include <begin_vertex>','#include <begin_vertex>\nvArrival = arrival;')
      shader.fragmentShader='varying float vArrival;\n'+shader.fragmentShader
        .replace('#include <clipping_planes_fragment>',`#include <clipping_planes_fragment>
          if (vArrival > .0 && fract(dot(gl_FragCoord.xy, vec2(.7549,.5698))) < vArrival) discard;`)
    }
  }
  function render(seconds,focusedKey) {
    for (const batch of batches) batch.count=0
    for(const agent of agents){
      agent.time=Math.min(1.29+agent.duration,Math.max(0,clock-agent.delay))
      pose(agent,seconds,focusedKey)
    }
    for(const batch of batches) {
      if(batch.material===glow)batch.mesh.instanceColor.needsUpdate=true
      batch.mesh.instanceMatrix.needsUpdate=true
      batch.fade.needsUpdate=true
    }
    initializing=false
  }
  function animate(seconds,meeting,focusedKey) {
    const dt=last===null ? 0 : Math.max(0,seconds-last)
    last=seconds
    clock=Math.max(0,Math.min(end,clock+(meeting?dt:-dt)))
    reverse=clamp(reverse+(meeting?-dt:dt)*2.8)
    render(seconds,focusedKey)
  }
  function update(data) {
    for(const agent of agents){
      const a=data.agents[agent.seat.key], vote=a.vote
      agent.working=a.status==='WORKING'
      agent.light=colorPool.set(a.color).getHex()
      agent.voteColor=!vote?0x718196:vote.veto?0xff4155:vote.dir==='NEUTRAL'?0xffc265:
        vote.dir===data.council?.side?0x56ffd4:0xff637d
    }
  }
  render(0,null)
  return {animate,targets,update}
}
