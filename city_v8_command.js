// Read-only rendering of the existing Hazway API; no simulated trades or agent votes.
import {agentTask} from '/city-v9/agents.js?v=12';
let tab='overview',chosenCouncil='',tabOwner=null;
const cache=new Map(),pending=new Map();
export function commandTab(name){tab=name}
function requestReport(path,redraw){
 const old=cache.get(path);if(old&&Date.now()-old.at<(old.error?15000:60000))return;
 const waiting=pending.get(path);if(waiting){waiting.add(redraw);return}const watchers=new Set([redraw]);pending.set(path,watchers);fetch(path,{cache:'no-store',signal:AbortSignal.timeout(20000)}).then(r=>{if(!r.ok)throw Error('HTTP '+r.status);return r.json()}).then(data=>cache.set(path,{at:Date.now(),data})).catch(e=>cache.set(path,{at:Date.now(),error:String(e.message||e)})).finally(()=>{pending.delete(path);for(const notify of watchers){try{notify()}catch(e){console.warn('Research display refresh',e)}}});
}
export function labReport(redraw){requestReport('/api/lab',redraw);return cache.get('/api/lab')}
export function existingSystems(lab,wf){
 const n=v=>Number.isFinite(v)?v:null, rows=Array.isArray(lab?.rows)?lab.rows:[],vault=Object.entries(lab?.vault||{}),counts=lab?.lab||{},armed=[...new Set(Object.values(lab?.by_session||{}).flat().filter(v=>typeof v==='string'))],t=wf?.result?.total;
 return {strategies:lab?.lineup?Object.keys(lab.lineup).length:null,qualified:lab?rows.filter(r=>r.qualified).length:null,armed,combos:n(counts.combos),sweeps:n(counts.sweeps),backtests:n(counts.backtests),strategyTests:n(counts.strategy_tests),vault,rows,walk:t?{weeks:n(t.weeks),up:n(t.weeks_up),calls:n(t.calls),win:n(t.win_rate),R:n(t.R),dd:n(t.max_dd_pct)}:null};
}
// Match only explicit stored council identity or the exact recorded tuple. No guessed lifecycle links.
export function tradePipeline(l){
 const calls=(l?.signals||[]),waiting=l?.waiting||[],councils=l?.councils||[],same=(a,b)=>a&&b&&a.side===b.side&&Number.isFinite(a.entry)&&a.entry===b.entry&&(a.strat||a.setup)===(b.strat||b.setup);
 return {waiting, councils:councils.map(c=>({c,linked:calls.filter(t=>t.raw_council&&same(t.raw_council,c)&&t.raw_council.t===c.t)})),calls};
}
export function renderCommand(panel,live,roles,options={}){
const owner={};tabOwner=owner;const redraw=()=>{if(tabOwner===owner&&options.isActive?.()!==false)renderCommand(panel,(options.getLive?options.getLive():live),roles,options)};
const scroll=panel.scrollTop;panel.classList.remove('news-room');panel.classList.add('readable-monitor');panel.replaceChildren();
const node=(p,t,v,cls)=>{const n=document.createElement(t);n.textContent=String(v??'Unavailable');if(cls)n.className=cls;p.append(n);return n};
const val=v=>v==null||v===''?'Unavailable':String(v),money=v=>typeof v==='number'?new Intl.NumberFormat('en-GB',{style:'currency',currency:'GBP'}).format(v):'Unavailable';
const time=v=>{const d=new Date(v||'');return Number.isFinite(d.getTime())?new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/London',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(d)+' UK':'Unavailable'};
const report=(title,body)=>{const r=node(panel,'div','','v8-record');node(r,'strong',title);if(body)node(r,'p',body);return r};
node(panel,'h2','AI COMMAND CORE');const bar=node(panel,'div','','v8-nav');
for(const [key,label] of [['overview','Overview'],['council','Council'],['activity','Agent feed'],['tasks','Tasks'],['pipeline','Trade journey'],['trades','Trades'],['results','Results'],['lab','Research lab'],['health','System health']]){const b=node(bar,'button',label);b.classList.toggle('active',tab===key);b.onclick=()=>{tab=key;panel.scrollTop=0;renderCommand(panel,(options.getLive?options.getLive():live),roles,options)}}
const links=node(panel,'div','','v8-nav');for(const [url,title] of [['/','Original Hazway Desk'],['/os','Full research & walk-forward']]){const a=node(links,'a',title);a.href=url;a.target='_blank';a.rel='noopener noreferrer';a.style.cssText='color:#9bdef8;padding:5px;font-size:12px'}
if(options.onBack){const b=node(links,'button','Department board');b.onclick=options.onBack}
node(panel,'p',live?(live.replay?'HISTORICAL REPLAY · ':'Real backend snapshot · ')+time(live.server_time):'Live feed unavailable','monitor-meta');
if(live){const rec=live.record||{},p=live.paper||{},agents=live.agents||{},win=typeof rec.win_rate==='number'?(100*rec.win_rate).toFixed(1)+'%':'Unavailable';
if(tab==='overview'){report((live.replay?'HISTORICAL REPLAY':live.market?.open===true?'MARKET OPEN':live.market?.open===false?'MARKET CLOSED':'MARKET UNKNOWN')+' · '+val(live.bias?.bias),live.bias?.why);report('Paper P&L '+money(p.pnl),'Balance '+money(p.balance)+' · 24h '+money(p.today));report('Open calls '+val(rec.open)+' · Win rate '+win,'Recorded closed calls '+val(rec.closed)+' · Total R '+val(rec.total_R));report('Agents running '+Object.values(agents).filter(a=>a.status==='running').length+'/'+Object.keys(agents).length,'Actual backend state');const c=live.councils?.[0];if(c)report('Latest council: '+val(c.verdict),c.headline);for(const e of (live.events||[]).slice(0,6))report((agents[e.agent]?.name||e.agent)+' · '+time(e.t),e.note)}
if(tab==='council'){const all=live.councils||[];if(!all.length)report('No recorded council decisions','The city does not generate votes.');else{const select=document.createElement('select');select.style.cssText='width:100%;padding:8px;background:#11263b;color:#eefaff;border:1px solid #3b5674';const id=c=>[c.t,c.side,c.entry,c.strat].join('|');all.forEach(c=>{const o=document.createElement('option');o.value=id(c);o.textContent=time(c.t)+' · '+val(c.side)+' · '+val(c.verdict);select.append(o)});const c=all.find(v=>id(v)===chosenCouncil)||all[0];select.value=id(c);select.onchange=()=>{chosenCouncil=select.value;renderCommand(panel,(options.getLive?options.getLive():live),roles,options)};panel.append(select);const r=report(val(c.verdict)+' / '+val(c.side)+' @ '+val(c.entry),c.headline);r.firstChild.style.color=c.verdict==='TAKE'?'#72eeb4':c.verdict==='SKIP'?'#ff8c9f':'#fbd189';report('Strategy: '+val(c.strat),'Timeframe '+val(c.tf)+' · Regime '+val(c.regime)+' · Backend support '+val(c.support)+' · Risk '+val(c.risk_pct)+'%');for(const v of c.votes||[]){const row=report((agents[v.agent]?.name||v.agent)+' · '+(v.veto?'VETO':val(v.dir))+' · '+val(v.conf)+'%',v.reason);row.firstChild.style.color=v.veto?'#ff8c9f':v.dir==='BUY'?'#72eeb4':v.dir==='SELL'?'#ff8c9f':'#d5e5f5'}}}
if(tab==='activity'){const feed=live.chat||[];if(!feed.length)report('No recorded activity','Waiting for real agent messages.');for(const e of feed)report((agents[e.agent]?.name||e.agent)+' · '+time(e.t),e.note)}
if(tab==='trades'){const sig=live.signals||[];if(!sig.length)report('No recorded calls');for(const t of sig){const r=report(val(t.symbol)+' '+val(t.side)+' · '+val(t.status),'Entry '+val(t.entry)+' · SL '+val(t.sl)+' · TP1 '+val(t.tp1)+' · TP2 '+val(t.tp2));node(r,'p',val(t.setup)+' · '+time(t.received));const profit=p.by_id?.[t.id];if(typeof profit==='number')node(r,'p','Closed paper result: '+money(profit));if(t.raw_council?.verdict)node(r,'p','Council: '+t.raw_council.verdict);node(r,'p','Recorded stage: '+(['OPEN','TP1'].includes(t.status)?t.status==='TP1'?'TP1 reached / position management':'Open call':val(t.status))+' · Risk '+val(t.risk_pips)+' pips');if(t.review)node(r,'p',t.review)}}
if(tab==='pipeline'){
 const p=tradePipeline(live);report('Real trade journey','Separate recorded stages. Links are shown only when stored council identity matches; unrelated events are not treated as one trade.');
 node(panel,'h3','01 / Waiting setups · '+p.waiting.length);for(const w of p.waiting.slice(0,12))report(val(w.side)+' @ '+val(w.entry),val(w.strat)+' · Until '+time(w.until));if(!p.waiting.length)node(panel,'p','No waiting setup in this snapshot.');
 node(panel,'h3','02 / Council decisions');for(const {c,linked} of p.councils.slice(0,12)){const r=report(val(c.verdict)+' · '+val(c.side)+' @ '+val(c.entry),val(c.strat)+' · '+time(c.t));node(r,'p',val(c.headline));for(const v of c.votes||[])node(r,'p',(agents[v.agent]?.name||v.agent)+' → Council: '+(v.veto?'VETO':val(v.dir))+' · '+val(v.reason));if(linked.length)node(r,'p','Explicitly linked call IDs: '+linked.map(t=>'#'+t.id).join(', '));else node(r,'p','No matching stored call in current window.');if(options.onCouncil){const b=node(r,'button','Watch recorded decision');b.onclick=()=>options.onCouncil(c)}}
 node(panel,'h3','03 / Position management and outcomes');for(const t of p.calls.slice(0,18)){const r=report('#'+val(t.id)+' · '+val(t.side)+' · '+val(t.status),'Entry '+val(t.entry)+' · SL '+val(t.sl)+' · TP1 '+val(t.tp1)+' · TP2 '+val(t.tp2));node(r,'p',time(t.received)+' · '+val(t.setup));const gbp=live.paper?.by_id?.[t.id];if(Number.isFinite(gbp))node(r,'p','Recorded paper result '+money(gbp))}
}
if(tab==='tasks'){
 report('Agent task board','Uses the backend’s reported state. No invented progress percentages or completion times.');
 for(const k of roles.flat()){const a=agents[k],log=live.agent_log?.[k]||[],task=agentTask(live,k),r=report((a?.name||k)+' · '+task.task,task.note||'No reported task');node(r,'p',task.role+' · Last update '+time(a?.last));for(const x of log.slice(0,3))node(r,'p',time(x.t)+' · '+val(x.note)+(x.n>1?' · '+x.n+' reports':''));if(options.onAgent){const b=node(r,'button','Visit agent');b.onclick=()=>options.onAgent(k)}}
}
if(tab==='health'){
 report('Market feed',live.market?.note||'Market status unavailable');const failed=Object.entries(agents).filter(([k])=>['attention','offline','paused'].includes(agentTask(live,k).health)),decisions=Object.entries(agents).filter(([k])=>agentTask(live,k).health==='decision');report('Agent service warnings · '+failed.length,failed.length?'Reported attention, offline or paused states':'No reported service warnings in this snapshot');report('Recorded risk decisions · '+decisions.length,'Deliberate safety blocks are separated from service errors.');for(const [k,a] of decisions)report(a.name||k,agentTask(live,k).note);
 for(const [k,a] of failed)report(a.name||k,val(a.status)+' · '+val(a.note));
 for(const [name,f] of Object.entries(live.feeds||{}))report(name+' · '+val(f.status||f.state),val(f.note||f.error||f.why)+(f.at?' · '+time(f.at):''));
 report('Telegram queue',val(live.telegram?.queued)+' queued · '+val(live.telegram?.note||live.telegram?.status));
 node(panel,'h3','Doctor · recorded fixes');for(const f of (live.doctor||[]).slice(0,15))report(typeof f==='string'?f:val(f.action||f.note||f.fix||f.message),typeof f==='object'?time(f.t||f.at):'');
 if(!(live.doctor||[]).length)node(panel,'p','No doctor fixes recorded.');
}
if(tab==='lab'){
 report('Research & validation','Same records as Hazway OS. Read-only; the city cannot enable a strategy or start a backtest.');
 if(live.replay){report('Live laboratory excluded from replay','Return to live to inspect current research.');}
 else {
  for(const p of ['/api/lab','/api/walkforward'])requestReport(p,redraw);
  const L=cache.get('/api/lab'),W=cache.get('/api/walkforward'),D=existingSystems(L?.data,W?.data),l=L?.data,w=W?.data;
  if(L?.error)report('Lab unavailable',L.error);else if(!l)report('Loading existing research records');else{
   report('Optimizer · '+val(D.combos)+' combinations',val(D.sweeps)+' sweeps · '+val(D.backtests)+' backtests · '+val(D.strategyTests)+' strategy tests');const last=l.lab?.last_sweep;if(last)report('Latest completed optimizer sweep',val(last.tried)+' tested · '+val(last.kept)+' survivors · '+val(last.sec)+' seconds · '+time(last.at));for(const k of ['optimizer','researcher','vault']){const a=agents[k];report((a?.name||k)+' · '+val(a?.status),a?.note||'No current reported activity')}
   report('Strategy lineup · '+val(D.strategies),val(D.qualified)+' qualified · '+D.armed.length+' armed across sessions · Tested '+time(l.tested_at));report('Active session · '+val(l.session),(l.by_session?.[l.session]||[]).join(' · ')||'No armed strategies reported');
   node(panel,'h3','Validation vault');for(const [name,v] of D.vault.slice(0,24))report(name+' · '+(v.pass===true?'PASSED':v.pass===false?'FAILED':'UNKNOWN'),val(v.trades)+' trades · '+val(v.total_R)+'R · '+val(v.years_up)+'/'+val(v.years_active)+' positive periods');
   node(panel,'h3','Strategy research results');for(const r of D.rows.slice(0,20))report(val(r.strategy)+' · '+(r.qualified===true?'QUALIFIED':r.qualified===false?'NOT QUALIFIED':'UNREPORTED'),val(r.trades)+' trades · '+val(r.total_R)+'R · '+(Number.isFinite(r.win_rate)?(r.win_rate*100).toFixed(1)+'% win':'Win rate unavailable'));
   report('Qualification rules',l.rules?.qualify);report('Trade management rules',l.rules?.tp);
  }
  if(W?.error)report('Walk-forward unavailable',W.error);else if(!w)report('Loading walk-forward report');else{if(w.running)report('Walk-forward running',w.progress);if(D.walk){const t=D.walk;report('Stored walk-forward result · '+val(t.R)+'R',val(t.calls)+' trades · '+val(t.up)+'/'+val(t.weeks)+' positive weeks · '+val(t.dd)+'% drawdown · '+(Number.isFinite(t.win)?(t.win*100).toFixed(1)+'% win':'Win rate unavailable'));node(panel,'p','Historical validation, not independently verified live performance.')}else report('No stored walk-forward result')}
 }
}
if(tab==='results'){report('Paper balance '+money(p.balance),'Total paper P&L '+money(p.pnl)+' · Maximum drawdown '+val(p.max_dd_pct)+'%');report('Closed '+val(rec.closed)+' · TP2 '+val(rec.tp2),'BE '+val(rec.be)+' · SL '+val(rec.sl)+' · Recorded win rate '+win);node(panel,'h3','Agent balanced vote accuracy');node(panel,'p','Backend-reviewed votes; shown only when enough winning and losing examples exist. This is not a live trading return.');for(const k of roles.flat()){const a=live.accuracy?.[k];report(agents[k]?.name||k,a&&a.n>0?Math.round(a.right/a.n*100)+'% · '+a.n+' reviewed votes':'Insufficient graded history')}node(panel,'h3','Strategy results');for(const v of rec.by_strategy||[])report(v.strategy,'Calls '+v.calls+' · Total R '+v.R+' · Positive-R outcomes '+v.wins)}
}panel.hidden=false;panel.scrollTop=scroll}
