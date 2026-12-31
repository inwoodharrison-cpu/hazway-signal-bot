/* Trading Coach: a private on-device learning log and blind candle drills.
   Deliberately independent of live orders, Paper.approve, and strategy gates. */
const Coach = (() => {
 const C=CoachCore, KEY='hazviewCoachV1', root=()=>document.querySelector('#coach'), q=(s)=>root()?.querySelector(s);
 const E=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
 const number=(v,d=2)=>C.finite(v)?Number(v).toFixed(d):'—', r=v=>C.finite(v)?(v>0?'+':'')+number(v)+'R':'—';
 const date=t=>C.finite(t)?new Date(Number(t)*1000).toLocaleString('en-GB',{timeZone:'Europe/London',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'—';
 const id=()=>crypto.randomUUID?.()||Date.now().toString(36)+Math.random().toString(36).slice(2);
 const blank=()=>({version:1,entries:[],lessons:{}});
 let coachStyle='scalp',homeRefresh=null; const evidenceBusy=new WeakSet(); let evidenceAt=0;
 let state=blank(),storageError='',tabName='home',draft=null,drill=null,reviewSource='manual',journalSource='all',lessonIndex=0,reviewId=null;
 try{const raw=JSON.parse(localStorage.getItem(KEY)||'null');if(raw?.version===1&&Array.isArray(raw.entries)&&raw.lessons&&typeof raw.lessons==='object')state=raw;}catch{storageError='Stored journal could not be read. Export any new entries before closing.'}
 function persist(next){
  state=next;
  try{localStorage.setItem(KEY,JSON.stringify(state));storageError='';return true;}
  catch{storageError='Could not save on this device. Your current session still has the records; export them before leaving.';return false;}
 }
 function append(entry){
  if(state.entries.some(e=>e.id===entry.id))return storageError?persist(state):true;
  if(state.entries.length>=1000){storageError='Journal is full (1,000 records). Export it before starting a new log.';return false;}
  return persist({...state,entries:[entry,...state.entries]});
 }
 function change(entry){return persist({...state,entries:state.entries.map(e=>e.id===entry.id?entry:e)});}
 function chart(){
  try{const c=cell(),d=c.chart.d;if(c.shown!==c.sym||c.chart.tf!==c.tf||!d?.t?.length)return null;
   const n=Math.min(c.chart.n??d.t.length,d.t.length),through=Rep.on?Rep.t+Rep.tf*60:null;
   const rows=C.decisionRows(d,n,c.tf,through);
   return {sym:c.sym,tf:c.tf,rows,d,n,last:rows.at(-1),dg:MK[c.sym]?.dg??2,spread:sp(c.sym),replay:!!Rep.on};}
  catch{return null;}
 }
 const tabs=[['home','All tools'],['quality','Setup & TP1 coach'],['lots','Lot size calculator'],['plan','Plan a trade'],['practice','Blind practice'],['journal','Trading journal'],['review','Performance review'],['lessons','Learn trading']];
 const toolCards=[
  ['quality','Setup & TP1 coach','Protect the zone and wick, size risk, plan the partial and review verified TP1 evidence.','M4 16l5-5 4 3 7-9M4 20h16M17 5h3v3'],
  ['lots','Lot size calculator','Work out lot size from your stop and risk.','M5 5h14v14H5zM8 8h8M8 12h2m4 0h2m-8 4h2m4 0h2'],
  ['plan','Plan a trade','Set entry, stop and target before the move.','M7 4h10l3 3v13H4V4h3m3 1v4h4V5M8 13h8m-8 4h6'],
  ['practice','Blind practice','Take or pass a historical setup, then reveal the move.','M6 3v18m0-14h4v10H6m8-14v18m0-13h4v7h-4'],
  ['journal','Trading journal','Record and review the decisions you made.','M5 4h14v16H5zM9 4v16m3-11h4m-4 4h4m-4 4h4'],
  ['review','Performance review','See repeated mistakes, outcomes and entry quality.','M4 19V5m0 14h16M7 16l4-5 4 2 5-7'],
  ['lessons','Learn trading','Short questions with explanations on trading fundamentals.','M3 6l9-3 9 3-9 4-9-4zm3 3v6l6 3 6-3V9M21 6v9']
 ];
 function homeHtml(){
  const saved=state.entries.length,learned=C.LESSONS.filter(x=>state.lessons[x.id]?.correct).length;
  return '<div class="cc-home-intro"><div class="cc-kicker">YOUR NEXT SESSION</div><h3>Build a repeatable trading process</h3><p>1. Check the setup and stop. 2. Rehearse the entry. 3. Review the outcome.</p></div><section class="cc-evidence" id="ccPlaybookOverview"><div class="cc-overview-heading"><b>Chart coaching overview</b><label>Style <select id="ccCoachStyle"><option value="scalp">Scalp</option><option value="swing">Swing</option></select></label></div><div id="ccPlaybookReadout"></div><button type="button" class="sec cc-action" id="ccOpenPlaybook">Open this playbook on chart</button></section><section class="cc-evidence" id="ccNextReview"></section><section class="cc-evidence" id="ccTpEvidence"><b>Verified paper TP1 evidence</b><p class="note">Loading recorded Gold Signal Bot evidence…</p></section><div class="cc-tool-grid">'+toolCards.map(([k,title,desc,path])=>'<button type="button" class="cc-tool-card'+(k==='lots'?' cc-highlight':'')+'" data-cc-tab="'+k+'"><span class="cc-tool-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+path+'"/></svg></span><span><b>'+title+'</b><small>'+desc+'</small></span><span class="cc-tool-arrow" aria-hidden="true">›</span></button>').join('')+'</div><div class="cc-home-progress"><span><b>'+saved+'</b> journal records</span><span><b>'+learned+'/'+C.LESSONS.length+'</b> lessons correct</span></div>';
 }
 function bindHome(){
  loadTpEvidence(q('#ccTpEvidence'));
  const select=q('#ccCoachStyle'),box=q('#ccPlaybookReadout'),journal=q('#ccNextReview');
  if(!select||!box)return;
  const existing=typeof Playbook!=='undefined'?Playbook.mode():'off';if(existing==='scalp'||existing==='swing')coachStyle=existing;
  select.value=coachStyle;
  const renderContext=()=>{
   const x=chart(),zone=window.HzZoneContext?.()||{},now=Math.floor(Date.now()/1000);
   if(!x||typeof Playbook==='undefined'){box.textContent='Wait for confirmed chart data.';return;}
   const a=Playbook.observe(x.d,x.tf,{mode:coachStyle,dg:x.dg,sym:x.sym,now,count:x.n,replay:x.replay,through:x.replay?Rep.t+Rep.tf*60:now,zones:zone.zones,zoneCheckedAt:zone.checkedAt});
   box.replaceChildren();const title=document.createElement('h3'),detail=document.createElement('p'),stamp=document.createElement('small');title.textContent=a.state==='ENTER'?'Playbook checklist passed · review only':a.headline||'Wait for a verified setup';detail.textContent=a.looking||'No entry inferred.';stamp.textContent=(x.replay?'Replay context':'Confirmed chart context')+(a.observedThrough?' · '+date(a.observedThrough)+' UK':'')+' · Separate from Scanner trade authority';box.append(title,detail,stamp);
   for(const check of (a.checks||[]).slice(0,5)){const line=document.createElement('p');line.className='cc-caption';line.textContent=(check.ok?'Passed: ':'Not yet: ')+String(check.text||'');box.append(line);}
  };
  select.onchange=()=>{coachStyle=select.value;renderContext()};renderContext();homeRefresh={box,renderContext};
  q('#ccOpenPlaybook').onclick=()=>{if(typeof Playbook==='undefined')return;$('#dlg').close();Playbook.set(coachStyle)};
  const manual=state.entries.filter(e=>e.source==='manual'),stats=C.summarize(manual),pending=manual.filter(e=>e.status==='planned').length;
  journal.innerHTML='<b>Your next practice</b><p>'+E(pending?pending+' planned trade'+(pending===1?'':'s')+' to review before adding new plans.':stats.n?'Review your '+stats.n+' closed journal outcomes and practise one repeated mistake.':'Start by rehearsing a confirmed zone reaction and marking the stop before entry.')+'</p><div class="cc-grid"><div><small>Reviewed closed outcomes</small><strong>'+E(stats.n)+'</strong></div><div><small>Journal net R (manual only)</small><strong>'+E(r(stats.total))+'</strong></div></div><button class="sec cc-action" data-next-coach-tool="'+(pending?'journal':stats.n?'review':'quality')+'">'+(pending?'Review pending plans':stats.n?'Review performance':'Rehearse the next setup')+'</button>';
  journal.querySelector('button').onclick=e=>{tabName=e.currentTarget.dataset.nextCoachTool;reviewId=null;render();$('#dlg').scrollTop=0};
 }
 async function loadTpEvidence(box){
  if(!box||evidenceBusy.has(box))return;evidenceBusy.add(box);evidenceAt=Date.now();const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),10000);
  try{
   const res=await fetch('/api/desk/tracking',{cache:'no-store',credentials:'same-origin',signal:ctl.signal});if(!res.ok)throw Error();
   const data=await res.json(),e=data.tp1_audit;if(!e||!box.isConnected)throw Error();
   const a=e.all_planned||{},b=e.band_100_130||{},fmt=x=>Number.isInteger(x.resolved_tp1)&&x.resolved_tp1>0&&Number.isFinite(x.hit_rate)?number(100*x.hit_rate,1)+'% · '+x.hits+'/'+x.resolved_tp1:'Not enough verified outcomes';
   box.innerHTML='<b>Verified paper TP1 evidence</b><div class="cc-grid"><div><small>All planned first targets</small><strong>'+E(fmt(a))+'</strong></div><div><small>TP1 · 100–130 pips</small><strong>'+E(fmt(b))+'</strong></div></div><p class="cc-caption">Pending '+E(a.pending??'—')+' · unverified '+E(a.unverified??'—')+' · 75–80% is a research goal, not a forecast. Targets vary by strategy; no legacy or broker-fill claims.</p>';
   const study=data.prospective_target_study;
   if(study?.state==='recorded'&&Number.isInteger(study.candidates)&&Number.isInteger(study.entered)){
    const p=document.createElement('p');p.className='cc-caption';p.textContent='Forward research only: '+study.candidates+' observed candidates, '+study.entered+' modeled entries, '+(study.pending||0)+' pending. Kept separate from published TP1 evidence.';box.append(p);
    if(tabName==='quality'){
     for(const v of (study.overview||[])){
      if(!Number.isInteger(v.entered)||v.entered<1||!Number.isInteger(v.tp1_hits))continue;
      const row=document.createElement('div');row.className='cc-line';
      const name=document.createElement('span'),metric=document.createElement('b');
      name.textContent=(v.variant==='baseline'?'Original R-based':v.variant+'-pip TP1')+' · '+v.cap_pips+'p cap';
      metric.textContent=v.tp1_hits+'/'+v.entered+' observed hits · '+v.known_outcomes+' resolved';
      row.append(name,metric);box.append(row);
     }
    }
   }
   if(tabName==='quality'){
    for(const v of (e.strategies||[]).slice(0,12)){
     const row=document.createElement('div');row.className='cc-line';const name=document.createElement('span'),metric=document.createElement('b');name.textContent=v.strategy;metric.textContent=fmt(v.all_planned||{});row.append(name,metric);box.append(row);
    }
   }
   const stamp=document.createElement('small');stamp.textContent='Evidence checked '+new Date().toLocaleTimeString('en-GB',{timeZone:'Europe/London'})+' UK · updates every minute while open';box.append(stamp);
  }catch{if(box.isConnected)box.innerHTML='<b>Verified paper TP1 evidence</b><p class="note">Not enough verified evidence or report unavailable. General win rate is not TP1 hit rate.</p>';}finally{clearTimeout(timer);evidenceBusy.delete(box);}
 }
 function qualityHtml(){
  return '<div class="cc-intro"><h3>Setup &amp; TP1 rehearsal</h3><p>Enter the strategy’s actual zone edge and the rejection wick. No quote or simulated outcome becomes a live trade.</p></div>'+
   '<button class="sec cc-action" id="ccUseSharedZone" type="button">Use current verified scanner zone</button><p id="ccZoneSource" class="cc-caption">Manual practice inputs. Current observations are never used in chart replay.</p>'+
   '<div class="cc-grid"><label class="cc-field">Direction<select name="qualitySide"><option>BUY</option><option>SELL</option></select></label>'+
   field('qualityEntry','Planned entry (gold USD)')+field('qualityDistal','Zone distal / invalidation edge')+field('qualityWick','Protective rejection wick')+field('qualityAtr','ATR (price units)')+field('qualitySpread','Spread (price units)')+field('qualitySlip','Extra slippage/cost buffer (price units)','0')+
   '<label class="cc-field">TP1 distance<select name="qualityTarget"><option value="100">100 pips</option><option value="110">110 pips</option><option value="120" selected>120 pips</option><option value="130">130 pips</option><option value="200">200 pips · comparison</option></select></label><label class="cc-field">Stop cap<select name="qualityCap"><option value="100">100 pips · paper guard</option><option value="150">150 pips · research only</option><option value="200">200 pips · research only</option></select></label></div>'+
   '<section id="ccQualityMath" class="cc-evidence" aria-live="polite"></section><p class="cc-caption">TP1 = chosen 100–130 pip distance; 40% hypothetical partial, runner at 300 pips or cost-adjusted break-even. Gaps and slippage can exceed modeled loss. Check actual broker volume steps before any real partials.</p>'+
   '<section class="cc-evidence" id="ccTpEvidence"><b>Verified paper TP1 evidence</b><p class="note">Loading recorded Gold Signal Bot evidence…</p></section>'+
   '<button type="button" class="sec cc-action" data-cc-tab="practice">Practise without future candles</button>';
 }
 function bindQuality(){
  const input=k=>q('[name="quality'+k+'"]');
  function recalc(){
   const p=C.stopRehearsal({side:input('Side').value,entry:input('Entry').value,distal:input('Distal').value,wick:input('Wick').value,atr:input('Atr').value,spread:input('Spread').value,slip:input('Slip').value,cap:input('Cap').value,tp1Pips:input('Target').value}),box=q('#ccQualityMath');
   if(!p.ok){box.innerHTML='<b>Stop &amp; targets</b><p class="note">'+E(p.error)+'</p>';return;}
   box.innerHTML='<b>'+E(p.withinCap?(p.researchCap?'Research only · geometry fits selected cap':'Geometry fits current stop cap'):'Pass the trade · structural stop is beyond the selected cap')+'</b><div class="cc-grid"><div><small>Protected stop</small><strong>'+number(p.stop)+' · '+number(p.pips,1)+' pips</strong></div><div><small>Clearance beyond wick / edge</small><strong>'+number(p.buffer,2)+' USD</strong></div><div><small>TP1 / TP2</small><strong>'+number(p.tp1)+' / '+number(p.tp2)+'</strong></div><div><small>Cost-adjusted break-even</small><strong>'+number(p.be)+'</strong></div><div><small>TP1 reward / full stop risk</small><strong>'+number(p.firstR)+'R</strong></div><div><small>40% TP1 partial, runner at BE</small><strong>'+number(p.bankedR)+'R modeled</strong></div></div><p class="cc-caption">Never tighten inside a zone just to fit the cap. '+(p.withinCap?'This is a geometry check only; strategy confirmation and market conditions are separate.':'Do not treat this as an entry.')+'</p>';
  }
  root().oninput=recalc;root().onchange=recalc;recalc();
  const btn=q('#ccUseSharedZone');
  btn.disabled=!!chart()?.replay;
  btn.onclick=async()=>{
   if(chart()?.replay)return;btn.disabled=true;const note=q('#ccZoneSource');note.textContent='Checking the same live analysis snapshot as Scanner…';
   try{
    const res=await fetch('/api/desk/shared-plan',{cache:'no-store',credentials:'same-origin'});if(!res.ok)throw Error();const d=await res.json(),z=d.poi;
    if(!btn.isConnected||chart()?.replay)return;
    if(!z||d.state!=='observed'||!Number.isFinite(d.as_of)||Math.abs(Date.now()/1000-d.as_of)>30||!['supply','demand'].includes(z.side)||!Number.isFinite(z.top)||!Number.isFinite(z.bottom))throw Error();
    input('Side').value=z.side==='demand'?'BUY':'SELL';input('Distal').value=z.side==='demand'?z.bottom:z.top;
    const x=chart();if(x?.sym==='XAUUSD'&&x.last){if(input('Entry').value==='')input('Entry').value=number(x.last.c,x.dg);if(input('Spread').value===''&&C.finite(x.spread))input('Spread').value=x.spread;}
    note.textContent='Selected canonical zone · '+d.snapshot_id+' · '+date(d.as_of)+' UK. Check the actual wick and ATR yourself.';recalc();
   }catch{if(btn.isConnected)note.textContent='No fresh verified zone available. Enter educational inputs manually.';}finally{if(btn.isConnected)btn.disabled=!!chart()?.replay;}
  };
  loadTpEvidence(q('#ccTpEvidence'));
 }
 const options=(list,val)=>list.map(x=>'<option'+(x===val?' selected':'')+'>'+E(x)+'</option>').join('');
 const checks=(list,selected,prefix)=>list.map(([key,label])=>'<label class="cc-check"><input type="checkbox" name="'+prefix+'" value="'+key+'"'+((selected||[]).includes(key)?' checked':'')+'> <span>'+E(label)+'</span></label>').join('');
 const field=(name,label,v='',step='any',extra='')=>'<label class="cc-field">'+E(label)+'<input name="'+name+'" type="number" inputmode="decimal" step="'+step+'" value="'+E(v??'')+'" '+extra+'></label>';
 const readChecks=(name)=>[...root().querySelectorAll('input[name="'+name+'"]:checked')].map(e=>e.value);
 function contextLine(x){
  return x?E(x.sym)+' · '+E(tfName(x.tf))+(x.replay?' · chart replay':'')+(x.last?' · closed bar '+E(date(x.last.t)):' · waiting for confirmed candles'):'Waiting for chart data';
 }
 function initDraft(){const x=chart();return {sym:x?.sym||'XAUUSD',tf:x?.tf||15,source:x?.replay?'replay':'manual',decisionBarAt:x?.last?.t??null,entry:x?.last?number(x.last.c,x.dg):'',stop:'',target:'',spread:x?.spread??'',side:'BUY',setup:C.SETUPS[0],account:'',riskPct:'',reason:'',checks:[]};}
 function render(){
  const el=root();if(!el)return;el.oninput=null;el.onchange=null;
  if(tabName==='plan'&&Rep.on&&Rep.play)Rep.pause();
  el.innerHTML='<div class="cc-header"><div><div class="cc-kicker">HAZVIEW</div><h2>Trading coach</h2><small>'+contextLine(chart())+'</small></div>'+(tabName==='home'?'<button type="button" class="q" id="coachClose" aria-label="Close trading coach">Close</button>':'')+'</div>'+
    (tabName==='home'?'':'<nav class="cc-tool-nav" aria-label="Trading coach navigation"><button type="button" class="sec" data-cc-tab="home">‹ All tools</button><label><span class="sr-only">Switch tool</span><select id="coachNav" aria-label="Switch trading coach tool">'+tabs.filter(([k])=>k!=='home').map(([k,t])=>'<option value="'+k+'"'+(k===tabName?' selected':'')+'>'+t+'</option>').join('')+'</select></label><button type="button" class="sec cc-nav-close" id="coachClose" aria-label="Close trading coach">×</button>'+(tabName==='lots'?'<div id="lotMini" class="lot-mini" aria-live="polite">— lots</div>':'')+'</nav>')+
    (storageError?'<p class="cc-warn" role="status">'+E(storageError)+'</p>':'')+
    '<section id="ccBody">'+({home:homeHtml,quality:qualityHtml,lots:()=>CoachLots.html(chart()),plan:planHtml,practice:practiceHtml,journal:journalHtml,review:reviewHtml,lessons:lessonHtml}[tabName])()+'</section>'+
    '<p class="cc-foot">Educational simulation and personal notes only. Never sends an order. Journal stays in this browser; export it to keep a backup.</p>';
  q('#coachClose').onclick=()=>$('#dlg').close();
  root().querySelectorAll('[data-cc-tab]').forEach(b=>b.onclick=()=>{tabName=b.dataset.ccTab;reviewId=null;render();$('#dlg').scrollTop=0});
  const nav=q('#coachNav');if(nav)nav.onchange=()=>{tabName=nav.value;reviewId=null;render();$('#dlg').scrollTop=0};
  ({home:bindHome,quality:bindQuality,lots:()=>CoachLots.bind(root(),render),plan:bindPlan,practice:bindPractice,journal:bindJournal,review:bindReview,lessons:bindLesson}[tabName])();
 }
 function planHtml(){
  draft ||= initDraft();const d=draft,x=chart();
  return '<div class="cc-intro"><h3>Plan before price moves</h3><p>Choose prices, check the idea, then save it. 1R is your planned loss at the stop. Nothing sends an order.</p><p class="note">'+(d.source==='replay'?'Chart replay plan (historical practice, separate from your live/manual record).':'Manual plan.')+(C.finite(d.decisionBarAt)?' Decision candle opened '+E(date(d.decisionBarAt))+' UK.':'')+'</p></div>'+
   '<div class="cc-grid"><label class="cc-field">Market<input disabled value="'+E(d.sym)+' · '+E(tfName(d.tf))+'"></label><label class="cc-field">Side<select name="side"><option'+(d.side==='BUY'?' selected':'')+'>BUY</option><option'+(d.side==='SELL'?' selected':'')+'>SELL</option></select></label><label class="cc-field cc-wide">Setup<select name="setup">'+options(C.SETUPS,d.setup)+'</select></label>'+
   field('entry','Planned entry (mid price)',d.entry)+field('stop','Stop / invalidation',d.stop)+field('target','Target',d.target)+field('spread','Estimated round-trip spread (price units)',d.spread,'any','min="0"')+
   '<button class="sec cc-wide" type="button" id="ccUseClose">Use last confirmed candle / active market</button></div><div id="ccMath" class="cc-metrics"></div>'+
   '<details class="cc-detail"><summary>Optional risk budget</summary><p class="note">Hypothetical risk budget in pounds (£). This is not a broker quantity or guarantee of maximum loss.</p><div class="cc-grid">'+field('account','Account equity (£)',d.account,'any','min="0"')+field('riskPct','Your chosen risk (%)',d.riskPct,'any','min="0" max="100"')+'</div></details><button type="button" class="sec cc-action" id="ccPlanLots">Calculate lot size from this plan</button>'+
   '<h3>Pre-trade checklist <span id="ccCheckCount"></span></h3><div class="cc-checklist">'+checks(C.CHECKS,d.checks,'check')+'</div>'+
   '<label class="cc-field">What is your trigger and what would invalidate the idea?<textarea name="reason" maxlength="1200" placeholder="Example: wait for the next candle after zone rejection; invalidate below the far edge.">'+E(d.reason)+'</textarea></label>'+
   '<button class="go cc-action" type="button" id="ccSavePlan">Save plan to journal</button><p class="cc-msg" id="ccMsg" role="status"></p>';
 }
 function bindPlan(){
  const d=draft;
  function sync(){
   for(const k of ['side','setup','entry','stop','target','spread','account','riskPct','reason'])d[k]=q('[name="'+k+'"]').value;
   d.checks=readChecks('check');q('#ccCheckCount').textContent=d.checks.length+'/'+C.CHECKS.length+' recorded';
   const p=C.plan(d),box=q('#ccMath');
   if(!p.ok){box.innerHTML='<p class="note">'+E(p.error)+'</p>';return;}
   const breakEven=p.breakEven!=null?number(p.breakEven*100,1)+'%':'No positive net target';
   box.innerHTML='<div><small>Gross reward/risk</small><b>'+number(p.rr)+'R</b></div><div><small>After assumed spread</small><b>'+number(p.netRR)+'R</b></div><div><small>Stop distance'+(d.sym==='XAUUSD'?' / gold pips':'')+'</small><b>'+number(p.risk)+(d.sym==='XAUUSD'?' / '+number(p.risk/.1,1):'')+'</b></div><div><small>Break-even win rate¹</small><b>'+breakEven+'</b></div>'+(p.budget!=null?'<div><small>Example risk budget</small><b>£'+number(p.budget)+'</b></div>':'')+'<small class="cc-wide">¹ If every win/loss hits these same levels. No slippage, gaps, commission or partials included.</small>';
  }
  root().oninput=sync;root().onchange=sync;sync();
  q('#ccUseClose').onclick=()=>{const x=chart();if(!x?.last){q('#ccMsg').textContent='No confirmed candle available. Wait for prices to load.';return;}const changed=!C.samePlanContext(d,x);draft={...d,sym:x.sym,tf:x.tf,source:x.replay?'replay':'manual',decisionBarAt:x.last.t,entry:number(x.last.c,x.dg),spread:x.spread,stop:changed?'':d.stop,target:changed?'':d.target,reason:changed?'':d.reason,checks:changed?[]:d.checks};render();};
  q('#ccPlanLots').onclick=()=>{sync();const dir=d.side==='BUY'?1:-1;if(!C.finite(d.entry)||!C.finite(d.stop)||+d.entry<=0||+d.stop<=0||dir*(d.entry-d.stop)<=0||!C.finite(d.spread)||+d.spread<0){q('#ccMsg').textContent='Enter a valid entry and stop on the correct side, and a spread estimate.';return;}CoachLots.fromPlan(d);tabName='lots';render();$('#dlg').scrollTop=0;};
  q('#ccSavePlan').onclick=()=>{sync();const x=chart();if((Rep.on&&!x)||d.sym!==cell()?.sym||d.tf!==cell()?.tf||!C.samePlanContext(d,x)){q('#ccMsg').textContent='Chart context changed. Use last confirmed candle / active market to refresh the plan before saving.';return;}const p=C.plan(d);if(!p.ok){q('#ccMsg').textContent=p.error;return;}if(!d.reason.trim()){q('#ccMsg').textContent='Write your reason or invalidation before saving.';return;}
   const e={id:id(),source:d.source,status:'planned',at:Date.now()/1000,decisionBarAt:d.decisionBarAt,sym:d.sym,tf:d.tf,side:d.side,setup:d.setup,entry:+d.entry,stop:+d.stop,target:+d.target,spread:+d.spread,plannedRR:p.netRR,reason:d.reason.trim(),checks:d.checks.slice(),r:null,mistakes:[]};
   const ok=append(e);if(!ok&&!state.entries.some(x=>x.id===e.id)){q('#ccMsg').textContent=storageError;return;}draft=initDraft();tabName='journal';journalSource=e.source;reviewId=e.id;render();
  };
 }
 function makeDrill(){
  const x=chart();if(!x?.d||!x.last)return {error:'Wait for confirmed chart candles to load.'};
  if(x.replay)return {error:'Exit the main chart replay first. This is an independent blind drill.'};
  const avoid=state.entries.filter(e=>e.source==='drill'&&e.sym===x.sym&&e.tf===x.tf).map(e=>e.scenarioAt);
  const s=C.scenario(x.d,x.n,x.tf,Math.random,36,12,avoid);
  if(!s)return {error:'Not enough unused contiguous confirmed candles on this timeframe. Try 1m, 5m or 15m, or load more history.'};
  return {...s,id:id(),sym:x.sym,tf:x.tf,dg:x.dg,spread:x.spread,side:'BUY',setup:C.SETUPS[0],reason:'',stop:'',target:'',revealed:0,trade:null,passed:false,recorded:false};
 }
 function candleSvg(d){
  const bars=d.context.concat(d.future.slice(0,d.revealed)),W=580,H=218,pad=12,right=62,lo=Math.min(...bars.map(b=>b.l)),hi=Math.max(...bars.map(b=>b.h)),range=hi-lo||1;
  const X=i=>pad+(i+.5)*(W-right-pad)/48,Y=v=>pad+(hi-v)/range*(H-2*pad),w=Math.max(2,(W-right-pad)/48*.57);
  const candles=bars.map((b,i)=>{const color=b.c>=b.o?'#089981':'#f23645',y=Math.min(Y(b.o),Y(b.c)),h=Math.max(1,Math.abs(Y(b.o)-Y(b.c)));return '<path stroke="'+color+'" stroke-width="1" d="M'+X(i)+' '+Y(b.h)+'V'+Y(b.l)+'"/><rect x="'+(X(i)-w/2)+'" y="'+y+'" width="'+w+'" height="'+h+'" fill="'+color+'"/>';}).join('');
  let lines='';for(let i=0;i<5;i++){const v=lo+range*i/4,y=Y(v);lines+='<path d="M0 '+y+'H'+(W-right)+'" stroke="var(--ln)" stroke-width=".7"/><text x="'+(W-right+4)+'" y="'+(y+4)+'" fill="currentColor" font-size="11">'+number(v,d.dg)+'</text>';}
  if(d.trade?.ok&&!d.trade.cancelled){for(const [v,label,color] of [[d.trade.stop,'SL','#f23645'],[d.trade.target,'TP','#089981'],[d.trade.entryMid,'Entry','#9aa4b5']])if(v>=lo&&v<=hi)lines+='<path d="M'+X(35)+' '+Y(v)+'H'+(W-right)+'" stroke="'+color+'" stroke-dasharray="4 4"/><text x="'+(X(35)+2)+'" y="'+(Y(v)-3)+'" fill="'+color+'" font-size="10">'+label+'</text>';}
  return '<svg class="cc-candles" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Historical practice chart: '+bars.length+' revealed candles, future candles hidden">'+lines+'<path d="M'+(X(35)+(X(36)-X(35))/2)+' 0V'+H+'" stroke="var(--acc)" stroke-dasharray="3 4"/>'+candles+'</svg>';
 }
 function practiceHtml(){
  if(!drill)return '<div class="cc-intro"><h3>Blind candle practice</h3><p>Random historical setup from the current chart. Only confirmed earlier candles are shown. Decide buy, sell or pass, then reveal the next 12 candles one at a time.</p></div><button class="go cc-action" id="ccNewDrill">Start a drill</button><p class="note">Entry uses the next candle open with assumed spread. Both stop and target in a candle? Stop first. No broker orders, no live P&amp;L.</p>';
  if(drill.error)return '<p class="cc-warn">'+E(drill.error)+'</p><button class="go cc-action" id="ccNewDrill">Try again</button>';
  const d=drill,done=d.passed||!!d.trade?.result||d.trade?.cancelled,locked=!!d.trade||d.passed;
  const outcome=d.trade?.result;
  return '<div class="cc-intro"><h3>'+E(d.sym)+' · '+E(tfName(d.tf))+' blind drill</h3><p>'+(!locked?'Date hidden until you commit. Decide from the candles only.':'Decision locked. '+d.revealed+'/'+d.horizon+' future candles revealed.')+'</p></div>'+candleSvg(d)+
   '<p class="cc-caption">Last decision close '+number(d.context.at(-1).c,d.dg)+' · '+d.context.length+' confirmed candles'+(locked?' · '+E(date(d.at))+' UK':'')+'</p>'+
   (!locked?'<div class="cc-grid"><label class="cc-field">Decision<select name="drillSide"><option'+(d.side==='BUY'?' selected':'')+'>BUY</option><option'+(d.side==='SELL'?' selected':'')+'>SELL</option></select></label><label class="cc-field">Setup<select name="drillSetup">'+options(C.SETUPS,d.setup)+'</select></label>'+field('drillStop','Stop level (chart price)',d.stop)+field('drillTarget','Target level (chart price)',d.target)+'</div><label class="cc-field">Reason (or why you will pass)<textarea name="drillReason" maxlength="1200" placeholder="Zone, trigger, invalidation…">'+E(d.reason)+'</textarea></label><p class="note">Spread assumption '+number(d.spread,d.dg)+'. Entry is not the decision close: it is the next candle open.</p><div class="cc-actions"><button class="go" id="ccLock">Lock trade decision</button><button class="sec" id="ccPass">Pass</button></div><p class="cc-msg" id="ccMsg" role="status"></p>':
    '<div class="cc-outcome"><b>'+(d.passed?'Passed setup (no simulated trade)':d.trade.cancelled?'No fill':outcome?r(outcome.r)+' · '+E(outcome.why):d.revealed?'Trade still open':'Ready to reveal the next candle')+'</b><p>'+E(d.reason)+'</p>'+(d.trade?.cancelled?'<p>'+E(d.trade.why)+'</p>':!d.passed&&d.revealed?'<small>Simulated fill '+number(d.trade.entry,d.dg)+' · planned SL '+number(d.trade.stop,d.dg)+' · TP '+number(d.trade.target,d.dg)+'</small>':'')+'</div>'+
    (d.revealed<d.horizon&&!d.trade?.result&&!d.trade?.cancelled?'<button class="go cc-action" id="ccNext">Reveal next candle</button>':'')+
    (done?'<div class="cc-actions"><button class="sec" id="ccReviewDrill">Review decision</button><button class="go" id="ccNewDrill">Next blind drill</button></div>':''));
 }
 function saveDrill(){
  const d=drill;if(d.recorded)return;
  const result=d.trade?.result;
  const entry={id:d.id,source:'drill',status:d.passed?'passed':d.trade?.cancelled?'cancelled':'closed',at:Date.now()/1000,scenarioAt:d.at,sym:d.sym,tf:d.tf,side:d.passed?'PASS':d.side,setup:d.setup,reason:d.reason,checks:[],r:result?.r??null,exitReason:result?.why||d.trade?.why||'No trade',entry:d.trade?.entry??null,stop:C.finite(d.stop)?+d.stop:null,target:C.finite(d.target)?+d.target:null,spread:d.spread,mistakes:[]};
  d.recorded=append(entry);
 }
 function bindPractice(){
  q('#ccNewDrill')?.addEventListener('click',()=>{drill=makeDrill();render()});
  if(!drill||drill.error)return;
  const d=drill,read=()=>{d.side=q('[name=drillSide]').value;d.setup=q('[name=drillSetup]').value;d.stop=q('[name=drillStop]').value;d.target=q('[name=drillTarget]').value;d.reason=q('[name=drillReason]').value.trim();};
  if(q('#ccLock')){
   root().oninput=read;root().onchange=read;
   q('#ccLock').onclick=()=>{read();if(!d.reason){q('#ccMsg').textContent='Record your reason before locking the decision.';return;}const t=C.lock({side:d.side,entry:d.context.at(-1).c,stop:d.stop,target:d.target,spread:d.spread},d.future[0]);if(!t.ok){q('#ccMsg').textContent=t.error;return;}d.trade=t;if(t.cancelled){d.revealed=1;saveDrill();}render();};
   q('#ccPass').onclick=()=>{read();if(!d.reason){q('#ccMsg').textContent='Record why you are passing.';return;}d.passed=true;saveDrill();render();};
  }
  q('#ccNext')?.addEventListener('click',()=>{if(d.revealed>=d.horizon)return;const b=d.future[d.revealed++];if(!d.passed){d.trade=C.advance(d.trade,b,d.revealed===d.horizon);if(d.trade.result)saveDrill();}render();});
  q('#ccReviewDrill')?.addEventListener('click',()=>{if(!d.recorded)saveDrill();tabName='journal';journalSource='drill';reviewId=d.id;render()});
 }
 const sourceName=s=>({manual:'Your plans',replay:'Chart replay plans',drill:'Blind drills',scanner:'Scanner paper'})[s]||s;
 function entryHtml(e){
  const selected=reviewId===e.id;
  return '<article class="cc-entry"><button class="cc-entry-head" type="button" data-entry="'+E(e.id)+'" aria-expanded="'+selected+'"><span><b>'+E(e.sym)+' · '+E(e.side)+' · '+E(e.setup)+'</b><small>'+sourceName(e.source)+' · '+E(date(e.at))+' UK</small></span><span><b>'+ (C.finite(e.r)?r(e.r):E(e.status))+'</b><small>'+ (e.followed==='yes'?'Followed plan':e.followed==='no'?'Rule breach':'Review')+'</small></span></button>'+
  (selected?'<div class="cc-entry-detail"><p><b>Original decision:</b> '+E(e.reason||'No pre-entry reason was recorded (imported result).')+'</p><p class="note">'+(C.finite(e.entry)?'Entry '+number(e.entry)+' · SL '+number(e.stop)+' · TP '+number(e.target)+' · ':'')+E(e.exitReason||'')+'</p>'+
  (['manual','replay'].includes(e.source)?(e.source==='manual'?'<button type="button" class="sec cc-action" id="ccPlotPlan">Plot saved plan on chart (no order)</button><p class="note">Recorded before outcome: ':'<p class="note">Historical replay decision, not an independent blind test. Decision candle opened '+E(date(e.decisionBarAt))+' UK. Checklist: ')+(e.checks||[]).length+'/'+C.CHECKS.length+' checklist items · assumed reward/risk '+number(e.plannedRR)+'R</p><label class="cc-field">'+(e.source==='replay'?'Simulated':'Actual')+' closed result (R, including costs)<input type="number" step="any" name="reviewR" value="'+E(e.r??'')+'" placeholder="Leave blank if still open"></label><label class="cc-check"><input type="checkbox" name="reviewNoFill"'+(e.status==='passed'?' checked':'')+'> No trade taken (passed or cancelled)</label><div class="cc-grid">'+field('actualEntry',(e.source==='replay'?'Simulated':'Actual')+' entry fill (optional)',e.actualEntry??'','any','min="0"')+field('actualExit',(e.source==='replay'?'Simulated':'Actual')+' exit fill (optional)',e.actualExit??'','any','min="0"')+'</div><p class="note">'+(C.entryOffset(e)?'Entry offset: '+number(C.entryOffset(e).delta)+' price units '+(C.entryOffset(e).delta>0?'adverse':'relative to plan')+' ('+r(C.entryOffset(e).r)+'). ':'')+'Entry comparison includes spread because the plan uses chart mid price. Enter net R yourself for partial exits.</p>':'')+
  '<label class="cc-field">Did you follow your rules?<select name="followed"><option value=""'+(!e.followed?' selected':'')+'>Not assessed</option><option value="yes"'+(e.followed==='yes'?' selected':'')+'>Yes</option><option value="no"'+(e.followed==='no'?' selected':'')+'>No</option></select></label>'+
  '<h4>What went wrong? (optional)</h4><div class="cc-checklist">'+checks(C.MISTAKES,e.mistakes,'mistake')+'</div><label class="cc-field">Lesson for next time<textarea name="reviewNote" maxlength="1200">'+E(e.review||'')+'</textarea></label><button class="go cc-action" id="ccSaveReview">Save review</button><p id="ccMsg" class="cc-msg" role="status"></p></div>':'')+'</article>';
 }
 function journalHtml(){
  const a=state.entries.filter(e=>journalSource==='all'||e.source===journalSource);
  return '<div class="cc-intro"><h3>Decision journal</h3><p>Record the process separately from the result. Import scanner paper history only if you want to review those setups; it is not your manual trading history.</p></div><div class="cc-actions"><button class="sec" id="ccImport">Import closed scanner paper trades</button><button class="sec" id="ccExport">Export journal JSON</button><button type="button" class="sec" id="ccRestore">Restore journal backup</button><input type="file" id="ccRestoreFile" accept=".json,application/json" hidden></div><p class="cc-msg" id="ccMsgTop" role="status"></p>'+
   '<label class="cc-field">Records<select id="ccJournalSource"><option value="all">All sources</option>'+['manual','replay','drill','scanner'].map(k=>'<option value="'+k+'"'+(journalSource===k?' selected':'')+'>'+sourceName(k)+'</option>').join('')+'</select></label>'+
   (a.length?a.map(entryHtml).join(''):'<p class="note">No entries yet. Save a plan or complete a blind drill to start.</p>');
 }
 async function importScanner(){
  const x=chart();if(!x)return 'Select a market first.';
  const response=await fetch('/api/chart-trades?sym='+encodeURIComponent(x.sym),{cache:'no-store',credentials:'same-origin'});
  if(!response.ok)throw Error('Could not read scanner paper history.');
  const data=await response.json();if(data.positions_private!==false)throw Error('Sign in as the owner to import scanner paper history.');
  const known=new Set(state.entries.map(e=>e.id)),add=[];
  for(const t of data.trades||[]){const key='scanner:'+x.sym+':'+t.id;if(t.id==null||known.has(key)||t.status==='OPEN'||!C.finite(t.closed_at)||!C.finite(t.auto_r)||!['BUY','SELL'].includes(t.side))continue;
   known.add(key);add.push({id:key,source:'scanner',status:'closed',sym:x.sym,tf:null,side:t.side,setup:String(t.setup||'Scanner setup').slice(0,150),at:Number(t.opened)||Number(t.closed_at),closedAt:Number(t.closed_at),entry:C.finite(t.entry)?+t.entry:null,stop:C.finite(t.sl)?+t.sl:null,target:C.finite(t.tp1)?+t.tp1:null,r:+t.auto_r,exitReason:String(t.status),checks:[],mistakes:[],reason:''});}
  if(!add.length)return 'No new closed paper trades to import for '+x.sym+'.';
  if(add.length+state.entries.length>1000)return 'Journal capacity reached; export first.';
  if(!persist({...state,entries:[...add,...state.entries]}))return storageError;
  journalSource='scanner';return 'Imported '+add.length+' recorded paper trades. No open positions or real money imported.';
 }
 function bindJournal(){
  q('#ccJournalSource').value=journalSource;q('#ccJournalSource').onchange=e=>{journalSource=e.target.value;reviewId=null;render()};
  root().querySelectorAll('[data-entry]').forEach(b=>b.onclick=()=>{reviewId=reviewId===b.dataset.entry?null:b.dataset.entry;render()});
  q('#ccPlotPlan')?.addEventListener('click',()=>{
   const e=state.entries.find(x=>x.id===reviewId),x=chart(),p=C.plan(e||{});
   if(!x?.last||!p.ok||e.sym!==x.sym){q('#ccMsg').textContent='Open '+(e?.sym||'the planned market')+' with confirmed candles first.';return;}
   if(x.replay){q('#ccMsg').textContent='End chart replay before plotting a saved plan.';return;}
   const c=cell(),t=x.last.t,t2=c.chart.tOf(c.chart.idx(t)+24);
   const existing=(Draw.everything()[e.sym]||[]).find(z=>z.by==='coach'&&z.tag===e.id);
   if(!existing)Draw.add(e.sym,e.side==='BUY'?'long':'short',[{t,p:e.entry},{t:t2,p:e.stop},{t:t2,p:e.target}],{by:'coach',tag:e.id,text:'Journal plan (not an order)'});
   $('#dlg').close();view('chart');toast(existing?'Saved plan is already plotted.':'Journal plan plotted. No order placed.');
  });
  q('#ccSaveReview')?.addEventListener('click',()=>{const e=state.entries.find(x=>x.id===reviewId);if(!e)return;let out={...e,followed:q('[name=followed]').value,mistakes:readChecks('mistake'),review:q('[name=reviewNote]').value.trim(),reviewedAt:Date.now()/1000};
   if(['manual','replay'].includes(e.source)){const v=q('[name=reviewR]').value;if(v!==''&&!C.finite(v)){q('#ccMsg').textContent='Enter a numeric R result.';return;}const passed=q('[name=reviewNoFill]').checked;if(passed&&v!==''){q('#ccMsg').textContent='A passed setup cannot have a realised R result. Clear the result.';return;}
    for(const k of ['actualEntry','actualExit']){const raw=q('[name='+k+']').value;if(raw!==''&&(!C.finite(raw)||+raw<=0)){q('#ccMsg').textContent='Fill prices must be positive numbers.';return;}out[k]=raw!==''?+raw:null;}
    if(passed&&(out.actualEntry!=null||out.actualExit!=null)){q('#ccMsg').textContent='A passed setup cannot have fill prices.';return;}
    out.r=v===''?null:Number(v);out.status=passed?'passed':v===''?'planned':'closed';}
   const ok=change(out);render();q('#ccMsg').textContent=ok?'Review saved.':'Not saved on device. Export the current journal.';});
  q('#ccImport').onclick=async()=>{const b=q('#ccImport');b.disabled=true;q('#ccMsgTop').textContent='Reading recorded scanner paper trades…';try{const msg=await importScanner();if(root()&&tabName==='journal'){render();q('#ccMsgTop').textContent=msg;}}catch(e){if(q('#ccMsgTop'))q('#ccMsgTop').textContent=e.message;}finally{if(b.isConnected)b.disabled=false;}};
  q('#ccRestore').onclick=()=>q('#ccRestoreFile').click();
  q('#ccRestoreFile').onchange=async e=>{const f=e.target.files?.[0];if(!f)return;try{
   if(f.size>3000000)throw Error('Backup is too large.');const data=JSON.parse(await f.text());
   if(data.version!==1||!Array.isArray(data.entries)||data.entries.length>1000)throw Error('Not a HazView coach backup.');
   const known=new Set(state.entries.map(x=>x.id)),add=[];
   for(const v of data.entries){
    if(!v||typeof v.id!=='string'||v.id.length>200||!['manual','replay','drill','scanner'].includes(v.source)||!['planned','closed','passed','cancelled'].includes(v.status)||!['BUY','SELL','PASS'].includes(v.side)||!Object.hasOwn(MK,v.sym)||!C.finite(v.at)||(v.r!==null&&v.r!==undefined&&!C.finite(v.r)))throw Error('Invalid record in backup.');
    if(v.source==='replay'&&(!C.finite(v.decisionBarAt)||+v.decisionBarAt<=0))throw Error('Replay plan is missing its decision candle.');
    if(known.has(v.id))continue;
    const clean={id:v.id,source:v.source,status:v.status,sym:v.sym,side:v.side,at:+v.at,tf:C.finite(v.tf)?+v.tf:null,setup:String(v.setup||'Other').slice(0,150),r:C.finite(v.r)?+v.r:null,reason:String(v.reason||'').slice(0,1200),review:String(v.review||'').slice(0,1200),exitReason:String(v.exitReason||'').slice(0,300),followed:['yes','no'].includes(v.followed)?v.followed:'',checks:C.CHECKS.filter(x=>Array.isArray(v.checks)&&v.checks.includes(x[0])).map(x=>x[0]),mistakes:C.MISTAKES.filter(x=>Array.isArray(v.mistakes)&&v.mistakes.includes(x[0])).map(x=>x[0])};
    for(const k of ['entry','stop','target','spread','plannedRR','scenarioAt','decisionBarAt','closedAt','reviewedAt','actualEntry','actualExit'])if(C.finite(v[k]))clean[k]=+v[k];known.add(v.id);add.push(clean);
   }
   if(add.length+state.entries.length>1000)throw Error('Backup would exceed the 1,000-record limit.');
   const lessons={...state.lessons};for(const l of C.LESSONS){const v=data.lessons?.[l.id];if(typeof v?.correct==='boolean'&&C.finite(v.at)&&(!lessons[l.id]||v.at>lessons[l.id].at))lessons[l.id]={correct:v.correct,at:+v.at};}
   const ok=persist({...state,entries:[...add,...state.entries],lessons});journalSource='all';render();q('#ccMsgTop').textContent=ok?'Restored '+add.length+' new records; existing records kept.':storageError;
  }catch(err){if(q('#ccMsgTop'))q('#ccMsgTop').textContent=err.message;}};
  q('#ccExport').onclick=()=>{const url=URL.createObjectURL(new Blob([JSON.stringify({...state,exportedAt:new Date().toISOString()},null,2)],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download='hazview-trading-journal.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
 }
 function reviewHtml(){
  const a=state.entries.filter(e=>e.source===reviewSource),s=C.summarize(a),top=s.mistakes[0],focus=top?C.MISTAKES.find(x=>x[0]===top[0])?.[1]:'Record your reasons, then review one repeated mistake.';
  const stats=[['Closed outcomes',s.n],['Win rate',s.winRate==null?'—':number(s.winRate*100,1)+'%'],['Average outcome',r(s.avg)],['Total',s.n?r(s.total):'—'],['Rule adherence',s.reviewed?number(s.followed/s.reviewed*100,0)+'%':'—'],['Reviewed decisions',s.reviewed],['Passed setups',s.passed],['Plans pending',s.pending],['Excluded outcome records',s.excludedOutcome]];
  return '<div class="cc-intro"><h3>Review your process</h3><p>Manual, chart replay, blind drill and scanner results stay separate. Older plans without chart provenance remain as originally recorded. A profitable rule breach is still a rule breach.</p></div><label class="cc-field">Review source<select id="ccReviewSource">'+['manual','replay','drill','scanner'].map(k=>'<option value="'+k+'"'+(k===reviewSource?' selected':'')+'>'+sourceName(k)+'</option>').join('')+'</select></label><div class="cc-metrics">'+stats.map(([k,v])=>'<div><small>'+E(k)+'</small><b>'+E(v)+'</b></div>').join('')+'</div>'+
   '<p class="note">'+(s.n<20?'Small sample: do not infer a reliable edge from '+s.n+' closed results.':'Descriptive results only, not a validated strategy or future win-rate prediction.')+' Break-even trades are included in total closed results. Only explicit closed records with numeric R enter performance; inconsistent records are retained but excluded.</p>'+
   '<div class="cc-focus"><small>NEXT PRACTICE FOCUS</small><h3>'+E(focus)+'</h3><p>'+ (top?'You tagged this '+top[1]+' time'+(top[1]===1?'':'s')+'. Practise addressing it on a blind drill, then review your decision.':'No mistake tags recorded for this source yet.')+'</p></div>'+
   '<h3>Entry execution</h3><p class="note">'+(s.offsetN?'Average signed entry offset: '+r(s.offsetAvg)+' of planned risk across '+s.offsetN+(reviewSource==='replay'?' simulated fills.':' manual fills.')+' Positive means a worse entry than planned; this includes spread.':reviewSource==='replay'?'Record simulated fills in replay reviews to compare them with your plan.':'Record actual entry fills in manual reviews to compare them with your original planned prices.')+'</p><h3>Most frequent mistakes</h3>'+(s.mistakes.length?s.mistakes.map(([k,n])=>'<div class="cc-line"><span>'+E(C.MISTAKES.find(x=>x[0]===k)[1])+'</span><b>'+n+'</b></div>').join(''):'<p class="note">Add mistake tags when reviewing an entry.</p>')+
   '<h3>By setup</h3>'+(s.by.length?s.by.map(x=>'<div class="cc-line"><span>'+E(x.setup)+' <small>'+x.n+' closed</small></span><b>'+r(x.avg)+' avg</b></div>').join(''):'<p class="note">No closed outcomes to compare.</p>')+'<button class="sec cc-action" id="ccTrain">Practise another decision</button>';
 }
 function bindReview(){q('#ccReviewSource').onchange=e=>{reviewSource=e.target.value;render()};q('#ccTrain').onclick=()=>{tabName='practice';if(!drill||drill.recorded||drill.error)drill=null;render()};}
 function lessonHtml(){
  const l=C.LESSONS[lessonIndex],answered=state.lessons[l.id],n=C.LESSONS.filter(x=>state.lessons[x.id]?.correct===true).length;
  return '<div class="cc-intro"><h3>Trading foundations</h3><p>'+n+'/'+C.LESSONS.length+' concepts answered correctly. Revisit any lesson; these are educational scenarios, not signals.</p></div><label class="cc-field">Topic<select id="ccLesson">'+C.LESSONS.map((x,i)=>'<option value="'+i+'"'+(i===lessonIndex?' selected':'')+'>'+E(x.title)+'</option>').join('')+'</select></label><div class="cc-focus"><small>QUESTION '+(lessonIndex+1)+' OF '+C.LESSONS.length+'</small><h3>'+E(l.q)+'</h3></div><div class="cc-quiz">'+l.a.map((a,i)=>'<button type="button" class="sec" data-answer="'+i+'">'+E(a)+'</button>').join('')+'</div>'+(answered?'<p class="cc-outcome"><b>'+(answered.correct?'Correct':'Not quite')+'</b> '+E(l.why)+'</p>':'')+
  '<div class="cc-actions"><button class="sec" id="ccPrev" '+(!lessonIndex?'disabled':'')+'>Previous</button><button class="go" id="ccNextLesson" '+(lessonIndex===C.LESSONS.length-1?'disabled':'')+'>Next lesson</button></div><p class="note">Further reading: <a href="https://www.cmegroup.com/education/courses/trade-and-risk-management/proper-position-size" target="_blank" rel="noopener noreferrer">CME risk and position sizing</a> · <a href="https://www.fca.org.uk/firms/contract-for-differences" target="_blank" rel="noopener noreferrer">FCA CFD risk information</a>.</p>';
 }
 function bindLesson(){q('#ccLesson').onchange=e=>{lessonIndex=+e.target.value;render()};root().querySelectorAll('[data-answer]').forEach(b=>b.onclick=()=>{const l=C.LESSONS[lessonIndex];persist({...state,lessons:{...state.lessons,[l.id]:{correct:+b.dataset.answer===l.correct,at:Date.now()/1000}}});render()});q('#ccPrev').onclick=()=>{lessonIndex=Math.max(0,lessonIndex-1);render()};q('#ccNextLesson').onclick=()=>{lessonIndex=Math.min(C.LESSONS.length-1,lessonIndex+1);render()};}
 function coachTick(force=false){
  const dialog=document.querySelector('#dlg');if(document.hidden||!dialog?.open||!root()?.isConnected)return;
  if(tabName==='home'&&homeRefresh?.box?.isConnected){homeRefresh.renderContext();const label=q('.cc-header small');if(label)label.innerHTML=contextLine(chart());}
  const box=q('#ccTpEvidence');if(box&&(force||Date.now()-evidenceAt>=60000))loadTpEvidence(box);
 }
 setInterval(coachTick,5000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)coachTick(true)});
 function open(which='home'){
  tabName=tabs.some(t=>t[0]===which)?which:'home';reviewId=null;dlg('<div id="coach"></div>');render();
 }
 return {open};
})();
