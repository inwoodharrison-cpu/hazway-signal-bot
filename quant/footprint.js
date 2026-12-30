/* Footprint: every candle shows the volume traded at each price, sellers hitting the bid on the left and buyers lifting the ask on the right.
   Real trades only: live from the Binance USDT-M perpetual (XAUUSDT, BTCUSDT, ETHUSDT) over its documented aggregate-trade WebSocket (same price and taker side), with the last hours back-filled from its public
   aggTrades history. No key, nothing simulated. It is one venue, not your broker's own tape, and sizes are the contract quantity (ounces for gold).
   Candles from before the data starts, or across a dropped connection, are left as plain candles instead of showing a partial picture. */
const Footprint = (() => {
  const MAP = { XAUUSD: ['XAUUSDT', .01], BTCUSD: ['BTCUSDT', .1], ETHUSD: ['ETHUSDT', .01] };
  const KEY = 'hzFootprint', RATIO = 3, STEPS = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000];
  const COL = { buy: '#3db88e', sell: '#e2706a', ink: '#b9c3cf', dim: '#7d8896', poc: '#d6b35a' };
  let on = false; try { on = localStorage.getItem(KEY) === '1'; } catch { }
  const store = {}; let dbg = { cells: 0, circles: 0, candles: 0, stacked: 0 };
  let proxy = null, proxyAt = -Infinity, proxySeenAt = -Infinity, proxyRequest = null;
  const PROXY_MS = 30000;
  // These are the broker's own completed candle counts of price updates,
  // not a buy/sell split or estimated executed volume. Do not reuse tick/second
  // samples, synthetic spreads, or aggregated bars with possible time gaps.
  function quoteBars(ch,a,b) {
    if(ch.sym!=='XAUUSD'||![1,5,15,60,1440].includes(ch.tf)||
       !['candles','hollow','bars','heikin','line','area'].includes(ch.type))return [];
    const d=ch.d,out=[];
    for(let i=Math.max(0,a);i<=Math.min(b,ch.n-1);i++){
      const v=d.v?.[i]; if(d.complete?.[i]===true&&Number.isSafeInteger(v)&&v>0)out.push({i,v});
    }
    return out;
  }
  // Only show completed, contiguous archive window totals. The aggregate
  // has no per-candle price/time allocation and is never plotted as trades.
  function parseProxy(d) {
    const p=d?.oanda_quote_activity_proxy,q=p?.quote_activity;
    if(d?.version!=='orderflow-status-aggregate-v1'||p?.version!=='oanda-received-quote-activity-v1'||
       p?.state!=='observed_contiguous_samples'||p.source!=='OANDA XAU_USD stored bid/ask samples'||
       p.window_s!==300||![p.start_s,p.end_exclusive_s,p.as_of_s,p.window_age_s].every(Number.isFinite)||
       p.start_s<0||p.end_exclusive_s-p.start_s!==300||p.window_age_s<0||
       Math.abs(p.as_of_s-p.end_exclusive_s-p.window_age_s)>2)return null;
    const [up,down,flat,n]=[q?.up_midpoint,q?.down_midpoint,q?.unchanged_midpoint,q?.unique_provider_observations];
    if(![up,down,flat,n].every(v=>Number.isSafeInteger(v)&&v>=0)||n<1||up+down+flat!==n-1)return null;
    return {up,down,flat,age:p.window_age_s};
  }
  function proxyText(at=Date.now()) {
    if(!proxy)return 'OANDA 5m quote window unavailable';
    const age=proxy.age+Math.max(0,(at-proxySeenAt)/1000);
    // Last completed 5m window may be nearly 5 minutes old by design.
    if(age>600)return 'OANDA 5m quote window stale';
    return `5m quotes ↑${proxy.up} ↓${proxy.down} =${proxy.flat} · ended ${Math.floor(age/60)}m ${Math.floor(age%60)}s ago`;
  }
  async function pollProxy() {
    if(proxyRequest||Date.now()-proxyAt<PROXY_MS||document.hidden||
       !on||!allCells().some(c=>c.sym==='XAUUSD'&&c.chart.el.getClientRects().length))return;
    const ctrl=new AbortController();proxyRequest=ctrl;proxyAt=Date.now();
    const timer=setTimeout(()=>ctrl.abort(),8000);
    try{
      const r=await fetch('/api/desk/orderflow-status',{cache:'no-store',signal:ctrl.signal});if(!r.ok)throw Error();
      const raw=await r.text();if(raw.length>32768)throw Error();
      if(proxyRequest===ctrl&&on){proxy=parseProxy(JSON.parse(raw));proxySeenAt=Date.now();}
    }catch{if(proxyRequest===ctrl){proxy=null;proxyAt=Date.now();}}
    finally{clearTimeout(timer);if(proxyRequest===ctrl)proxyRequest=null;}
  }
  function showStatus(ch,lines){
    if(typeof document==='undefined'||!ch.el)return;
    let el=ch.footprintStatus;
    if(!el||!el.isConnected){
      el=document.createElement('div');el.className='footprint-status';
      el.setAttribute('aria-label','Order-flow indicator data status');
      Object.assign(el.style,{position:'absolute',left:'42px',right:'64px',zIndex:'4',pointerEvents:'none',
        width:'fit-content',maxWidth:'calc(100% - 106px)',padding:'4px 7px',borderRadius:'5px',
        background:'rgba(8,10,14,.88)',color:'#d6dde6',font:'600 10px/1.4 system-ui,sans-serif',
        whiteSpace:'pre-line',overflowWrap:'anywhere',textAlign:'left'});
      ch.el.append(el);ch.footprintStatus=el;
    }
    el.style.bottom=Math.max(28,(ch.H||0)-(ch.sc?.top||0)-(ch.sc?.h||0)+4)+'px';
    const txt=lines.filter(Boolean).join('\n');
    if(el.textContent!==txt)el.textContent=txt;
  }
  function clearStatus(ch){ch.footprintStatus?.remove();ch.footprintStatus=null;}
  // A compact activity strip remains legible even at normal phone zoom.
  // OANDA counts use a single neutral colour: never directional trade colours.
  function activityStrip(ch,rows,kind){
    if(!rows.length||ch.pw<40||ch.sc.h<110)return 0;
    const x=ch.x,hi=Math.max(...rows.map(r=>r.v)),height=Math.min(36,ch.sc.h*.12),base=ch.sc.top+ch.sc.h-90;
    if(!(hi>0)||base-height<ch.sc.top+8)return 0;
    let count=0;x.save();x.beginPath();x.rect(0,ch.sc.top,ch.pw,ch.sc.h);x.clip();
    for(const r of rows){
      const X=ch.xOf(r.i);if(X<0||X>ch.pw)continue;
      const w=Math.max(1,Math.min(18,ch.w*.55)),h=Math.max(2,height*r.v/hi);
      x.fillStyle=kind==='quote'?'#64a7e4':r.delta>=0?COL.buy:COL.sell;
      x.globalAlpha=.78;x.fillRect(X-w/2,base-h,w,h);count++;
      if(ch.w>=46){x.globalAlpha=1;x.fillStyle='#d6dde6';x.textAlign='center';x.textBaseline='bottom';x.font='600 9px system-ui';x.fillText(fq(r.v),X,base-h-2);}
    }
    x.restore();return count;
  }

  // ---------- data (pure, tested in node) ----------
  const newStore = (sym, tick) => ({ sym, tick, mins: new Map(), kl: new Map(), klConflict: new Set(), klFrom: null, klAt: 0, from: null, gaps: [], lastWsId: -Infinity, trades: 0, ws: null, status: 'idle', loaded: 0, want: 0, lastT: 0 });
  function ingest(st, id, tMs, price, qty, sell) {
    const m = Math.floor(tMs / 60000), lv = Math.round(price / st.tick);
    let mp = st.mins.get(m); if (!mp) st.mins.set(m, mp = new Map());
    let c = mp.get(lv); if (!c) mp.set(lv, c = [0, 0]);
    c[sell ? 0 : 1] += qty; st.trades++; if (tMs > st.lastT) st.lastT = tMs;
    const s = Math.floor(tMs / 1000); if (st.from === null || s < st.from) st.from = s;
  }
  // one candle [t0, t1) re-binned to rows of `step` price units (a whole multiple of the tick)
  function levels(st, t0, t1, step) {
    const rows = new Map(), k = Math.max(1, Math.round(step / st.tick));
    for (let m = Math.floor(t0 / 60); m < Math.ceil(t1 / 60); m++) {
      const mp = st.mins.get(m); if (!mp) continue;
      for (const [lv, c] of mp) { const r = Math.floor(lv / k); let q = rows.get(r); if (!q) rows.set(r, q = [0, 0]); q[0] += c[0]; q[1] += c[1]; }
    }
    return { rows, k };
  }
  function analyse(rows, tick, k) {
    const idx = [...rows.keys()].sort((a, b) => a - b); if (!idx.length) return null;
    let vol = 0, delta = 0, max = 0, poc = idx[0], pv = -1;
    for (const r of idx) { const [b, a] = rows.get(r), t = a + b; vol += t; delta += a - b; if (t > max) max = t; if (t > pv) { pv = t; poc = r; } }
    const minV = Math.max(.0001, .08 * max), get = (r, j) => rows.get(r)?.[j] || 0, out = [];
    for (const r of idx) {
      const b = get(r, 0), a = get(r, 1);
      // diagonal imbalance: buyers at this price against sellers one row lower, sellers here against buyers one row higher
      const buyImb = a >= minV && a >= RATIO * get(r - 1, 0), sellImb = b >= minV && b >= RATIO * get(r + 1, 1);
      out.push({ r, price: r * k * tick, bid: b, ask: a, buyImb, sellImb });
    }
    const stacked = []; for (const side of ['buyImb', 'sellImb']) { let run = []; const flush = () => { if (run.length >= 3) stacked.push({ side: side === 'buyImb' ? 1 : -1, lo: run[0].r, hi: run[run.length - 1].r }); run = []; };
      for (const l of out) { if (l[side] && (!run.length || l.r === run[run.length - 1].r + 1)) run.push(l); else { flush(); if (l[side]) run = [l]; } } flush(); }
    return { list: out, vol, delta, poc, pocPrice: poc * k * tick, max, stacked, k };
  }
  const nice = (px, tick, minPx) => { const need = minPx / Math.max(px, 1e-9); for (const s of STEPS) if (s * tick >= need) return s * tick; return STEPS[STEPS.length - 1] * tick; };
  const gapped = (st, t0, t1) => st.from === null || t0 < st.from || (st.dropped && t1 > Math.floor(st.dropped / 1000)) || st.gaps.some(g => t0 < g[1] && t1 > g[0]);
  // Candle-level volume and buyer/seller delta from the exchange's own 1-minute candles (taker buy volume), for any timeframe and any
  // stretch the live trades do not cover. No price levels in it, just what traded and who was the aggressor.
  function venueRange(ch,t0,t1){
    return ['candles','hollow','bars','heikin','line','area'].includes(ch.type)&&Number.isSafeInteger(ch.tf)&&ch.tf>=1&&ch.tf<43200&&Number.isSafeInteger(t0)&&Number.isSafeInteger(t1)&&
      t0%60===0&&t1%60===0&&t1>t0;
  }
  function coarse(st, t0, t1, requireComplete=false) {
    if(!Number.isSafeInteger(t0)||!Number.isSafeInteger(t1)||t0%60!==0||t1%60!==0||t1<=t0)return null;
    if (st.klFrom === null) return null; const m0 = Math.floor(t0 / 60), m1 = Math.ceil(t1 / 60); if (m0 < st.klFrom) return null;
    let vol = 0, delta = 0; for (let m = m0; m < m1; m++) {
      const c = st.kl.get(m);
      // Never show a partial sum as a complete candle's aggressor volume.
      if (!c || (requireComplete && c[2]!==true) || !Number.isFinite(c[0]) || !Number.isFinite(c[1]) || c[0] < 0 || Math.abs(c[1]) > c[0] + 1e-8) return null;
      vol += c[0]; delta += c[1];
    }
    return vol > 0 ? { coarse: true, list: [], vol, delta, poc: null, pocPrice: null, max: 0, stacked: [], k: 1 } : null;
  }
  // Research-only check: the price-level trade tape must reconcile with the
  // independently fetched, completed exchange minute's total and taker delta.
  // A connected socket is not proof that all trades arrived. No missing minute,
  // incomplete REST snapshot or unverified trade sum may certify a result.
  function setKline(st, k, requestedAt) {
    const open = +k[0], close = +k[6], vol = +k[5], tb = +k[9];
    if (!Number.isFinite(open) || open < 0 || open % 60000 !== 0 || !Number.isFinite(vol) ||
        !Number.isFinite(tb) || vol < 0 || tb < 0 || tb > vol) return;
    const m = open / 60000, complete = close === open + 59999 && requestedAt > close, delta=2*tb-vol;
    if (st.klConflict.has(m)) return;
    const previous=st.kl.get(m);
    if (previous?.[2]) {
      if (!complete) return; // don't rewind a completed snapshot
      const tolerance=Math.max(1e-8,previous[0]*1e-9);
      if (Math.abs(previous[0]-vol)>tolerance || Math.abs(previous[1]-delta)>tolerance) {
        st.klConflict.add(m); st.kl.delete(m); return;
      }
    }
    st.kl.set(m, [vol, delta, complete]);
  }
  function researchCoverage(st, t0, t1) {
    if (!Number.isFinite(t0) || !Number.isFinite(t1) || t0 % 60 || t1 % 60 ||
        t1 <= t0 || !Number.isFinite(st.lastT) || st.lastT<t1*1000 || gapped(st,t0,t1)) return false;
    for (let m = t0 / 60; m < t1 / 60; m++) {
      const k = st.kl.get(m);
      if (!k || k[2] !== true || !Number.isFinite(k[0]) || !Number.isFinite(k[1]) ||
          k[0] < 0 || Math.abs(k[1]) > k[0] + 1e-8) return false;
      let sell = 0, buy = 0;
      for (const row of st.mins.get(m)?.values() || []) {
        if (!row.every(v => Number.isFinite(v) && v >= 0)) return false;
        sell += row[0]; buy += row[1];
      }
      const tolerance = Math.max(1e-8, k[0] * 1e-9);
      if (Math.abs(sell + buy - k[0]) > tolerance ||
          Math.abs(buy - sell - k[1]) > tolerance) return false;
    }
    return true;
  }
  const fq = v => v >= 10000 ? Math.round(v / 1000) + 'K' : v >= 1000 ? (v / 1000).toFixed(1) + 'K' : v >= 10 ? String(Math.round(v)) : v >= 1 ? v.toFixed(1) : v > 0 ? v.toFixed(2) : '';

  // ---------- live feed ----------
  const post = (st, m) => { st.status = m; try { allCells().forEach(c => { if (c.chart.footprint?.sym === st.sym) c.chart.paint(); }); } catch { } };
  const allCells = () => (typeof cells !== 'undefined' ? cells : []);
  // Binance USD-M now routes aggregate trades under /market. Use the
  // same aggregate ID namespace for WS and REST; timestamps alone are
  // insufficient when multiple aggregates share a millisecond.
  const tradeUrl = sym => 'wss://fstream.binance.com/market/stream?streams=' + sym.toLowerCase() + '@aggTrade';
  function parseWsTrade(message, sym) {
    const stream = sym.toLowerCase() + '@aggTrade', d = message?.data;
    if (message?.stream !== stream || d?.e !== 'aggTrade' || d.s !== sym || (d.st != null && d.st !== 1) ||
        !Number.isSafeInteger(d.a) || d.a < 0 || !Number.isSafeInteger(d.T) || d.T <= 0 ||
        !Number.isFinite(+d.p) || +d.p <= 0 || !Number.isFinite(+d.q) || +d.q <= 0 || typeof d.m !== 'boolean') return null;
    return {id:d.a, time:d.T, price:+d.p, qty:+d.q, sell:d.m};
  }
  const beforeLive = (row, endMs, firstId) => +row.T <= endMs && +row.a < firstId;
  function connect(st) {
    if (st.ws || typeof WebSocket === 'undefined') return;
    let wsFirstT = Infinity, wsFirstId = Infinity;
    const open = () => {
      const ws = st.ws = new WebSocket(tradeUrl(st.sym));
      ws.onmessage = e => { try { const d = parseWsTrade(JSON.parse(e.data), st.sym); if (!d || d.id <= st.lastWsId) return;
        st.lastWsId = d.id; if (!Number.isFinite(wsFirstId)) { wsFirstT = d.time; wsFirstId = d.id; }
        ingest(st, d.id, d.time, d.price, d.qty, d.sell); st.live = Date.now(); if (st.status !== 'live' && st.loadDone) st.status = 'live'; } catch { } };
      ws.onopen = () => { st.wsFails = 0; if (st.dropped) { st.gaps.push([Math.floor(st.dropped / 1000) - 1, Math.floor(Date.now() / 1000) + 1]); st.dropped = 0; } };
      ws.onclose = () => { st.ws = null; st.wsFails = (st.wsFails || 0) + 1; if (!st.stop) { st.dropped = st.dropped || Date.now(); setTimeout(open, 2000); } };
      ws.onerror = () => { try { ws.close(); } catch { } };
    };
    open();
    // history: newest hour first, then older ones, until the wanted depth is loaded
    st.backfill = async () => {
      if (st.busy) return; st.busy = true; post(st, 'loading');
      try {
        while (!st.stop && st.loaded < st.want) {
          await new Promise(r => setTimeout(r, 100)); if (!isFinite(wsFirstT) && st.loaded === 0) { await new Promise(r => setTimeout(r, 900)); if (!isFinite(wsFirstT)) continue; }
          const endMs = st.loaded === 0 ? wsFirstT : (st.from - 0) * 1000 - 1, startMs = endMs - 3600 * 1000 + 1; let url = null, n = 0, fromId = null;
          for (;;) {
            url = 'https://fapi.binance.com/fapi/v1/aggTrades?symbol=' + st.sym + '&limit=1000&' + (fromId === null ? 'startTime=' + startMs + '&endTime=' + endMs : 'fromId=' + fromId);
            const r = await fetch(url); if (!r.ok) throw new Error('http ' + r.status); const rows = await r.json(); if (!rows.length) break;
            let stop = false; for (const t of rows) { if (!beforeLive(t, endMs, st.loaded === 0 ? wsFirstId : Infinity)) { stop = true; break; } ingest(st, +t.a, +t.T, +t.p, +t.q, !!t.m); n++; }
            if (stop || rows.length < 1000) break; fromId = +rows[rows.length - 1].a + 1; await new Promise(r => setTimeout(r, 650));   // stay far inside the exchange's request budget
          }
          st.loaded += 3600; if (st.from === null || startMs / 1000 < st.from) st.from = Math.floor(startMs / 1000);
          st.from = Math.min(st.from, Math.floor(startMs / 1000)); post(st, 'loading');
        }
        st.loadDone = true; post(st, st.ws ? 'live' : 'idle');
      } catch (e) { st.loadDone = true; st.error = String(e.message || e); post(st, 'error'); }
      st.busy = false;
    };
  }
  async function loadKlines(st, fromSec) {
    if (st.klBusy) return; st.klBusy = true;
    try {
      fromSec = Math.max(fromSec, Date.now() / 1000 - 14 * 86400); let endMs = st.klFrom === null ? Date.now() : st.klFrom * 60000 - 1;
      while (!st.stop && (st.klFrom === null || st.klFrom * 60 > fromSec)) {
        const requestedAt = Date.now(); const r = await fetch('https://fapi.binance.com/fapi/v1/klines?symbol=' + st.sym + '&interval=1m&limit=1500&endTime=' + endMs); if (!r.ok) throw new Error('http ' + r.status);
        const rows = await r.json(); if (!rows.length) break;
        for (const k of rows) { const m = Math.floor(+k[0] / 60000); setKline(st, k, requestedAt); if (st.klFrom === null || m < st.klFrom) st.klFrom = m; }
        endMs = +rows[0][0] - 1; st.klAt = Date.now(); post(st, st.status); await new Promise(r => setTimeout(r, 400));
      }
    } catch (e) { st.klError = String(e.message || e); }
    st.klBusy = false;
  }
  async function refreshKlineTail(st) {
    const requestedAt = st.klAt = Date.now(); try { const r = await fetch('https://fapi.binance.com/fapi/v1/klines?symbol=' + st.sym + '&interval=1m&limit=5'); if (!r.ok) return; for (const k of await r.json()) setKline(st, k, requestedAt); } catch { }
  }
  function ensure(ch, symKey, wantSec) {
    const m = MAP[symKey]; if (!m) return null; let st = store[m[0]]; if (!st) st = store[m[0]] = newStore(m[0], m[1]);
    st.stop = false; connect(st); st.want = Math.max(st.want, Math.min(24 * 3600, wantSec || 4 * 3600));
    if (st.klFrom === null && !st.klBusy) loadKlines(st, Date.now() / 1000 - 6 * 3600);
    if (!st.busy && st.loaded < st.want && !st.error) st.backfill && st.backfill();
    return st;
  }

  // ---------- absorption: a side pushes hard at a level, price does not follow, then the other side takes over ----------
  // Also called a rejection with a delta flip, a failed auction or exhaustion. Heavy aggressive buying (positive delta, big volume) into a
  // level that price fails to break is "buyers absorbed": sellers were resting there. If the next candle's flow flips and it closes down,
  // the sellers have taken over. It is a live read of order flow, not a tested system: every signal is logged with what price did next.
  const LOGK = 'hzAbsLog'; // legacy entries are retained, but never combined with prospective evidence
  const LOG_VERSION = 5;
  const frozenByChart = new WeakMap();
  let lvCache = { key: '', list: [] };
  function keyLevels(ch) {
    const d = ch.d, key = ch.sym + ':' + ch.tf + ':' + ch.n + ':' + d.t[ch.n - 1] + ':' + (ch.scannerZones || []).map(z => [z.top,z.bottom,z.side,z.born].join('/')).join(','); if (lvCache.key === key) return lvCache.list; const out = [];
    for (const z of ch.scannerZones || []) out.push({ lo: Math.min(z.top, z.bottom), hi: Math.max(z.top, z.bottom), born: z.born, name: z.side > 0 ? 'demand zone' : 'supply zone' });
    try { if (typeof Marks !== 'undefined') { const end = Marks.confirmedEnd(d);
      for (const z of Marks.sessions(d, end)) out.push({ lo: z.lo, hi: z.hi, name: z.name });
      for (const z of Marks.sr(d, end, Marks.atrSeries(d))) out.push({ lo: z.lo, hi: z.hi, name: z.side > 0 ? 'support' : 'resistance' }); } } catch { }
    const p = d.c[ch.n - 1], r = Math.round(p / 50) * 50; for (let k = -3; k <= 3; k++) out.push({ lo: r + k * 50, hi: r + k * 50, name: 'round ' + (r + k * 50) });
    lvCache = { key, list: out }; return out;
  }
  // Snapshot actual levels observed BEFORE the next reaction candle opens.
  // Do not use the current/forming candle to calculate levels or infer that
  // a later scanner snapshot existed earlier. This is browser-local evidence.
  function freezeLevels(ch, now) {
    const d = ch.d, tf = ch.tf * 60, i = ch.n - 1, start = d.t[i] + tf;
    if (ch.sym !== 'XAUUSD' || ch.tf !== 5 || !Array.isArray(d.complete) || !Number.isFinite(now) || now >= start || start - now > 60 ||
        lastClosed(ch) !== i - 1 || d.t[i - 1] + tf !== d.t[i]) return null;
    const out = [];
    // Restrict to chart-computed confirmed levels: scanner snapshots have no
    // per-chart freshness receipt here. Their visible overlay remains intact.
    try { if (typeof Marks !== 'undefined') {
      for (const z of Marks.sessions(d, i - 1)) out.push({lo:z.lo, hi:z.hi, side:z.side, name:z.name});
      for (const z of Marks.sr(d, i - 1, Marks.atrSeries(d))) out.push({lo:z.lo, hi:z.hi, side:z.side, name:z.side > 0 ? 'support' : 'resistance'});
    } } catch { }
    const price = d.c[i - 1];
    const r = Math.round(price / 50) * 50;
    for (let k = -3; k <= 3; k++) {
      const p = r + k * 50;
      if (p !== price) out.push({lo:p, hi:p, side:p < price ? 1 : -1, name:'round ' + p});
    }
    const levels = out.filter(z => Number.isFinite(z.lo) && Number.isFinite(z.hi) && z.lo <= z.hi && [1,-1].includes(z.side));
    return {sym:ch.sym, tf:ch.tf, reactionAt:start, observedAt:now, contextThrough:d.t[i - 1]+tf, levels};
  }
  // Matched experimental cohort: the same closed level rejection and price
  // confirmation either has the existing absorption + opposing-delta evidence
  // or not. Not a volume-profile test, nor a complete trading strategy.
  function matchedObservation(ch, st, frozen, now) {
    const d = ch.d, tf = ch.tf * 60, j = lastClosed(ch), i = j - 1;
    if (!frozen || ch.sym !== 'XAUUSD' || st.sym !== 'XAUUSDT' || ch.tf !== 5 || !Array.isArray(d.complete) || frozen.sym !== ch.sym || frozen.tf !== ch.tf ||
        i < 5 || frozen.reactionAt !== d.t[i] || frozen.observedAt >= d.t[i] ||
        frozen.contextThrough > frozen.observedAt || d.t[j] !== d.t[i]+tf ||
        now < d.t[j]+tf || now > d.t[j]+tf+60) return null;
    const prior = [];
    for (let k = i-1; k >= Math.max(0,i-14); k--) {
      if (d.t[k+1] !== d.t[k]+tf || d.complete[k] !== true) break;
      const range = d.h[k]-d.l[k]; if (!Number.isFinite(range) || range < 0) return null;
      prior.push(range);
    }
    if (prior.length < 5 || !researchCoverage(st,d.t[i-prior.length],d.t[j]+tf) ||
        d.complete[i] !== true || d.complete[j] !== true) return null;
    const atr = prior.reduce((a,b)=>a+b,0)/prior.length, rng = d.h[i]-d.l[i], body = d.c[i]-d.o[i];
    if (!(atr > 0) || !(rng > 0) || ![d.c[i],d.o[i],d.c[j]].every(Number.isFinite)) return null;
    const side = d.c[i] <= d.l[i]+.5*rng && body <= .3*rng && d.c[j] < d.c[i] ? -1 :
      d.c[i] >= d.l[i]+.5*rng && body >= -.3*rng && d.c[j] > d.c[i] ? 1 : 0;
    if (!side) return null;
    const ext = side < 0 ? d.h[i] : d.l[i], pad = .3*atr;
    const hit = frozen.levels.find(l => l.side === side && ext >= l.lo-pad && ext <= l.hi+pad &&
      (side < 0 ? l.hi >= d.c[i]-pad : l.lo <= d.c[i]+pad));
    if (!hit) return null;
    const totals = k => coarse(st,d.t[k],d.t[k]+tf);
    const vols = prior.map((_,k) => totals(i-1-k)?.vol || 0).sort((a,b)=>a-b);
    const A = totals(i), N = totals(j), m = vols[vols.length>>1];
    const absorptionDelta = !!(m > 0 && A && N && A.vol >= 1.5*m && side*A.delta/A.vol <= -.2 && side*N.delta > 0);
    return {version:LOG_VERSION,sym:ch.sym,tf:ch.tf,t:d.t[j],confirmedAt:d.t[j]+tf,recordedAt:now,
      side,px:d.c[j],level:hit.name,levelLo:hit.lo,levelHi:hit.hi,levelObservedAt:frozen.observedAt,
      contextThrough:frozen.contextThrough,atr,venue:st.sym,tradeSource:"binance_usdm_aggregate",coverage:'completed_venue_minute_volume_and_delta',
      historyFrom:d.t[i-prior.length],absorptionDelta};
  }
  function observe(ch, st, now) {
    let m = frozenByChart.get(ch);
    if (!m) {m=new Map(); frozenByChart.set(ch,m);}
    const snapshot = freezeLevels(ch,now);
    if (snapshot) m.set(snapshot.sym+':'+snapshot.reactionAt,snapshot);
    for (const [key,s] of m) if (now-s.reactionAt > 3*s.tf*60) m.delete(key);
    const i = lastClosed(ch)-1, f = m.get(ch.sym+':'+ch.d.t[i]);
    return matchedObservation(ch,st,f,now);
  }
  function readLog() { try { return JSON.parse(localStorage.getItem(LOGK) || '[]'); } catch { return []; } }
  function writeLog(l) { try { localStorage.setItem(LOGK, JSON.stringify(l.slice(-300))); } catch { } }
  // what happened after each logged signal: a move of one ATR the signal's way (worked) or the other way (failed) inside 8 candles
  const lastClosed = ch => Array.isArray(ch.d.complete) ? ch.d.complete.lastIndexOf(true) : ch.n - 2;
  function settleRecord(e, d, tf, end) {
    if (e.version !== LOG_VERSION || e.res || !Number.isFinite(e.atr) || !(e.atr > 0) || !(tf > 0)) return false;
    const i0 = d.t.indexOf(e.t); if (i0 < 0) return false;
    for (let j = i0 + 1; j <= Math.min(end, i0 + 8); j++) {
      if (d.t[j] !== d.t[j - 1] + tf || !Number.isFinite(d.h[j]) || !Number.isFinite(d.l[j]) || d.h[j] < d.l[j]) { e.res = 'data_gap'; return true; }
      const win = e.side > 0 ? d.h[j] - e.px >= e.atr : e.px - d.l[j] >= e.atr;
      const lose = e.side > 0 ? e.px - d.l[j] >= e.atr : d.h[j] - e.px >= e.atr;
      if (win || lose) { e.res = lose ? 'failed' : 'worked'; return true; }
    }
    if (i0 + 8 <= end) { e.res = 'flat'; return true; }
    return false;
  }
  function settleLog(ch) {
    const log = readLog(); let changed = false;
    for (const e of log) {
      if (e.sym === ch.sym && e.tf === ch.tf && settleRecord(e, ch.d, ch.tf * 60, lastClosed(ch))) changed = true;
    }
    if (changed) writeLog(log); return log;
  }
  function absorption(ch, cache, vols, a, b) {
    const d = ch.d, out = [];
    const tf = ch.tf ? ch.tf * 60 : d.t[1] - d.t[0];
    const lv = keyLevels(ch), med = (arr) => { const s2 = arr.slice().sort((p, q) => p - q); return s2.length ? s2[s2.length >> 1] : 0; };
    const volAt = new Map(vols);
    for (let i = Math.max(a, 1); i <= Math.min(b, lastClosed(ch)); i++) {
      const A = cache[i]; if (!A || A.coarse || !A.vol) continue;
      const rg = [];
      for (let j = i - 1; j >= Math.max(0, i - 14); j--) {
        if (d.t[j + 1] - d.t[j] !== tf) break;
        rg.push(d.h[j] - d.l[j]);
      }
      const atr = rg.reduce((p, q) => p + q, 0) / rg.length;
      if (rg.length < 5 || !(atr > 0)) continue;
      const prev = vols.filter(q => q[0] < i && q[0] >= i - rg.length && !cache[q[0]]?.coarse).map(q => q[1]); if (prev.length < 5) continue;
      const m = med(prev); if (!m || A.vol < 1.5 * m) continue;
      const rngI = d.h[i] - d.l[i]; if (!(rngI > 0)) continue; const ratio = A.delta / A.vol, body = d.c[i] - d.o[i];
      let side = 0;   // +1 = sellers absorbed (bullish), -1 = buyers absorbed (bearish)
      if (ratio >= .2 && d.c[i] <= d.l[i] + .5 * rngI && body <= .3 * rngI) side = -1;        // buyers pushed, price closed in the lower half: they were absorbed
      else if (ratio <= -.2 && d.c[i] >= d.l[i] + .5 * rngI && body >= -.3 * rngI) side = 1;
      if (!side) continue;
      const ext = side < 0 ? d.h[i] : d.l[i], pad = .3 * atr, hit = lv.find(l => (!Number.isFinite(l.born) || l.born <= d.t[i]) && (side < 0 ? (ext >= l.lo - pad && ext <= l.hi + pad && l.hi >= d.c[i] - pad) : (ext <= l.hi + pad && ext >= l.lo - pad && l.lo <= d.c[i] + pad)));
      if (!hit) continue;
      // the other side takes over: the next closed candle has flow against the first and closes through the absorption candle's close
      const N = cache[i + 1], took = i + 1 <= lastClosed(ch) && d.t[i + 1] === d.t[i] + tf && N && !N.coarse && ((side < 0 && N.delta < 0 && d.c[i + 1] < d.c[i]) || (side > 0 && N.delta > 0 && d.c[i + 1] > d.c[i]));
      out.push({ i, side, level: hit.name, took: !!took, ratio, ext, atr, historyFrom: d.t[i - rg.length] });
    }
    return { out };
  }

  // ---------- drawing ----------
  function draw(ch, a, b) {
    const fp = ch.footprint; if (!fp || fp.key!==ch.sym || ch.end != null) {clearStatus(ch);return;} const st = store[fp.sym]; const x = ch.x, d = ch.d, tf = ch.tf * 60; dbg = { cells: 0, circles: 0, candles: 0, stacked: 0 };
    if (!st){showStatus(ch,['Executed footprint unavailable on this market']);return;}
    if (ch.w >= 26 && a < ch.n) { const need = Date.now() / 1000 - d.t[Math.max(0, a)]; if (ch.tf <= 15 && need > st.want && st.want < 24 * 3600) ensure(ch, fp.key, need + 3600); if ((st.klFrom === null || st.klFrom * 60 > d.t[Math.max(0, a - 2)]) && !st.klBusy && !st.klError) loadKlines(st, d.t[Math.max(0, a - 2)]); if (Date.now() - st.klAt > 30000 && !st.klBusy) refreshKlineTail(st); }
    const ref = d.c[Math.min(b, ch.n - 1)], px = Math.abs(ch.y(ref + 1) - ch.y(ref)), step = nice(px, st.tick, 10), rowH = px * step;
    const wide = ch.w >= 42 && rowH >= 9, fs = Math.max(7, Math.min(11, rowH * .72));
    const vols = [], cache = [], compact=[];
    for (let i = Math.max(0, a - 30); i <= Math.min(b, ch.n - 1); i++) { const t0 = d.t[i], t1 = t0 + tf; let A = null; if (venueRange(ch,t0,t1)&&!gapped(st, t0, t1) && ch.tf <= 15) { const L = levels(st, t0, t1, step); A = analyse(L.rows, st.tick, L.k); } if (!A&&venueRange(ch,t0,t1)) A = coarse(st, t0, t1, true); cache[i] = A; if (A) vols.push([i, A.vol]); if(i>=a){const total=venueRange(ch,t0,t1)?coarse(st,t0,t1,true):null;if(total)compact.push({i,v:total.vol,delta:total.delta});} }
    // Binance futures gold and your broker's gold differ by a few dollars (the basis), so the footprint is shifted to sit on the candles:
    // the offset is the median gap between the middle of each candle's traded range here and on your chart.
    const gaps = []; for (let i = Math.max(0, a - 30); i <= Math.min(b, ch.n - 1); i++) { const A = cache[i]; if (!A || A.coarse || !A.list.length) continue; let lo = Infinity, hi = -Infinity; for (const l of A.list) { if (l.r < lo) lo = l.r; if (l.r > hi) hi = l.r; } gaps.push(((lo + hi + 1) / 2) * A.k * st.tick - (d.h[i] + d.l[i]) / 2); }
    gaps.sort((p, q) => p - q); const off = gaps.length >= 3 ? gaps[gaps.length >> 1] : 0; dbg.offset = off; st.offset = off;
    const fy = p => ch.y(p - off);
    x.save(); x.beginPath(); x.rect(0, 0, ch.pw, ch.sc.h); x.clip(); x.textBaseline = 'middle';
    for (let i = a; i <= Math.min(b, ch.n - 1); i++) {
      const A = cache[i]; if (!A) continue; dbg.candles++; const X = ch.xOf(i), up = d.c[i] >= d.o[i], col = up ? COL.buy : COL.sell, half = ch.w * .42;
      // stacked imbalance zones run right until price closes through them
      for (const s of A.stacked) { const lo = fy((s.hi + 1) * A.k * st.tick), hi = fy(s.lo * A.k * st.tick), top = Math.min(lo, hi), h = Math.abs(hi - lo); let end = ch.pw;
        for (let j = i + 1; j <= Math.min(b, lastClosed(ch)); j++) { if (s.side > 0 ? d.c[j] < s.lo * A.k * st.tick - off : d.c[j] > (s.hi + 1) * A.k * st.tick - off) { end = ch.xOf(j); break; } }
        x.globalAlpha = .13; x.fillStyle = s.side > 0 ? COL.buy : COL.sell; x.fillRect(X - half, top, Math.max(2, end - X + half), Math.max(2, h)); x.globalAlpha = .55; x.fillRect(X - half, top, Math.max(2, end - X + half), 1); x.globalAlpha = 1; dbg.stacked++; }
      // candle body as a bold line, then the volume at each price
      x.fillStyle = col; const yo = ch.y(d.o[i]), yc = ch.y(d.c[i]); if (wide && !A.coarse) x.fillRect(X - 1, Math.min(yo, yc), 3, Math.max(2, Math.abs(yc - yo)));
      if (A.coarse) dbg.coarse = (dbg.coarse || 0) + 1;
      if (!wide && A.coarse && ch.w >= 30) {
        x.font = '700 9px system-ui,sans-serif'; x.textAlign = 'center'; x.fillStyle = '#e8edf2'; x.fillText(fq(A.vol), X, ch.y(d.h[i]) - 9);
        x.fillStyle = A.delta >= 0 ? COL.buy : COL.sell; x.fillText((A.delta >= 0 ? '+' : '−') + fq(Math.abs(A.delta)), X, ch.y(d.l[i]) + 11);
      }
      if (wide) {
        x.font = '600 ' + fs + 'px system-ui,sans-serif';
        for (const l of A.list) {
          const yT = fy((l.r + 1) * A.k * st.tick), yB = fy(l.r * A.k * st.tick), yc2 = (yT + yB) / 2, h = Math.max(2, Math.abs(yB - yT) - 1);
          if (l.r === A.poc) { x.globalAlpha = .16; x.fillStyle = COL.poc; x.fillRect(X - half, yc2 - h / 2, half * 2, h); x.globalAlpha = 1; }
          for (const [side, v, imb] of [[-1, l.bid, l.sellImb], [1, l.ask, l.buyImb]]) {
            if (!v) continue; const w = half - 4, bx = side < 0 ? X - 3 - w : X + 3;
            if (imb) { x.globalAlpha = .28; x.fillStyle = side > 0 ? COL.buy : COL.sell; x.fillRect(bx, yc2 - h / 2, w, h); x.globalAlpha = .9; x.strokeStyle = side > 0 ? COL.buy : COL.sell; x.lineWidth = 1; x.strokeRect(bx + .5, yc2 - h / 2 + .5, w - 1, h - 1); x.globalAlpha = 1; }
            x.fillStyle = imb ? '#f2f6fa' : COL.ink; x.textAlign = side < 0 ? 'right' : 'left'; x.fillText(fq(v), side < 0 ? X - 5 : X + 5, yc2); dbg.cells++;
          }
        }
        x.textAlign = 'center'; x.font = '700 ' + Math.max(8, fs) + 'px system-ui,sans-serif';
        x.fillStyle = '#e8edf2'; x.fillText(fq(A.vol), X, ch.y(d.h[i]) - 9);
        x.fillStyle = A.delta >= 0 ? COL.buy : COL.sell; x.fillText((A.delta >= 0 ? '+' : '−') + fq(Math.abs(A.delta)), X, ch.y(d.l[i]) + 11);
      }
    }
    // a circle on any candle trading well above its recent norm: teal when buyers were the aggressors, coral when sellers were
    const med = (arr) => { const s = arr.slice().sort((p, q) => p - q); return s.length ? s[s.length >> 1] : 0; };
    for (const [i, v] of vols) { if (i < a || i > b) continue; const prev = vols.filter(q => q[0] < i && q[0] >= i - 30).map(q => q[1]); if (prev.length < 5) continue; const m = med(prev); if (!m || v < 2.5 * m) continue;
      const A = cache[i], r = Math.max(10, Math.min(Math.max(14, ch.w * .9), 9 * Math.sqrt(v / m))), X = ch.xOf(i), Y = A.coarse ? ch.y((d.h[i] + d.l[i]) / 2) : fy(A.pocPrice + A.k * st.tick / 2), c = A.delta >= 0 ? COL.buy : COL.sell;
      x.globalAlpha = .22; x.fillStyle = c; x.beginPath(); x.arc(X, Y, r, 0, 7); x.fill(); x.globalAlpha = .9; x.strokeStyle = c; x.lineWidth = 1.5; x.stroke(); x.globalAlpha = 1; dbg.circles++; }
    // absorption marks
    { // Current key levels cannot certify historical signals. Evaluate the
      // last two closed bars only, and record only timely prospective evidence.
      const R = absorption(ch, cache, vols, Math.max(a, lastClosed(ch) - 1), b), log = settleLog(ch);
      const done = new Set(log.filter(e => e.version === LOG_VERSION && e.sym === ch.sym && e.tf === ch.tf).map(e => e.t + ':' + e.side));
      x.font = '700 10px system-ui,sans-serif'; x.textAlign = 'center';
      for (const e of R.out) { const X = ch.xOf(e.i), col = e.side > 0 ? COL.buy : COL.sell, up = e.side > 0, Y = up ? ch.y(d.l[e.i]) + 16 : ch.y(d.h[e.i]) - 16, txt = (e.took ? (up ? 'BUYERS TAKE OVER' : 'SELLERS TAKE OVER') : (up ? 'SELLERS ABSORBED' : 'BUYERS ABSORBED')) + ' @ ' + e.level;
        x.font = '700 ' + (e.took ? 11 : 10) + 'px system-ui,sans-serif'; const w = x.measureText(txt).width + 10, lx = Math.max(w / 2 + 2, Math.min(ch.pw - w / 2 - 2, X));
        x.globalAlpha = .92; x.fillStyle = 'rgba(8,10,14,.88)'; x.fillRect(lx - w / 2, Y - 8, w, 16); x.strokeStyle = col; x.lineWidth = e.took ? 2 : 1; x.strokeRect(lx - w / 2 + .5, Y - 8 + .5, w - 1, 15); x.globalAlpha = 1; x.fillStyle = col; x.fillText(txt, lx, Y);
        x.beginPath(); x.moveTo(X, up ? ch.y(d.l[e.i]) + 3 : ch.y(d.h[e.i]) - 3); x.lineTo(X + (up ? -4 : -4), up ? ch.y(d.l[e.i]) + 9 : ch.y(d.h[e.i]) - 9); x.lineTo(X + 4, up ? ch.y(d.l[e.i]) + 9 : ch.y(d.h[e.i]) - 9); x.closePath(); x.fill(); dbg.absorb = (dbg.absorb || 0) + 1;
      }
      const candidate = observe(ch,st,Date.now()/1000);
      if (candidate && !done.has(candidate.t+':'+candidate.side)) {
        const next=readLog(); next.push(candidate); writeLog(next); log.push(candidate);
      }
      var absLog = log.filter(e => e.version === LOG_VERSION && e.sym === ch.sym && e.tf === ch.tf); }
    x.restore();
    // The ordinary candles remain visible; at compact zoom show verified
    // completed venue totals, or a distinctly labelled OANDA count strip.
    dbg.venueBars=wide?0:activityStrip(ch,compact,'venue');
    const venueVisible=dbg.cells>0||dbg.venueBars>0||(wide&&dbg.coarse>0);
    dbg.quoteBars=venueVisible?0:activityStrip(ch,quoteBars(ch,a,b),'quote');
    const fresh=Number.isFinite(st.live)&&Date.now()-st.live>=0&&Date.now()-st.live<=15000&&Date.now()-st.lastT>=-2000&&Date.now()-st.lastT<=15000&&!st.dropped;
    let venueState=fresh?'observed recent trades':(st.trades?'trade feed stale':(st.error||st.klError||(st.wsFails||0)>=2?'venue unavailable':'waiting for trades'));
    const lines=[];
    if(venueVisible){
      lines.push(st.sym+' · Binance separate venue');
      lines.push(dbg.venueBars?'Completed venue qty / signed delta (colour)':dbg.cells?'Observed price levels · not fully reconciled':'Completed venue qty/delta');
      if(Math.abs(off)>=.05&&dbg.cells)lines.push('Price levels shifted to chart (estimated basis)');
      lines.push(venueState);
    }else{
      lines.push(dbg.quoteBars?'OANDA tick activity · '+dbg.quoteBars+' closed candles':'Executed footprint unavailable');
      if(dbg.quoteBars)lines.push('Price updates, not executed volume');
      lines.push('Venue footprint unavailable · '+venueState);
      if(ch.sym==='XAUUSD')lines.push(proxyText());
    }
    dbg.source=venueVisible?'venue':dbg.quoteBars?'oanda_quote_activity':'unavailable';
    const dn = (typeof absLog !== 'undefined' ? absLog : []).filter(e => e.res);
    const pending = (typeof absLog !== 'undefined' ? absLog : []).filter(e => !e.res).length;
    const comparable = dn.filter(e=>e.res!=='data_gap'), enhanced=comparable.filter(e=>e.absorptionDelta);
    if(venueVisible&&(dn.length||pending))lines.push('Matched research: '+comparable.filter(e=>e.res==='worked').length+'/'+comparable.length+' baseline; '+enhanced.filter(e=>e.res==='worked').length+'/'+enhanced.length+' subset; '+pending+' pending');
    showStatus(ch,lines);
  }

  // ---------- control ----------
  function apply() {
    for (const c of allCells()) {
      if (!on) {clearStatus(c.chart); if(c.chart.footprint){c.chart.footprint=null;c.chart.paint();}continue; }
      const m = MAP[c.sym]; if (!m) { c.chart.footprint = null;showStatus(c.chart,['Executed footprint unavailable on this market']);c.chart.paint();continue; }
      const had = c.chart.footprint; ensure(c.chart, c.sym, c.chart.tf >= 60 ? 1800 : 4 * 3600); c.chart.footprint = { sym: m[0], key: c.sym }; if (!had || had.sym !== m[0]) c.chart.paint();
    }
  }
  // keep new charts and symbol changes in step, and redraw as trades arrive
  if (typeof window !== 'undefined') setInterval(() => { if (!on||document.hidden) return; apply();pollProxy(); for (const c of allCells()) if (c.chart.footprint) c.chart.paint(); }, 1000);
  function set(v) { on = !!v; try { localStorage.setItem(KEY, on ? '1' : '0'); } catch { } apply();if(on)pollProxy();else{proxyRequest?.abort();proxyRequest=null;proxy=null;proxyAt=proxySeenAt=-Infinity;}
    if (on && typeof toast === 'function') toast(allCells().some(c => MAP[c.sym]) ? 'Footprint on: executed venue data where available; OANDA quote activity is separate' : 'Footprint needs real trade data: it works on Gold, Bitcoin and Ethereum'); }
  function replaceBody(ch,i,b){
    const st=store[ch.footprint?.sym];if(!st||ch.footprint?.key!==ch.sym||ch.w<42||ch.tf>15||ch.tf<1||!ch.d?.t)return false;
    const t0=ch.d.t[i],t1=t0+ch.tf*60,ref=ch.d.c[Math.min(b,ch.n-1)],px=Math.abs(ch.y(ref+1)-ch.y(ref));
    if(!Number.isFinite(px)||px*nice(px,st.tick,10)<9||!venueRange(ch,t0,t1)||gapped(st,t0,t1))return false;
    for(let m=t0/60;m<t1/60;m++)for(const row of st.mins.get(m)?.values()||[])if(row.every(v=>Number.isFinite(v)&&v>=0)&&row.some(v=>v>0))return true;
    return false;
  }
  const api = { on: () => on, set, toggle: () => set(!on), apply, replaceBody, supported: s => !!MAP[s], debug: () => ({ ...dbg }), store, draw, _t: { ingest, levels, analyse, newStore, nice, fq, gapped, absorption, coarse, settleRecord, setKline, researchCoverage, freezeLevels, matchedObservation, tradeUrl, parseWsTrade, beforeLive,quoteBars,parseProxy,venueRange } };
  if (typeof module !== 'undefined') module.exports = api;
  return api;
})();
if (typeof window !== 'undefined') window.Footprint = Footprint;
