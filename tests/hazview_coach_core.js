const assert=require('node:assert/strict'),C=require('../quant/coach-core.js');
const p=C.plan({side:'BUY',entry:100,stop:95,target:110,spread:1,account:1000,riskPct:1});
assert.equal(p.rr,2);assert.equal(p.netRR,1.5);assert.equal(p.breakEven,.4);assert.equal(p.budget,10);
assert.equal(C.plan({side:'SELL',entry:100,stop:105,target:90,spread:1}).netRR,1.5);
assert.equal(C.plan({side:'BUY',entry:100,stop:101,target:110,spread:0}).ok,false);
assert.equal(C.plan({side:'BUY',entry:100,stop:95,target:'',spread:0}).ok,false);
assert.equal(C.plan({side:'BUY',entry:100,stop:95,target:100.5,spread:1}).breakEven,null);
function bar(t,o,h,l,c){return {t,o,h,l,c}}
const data={t:[],o:[],h:[],l:[],c:[],complete:[]};
for(let i=0;i<80;i++){data.t.push(i*60);data.o.push(100);data.h.push(102);data.l.push(98);data.c.push(101);data.complete.push(i!==79);}
const d=C.scenario(data,80,1,()=>.999);assert.equal(d.context.length,36);assert.equal(d.future.length,12);assert(d.context.at(-1).t<d.future[0].t);assert(d.future.at(-1).t<data.t.at(-1));
assert.equal(C.scenario(data,47,1),null);assert.equal(C.rows({...data,complete:undefined},80).length,0);
const gaps={...data,t:data.t.map((t,i)=>t+Math.floor(i/24)*600)};assert.equal(C.scenario(gaps,80,1),null);
const base={side:'BUY',entry:100,stop:95,target:110,spread:1};
const trade=C.lock(base,bar(60,101,103,99,102));assert.equal(trade.entry,101.5);assert.equal(trade.risk,7);
assert.equal(C.advance(trade,bar(60,101,112,94,105)).result.r,-1);
assert(C.advance(trade,bar(60,101,112,94,105)).result.ambiguous);
assert.equal(C.advance(trade,bar(60,101,112,99,105)).result.r,8/7);
assert.equal(C.advance(trade,bar(60,101,105,99,104),true).result.r,2/7);
assert(C.advance(trade,bar(120,92,95,90,92)).result.r<-1);
assert(C.lock(base,bar(60,111,112,110,111)).cancelled);
const sell=C.lock({side:'SELL',entry:100,stop:105,target:90,spread:1},bar(60,100,101,99,100));
assert.equal(C.advance(sell,bar(60,100,107,89,100)).result.r,-1);
assert(C.advance(sell,bar(60,100,103,89,90)).result.r>0);
const s=C.summarize([{status:'closed',r:2,followed:'no',mistakes:['chase','chase'],setup:'Zone'},{status:'closed',r:-1,followed:'yes',mistakes:['chase'],setup:'Zone'},{status:'closed',r:0},{r:null,status:'planned'},{r:null,status:'passed'}]);
assert.equal(s.n,3);assert.equal(s.avg,1/3);assert.equal(s.winRate,1/3);assert.equal(s.reviewed,2);assert.equal(s.followed,1);assert.equal(s.pending,1);assert.equal(s.passed,1);assert.deepEqual(s.mistakes,[['chase',2]]);
assert.deepEqual(C.entryOffset({side:'BUY',entry:100,stop:95,actualEntry:101}),{delta:1,r:.2});
assert.deepEqual(C.entryOffset({side:'SELL',entry:100,stop:105,actualEntry:99}),{delta:1,r:.2});
assert.equal(C.entryOffset({side:'BUY',entry:100,stop:101,actualEntry:101}),null);
assert.equal(C.LESSONS.length,8);
console.log('Coach: side-aware risk, spread, chronology, missing data, conservative fills, gap risk, journal metrics and quiz passed');
// A stale fully loaded canvas must not override the actual replay cutoff.
assert.equal(C.decisionRows(data,80,1,60*36).at(-1).t,35*60);
assert.equal(C.decisionRows(data,80,1,60*36-1).at(-1).t,34*60);
assert.equal(C.decisionRows(data,80,1,0).length,0);
const replayDraft={sym:'XAUUSD',tf:1,source:'replay',decisionBarAt:35*60};
const replayContext={sym:'XAUUSD',tf:1,replay:true,last:{t:35*60}};
assert(C.samePlanContext(replayDraft,replayContext));
assert(!C.samePlanContext(replayDraft,{...replayContext,last:{t:36*60}}));
assert(!C.samePlanContext(replayDraft,{...replayContext,replay:false}));
assert(!C.samePlanContext(replayDraft,{...replayContext,sym:'EURUSD'}));
assert(!C.samePlanContext(replayDraft,null));
assert(!C.samePlanContext({...replayDraft,source:'manual'},replayContext));

const honest=C.summarize([{status:'planned',r:999},{status:'passed',r:2},{status:'closed',r:true},{status:'closed',r:[]},{status:'closed',r:' '},{status:'closed',r:'1.25'},{status:'closed',r:0},{r:4},{status:'closed',r:null}]);
assert.equal(honest.n,2);assert.equal(honest.total,1.25);assert.equal(honest.excludedOutcome,7);
for(const x of [true,false,[],[1],{},' ','0x10','Infinity'])assert.equal(C.finite(x),false);
for(const x of [0,1,'0','-1.5','1e-3',' .25 '])assert.equal(C.finite(x),true);
assert.equal(C.plan({side:'BUY',entry:true,stop:.5,target:3,spread:0}).ok,false);
console.log('Explicit closed-outcome denominator and malformed numeric fields passed');
// Fixed-lot rehearsal uses the exact calculator loss per lot and independent
// saved/current budgets. No broker or account service is needed.
const vm=require('node:vm'),fs=require('node:fs'),ctx=vm.createContext({CoachCore:C});
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'../quant/coach-lots.js'),'utf8')+'\nglobalThis.fixedRisk=CoachLots.fixedRisk;',ctx);
const f=ctx.fixedRisk;
const fi={verified:true,equity:1000,riskPct:1,stopMode:'pips',distance:100,pipSize:.1,spread:.3,slippage:0,commission:0,contract:100,fx:.8,min:.01,step:.01,max:1};
const fp=C.lotSize(fi),fnow=Date.UTC(2026,11,30),saved={lots:.01,equity:1000,riskPct:1,budget:10,savedAt:fnow,days:7};
const fr=f(fi,fp,.01,saved,fnow);assert(fr.ok);assert.equal(fr.risk,fp.risk);assert.equal(fr.rows.length,10);assert.equal(fr.rows[9].gbp,fr.risk*10);assert.equal(fr.warnings.length,0);
assert(!f({...fi,verified:false},fp,.01,saved,fnow).ok);
assert(!f(fi,fp,.015,saved,fnow).ok);assert(!f(fi,fp,0,saved,fnow).ok);assert(!f(fi,fp,1.01,saved,fnow).ok);assert(!f(fi,fp,'',saved,fnow).ok);
const over=f(fi,fp,.02,saved,fnow);assert(over.ok);assert(!over.withinBudget);assert(over.warnings.some(x=>x.includes('previously')));
const fallen={...fi,equity:800,riskPct:2};const fall=f(fallen,C.lotSize(fallen),.01,saved,fnow+7*86400000);assert(fall.withinBudget);assert(fall.warnings.some(x=>x.includes('fallen')));assert(fall.warnings.some(x=>x.includes('previously')));assert(fall.warnings.some(x=>x.includes('review is due')));
assert(f(fi,fp,.01,saved,fnow+7*86400000-1).warnings.length===0);
assert(!f(fi,{ok:false},.01,saved,fnow).ok);
console.log('Fixed-lot coach: exact R values, verified specs, volume boundaries, independent budgets, equity decline and review deadline passed');
// HayZ display example: USD 10,000 / 5% / 20 dollars / 100 oz = 0.25 lots.
// GBP-equivalent inputs use explicit FX; keep margin and actual outcomes separate.
vm.runInContext('globalThis.createFixedPlan=CoachLots.createFixedPlan;',ctx);
const example={...fi,equity:8000,riskPct:5,stopMode:'price',distance:20,spread:0,contract:100,fx:.8,verified:true};
const ep=C.lotSize(example);
assert.equal(ep.lots,.25);assert.equal(ep.risk,400);
const ex=ctx.createFixedPlan(example,ep,.25,3,null,fnow);
assert.equal(ex.maxDistance,20);assert.equal(ex.oneR,400);assert.equal(ex.goalEquity,12000);
const tight={...example,distance:10},tp=C.lotSize(tight);
assert.equal(f(tight,tp,.25,ex,fnow).risk,200);
assert.equal(f(tight,tp,.25,ex,fnow).rows[9].balance,10000);
assert.equal(f(tight,tp,.50,ex,fnow).canIncrease,false);
assert.equal(ctx.createFixedPlan(tight,tp,.50,3,ex,fnow),null);
assert.equal(ctx.createFixedPlan(tight,tp,.25,3,ex,fnow).goalEquity,12000);
const wide={...example,distance:25,riskPct:6.25};
assert.equal(f(wide,C.lotSize(wide),.25,ex,fnow).fitsStop,false);
const achieved={...example,equity:12000};
assert.equal(f(achieved,C.lotSize(achieved),.30,ex,fnow).canIncrease,true);
console.log('HayZ calculation example in GBP, fixed target, tighter/wider stop and controlled manual review passed');
// Setup-specific stop rehearsal: anchor beyond both zone and wick, no clamping.
const qp={side:'BUY',entry:3500,distal:3494,wick:3493,atr:2,spread:.3,slip:.1,cap:100,tp1Pips:200};
const q1=C.stopRehearsal(qp);assert(q1.ok);assert.equal(q1.anchor,3493);assert.equal(q1.buffer,1);assert.equal(q1.stop,3492);assert.equal(q1.pips,80);assert(q1.withinCap);assert.equal(q1.tp1,3520);assert.equal(q1.tp2,3530);assert.equal(q1.be,3500.4);assert(Math.abs(q1.bankedR-.4*(19.6/8.4))<1e-8);
const q2=C.stopRehearsal({...qp,side:'SELL',distal:3508,wick:3511});assert(q2.ok);assert.equal(q2.stop,3512);assert(!q2.withinCap);
const q3=C.stopRehearsal({...qp,side:'SELL',distal:3508,wick:3511,cap:200});assert(q3.withinCap&&q3.researchCap);
assert(!C.stopRehearsal({...qp,distal:3501}).ok);assert(!C.stopRehearsal({...qp,atr:''}).ok);
console.log('Coach: zone distal and rejection wick, cap rejection, GBP-independent gold target geometry, partial/BE assumptions passed');

assert.equal(C.stopRehearsal({...qp,tp1Pips:120}).tp1,3512);
