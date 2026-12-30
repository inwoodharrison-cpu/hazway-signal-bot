// Footprint maths on known trades: volume per price, delta, imbalances, stacked imbalances, gaps.
const F = require('../quant/footprint.js'), T = F._t; let fails = 0;
const ok = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fails++; };
const st = T.newStore('XAUUSDT', .01);
// candle 1 minute at t=600s..660s: prices 100.00 .. 100.03
let id = 1; const tr = (sec, p, q, sell) => T.ingest(st, id++, sec * 1000 + 5, p, q, sell);
tr(600, 100.00, 5, true); tr(600, 100.00, 2, false); tr(601, 100.01, 20, false); tr(602, 100.01, 3, true); tr(603, 100.02, 25, false); tr(604, 100.03, 30, false); tr(605, 100.02, 1, true);
const L = T.levels(st, 600, 660, .01), A = T.analyse(L.rows, .01, L.k);
ok(A.list.length === 4, '4 price rows');
const by = p => A.list.find(l => Math.abs(l.price - p) < 1e-9);
ok(by(100.00).bid === 5 && by(100.00).ask === 2, 'sellers 5 / buyers 2 at 100.00');
ok(Math.abs(A.vol - 86) < 1e-9, 'total volume 86 (5+2+20+3+25+30+1)');
ok(Math.abs(A.delta - (2 + 20 + 25 + 30 - 5 - 3 - 1)) < 1e-9, 'delta = buys - sells = 68');
ok(by(100.01).buyImb && by(100.02).buyImb && by(100.03).buyImb, 'buy imbalance: 20 vs 5, 25 vs 3, 30 vs 1 on the row below (3x)');
ok(A.stacked.length === 1 && A.stacked[0].side === 1, 'three buy imbalances in a row make one stacked zone');
ok(A.pocPrice === 100.03, 'point of control is the busiest row');
// coarser rows merge the same trades with nothing lost
const L2 = T.levels(st, 600, 660, .02), A2 = T.analyse(L2.rows, .01, L2.k);
ok(Math.abs(A2.vol - A.vol) < 1e-9 && Math.abs(A2.delta - A.delta) < 1e-9, 'merging rows keeps total volume and delta exact');
// a candle outside the data, or across a dropped connection, is not drawn
st.gaps.push([1200, 1260]);
ok(T.gapped(st, 300, 360) && !T.gapped(st, 600, 660) && T.gapped(st, 1200, 1260) && T.gapped(st, 1230, 1290), 'before the data and across a gap are skipped');
ok(T.nice(2000, .01, 10) === .01 && T.nice(100, .01, 10) === .1 && T.nice(1, .01, 10) === 10, 'row size grows as the chart is zoomed out');
ok(T.fq(1234) === '1.2K' && T.fq(86) === '86' && T.fq(0) === '', 'numbers print compactly');
// absorption: heavy buying into resistance that price does not follow, then the sellers take over
{
  const n = 14, d = { t: [], o: [], h: [], l: [], c: [] };
  for (let i = 0; i < n; i++) { d.t.push(1000 + i * 60); d.o.push(2000); d.h.push(2001); d.l.push(1999); d.c.push(2000); }
  d.o[11] = 2000; d.h[11] = 2006; d.l[11] = 1999.5; d.c[11] = 2000.4;          // pushed up to 2006 and closed back near the open
  d.o[12] = 2000.4; d.h[12] = 2000.8; d.l[12] = 1996; d.c[12] = 1996.5;        // next candle: sellers take over
  const cache = [], vols = [];
  for (let i = 0; i < n; i++) { cache[i] = { vol: 100, delta: 5 }; vols.push([i, 100]); }
  cache[11] = { vol: 400, delta: 160 }; vols[11][1] = 400; cache[12] = { vol: 300, delta: -120 }; vols[12][1] = 300;
  const ch = { d, n, scannerZones: [{ top: 2008, bottom: 2005, side: -1 }] };
  const R = T.absorption(ch, cache, vols, 0, n - 1);
  const hit = R.out.find(e => e.i === 11);
  ok(hit && hit.side === -1 && hit.took === true && /supply zone/.test(hit.level), 'buyers absorbed at supply, then sellers take over');
  ch.scannerZones = [{ top: 2030, bottom: 2025, side: -1 }];
  ok(!T.absorption(ch, cache, vols, 0, n - 1).out.some(e => e.i === 11), 'the same candle away from any level is not marked');
  ch.scannerZones = [{ top: 2008, bottom: 2005, side: -1, born: d.t[12] }];
  ok(!T.absorption(ch, cache, vols, 0, n - 1).out.some(e => e.i === 11), 'zone formed after absorption is not hindsight evidence');
  ch.scannerZones = [{ top: 2008, bottom: 2005, side: -1 }];
  cache[11].coarse = true;
  ok(!T.absorption(ch, cache, vols, 0, n - 1).out.some(e => e.i === 11), 'coarse delta cannot certify price-level absorption');
  delete cache[11].coarse; cache[12].coarse = true;
  ok(!T.absorption(ch, cache, vols, 0, n - 1).out.some(e => e.i === 11 && e.took), 'coarse delta cannot confirm opposing aggression');
  delete cache[12].coarse;
  const prior = T.absorption(ch, cache, vols, 0, n - 1).out.find(e=>e.i===11).atr;
  d.h[13] = 2200;
  ok(T.absorption(ch, cache, vols, 0, n - 1).out.find(e=>e.i===11).atr===prior, 'future candle does not change earlier absorption scale');
  cache[11] = { vol: 400, delta: -160 }; ch.scannerZones = [{ top: 2008, bottom: 2005, side: -1 }];
  ok(!T.absorption(ch, cache, vols, 0, n - 1).out.some(e => e.i === 11 && e.side === -1), 'selling pressure into resistance is not buyers absorbed');
}
// A compressed high-timeframe delta is valid only with every source minute.
{
  const st = T.newStore('XAUUSDT', .01);
  st.klFrom = 10; st.kl.set(10, [10, 2]); st.kl.set(12, [20, -4]);
  ok(T.coarse(st, 600, 780) === null, 'coarse delta refuses missing source minute');
  st.kl.set(11, [30, 6]);
  const a = T.coarse(st, 600, 780);
  ok(a && a.vol === 60 && a.delta === 4, 'complete coarse delta preserves volume');
  st.kl.set(11, [30, 31]);
  ok(T.coarse(st, 600, 780) === null, 'impossible delta is not displayed');
  st.from = 600; st.dropped = 650000;
  ok(T.gapped(st, 600, 660), 'ongoing disconnect invalidates the overlapping candle');
}
{
  const d = {t:[600,660,720],h:[101,103,106],l:[99,99,98]};
  const e = {version:5,t:600,side:1,px:100,atr:5};
  ok(T.settleRecord(e,d,60,1) === false && !e.res, 'research threshold stays frozen at confirmation');
  ok(T.settleRecord(e,d,60,2) && e.res === 'worked', 'frozen threshold resolves only on later qualifying candle');
  const old = {version:4,t:600,side:1,px:100,atr:5};
  ok(!T.settleRecord(old,d,60,2) && !old.res, 'legacy retrospective observations excluded');
  const gap = {version:5,t:600,side:1,px:100,atr:5};
  ok(T.settleRecord(gap,{t:[600,720],h:[101,106],l:[99,98]},60,1) && gap.res === 'data_gap', 'no win assigned across missing chart candle');
  const both = {version:5,t:600,side:1,px:100,atr:5};
  ok(T.settleRecord(both,{t:[600,660],h:[101,106],l:[99,94]},60,1) && both.res === 'failed', 'same-candle ambiguity is conservative');
}
{
  const st = T.newStore('XAUUSDT', .01);
  const k = (m, vol, buy) => [m*60000,0,0,0,0,vol,m*60000+59999,0,0,buy];
  const a = k(10, 5, 3), b = k(11, 5, 2);
  T.ingest(st,1,600000,2000,2,true); T.ingest(st,2,601000,2001,3,false);
  T.ingest(st,3,660000,2000,3,true); T.ingest(st,4,661000,2001,2,false);
  T.setKline(st,a,660000); T.setKline(st,b,690000);
  ok(!T.researchCoverage(st,600,720), 'forming exchange snapshot cannot certify completed trade-tape coverage');
  T.setKline(st,b,720000);
  ok(!T.researchCoverage(st,600,720), 'local clock alone cannot certify venue progressed past confirmation');
  T.ingest(st,6,720000,2000,1,false);
  ok(T.researchCoverage(st,600,720), 'both complete venue minutes reconcile on total and delta');
  T.setKline(st,b,690000);
  ok(T.researchCoverage(st,600,720), 'late incomplete response cannot erase completed snapshot');
  T.ingest(st,5,661000,2001,1,false);
  ok(!T.researchCoverage(st,600,720), 'duplicate or missing trade volume fails even with no socket gap');
  const rows = st.mins.get(11); rows.get(200100)[1] = 1; rows.get(200000)[0] = 4;
  ok(!T.researchCoverage(st,600,720), 'equal aggregate volume but incorrect delta fails');
  st.kl.delete(11);
  ok(!T.researchCoverage(st,600,720), 'missing reference minute fails');
  T.setKline(st,a,800000);T.setKline(st,k(10,6,3),800000);T.setKline(st,a,800000);
  ok(st.klConflict.has(10)&&!st.kl.has(10),'conflicting completed reference revisions remain quarantined');
}
{
  const st=T.newStore('XAUUSDT',.01), control=T.newStore('XAUUSDT',.01), tf=300, n=10;
  st.klFrom=control.klFrom=0;
  const d={t:[],o:[],h:[],l:[],c:[],complete:[]};
  for(let i=0;i<n;i++){d.t.push(i*tf);d.o.push(1998);d.h.push(1999);d.l.push(1997);d.c.push(1998);d.complete.push(i<n-1);}
  const ch={sym:'XAUUSD',tf:5,d,n:8};
  d.complete[7]=false;d.complete[8]=false;
  const f=T.freezeLevels(ch,2390);
  ok(f&&f.reactionAt===2400&&f.observedAt===2390&&f.contextThrough===2100,'actual pre-reaction snapshot has frozen timestamp and prior confirmed context');
  ok(!T.freezeLevels(ch,2400),'snapshot cannot be manufactured at or after reaction open');
  ch.n=n; d.complete[7]=true;d.complete[8]=true;d.complete[9]=true;
  // advance to reaction = index 8 and confirmation = 9
  d.o[8]=1998;d.h[8]=2000;d.l[8]=1996;d.c[8]=1997;
  d.o[9]=1997;d.h[9]=1998;d.l[9]=1994;d.c[9]=1995;
  for(let m=0;m<50;m++){
    const sell=m>=45?8:m>=40?6:5,buy=m>=45?2:m>=40?14:5;
    T.ingest(st,m*2,m*60000,2000,sell,true);T.ingest(st,m*2+1,m*60000,2000,buy,false);
    T.setKline(st,[m*60000,0,0,0,0,sell+buy,m*60000+59999,0,0,buy],3000001);
    const cs=m>=40&&m<45?10:sell, cb=m>=40&&m<45?10:buy;
    T.ingest(control,m*2,m*60000,2000,cs,true);T.ingest(control,m*2+1,m*60000,2000,cb,false);
    T.setKline(control,[m*60000,0,0,0,0,cs+cb,m*60000+59999,0,0,cb],3000001);
  }
  T.ingest(st,101,3000000,2000,1,false);T.ingest(control,101,3000000,2000,1,false);
  const e=T.matchedObservation(ch,st,f,3010);
  ok(e&&e.absorptionDelta&&e.side===-1&&e.levelObservedAt===2390,'matched rejection and opposing delta use the same actual level, time and outcome');
  ok(!T.matchedObservation(ch,st,{...f,observedAt:2401},3010),'late snapshot rejected');
  const baseline=T.matchedObservation(ch,control,f,3010);
  ok(baseline&&!baseline.absorptionDelta&&baseline.px===e?.px&&baseline.atr===e?.atr,'price-only control retained without absorption; identical entry and risk proxy');
  st.kl.delete(42);
  ok(!T.matchedObservation(ch,st,f,3010),'incomplete flow coverage cannot enter either matched cohort');
}
{
  const t=1700000000000,m={stream:'xauusdt@aggTrade',data:{e:'aggTrade',s:'XAUUSDT',st:1,a:123,T:t,p:'2000.00',q:'2.5',m:true}};
  ok(T.tradeUrl('XAUUSDT')==='wss://fstream.binance.com/market/stream?streams=xauusdt@aggTrade','official routed aggregate stream');
  ok(T.parseWsTrade(m,'XAUUSDT')?.id===123 && T.parseWsTrade(m,'XAUUSDT')?.sell===true,'parse documented USD-M aggregate event');
  ok(!T.parseWsTrade({...m,data:{...m.data,e:'trade',t:123}},'XAUUSDT'),'reject old raw ID namespace');
  ok(!T.parseWsTrade({...m,data:{...m.data,st:2}},'XAUUSDT'),'reject mismatched COIN-M payload');
  ok(!T.parseWsTrade({...m,data:{...m.data,s:'BTCUSDT'}},'XAUUSDT'),'reject cross-symbol payload');
  ok(!T.parseWsTrade({...m,data:{...m.data,q:'NaN'}},'XAUUSDT'),'reject malformed aggregate volume');
  ok(T.beforeLive({a:122,T:t},t,123)&&!T.beforeLive({a:123,T:t},t,123)&&!T.beforeLive({a:124,T:t},t,123),'retain pre-live same-ms aggregate and exclude overlap by ID');
}
{
  const ch={sym:'XAUUSD',tf:5,type:'candles',n:3,d:{t:[1800,2100,2400],v:[100,0,500],complete:[true,true,false],c:[2700,2701,2702]}};
  ok(JSON.stringify(T.quoteBars(ch,0,2))==='[{"i":0,"v":100}]','OANDA fallback uses positive actual completed candle counts only');
  ok(!T.quoteBars({...ch,sym:'BTCUSD'},0,2).length&&!T.quoteBars({...ch,tf:240},0,2).length&&!T.quoteBars({...ch,type:'renko'},0,2).length,'no broker quote count attribution to another market or recast/aggregate candles');
  ok(!T.venueRange({...ch,tf:1/12},1800,1805)&&!T.venueRange(ch,1805,2105)&&T.venueRange(ch,1800,2100),'do not duplicate minute-level executed data on second charts');
  const q={version:'orderflow-status-aggregate-v1',oanda_quote_activity_proxy:{version:'oanda-received-quote-activity-v1',source:'OANDA XAU_USD stored bid/ask samples',state:'observed_contiguous_samples',window_s:300,start_s:1800,end_exclusive_s:2100,as_of_s:2165,window_age_s:65,quote_activity:{up_midpoint:4,down_midpoint:3,unchanged_midpoint:2,unique_provider_observations:10}}};
  ok(T.parseProxy(q)?.up===4,'exact contiguous OANDA completed-window count accepted');
  ok(T.parseProxy({...q,oanda_quote_activity_proxy:{...q.oanda_quote_activity_proxy,state:'gap'}})===null&&T.parseProxy({...q,oanda_quote_activity_proxy:{...q.oanda_quote_activity_proxy,window_age_s:-1}})===null,'gap and future-window status not presented as quote activity');
  const bad=JSON.parse(JSON.stringify(q));bad.oanda_quote_activity_proxy.quote_activity.unique_provider_observations=5;
  ok(T.parseProxy(bad)===null,'contradictory quote observation count rejected');
  const st=T.newStore('XAUUSDT',.01);st.from=1800;F.store.XAUUSDT=st;
  const e={...ch,footprint:{sym:'XAUUSDT',key:'XAUUSD'},w:60,y:p=>p*20};
  ok(!F.replaceBody(e,0,2),'no genuine rows never hides ordinary candle body');
  T.ingest(st,1,1800001,2700,3,true);ok(F.replaceBody(e,0,2),'wide genuine detail replaces body only on its actual bar');
  ok(!F.replaceBody({...e,w:24},0,2)&&!F.replaceBody({...e,sym:'BTCUSD'},0,2),'zoomed-out or symbol-mismatched chart retains candle body');
}
process.exit(fails ? 1 : 0);
