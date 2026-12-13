// Architectural shell in metres. The scene owns the lighting and the city beyond the glass.
export function buildOffice(THREE, scene) {
  const T = THREE, room = new T.Group()
  room.name = 'Hazway • trading hall'
  scene.add(room)
  const ceiling=new T.Group(), back=new T.Group(), left=new T.Group(), right=new T.Group()
  room.add(ceiling,back,left,right)
  let section=room
  let seed = 318769
  const rand = () => ((seed = Math.imul(1664525,seed) + 1013904223 >>> 0) / 4294967296)
  function canvas(w,h) {
    const c = document.createElement('canvas')
    c.width=w; c.height=h
    return c.getContext('2d')
  }
  function map(ctx) {
    const t = new T.CanvasTexture(ctx.canvas)
    t.colorSpace = T.SRGBColorSpace
    t.anisotropy = 4
    return t
  }
  function noise(ctx, scale) {
    const {width:w,height:h}=ctx.canvas
    const img=ctx.getImageData(0,0,w,h)
    for(let i=0;i<img.data.length;i+=4){
      const s=(rand()+rand()-1)*scale
      img.data[i]+=s; img.data[i+1]+=s; img.data[i+2]+=s
    }
    ctx.putImageData(img,0,0)
  }
  function pool(ctx,x,z,w,h,col) {
    ctx.save(); ctx.translate(x,z); ctx.scale(w,h)
    const g=ctx.createRadialGradient(0,0,0,0,0,1)
    g.addColorStop(0,col); g.addColorStop(1,'transparent')
    ctx.fillStyle=g; ctx.fillRect(-1,-1,2,2)
    ctx.restore()
  }
  const pbr=(color,roughness=.6,metalness=.1,opt={})=>
    new T.MeshStandardMaterial({color,roughness,metalness,...opt})
  const lit=(color,opt={})=>new T.MeshBasicMaterial({color,toneMapped:false,...opt})
  const bronze=pbr(0xb18953,.32,.74), frame=pbr(0x22262b,.39,.58)
  const steel=pbr(0x55595e,.37,.7), stone=pbr(0x414347,.46,.26)
  const dark=pbr(0x16181d,.63,.25), shadow=pbr(0x080a0d,.87,.06)
  const led=lit(0xffedc4), fire=lit(0xe2a460), linen=lit(0xfff7e5)
  const pane=lit(0x739ac9,{transparent:true,opacity:.059,depthWrite:false})
  const batches=new Map(), tmp=new T.Object3D()
  function box(mat,x,y,z,w,h,d){
    if (!batches.has(section)) batches.set(section,new Map())
    const byMaterial=batches.get(section)
    if (!byMaterial.has(mat)) byMaterial.set(mat,[])
    tmp.position.set(x,y,z); tmp.scale.set(w,h,d); tmp.updateMatrix()
    byMaterial.get(mat).push(tmp.matrix.clone())
  }
  function panel(mat,x,y,z,w,h,rx=0,ry=0){
    const obj=new T.Mesh(new T.PlaneGeometry(w,h),mat)
    obj.position.set(x,y,z); obj.rotation.set(rx,ry,0)
    section.add(obj)
    return obj
  }
  // Quarter-sawn walnut with thin dark veins and slow variations along the grain.
  const grain=canvas(256,512)
  grain.fillStyle='#694334'; grain.fillRect(0,0,256,512)
  for(let i=0;i<600;i++){
    const x=rand()*256, phase=rand()*6, f=rand()*.02
    grain.strokeStyle=rand()>.4?'#260b0040':'#ffc58624'
    grain.lineWidth=.3+rand()*1.8; grain.beginPath()
    for(let y=0;y<=512;y+=8) grain.lineTo(x+3*Math.sin(phase+y*f)+5*Math.cos(y*.014),y)
    grain.stroke()
  }
  noise(grain,8)
  const walnut=pbr(0xffffff,.46,.04,{map:map(grain)})
  const oak=pbr(0x452d20,.53,.1)
  // A single floor map combines tile seams, carpet, bounce from lit coves, and contact shadows.
  const c=canvas(1536,1408)
  c.scale(64,64); c.translate(12,11)
  c.fillStyle='#25282a'; c.fillRect(-12,-11,24,22)
  for(let z=-11;z<11;z+=1.1){
    for(let x=-12;x<12;x+=1.2){
      const b=54+Math.floor(6*rand())
      c.fillStyle='rgb('+b+','+(b+3)+','+(b+7)+')'
      c.fillRect(x+.006,z+.006,1.19,1.09)
    }
  }
  for(const side of [-1,1]){
    c.fillStyle='#252932'; c.fillRect(side*3.53,-7.1,side*5.74,14.7)
    for(let i=0;i<1650;i++){
      c.fillStyle=i%2?'#090a0d2d':'#ebeadc0e'
      c.fillRect(side*(3.53+rand()*5.74),-7.1,.011,14.7)
    }
    for(const x of [3.48,9.32]){
      c.fillStyle='#bea174'; c.fillRect(side*x,-7.1,.018,14.7)
      c.fillStyle='#897359'; c.fillRect(side*x-.04,-7.1,.009,14.7)
    }
    pool(c,side*10,-8.6,9,6,'#76a3d58a')
    pool(c,side*11,2,5,19,'#6d99c28a')
    pool(c,side*2.1,-8,.48,5,'#ffc47965')
    pool(c,side*2.1,-8,.12,4,'#ffd39140')
    for(const z of [-5,0,5]){
      const x=side*6.25
      pool(c,x,z+1,4.7,2.3,'#050508c0')
      pool(c,side*3.83,z,.7,1.15,'#e2984452')
      pool(c,side*3.78,z+.92,1.14,1.78,'#4b95dc39')
      c.save()
      c.shadowColor='#010107'; c.shadowBlur=43
      c.fillStyle='#0d0e12'; c.fillRect(x-2.35,z-.43,4.7,.91)
      c.restore()
      for(let k=0;k<4;k++) pool(c,x-1.8+k*1.2,z+1,.87,.67,'#000009d0')
    }
    for(const z of [-6.2,1.1,7.9]) pool(c,side*10.6,z,1.6,1.6,'#010207e8')
    pool(c,side*3.45,-9.25,1.7,1.3,'#000000ed')
  }
  pool(c,0,-9.7,2.3,5,'#ffd99451')
  pool(c,0,-10.4,3.9,1.2,'#0a090ae6')
  // Recessed brass sill, illumination grazing the stone and chair bases.
  for(const side of [-1,1]){
    for(const z of [-5,0,5]){
      pool(c,side*6.25,z+1.35,3.2,1.12,'#648bc04e')
      for(let i=0;i<4;i++)pool(c,side*(4.45+i*1.2),z+.95,.63,.58,'#000008d9')
    }
    pool(c,side*3.28,5.42,.48,2.86,'#ffae5f6a')
    pool(c,side*3.12,5.46,.10,2.27,'#ffd4806f')
    pool(c,side*5.9,7.87,3.16,1.9,'#94c3ff29')
    c.fillStyle='#b99760';c.fillRect(side*3.1,5.5,side*6.23,.025)
  }
  pool(c,0,5.54,3.4,.99,'#ffbe6e3f')
  noise(c,10)
  const ground=panel(pbr(0xffffff,.42,.16,{map:map(c)}),0,0,0,24,22,-Math.PI/2)
  ground.receiveShadow=true

  // Glazed curtain wall. Recessed spandrels conceal the slab and ventilation runs.
  section=back
  box(pane,0,3.31,-11,24,6.58,.013)
  for(let i=-5;i<=5;i++){
    const x=i*2.35
    box(frame,x,3.3,-10.91,.075,6.6,.16)
    box(steel,x-.028,3.3,-10.827,.012,6.6,.008)
  }
  for(const y of [.16,6.31]){
    box(dark,0,y,-10.8,24,.32,.32)
    box(steel,0,y+.16,-10.8,24,.016,.34)
  }
  box(frame,0,5.58,-10.91,24,.049,.13)
  box(fire,0,.15,-10.627,24,.02,.008)
  for(const s of [-1,1]){
    section=s<0?left:right
    box(pane,12*s,3.3,0,.014,6.6,22)
    box(dark,11.82*s,.18,0,.37,.36,22)
    box(steel,11.82*s,.37,0,.37,.02,22)
    box(fire,11.63*s,.18,0,.02,.018,22)
    box(frame,11.89*s,5.58,0,.13,.052,22)
    for(let i=-4;i<=4;i++) box(frame,s*11.89,3.3,i*2.45,.16,6.6,.08)
    for(let i=-1;i<=1;i++){
      const z=i*7.33
      box(walnut,11.46*s,3.3,z,.82,6.6,.93)
      box(frame,11.44*s,.18,z,.87,.36,.98)
      for(const edge of [-1,1]){
        box(bronze,11.46*s,3.3,z+edge*.465,.84,6.6,.021)
        box(led,11.036*s,3.4,z+edge*.38,.012,6.15,.024)
      }
      for(let n=-3;n<=3;n++)box(oak,11.03*s,3.4,z+.09*n,.036,6.2,.035)
    }
    for(const z of [-3.67,3.67]){
      box(dark,11.18*s,.24,z,1.15,.48,5.6)
      box(walnut,11.16*s,.44,z,1.23,.21,5.68)
      box(bronze,10.54*s,.33,z,.023,.032,5.68)
      box(fire,10.59*s,.24,z,.016,.019,5.58)
    }
    section=back
    // A slatted return frames the corners of the rear bay.
    box(walnut,s*9.38,3.3,-10.49,.9,6.6,.79)
    for(let i=-4;i<=4;i++) box(oak,s*9.38+i*.09,3.3,-10.08,.046,6.6,.079)
    box(led,s*8.951,3.3,-10.078,.02,6.6,.03)
  }

  // Backlit wordmark on honed basalt, flanked by walnut fins.
  box(dark,0,3.3,-10.525,4.82,6.6,.92)
  for(const s of [-1,1]){
    box(walnut,2.2*s,3.3,-10.013,.64,6.6,.12)
    for(let i=0;i<=6;i++) box(oak,(1.99+i*.08)*s,3.3,-9.94,.04,6.6,.082)
    box(bronze,1.91*s,3.3,-9.94,.053,6.6,.21)
    box(led,1.958*s,3.3,-9.923,.03,6.6,.034)
  }
  const plaque=canvas(768,1280)
  plaque.fillStyle='#16191f'; plaque.fillRect(0,0,768,1280)
  for(const x of [11,757]){
    pool(plaque,x,470,156,1230,'#b583483d')
    pool(plaque,x,310,65,710,'#ffbf6029')
  }
  pool(plaque,384,250,309,875,'#b9b6ac41')
  for(let i=0;i<160;i++){
    plaque.strokeStyle=i%2?'#ddd5af08':'#00000010'
    plaque.lineWidth=rand()*4; plaque.beginPath()
    const start=rand()*1860
    for(let x=0;x<770;x+=4)plaque.lineTo(x,start-.72*x+13*rand()+24*Math.sin(x*.012))
    plaque.stroke()
  }
  noise(plaque,14)
  plaque.translate(0,-207)
  plaque.shadowBlur=32; plaque.shadowColor='#ffd26baf'
  const gold=plaque.createLinearGradient(295,344,472,538)
  gold.addColorStop(0,'#fff5c4'); gold.addColorStop(.55,'#ffc260'); gold.addColorStop(1,'#e19336')
  plaque.fillStyle=gold
  for(const vertices of [
    [281,518,313,351,355,351,342,427,487,364,453,526,411,526,427,451],
    [358,400,370,343,455,343],
    [395,482,384,536,311,536]
  ]){
    plaque.beginPath()
    for(let i=0;i<vertices.length;i+=2) plaque.lineTo(vertices[i],vertices[i+1])
    plaque.closePath(); plaque.fill()
  }
  plaque.shadowColor='#ffd07ebb'; plaque.shadowBlur=21
  plaque.fillStyle='#ffefd3'; plaque.font='600 115px Arial,sans-serif'
  plaque.textAlign='center'
  Array.from('HAZWAY').forEach((ch,i)=>plaque.fillText(ch,384+(i-2.5)*101,687))
  panel(lit(0xffffff,{map:map(plaque)}),0,3.3,-9.86,3.8,6.6)
  box(stone,0,.142,-9.92,5.25,.285,.97)
  box(bronze,0,.28,-9.92,5.26,.019,.98)
  box(fire,0,.057,-9.43,5.22,.02,.013)

  // Pools of light beneath suspended linear fixtures, including a faint luminous halo.
  const bloom=canvas(128,64)
  pool(bloom,64,32,64,32,'#ffb66486')
  const glow=lit(0xffffff,{map:map(bloom),transparent:true,blending:T.AdditiveBlending,depthWrite:false})
  for(const s of [-1,1]) panel(glow,s*1.96,3.4,-9.80,.45,10.7)
  section=ceiling
  box(shadow,0,6.68,0,24,.16,22)
  for(let i=-5;i<=5;i++){
    box(dark,0,6.548,i*2,24,.10,1.95)
    box(steel,0,6.52,i*2-.985,24,.035,.012)
  }
  for(const s of [-1,1]){
    // Central ceiling raft and outer mechanical bays are separated by brass reveals.
    box(walnut,s*1.1,6.45,0,2.18,.21,22)
    for(let i=0;i<14;i++) box(oak,s*(.076+i*.148),6.31,0,.064,.095,22)
    box(bronze,s*2.18,6.31,0,.044,.12,22)
    box(led,s*2.24,6.30,0,.072,.06,22)
    box(walnut,s*10,6.32,0,3.2,.36,22)
    box(bronze,s*8.38,6.29,0,.058,.36,22)
    box(led,s*8.33,6.21,0,.09,.07,22)
    for(let j=0;j<5;j++)box(shadow,s*(8.83+j*.085),6.137,0,.04,.026,22)
    for(let i=-4;i<=4;i++){
      box(frame,s*7.55,6.487,i*2.2,.32,.084,.32)
      box(led,s*7.55,6.441,i*2.2,.169,.032,.169)
    }
    for(const z of [-8.6,-5,0,5,8.6]){
      const x=s*6.25
      box(frame,x,6.39,z,5.68,.22,.24)
      for(const rise of [-2.28,2.28]){
        box(steel,x+rise,5.83,z,.015,1.14,.015)
        box(bronze,x+rise,5.34,z,.034,.15,.034)
      }
      box(frame,x,5.23,z,5.63,.105,.19)
      box(bronze,x,5.192,z,5.63,.022,.208)
      box(linen,x,5.15,z,5.58,.055,.161)
      panel(glow,x,5.13,z+.115,7.95,.46)
    }
  }

  section=room
  // Bird-of-paradise planters. Bent blades and central ribs share one two-sided mesh.
  const positions=[], colours=[], indices=[]
  const tint=new T.Color()
  function plant(x,z,size){
    const radius=.35*size
    box(stone,x,.434,z,radius*2,.82,radius*2)
    box(bronze,x,.76,z,radius*2+.008,.021,radius*2+.008)
    box(shadow,x,.846,z,radius*1.8,.02,radius*1.8)
    box(frame,x,.025,z,radius*1.8,.05,radius*1.8)
    for(let i=0;i<33;i++){
      const azimuth=i*2.4+rand()*.36, dx=Math.cos(azimuth), dz=Math.sin(azimuth)
      const outward=i/33
      const high=(1.65-.68*outward+rand()*.66)*size
      const reach=(.17+outward*.69+rand()*.22)*size
      const width=(.081+rand()*.08)*size, bend=outward*high*.50
      const ox=x+(rand()-.5)*radius, oz=z+(rand()-.5)*radius
      const base=positions.length/3, tilt=rand()-.5
      const hue=.25+rand()*.144
      for(let k=0;k<=9;k++){
        const a=k/9,r=reach*Math.pow(a,1.48)
        const w=k<3?.007:width*Math.pow(Math.sin((a-.25)*Math.PI/.75),.64)
        for(let n=-1;n<=1;n++){
          positions.push(ox+r*dx+w*n*dz,.85+a*high-bend*a*a*a+(n*tilt+Math.abs(n)*.32)*w,oz+r*dz-w*n*dx)
          tint.setHSL(hue,.37,.019+.068*a+(n===0?.033:.021*n))
          colours.push(tint.r,tint.g,tint.b)
          if(k&&n>-1){
            const end=base+3*k+n+1
            indices.push(end-4,end-3,end,end-4,end,end-1)
          }
        }
      }
    }
  }
  for(const s of [-1,1]){
    plant(s*3.48,-9.21,1.05)
    for(const z of [-6.2,1.1,7.9])plant(s*10.44,z,1.22)
  }
  const leaves=new T.BufferGeometry()
  leaves.setAttribute('position',new T.Float32BufferAttribute(positions,3))
  leaves.setAttribute('color',new T.Float32BufferAttribute(colours,3))
  leaves.setIndex(indices)
  leaves.computeVertexNormals()
  room.add(new T.Mesh(leaves,pbr(0xffffff,.49,.05,{vertexColors:true,side:T.DoubleSide})))
  const block=new T.BoxGeometry()
  for(const [part,byMaterial] of batches) for(const [material,matrices] of byMaterial){
    const mesh=new T.InstancedMesh(block,material,matrices.length)
    matrices.forEach((matrix,i)=>mesh.setMatrixAt(i,matrix))
    part.add(mesh)
  }
  return {ceiling,back,left,right}
}
