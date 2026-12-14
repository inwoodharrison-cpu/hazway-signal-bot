// Visual-only controller: market status and real agent state have priority over ambient motion.
// Backend status is not always a health status: a VETO or a news blackout is a successful safety decision.
export function agentTask(snapshot,key){
 const a=snapshot?.agents?.[key],status=a?.status||'unknown',note=String(a?.note||''),clock=Date.parse(snapshot?.server_time),last=Date.parse(a?.last||a?.at);
 const age=Number.isFinite(clock)&&Number.isFinite(last)?Math.max(0,(clock-last)/1000):null;
 const safety=status==='failed'&&(/\bveto\b|\bblocked\b|\bblackout\b|\bSKIP\b|\bno green light\b/i.test(note)||(key==='news'&&snapshot?.news?.blackout===true)||(key==='head'&&snapshot?.councils?.[0]?.verdict==='SKIP'&&/council|verdict|skip/i.test(note)));
 const health=status==='off'?'offline':status==='paused'?'paused':safety?'decision':status==='failed'||status==='error'?'attention':status==='unknown'?'unknown':'reported';
 const roles={head:'Council coordination',coach:'Performance review',listener:'Setup scanning',structure:'Market structure',liquidity:'Liquidity analysis',smc:'Order blocks and imbalances',atlas:'Key levels and trend',manager:'Position management',analyst:'Signal scoring',copy:'External call checks',crowd:'Positioning analysis',tide:'Market sentiment',researcher:'Strategy backtesting',optimizer:'Parameter optimisation',vault:'Out-of-sample validation',risk:'Risk checks',regime:'Market regime',health:'Service monitoring',doctor:'Recovery and repair',notifier:'Notification delivery',archive:'Trade review',news:'News monitoring',macro:'Macro analysis',etf:'ETF flow analysis'};
 const task=status==='running'?'Working':status==='ok'?'Reported result':status==='idle'?'Waiting':safety?'Risk decision':health==='attention'?'Needs attention':health==='offline'?'Offline':health==='paused'?'Paused':'Unreported';
 return {status,note,age,health,task,role:roles[key]||'Agent',source:snapshot?.training?'Paper training workflow projection':snapshot?.replay?'Historical replay':'Backend snapshot'};
}
export function agentBehavior(snapshot,key,preview=false){
 const task=agentTask(snapshot,key),open=snapshot?.market?.open===true,closed=snapshot?.market?.open===false;
 if(snapshot?.training)return {...task,desk:true,work:task.status==='running',mode:task.status==='running'?'Paper workflow active':task.status==='ok'?'Training evidence recorded':'Awaiting paper work'};
 const background=['researcher','optimizer','vault','coach','health','doctor','archive','news','macro','etf','tide'].includes(key);
 if(preview)return {desk:false,work:false,mode:'Motion test',...task};
 if(['offline','attention','paused','unknown'].includes(task.health))return {...task,desk:true,work:false,mode:task.task};
 if(task.health==='decision')return {...task,desk:true,work:false,mode:'Risk decision recorded'};
 if(task.status==='running')return {...task,desk:true,work:true,mode:'Reported working'};
 if(open)return {...task,desk:true,work:task.status==='ok',mode:task.status==='ok'?'Monitoring · last result recorded':'At desk · waiting'};
 if(closed&&background)return {...task,desk:true,work:false,mode:task.status==='ok'?'Off-session · last result recorded':'Off-session · waiting'};
 return {...task,desk:!closed,work:false,mode:closed?'Market closed · ambient':'Awaiting market status'};
}
// Only a newly received, recent recorded event may trigger a visual reporting walk.
// A report pose is a visualization, not an assertion that a software agent physically moved.
// Cache the most recent actual sender/recipient event once per snapshot, not per animated frame.
let eventCacheSnapshot=null,eventCache=new Map();
export function reportEvent(snapshot,key){
 const clock=Date.parse(snapshot?.server_time);if(!Number.isFinite(clock))return null;
 if(eventCacheSnapshot!==snapshot){
  eventCacheSnapshot=snapshot;eventCache=new Map();
  const records=[...(snapshot?.chat||[]),...(snapshot?.events||[]),...(snapshot?.transfers||[])].filter(e=>typeof e.note==='string'&&Number.isFinite(Date.parse(e.t))).sort((a,b)=>Date.parse(b.t)-Date.parse(a.t));
  for(const e of records){const age=(clock-Date.parse(e.t))/1000;if(age< -5||age>90)continue;
   for(const role of [e.agent,e.recipient]){if(!role||eventCache.has(role))continue;
    const receiver=role!==e.agent,note=receiver?'Evidence received from '+e.agent+': '+e.note:e.note;
    eventCache.set(role,{id:[role,e.id||e.t,e.note].join('|'),note,t:e.t,report:!receiver&&/setup|confirmed|\\bveto\\b|\\bsweep\\b|\\bbreak\\b|\\bTP[12]\\b|closed call|stop|decision|council|entry|position/i.test(e.note),receiver});
   }
  }
 }
 return eventCache.get(key)||null;
}
// Bounded local lanes: Trading Tower desks are 2.72 wide, 1.32 deep, 5 units apart.
// Each actor's lane is at +/-2.10 from its own desk. No path crosses a desk, chair or adjacent row.
// Decorative patrols are visual only; real events drive separate work/decision gestures.
export function tradingPatrol(seconds,phase,side){
 const zNear=.78,zFar=-1.43,deskYaw=side>0?-Math.PI/2:Math.PI/2;
 const cycle=18,t=((seconds+phase)%cycle+cycle)%cycle;
 const smooth=u=>{u=Math.max(0,Math.min(1,u));return u*u*(3-2*u)};
 const turn=(a,b,u)=>a+Math.atan2(Math.sin(b-a),Math.cos(b-a))*smooth(u);
 const pose=(z,yaw,walk=0)=>({x:side*2.10,z,yaw,walk});
 if(t<3)return pose(zNear,deskYaw);
 if(t<3.55)return pose(zNear,turn(deskYaw,Math.PI,(t-3)/.55));
 if(t<6.35){const u=(t-3.55)/2.8;return pose(zNear+(zFar-zNear)*u,Math.PI,Math.min(1,u*8,(1-u)*8))}
 if(t<6.9)return pose(zFar,turn(Math.PI,deskYaw,(t-6.35)/.55));
 if(t<11)return pose(zFar,deskYaw);
 if(t<11.55)return pose(zFar,turn(deskYaw,0,(t-11)/.55));
 if(t<14.35){const u=(t-11.55)/2.8;return pose(zFar+(zNear-zFar)*u,0,Math.min(1,u*8,(1-u)*8))}
 if(t<14.9)return pose(zNear,turn(0,deskYaw,(t-14.35)/.55));
 return pose(zNear,deskYaw);
}
// Hazway V9: local character pack loader, real agent identity and event-driven animation.
export function createAgentViewer({T,stations,getRoom,getLive,onDirty,label,councilSeats=[],getCouncil=()=>null,getQuality=()=>0}){
 const models={head:'head',coach:'council-strategist',listener:'scanner',structure:'breakout',liquidity:'volatility',smc:'setup',atlas:'session',manager:'trade-manager',analyst:'quant',copy:'copy',crowd:'crowd',tide:'tide',researcher:'mean-reversion',optimizer:'momentum',vault:'vault',risk:'risk-guard',regime:'regime',health:'compliance',doctor:'reversal',notifier:'listener',archive:'execution',news:'herald',macro:'macro',etf:'etf-flow'};
 const expected=new Set(Object.values(models));const shadowCanvas=document.createElement('canvas');shadowCanvas.width=shadowCanvas.height=64;const shadowCtx=shadowCanvas.getContext('2d'),shadowGradient=shadowCtx.createRadialGradient(32,32,3,32,32,32);shadowGradient.addColorStop(0,'rgba(0,0,0,.46)');shadowGradient.addColorStop(1,'rgba(0,0,0,0)');shadowCtx.fillStyle=shadowGradient;shadowCtx.fillRect(0,0,64,64);const shadowMap=new T.CanvasTexture(shadowCanvas),shadowGeo=new T.PlaneGeometry(1.3,.96),shadowMat=new T.MeshBasicMaterial({map:shadowMap,transparent:true,depthWrite:false,toneMapped:false,polygonOffset:true,polygonOffsetFactor:-1});let councilKey='',councilEpoch=0;let data=null,loader=null,generation=0,loading=false,lastRoom=-2,lastTick=0;const active=new Map(),jobs=new Map(),failures=new Set();let startup,visibleSeconds=0,preview=false,deskTest=false,lastReport=0;const animationErrors=new Map();const roomPhases=new Map();let behaviorSource=null,behaviorClock=null;
 // Never display legacy robots in V9, even before assets are available.
 for(const s of stations)s.fallback.visible=false;
 const input=document.createElement('input');input.type='file';input.accept='.zip,application/zip';input.hidden=true;document.body.append(input);
 const button=document.createElement('button');button.textContent='Publish character pack';button.style.cssText='position:fixed;left:20px;top:122px;z-index:23;border-color:#c4a15b;color:#ffdc9a';document.body.append(button);
 const info=document.createElement('div');info.style.cssText='position:fixed;left:20px;top:163px;max-width:min(360px,90vw);padding:7px 9px;background:#0a192de8;color:#c0daeb;font:11px system-ui;z-index:22;border-radius:5px';info.textContent='Import the fixed 24-agent ZIP';document.body.append(info);
 button.onclick=()=>input.click();
 const say=t=>{info.textContent=t};
 const previewButton=document.createElement('button');previewButton.textContent='Motion test';previewButton.style.cssText='position:fixed;left:20px;top:206px;z-index:23';previewButton.hidden=true;document.body.append(previewButton);previewButton.onclick=()=>{preview=!preview;deskTest=false;deskButton.textContent='Test desk work';previewButton.textContent=preview?'Motion test: ON':'Motion test';if(preview)visibleSeconds=3.7;liveButton.hidden=!preview;onDirty()};
 const deskButton=document.createElement('button');deskButton.textContent='Test desk work';deskButton.style.cssText='position:fixed;left:20px;top:244px;z-index:23';deskButton.hidden=true;document.body.append(deskButton);
 const liveButton=document.createElement('button');liveButton.textContent='Return to live behavior';liveButton.style.cssText='position:fixed;left:20px;top:282px;z-index:23';liveButton.hidden=true;document.body.append(liveButton);
 deskButton.onclick=()=>{deskTest=true;preview=false;previewButton.textContent='Motion test';deskButton.textContent='Desk test: ON';liveButton.hidden=false;onDirty()};
 liveButton.onclick=()=>{deskTest=preview=false;deskButton.textContent='Test desk work';previewButton.textContent='Motion test';liveButton.hidden=true;onDirty()};
 function db(){return new Promise((resolve,reject)=>{const r=indexedDB.open('hazway-v9-characters',1);r.onupgradeneeded=()=>r.result.createObjectStore('packs');r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);r.onblocked=()=>reject(Error('Character cache blocked'))})}
 async function cache(mode,value){const d=await db();try{return await new Promise((resolve,reject)=>{const tr=d.transaction('packs',mode),store=tr.objectStore('packs'),r=mode==='readwrite'?store.put(value,'v9'):store.get('v9');tr.oncomplete=()=>resolve(r.result);tr.onerror=()=>reject(tr.error);tr.onabort=()=>reject(tr.error)})}finally{d.close()}}
 async function parsePack(bytes){if(bytes.byteLength>15*1024*1024)throw Error('ZIP exceeds 15 MB');const {unzipSync}=await import('https://cdn.jsdelivr.net/npm/fflate@0.8.2/esm/browser.js');const entries=unzipSync(new Uint8Array(bytes),{filter:f=>/^agents\/[a-z-]+\.glb$/.test(f.name)&&expected.has(f.name.slice(7,-4))&&f.originalSize<=2*1024*1024});const out=new Map();for(const n of expected){const b=entries['agents/'+n+'.glb'];if(!b||b.length<20)throw Error('Missing model '+n);const v=new DataView(b.buffer,b.byteOffset,b.byteLength);if(v.getUint32(0,true)!==0x46546c67||v.getUint32(4,true)!==2||v.getUint32(8,true)!==b.length)throw Error('Invalid GLB '+n);out.set(n,b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength))}return out}
 function disposeModel(r){r.mixer.stopAllAction();r.mixer.uncacheRoot(r.root);r.slot.removeFromParent();r.shadow?.removeFromParent();if(r.nameplate){r.nameplate.geometry?.dispose();r.nameplate.material?.map?.dispose();r.nameplate.material?.dispose()}if(r.fallback)r.fallback.visible=false;r.root.traverse(o=>{if(o.isMesh){o.geometry.dispose();for(const m of Array.isArray(o.material)?o.material:[o.material])m.dispose()}})}
 async function publishPack(bytes){const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');if(bytes.byteLength!==2219423||hash!=='24349b1a51ae4f305e55e483432efc04116c30f69acd9b1538d5048a751573be')return false;const res=await fetch('/city-v9/agents.zip',{method:'POST',headers:{'Content-Type':'application/zip'},body:bytes,signal:AbortSignal.timeout(20000)});return res.ok}
 async function install(bytes,remember){if(loading)return;loading=true;button.disabled=true;say('Checking character pack…');try{const pack=await parsePack(bytes);const {GLTFLoader}=await import('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/loaders/GLTFLoader.js');loader=new GLTFLoader();generation++;for(const r of active.values())disposeModel(r);active.clear();jobs.clear();failures.clear();data=pack;lastRoom=-2;say('24 models ready · preparing characters');button.hidden=true;if(remember){try{await cache('readwrite',bytes);say('24 models saved on this browser')}catch{say('24 models ready · browser storage unavailable')}try{if(await publishPack(bytes))say('24 characters permanently hosted on Railway')}catch(e){console.warn('Server publication failed',e)}}onDirty()}catch(e){button.hidden=false;say('Character pack not loaded: '+e.message)}finally{loading=false;button.disabled=false;input.value=''}}
 input.onchange=async()=>{const file=input.files?.[0];if(file){try{await install(await file.arrayBuffer(),true)}catch(e){say(e.message)}}};
 // Prefer a repository-hosted pack; locally imported pack is retained between visits.
 button.hidden=true;say('Preparing V9 character assets…');
 startup=(async()=>{try{const res=await fetch('/city-v9/agents.zip',{cache:'no-cache',signal:AbortSignal.timeout(15000)});if(res.ok){await install(await res.arrayBuffer(),false);if(data){await Promise.all(stations.filter(s=>s.i===1).map(loadStation));return}}}catch{}try{const saved=await cache('readonly');if(saved){await install(saved,false);if(data){try{if(await publishPack(saved))say('24 characters permanently hosted on Railway')}catch(e){console.warn('Server publication failed',e)}await Promise.all(stations.filter(s=>s.i===1).map(loadStation));return}}}catch{}if(!data&&!loading){button.hidden=false;say('Character pack not hosted yet. Open V9 on the browser that imported it before, or select the fixed ZIP once to publish it permanently.')}})();
 function newAction(r,name){const next=r.actions.get(name)||r.actions.get('Idle');if(!next||r.current===next)return;if(r.current)r.current.fadeOut(.18);next.reset().fadeIn(.18).play();r.current=next}
 // Capture the rest-pose axes in each bone's local coordinates. Add small, legible motion on top of the exported clips, without accumulating transforms.
 const axisX=new T.Vector3(1,0,0),axisY=new T.Vector3(0,1,0),axisZ=new T.Vector3(0,0,1),deltaQ=new T.Quaternion();
 const boneKey=name=>name.toLowerCase().replace(/[^a-z0-9]/g,'');
 function setupBones(root){root.updateMatrixWorld(true);const rootBasis=root.getWorldQuaternion(new T.Quaternion()),out=new Map();root.traverse(b=>{if(!b.isBone)return;const q=b.getWorldQuaternion(new T.Quaternion()).invert().multiply(rootBasis);out.set(boneKey(b.name),{b,rest:b.quaternion.clone(),position:b.position.clone(),scale:b.scale.clone(),x:axisX.clone().applyQuaternion(q),y:axisY.clone().applyQuaternion(q),z:axisZ.clone().applyQuaternion(q)})});return out}
 function rotate(r,key,axis,angle){const b=r.bones.get(key);if(b)b.b.quaternion.multiply(deltaQ.setFromAxisAngle(b[axis],angle))}
 function animateBody(r,dt,mode){r.clock+=dt;const p=r.clock+r.phase,w=Math.sin(p*1.65),s=Math.sin(p*.77),work=mode==='work',gesture=mode==='gesture',energy=gesture?1:work?.72:.25;const handWave=Math.sin(p*4.4);const glance=gesture?.20:work?.26:.13;
  rotate(r,'spine','y',s*.13*energy);rotate(r,'spine','x',w*.055);rotate(r,'head','y',Math.sin(p*1.25)*glance);rotate(r,'head','x',Math.sin(p*1.8)*.09);
  rotate(r,'upperarml','x',-.12-energy*(.18+.10*w));rotate(r,'upperarmr','x',-.13-energy*(.35+.12*s));rotate(r,'forearml','x',-.12-energy*(.23+.13*handWave));rotate(r,'forearmr','x',-.10-energy*(.50+.12*handWave));rotate(r,'handr','y',handWave*.16*energy);rotate(r,'handl','z',-handWave*.10*energy);
  if(gesture){rotate(r,'upperarmr','z',-.19);rotate(r,'head','x',-.12);rotate(r,'forearmr','y',.24*Math.sin(p*5.2))}
  // Grounded weight shifts, rather than sliding through chairs or inventing walking clips.
  rotate(r,'pelvis','z',s*.025);rotate(r,'thighl','x',w*.028);rotate(r,'thighr','x',-w*.028);r.root.position.y=r.baseY+Math.sin(p*2.2)*.006;
 }
 async function loadStation(s){const id=s.id||s.key;if(active.has(id)||failures.has(id)||!data||!loader)return;if(jobs.has(id))return jobs.get(id);const token=generation,epoch=councilEpoch;const job=(async()=>{try{const gltf=await loader.parseAsync(data.get(models[s.key]).slice(0),'');if(token!==generation||(s.remote&&epoch!==councilEpoch)){gltf.scene.traverse(o=>{if(o.isMesh){o.geometry.dispose();for(const m of Array.isArray(o.material)?o.material:[o.material])m.dispose()}});return}const root=gltf.scene;root.updateMatrixWorld(true);const bounds=new T.Box3().setFromObject(root,true),size=bounds.getSize(new T.Vector3()),center=bounds.getCenter(new T.Vector3());if(!Number.isFinite(size.y)||size.y<.1||size.y>30)throw Error('Unexpected character bounds');const slot=new T.Group(),scale=1.83/size.y;slot.position.set(s.i===0?0:(s.x<0?1.82:-1.82),.17,s.i===0?.90:.72);slot.rotation.y=s.i===0?Math.PI:(s.x<0?Math.PI/2:-Math.PI/2);root.scale.setScalar(scale);root.position.set(-center.x*scale,-bounds.min.y*scale,-center.z*scale);if(s.i===1){const p=tradingPatrol(0,stations.filter(q=>q.i===s.i).indexOf(s)*3,s.x<0?1:-1);slot.position.x=p.x;slot.position.z=p.z;slot.rotation.y=p.yaw}if(s.remote){slot.position.set(0,.17,0);slot.rotation.y=Math.PI}slot.add(root);const bones=setupBones(root);if(!bones.has('thighl')||!bones.has('thighr')||!bones.has('head'))throw Error('Required humanoid bones missing');s.work.add(slot);const shadow=new T.Mesh(shadowGeo,shadowMat);shadow.rotation.x=-Math.PI/2;shadow.position.set(slot.position.x,.184,slot.position.z);s.work.add(shadow);
 // These exports have standing poses; place them beside the workstations, not through chairs.
 root.traverse(o=>{if(o.isSkinnedMesh){o.frustumCulled=false;o.castShadow=false;o.receiveShadow=false}});const nameplate=label(slot,(s.training?'PAPER · ':s.remote?'REMOTE · ':'')+(getLive()?.agents?.[s.key]?.name||s.key).split(' · ')[0].toUpperCase(),0,2.08,0,1.18);
 const mixer=new T.AnimationMixer(root),actions=new Map();for(const clip of gltf.animations){const a=mixer.clipAction(clip);if(clip.name==='Decision_Gesture'){a.setLoop(T.LoopOnce,1);a.clampWhenFinished=true}actions.set(clip.name,a)}const r={...s,slot,root,mixer,actions,bones,baseY:root.position.y,clock:0,sit:s.remote?1:0,nameplate,shadow,home:slot.position.clone(),homeYaw:slot.rotation.y,phase:[...s.key].reduce((a,c)=>a+c.charCodeAt(0),0)*.137,current:null,lastEvent:null,gestureUntil:0,activity:0,reportUntil:0,reportNote:'',visualMode:'Loading',lanePhase:stations.filter(q=>q.i===s.i).indexOf(s)*3,walkPhase:0,walkBlend:0};mixer.addEventListener('finished',e=>{if(e.action===r.actions.get('Decision_Gesture')){newAction(r,'Idle')}});active.set(id,r);if(s.fallback)s.fallback.visible=false;newAction(r,'Idle');mixer.update(.016);onDirty()}catch(e){console.warn('Hazway agent '+s.key,e);if(token===generation){failures.add(id);say('Model '+s.key+' failed to load')}}})();jobs.set(id,job);try{await job}finally{if(jobs.get(id)===job)jobs.delete(id)}}
 async function prepareRoom(room){const work=(async()=>{await startup;if(!data)return false;await Promise.all(stations.filter(s=>s.i===room).map(loadStation));const count=stations.filter(s=>s.i===room&&active.has(s.id||s.key)).length,total=stations.filter(s=>s.i===room).length;say(count===total?'All '+count+' department characters ready':count+'/'+total+' department characters loaded');return count===total})();let timer;try{return await Promise.race([work,new Promise(resolve=>{timer=setTimeout(()=>{say('Character loading continues · room available');resolve(false)},8000)})])}finally{clearTimeout(timer)}}
 // Deterministic full-body gait, based on the actual rig's local joint axes.
 function gait(r,dt,weight){r.walkPhase+=dt*2*Math.PI*1.35;const p=r.walkPhase,L=Math.sin(p),R=-L,b=weight;
 rotate(r,'thighl','x',-.46*L*b);rotate(r,'thighr','x',-.46*R*b);
 rotate(r,'shinl','x',.72*Math.max(0,L)*b);rotate(r,'shinr','x',.72*Math.max(0,R)*b);
 rotate(r,'footl','x',-.19*L*b);rotate(r,'footr','x',-.19*R*b);
 rotate(r,'upperarml','x',.28*L*b);rotate(r,'upperarmr','x',.28*R*b);
 rotate(r,'forearml','x',-.20*b);rotate(r,'forearmr','x',-.20*b);
 rotate(r,'pelvis','y',.05*L*b);rotate(r,'spine','y',-.06*L*b);rotate(r,'head','x',.03*Math.sin(p*2)*b);
 r.root.position.y=r.baseY+(.012+.021*Math.abs(L))*b;
 }
  // Joint alignment in slot-relative coordinates: real bone positions, not fixed rest rotations.
 const va=new T.Vector3(),vb=new T.Vector3(),vc=new T.Vector3(),qa=new T.Quaternion(),qb=new T.Quaternion();
 function aim(r,key,child,dir,w=1){
  const a=r.bones.get(key)?.b,b=r.bones.get(child)?.b;if(!a||!b)return;
  a.updateWorldMatrix(true,true);a.getWorldPosition(va);b.getWorldPosition(vb);vb.sub(va).normalize();
  r.slot.getWorldQuaternion(qa);vc.copy(dir).normalize().applyQuaternion(qa);qb.setFromUnitVectors(vb,vc);
  a.getWorldQuaternion(qa);qb.multiply(qa);a.parent.getWorldQuaternion(qa).invert();qb.premultiply(qa);a.quaternion.slerp(qb,w);a.updateWorldMatrix(false,true)
 }
 function seatedPose(r,dt,work,gesture,meeting=false){
  r.clock+=dt;const w=r.sit,p=r.clock+r.phase;
  const f=new T.Vector3(0,-.08,1),d=new T.Vector3(0,-1,.02);
  // Seat height is .515. Place the hip above the cushion, not the original standing root.
  const hip=r.bones.get('pelvis')?.b;if(hip){hip.updateWorldMatrix(true,false);const h=r.slot.worldToLocal(hip.getWorldPosition(new T.Vector3())).y;r.root.position.y=r.baseY+(.60-r.slot.position.y-h)*w}
  for(const side of ['l','r']){
   aim(r,'thigh'+side,'shin'+side,f,w);aim(r,'shin'+side,'foot'+side,d,w);
   const upper=r.bones.get('upperarm'+side)?.b,elbow=r.bones.get('forearm'+side)?.b,hand=r.bones.get('hand'+side)?.b;
   if(!upper||!elbow||!hand)continue;
   // Solve a two-link arm reach toward the keyboard, clamped to that agent's actual limb lengths.
   upper.updateWorldMatrix(true,true);const a=r.slot.worldToLocal(upper.getWorldPosition(new T.Vector3())),e=r.slot.worldToLocal(elbow.getWorldPosition(new T.Vector3())),h=r.slot.worldToLocal(hand.getWorldPosition(new T.Vector3()));
   const l1=a.distanceTo(e),l2=e.distanceTo(h),sign=side==='l'?1:-1;
   const role=r.key,typing=['listener','analyst','researcher','optimizer','health','doctor','notifier','archive','copy','tide'].includes(role),reading=['news','macro','etf','crowd','regime','risk','coach','vault','manager'].includes(role),pointing=['structure','liquidity','smc','atlas','head'].includes(role);const tap=work&&!meeting?Math.sin(p*(typing?9:reading?2.5:4.5)+(side==='l'?0:1.8))*(typing?.035:reading?.012:.02):0;
   const reach=work?.055*Math.sin(p*2.7+(side==='l'?0:2)):0;const goal=new T.Vector3(sign*.19+reach,(r.i===0?1.10:1.075)-r.slot.position.y+tap,(r.i===0?.66:.70)+(work?.045*Math.sin(p*4.2):0));
   if(work&&!meeting&&pointing&&side==='r'){goal.y+=.12+.12*Math.max(0,Math.sin(p*1.5));goal.z+=.10}if(work&&!meeting&&reading&&side==='r'){goal.x-=.28;goal.z-=.08}if(gesture&&side==='r'){goal.y+=meeting?.32+.08*Math.sin(p*3):.22;goal.z-=.08}if(meeting&&!gesture){goal.y-=.09;goal.z-=.18}
   const ray=goal.clone().sub(a);if(l1<.005||l2<.005||ray.lengthSq()<1e-8)continue;
   const len=Math.max(Math.abs(l1-l2)+.001,Math.min(l1+l2-.002,ray.length()));ray.normalize();
   const pole=new T.Vector3(sign*.25,-1,0);pole.addScaledVector(ray,-pole.dot(ray)).normalize();
   const proj=(l1*l1-l2*l2+len*len)/(2*len),bend=Math.sqrt(Math.max(0,l1*l1-proj*proj)),mid=a.clone().addScaledVector(ray,proj).addScaledVector(pole,bend),end=a.clone().addScaledVector(ray,len);
   aim(r,'upperarm'+side,'forearm'+side,mid.clone().sub(a),w);aim(r,'forearm'+side,'hand'+side,end.sub(mid),w);
  }
  rotate(r,'spine','x',(work&&!meeting?.035*Math.sin(p*1.3):.012*Math.sin(p*.7))*w);rotate(r,'head','y',Math.sin(p*1.1)*(work?.28:.12)*w);rotate(r,'head','x',(work?.14+.09*Math.sin(p*1.8):.035+.025*Math.sin(p))*w);if(r.nameplate)r.nameplate.position.y=2.08-.43*w;
 }
 function syncCouncil(room){
 const c=room===0?getCouncil():null;
 const keys=c?.participants||[],signature=c?c.id+'|'+keys.join(','):'';
 if(signature===councilKey)return;
 if(c&&!data)return;
 councilKey=signature;councilEpoch++;
 for(const [id,r] of active)if(r.remote){disposeModel(r);active.delete(id)}
 for(const id of [...jobs.keys()])if(id.startsWith('remote:'))jobs.delete(id);
 for(const id of [...failures])if(id.startsWith('remote:'))failures.delete(id);
 if(!c||!data)return;
 keys.filter(k=>k!=='head'&&k!=='coach'&&models[k]).slice(0,councilSeats.length).forEach((key,j)=>{loadStation({id:'remote:'+key,key,i:0,x:0,work:councilSeats[j],remote:true}).catch(e=>console.warn('Council avatar',e))});
 }
 function tick(t){const room=getRoom();previewButton.hidden=room!==1||!data;deskButton.hidden=room<0||!data;liveButton.hidden=room<0||!data||(!deskTest&&!preview);if(!data)return false;
 if(room!==lastRoom){if(room>=0&&room!==1&&preview){preview=false;previewButton.textContent='Motion test'}if(lastRoom>=0)roomPhases.set(lastRoom,visibleSeconds);visibleSeconds=roomPhases.get(room)||0;lastRoom=room;lastTick=t;if(room>=0)prepareRoom(room).catch(e=>say(e.message))}
 if(room<0||t-lastTick<(getQuality()===1?23:33)){if(room<0){lastTick=t;syncCouncil(-1)}return false}
 const dt=Math.max(0,Math.min(.15,(t-lastTick)/1000));lastTick=t;visibleSeconds+=dt;
 syncCouncil(room);const snapshot=getLive(),council=room===0?getCouncil():null,source=snapshot?!!snapshot.replay:null,clock=Date.parse(snapshot?.server_time);if(source!==behaviorSource||(source===true&&Number.isFinite(clock)&&clock<behaviorClock)){for(const r of active.values()){r.lastEvent=null;r.gestureUntil=0;r.activity=0;r.reportUntil=0;r.reportNote='';newAction(r,'Idle')}}behaviorSource=source;behaviorClock=clock;let changed=false,moving=0,loaded=0,seated=0,working=0;
 for(const r of active.values()){if(r.i!==room)continue;if(!r.remote)loaded++;try{const latest=reportEvent(snapshot,r.key),eventId=latest?.id||null;
 if(eventId&&eventId!==r.lastEvent){if(r.lastEvent!==null){r.gestureUntil=t+(latest.receiver?1800:3500);r.activity=t+12000;if(latest.report&&room===1&&!r.remote&&snapshot?.market?.open===true){r.reportUntil=t+8500;r.reportNote=latest.note}newAction(r,'Decision_Gesture')}r.lastEvent=eventId}else if(r.lastEvent===null)r.lastEvent='initial';
 const speaking=!!council&&council.speaker===r.key,meeting=!!council&&(r.remote||r.key==='head'||r.key==='coach');const behavior=meeting?{desk:true,work:speaking,mode:'COUNCIL PLAYBACK'}:deskTest?{desk:true,work:true,mode:'VISUAL DESK TEST'}:agentBehavior(snapshot,r.key,preview&&room===1),reporting=!meeting&&!deskTest&&!preview&&room===1&&behavior.health==='reported'&&snapshot?.market?.open===true&&t<r.reportUntil,gesture=meeting?speaking:reporting||behavior.work&&(deskTest?Math.sin(r.clock*.72+r.phase)>.91:t<r.gestureUntil),work=behavior.work&&!reporting;r.visualMode=meeting?'Recorded council presentation':reporting?'Visual report walk · '+r.reportNote:behavior.mode;if(work&&!r.remote)working++;
 let walk=0;const chairZ=r.i===0?0:.90,chairYaw=Math.PI,desk=(behavior.desk||room!==1)&&!reporting;
 if(desk){
 const side=r.x<0?1:-1,lane=side*2.10,atChair=Math.hypot(r.slot.position.x,r.slot.position.z-chairZ)<=.035;
 // A returning trader first follows the side lane to the chair row, then approaches laterally.
 const targetX=room===1&&Math.abs(r.slot.position.z-chairZ)>.05&&Math.abs(r.slot.position.x)>1.55?lane:0,targetZ=chairZ;
 const dx=targetX-r.slot.position.x,dz=targetZ-r.slot.position.z,dist=Math.hypot(dx,dz);
 if(dist>.035){const step=Math.min(dist,dt*1.1);r.slot.position.x+=dx/dist*step;r.slot.position.z+=dz/dist*step;const yaw=Math.atan2(dx,dz);r.slot.rotation.y+=Math.atan2(Math.sin(yaw-r.slot.rotation.y),Math.cos(yaw-r.slot.rotation.y))*Math.min(1,dt*9);walk=1;moving++}
 else if(atChair){r.slot.position.x=0;r.slot.position.z=chairZ;r.slot.rotation.y+=Math.atan2(Math.sin(chairYaw-r.slot.rotation.y),Math.cos(chairYaw-r.slot.rotation.y))*Math.min(1,dt*9)}
 r.sit+=(Number(atChair)-r.sit)*Math.min(1,dt*5)
 }else{
 const p=reporting?{x:(r.x<0?1:-1)*2.10,z:-.65,yaw:r.x<0?Math.PI/2:-Math.PI/2,walk:0}:tradingPatrol(visibleSeconds,preview?0:r.lanePhase,r.x<0?1:-1);r.sit+=(0-r.sit)*Math.min(1,dt*5);
 if(r.sit<.08){const lane=(r.x<0?1:-1)*2.10,leaving=Math.abs(r.slot.position.x-lane)>.07,tx=leaving?lane:p.x,tz=leaving?chairZ:p.z;
 const dx=tx-r.slot.position.x,dz=tz-r.slot.position.z,dist=Math.hypot(dx,dz),step=Math.min(dist,dt*1.15);if(dist>.001){r.slot.position.x+=dx/dist*step;r.slot.position.z+=dz/dist*step}
 const yaw=dist>.25?Math.atan2(dx,dz):p.yaw;r.slot.rotation.y+=Math.atan2(Math.sin(yaw-r.slot.rotation.y),Math.cos(yaw-r.slot.rotation.y))*Math.min(1,dt*9);walk=dist>.04?1:p.walk;if(walk>.05)moving++}}
 r.walkBlend+=(walk-r.walkBlend)*(1-Math.exp(-10*dt));if(r.shadow){r.shadow.visible=getQuality()!==2;r.shadow.position.x=r.slot.position.x;r.shadow.position.z=r.slot.position.z;r.shadow.rotation.z=-r.slot.rotation.y}
 // Always start with the exported rest transforms, preventing drift even where clips omit joints.
 for(const b of r.bones.values()){b.b.quaternion.copy(b.rest);b.b.position.copy(b.position);b.b.scale.copy(b.scale)}
 r.root.position.y=r.baseY;
 if(r.sit>.015){if(!r.remote)seated++;seatedPose(r,dt,work,gesture,meeting)}else if(r.walkBlend>.05){gait(r,dt,r.walkBlend)}else{if(!gesture)newAction(r,work?'Observe':'Idle');r.mixer.update(dt);animateBody(r,dt,gesture?'gesture':work?'work':'idle')}if(r.nameplate&&r.sit<=.015)r.nameplate.position.y=2.08;
 changed=true;animationErrors.delete(r.key)}catch(e){if(!animationErrors.has(r.key))console.error('Agent animation failed: '+r.key,e);animationErrors.set(r.key,String(e?.message||e))}}
 if(t-lastReport>500){lastReport=t;const expectedCount=stations.filter(s=>s.i===room).length;const errors=stations.filter(s=>s.i===room&&animationErrors.has(s.key)).map(s=>s.key+': '+animationErrors.get(s.key));say(loaded+'/'+expectedCount+' loaded · '+seated+' seated · '+moving+' walking · '+working+' animated work poses · '+(deskTest?'DESK TEST (visual only)':preview&&room===1?'WALK TEST (visual only)':snapshot?.training?'PAPER TRAINING · workflow visualisation':snapshot?.replay?'HISTORICAL REPLAY · not live':snapshot?.market?.open===true?'MARKET OPEN · live behavior':snapshot?.market?.open===false?'MARKET CLOSED · off-session':'Awaiting market feed')+(errors.length?' · ANIMATION ERROR: '+errors[0]:''))}
 return changed}
 const pickBox=new T.Box3(),pickLocalRay=new T.Ray(),pickInverse=new T.Matrix4(),pickHit=new T.Vector3(),pickWorld=new T.Vector3();
 function pick(ray,room){let best=null;for(const r of active.values()){if(r.i!==room)continue;r.slot.updateWorldMatrix(true,false);pickInverse.copy(r.slot.matrixWorld).invert();pickLocalRay.copy(ray).applyMatrix4(pickInverse);
 pickBox.min.set(-.43,0,-.42);pickBox.max.set(.43,1.94-.43*r.sit,.47+.30*r.sit);if(!pickLocalRay.intersectBox(pickBox,pickHit))continue;pickWorld.copy(pickHit).applyMatrix4(r.slot.matrixWorld);const distance=ray.origin.distanceTo(pickWorld);if(!best||distance<best.distance)best={key:r.key,distance}}return best}
 function anchors(room){return [...active.values()].filter(r=>r.i===room).map(r=>({key:r.key,slot:r.slot,height:2.16-.43*r.sit,mode:r.visualMode,remote:!!r.remote}))}
 return {tick,prepareRoom,pick,anchors};
}
