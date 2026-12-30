// Trading layer for the city: sky trade board, risk mood, news storm, decision log, day replay, agent leaderboard. Read-only.
export function initCityDesk({T,scene,camera,departments,isInside,markDirty}){
 let desk=null,snap=null,tab='Why',replayAt=1,bars=null,busy=false;
 const fresh=()=>snap&&!snap.replay;
 const n2=v=>Number.isFinite(v)?v.toFixed(2):'-',signed=v=>(v>0?'+':'')+n2(v);
 function board(w,h,pw,ph){const c=document.createElement('canvas');c.width=pw;c.height=ph;const tex=new T.CanvasTexture(c);tex.colorSpace=T.SRGBColorSpace;const mesh=new T.Mesh(new T.PlaneGeometry(w,h),new T.MeshBasicMaterial({map:tex,transparent:true,toneMapped:false,side:T.DoubleSide,fog:false}));mesh.userData.dynamic=true;scene.add(mesh);return {c,x:c.getContext('2d'),tex,mesh}}
 const sky=board(34,13,1360,520);sky.mesh.position.set(0,68,0);
 const ranks=board(7.2,5.4,800,600);
 {const g=departments[0].g;g.updateWorldMatrix(true,false);ranks.mesh.position.copy(g.localToWorld(new T.Vector3(14.6,4.1,11.5)));ranks.mesh.quaternion.copy(g.getWorldQuaternion(new T.Quaternion()))}
 const lock=board(8,2.3,800,230);lock.mesh.visible=false;
 {const g=departments[1].g;g.updateWorldMatrix(true,false);lock.mesh.position.copy(g.localToWorld(new T.Vector3(0,2.4,10.4)));lock.mesh.quaternion.copy(g.getWorldQuaternion(new T.Quaternion()))}
 function frame(b){const {x,c}=b;x.clearRect(0,0,c.width,c.height);x.textAlign='center';x.shadowColor='rgba(0,0,0,.75)';x.shadowBlur=22;x.shadowOffsetY=4;return x}
 function openTrade(){return fresh()?(snap.signals||[]).find(s=>s.status==='OPEN'||s.status==='TP1'):null}
 const openCount=()=>(snap?.signals||[]).filter(s=>s.status==='OPEN'||s.status==='TP1').length,px=v=>v==null?'-':Math.abs(v)<20?v.toFixed(5):v.toFixed(2);
 function drawSky(){const t=openTrade(),x=frame(sky,t?(t.side==='BUY'?'#2fd08a':'#ff5d6e'):'#c9a45c'),W=1360;
  if(!t){x.fillStyle='#f0dfb3';x.font='700 118px system-ui';x.fillText(fresh()?'NO OPEN TRADE':'WAITING FOR THE DESK',W/2,235);x.font='500 56px system-ui';x.fillStyle='#9fb6cc';x.fillText(desk?'Today '+signed(desk.risk.today_r)+'R':'',W/2,365)}
  else{const dir=t.side==='BUY'?1:-1,r=Number.isFinite(t.live_r)?t.live_r:null,more=openCount()-1;
   x.fillStyle=dir>0?'#2fd08a':'#ff5d6e';x.font='800 112px system-ui';x.fillText(t.side+'  '+(t.symbol||'XAUUSD')+(more>0?'  +'+more+' MORE':''),W/2,135,W-60);
   x.fillStyle=r===null?'#9fb6cc':r>=0?'#2fd08a':'#ff5d6e';x.font='800 176px system-ui';x.fillText(r===null?'mark unavailable':signed(r)+'R',W/2,325,W-60);
   x.font='500 28px system-ui';x.fillStyle='#9fb6cc';x.fillText(r===null?'':Number.isFinite(t.mark_at)&&t.mark_at<=Date.now()/1000?(Date.now()/1000-t.mark_at>300?'STALE RECORDED MARK':'RECORDED PAPER MARK'):'MARK TIME UNKNOWN',W/2,366);x.font='600 49px system-ui';if(t.entry==null){x.fillStyle='#9fb6cc';x.fillText('Sign in to see the levels',W/2,450)}else [['ENTRY',t.entry,'#ffd16b'],['STOP',t.trail_stop??t.sl,'#ff8297'],['TARGET',t.tp2,'#61e8b1']].forEach(([l,v,col],i)=>{x.fillStyle=col;x.fillText(l+' '+px(v),W*(i+.5)/3,450,W/3-20)})}
  sky.tex.needsUpdate=true}
 function drawRanks(){const x=frame(ranks,'#d4ad5e');x.fillStyle='#f0dfb3';x.font='700 58px system-ui';x.fillText('STRATEGY LEADERBOARD',400,82);
  const a=(desk?.agents||[]);if(!a.length){x.font='500 36px system-ui';x.fillStyle='#9fb6cc';x.fillText('No closed trades yet',400,310)}
  a.slice(0,7).forEach((v,i)=>{const y=175+i*58;x.font='600 36px system-ui';x.textAlign='left';x.fillStyle=i===0?'#ffd16b':'#dbe8f4';x.fillText((i+1)+'.  '+v.agent.toUpperCase(),48,y,400);x.textAlign='right';x.fillStyle='#9fb6cc';x.fillText(Math.round(v.win_rate*100)+'%',560,y);x.fillStyle=v.r>=0?'#2fd08a':'#ff5d6e';x.fillText(signed(v.r)+'R',752,y)});
  const ranked=a.filter(v=>v.trades>=5);if(ranked.length>1){x.textAlign='center';x.font='600 27px system-ui';x.fillStyle='#ffd16b';x.fillText('BEST: '+ranked[0].agent.toUpperCase(),220,576,360);x.fillStyle='#ff9aa5';x.fillText('WEAKEST: '+ranked.at(-1).agent.toUpperCase(),590,576,370)}
  ranks.tex.needsUpdate=true}
 function drawLock(){const k=desk?.risk;lock.mesh.visible=fresh()&&k?.state==='locked';if(!lock.mesh.visible)return;const x=frame(lock,'#ff3b4e');x.fillStyle='#ff5d6e';x.font='800 92px system-ui';x.fillText(k.pause_until?'DESK PAUSED':'LIMIT HIT',400,125);x.font='500 39px system-ui';x.fillStyle='#ffd5d9';x.fillText(k.pause_until?'3 stops in a row':'Down '+n2(-k.today_r)+'R today',400,190);lock.tex.needsUpdate=true}
 const style=document.createElement('style');style.textContent=`
#hz-mood{position:fixed;inset:0;pointer-events:none;z-index:3;opacity:0;transition:opacity 1.2s}
#hz-mood.warning{opacity:1;box-shadow:inset 0 0 160px 35px #ff9f1c70}
#hz-mood.locked{opacity:1;box-shadow:inset 0 0 190px 55px #ff1f3a85}
#hz-storm{position:fixed;inset:0;pointer-events:none;z-index:2;opacity:0;transition:opacity 2s;background:linear-gradient(#02050dcc,#02050d55 55%,#02050d22)}
#hz-desk-chip{position:fixed;z-index:21;left:50%;transform:translateX(-50%);top:calc(10px + env(safe-area-inset-top));display:flex;gap:8px;align-items:center;padding:9px 15px;border-radius:999px;border:1px solid #c9a45c88;background:#08111df0;color:#f0dfb3;font:600 13px system-ui;cursor:pointer;white-space:nowrap;max-width:calc(100vw - 24px);overflow:hidden;text-overflow:ellipsis}
@media(max-width:860px),(pointer:coarse){#hz-desk-chip{top:auto;bottom:calc(118px + env(safe-area-inset-bottom));font-size:12px;padding:8px 12px}}
body.hz-immersive #hz-desk-chip{display:none}
#hz-desk{position:fixed;z-index:40;left:50%;top:50%;transform:translate(-50%,-50%);width:min(520px,calc(100vw - 20px));max-height:calc(100dvh - 90px);overflow:auto;padding:14px;border-radius:14px;border:1px solid #c9a45c66;background:#08111df7;color:#e7f0f9;font:13px/1.45 system-ui}
#hz-desk[hidden]{display:none}
#hz-desk nav{display:flex;gap:6px;margin-bottom:12px}#hz-desk nav button{flex:1;padding:9px 4px;border-radius:8px;border:1px solid #33465c;background:#101e2e;color:#cfe0ef}#hz-desk nav button.on{background:#c9a45c;color:#08111d;border-color:#c9a45c}
#hz-desk details{border:1px solid #27394e;border-radius:9px;margin-bottom:7px;padding:9px}#hz-desk summary{cursor:pointer;font-weight:600}
#hz-desk .v{padding:7px 0;border-top:1px solid #1e2e40}#hz-desk .g{color:#2fd08a}#hz-desk .b{color:#ff6b7b}#hz-desk .m{color:#8fa6bc}
#hz-desk canvas{width:100%;background:#0d1a2a;border-radius:9px}#hz-desk input[type=range]{width:100%;margin:12px 0}`;
 document.head.append(style);
 const el=(p,t,text,cls)=>{const n=document.createElement(t);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;p.append(n);return n};
 const mood=el(document.body,'div');mood.id='hz-mood';
 const storm=el(document.body,'div');storm.id='hz-storm';
 const chip=el(document.body,'button','Hazway Auto');chip.id='hz-desk-chip';
 const box=el(document.body,'section');box.id='hz-desk';box.hidden=true;
 chip.onclick=()=>{box.hidden=!box.hidden;if(!box.hidden){render();if(tab==='Replay')loadBars()}};
 for(const e of ['keydown','pointerdown','wheel','touchstart'])box.addEventListener(e,v=>v.stopPropagation());
 function clockUK(s){return new Date(s*1000).toLocaleTimeString('en-GB',{timeZone:'Europe/London',hour:'2-digit',minute:'2-digit'})}
 function tickStorm(){const rel=fresh()&&desk?.release,left=rel?(Date.parse(rel.time)-Date.now())/60000:Infinity;
  storm.style.opacity=left<=30&&left>-15?String(Math.min(.85,.3+(30-Math.max(0,left))/45)):'0';
  mood.className=fresh()&&desk?desk.risk.state:'';
  let text='Hazway Auto';
  if(fresh()&&desk){const k=desk.risk;text+=' · '+signed(k.today_r)+'R today';if(k.state==='locked')text+=' · '+(k.risk_flags?.[0]||(k.pause_until?'paused':'limit hit'));else if(k.state==='warning')text+=' · near limit';
   if(rel&&left>-15&&left<24*60)text+=' · '+(left<=0?rel.title+' live':rel.title+' in '+(left>=60?Math.floor(left/60)+'h ':'')+Math.floor(left%60)+'m')}
  chip.textContent=text;chip.title=fresh()&&desk?.risk?.risk_flags?.length?desk.risk.risk_flags.join(' · '):''}
 function render(){box.replaceChildren();const nav=el(box,'nav');for(const t of ['Why','Replay','Strategies']){const b=el(nav,'button',t,t===tab?'on':'');b.onclick=()=>{tab=t;render();if(t==='Replay')loadBars()}}const x=el(nav,'button','Close');x.onclick=()=>box.hidden=true;
  if(!desk){el(box,'p','Desk data unavailable right now.','m');return}
  if(tab==='Why'){if(!desk.decisions.length)el(box,'p','Hazway Auto has not found a trade worth following yet.','m');
   for(const d of desk.decisions){const c=el(box,'details'),s=el(c,'summary');el(s,'span',(d.verdict==='TAKE'?'TOOK':d.verdict==='WAIT'?'WAITED':'SKIPPED')+' ',d.verdict==='TAKE'?'g':d.verdict==='WAIT'?'m':'b');el(s,'span',[d.side,d.entry,clockUK(d.time),d.strategy].filter(Boolean).join(' · '));
    for(const r of d.reasons)el(c,'p',r,'b');
    for(const v of d.votes){const row=el(c,'div','','v');el(row,'b',String(v.agent||'').toUpperCase()+' ');el(row,'span',v.veto?'BLOCKED IT':v.dir===d.side?'for, '+v.conf+'%':v.dir==='NEUTRAL'?'neutral':'against, '+v.conf+'%',v.veto||(v.dir!==d.side&&v.dir!=='NEUTRAL')?'b':v.dir===d.side?'g':'m');if(v.reason)el(row,'div',v.reason,'m')}}}
  if(tab==='Strategies'){if(!desk.agents.length)el(box,'p','No closed trades yet.','m');
   for(const [i,a] of desk.agents.entries()){const row=el(box,'div','','v');el(row,'b',(i+1)+'. '+a.agent.toUpperCase()+'  ');el(row,'span',signed(a.r)+'R',a.r>=0?'g':'b');el(row,'span','  ·  won '+a.wins+' of '+a.trades+' ('+Math.round(a.win_rate*100)+'%)','m')}
   el(box,'p','Paper trades from Hazway Auto, after spread. 1R is the amount risked on one trade.','m')}
  if(tab==='Replay'){const cv=el(box,'canvas');cv.width=980;cv.height=520;const info=el(box,'p','');const sl=el(box,'input');sl.type='range';sl.min=0;sl.max=1000;sl.value=replayAt*1000;sl.oninput=()=>{replayAt=sl.value/1000;drawReplay(cv,info)};drawReplay(cv,info)}
 }
 function drawReplay(cv,info){const x=cv.getContext('2d'),W=cv.width,H=cv.height;x.clearRect(0,0,W,H);
  const day=new Date().toLocaleDateString('en-GB',{timeZone:'Europe/London'}),all=(bars||[]).filter(b=>new Date(b.time*1000).toLocaleDateString('en-GB',{timeZone:'Europe/London'})===day);
  if(all.length<2){x.fillStyle='#8fa6bc';x.font='30px system-ui';x.textAlign='center';x.fillText(bars===null?'Loading today’s chart…':'No candles for today yet',W/2,H/2);info.textContent='';return}
  const shown=all.slice(0,Math.max(1,Math.round(all.length*replayAt))),now=shown.at(-1).time+300,tr=desk.trades.filter(t=>t.opened<=now);
  let lo=Math.min(...all.map(b=>b.low)),hi=Math.max(...all.map(b=>b.high));const pad=(hi-lo)*.08||1;lo-=pad;hi+=pad;
  const X=t=>20+(t-all[0].time)/(all.at(-1).time+300-all[0].time)*(W-40),Y=p=>H-20-(p-lo)/(hi-lo)*(H-40),bw=Math.max(2,(W-40)/all.length*.65);
  for(const b of shown){const up=b.close>=b.open,px=X(b.time+150);x.fillStyle=x.strokeStyle=up?'#2fd08a':'#ff5d6e';x.lineWidth=1.5;x.beginPath();x.moveTo(px,Y(b.high));x.lineTo(px,Y(b.low));x.stroke();x.fillRect(px-bw/2,Y(Math.max(b.open,b.close)),bw,Math.max(2,Math.abs(Y(b.open)-Y(b.close))))}
  for(const t of tr){if(!Number.isFinite(t.entry))continue;const a=Math.max(20,X(t.opened)),z=X(Math.min(t.closed||now,now));x.setLineDash([7,5]);x.strokeStyle='#ffd16b';x.beginPath();x.moveTo(a,Y(t.entry));x.lineTo(z,Y(t.entry));x.stroke();x.setLineDash([]);x.fillStyle='#ffd16b';x.beginPath();x.arc(a,Y(t.entry),9,0,7);x.fill();
   if(t.closed&&t.closed<=now){x.fillStyle=t.status==='SL'?'#ff3b4e':'#2fd08a';x.font='700 25px system-ui';x.textAlign='center';x.fillText(t.status,X(t.closed),Y(t.entry)-16)}}
  const seen=desk.decisions.filter(d=>d.verdict!=='TAKE'&&d.time>=all[0].time&&d.time<=now);
  for(const d of seen){x.fillStyle='#8fa6bc';x.fillRect(X(d.time)-4,H-16,8,12)}
  info.textContent=clockUK(now)+' UK · '+tr.length+' trade'+(tr.length===1?'':'s')+' · '+seen.length+' skipped'}
 async function loadBars(){try{const r=await fetch('/api/chart',{cache:'no-store',signal:AbortSignal.timeout(12000)});if(!r.ok)throw Error();const d=await r.json();bars=(d.candles||[]).filter(b=>[b.time,b.open,b.high,b.low,b.close].every(Number.isFinite))}catch{bars=[]}if(!box.hidden&&tab==='Replay')render()}
 async function poll(){if(busy||document.hidden)return;busy=true;try{const r=await fetch('/api/city/desk',{cache:'no-store',signal:AbortSignal.timeout(10000)});if(!r.ok)throw Error();desk=await r.json()}catch{desk=null}finally{busy=false}paint();if(!box.hidden&&tab!=='Replay'){const open=[...box.querySelectorAll('details')].map(d=>d.open),top=box.scrollTop;render();box.querySelectorAll('details').forEach((d,i)=>d.open=!!open[i]);box.scrollTop=top}}
 function paint(){drawSky();drawRanks();drawLock();tickStorm();markDirty()}
 function place(){sky.mesh.visible=fresh()&&!isInside();ranks.mesh.visible=fresh()&&!isInside();if(sky.mesh.visible)sky.mesh.rotation.y=Math.atan2(camera.position.x,camera.position.z);requestAnimationFrame(place)}
 window.addEventListener('hazway-city-snapshot',e=>{snap=e.detail;paint()});
 paint();place();poll();setInterval(poll,15000);setInterval(tickStorm,5000);
}
