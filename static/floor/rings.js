/* Orbital desk. Keys refer to the same agents as the terminal view. */
const lanes = [
  ["listener","analyst","risk","regime","head","notifier","manager"],
  ["news","macro","etf","tide","crowd","atlas","structure","liquidity","smc","copy"],
  ["researcher","optimizer","vault","archive","coach","health","doctor"]
];
const tones = ['#ffd584','#65d9ff','#abbcff'];
const TAU = Math.PI * 2;
const icons = {
  listener:'M12 12L19 5 M12 2a10 10 0 1 0 10 10 M12 7a5 5 0 1 0 5 5',
  analyst:'M2 19a11 11 0 0 1 20 0 M12 18l5 -6 M11 18h2',
  risk:'M12 2L21 5V11Q20 18 12 22Q4 18 3 11V5Z M8 11l3 3 5 -5',
  regime:'M3 20V10 M9 20V4 M15 20V13 M21 20V7',
  head:'M2 6l5 5 5 -8 5 8 5 -5 -3 12H5Z M6 22h12',
  notifier:'M2 10L22 3L16 21L10 14L17 8L8 13Z',
  manager:'M4 4h16v17H4z M8 3h8v4H8z M8 13l3 3 5 -5',
  news:'M3 4h15v16H5Q3 20 3 18Z M18 20Q22 20 22 17V7 M7 8h7 M7 12h7 M7 16h4',
  macro:'M2 7h19l-4 -4 M22 17H3l4 4',
  etf:'M2 8L12 2L22 8H2 M5 11v6 M12 11v6 M19 11v6 M2 21h20',
  tide:'M2 7Q7 2 12 7T22 7 M2 13Q7 8 12 13T22 13 M2 19Q7 14 12 19T22 19',
  crowd:'M5 20a7 6 0 0 1 14 0 M8 7a4 4 0 1 0 8 0a4 4 0 1 0 -8 0 M1 16l2 -3 M23 16l-2 -3',
  atlas:'M2 5L9 2L16 6L22 3V19L16 22L9 18L2 21Z M9 2v16 M16 6v16',
  structure:'M2 19L9 9L13 14L22 3 M15 3h7v7',
  liquidity:'M12 2Q-3 18 12 22Q27 18 12 2Z',
  smc:'M2 11h20v10H2Z M7 11V3h10v8 M12 11v10',
  copy:'M8 8h13v13H8Z M4 16H2V3h13v2',
  researcher:'M8 3h8 M10 3v7L3 21h18L14 10V3 M8 15h8',
  optimizer:'M3 6h5 M12 6h9 M3 12h11 M18 12h3 M3 18h3 M10 18h11 M10 4v4 M16 10v4 M8 16v4',
  vault:'M3 3h18v18H3Z M7 12a5 5 0 1 0 10 0a5 5 0 1 0 -10 0 M12 10v4 M10 12h4',
  archive:'M2 3h20v5H2Z M4 8v13h16V8 M9 12h6',
  coach:'M3 5h18v16H3Z M7 2v6 M17 2v6 M3 11h18 M7 16h3',
  health:'M1 13h6L10 4L14 21L18 10L20 13H23',
  doctor:'M9 2h6v7h7v6h-7v7H9v-7H2V9h7Z'
};

function canvas(w,h) {
  const c=document.createElement('canvas');
  c.width=w; c.height=h;
  return c.getContext('2d');
}

export function buildRings(T,scene,keys) {
  const targets=[], nodes=new Map(), bands=[], flares=[];
  const orbital = new T.Group();
  scene.add(orbital);
  const motion = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function texture(ctx){
    const tex = new T.CanvasTexture(ctx.canvas);
    tex.colorSpace=T.SRGBColorSpace;
    return tex;
  }
  function place(parent,obj,x=0,y=0,z=0){
    parent.add(obj); obj.position.set(x,y,z); return obj;
  }
  function metal(parent,geo,material,y=0){
    return place(parent,new T.Mesh(geo,material),0,y,0);
  }
  function sprite(map,parent,w,h,y,additive=false){
    const obj=place(parent,new T.Sprite(new T.SpriteMaterial({
      map,depthWrite:false,blending:additive?T.AdditiveBlending:T.NormalBlending
    })),0,y,0);
    obj.scale.set(w,h,1);
    return obj;
  }
  function torus(parent,r,d,y,material){
    const ring=metal(parent,new T.TorusGeometry(r,d,8,r<1?32:160),material,y);
    ring.rotation.x=-Math.PI/2;
    return ring;
  }
  function radial(c,x,y,r,stops){
    const grad=c.createRadialGradient(x,y,0,x,y,r);
    for (const [k,v] of stops) grad.addColorStop(k,v);
    c.fillStyle=grad;c.fillRect(x-r,y-r,2*r,2*r);
  }
  const bg=canvas(2048,1024);
  bg.fillStyle='#02050e';bg.fillRect(0,0,2048,1024);
  radial(bg,1060,440,1060,[[0,'#132847'],[.55,'#08162f'],[1,'#03061100']]);
  let seed=193;
  const rand=()=>((seed=seed*16807%2147483647)/2147483647);
  for(let i=0;i<4500;i++){
    const x=rand()*2048,y=rand()*1024,k=rand()**6;
    bg.fillStyle='rgba(170,206,255,'+(.12+k*.68)+')';
    bg.fillRect(x,y,.8+k,.8+k);
    if(k>.95)radial(bg,x,y,6,[[0,'#cbdeff99'],[1,'#558bff00']]);
  }
  scene.background=texture(bg);
  scene.add(new T.HemisphereLight(0xbcdfff,0x304e86,1.85));
  const glow=canvas(128,128);
  radial(glow,64,64,64,[[0,'#ffffff'],[.2,'#ffffff90'],[.5,'#ffffff26'],[1,'#ffffff00']]);
  const halo=texture(glow);

  // A brass globe with luminous meridians and a stylised dot-matrix map.
  const atlas=canvas(1024,512);
  atlas.fillStyle='#352519';atlas.fillRect(0,0,1024,512);
  for (let i=0;i<1024;i+=32){
    atlas.fillStyle=i%128?'#745130':'#ae7d42';
    atlas.fillRect(i,0,1,512);atlas.fillRect(0,i,1024,1);
  }
  const continents=new Path2D('M26 100L72 66 160 70 240 51 310 85 328 125 280 150 260 180 230 194 209 210 246 229 213 231 183 207 175 184 138 155 130 111 84 90Z M290 44L370 29 430 47 362 99 325 76Z M242 226L280 218 358 268 318 325 292 384 302 415 278 400 262 340 214 277Z M468 159L512 140 550 164 577 185 616 234 649 230 614 273 604 309 553 365 530 354 516 286 488 237 447 230 428 197Z M456 156L473 117 505 106 518 64 571 52 612 69 730 52 810 33 988 75 931 98 838 136 862 155 818 192 767 202 800 240 746 204 714 175 672 233 648 189 581 150 539 143 533 119Z M827 318L904 271 949 331 929 374 881 350 827 363Z M766 238L814 232 888 249 902 270 875 265 839 253 794 257Z');
  for(let y=0;y<512;y+=6)for(let x=0;x<1024;x+=6){
    if(!atlas.isPointInPath(continents,x,y))continue;
    atlas.fillStyle=rand()<.5?'#e7ac57':'#ffda82';
    atlas.fillRect(x,y,4,4);
  }
  const globe=metal(orbital,new T.SphereGeometry(1.53,64,48),new T.MeshBasicMaterial({map:texture(atlas)}),.24);
  const shine=metal(globe,new T.SphereGeometry(1.537,64,48),new T.ShaderMaterial({
    transparent:true,depthWrite:false,
    vertexShader:'varying vec3 n; varying vec3 v; void main(){vec4 p=modelViewMatrix*vec4(position,1.); n=normalMatrix*normal; v=-p.xyz;gl_Position=projectionMatrix*p;}',
    fragmentShader:`varying vec3 n; varying vec3 v;
      void main(){
        float light=pow(1.-max(dot(normalize(n),normalize(v)),0.),2.);
        gl_FragColor=vec4(mix(vec3(.002,.009,.02),vec3(1.,.56,.14),light),.7+light*.3);
        #include <colorspace_fragment>
      }`
  }));
  shine.renderOrder=1;
  const aura=sprite(halo,orbital,7,7,.25,true);
  aura.material.color.set('#fda441');
  const gold=new T.MeshBasicMaterial({color:0xffdb92});
  const arm=place(orbital,new T.Group(),0,.2);
  torus(arm,1.72,.016,0,gold).rotation.x=-1.2;
  torus(arm,1.93,.009,0,gold).rotation.y=.38;
  const readout=canvas(512,288);
  const core=sprite(texture(readout),orbital,3.36,1.89,.25);
  core.material.depthTest=false;core.renderOrder=4;
  let lastCenter='';
  function center(data){
    const {market,bias,price,sim}=data;
    const id=[market,bias,price,sim].join('|');
    if(lastCenter===id)return;
    lastCenter=id;
    const c=readout;
    c.clearRect(0,0,512,288);
    c.textAlign='center';c.shadowColor='#000';c.shadowBlur=18;
    c.fillStyle='#ffe1a6'; c.font='bold 41px monospace';
    c.fillText(sim?'SIM • XAUUSD':'XAUUSD',256,82,410);
    c.font='bold 85px Arial, sans-serif';c.fillStyle='#fff';
    c.fillText(price||'—',256,172,472);
    c.font='bold 42px monospace';
    c.fillStyle=bias==='BULLISH'?'#61ffcd':bias==='BEARISH'?'#ff8394':'#ffdc8e';
    c.fillText(bias||'NEUTRAL',256,230,390);
    core.material.map.needsUpdate=true;
  }

  // One unwrapped, graduated dial per orbit. Opposing edge rails catch the light.
  function dial(radius,index){
    const tone=tones[index], ink=canvas(4096,128);
    const grad=ink.createLinearGradient(0,0,0,128);
    for(const [at,col] of [[0,tone+'00'],[.4,tone+'14'],[.5,tone+'50'],[.6,tone+'14'],[1,tone+'00']])grad.addColorStop(at,col);
    ink.fillStyle=grad;ink.fillRect(0,0,4096,128);
    ink.fillStyle=tone;
    ink.fillRect(0,62,4096,4);
    const divisions=[120,180,240][index];
    for(let i=0;i<divisions;i++){
      const h=i%10?(i%5?7:13):23;
      ink.fillRect(i*4096/divisions,50-h,2,h);
    }
    for(let i=0;i<12;i++)ink.fillRect(i*4096/12,90,156,2);
    // Segmented perimeter markers, with a soft falloff behind each bright edge.
    for(let i=0;i<4;i++){
      const x=i*1024;
      const edge=ink.createLinearGradient(x,0,x+462,0);
      edge.addColorStop(0,tone+'00');
      edge.addColorStop(1,tone);
      ink.fillStyle=edge;
      ink.fillRect(x,58,462,12);
    }
    const g=new T.RingGeometry(radius-.51,radius+.51,256,1);
    const uv=g.attributes.uv;
    for(let i=0;i<uv.count;i++)uv.setXY(i,(i%257)/256,i<257?1:0);
    const band=metal(orbital,g,new T.MeshBasicMaterial({map:texture(ink),transparent:true,depthWrite:false,side:T.DoubleSide,blending:T.AdditiveBlending}));
    band.rotation.x=-Math.PI/2;
    bands.push(band);
    const edge=new T.MeshBasicMaterial({color:tone,transparent:true,opacity:.35});
    torus(orbital,radius-.14,.012,-.13,edge);
    torus(orbital,radius+.14,.012,-.13,edge);
    const led=new T.MeshBasicMaterial({color:tone});
    if(index===0)for(let i=0;i<6;i++){
      const a=(i+.5)*TAU/7;
      const arrow=place(orbital,new T.Mesh(new T.ConeGeometry(.096,.19,5),led),radius*Math.sin(a),.02,-radius*Math.cos(a));
      arrow.rotation.order='YXZ';arrow.rotation.y=-a;arrow.rotation.z=-Math.PI/2;
    }
  }

  const puck=new T.CylinderGeometry(.44,.52,.18,32);
  const footing=new T.MeshStandardMaterial({color:0x203450,metalness:.65,roughness:.38});
  const layout=lanes.map(group=>group.filter(k=>keys.includes(k)));
  for(const k of keys)if(!lanes.some(group=>group.includes(k)))layout[2].push(k);
  layout.forEach((group,ri)=>{
    const radius=[3.82,6.04,8.25][ri];
    dial(radius,ri);
    group.forEach((key,i)=>{
      const angle=TAU*i/group.length+[0,.31,.45][ri];
      const p=place(orbital,new T.Group(),Math.sin(angle)*radius,.04,-Math.cos(angle)*radius);
      metal(p,puck,footing);
      const led=new T.MeshBasicMaterial({color:tones[ri]});
      torus(p,.46,.028,.09,led);
      const haze=sprite(halo,p,2.25,2.25,.43,true);
      haze.material.opacity=.38;
      const ctx=canvas(512,256);
      const badge=sprite(texture(ctx),p,3.05,1.525,.46);
      badge.userData.key=key;badge.renderOrder=6;
      badge.material.depthTest=false;
      // Keep transparent margins out of the hit area.
      const cast=badge.raycast;
      badge.raycast=function(ray,hits){
        const n=hits.length;cast.call(this,ray,hits);
        if(n===hits.length)return;
        const {x,y}=hits[n].uv;
        if(y>.34 ? Math.hypot((x-.5)*2,y-.66)>.38 : Math.abs(x-.5)>this.userData.span)hits.pop();
      };
      targets.push(badge);
      nodes.set(key,{p,badge,led,ctx,haze,key,ri,i});
    });
  });

  let compact=false;
  function paint(node,agent){
    const {ctx:c,key,ri,i,badge,haze,led}=node;
    const {name,color='#94a3b8',status='WAITING'}=agent;
    node.agent=agent;
    const age=(Date.now()-Date.parse(agent.last))/60000;
    const fraction=status==='DONE' && Number.isFinite(age)
      ? Math.max(.12,Math.min(1,1-Math.floor(age)/30)) : 1;
    const id=[name,color,status,compact,fraction].join('|');
    if(node.label===id)return;
    node.label=id;
    led.color.set(color);haze.material.color.set(color);
    node.active=/WORKING|PROBLEM|running|failed/i.test(status);
    c.clearRect(0,0,512,256);
    c.save();
    c.translate(256,87);
    radial(c,-21,-30,124,[[0,'#345171'],[.4,'#0d2037'],[.72,'#050c19'],[1,'#010515']]);
    c.globalCompositeOperation='destination-in';
    c.beginPath();c.arc(0,0,74,0,TAU);c.fill();
    c.globalCompositeOperation='source-over';
    c.strokeStyle=tones[ri];c.lineWidth=3;c.stroke();
    c.beginPath();c.arc(0,0,82,-TAU/4,(fraction-.25)*TAU);
    c.strokeStyle=color;c.lineWidth=6;
    if(/PAUSED|OFF/i.test(status))c.setLineDash([24,12]);
    c.stroke();c.setLineDash([]);
    c.strokeStyle='#edf7ff';c.lineWidth=1.85;c.lineJoin=c.lineCap='round';
    c.scale(3.95,3.95);c.translate(-12,-12);
    c.stroke(new Path2D(icons[key]||icons.listener));
    c.restore();
    c.font=compact?'bold 68px monospace':'bold 55px Arial, sans-serif';c.textAlign='center';
    const text=compact && agent.code ? agent.code : name||key.toUpperCase();
    const txt=(ri===0?String(i+1)+'  ':'')+text;
    const width=Math.min(510,c.measureText(txt).width+44);
    badge.userData.span=width/1024;
    c.fillStyle='#020814ee';
    c.beginPath();c.roundRect(256-width/2,176,width,76,14);c.fill();
    c.fillStyle='#f4f8ff';c.fillText(txt,256,compact?239:234,465);
    badge.material.map.needsUpdate=true;
  }

  function focus(key){
    const node=nodes.get(key);
    return node ? node.badge.getWorldPosition(new T.Vector3()) : new T.Vector3();
  }
  function report(node){
    const {ri,i,p}=node;
    const destination=ri===0?lanes[0][i+1]:ri===1?'regime':'listener';
    const target=nodes.get(destination)?.p;
    if(!target||!motion)return;
    const a=p.position,b=target.position;
    const mid=a.clone().lerp(b,.5);mid.y=1.35;
    const arc=new T.QuadraticBezierCurve3(a,mid,b);
    const spark=sprite(halo,orbital,.64,.64,0,true);
    spark.material.color.set(tones[ri]);
    flares.push({arc,spark,age:0});
  }
  function update(data){
    center(data);
    for(const node of nodes.values()){
      const agent=data.agents?.[node.key]||{};
      paint(node,agent);
      if(node.last && agent.last && node.last!==agent.last)report(node);
      node.last=agent.last||null;
    }
  }
  let time=0;
  function animate(seconds,camera){
    scene.background.repeat.x=Math.min(1,camera.aspect/2);
    scene.background.offset.x=(1-scene.background.repeat.x)/2;
    // Small screens use the same abbreviations as Terminals until zoomed in.
    const visibleHeight=2*camera.position.length()*Math.tan(camera.fov*Math.PI/360)/camera.zoom;
    const abbreviated=camera.aspect<1.13 && visibleHeight>15;
    if(compact!==abbreviated){
      compact=abbreviated;
      for(const node of nodes.values())paint(node,node.agent);
    }
    if(!motion)return;
    const dt=Math.max(0,seconds-time);
    time=seconds;
    globe.rotation.y=seconds*.095+.75;
    arm.rotation.y=seconds*.29;
    bands[1].rotation.z=-seconds*.018;
    bands[2].rotation.z=seconds*.012;
    for(const n of nodes.values()){
      n.haze.material.opacity=n.active ? .76+.22*Math.sin(seconds*4) : .35;
    }
    for(let i=flares.length-1;i>=0;i--){
      const event=flares[i];
      event.age+=dt*.7;
      if(event.age>=1){
        orbital.remove(event.spark);event.spark.material.dispose();
        flares.splice(i,1);
      }else event.arc.getPoint(event.age,event.spark.position);
    }
  }
  update({});
  return {targets,update,animate,focus};
}
