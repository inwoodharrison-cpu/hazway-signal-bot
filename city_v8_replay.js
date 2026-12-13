// Read-only historical replay controller. Nothing is posted to the trading backend.
// Prices, council votes and outcomes are revealed only at their recorded playback time.
export function makeReplay({onSnapshot,onMode,onExit,getAgents}){
 let data=null,clock=0,playing=false,timer=null,loading=false,generation=0,until=0,from=0,lastBucket=null;
 const root=document.createElement('section');root.id='replay-control';root.style.cssText='position:fixed;z-index:24;left:16px;top:115px;width:min(340px,calc(100vw - 32px));padding:14px;border:1px solid #d3a24d;background:#0a1928f5;border-radius:10px;color:#e7f3ff;box-shadow:0 10px 35px #0008;display:none;font:13px system-ui';
 const el=(p,t,txt)=>{const n=document.createElement(t);n.textContent=txt||'';p.append(n);return n};
 const button=(p,t,f)=>{const b=el(p,'button',t);b.onclick=f;b.style.padding='7px 10px';return b};
 const title=el(root,'h3','MARKET OPEN / HISTORICAL REPLAY');title.style.cssText='margin:0 0 8px;color:#ffcf75;font-size:15px';
 const badge=el(root,'p','REPLAY ONLY · NO REAL ORDERS OR ALERTS');badge.style.cssText='margin:5px 0;color:#ffcf75;font-weight:700';
 const date=document.createElement('input');date.type='date';date.style.cssText='width:145px;background:#14263b;border:1px solid #4e6580;color:white;border-radius:5px;padding:7px;margin-right:5px';root.append(date);
 const prior=new Date();prior.setUTCDate(prior.getUTCDate()-((prior.getUTCDay()||7)));date.value=prior.toISOString().slice(0,10);date.max=new Date().toISOString().slice(0,10);
 const load=button(root,'Load opening',()=>begin());const msg=el(root,'p','Choose a historical date. Sunday defaults to the previous weekly opening.');msg.style.cssText='line-height:1.4;color:#b6cbdd;min-height:34px;margin:10px 0';
 const controls=el(root,'div');controls.style.cssText='display:flex;gap:5px;flex-wrap:wrap;margin-bottom:10px';
 const play=button(controls,'Play',()=>{playing=!playing;play.textContent=playing?'Pause':'Play';if(playing&&clock>=until){clock=from;publish()}});
 const step=button(controls,'+5 min',()=>{playing=false;play.textContent='Play';clock=Math.min(until,clock+300);publish()});
 const speed=document.createElement('select');speed.style.cssText='background:#14263b;color:white;border:1px solid #4e6580;border-radius:5px;padding:5px';for(const [v,t] of [[1,'1×'],[6,'6×'],[30,'30×'],[120,'120×']]){const o=el(speed,'option',t);o.value=v}speed.value='120';controls.append(speed);
 const slider=document.createElement('input');slider.type='range';slider.style.width='100%';slider.oninput=()=>{playing=false;play.textContent='Play';clock=Number(slider.value);publish(true)};root.append(slider);
 const line=el(root,'p','');line.style.cssText='font-weight:700;line-height:1.5;margin:8px 0';
 const note=el(root,'p','Historical price replay uses current strategy picks and weights. News, macro, ETF and positioning history unavailable; not an unbiased backtest.');note.style.cssText='color:#a8bacb;font-size:11px;line-height:1.4';
 button(root,'Return to live market',()=>stop());document.body.append(root);
 const toggle=document.createElement('button');toggle.textContent='Simulate market open';toggle.style.cssText='position:fixed;z-index:23;left:20px;top:94px;border-color:#d3a24d;color:#ffcf75';document.body.append(toggle);
 toggle.onclick=()=>{root.style.display=root.style.display==='none'?'block':'none'};
 function time(t){return new Date(t*1000).toISOString()}
 function disable(v){play.disabled=step.disabled=slider.disabled=v}
 disable(true);
 function publish(force=false){if(!data)return;slider.value=String(clock);const bucket=Math.floor(clock/300);if(!force&&bucket===lastBucket)return;lastBucket=bucket;
 const agents={};for(const [key,a] of Object.entries(getAgents()||{}))agents[key]={name:a.name,status:'idle',last:null,note:'No recorded replay event yet'};
 for(const k of ['news','macro','etf','tide','crowd','copy'])if(agents[k])agents[k].note='Historical input unavailable — not simulated';
 const events=(data.events||[]).filter(e=>e.t+300<=clock).map(e=>({...e,t:time(e.t),status:e.status||'ok'})).reverse();
 const agent_log={};for(const e of events){(agent_log[e.agent]??=[]).push(e);if(agents[e.agent]&&!agents[e.agent].last)Object.assign(agents[e.agent],{status:e.status,last:e.t,note:e.note})}
 const signals=(data.calls||[]).filter(c=>c.time+300<=clock).map((c,i)=>({id:i+1,symbol:'XAUUSD',side:c.side,entry:c.entry,sl:c.sl,tp1:c.tp1,tp2:c.tp2,setup:c.strat,score:c.score,received:time(c.time),status:c.close_time&&c.close_time+300<=clock?c.result:c.tp1_time&&c.tp1_time+300<=clock?'TP1':'OPEN',risk_pips:c.risk_pips})).reverse();
 const closed=(data.calls||[]).filter(c=>c.close_time&&c.close_time+300<=clock&&Number.isFinite(c.R)),wins=closed.filter(c=>c.R>0).length,totalR=closed.reduce((n,c)=>n+c.R,0);
 const councils=(data.councils||[]).filter(c=>c.t+300<=clock).map(c=>({...c,t:time(c.t)})).reverse();
 const candle=(data.candles||[]).filter(c=>c.time>=from&&c.time+300<=clock).at(-1);
 line.textContent=new Date(clock*1000).toLocaleString('en-GB',{timeZone:'Europe/London',dateStyle:'short',timeStyle:'short'})+' UK · '+(candle?'Gold '+candle.close:'Awaiting first closed candle')+' · '+signals.length+' calls · '+totalR.toFixed(2)+'R';
 onSnapshot({replay:true,server_time:time(clock),agents,agent_log,events:events.slice(0,60),chat:events.slice(0,80),councils,signals,record:{calls:signals.length,open:signals.filter(s=>['OPEN','TP1'].includes(s.status)).length,closed:closed.length,win_rate:closed.length?wins/closed.length:null,total_R:totalR,tp2:closed.filter(c=>c.result==='TP2').length,be:closed.filter(c=>c.result==='BE').length,sl:closed.filter(c=>c.result==='SL').length},market:{open:true,note:'Historical replay — not live'},bias:{bias:'UNAVAILABLE',why:'Historical macro bias not available'},paper:null,news:null,accuracy:{},waiting:[],research:null});
 }
 async function begin(){if(loading)return;const token=++generation;loading=true;load.disabled=true;playing=false;play.textContent='Play';disable(true);msg.textContent='Loading real historical candles and running the existing Hazway replay engine…';
 try{const response=await fetch('/api/replay?day='+encodeURIComponent(date.value),{cache:'no-store'});if(!response.ok)throw Error('HTTP '+response.status);const r=await response.json();if(token!==generation)return;if(!r.ok)throw Error(r.error||'No historical data for that date');const dayCandles=(r.candles||[]).filter(c=>c.time>=r.start&&c.time<=r.end);if(!dayCandles.length)throw Error('No opening candles in this replay');data=r;from=r.start;until=r.end+300;clock=from;lastBucket=null;slider.min=String(from);slider.max=String(until);slider.step='300';disable(false);onMode(true);msg.textContent='Playing '+r.day+' from its first available candle. Calls and outcomes appear at their replay timestamps.';publish();playing=true;play.textContent='Pause';
 }catch(e){if(token===generation){data=null;onMode(false);onExit();msg.textContent='Replay unavailable: '+e.message+'. Try a different historical date.';line.textContent=''}}finally{if(token===generation){loading=false;load.disabled=false}}}
 function stop(){generation++;loading=false;load.disabled=false;playing=false;data=null;disable(true);play.textContent='Play';line.textContent='';root.style.display='none';onMode(false);onExit()}
 timer=setInterval(()=>{if(!playing||!data)return;const increment=Number(speed.value);clock=Math.min(until,clock+increment);publish();if(clock>=until){playing=false;play.textContent='Restart';msg.textContent='Replay complete. Return to live when ready.'}},1000);
 return {get active(){return !!data},stop,begin,open(){root.style.display='block';begin()}}
}
