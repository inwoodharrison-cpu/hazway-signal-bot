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
 const N=1024,c=document.createElement('canvas');c.width=c.height=N;const x=c.getContext('2d');let seed=97;const rnd=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
 x.fillStyle=base;x.fillRect(0,0,N,N);
 const cloud=(count,size,alpha)=>{for(let n=0;n<count;n++){const px=rnd()*N,py=rnd()*N,r=size*(.4+rnd()),gr=x.createRadialGradient(px,py,0,px,py,r),v=rnd()>.5?'255,255,255':'0,0,0';gr.addColorStop(0,`rgba(${v},${alpha*(.3+rnd())})`);gr.addColorStop(1,`rgba(${v},0)`);x.fillStyle=gr;x.fillRect(px-r,py-r,r*2,r*2)}};
 if(kind==='marble'){cloud(90,260,.07);x.strokeStyle=vein;x.lineCap='round';
  for(let n=0;n<16;n++){let px=rnd()*N,py=rnd()*N,dir=.5+rnd()*1.1;const main=rnd()<.35;
   const pts=[[px,py]];for(let j=0;j<60;j++){dir+=(rnd()-.5)*.55;px+=Math.cos(dir)*24;py+=Math.sin(dir)*24;pts.push([px,py])}
   for(const [w,al] of main?[[16,.035],[6,.09],[1.8,.55]]:[[5,.035],[.9,.3]]){x.globalAlpha=al;x.lineWidth=w;x.beginPath();pts.forEach(([u,v],j)=>j?x.lineTo(u,v):x.moveTo(u,v));x.stroke()}}
  x.globalAlpha=.16;x.strokeStyle='#000';x.lineWidth=1.5;for(let q=0;q<=N;q+=N/2){x.beginPath();x.moveTo(q,0);x.lineTo(q,N);x.moveTo(0,q);x.lineTo(N,q);x.stroke()}
 }else{cloud(50,300,.1);
  for(let q=0;q<1500;q++){const px=rnd()*N,dark=rnd()>.4;x.globalAlpha=.035+rnd()*.15;x.strokeStyle=dark?'#000':'#ffe3bd';x.lineWidth=.5+rnd()*2.2;x.beginPath();x.moveTo(px,0);const amp=6+rnd()*26,ph=rnd()*7;for(let y=0;y<=N;y+=64)x.lineTo(px+Math.sin(y/190+ph)*amp,y);x.stroke()}
  for(let p=0;p<N;p+=256){x.globalAlpha=.5;x.fillStyle='#000';x.fillRect(p,0,2,N);x.globalAlpha=.12;x.fillStyle='#fff';x.fillRect(p+2,0,2,N)}}
 x.globalAlpha=1;
 const t=new T.CanvasTexture(c);t.colorSpace=T.SRGBColorSpace;t.anisotropy=8;t.wrapS=t.wrapT=T.RepeatWrapping;return t;
}
function grain(T,kind){
 const N=512,c=document.createElement('canvas');c.width=c.height=N;const x=c.getContext('2d');let seed=41;const rnd=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
 x.fillStyle='#999';x.fillRect(0,0,N,N);
 if(kind==='brushed')for(let n=0;n<2600;n++){x.globalAlpha=.08+rnd()*.3;x.fillStyle=rnd()>.5?'#fff':'#333';x.fillRect(rnd()*N,rnd()*N,40+rnd()*220,1)}
 else if(kind==='leather')for(let n=0;n<7000;n++){x.globalAlpha=.12+rnd()*.3;x.fillStyle=rnd()>.5?'#fff':'#222';x.beginPath();x.arc(rnd()*N,rnd()*N,.8+rnd()*2.4,0,7);x.fill()}
 else for(let n=0;n<26000;n++){x.globalAlpha=.2+rnd()*.5;x.fillStyle=rnd()>.5?'#fff':'#111';x.fillRect(rnd()*N,rnd()*N,1.5,1.5)}
 const t=new T.CanvasTexture(c);t.wrapS=t.wrapT=T.RepeatWrapping;t.anisotropy=4;return t;
}
let grains;
function themeFor(T,i){
 if(themeCache.has(i))return themeCache.get(i);
 grains??={brushed:grain(T,'brushed'),leather:grain(T,'leather'),weave:grain(T,'weave')};
 // hazwayFacade keeps the full reflective material on the Balanced lighting tier instead of a flat substitute.
 const t=themes[i],std=o=>{const m=new T.MeshStandardMaterial({envMapIntensity:1.35,...o});m.userData.hazwayFacade=true;return m},surf=([kind,base,vein],o)=>{const map=stoneTexture(T,kind,base,vein);return std({map,bumpMap:map,bumpScale:kind==='marble'?.15:.7,...o})};
 const out={spec:t,kit:{stone:surf(t.floor,{metalness:.38,roughness:.09,envMapIntensity:1.7}),wall:surf(t.wall,{metalness:.14,roughness:.33}),wood:surf(t.wall,{metalness:.2,roughness:.24}),
  silver:std({color:t.metal,metalness:.96,roughness:.3,roughnessMap:grains.brushed,emissive:t.metal,emissiveIntensity:.1,envMapIntensity:2}),leather:std({color:t.leather,metalness:.08,roughness:.55,bumpMap:grains.leather,bumpScale:1.4}),
  carpet:std({color:t.rug,metalness:0,roughness:.97,bumpMap:grains.weave,bumpScale:2,envMapIntensity:.3}),graphite:std({color:t.ceiling,metalness:.45,roughness:.3}),warm:new T.MeshBasicMaterial({color:t.glow,toneMapped:false})},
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
 plant(-6.45,8.25);plant(6.45,8.25);
 const p=th.spec.piece;
 if(p==='chandelier'||p==='treasury'){
  for(const z of [-3.5,3.5]){add(k.cylinder,m,0,4.55,z,.035,.75,.035);[[1.55,4.2],[1.1,3.95],[.65,3.72]].forEach(([r,y])=>{hoop(0,y,z,r);for(let a=0;a<12;a++)add(k.sphere,glow,Math.cos(a*Math.PI/6)*r,y-.14,z+Math.sin(a*Math.PI/6)*r,.07,.13,.07)})}
 }
 if(p==='treasury'){
  for(let x=-5.4;x<6;x+=2.7)for(let z=-7.4;z<8;z+=3.7)box(g,2.3,.05,3.2,x,4.95,z,m);
 }
 if(p==='ticker'){for(const s of [-1,1]){box(g,.14,.5,16.5,s*6.98,4.2,0,k.graphite);for(let z=-7.8;z<8;z+=.62)box(g,.06,.14+.22*Math.abs(Math.sin(z*1.7)),.3,s*6.88,4.2,z,glow)}
  box(g,.9,.14,11,0,4.3,0,m);box(g,.7,.05,10.7,0,4.2,0,glow);sofa(-4.8,8,0)}
 if(p==='halo'){[2.6,1.9,1.2].forEach((r,n)=>{hoop(0,4.25-n*.28,-3,r,m,Math.PI/2+.12*n);hoop(0,4.2-n*.28,-3,r*.96,glow,Math.PI/2+.12*n)});sofa(0,8.1,0)}
 if(p==='greenwall'){for(const s of [-1,1])for(let z=-2.6;z<2.6;z+=.55)for(let y=.9;y<4.2;y+=.55)add(k.sphere,(Math.round(z*3+y*5)&1)?th.green:th.green2,s*7.05,y,z,.3,.4,.42);
  hoop(0,4.72,0,3);hoop(0,4.7,0,2.75,glow);plant(-6.45,-8);plant(6.45,-8)}
 if(p==='hex'){for(let x=-4.4;x<5;x+=2.2)for(let z=-6.6;z<7;z+=2.6){const o=hoop(x,4.72,z+(Math.round(x)&1?1.3:0),1.05,glow);o.geometry=k.hex}sofa(4.8,8,0)}
 if(p==='slats'){for(let z=-8.4;z<8.6;z+=.55)box(g,13.6,.24,.16,0,4.7,z,k.wood);plant(-6.45,1);plant(6.45,1)}
 if(p==='globe'){add(k.sphere,th.ocean,0,3.72,8.5,.82,.82,.82);for(const r of [[Math.PI/2,0],[0,0],[0,Math.PI/2],[Math.PI/3,.6]])hoop(0,3.72,8.5,.86,m,r[0],r[1]);hoop(0,3.72,8.5,1.3,glow,Math.PI/2-.3);add(k.cylinder,m,0,4.72,8.5,.03,.5,.03);
  for(const s of [-1,1])for(let z=-6;z<7;z+=4)box(g,.06,2.7,.12,s*7.05,2.5,z,glow);sofa(-4.8,8,0)}
 if(p==='academy'){for(const s of [-1,1])for(let y=.7;y<4;y+=.8){box(g,.5,.07,3.4,s*6.55,y,-7.2,k.wood);for(let n=0;n<11;n++)box(g,.32,.48+.12*((n*7)%3)/2,.2,s*6.55,y+.31,-8.6+n*.28,n%3?k.leather:m)}
  for(const z of [-4,0,4]){hoop(0,4.38,z,1.15);hoop(0,4.34,z,1.07,glow);add(k.cylinder,m,0,4.62,z,.025,.45,.025)}}
}
export function buildTrainingFloor(T,g,floor,h){const base=kitFor(T),id=8+floor;
 if(!themes[id])themes[id]={...themes[[8,1,2,5,4][floor]]};
 const th=themeFor(T,id),k={...base,...th.kit};
 h.box(g,14.3,.04,18.2,0,.195,0,k.stone);plan(T,g,8+floor,k,th,h);h.box(g,14.4,.05,18.5,0,4.76,0,k.graphite);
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
// Floor plans: a different room to walk into in every building. Keys 9-12 are Training floors 2-5.
const P=Math.PI,face=(x,z,cx,cz)=>[x,0,z,Math.atan2(x-cx,z-cz)];
export const layouts=[
 [[4.4,8,-1,-P/2],[7.6,8,-1,P/2]],
 [[-3.35,0,-5.4,-P/2],[3.35,0,-5.4,P/2],[-3.35,0,-1.9,-P/2],[3.35,0,-1.9,P/2],[-3.35,0,1.6,-P/2],[3.35,0,1.6,P/2]],
 [face(-4,-5.6,0,-3),face(4,-5.6,0,-3),face(-4,-.4,0,-3),face(4,-.4,0,-3)],
 [[-4.3,0,-5.3,P/2],[4.3,0,-5.3,-P/2],[-4.3,0,0,P/2]],
 [[-4.3,0,1.3,0],[4.3,0,1.3,0]],
 [[-4.4,0,-5,0],[0,0,-5,0],[4.4,0,-5,0]],
 [[-4.3,0,.6,P/2]],
 [[-4.4,0,1.5,P/2],[4.4,0,1.5,-P/2],[4.5,0,-5.5,-P/2]]
];
export const trainingLayouts=[
 [[-4.4,0,-5.4,0],[4.4,0,-5.4,0]],
 [[-4.3,0,-5,P/2],[4.3,0,-5,-P/2],[-4.3,0,.8,P/2],[4.3,0,.8,-P/2]],
 [[-4.4,0,2.2,0],[4.4,0,2.2,0]],
 [[-4.5,0,2.6,P/2],[4.5,0,2.6,-P/2]],
 [[-4.3,0,-5,P/2],[4.3,0,-5,-P/2],[-4.3,0,1.5,P/2]]
];
// Centrepieces you cannot walk through: [x, z, half width, half depth].
export const obstacles={
 1:[[0,-3.4,1.25,2.9]],2:[[0,-3,1.75,1.75]],3:[[0,-3.6,1.45,1.45],[4.6,.5,1.1,2.3]],4:[[0,-3.5,1.75,2.3]],5:[[0,-.9,1.05,1.05]],6:[[0,-3.8,1.75,1.35]],7:[[0,-4.3,2.15,1.2],[-3.9,-.9,.7,.7]],
 8:[[-3.5,-.5,1.45,2.9],[3.5,-.5,1.45,2.9]],9:[[0,-2.1,.9,.9]],10:[[0,-3.6,2.1,1.2]],11:[[0,-3.1,2.3,2.3]],12:[[0,-2.9,1.1,2.9]]
};
let shadowMat;
function shadow(T,g,x,y,z,w,d,rot=0){
 if(!shadowMat){const c=document.createElement('canvas');c.width=c.height=128;const q=c.getContext('2d');q.filter='blur(14px)';q.fillStyle='#000';q.fillRect(28,28,72,72);
  shadowMat=new T.MeshBasicMaterial({map:new T.CanvasTexture(c),transparent:true,opacity:.55,depthWrite:false,polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-2});
  shadowMat.userData.geo=new T.PlaneGeometry(1,1).rotateX(-Math.PI/2);interiorStatic.add(shadowMat.userData.geo)}
 const o=new T.Mesh(shadowMat.userData.geo,shadowMat);o.position.set(x,y,z);o.rotation.y=rot;o.scale.set(w*1.75,1,d*1.75);o.userData.dynamic=true;o.renderOrder=1;g.add(o);
}
function plan(T,g,id,k,th,h){
 const floorY=id<8?.158:.222;
 for(const [x,,z,rot] of (id<8?layouts[id]:trainingLayouts[id-8]))shadow(T,g,x,floorY,z,2.9,2.3,rot);
 for(const [x,z,hw,hd] of obstacles[id]||[])shadow(T,g,x,floorY,z,hw*1.8,hd*1.8);
 const {box,group}=h,m=k.silver,glow=th.glow,up=new T.MeshBasicMaterial({color:0x2fd08a,toneMapped:false}),down=new T.MeshBasicMaterial({color:0xff4d5e,toneMapped:false});
 const add=(geo,mat,x,y,z,sx,sy,sz,p=g)=>{const o=new T.Mesh(geo,mat);o.position.set(x,y,z);o.scale.set(sx,sy,sz);p.add(o);return o};
 const cyl=(r,ht,x,y,z,mat,p=g)=>add(k.cylinder,mat,x,y,z,r,ht,r,p),rd=(w,ht,d,x,y,z,mat,p=g)=>add(k.rounded,mat,x,y,z,w,ht,d,p),orb=(r,x,y,z,mat,p=g)=>add(k.sphere,mat,x,y,z,r,r,r,p);
 const hoop=(x,y,z,r,mat=m,rx=P/2)=>{const o=add(k.ring,mat,x,y,z,r,r,r);o.rotation.x=rx;return o};
 const seat=(x,z,rot)=>{const c=group(g,x,0,z);c.rotation.y=rot;rd(.66,.16,.66,0,.48,0,k.leather,c);rd(.66,.8,.16,0,.92,.32,k.leather,c);cyl(.07,.42,0,.22,0,m,c);cyl(.3,.06,0,.05,0,m,c)};
 const disc=(z,r)=>{cyl(r,.05,0,.21,z,k.carpet);hoop(0,.245,z,r);hoop(0,.245,z,r*.82,glow)};
 if(id===1){ // dealing floor: two facing banks around a pit of candlesticks
  rd(2.4,.55,5.7,0,.4,-3.4,k.stone);rd(2.55,.09,5.85,0,.7,-3.4,m);
  [[.55,1],[.85,1],[.7,0],[1.15,1],[1.45,1],[1.2,0],[1.75,1]].forEach(([ht,u],n)=>{const x=-.96+n*.32,y=.95+ht/2+n*.13;box(g,.22,ht,.22,x,y,-3.4,u?up:down);box(g,.05,ht+.45,.05,x,y,-3.4,u?up:down)});
  for(const x of [-1.45,1.45]){box(g,.07,.07,6.4,x,1.02,-3.4,m);for(let z=-6.4;z<0;z+=1.2)cyl(.04,.85,x,.6,z,m)}
 }
 if(id===2){ // signal room: four desks ringed round a radar dais
  disc(-3,5.4);cyl(1.65,.32,0,.36,-3,k.stone);cyl(1.3,.3,0,.64,-3,m);
  [1.45,1.1,.75].forEach((r,n)=>hoop(0,1.25+n*.55,-3,r,n%2?m:glow,P/2+.18*n));orb(.42,0,3.0,-3,glow);cyl(.05,2.3,0,1.9,-3,glow);
 }
 if(id===3){ // library: tree in the middle, books to the ceiling, long reading table
  cyl(1.35,.6,0,.45,-3.6,k.stone);hoop(0,.77,-3.6,1.35);cyl(.2,2.6,0,1.9,-3.6,k.wood);
  {let sd=7;const r=()=>((sd=(Math.imul(sd,1664525)+1013904223)>>>0)/4294967296),leaf=new T.IcosahedronGeometry(1,0);interiorStatic.add(leaf);
   for(let q=0;q<520;q++){const a=r()*P*2,u=r()*2-1,d=.55+Math.cbrt(r())*1.15,c=Math.sqrt(1-u*u),o=add(leaf,[th.green,th.green2,th.green,k.carpet][q%7?q%3:1],Math.cos(a)*c*d*1.25,3.45+u*d*.78,-3.6+Math.sin(a)*c*d*1.25,.2+r()*.14,.035,.11+r()*.07);o.rotation.set(r()*3,r()*3,r()*3)}
   for(let q=0;q<9;q++){const a=q*.7,b=add(k.cylinder,k.wood,Math.cos(a)*.5,2.9+q*.09,-3.6+Math.sin(a)*.5,.055,1.35,.055);b.rotation.set(Math.sin(a)*.85,0,-Math.cos(a)*.85)}}
  for(const s of [-1,1])for(let y=.55;y<4.3;y+=.62){box(g,.62,.07,15.6,s*6.78,y,-.4,k.wood);for(let n=0;n<34;n++)box(g,.4,.38+.06*(n%3),.26,s*6.78,y+.25,-7.9+n*.45,[k.leather,m,k.carpet][(n+(y*3|0))%3])}
  rd(1.5,.12,4.3,4.6,.9,.5,k.wood);for(const z of [-1,2]){rd(1.1,.8,.3,4.6,.45,z,m);orb(.2,4.6,1.35,z,glow)}
 }
 if(id===4){ // war room: a command table with exposure columns, blast ribs down the walls
  rd(3.1,.7,4.3,0,.5,-3.5,k.graphite);rd(3.3,.1,4.5,0,.9,-3.5,m);
  for(let a=0;a<3;a++)for(let b=0;b<5;b++){const ht=.3+((a*5+b*3)%7)*.19;box(g,.5,ht,.5,-.9+a*.9,.97+ht/2,-5.1+b*.8,(a+b)%3?glow:down)}
  for(const s of [-1,1])for(let z=-7.6;z<8;z+=2.6){const o=box(g,.55,5.3,.6,s*6.5,2.5,z,k.graphite);o.rotation.z=s*.2;box(g,.08,4.2,.12,s*6.15,2.5,z,glow)}
 }
 if(id===5){ // ops deck: three desks abreast, network core, glass server halls
  disc(-.9,2.4);cyl(.95,.4,0,.4,-.9,k.stone);orb(.72,0,3.55,-.9,glow);[1,1.25,1.5].forEach((r,n)=>hoop(0,3.55,-.9,r,m,n*1.05));cyl(.05,2.9,0,1.9,-.9,glow);
  for(const s of [-1,1])for(let z=-2.2;z<7.5;z+=1.15){rd(.85,3.5,.95,s*6.55,1.95,z,k.graphite);for(let y=.55;y<3.5;y+=.34)box(g,.06,.07,.6,s*6.08,y,z,(y*7+z|0)&1?up:glow);box(g,.07,3.9,.07,s*5.98,2.05,z+.56,m)}
 }
 if(id===6){ // the vault: round door in the wall, bullion on a plinth, columns
  rd(3.4,.6,2.5,0,.45,-3.8,k.wall);rd(3.6,.09,2.7,0,.78,-3.8,m);
  for(let y=0;y<6;y++)for(let n=0;n<6-y;n++)for(const z of [-.62,0,.62])rd(.48,.2,.55,(n-(5-y)/2)*.53,.94+y*.22,-3.8+z,m);
  for(const s of [-1,1]){const d=group(g,s*7.0,2.45,-3.6);d.rotation.y=-s*P/2;
   for(const [r,t,z,mat] of [[2.3,.28,0,m],[2.0,.42,.08,k.graphite],[1.55,.55,.14,m],[.5,.75,.22,k.graphite]]){const o=cyl(r,t,0,0,z,mat,d);o.rotation.x=P/2}
   for(let a=0;a<6;a++){const o=rd(.14,2.5,.14,0,0,.62,m,d);o.rotation.z=a*P/6}
   for(let a=0;a<12;a++)orb(.11,Math.cos(a*P/6)*1.8,Math.sin(a*P/6)*1.8,.34,glow,d);
   for(const z of [1.6,5.6]){cyl(.36,4.6,s*6.4,2.45,z,k.wall);cyl(.5,.34,s*6.4,.28,z,m);cyl(.5,.28,s*6.4,4.68,z,m)}}
 }
 if(id===7){ // broadcast studio: anchor desk on a round stage, cameras and a lighting rig
  cyl(3.2,.16,0,.25,-4.3,k.graphite);hoop(0,.35,-4.3,3.2,glow);
  for(let a=-3;a<=3;a++){const t=a*.24,o=rd(.62,.95,.5,Math.sin(t)*2.9,.82,-6.6+Math.cos(t)*2.9,k.wall);o.rotation.y=t;const u=rd(.66,.1,.66,Math.sin(t)*2.9,1.35,-6.6+Math.cos(t)*2.9,m);u.rotation.y=t;const v=box(g,.6,.09,.06,Math.sin(t)*3.17,.6,-6.6+Math.cos(t)*3.17,glow);v.rotation.y=t}
  for(const x of [-.8,.8])seat(x,-4.9,P);
  const c=group(g,-3.9,0,-.9);c.rotation.y=.75;cyl(.06,1.5,0,.95,0,m,c);cyl(.55,.08,0,.24,0,m,c);rd(.55,.5,.95,0,1.85,0,k.graphite,c);const l=cyl(.2,.4,0,1.85,-.65,m,c);l.rotation.x=P/2;orb(.07,0,2.2,0,down,c);
  for(const z of [-6.5,-2])box(g,11.5,.12,.12,0,4.45,z,m);for(const x of [-5.75,5.75])box(g,.12,.12,4.6,x,4.45,-4.25,m);
  for(const x of [-4.6,-2.3,0,2.3,4.6]){cyl(.19,.42,x,4.15,-2,k.graphite);orb(.16,x,3.92,-2,glow)}
 }
 if(id===8){ // briefing theatre: rows of seats facing the screen, lectern
  for(const s of [-1,1])for(let r=0;r<4;r++)for(let n=0;n<3;n++)seat(s*(2.55+n*.95),-2.6+r*1.4,0);
  rd(.9,1.2,.6,-1.7,.75,-7,k.wood);rd(1,.08,.7,-1.7,1.4,-7,m);
 }
 if(id===9){ // simulator: four lit pods round a gyroscope
  disc(-2.1,2.2);cyl(.8,.4,0,.4,-2.1,k.stone);[0,1.05,2.1].forEach(a=>hoop(0,2.3,-2.1,1.15,m,a));orb(.38,0,2.3,-2.1,glow);
  for(const [x,,z] of trainingLayouts[1]){const s=Math.sign(x);for(const d of [-1.65,1.65]){box(g,.12,3.3,.12,s*3,1.8,z+d,glow);box(g,3.3,.12,.12,s*4.6,3.45,z+d,glow)}box(g,.12,.12,3.3,s*3,3.45,z,glow)}
 }
 if(id===10){ // performance hall: a winners' podium under spotlights
  [[0,1.35],[-1.35,.95],[1.35,.65]].forEach(([x,ht])=>{rd(1.3,ht,1.9,x,.2+ht/2,-3.6,k.stone);rd(1.4,.09,2,x,.24+ht,-3.6,m)});
  cyl(.3,.12,0,1.7,-3.6,m);cyl(.07,.6,0,2.05,-3.6,m);orb(.42,0,2.65,-3.6,m);for(const s of [-1,1])for(const z of [-6.5,-1]){cyl(.22,.5,s*5.8,4.3,z,k.graphite);orb(.2,s*5.8,4.0,z,glow)}
 }
 if(id===11){ // review room: everyone round one table
  disc(-3.1,3.1);cyl(1.55,.14,0,.95,-3.1,k.wood);hoop(0,1.03,-3.1,1.55);cyl(.5,.8,0,.5,-3.1,m);
  for(let a=0;a<8;a++){const t=a*P/4;seat(Math.sin(t)*2.15,-3.1+Math.cos(t)*2.15,t)}
 }
 if(id===12){ // strategy lab: one long bench with a model market rising out of it
  rd(1.8,.85,5.6,0,.55,-2.9,k.graphite);rd(2,.1,5.8,0,1.02,-2.9,m);
  for(let n=0;n<14;n++){const ht=.3+Math.abs(Math.sin(n*.9))*.85+n*.035;box(g,.2,ht,.2,-.78+n*.12,1.1+ht/2,-.4-n*.38,n%4===2?down:up)}
  for(const s of [-1,1])box(g,.06,.06,5.6,s*.95,.2,-2.9,glow);
 }
}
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
 round(g,14.55,.085,18.45,0,.105,0,k.stone);
 for(const side of [-1,1]){
  for(const z of [-7.2,-4.4,-1.6,1.2,4,6.8]){round(g,.18,4.7,2.6,side*7.27,2.55,z,k.wall);line(g,.05,4.0,.045,side*7.13,2.55,z-1.34,i===7?ac:k.white)}
  round(g,.26,.24,18.2,side*7.05,.24,0,k.graphite);line(g,.045,.09,18,side*6.90,.35,0);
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
 plan(T,g,i,k,th,{box,group});
}
