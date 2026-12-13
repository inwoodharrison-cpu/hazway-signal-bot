// Council suite. Perimeter sections are independent so the orbit camera can cut away the near walls.
export function buildBoardroom(T, scene) {
  const root=new T.Group(), left=new T.Group(), right=new T.Group(), back=new T.Group()
  root.name='Council suite'
  scene.add(root)
  root.add(left,right,back)
  let part=root, seed=73527
  const rnd=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296)
  function texture(w,h,paint){
    const canvas=document.createElement('canvas')
    canvas.width=w; canvas.height=h
    paint(canvas.getContext('2d'),w,h)
    const map=new T.CanvasTexture(canvas)
    map.colorSpace=T.SRGBColorSpace
    map.anisotropy=4
    return map
  }
  function shadow(c,x,y,w,h,alpha=1) {
    c.save()
    c.translate(x,y)
    c.scale(w,h)
    const g=c.createRadialGradient(0,0,0,0,0,1)
    g.addColorStop(0,'rgba(0,2,6,'+alpha+')')
    g.addColorStop(.4,'rgba(0,2,6,'+.75*alpha+')')
    g.addColorStop(1,'transparent')
    c.fillStyle=g
    c.fillRect(-1,-1,2,2)
    c.restore()
  }
  // Woven carpet with the chair contact shadows baked into the weave.
  const carpet=texture(800,1408,(c,w,h)=>{
    c.fillStyle='#35383f'; c.fillRect(0,0,w,h)
    for(let j=0;j<h;j++) {
      c.fillStyle=j%2?'#00040c30':'#68738815'
      c.fillRect(0,j,w,1)
    }
    c.translate(w/2,h/2); c.scale(w/6.2,h/11)
    for(let i=0;i<3500;i++){
      c.fillStyle=rnd()<.5?'#20212526':'#4448522a'
      c.fillRect(rnd()*6.2-3.1,rnd()*11-5.5,.011,rnd()*4)
    }
    for(const d of [.08,.104,.38]){
      c.strokeStyle=d>.2?'#797365':'#b7a47c'; c.lineWidth=.009
      c.strokeRect(-3.1+d,-5.5+d,6.2-2*d,11-2*d)
    }
    for(let i=-10;i<=10;i++) shadow(c,0,.382*i,2.18,1.9,.32)
    for(const s of [-1,1]){
      for(let i=0;i<12;i++){
        const z=(i-5.5)*.69
        shadow(c,s*1.48,z,.64,.61,.82)
        for(let j=0;j<5;j++){
          const a=Math.PI*2*j/5
          shadow(c,s*1.48+.248*Math.cos(a),z+.248*Math.sin(a),.1,.073,.95)
        }
      }
      for(let j=-11;j<=11;j++) shadow(c,s*3.1,j*.5,.24,1,.29)
      shadow(c,s*1.4,-5.4,3.09,.91,.84)
    }
  })
  const walnut=texture(512,2048,(c,w,h)=>{
    c.fillStyle='#945839'; c.fillRect(0,0,w,h)
    for(let i=0;i<2450;i++){
      const x=rnd()*w, z=rnd()*(h+1024)-1024
      c.strokeStyle=rnd()<.5?'#32140542':'#f6b4872a'
      c.beginPath(); c.lineWidth=.37+1.2*rnd()
      c.moveTo(x,z)
      c.bezierCurveTo(x+8*Math.sin(.031*x),z+340,x+6*Math.cos(.036*x),z+740,x,z+1240)
      c.stroke()
    }
    for(let i=0;i<12;i++){
      const z=h/2+(i-5.5)*.69*h/8.3
      shadow(c,87,z,131,132,.63)
      shadow(c,w-87,z,131,132,.63)
    }
    shadow(c,256,1024,87,2418,.82)
  })
  const pad=texture(160,224,(c,w,h)=>{
    const g=c.createLinearGradient(0,0,w,h)
    g.addColorStop(0,'#273d51');g.addColorStop(.65,'#101923');g.addColorStop(1,'#192527')
    c.fillStyle=g; c.fillRect(0,0,w,h)
    c.translate(w/2,h/2); c.rotate(Math.PI/2)
    c.strokeStyle='#efc783';c.lineWidth=5
    c.beginPath()
    c.moveTo(-27,22);c.lineTo(-17,-44);c.moveTo(-22,-10);c.lineTo(23,-26)
    c.moveTo(26,-46);c.lineTo(16,20);c.stroke()
    c.fillStyle='#ecd8ac';c.textAlign='center';c.font='600 16px sans-serif'
    c.fillText('H A Z W A Y',0,51)
    c.fillStyle='#f4cd81'; c.fillRect(-99,-67,198,2)
  })
  const pbr=(roughness,metalness,opt={})=>new T.MeshStandardMaterial({roughness,metalness,...opt})
  const basic=(opts={})=>new T.MeshBasicMaterial({toneMapped:false,...opts})
  const satin=pbr(.36,.27), metal=pbr(.25,.77), leather=pbr(.55,.055)
  const led=basic(), wood=pbr(.31,.06,{map:walnut})
  const tablet=basic({map:pad})
  const pane=basic({transparent:true,opacity:.09,depthWrite:false})
  const etch=basic({transparent:true,opacity:.22,depthWrite:false})
  const charcoal=0x1d222a, ink=0x0d1014, brass=0xe1b579, steel=0x929fac, champagne=0xffdb97
  const batches=new Map(), transform=new T.Object3D()
  function place(geo,mat,color,x,y,z,w,h,d,rx=0,ry=0,rz=0){
    const key=[part.id,geo.id,mat.id].join(':')
    if(!batches.has(key)) batches.set(key,{part,geo,mat,items:[]})
    transform.position.set(x,y,z)
    transform.scale.set(w,h,d)
    transform.rotation.set(rx,ry,rz)
    transform.updateMatrix()
    batches.get(key).items.push([transform.matrix.clone(),color])
  }
  const cube=new T.BoxGeometry(), cylinder=new T.CylinderGeometry(.5,.5,1,16)
  const plane=new T.PlaneGeometry()
  const box=(...args)=>place(cube,...args), cyl=(...args)=>place(cylinder,...args)
  // Chamfered padded upholstery, with normals following the curvature at each sewn edge.
  function cushion(rx,ry,rz){
    const geo=new T.BoxGeometry(1,1,1,3,3,3)
    const {position:p,normal:n}=geo.attributes
    const v=new T.Vector3(), corner=new T.Vector3(), radii=new T.Vector3(rx,ry,rz)
    for(let i=0;i<p.count;i++){
      v.fromBufferAttribute(p,i)
      const sign=a=>Math.abs(a)>.49?Math.sign(a):0
      const direction=new T.Vector3(sign(v.x),sign(v.y),sign(v.z)).normalize()
      corner.set(Math.sign(v.x),Math.sign(v.y),Math.sign(v.z))
      n.setXYZ(i,direction.x,direction.y,direction.z)
      v.copy(corner).multiplyScalar(.5).add(direction.sub(corner).multiply(radii))
      p.setXYZ(i,v.x,v.y,v.z)
    }
    return geo
  }
  const soft=cushion(.15,.38,.106), shell=cushion(.42,.11,.14)
  const slab=cushion(.09,.28,.021)
  place(plane,pbr(.81,.03,{map:carpet}),0xffffff,0,.003,0,6.2,11,1,-Math.PI/2)

  box(led,champagne,0,.009,5.49,6.19,.009,.025)
  // Floating walnut slab, satin brass reveal, inset conference rail and dark pedestal bases.
  for(const z of [-3,0,3]){
    box(satin,charcoal,0,.351,z,.72,.66,.64)
    box(metal,brass,0,.102,z,.735,.027,.655)
    box(metal,ink,0,.035,z,.85,.065,.75)
    for(let k=-3;k<=3;k++)box(metal,ink,0,.399,z+.084*k,.73,.53,.042)
  }
  place(slab,satin,ink,0,.677,0,1.86,.085,8.2)
  place(slab,metal,brass,0,.711,0,1.95,.025,8.28)
  place(slab,wood,0xffffff,0,.743,0,1.96,.054,8.30)
  box(satin,ink,0,.772,0,.31,.013,7.96)
  for(const sign of [-1,1]){
    box(metal,brass,sign*.16,.773,0,.015,.01,7.97)
    box(led,champagne,sign*.138,.778,0,.007,.003,7.95)
  }
  for(let k=-2;k<=2;k++){
    const z=k*1.56
    cyl(metal,steel,0,.783,z,.194,.017,.194)
    cyl(satin,charcoal,0,.795,z,.18,.014,.18)
    for(let i=-3;i<=3;i++)box(satin,ink,0,.803,z+i*.018,.14-i*i*.005,.004,.008)
    cyl(led,champagne,0,.805,z,.019,.006,.019)
  }
  for(const s of [-1,1]) for(let i=0;i<12;i++){
    const x=s*1.48, z=(i-5.5)*.69
    // Leather writing pad, brass stylus, individual touch console and microphone.
    box(leather,0x2c2522,s*.676,.773,z,.536,.006,.524)
    box(leather,charcoal,s*.676,.777,z,.522,.003,.51)
    box(metal,brass,s*.755,.784,z+s*.196,.215,.012,.012)
    box(satin,ink,s*.815,.785,z+s*.196,.04,.013,.013)
    box(metal,steel,s*.592,.789,z,.236,.017,.332)
    box(satin,ink,s*.592,.799,z,.23,.01,.325)
    place(plane,tablet,0xffffff,s*.592,.805,z,.205,.298,1,-Math.PI/2,0,s>0?0:Math.PI)
    cyl(satin,ink,s*.348,.784,z,.084,.026,.084)
    cyl(metal,steel,s*.348,.8,z,.068,.011,.068)
    cyl(metal,steel,s*.387,.878,z,.009,.18,.009,0,0,-s*.45)
    cyl(satin,charcoal,s*.438,.973,z,.027,.072,.027,0,0,-s*.72)
    cyl(led,champagne,s*.42,.953,z,.028,.005,.028,0,0,-s*.72)
    // A dark leather executive chair with a curved outer shell and a five-spoke pedestal.
    cyl(metal,steel,x,.232,z,.081,.319,.081)
    cyl(satin,charcoal,x,.174,z,.106,.2,.106)
    for(let j=0;j<5;j++){
      const a=2*Math.PI*j/5, dx=Math.cos(a), dz=Math.sin(a)
      box(metal,steel,x+.13*dx,.088,z+.13*dz,.264,.03,.04,0,-a)
      cyl(satin,ink,x+.248*dx,.042,z+.248*dz,.072,.069,.072)
    }
    place(soft,satin,0x382c27,x,.39,z,.5,.057,.506)
    place(soft,leather,0x25252b,x,.448,z,.503,.109,.513)
    place(shell,satin,0x593925,x+s*.259,.809,z,.096,.65,.506,0,0,-s*.105)
    place(shell,metal,brass,x+s*.235,.81,z,.074,.644,.507,0,0,-s*.105)
    for(let j=0;j<4;j++){
      place(shell,leather,0x232429,x+s*(.18+j*.016),.579+j*.155,z,.104,.165,.499,0,0,-s*.105)
    }
    for(const a of [-1,1]){
      box(metal,steel,x+s*.036,.53,z+a*.26,.039,.229,.026)
      place(soft,leather,0x26262a,x-s*.023,.655,z+a*.263,.322,.046,.052)
    }
  }

  // Clear glass with narrow etched safety bands. Full 2 m cross-aisles at z=-3.05 and +1.95.
  for(const s of [-1,1]){
    part=s<0?left:right
    const x=s*3.1
    box(led,champagne,x,1.89,5.505,.02,3.745,.013)
    box(metal,charcoal,x,3.727,0,.106,.146,11)
    box(metal,brass,x,3.67,0,.115,.023,11)
    box(led,champagne,x,3.649,0,.106,.014,11)
    for(const [a,b] of [[-5.5,-4.05],[-2.05,.95],[2.95,5.5]]){
      const z=(a+b)/2, d=b-a
      box(pane,0x90c0d8,x,1.874,z,.015,3.55,d)
      box(satin,0x302821,x,.066,z,.081,.132,d)
      box(metal,brass,x,.134,z,.078,.024,d)
      for(const y of [1.11,1.15,1.245])box(etch,0xbcd1c8,x,y,z,.017,y===1.15?.04:.01,d)
      for(const k of [a+.034,b-.034]){
        box(metal,charcoal,x,1.89,k,.084,3.78,.068)
        box(metal,brass,x,1.89,k,.088,3.78,.021)
      }
      if(d>2)box(metal,steel,x,1.89,z,.041,3.78,.024)
    }
    for(const z of [-3.05,1.95]){
      box(pane,0xa4c6e0,x,3.142,z,.015,1.0,2)
      box(metal,brass,x,2.62,z,.062,.055,2)
      box(led,champagne,x,2.59,z,.049,.018,1.99)
    }
  }
  // The live council display sits at z=-5.29, just forward of the recessed black bezel.
  part=back
  box(satin,0x252528,0,1.9,-5.477,6.16,3.8,.13)
  box(metal,brass,0,2.48,-5.397,5.47,2.45,.068)
  box(satin,ink,0,2.48,-5.345,5.435,2.416,.094)
  box(satin,0x3c3029,0,.591,-5.391,5.68,1.182,.064)
  for(let i=-31;i<=31;i++)
    box(satin,0x644634,.089*i,.612,-5.34,.062,1.14,.04)
  box(metal,brass,0,1.189,-5.329,5.68,.028,.044)
  box(led,champagne,0,1.234,-5.343,5.42,.016,.013)
  box(satin,ink,0,.073,-5.306,5.72,.146,.098)
  for(const s of [-1,1]){
    box(metal,brass,s*2.918,1.91,-5.386,.071,3.78,.072)
    box(led,champagne,s*2.83,1.91,-5.39,.027,3.67,.028)
  }
  box(metal,charcoal,0,3.751,-5.402,6.24,.12,.22)
  box(metal,brass,0,3.721,-5.286,6.2,.021,.018)

  const tint=new T.Color()
  for(const {part,geo,mat,items} of batches.values()){
    const mesh=new T.InstancedMesh(geo,mat,items.length)
    items.forEach(([matrix,color],i)=>{
      mesh.setMatrixAt(i,matrix)
      mesh.setColorAt(i,tint.set(color))
    })
    part.add(mesh)
  }
  return {left,right,back}
}
