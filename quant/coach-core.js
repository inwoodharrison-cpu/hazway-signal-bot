/* Educational, read-only trading practice. No broker, paper account or signal calls. */
(function(root,factory){
 const api=factory(); if(typeof module==='object'&&module.exports)module.exports=api;else root.CoachCore=api;
})(typeof self!=='undefined'?self:this,function(){
 const finite=x=>(typeof x==='number'||(typeof x==='string'&&/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(x.trim())))&&Number.isFinite(Number(x));
 const CHECKS=[['context','Higher-timeframe direction / range identified'],['level','Specific zone or structure level identified'],['trigger','Confirmed entry trigger, not just a moving candle'],['sweep','Liquidity sweep or failed breakout considered'],['stop','Invalidation beyond structure, not an arbitrary stop'],['target','Target and nearby opposing levels checked'],['cost','Spread, news and trading session checked'],['risk','Risk budget decided before entry']];
 const MISTAKES=[['chase','Chased the move / late entry'],['early','Entered before confirmation'],['sweep','Mistook a sweep for a breakout'],['stop','Stop inside the zone / moved stop'],['exit','Exited outside the plan'],['size','Risk or size inconsistent'],['news','Ignored news / spread'],['overtrade','Overtraded / emotional decision']];
 const SETUPS=['Zone reaction','Break and retest','Liquidity sweep reversal','Trend pullback','Range breakout','Other'];
 function plan(p){
  const {side}=p;if(!['BUY','SELL'].includes(side))return {ok:false,error:'Choose buy or sell.'};
  if(![p.entry,p.stop,p.target,p.spread].every(finite))return {ok:false,error:'Enter valid prices and cost assumption.'};
  const [e,s,t,spread]=[p.entry,p.stop,p.target,p.spread].map(Number), dir=side==='BUY'?1:-1;
  if(Math.min(e,s,t)<=0||spread<0||dir*(e-s)<=0||dir*(t-e)<=0)return {ok:false,error:'Stop and target must be on opposite, correct sides of entry.'};
  const risk=dir*(e-s), reward=dir*(t-e), netRisk=risk+spread, netReward=reward-spread;
  return {ok:true,risk,reward,rr:reward/risk,netRisk,netReward,netRR:netReward/netRisk,breakEven:netReward>0?netRisk/(netRisk+netReward):null,
   budget:finite(p.account)&&finite(p.riskPct)&&+p.account>0&&+p.riskPct>=0&&+p.riskPct<=100?+p.account*+p.riskPct/100:null};
 }
 // Risk-budget sizing for linear CFDs or a broker-supplied loss tick value.
 // All costs are explicit assumptions. Volume is aligned DOWN on the broker
 // minimum + increment grid; below-minimum risk never rounds up.
 function lotSize(p){
  const positive=x=>finite(x)&&+x>0, nonneg=x=>finite(x)&&+x>=0;
  if(!positive(p.equity)||!positive(p.riskPct)||+p.riskPct>100)return {ok:false,error:'Enter account equity and a risk percentage greater than zero (up to 100%).'};
  if(!positive(p.min)||!positive(p.step)||(+p.step<1e-8)||(+p.min<1e-8)||Math.abs(+p.min-Number((+p.min).toFixed(8)))>1e-12||Math.abs(+p.step-Number((+p.step).toFixed(8)))>1e-12||((p.max!==''&&p.max!=null)&&(!positive(p.max)||+p.max<+p.min)))return {ok:false,error:'Check the broker minimum, increment and optional maximum lot.'};
  let distance;
  if(p.stopMode==='prices'){
   if(!positive(p.entry)||!positive(p.stop)||+p.entry===+p.stop)return {ok:false,error:'Enter different, positive entry and stop prices.'};
   distance=Math.abs(+p.entry-+p.stop);
  }else if(p.stopMode==='pips'){
   if(!positive(p.distance)||!positive(p.pipSize))return {ok:false,error:'Enter stop pips and the price value of one pip.'};
   distance=+p.distance*+p.pipSize;
  }else{
   if(!positive(p.distance))return {ok:false,error:'Enter a positive stop distance in price units.'};
   distance=+p.distance;
  }
  if(!nonneg(p.spread)||!nonneg(p.slippage)||!nonneg(p.commission))return {ok:false,error:'Enter non-negative spread, slippage buffer and commission (zero if not applicable).'};
  let unit;
  if(p.method==='tick'){
   if(!positive(p.tickSize)||!positive(p.tickLoss))return {ok:false,error:'Enter MT5 trade tick size and loss tick value in account currency per lot.'};
   unit=+p.tickLoss/+p.tickSize;
  }else{
   if(!positive(p.contract)||!positive(p.fx))return {ok:false,error:'Enter the broker contract size and profit-to-account currency conversion.'};
   unit=+p.contract*+p.fx;
  }
  const effective=distance+ +p.spread+ +p.slippage, budget=+p.equity*+p.riskPct/100, lossLot=effective*unit+ +p.commission;
  const raw=budget/lossLot,min=+p.min,step=+p.step,max=p.max===''||p.max==null?Infinity:+p.max;
  if(![effective,budget,lossLot,raw].every(Number.isFinite)||lossLot<=0||budget<=0)return {ok:false,error:'The calculation is outside the supported numeric range.'};
  let lots=0;
  if(Math.min(raw,max)>=min){
   const n=Math.floor((Math.min(raw,max)-min)/step+1e-10);
   if(!Number.isSafeInteger(n))return {ok:false,error:'Volume exceeds the supported precision.'};
   lots=Number((min+n*step).toFixed(8));
   // Never return a size that exceeds the budget, including rounding noise.
   if(lots>max+1e-12||lots*lossLot>budget+Math.max(1e-12,budget*1e-12))lots=n>0?Number((min+(n-1)*step).toFixed(8)):0;
   if(lots<min||lots>max+1e-12||lots*lossLot>budget+Math.max(1e-12,budget*1e-12))lots=0;
  }
  return {ok:true,distance,effective,budget,lossLot,raw,lots,risk:lots*lossLot,riskPct:lots*lossLot/+p.equity*100,minRisk:min*lossLot,minRiskPct:min*lossLot/+p.equity*100,requiredEquity:min*lossLot/(+p.riskPct/100),belowMinimum:lots===0,pipValue:positive(p.pipSize)?+p.pipSize*unit:null};
 }
 // Gold risk rehearsal, using the same concept as the paper safety planner.
 // This is educational input-driven math, not a trade decision or an order.
 function stopRehearsal(p){
  if(!['BUY','SELL'].includes(p.side)||![p.entry,p.distal,p.wick,p.atr,p.spread,p.slip,p.cap].every(finite))return {ok:false,error:'Enter direction, price, zone edge, wick, ATR and costs.'};
  const [e,z,w,a,spread,slip,cap]=[p.entry,p.distal,p.wick,p.atr,p.spread,p.slip,p.cap].map(Number),dir=p.side==='BUY'?1:-1;
  if(Math.min(e,z,w,a)<=0||spread<0||slip<0||![100,150,200].includes(cap)||dir*(e-z)<=0||dir*(e-w)<=0)return {ok:false,error:'The zone edge and protective wick must be on the stop side of entry. Check costs and cap.'};
  const anchor=dir>0?Math.min(z,w):Math.max(z,w),buffer=Math.max(1,.25*a,2*spread);
  const distance=Math.ceil(Math.max(6,dir*(e-anchor)+buffer,1.2*a)*100-1e-8)/100,stop=e-dir*distance,cost=spread+slip,netRisk=distance+cost;
  if(![distance,stop,netRisk].every(Number.isFinite)||stop<=0||netRisk<=0)return {ok:false,error:'Invalid price geometry.'};
  const tp1Pips=p.tp1Pips??120;
  if(![100,110,120,130,200].includes(Number(tp1Pips)))return {ok:false,error:'Choose a supported TP1 research distance.'};
  const firstDistance=Number(tp1Pips)/10,tp1=e+dir*firstDistance,tp2=e+dir*30,be=e+dir*cost,firstR=(firstDistance-cost)/netRisk,runnerR=(30-cost)/netRisk;
  if(Math.min(tp1,tp2,be)<=0||firstR<=0)return {ok:false,error:'Target or costs outside supported range.'};
  return {ok:true,anchor,buffer,stop,pips:distance/.1,withinCap:distance/.1<=cap+1e-6,cap,netRisk,tp1,tp2,be,firstR,bankedR:.4*firstR,fullR:.4*firstR+.6*runnerR,researchCap:cap>100};
 }
 function rows(d,n){
  if(!d||!Array.isArray(d.t)||!Array.isArray(d.complete))return [];
  const r=[];
  for(let i=0;i<Math.min(n,d.t.length);i++){
   const a=[d.t[i],d.o[i],d.h[i],d.l[i],d.c[i]];
   if(d.complete[i]!==true||!a.every(Number.isFinite)||a[3]<=0||a[2]<Math.max(a[1],a[4])||a[3]>Math.min(a[1],a[4]))continue;
   r.push({t:a[0],o:a[1],h:a[2],l:a[3],c:a[4]});
  }
  return r;
 }
 // A chart repaint is asynchronous; replay's actual revealed cutoff is
 // authoritative even if the canvas still holds its previous live extent.
 function decisionRows(data,n,tf,through=null){
  if(!finite(tf)||+tf<=0)return [];
  return rows(data,n).filter(b=>through===null||Number.isFinite(through)&&b.t+tf*60<=through);
 }
 function samePlanContext(d,x){
  if(!x)return d.source==='manual'&&d.decisionBarAt==null;
  if(d.sym!==x.sym||d.tf!==x.tf||d.source!==(x.replay?'replay':'manual'))return false;
  return !x.replay||Number.isFinite(d.decisionBarAt)&&d.decisionBarAt===x.last?.t;
 }
 // Only contiguous, provider-confirmed history; random selection uses no outcome data.
 function scenario(data,n,tf,pick=Math.random,context=36,horizon=12,avoid=[]){
  const r=rows(data,n), span=tf*60, windows=[];let run=0;
  if(!finite(span)||span<=0)return null;
  for(let i=0;i<r.length;i++){
   run=i&&r[i].t-r[i-1].t===span?run+1:1;
   if(run>=context+horizon){const at=r[i-horizon].t;if(!avoid.includes(at))windows.push(i);}
  }
  if(!windows.length)return null;
  const i=windows[Math.min(windows.length-1,Math.max(0,Math.floor(pick()*windows.length)))],end=i-horizon;
  return {context:r.slice(end-context+1,end+1),future:r.slice(end+1,i+1),at:r[end].t,horizon};
 }
 function lock(planInput,next){
  const p=plan(planInput);if(!p.ok)return p;
  const dir=planInput.side==='BUY'?1:-1, stop=+planInput.stop,target=+planInput.target,spread=+planInput.spread;
  if(!next||!Number.isFinite(next.o))return {ok:false,error:'No next confirmed candle.'};
  // Plan is chosen on the previous close; execution starts at the next open.
  if(dir*(next.o-stop)<=0||dir*(target-next.o)<=0)return {ok:true,cancelled:true,why:'The next open gapped outside the planned stop/target. No simulated fill.'};
  const entry=next.o+dir*spread/2,risk=dir*(entry-(stop-dir*spread/2));
  return {ok:true,dir,entry,entryMid:next.o,stop,target,spread,risk,steps:0,result:null};
 }
 function advance(trade,bar,last=false){
  if(!trade?.ok||trade.cancelled||trade.result||!bar)return trade;
  const q={...trade,steps:trade.steps+1}, {dir,stop,target,spread,risk,entry}=q;
  // Levels are chart-mid prices; the simulated exit uses the opposite quote.
  const stopHit=dir>0?bar.l<=stop:bar.h>=stop, targetHit=dir>0?bar.h>=target:bar.l<=target;
  let mid=null,why='',ambiguous=false;
  if(dir*(bar.o-stop)<=0){mid=bar.o;why='Gap through stop';}
  else if(dir*(bar.o-target)>=0){mid=target;why='Target at open';}
  else if(stopHit){mid=stop;ambiguous=targetHit;why=targetHit?'Stop and target inside same bar; stop assumed first':'Stop';}
  else if(targetHit){mid=target;why='Target';}
  else if(last){mid=bar.c;why='Time limit: closed at last candle';}
  if(mid!==null){const exit=mid-dir*spread/2;q.result={r:dir*(exit-entry)/risk,exit,why,ambiguous,at:bar.t};}
  return q;
 }
 function entryOffset(e){
  if(!['BUY','SELL'].includes(e.side)||![e.entry,e.stop,e.actualEntry].every(finite)||+e.entry<=0||+e.stop<=0||+e.actualEntry<=0)return null;
  const dir=e.side==='BUY'?1:-1, risk=dir*(e.entry-e.stop);if(risk<=0)return null;
  const delta=dir*(e.actualEntry-e.entry);return {delta,r:delta/risk};
 }
 function summarize(entries){
  const result=entries.filter(e=>e.status==='closed'&&finite(e.r)), excludedOutcome=entries.filter(e=>(e.status==='closed'&&!finite(e.r))||(e.status!=='closed'&&e.r!==null&&e.r!==undefined&&e.r!=='')).length, wins=result.filter(e=>+e.r>0).length, losses=result.filter(e=>+e.r<0).length, sum=result.reduce((a,e)=>a+Number(e.r),0);
  const reviewed=entries.filter(e=>['yes','no'].includes(e.followed)), followed=reviewed.filter(e=>e.followed==='yes').length;
  const mistakes={};for(const e of entries)for(const x of new Set(e.mistakes||[]))if(MISTAKES.some(m=>m[0]===x))mistakes[x]=(mistakes[x]||0)+1;
  const by={};for(const e of result){const k=e.setup||'Unclassified';(by[k]||=[]).push(+e.r);}
  const offsets=entries.filter(e=>(e.source==='manual'||e.source==='replay')&&e.status==='closed').map(entryOffset).filter(Boolean);
  return {excludedOutcome,offsetN:offsets.length,offsetAvg:offsets.length?offsets.reduce((a,x)=>a+x.r,0)/offsets.length:null,n:result.length,wins,losses,flat:result.length-wins-losses,total:sum,avg:result.length?sum/result.length:null,winRate:result.length?wins/result.length:null,
   followed,reviewed:reviewed.length,passed:entries.filter(e=>e.status==='passed').length,pending:entries.filter(e=>e.status==='planned').length,
   mistakes:Object.entries(mistakes).sort((a,b)=>b[1]-a[1]),by:Object.entries(by).map(([setup,a])=>({setup,n:a.length,avg:a.reduce((s,v)=>s+v,0)/a.length})).sort((a,b)=>b.n-a.n)};
 }
 const LESSONS=[
  {id:'sweep',title:'Liquidity sweep vs breakout',q:'Price spikes above a resistance zone, then closes back below. What is the first conclusion?',a:['Confirmed bullish breakout','Possible sweep; wait for structure/reaction confirmation','Guaranteed short entry'],correct:1,why:'A failed break can indicate a sweep. It is not proof of reversal. Watch for displacement, market structure and a retest; the next candle can invalidate the idea.'},
  {id:'confirm',title:'Entry timing',q:'A candle is still forming beyond a zone. Your rule requires a close beyond it. What should you do?',a:['Enter now so you do not miss it','Move the zone to fit the candle','Wait for the close and assess the next candle'],correct:2,why:'A forming candle can reverse before close. Decide exactly which confirmation your rule requires and record it before entering.'},
  {id:'stop',title:'Structural invalidation',q:'A demand zone spans 6 price units. Your original stop sits inside that zone. Which is most useful?',a:['Define where the setup is invalid; assess a stop beyond structure and whether its risk fits','Tighten it until the reward/risk looks good','Remove the stop'],correct:0,why:'A stop inside the area being tested can be hit even when the idea is valid. A wider stop increases risk; a setup may not fit your budget at all.'},
  {id:'r',title:'R and expectancy',q:'A test produces +2R, −1R, −1R and +1R (after costs). What is the average outcome?',a:['+1R','+0.25R','50% R'],correct:1,why:'The sum is +1R across four trades, or +0.25R per trade. R measures results relative to original planned risk, not pounds.'},
  {id:'cost',title:'Spread and slippage',q:'A mid-price chart touches your target. Does that prove a live fill?',a:['Yes','Only on a green candle','No: bid/ask, liquidity and execution can change the result'],correct:2,why:'Chart mid prices are not necessarily executable prices. Costs and slippage affect both stops and targets. If both levels occur inside one OHLC bar, the sequence is unknown.'},
  {id:'sample',title:'Evidence, not hindsight',q:'A strategy wins 8 of 10 historical trades after you tune it on those ten. What does that establish?',a:['It will win 80% live','Very little; test unseen periods and forward paper results','Double its risk'],correct:1,why:'A small, tuned sample is vulnerable to overfitting. Evaluate unseen data and forward paper outcomes including costs before changing rules.'},
  {id:'discipline',title:'Process vs profit',q:'You ignore your entry rule and the trade wins. How should you journal it?',a:['A winning outcome and a rule violation','A perfect trade because it won','Delete it'],correct:0,why:'Outcome and decision quality are different. A winning rule breach can reinforce a bad habit. Keep the evidence and work on repeatable decisions.'},
  {id:'risk',title:'Capital protection',q:'A stop is set at a particular price. Can a loss exceed the planned amount?',a:['No, a stop guarantees exact execution','Yes, gaps and slippage can worsen fills','No if I use leverage'],correct:1,why:'Ordinary stops are not guarantees of execution price. Leverage magnifies risk. Practise with simulated funds and check costs and broker terms.'}
 ];
 return {CHECKS,MISTAKES,SETUPS,LESSONS,finite,plan,lotSize,stopRehearsal,rows,decisionRows,samePlanContext,scenario,lock,advance,entryOffset,summarize};
});
