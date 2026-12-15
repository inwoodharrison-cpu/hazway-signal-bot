// V8.1 interior kit: reusable beveled meshes, authored department layouts and real-data screen placements.
export const interiorStatic=new Set();
let kitCache;
function kitFor(T){if(kitCache)return kitCache;
 const shape=new T.Shape();shape.moveTo(-.42,-.42);shape.lineTo(.42,-.42);shape.lineTo(.42,.42);shape.lineTo(-.42,.42);shape.closePath();
 const rounded=new T.ExtrudeGeometry(shape,{depth:.84,bevelEnabled:true,bevelThickness:.08,bevelSize:.08,bevelSegments:3,steps:1});rounded.translate(0,0,-.42);
 const cylinder=new T.CylinderGeometry(1,1,1,32),sphere=new T.SphereGeometry(1,18,12),ring=new T.TorusGeometry(1,.035,8,48);
 for(const g of [rounded,cylinder,sphere,ring])interiorStatic.add(g);
 const mat=(color,metalness,roughness)=>new T.MeshStandardMaterial({color,metalness,roughness});
 return kitCache={rounded,cylinder,sphere,ring,graphite:mat(0x253144,.55,.35),silver:mat(0x869bb3,.76,.26),leather:mat(0x202c3d,.05,.82),wall:mat(0x35475c,.25,.52),glass:mat(0x25485f,.7,.22),carpet:mat(0x17283c,0,.96),stone:mat(0x617184,.28,.45),wood:mat(0x4c3d32,.12,.5),white:new T.MeshBasicMaterial({color:0xe3edf4,toneMapped:false}),warm:new T.MeshBasicMaterial({color:0xffd7a2,toneMapped:false}),black:new T.MeshStandardMaterial({color:0x090f1a,metalness:.3,roughness:.55})}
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
 const k=kitFor(T),ac=accents[i];const add=(p,geo,mat,x,y,z,sx,sy,sz)=>{const o=new T.Mesh(geo,mat);o.position.set(x,y,z);o.scale.set(sx,sy,sz);p.add(o);return o};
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
  return;
 }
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
 const finishColors=[0x293743,0x183c55,0x26364b,0x304338,0x48323a,0x283d49,0x58462e,0x344359];
 const finish=new T.MeshStandardMaterial({color:finishColors[i]||0x26364b,metalness:.42,roughness:.48});
 const roomLight=new T.MeshBasicMaterial({color:i===6?0xffd597:i===3?0xc5ffe5:i===4?0xffb0a0:0xc1e9ff,toneMapped:false});
 for(const side of [-1,1]){
  for(const z of [-7.1,-1.1,4.9]){
   round(g,.12,2.2,2.1,side*7.08,2.65,z,finish);
   line(g,.055,1.9,.06,side*6.99,2.65,z-1,roomLight);
  }
  line(g,.08,.06,13.2,side*4.6,4.64,0,roomLight);
 }
 // Floating trim across the video-wall surround; never overlay live monitor surfaces.
 round(g,10.8,.16,.19,0,4.63,-8.95,finish);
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
