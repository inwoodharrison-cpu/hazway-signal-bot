// V8.1 interior kit: reusable beveled meshes, authored department layouts and real-data screen placements.
export const interiorStatic=new Set();
let kitCache;
// Prestige interiors: each department has its own stone, timber, metal, leather and signature pieces.
const themes=[
 {floor:['marble','#14151a','#c9a45c'],wall:['wood','#4a2f1f'],metal:0xd4ad5e,leather:0xe8dcc4,rug:0x3b2f22,ceiling:0x17130f,glow:0xffd89a,piece:'chandelier'},
 {floor:['marble','#0d1a2e','#7fa8d8'],wall:['wood','#17263b'],metal:0xc9d4df,leather:0x14345e,rug:0x0b1526,ceiling:0x080e19,glow:0x9fd0ff,piece:'ticker'},
 {floor:['marble','#17101f','#a784c9'],wall:['wood','#3a2144'],metal:0xc99a5b,leather:0x55235f,rug:0x24102d,ceiling:0x100a17,glow:0xe2bcff,piece:'halo'},
 {floor:['marble','#e9e6dc','#8fa89c'],wall:['wood','#b9966b'],metal:0xb9a06a,leather:0x1f5a48,rug:0xcfc8b6,ceiling:0xe4ded0,glow:0xd8ffe9,piece:'greenwall'},
 {floor:['marble','#0c0c0e','#8a5a32'],wall:['wood','#241c19'],metal:0xa66f3d,leather:0x5e1519,rug:0x1b0d0d,ceiling:0x0b0a0a,glow:0xffa46b,piece:'hex'},
 {floor:['marble','#b9b2a4','#857c6d'],wall:['wood','#6f543b'],metal:0xc4c9cc,leather:0x1d4f55,rug:0x4b5557,ceiling:0x35302a,glow:0xfff0cf,piece:'slats'},
 {floor:['marble','#efe8d8','#b89a5c'],wall:['marble','#e2d6bc','#a98e58'],metal:0xe0b657,leather:0x0f4a32,rug:0x143d2d,ceiling:0xcdb47a,glow:0xffdf9e,piece:'treasury'},
 {floor:['marble','#09090b','#7b2632'],wall:['wood','#1b1b20'],metal:0xbfc3c9,leather:0x6b0f1c,rug:0x2a080d,ceiling:0x060607,glow:0xff6d78,piece:'globe'},
 {floor:['marble','#d9cfbd','#97815a'],wall:['wood','#4d3a2a'],metal:0xc9a35d,leather:0x125e59,rug:0x243b39,ceiling:0x29231d,glow:0xffe0ae,piece:'academy'}
];
const themeCache=new Map();
function stoneTexture(T,kind,base,vein){
 const c=document.createElement('canvas');c.width=c.height=512;const x=c.getContext('2d');let seed=97;const rnd=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
 x.fillStyle=base;x.fillRect(0,0,512,512);
 if(kind==='marble'){x.strokeStyle=vein;for(let n=0;n<26;n++){x.globalAlpha=.08+rnd()*.3;x.lineWidth=.6+rnd()*2.6;x.beginPath();let px=rnd()*512,py=rnd()*512;x.moveTo(px,py);for(let j=0;j<5;j++){const nx=px+(rnd()-.3)*230,ny=py+(rnd()-.5)*210;x.quadraticCurveTo(px+(rnd()-.5)*150,py+(rnd()-.5)*150,nx,ny);px=nx;py=ny}x.stroke()}}
 else{for(let p=0;p<512;p+=64){x.globalAlpha=.06+rnd()*.14;x.fillStyle=rnd()>.5?'#fff':'#000';x.fillRect(p,0,64,512);x.globalAlpha=.55;x.fillStyle='#000';x.fillRect(p,0,2,512);for(let q=0;q<26;q++){x.globalAlpha=.05+rnd()*.12;x.fillStyle=rnd()>.5?'#fff':'#000';x.fillRect(p+rnd()*62,0,1+rnd()*2,512)}}}
 const t=new T.CanvasTexture(c);t.colorSpace=T.SRGBColorSpace;t.anisotropy=4;return t;
}
function themeFor(T,i){
 if(themeCache.has(i))return themeCache.get(i);
 const t=themes[i],std=o=>new T.MeshStandardMaterial(o),surf=([kind,base,vein],o)=>std({map:stoneTexture(T,kind,base,vein),...o});
 const out={spec:t,kit:{stone:surf(t.floor,{metalness:.3,roughness:.16}),wall:surf(t.wall,{metalness:.12,roughness:.4}),wood:surf(t.wall,{metalness:.15,roughness:.32}),
  silver:std({color:t.metal,metalness:.92,roughness:.2,emissive:t.metal,emissiveIntensity:.14}),leather:std({color:t.leather,metalness:.04,roughness:.5}),
  carpet:std({color:t.rug,metalness:0,roughness:.97}),graphite:std({color:t.ceiling,metalness:.3,roughness:.48}),warm:new T.MeshBasicMaterial({color:t.glow,toneMapped:false})},
  glow:new T.MeshBasicMaterial({color:t.glow,toneMapped:false}),green:std({color:0x2f6b3c,roughness:.9}),green2:std({color:0x4f8a45,roughness:.9}),ocean:std({color:0x123b63,metalness:.55,roughness:.22})};
 themeCache.set(i,out);return out;
}
function signature(T,g,i,k,th,h){
 const {box,group}=h,wx=i>=8?.55:0,m=k.silver,glow=th.glow;
 const add=(geo,mat,x,y,z,sx,sy,sz,p=g)=>{const o=new T.Mesh(geo,mat);o.position.set(x,y,z);o.scale.set(sx,sy,sz);p.add(o);return o};
 const hoop=(x,y,z,r,mat=m,rx=Math.PI/2,ry=0)=>{const o=add(k.ring,mat,x,y,z,r,r,r);o.rotation.set(rx,ry,0);return o};
 const plant=(x,z)=>{add(k.cylinder,m,x,.5,z,.42,.8,.42);add(k.sphere,th.green,x,1.55,z,.8,1.05,.8);add(k.sphere,th.green2,x+.25,2.15,z-.15,.55,.75,.55)};
 const sofa=(x,z,rot)=>{const p=group(g,x,0,z);p.rotation.y=rot;add(k.rounded,k.leather,0,.42,0,2.7,.38,.95,p);add(k.rounded,k.leather,0,.92,.42,2.7,.75,.25,p);for(const s of [-1,1])add(k.rounded,k.leather,s*1.45,.66,0,.28,.62,.95,p);add(k.rounded,m,0,.17,0,2.6,.1,.85,p);add(k.cylinder,k.stone,0,.42,-1.25,.62,.09,.62,p);add(k.cylinder,m,0,.22,-1.25,.1,.4,.1,p)};
 // Linings cover the exterior glazing; gold or metal pilasters give the walls rhythm.
 for(const s of [-1,1]){box(g,.08,4.65,18.3,s*(7.36-wx),2.45,0,k.wall);for(const z of [-8.6,-5.8,-3,-.2,2.6,5.4,8.2])box(g,.22,4.6,.2,s*(7.2-wx),2.42,z,m);box(g,.2,.14,18.2,s*(7.18-wx),4.6,0,m)}
 for(const x of [-2.3,2.3])box(g,.1,.04,17.7,x,.215,0,m);
 plant(-6.45,8.25);plant(6.45,8.25);
 const p=th.spec.piece;
 if(p==='chandelier'||p==='treasury'){
  for(const z of [-3.5,3.5]){add(k.cylinder,m,0,4.55,z,.035,.75,.035);[[1.55,4.2],[1.1,3.95],[.65,3.72]].forEach(([r,y])=>{hoop(0,y,z,r);for(let a=0;a<12;a++)add(k.sphere,glow,Math.cos(a*Math.PI/6)*r,y-.14,z+Math.sin(a*Math.PI/6)*r,.07,.13,.07)})}
 }
 if(p==='treasury'){
  for(const s of [-1,1])for(const z of [-6.6,.6]){add(k.cylinder,k.wall,s*6.55,2.45,z,.34,4.6,.34);add(k.cylinder,m,s*6.55,.28,z,.48,.36,.48);add(k.cylinder,m,s*6.55,4.68,z,.48,.3,.48)}
  box(g,2.6,.75,1.3,4.6,.5,0,k.stone);for(let y=0;y<4;y++)for(let n=0;n<5-y;n++)for(const z of [-.3,.3])add(k.rounded,m,4.6+(n-(4-y)/2)*.45,.97+y*.19,z,.4,.17,.52);
  for(let x=-5.4;x<6;x+=2.7)for(let z=-7.4;z<8;z+=3.7)box(g,2.3,.05,3.2,x,4.95,z,m);
 }
 if(p==='ticker'){for(const s of [-1,1]){box(g,.14,.5,16.5,s*6.98,4.2,0,k.graphite);for(let z=-7.8;z<8;z+=.62)box(g,.06,.14+.22*Math.abs(Math.sin(z*1.7)),.3,s*6.88,4.2,z,glow)}
  box(g,.9,.14,11,0,4.3,0,m);box(g,.7,.05,10.7,0,4.2,0,glow);sofa(-4.8,8,0)}
 if(p==='halo'){[2.6,1.9,1.2].forEach((r,n)=>{hoop(0,4.25-n*.28,0,r,m,Math.PI/2+.12*n);hoop(0,4.2-n*.28,0,r*.96,glow,Math.PI/2+.12*n)});add(k.sphere,glow,0,3.6,0,.38,.38,.38);sofa(0,8.1,0)}
 if(p==='greenwall'){for(const s of [-1,1])for(let z=-2.6;z<2.6;z+=.55)for(let y=.9;y<4.2;y+=.55)add(k.sphere,(Math.round(z*3+y*5)&1)?th.green:th.green2,s*7.05,y,z,.3,.4,.42);
  hoop(0,4.72,0,3);hoop(0,4.7,0,2.75,glow);plant(-6.45,-8);plant(6.45,-8)}
 if(p==='hex'){for(let x=-4.4;x<5;x+=2.2)for(let z=-6.6;z<7;z+=2.6){const o=hoop(x,4.72,z+(Math.round(x)&1?1.3:0),1.05,glow);o.geometry=k.hex}sofa(4.8,8,0)}
 if(p==='slats'){for(let z=-8.4;z<8.6;z+=.55)box(g,13.6,.24,.16,0,4.7,z,k.wood);for(const z of [-5,0,5]){add(k.cylinder,m,0,4.25,z,.025,.7,.025);add(k.sphere,glow,0,3.82,z,.34,.26,.34)}plant(-6.45,1);plant(6.45,1)}
 if(p==='globe'){add(k.sphere,th.ocean,0,3.72,3.2,.82,.82,.82);for(const r of [[Math.PI/2,0],[0,0],[0,Math.PI/2],[Math.PI/3,.6]])hoop(0,3.72,3.2,.86,m,r[0],r[1]);hoop(0,3.72,3.2,1.3,glow,Math.PI/2-.3);add(k.cylinder,m,0,4.72,3.2,.03,.5,.03);
  for(const s of [-1,1])for(let z=-6;z<7;z+=4)box(g,.06,2.7,.12,s*7.05,2.5,z,glow);sofa(-4.8,8,0)}
 if(p==='academy'){for(const s of [-1,1])for(let y=.7;y<4;y+=.8){box(g,.5,.07,3.4,s*6.55,y,-7.2,k.wood);for(let n=0;n<11;n++)box(g,.32,.48+.12*((n*7)%3)/2,.2,s*6.55,y+.31,-8.6+n*.28,n%3?k.leather:m)}
  for(const z of [-4,0,4]){hoop(0,4.38,z,1.15);hoop(0,4.34,z,1.07,glow);add(k.cylinder,m,0,4.62,z,.025,.45,.025)}}
}
export function buildTrainingFloor(T,g,floor,h){const base=kitFor(T),id=8+floor;
 if(!themes[id])themes[id]={...themes[[8,1,2,5,4][floor]]};
 const th=themeFor(T,id),k={...base,...th.kit};
 h.box(g,14.3,.04,18.2,0,.195,0,k.stone);h.box(g,3.8,.03,17.6,0,.23,0,k.carpet);h.box(g,14.4,.05,18.5,0,4.76,0,k.graphite);
 signature(T,g,id,k,th,h);
}
function kitFor(T){if(kitCache)return kitCache;
 const shape=new T.Shape();shape.moveTo(-.42,-.42);shape.lineTo(.42,-.42);shape.lineTo(.42,.42);shape.lineTo(-.42,.42);shape.closePath();
 const rounded=new T.ExtrudeGeometry(shape,{depth:.84,bevelEnabled:true,bevelThickness:.08,bevelSize:.08,bevelSegments:3,steps:1});rounded.translate(0,0,-.42);
 const cylinder=new T.CylinderGeometry(1,1,1,32),sphere=new T.SphereGeometry(1,18,12),ring=new T.TorusGeometry(1,.035,8,48),hex=new T.TorusGeometry(1,.045,6,6);
 for(const g of [rounded,cylinder,sphere,ring,hex])interiorStatic.add(g);
 const mat=(color,metalness,roughness)=>new T.MeshStandardMaterial({color,metalness,roughness});
 return kitCache={rounded,cylinder,sphere,ring,hex,graphite:mat(0x43566c,.55,.35),silver:mat(0xb8cee1,.76,.26),leather:mat(0x36516c,.05,.72),wall:mat(0x7896ab,.25,.52),glass:mat(0x5bafd2,.7,.22),carpet:mat(0x344f72,0,.96),stone:mat(0xa7bfcb,.28,.45),wood:mat(0x99734e,.12,.5),white:new T.MeshBasicMaterial({color:0xe3edf4,toneMapped:false}),warm:new T.MeshBasicMaterial({color:0xffd7a2,toneMapped:false}),black:new T.MeshStandardMaterial({color:0x090f1a,metalness:.3,roughness:.55})}
}
export const layouts=[
 [[4.4,8,-1,-Math.PI/2],[7.6,8,-1,Math.PI/2]],
 [[-4.5,0,-5,0],[4.5,0,-5,0],[-4.5,0,0,0],[4.5,0,0,0],[-4.5,0,5,0],[4.5,0,5,0]],
 [[-4.4,0,-3.7,-Math.PI/6],[4.4,0,-3.7,Math.PI/6],[-4.4,0,3,-Math.PI/6],[4.4,0,3,Math.PI/6]],
 [[-4.7,0,-4.4,-Math.PI/10],[4.7,0,-4.4,Math.PI/10],[-4.7,0,2,-Math.PI/10]],
 [[-4.6,0,-2.8,-Math.PI/5],[4.6,0,-2.8,Math.PI/5]],
 [[-4.5,0,-4.8,0],[4.5,0,-4.8,0],[-4.5,0,2.6,0]],
 [[-4.6,0,-3.3,-Math.PI/5]],
 [[-4.6,0,-3.6,-Math.PI/8],[4.6,0,-3.6,Math.PI/8],[4.6,0,3.6,Math.PI/8]]
];
export function buildInterior(T,g,i,{box,group,materials,accents}){
 const th=themeFor(T,i),k={...kitFor(T),...th.kit},ac=accents[i];const add=(p,geo,mat,x,y,z,sx,sy,sz)=>{const o=new T.Mesh(geo,mat);o.position.set(x,y,z);o.scale.set(sx,sy,sz);p.add(o);return o};
 const round=(p,w,h,d,x,y,z,m)=>add(p,k.rounded,m,x,y,z,w,h,d);
 const cyl=(p,r,h,x,y,z,m)=>add(p,k.cylinder,m,x,y,z,r,h,r);
 const line=(p,w,h,d,x,y,z,m=ac)=>box(p,w,h,d,x,y,z,m);
 const chair=(p,x,y,z,rot=0)=>{const c=group(p,x,y,z);c.rotation.y=rot;
  cyl(c,.30,.075,0,.06,0,k.graphite);cyl(c,.055,.32,0,.25,0,k.silver);
  round(c,.68,.13,.68,0,.45,0,k.leather);const back=round(c,.65,.75,.15,0,.88,.30,k.leather);back.rotation.x=-.10;
  round(c,.47,.17,.14,0,1.26,.32,k.leather);
  for(const side of [-1,1]){round(c,.09,.27,.09,side*.34,.61,.06,k.silver);round(c,.13,.075,.40,side*.34,.76,-.03,k.leather);line(c,.08,.024,.28,side*.34,.81,-.03)}return c};
 const workstation=(p)=>{round(p,2.72,.13,1.32,0,.88,0,k.graphite);round(p,2.52,.065,1.16,0,.975,0,k.stone);round(p,2.35,.045,.12,0,.92,.65,ac);
  for(const side of [-1,1]){const foot=round(p,.20,.78,1.08,side*1.10,.42,0,k.silver);foot.rotation.z=side*.08;round(p,.29,.11,1.24,side*1.1,.12,0,k.graphite)}
  round(p,1.92,1.0,.12,0,1.55,-.36,k.black);round(p,1.98,.055,.16,0,1.05,-.36,ac);round(p,.38,.14,.24,0,1.04,-.34,k.silver);
  round(p,1.00,.055,.36,0,1.016,.14,k.black);for(let x=-.43;x<.44;x+=.095)for(let z=.025;z<.29;z+=.085)box(p,.071,.015,.061,x,1.05,z,k.silver);
  round(p,.17,.06,.25,.66,1.025,.17,k.leather);chair(p,0,0,.90);
  for(const side of [-1,1])round(p,.10,.04,.42,side*1.05,1.018,.02,k.graphite);
 };
 const screenFrame=(p,w,h,x,y,z,rot=0)=>{const f=group(p,x,y,z);f.rotation.y=rot;round(f,w+.20,h+.20,.18,0,0,0,k.graphite);line(f,w+.12,.04,.18,0,-h/2-.07,.10);};
 if(i===0){
  // Full boardroom in the right tower; the former narrow bridge becomes the connecting gallery.
  const r=group(g,6,8,0);
  round(r,8.65,.12,18.7,0,.06,0,k.stone);round(r,7.1,.07,11.8,0,.13,-.6,k.carpet);
  round(r,8.4,.20,18.5,0,4.5,0,k.graphite);for(const z of [-7,-3.5,0,3.5,7]){round(r,7.7,.12,.30,0,4.32,z,k.silver);line(r,7.45,.045,.14,0,4.22,z,k.white)}for(const x of [-3.8,3.8])line(r,.10,.055,16.8,x,4.30,0,k.warm)
  for(const z of [-7,-4,0,4,7]){round(r,.18,4.1,2.72,4.27,2.25,z,k.wall);line(r,.05,3.6,.045,4.15,2.25,z-1.4)}
  for(const z of [-8.7,8.7]){round(r,8.25,4.15,.17,0,2.22,z,k.wall);line(r,7.9,.045,.08,0,4.10,z===-8.7?z+.13:z-.13)}
  round(r,2.55,.22,5.25,0,.86,-1,k.wood);round(r,2.43,.075,5.06,0,1.005,-1,k.graphite);round(r,2.35,.065,.10,0,.91,1.57,ac);
  for(const z of [-2.7,.7])round(r,1.6,.74,.50,0,.42,z,k.silver);
  for(const x of [-1.6,1.6])for(const z of [-2.5,-1,.5])chair(r,x,0,z,x<0?-Math.PI/2:Math.PI/2);
  for(const x of [-.65,.65]){round(r,.35,.045,.75,x,1.07,-1,k.black);line(r,.11,.018,.47,x,1.095,-1)}
  screenFrame(r,7.35,2.75,0,2.72,-8.58);
  for(const x of [-3.7,3.7]){line(r,.055,.045,15,x,4.17,0,k.warm);round(r,.12,2.8,2.1,x,2.3,6.7,k.wood)}
  for(const x of [-3.6,3.6]){round(r,.6,1.9,.70,x,1.02,-7.5,k.graphite);line(r,.065,1.65,.06,x,1.02,-7.1)}
  for(const z of [-4,3]){const c=group(r,0,0,z);for(const [R,y] of [[1.35,3.75],[.9,3.5],[.5,3.3]]){const o=add(c,k.ring,k.silver,0,y,0,R,R,R);o.rotation.x=Math.PI/2;for(let a=0;a<10;a++)add(c,k.sphere,th.glow,Math.cos(a*Math.PI/5)*R,y-.13,Math.sin(a*Math.PI/5)*R,.065,.12,.065)}add(c,k.cylinder,k.silver,0,4.05,0,.03,.6,.03)}
  for(const s of [-1,1]){box(r,.1,4.15,5.1,-4.22,2.22,s*6.1,k.wall);for(const z of [3.65,6.1,8.55])box(r,.2,4.15,.18,-4.1,2.22,s*z,k.silver)}
  for(const z of [-3.36,3.36]){box(g,3.05,3.75,.06,0,10,z,k.wall);box(g,3.05,.1,.1,0,11.75,z,k.silver);box(g,3.05,.1,.1,0,8.3,z,k.silver)}
  for(const [x,z] of [[-3.6,8],[3.6,8]]){add(r,k.cylinder,k.silver,x,.5,z,.36,.75,.36);add(r,k.sphere,th.green,x,1.45,z,.65,.95,.65)}
  return;
 }
 signature(T,g,i,k,th,{box,group});
 // A proper finished room: acoustic wall panels, recessed ceiling, layered floor and architectural lighting.
 round(g,14.55,.085,18.45,0,.105,0,k.stone);round(g,4.0,.045,17.8,0,.16,0,k.carpet);
 for(const x of [-2.13,2.13])line(g,.07,.03,17.7,x,.19,0);
 for(const side of [-1,1]){
  for(const z of [-7.2,-4.4,-1.6,1.2,4,6.8]){round(g,.18,4.7,2.6,side*7.27,2.55,z,k.wall);line(g,.05,4.0,.045,side*7.13,2.55,z-1.34,i===7?ac:k.white)}
  round(g,.26,.24,18.2,side*7.05,.24,0,k.graphite);line(g,.045,.09,18,side*6.90,.35,0);
  round(g,4.35,.055,17.65,side*4.6,.155,0,i===6?k.wood:k.carpet)
 }
 round(g,14.5,.22,18.1,0,5.08,0,k.graphite);
 for(const z of [-7.4,-3.7,0,3.7,7.4]){round(g,13.8,.15,.32,0,4.90,z,k.silver);line(g,13.35,.05,.15,0,4.80,z,k.white)}
 for(const x of [-5.9,5.9]){line(g,.13,.045,17.6,x,4.77,0,k.warm);line(g,.07,.04,17.6,x>0?6.85:-6.85,4.62,0,k.white)}
 // Full-width fitted video wall, flush screen and surrounding acoustic panels.
 round(g,14.35,4.6,.18,0,2.46,-9.24,k.wall);
 screenFrame(g,i===7?11.4:10.25,3.05,0,2.78,-9.10);
 line(g,13.7,.055,.09,0,.45,-9.04);line(g,13.65,.07,.08,0,4.56,-9.02,k.warm);
 // Each room uses its own desk arrangement, not six empty duplicate workstations.
 layouts[i].forEach(([x,y,z,rot])=>{const p=group(g,x,y,z);p.rotation.y=rot;workstation(p)});
 // Department-specific finishes and recessed accent lighting, outside the walkable aisle.
 const roomLight=th.glow;
 for(const side of [-1,1]){
  for(const z of [-7.1,-1.1,4.9]){
   round(g,.12,2.2,2.1,side*7.08,2.65,z,k.leather);
   line(g,.055,1.9,.06,side*6.99,2.65,z-1,roomLight);
  }
  line(g,.08,.06,13.2,side*4.6,4.64,0,roomLight);
 }
 // Floating trim across the video-wall surround; never overlay live monitor surfaces.
 round(g,10.8,.16,.19,0,4.63,-8.95,k.silver);
 line(g,10.6,.035,.06,0,4.53,-8.82,roomLight);
 const tower=(x,z,h=3.2)=>{round(g,.92,h,.65,x,h/2,z,k.graphite);for(let y=.4;y<h-.1;y+=.28){round(g,.75,.12,.055,x,y,z+.36,k.black);line(g,.09,.037,.06,x+.24,y,z+.40,ac)}};
 if(i===1){for(const x of [-6.3,6.3]){round(g,.55,3.6,6.8,x,2.25,-1,k.graphite);line(g,.06,.10,6.6,x+(x<0?.31:-.31),3.89,-1)}}
 if(i===2){for(const x of [-6.25,6.25]){const r=add(g,k.ring,ac,x,3.6,-6.7,1.2,1.2,1.2);r.rotation.y=Math.PI/2;cyl(g,.5,1.6,x,.85,-6.7,k.graphite)}}
 if(i===3){for(const x of [-6.2,6.2])for(const z of [4.8,7.1])tower(x,z,2.5);round(g,2.1,.78,.75,4.6,.50,6.5,k.stone)}
 if(i===4){for(const x of [-6.25,6.25])for(const z of [3.1,6.3])tower(x,z,3.45);round(g,2.2,.12,2.0,-4.6,.17,5.4,k.graphite)}
 if(i===5){for(const x of [-6.25,6.25])for(const z of [-7.0,5.5,7.1])tower(x,z,3.8)}
 if(i===6){for(const x of [-5.65,5.65]){const p=group(g,x,0,5.6);round(p,2.0,2.75,.8,0,1.45,0,k.graphite);const vault=cyl(p,.73,.17,0,1.45,.46,k.silver);vault.rotation.x=Math.PI/2;const inner=cyl(p,.54,.18,0,1.45,.58,k.glass);inner.rotation.x=Math.PI/2;const latch=round(p,.85,.13,.16,0,1.45,.73,k.silver);latch.rotation.z=.45;line(p,.62,.05,.08,0,2.50,.48)}}
 if(i===7){for(const x of [-6.35,6.35]){round(g,.58,.75,5.5,x,.45,4.2,k.graphite);line(g,.07,.055,5.2,x,.88,4.2)}}
}
