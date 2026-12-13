// Metre-scale furniture. The screen pixels and their hit targets are provided by
// the floor controller. All fixed objects of one shape and finish share a draw.
export function buildStations(T, scene, banks) {
  const tau = Math.PI * 2, halfPi = Math.PI / 2
  let seed = 457934
  const rnd = () => (seed = Math.imul(1664525, seed) + 1013904223 >>> 0) / 4294967296
  const groups = new Map()
  const vector = (...args) => new T.Vector3(...args)
  const cube = new T.BoxGeometry(), plane = new T.PlaneGeometry()
  const cylinder = new T.CylinderGeometry(.5, .5, 1, 12)
  const sphere = new T.SphereGeometry(.5, 12, 8)
  const ring = new T.TorusGeometry(.45, .05, 6, 22)
  const matrix = new T.Matrix4(), parent = new T.Matrix4()
  const rotation = new T.Quaternion(), euler = new T.Euler()
  const origin = vector(), scale = vector()
  const up = vector(0, 1, 0)

  function instance(geometry, material, color, x, y, z, w, h, d, rx=0, ry=0, rz=0) {
    const id = geometry.id + '/' + material.id
    if (!groups.has(id)) groups.set(id, { geometry, material, items: [] })
    if (rx !== null) rotation.setFromEuler(euler.set(rx, ry, rz))
    matrix.compose(origin.set(x, y, z), rotation, scale.set(w, h, d)).premultiply(parent)
    groups.get(id).items.push([matrix.clone(), color])
  }

  function bevel(rx, ry, rz) {
    const geo = new T.BoxGeometry(1, 1, 1, 3, 3, 3)
    const p = geo.attributes.position, n = geo.attributes.normal
    const r = vector(rx, ry, rz)
    for (let i=0; i<p.count; i++) {
      const v = vector().fromBufferAttribute(p,i)
      const outer = a => Math.abs(a)>.49 ? Math.sign(a) : 0
      const norm = vector(outer(v.x),outer(v.y),outer(v.z)).normalize()
      const inner = vector(Math.sign(v.x),Math.sign(v.y),Math.sign(v.z))
      n.setXYZ(i, norm.x,norm.y,norm.z)
      v.copy(inner).multiplyScalar(.5).add(norm.sub(inner).multiply(r))
      p.setXYZ(i,v.x,v.y,v.z)
    }
    return geo
  }
  const soft = bevel(.115, .41, .12), edged = bevel(.014,.08,.12)
  const key = new T.BoxGeometry()
  const kp = key.attributes.position
  for (let i=0;i<kp.count;i++) if (kp.getY(i)>0) {
    kp.setX(i, kp.getX(i)*.82)
    kp.setZ(i, kp.getZ(i)*.78)
  }
  key.computeVertexNormals()

  function texture(w,h,paint) {
    const canvas = document.createElement('canvas')
    canvas.width=w
    canvas.height=h
    paint(canvas.getContext('2d'),w,h)
    const map = new T.CanvasTexture(canvas)
    map.colorSpace = T.SRGBColorSpace
    map.anisotropy = 4
    return map
  }
  const timber = texture(1024,256,(c,w,h)=>{
    c.fillStyle='#ba7849'
    c.fillRect(0,0,w,h)
    for (let i=0;i<2400;i++) {
      const y=rnd()*h, x=rnd()*w-w*.36
      c.strokeStyle=rnd()<.45?'rgba(67,32,18,.19)':'rgba(249,201,143,.13)'
      c.lineWidth=.2+rnd()*1.4
      c.beginPath()
      c.moveTo(x,y)
      c.bezierCurveTo(x+170,y+Math.sin(y*.1)*4,x+270,y-1,x+rnd()*780,y+Math.cos(y*.072)*5)
      c.stroke()
    }
  })
  const weave = texture(256,256,(c,w,h)=>{
    c.fillStyle='#aaa'
    c.fillRect(0,0,w,h)
    for(let y=0;y<h;y+=2) for(let x=0;x<w;x+=3) {
      c.fillStyle=rnd()>.72?'#ccc':'#777'
      c.fillRect(x+(y%4?1:0),y,1,1)
    }
  })
  const feather = texture(128,128,c=>{
    const radial = c.createRadialGradient(64,64,0,64,64,64)
    for (const [p,a] of [[0,1],[.45,.78],[.72,.27],[1,0]]) {
      radial.addColorStop(p,'rgba(255,255,255,'+a+')')
    }
    c.fillStyle=radial
    c.fillRect(0,0,128,128)
  })
  const standard = (metalness,roughness,extras={}) =>
    new T.MeshStandardMaterial({metalness,roughness,...extras})
  const paint = standard(.18,.46), alloy=standard(.72,.29)
  const wood = standard(.09,.34,{map:timber})
  const textile=standard(.04,.73,{map:weave,vertexColors:true})
  const led = new T.MeshBasicMaterial({toneMapped:false})
  const shadow = new T.MeshBasicMaterial({map:feather, transparent:true, depthWrite:false, opacity:.72, toneMapped:false})
  const bloom = new T.MeshBasicMaterial({map:feather, transparent:true, depthWrite:false, opacity:.22, blending:T.AdditiveBlending, toneMapped:false})
  const black=0x15181d, dark=0x272e37, steel=0x9dabb5, brass=0xd9a259
  const box=(...a)=>instance(cube,...a)
  const round=(...a)=>instance(soft,...a)
  const cyl=(...a)=>instance(cylinder,...a)
  const contact=(x,y,z,w,d)=>instance(plane,shadow,0x000000,x,y,z,w,d,1,-halfPi)
  const glow=(x,y,z,w,d,col)=>instance(plane,bloom,col,x,y,z,w,d,1,-halfPi)
  function bar(material,col,diameter,x1,y1,z1,x2,y2,z2) {
    const line=vector(x2-x1,y2-y1,z2-z1), len=line.length()
    rotation.setFromUnitVectors(up,line.normalize())
    cyl(material,col,(x1+x2)/2,(y1+y2)/2,(z1+z2)/2,diameter,len,diameter,null)
  }

  // The backrest tapers into the lumbar support. Its outside is convex and
  // the front scoops inward at the shoulders. Rings of verts shape the piping.
  function makeBack() {
    const geo=new T.BufferGeometry(), points=[], uvs=[], colors=[], indices=[]
    const N=28
    const profile=[
      [.47,.001],[.475,.145],[.482,.183],[.50,.194],[.55,.204],[.6,.209],
      [.665,.211],[.73,.207],[.8,.213],[.88,.232],[.98,.247],[1.06,.252],
      [1.12,.254],[1.16,.248],[1.193,.236],[1.215,.212],[1.223,.184],[1.23,.001]
    ]
    const curve=v=>Math.sign(v)*Math.pow(Math.abs(v),.66)
    for (let j=0;j<profile.length;j++) {
      const [y,w]=profile[j], t=(y-.47)/.76
      for(let i=0;i<=N;i++) {
        const a=tau*i/N, s=curve(Math.sin(a)), f=curve(Math.cos(a))
        const z=.22+t*.115-.038*Math.exp(-((t-.29)**2)/.042)-s*s*.062
        points.push(s*w,y,z+f*.039*Math.min(1,w*7))
        const shade=(.62+.38*t)*(.86+.14*Math.abs(f))
        colors.push(shade,shade,shade)
        uvs.push(i/N,t)
        if (i<N && j>0) {
          const k=(j-1)*(N+1)+i
          indices.push(k,k+1,k+N+1,k+1,k+N+2,k+N+1)
        }
      }
    }
    geo.setAttribute('position',new T.Float32BufferAttribute(points,3))
    geo.setAttribute('uv',new T.Float32BufferAttribute(uvs,2))
    geo.setAttribute('color',new T.Float32BufferAttribute(colors,3))
    geo.setIndex(indices)
    geo.computeVertexNormals()
    return geo
  }
  const back=makeBack()

  function chair(x,z,index) {
    parent.makeRotationY((rnd()-.5)*.37).setPosition(x,0,z+.95)
    contact(0,.006,0,1.26,1.25)
    contact(0,.007,0,.78,.77)
    const tint=[0x38404a,0x393a3e,0x323c43,0x433e3a][index%4]
    const offset=rnd()*tau
    for(let i=0;i<5;i++) {
      const a=offset+i*tau/5, px=.31*Math.sin(a), pz=.31*Math.cos(a)
      bar(alloy,0x69737c,.039,0,.156,0,px,.087,pz)
      cyl(paint,dark,px,.078,pz,.046,.044,.046)
      cyl(paint,black,px,.037,pz,.072,.055,.072,0,a,halfPi)
      contact(px,.008,pz,.17,.15)
    }
    cyl(paint,black,0,.191,0,.09,.19,.09)
    cyl(alloy,steel,0,.311,0,.056,.12,.056)
    cyl(alloy,brass,0,.28,0,.093,.012,.093)
    round(paint,black,0,.374,.012,.339,.073,.31)
    round(paint,dark,0,.409,0,.50,.063,.485)
    round(paint,tint,0,.456,-.017,.503,.089,.51)
    instance(back,textile,0x56606a,0,0,0,1,1,1)
    for(const s of [-1,1]) {
      bar(alloy,0x68717a,.038,s*.17,.396,.041,s*.285,.463,.041)
      round(paint,dark,s*.286,.544,.04,.045,.219,.064)
      round(alloy,steel,s*.286,.631,.04,.041,.06,.054)
      round(paint,black,s*.286,.67,-.015,.071,.048,.285)
      bar(alloy,0x68737e,.023,s*.014,.76,.309,s*.146,.973,.313)
      bar(alloy,0x68737e,.026,s*.146,.973,.313,s*.146,.973,.27)
    }
    bar(paint,black,.071,0,.373,.106,0,.422,.263)
    bar(alloy,0x707984,.05,0,.422,.263,0,.792,.319)
    round(paint,dark,0,.781,.315,.092,.17,.048,-.15)
    round(alloy,brass,0,.803,.343,.055,.016,.006,-.15)
    round(alloy,0x7b858e,0,1.165,.375,.102,.022,.008,-.1)
  }

  function desk({x,z}) {
    parent.makeTranslation(x,0,z)
    contact(0,.004,.16,7.4,2.74)
    contact(0,.005,.08,6.1,1.85)
    // Slab, aluminium reveals and a continuous light behind the front lip.
    box(wood,0xc6aa90,0,.741,.162,4.8,.058,.924)
    box(alloy,brass,0,.709,.162,4.797,.009,.919)
    box(paint,black,0,.667,.11,4.74,.075,.81)
    box(led,0xffbe71,0,.694,.517,4.69,.008,.008)
    box(wood,0x8c7668,0,.445,-.225,4.41,.453,.053)
    box(alloy,0x778491,0,.224,-.228,4.41,.019,.06)
    box(paint,dark,0,.785,-.226,4.72,.03,.115)
    for (const side of [-1,1]) {
      const edge=2.296*side
      contact(edge,.009,.11,.54,1.72)
      box(paint,black,edge,.036,.109,.149,.072,.773)
      box(wood,0x9c8472,edge,.356,.11,.179,.587,.798)
      box(alloy,brass,edge,.065,.11,.185,.015,.8)
      box(alloy,dark,edge,.366,.507,.16,.554,.012)
      box(led,0xffb459,edge,.383,.515,.008,.393,.004)
      glow(edge,.011,.5,.56,.66,0xff812b)
    }
    for(const dx of [-1.2,0,1.2]) {
      contact(dx,.009,.21,.89,1.49)
      box(paint,black,dx,.328,.124,.343,.621,.654)
      for (const [y,height] of [[.187,.235],[.398,.163],[.561,.134]]) {
        box(paint,dark,dx,y,.46,.326,height,.02)
        box(alloy,steel,dx,y+height*.25,.477,.115,.012,.018)
      }
    }
  }

  function screens(x,z,i) {
    parent.makeTranslation(x,0,z)
    contact(0,.771,-.067,.74,.53)
    round(alloy,dark,0,.785,-.046,.393,.026,.24)
    cyl(alloy,steel,0,1.286,-.122,.049,1.02,.049)
    for (const y of [1.13,1.71]) {
      cyl(alloy,0x525b67,0,y,-.113,.09,.118,.09)
      round(paint,dark,0,y,-.06,.41,.247,.053)
      instance(edged,paint,black,0,y,-.022,1.131,.564,.044)
      box(alloy,0x55616b,0,y-.274,.001,1.102,.012,.002)
      box(led,0x7adfba,.514,y-.274,.002,.009,.003,.002)
      for(let s of [-1,1]) {
        box(alloy,0x58606a,.564*s,y,-.02,.006,.535,.029)
      }
    }
    glow(0,.772,.18,1.58,.867,i%3?0x538ed9:0x71a8cb)
  }

  function inputs(x,z,i) {
    parent.makeTranslation(x,0,z)
    const kx=(rnd()-.5)*.037-.065, kz=.311+(rnd()-.5)*.042
    box(paint,0x20262d,0,.773,.336,.79,.005,.413)
    box(alloy,0x4b545b,kx,.782,kz,.449,.017,.142)
    box(led,0x4a5d6c,kx,.791,kz,.44,.002,.132)
    for(let row=0;row<6;row++) for(let col=0;col<21;col++) {
      if (row===5 && col>3 && col<10) continue
      const space=row===5 && col===3
      const tone=(col===0 && row===0)?0xe19343:(col>15 || row===0)?0x333b47:0x181e26
      instance(key,paint,tone,kx+(col-10+(space?3:0))*.0208,.796,kz+(row-2.5)*.0214,space ? .143 : .019,.01,.019)
    }
    round(paint,black,kx,.786,kz+.107,.454,.019,.058)
    const mx=.246+(rnd()-.5)*.05, mz=.341+(rnd()-.5)*.09
    contact(mx,.777,mz,.129,.183)
    instance(sphere,paint,i%5?dark:0xb3b7b7,mx,.792,mz,.067,.044,.12)
    box(paint,black,mx,.813,mz-.019,.008,.009,.019)
    glow(0,.816,.135,1.1,.62,0x4571ac)
  }

  function details(x,z,i) {
    // Coffee, notebooks and phones sit to either side of the keyboard.
    parent.makeRotationY((rnd()-.5)*.24).setPosition(x+.475,0,z+.18+rnd()*.135)
    if(i%3) {
      const color = (i%4===1) ? 0x343d42 : 0xeee5cc
      contact(0,.771,0,.24,.2)
      cyl(paint,black,0,.774,0,.126,.006,.126)
      cyl(paint,color,0,.831,0,.092,.108,.092)
      cyl(paint,0x3b2319,0,.8851,0,.082,.002,.082)
      instance(ring,paint,color,0,.886,0,.093,.093,.066,halfPi)
      instance(ring,paint,color,.047,.838,0,.058,.068,.119)
    } else {
      contact(0,.771,0,.18,.16)
      cyl(alloy,0x8294a2,0,.883,0,.072,.221,.072)
      cyl(paint,black,0,1.006,0,.065,.031,.065)
      cyl(alloy,brass,0,.982,0,.074,.007,.074)
    }
    parent.makeRotationY((rnd()-.5)*.13).setPosition(x-.493,0,z+.336+rnd()*.116)
    contact(0,.771,0,.263,.36)
    if(i%2) {
      box(paint,i%3 ? 0x543627 : dark,0,.781,0,.153,.02,.218)
      box(paint,0xddd2af,0,.785,0,.149,.012,.21)
      box(paint,i%3 ? 0x624430 : dark,0,.793,0,.153,.004,.218)
      box(paint,black,.064,.795,0,.008,.003,.219)
      cyl(alloy,brass,-.036,.800,.002,.009,.15,.009,halfPi,0,.19)
    } else {
      round(alloy,steel,0,.776,0,.082,.012,.16)
      box(paint,black,0,.782,0,.078,.003,.153)
      if (i%4) {
        box(led,0x2a5264,0,.784,0,.07,.001,.138)
        for(let n=0;n<6;n++)
          box(led,n%2?0x95adb8:0x67c3be,-.009*rnd(),.785,n*.014-.027,.028+rnd()*.021,.001,.004)
      }
    }
  }

  let index=0
  for (const bank of banks) {
    desk(bank)
    for (const dx of [-1.8,-.6,.6,1.8]) {
      const x=bank.x+dx, z=bank.z
      screens(x,z,index)
      inputs(x,z,index)
      details(x,z,index)
      chair(x,z,index)
      index++
    }
  }
  for (const {geometry,material,items} of groups.values()) {
    const mesh = new T.InstancedMesh(geometry,material,items.length)
    mesh.name = 'Trading stations'
    const color = new T.Color()
    items.forEach(([transform,tint],i)=>{
      mesh.setMatrixAt(i,transform)
      mesh.setColorAt(i,color.setHex(tint))
    })
    mesh.computeBoundingSphere()
    scene.add(mesh)
  }
}
