/* Browser-observed Binance XAUUSDT aggregates and sampled resting book.
   Separate venue; not OANDA/COMEX, not reconciled execution or retained server research.
   Routed endpoints: https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/websocket-market-streams/Important-WebSocket-Change-Notice */
const OrderFlow = (() => {
  const STEP = .25, HALF = 80, FRESH = 15000, MAX_TRADES = 20000;
  const URLS = { trade: 'wss://fstream.binance.com/market/stream?streams=xauusdt@aggTrade',
    book: 'wss://fstream.binance.com/public/stream?streams=xauusdt@bookTicker' };
  const SNAP = 'https://fapi.binance.com/fapi/v1/depth?symbol=XAUUSDT&limit=500';
  const SNAP_MS = 5000, SERVER_MS = 30000;
  const feed = () => ({ ws: null, timer: 0, tries: 0, state: 'inactive', id: -1, sign: '', event: 0, received: 0, since: null, segment: 0, gaps: 0 });
  const S = { feeds: {trade:feed(),book:feed()}, cols: [], trades: [], mids: [], absorb: [], learning: true, mid: null,
    running: false, generation: 0, panel: null, snap: null, snapAt: -Infinity, depthAt: 0, depthEvent: 0, depthId: -1, depthSign: '', depthState: 'waiting', depthBlocked: false,
    server: null, serverAt: -Infinity, serverText: 'Retained server research: waiting for status', serverSeen: 0,
    status: 'Browser observation inactive', paused: false, opt: { bucket: .5, mins: 15, big: 0 } };
  const now = () => Date.now() / 1000;
  const number = v => (typeof v === 'string' && /^\d+(?:\.\d+)?$/.test(v) && v.length <= 32) || typeof v === 'number'
    ? Number.isFinite(+v) && +v > 0 && +v <= 1e12 ? +v : null : null;
  const id = v => Number.isSafeInteger(v) && v >= 0;
  const eventTime = (v,at) => id(v) && v > 0 && at-v >= -2000 && at-v <= FRESH;
  const fresh = (f,at=Date.now()) => f.state === 'receiving' && f.received > 0 && at-f.received >= 0 && at-f.received <= FRESH && eventTime(f.event,at);
  function parseTrade(m,at=Date.now()) {
    const d=m?.data;
    if(m?.stream!=='xauusdt@aggTrade'||d?.e!=='aggTrade'||d.s!=='XAUUSDT'||(d.st!=null&&d.st!==1)||!id(d.a)||!eventTime(d.T,at)||typeof d.m!=='boolean')return null;
    const p=number(d.p),q=number(d.q);
    return p!==null&&q!==null?{id:d.a,t:d.T,p,q,buy:!d.m}:null;
  }
  function parseBook(m,at=Date.now()) {
    const d=m?.data;
    if(m?.stream!=='xauusdt@bookTicker'||d?.e!=='bookTicker'||d.s!=='XAUUSDT'||!id(d.u)||!eventTime(d.T,at))return null;
    const bid=number(d.b),ask=number(d.a),bq=number(d.B),aq=number(d.A);
    return bid!==null&&ask!==null&&bq!==null&&aq!==null&&bid<=ask?{id:d.u,t:d.T,bid,ask,bq,aq}:null;
  }
  function parseDepth(d,at=Date.now()) {
    if(!id(d?.lastUpdateId)||!eventTime(d.T,at)||!eventTime(d.E,at)||d.T>d.E)return null;
    function side(rows,descending) {
      if(!Array.isArray(rows)||!rows.length||rows.length>500)return null;
      let prev=null;const out=[];
      for(const r of rows){if(!Array.isArray(r)||r.length!==2)return null;
        const p=number(r[0]),q=number(r[1]);if(p===null||q===null||(prev!==null&&(descending?p>=prev:p<=prev)))return null;
        out.push([p,q]);prev=p;
      }return out;
    }
    const bids=side(d.bids,true),asks=side(d.asks,false);
    return bids&&asks&&bids[0][0]<=asks[0][0]?{id:d.lastUpdateId,t:d.E,bids,asks}:null;
  }
  function gap(f) { if(f.since!==null)f.gaps++;f.since=null;f.received=0;f.segment++; }
  function accept(kind,d,at=Date.now()) {
    const f=S.feeds[kind];if(!d)return false;
    const sign=JSON.stringify(d);
    if(d.id<=f.id){
      // Replays/late IDs never count twice or renew freshness.
      if(d.id===f.id&&sign!==f.sign)gap(f);
      return false;
    }
    if(d.t<f.event){gap(f);return false;}
    if((kind==='trade'&&f.id>=0&&d.id!==f.id+1)||(f.received&&at-f.received>FRESH))gap(f);
    f.id=d.id;f.sign=sign;f.event=d.t;f.received=at;f.state='receiving';f.tries=0;
    if(f.since===null)f.since=Math.max(d.t,at);
    if(kind==='trade'){
      S.trades.push({t:d.t/1000,p:d.p,q:d.q,buy:d.buy});
      if(S.trades.length>MAX_TRADES){S.trades.splice(0,Math.min(1000,S.trades.length));f.since=Math.max(f.since,S.trades[0].t*1000+1);}
    }else{
      S.mid=(d.bid+d.ask)/2;
      const last=S.mids[S.mids.length-1];
      if(!last||last[2]!==f.segment||d.t/1000-last[0]>=.25)S.mids.push([d.t/1000,S.mid,f.segment]);
      if(S.mids.length>9000){S.mids.splice(0,500);f.since=Math.max(f.since,S.mids[0][0]*1000);}
    }
    return true;
  }
  function trim() {
    const keep=now()-35*60;
    for(const [key,limit] of [['cols',440],['trades',MAX_TRADES],['mids',9000],['absorb',100]]){
      const rows=S[key];let n=0;while(n<rows.length&&(key==='mids'?rows[n][0]:rows[n].t)<keep)n++;
      if(n||rows.length>limit)rows.splice(0,Math.max(n,rows.length-limit));
    }
  }
  const visible = () => !!S.panel?.cv?.isConnected && !document.hidden && S.panel.cv.getClientRects().length>0;
  function retry(kind,gen){
    const f=S.feeds[kind]; if(!S.running||gen!==S.generation||!visible())return;
    if(++f.tries>6){f.state='unavailable';return;}
    f.state='reconnecting';f.timer=setTimeout(()=>connect(kind,gen),Math.min(30000,1000*2**(f.tries-1)));
  }
  function connect(kind,gen){
    const f=S.feeds[kind]; if(!S.running||gen!==S.generation||!visible()||f.ws)return;
    let ws;try{ws=new WebSocket(URLS[kind]);}catch{retry(kind,gen);return;}
    f.ws=ws;f.state='connecting';
    const current=()=>S.running&&gen===S.generation&&f.ws===ws;
    ws.onopen=()=>{if(current())f.state='waiting for valid events';};
    ws.onmessage=e=>{if(!current()||!visible())return;try{
      if(typeof e.data!=='string'||e.data.length>8192){gap(f);return;}
      const msg=JSON.parse(e.data), at=Date.now(), d=kind==='trade'?parseTrade(msg,at):parseBook(msg,at);
      if(!d){gap(f);return;}accept(kind,d,at);
    }catch{gap(f);}};
    ws.onclose=()=>{if(!current())return;f.ws=null;gap(f);retry(kind,gen);};
    ws.onerror=()=>{if(current())try{ws.close();}catch{}};
  }
  async function snap(){
    if(!S.running||!visible()||S.depthBlocked||S.snap||Date.now()-S.snapAt<SNAP_MS||(!fresh(S.feeds.trade)&&!fresh(S.feeds.book)))return;
    const gen=S.generation,ctrl=new AbortController();S.snap=ctrl;S.snapAt=Date.now();
    const timer=setTimeout(()=>ctrl.abort(),6000);
    try{
      const r=await fetch(SNAP,{cache:'no-store',signal:ctrl.signal});
      if(!S.running||gen!==S.generation||!visible())return;
      if([403,418,429,451].includes(r.status)){S.depthBlocked=true;S.depthState='restricted; polling stopped';return;}
      if(!r.ok)throw Error('snapshot unavailable');
      const raw=await r.text();if(raw.length>524288)throw Error('oversize snapshot');
      const at=Date.now(),d=parseDepth(JSON.parse(raw),at);
      if(!S.running||gen!==S.generation||!visible())return;
      if(!d||d.id<S.depthId||d.t<S.depthEvent)throw Error('invalid snapshot');
      const sign=JSON.stringify([d.bids,d.asks]);if(d.id===S.depthId&&sign!==S.depthSign)throw Error('conflicting snapshot');
      const lo=Math.floor((d.bids[0][0]+d.asks[0][0])/2/STEP)-HALF,arr=new Float32Array(HALF*2);
      for(const [p,q] of [...d.bids,...d.asks]){const i=Math.floor(p/STEP)-lo;if(i>=0&&i<arr.length)arr[i]+=q;}
      S.depthId=d.id;S.depthSign=sign;S.depthAt=at;S.depthEvent=d.t;S.depthState='sampled';S.cols.push({t:d.t/1000,lo,arr});trim();
    }catch{if(S.running&&gen===S.generation&&visible())S.depthState='unavailable';}
    finally{clearTimeout(timer);if(S.snap===ctrl)S.snap=null;}
  }
  function start(){
    if(S.running||!visible()||S.paused)return;
    S.running=true;const gen=++S.generation;
    for(const kind of ['trade','book']){const f=S.feeds[kind];gap(f);f.tries=0;connect(kind,gen);}
  }
  function stop(){
    if(!S.running)return;
    S.running=false;++S.generation;
    for(const f of Object.values(S.feeds)){clearTimeout(f.timer);f.timer=0;const ws=f.ws;f.ws=null;gap(f);f.state='inactive';try{ws?.close();}catch{}}
    if(S.snap){S.snap.abort();S.snap=null;}S.depthAt=0;if(!S.depthBlocked)S.depthState='waiting';
  }
  function refreshFreshness(at=Date.now()){
    for(const f of Object.values(S.feeds))if(f.state==='receiving'&&!fresh(f,at)&&f.since!==null)gap(f);
  }
  const coverage = (at=Date.now()) => {
    const t=S.feeds.trade,b=S.feeds.book;
    return {trade:fresh(t,at),book:fresh(b,at),tradeSeconds:fresh(t,at)&&t.since!==null?Math.max(0,(at-t.since)/1000):0,
      bookSeconds:fresh(b,at)&&b.since!==null?Math.max(0,(at-b.since)/1000):0};
  };
  function browserStatus(at=Date.now()){
    const c=coverage(at),t=S.feeds.trade,b=S.feeds.book;
    return 'Browser trades: '+(c.trade?'receiving ('+Math.floor(c.tradeSeconds)+'s local coverage)':t.state==='receiving'?'stale / coverage unknown':t.state)
      +' · book ticker: '+(c.book?'receiving':b.state==='receiving'?'stale':b.state)
      +' · depth: '+(S.depthBlocked?S.depthState:S.depthState==='unavailable'?'unavailable; previous samples retained':S.depthAt&&at-S.depthAt<=FRESH&&eventTime(S.depthEvent,at)?'sampled':S.depthState==='sampled'?'stale':S.depthState)
      +(S.paused?' · paused':'');
  }
  const count=v=>Number.isSafeInteger(v)&&v>=0?v:null;
  function formatServer(d){
    if(d?.version!=='orderflow-status-aggregate-v1')return 'Retained server research: unavailable';
    const v=d.venue_evidence||{},r=v.recent||{},p=d.prospective||{},c=p.counts||{};
    const n=count(r.receipt_checked_minutes),den=count(r.expected_completed_minutes),suffix=count(r.contiguous_verified_suffix_minutes),missing=count(r.missing_minutes),conflict=count(r.conflict_minutes);
    let text='Retained server research: '+(n!==null&&den!==null&&n<=den&&suffix!==null&&suffix<=n?n+'/'+den+' recent minutes checked · '+suffix+' contiguous'+(missing!==null&&conflict!==null&&missing+conflict<=den?' · '+missing+' missing / '+conflict+' conflict':''):v.state==='not_initialized'?'storage not initialized':'coverage unavailable');
    const pending=count(c.pending),frozen=count(c.frozen),unavailable=count(c.unavailable),unchecked=count(c.uninspected_cases),corrupt=count(c.corrupt_cases),overdue=count(c.pending_past_deadline),orphan=count(c.orphan_observations);
    if(pending!==null&&frozen!==null&&unavailable!==null&&unchecked!==null&&corrupt!==null){
      text+=' · '+frozen+' frozen · '+pending+' pending'+(overdue!==null&&overdue<=pending&&overdue?' ('+overdue+' overdue)':'')+' · '+unavailable+' unavailable';
      if(unchecked||corrupt||orphan)text+=' · '+unchecked+' uninspected / '+corrupt+' corrupt'+(orphan?' / '+orphan+' orphan':'');
    }else text+=' · '+(p.state==='not_initialized'?'no prospective ledger':'prospective status unavailable');
    const proxy=d.oanda_quote_activity_proxy, q=proxy?.quote_activity;
    const validCount=n=>Number.isSafeInteger(n)&&n>=0;
    if(proxy?.state==='observed_contiguous_samples'&&q&&validCount(q.up_midpoint)&&validCount(q.down_midpoint)&&validCount(q.unchanged_midpoint))
      text+=' · OANDA quote proxy: '+q.up_midpoint+' up / '+q.down_midpoint+' down / '+q.unchanged_midpoint+' unchanged (not executed volume)';
    else if(proxy)text+=' · OANDA quote proxy unavailable or gapped';

    return text+' · not browser coverage or source entitlement';
  }
  function stopServer(){if(S.server){S.server.abort();S.server=null;}}
  async function pollServer(){
    if(!visible()||S.server||Date.now()-S.serverAt<SERVER_MS)return;
    const ctrl=new AbortController();S.server=ctrl;S.serverAt=Date.now();const timeout=setTimeout(()=>ctrl.abort(),8000);
    try{const r=await fetch('/api/desk/orderflow-status',{cache:'no-store',signal:ctrl.signal});if(!r.ok)throw Error();
      const raw=await r.text();if(raw.length>32768)throw Error();const d=JSON.parse(raw);if(S.server===ctrl&&visible()){S.serverText=formatServer(d);S.serverSeen=Date.now();}
    }catch{if(S.server===ctrl&&visible()){S.serverText='Retained server research: status unavailable';S.serverSeen=Date.now();}}
    finally{clearTimeout(timeout);if(S.server===ctrl)S.server=null;}
  }

  /* Experimental pressure/stall heuristic, not verified absorption or a signal. Browser-only observed data. */
  const med = a => { if (!a.length) return 0; const b = [...a].sort((x, y) => x - y); return b[Math.floor(b.length / 2)]; };
  function detect(t1 = now(), trades = S.trades, mids = S.mids, since = -Infinity) {
    const W = 30, N = 18; let have = 0; const bv = [], sv = [], rg = [];
    for (let i = 1; i <= N; i++) {
      const a = t1 - (i + 1) * W, b = t1 - i * W, m = mids.filter(q => q[0] >= a && q[0] < b);
      if(a<since)continue;
      if (m.length < 8) continue; have++;
      let u = 0, d = 0; for (const q of trades) if (q.t >= a && q.t < b) (q.buy ? (u += q.q) : (d += q.q));
      bv.push(u); sv.push(d); rg.push(Math.max(...m.map(q => q[1])) - Math.min(...m.map(q => q[1])));
    }
    S.learning = have < 6; if (S.learning) return [];
    const w0 = t1 - W, m = mids.filter(q => q[0] >= w0 && q[0] <= t1); if (m.length < 8) return [];
    const typ = Math.max(.3, med(rg)), disp = m[m.length - 1][1] - m[0][1];
    let u = 0, d = 0, up = 0, dp = 0; for (const q of trades) if (q.t >= w0 && q.t <= t1) { if (q.buy) { u += q.q; up += q.p * q.q; } else { d += q.q; dp += q.p * q.q; } }
    const out = [], need = side => Math.max(4, 2.5 * med(side));
    if (u >= need(bv) && u > 1.5 * d && disp <= .25 * typ) out.push({ side: 'buy', p: up / u, vol: u, t: t1, move: disp });
    if (d >= need(sv) && d > 1.5 * u && disp >= -.25 * typ) out.push({ side: 'sell', p: dp / d, vol: d, t: t1, move: disp });
    return out;
  }
  function scanAbsorb() {
    const c=coverage();
    if(S.paused||!c.trade||!c.book||Math.min(c.tradeSeconds,c.bookSeconds)<210){S.learning=true;return;}
    for (const e of detect(now(),S.trades,S.mids,Math.max(S.feeds.trade.since,S.feeds.book.since)/1000)) { const last = [...S.absorb].reverse().find(a => a.side === e.side); if (!last || e.t - last.t > 25) S.absorb.push(e); else if (e.vol > last.vol) { last.vol = e.vol; last.p = e.p; } }
  }

  const ramp = v => v < .25 ? `rgba(24,52,96,${.25 + v * 2})` : v < .55 ? `rgb(${30 + (v - .25) * 100},${90 + (v - .25) * 330},${150 + (v - .25) * 250})` : v < .8 ? `rgb(${60 + (v - .55) * 700},${190 + (v - .55) * 120},255)` : `rgb(255,${225 + (v - .8) * 120},${110 - (v - .8) * 300})`;

  function draw(cv) {
    const dpr = devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight; if (!w || !h) return;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
    const x = cv.getContext('2d'); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.fillStyle = '#0d1824'; x.fillRect(0, 0, w, h);
    const t1 = now(), t0 = t1 - S.opt.mins * 60, padR = 54, padB = 18, W = w - padR, H = h - padB;
    const mids = S.mids.filter(m => m[0] >= t0 && m[0] <= t1), trades = S.trades.filter(t => t.t >= t0 && t.t <= t1);
    if (!mids.length && !trades.length) { x.fillStyle = '#8b94a3'; x.font = '13px system-ui'; x.fillText(S.status, 14, 24); return; }
    let lo = Infinity, hi = -Infinity; for (const m of mids) { lo = Math.min(lo, m[1]); hi = Math.max(hi, m[1]); } for (const t of trades) { lo = Math.min(lo, t.p); hi = Math.max(hi, t.p); }
    const span = Math.max(hi - lo, 3), mid = (hi + lo) / 2; lo = mid - span * .65; hi = mid + span * .65;
    const X = t => (t - t0) / (t1 - t0) * W, Y = p => H - (p - lo) / (hi - lo) * H, bin = S.opt.bucket;
    // resting orders
    const cols = S.cols.filter(c => c.t >= t0 - 2), cw = Math.max(1.5, W / (S.opt.mins * 60) * 1.05);
    const bins = Math.max(1, Math.round(bin / STEP)), grid = [];
    let all = [];
    for (const c of cols) {
      const g = new Map();
      for (let i = 0; i < c.arr.length; i++) { const q = c.arr[i]; if (!q) continue; const p = (c.lo + i) * STEP, k = Math.floor(p / bin); if (p >= lo - bin && p <= hi + bin) g.set(k, (g.get(k) || 0) + q); }
      grid.push([c.t, g]); for (const v of g.values()) all.push(v);
    }
    all.sort((a, b) => a - b); const top = all.length ? all[Math.floor(all.length * .97)] || all[all.length - 1] : 1;
    const bh = Math.max(1.5, (bin / (hi - lo)) * H);
    for (const [t, g] of grid) for (const [k, v] of g) { const f = Math.min(1, Math.sqrt(v / top)); if (f < .08) continue; x.fillStyle = ramp(f); x.fillRect(X(t), Y((k + 1) * bin), cw, bh + .6); }
    // price line
    x.strokeStyle = '#e8edf5'; x.lineWidth = 1.5; x.beginPath(); mids.forEach((m, i) => i && m[2]===mids[i-1][2] && m[0]-mids[i-1][0]<=15 ? x.lineTo(X(m[0]), Y(m[1])) : x.moveTo(X(m[0]), Y(m[1]))); x.stroke();
    // executed trades, grouped so a burst reads as one bubble
    const gb = new Map(); for (const t of trades) { const k = Math.floor(t.t / 2) + ':' + Math.floor(t.p / bin); const g = gb.get(k) || { t: 0, p: 0, v: 0, b: 0, s: 0, n: 0 }; g.t += t.t * t.q; g.p += t.p * t.q; g.v += t.q; g[t.buy ? 'b' : 's'] += t.q; g.n++; gb.set(k, g); }
    const bub = [...gb.values()].map(g => ({ t: g.t / g.v, p: g.p / g.v, v: g.v, b: g.b, s: g.s })).filter(g => g.v >= S.opt.big);
    const maxV = Math.max(1e-9, ...bub.map(g => g.v));
    bub.sort((a, b) => a.v - b.v);
    for (const g of bub) {
      const r = 3 + 30 * Math.sqrt(g.v / maxV), cx = X(g.t), cy = Y(g.p), buy = g.b >= g.s;
      x.beginPath(); x.arc(cx, cy, r, 0, 7); x.fillStyle = buy ? 'rgba(76,214,160,.55)' : 'rgba(255,105,90,.55)'; x.fill(); x.lineWidth = 1; x.strokeStyle = buy ? 'rgba(160,255,215,.9)' : 'rgba(255,175,165,.9)'; x.stroke();
      if (r > 15) { x.fillStyle = '#fff'; x.font = 'bold 10px system-ui'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(g.v >= 100 ? Math.round(g.v) : g.v.toFixed(1), cx, cy); }
    }
    // absorption markers
    x.font = 'bold 10px system-ui';
    for (const a of S.absorb) {
      if (a.t < t0) continue; const cx = X(a.t), cy = Y(a.p), buy = a.side === 'buy', col = buy ? '#ffb020' : '#27d3ff';
      x.strokeStyle = col; x.lineWidth = 2; x.setLineDash([5, 3]); x.beginPath(); x.moveTo(Math.max(0, X(a.t - 30)), cy); x.lineTo(cx, cy); x.stroke(); x.setLineDash([]);
      const txt = (buy ? 'BUY PRESSURE / STALL? ' : 'SELL PRESSURE / STALL? ') + a.vol.toFixed(0) + ' qty', tw = x.measureText(txt).width + 12, lx = Math.min(W - tw - 2, Math.max(2, cx - tw)), ly = buy ? cy - 22 : cy + 6;
      x.fillStyle = 'rgba(13,24,36,.92)'; x.fillRect(lx, ly, tw, 16); x.lineWidth = 1; x.strokeRect(lx, ly, tw, 16); x.fillStyle = col; x.textAlign = 'left'; x.textBaseline = 'middle'; x.fillText(txt, lx + 6, ly + 8);
    }
    // axes
    x.textAlign = 'left'; x.textBaseline = 'middle'; x.font = '10px system-ui'; x.fillStyle = '#9aa4b2';
    const stepP = span > 20 ? 5 : span > 8 ? 2 : span > 4 ? 1 : .5;
    for (let p = Math.ceil(lo / stepP) * stepP; p < hi; p += stepP) { const y = Y(p); x.fillStyle = 'rgba(255,255,255,.06)'; x.fillRect(0, y, W, 1); x.fillStyle = '#9aa4b2'; x.fillText(p.toFixed(2), W + 6, y); }
    x.textBaseline = 'alphabetic'; x.textAlign = 'center';
    for (let m = 0; m <= S.opt.mins; m += S.opt.mins > 15 ? 5 : S.opt.mins > 5 ? 3 : 1) { const t = t1 - m * 60; x.fillStyle = '#9aa4b2'; x.fillText(m ? '-' + m + 'm' : 'now', Math.min(W - 12, X(t)), h - 4); }
    if (S.mid != null && fresh(S.feeds.book)) { const y = Y(S.mid); x.fillStyle = '#2962ff'; x.fillRect(W, y - 8, padR, 16); x.fillStyle = '#fff'; x.textAlign = 'left'; x.textBaseline = 'middle'; x.fillText(S.mid.toFixed(2), W + 6, y); }
  }
  function stats() {
    const end=now(), t = end - 60, r = S.trades.filter(q => q.t >= t && q.t <= end); let b = 0, s = 0, big = 0; for (const q of r) { (q.buy ? (b += q.q) : (s += q.q)); big = Math.max(big, q.q); }
    return { b, s, big, n: r.length };
  }
  function mount(P) {
    if(S.panel?.P===P&&S.panel.cv.isConnected)return;
    stop();stopServer();
    P.innerHTML = `<div class="ofhead"><b>Order flow</b> <span class="mu">Binance XAUUSDT perpetual · separate venue, not broker or COMEX data</span>
      <div class="row"><span id="ofStatus" class="note"></span>
      <select id="ofBucket" aria-label="Price bucket"><option value="0.25">0.25 USDT rows</option><option value="0.5">0.50 USDT rows</option><option value="1">1 USDT rows</option><option value="2">2 USDT rows</option></select>
      <select id="ofMins" aria-label="Time window"><option value="5">5 min</option><option value="15">15 min</option><option value="30">30 min</option></select>
      <select id="ofBig" aria-label="Bubble size filter"><option value="0">All aggregates</option><option value="1">1 qty and up</option><option value="5">5 qty and up</option><option value="20">20 qty and up</option></select>
      <button class="sec" id="ofPause">Pause</button> <button class="sec" id="ofFoot">Footprint on chart</button> <button class="sec" id="ofHeat">Broker quote heatmap on chart</button></div>
      <p class="note" id="ofStats"></p><p class="note" id="ofAbs"></p><p class="note" id="ofServer"></p></div>
      <canvas id="ofCanvas" style="width:100%;height:calc(100% - 154px);min-height:220px;display:block;border-radius:8px"></canvas>
      <p class="note">Browser-observed aggregate fills (green = taker buy, red = taker sell), sized by native venue quantity, not broker volume. Heatmap shows sampled limited-depth resting book (500 levels per side, every 5s when available). Gaps and unseen trades are not filled. Pressure/stall hints are experimental, not proven absorption or trade signals. Server research is a separate retained evidence store.</p>`;
    const $ = q => P.querySelector(q), cv = $('#ofCanvas'), panel={P,cv};
    S.panel=panel;
    $('#ofBucket').value = S.opt.bucket; $('#ofMins').value = S.opt.mins; $('#ofBig').value = S.opt.big;
    $('#ofBucket').onchange = e => S.opt.bucket = +e.target.value; $('#ofMins').onchange = e => S.opt.mins = +e.target.value; $('#ofBig').onchange = e => S.opt.big = +e.target.value;
    $('#ofPause').textContent = S.paused ? 'Resume' : 'Pause';
    $('#ofFoot').onclick = () => { window.Footprint?.set(true); document.querySelector('[data-v=chart]')?.click(); document.body.classList.add('notray'); };
    $('#ofHeat').onclick = () => { window.QuoteHeatmap?.set(true); document.querySelector('[data-v=chart]')?.click(); document.body.classList.add('notray'); };
    $('#ofPause').onclick = e => { S.paused = !S.paused; e.target.textContent = S.paused ? 'Resume' : 'Pause'; if(S.paused)stop();else start(); };
    const tick = () => {
      if(S.panel!==panel)return;
      if(!cv.isConnected){stop();stopServer();S.panel=null;return;}
      if(!visible()){stop();stopServer();setTimeout(tick,800);return;}
      if(!S.paused)start();else stop();
      refreshFreshness();trim();snap();pollServer();
      const c=coverage(),q=stats(),d=q.b-q.s;
      S.status=browserStatus();$('#ofStatus').textContent=S.status;
      $('#ofStats').textContent=!c.trade?'Browser trades: unavailable / stale; last minute not certified':
        `Browser observed last minute (${c.tradeSeconds<60?'partial':'local continuity only'}): buy ${q.b.toFixed(1)} qty · sell ${q.s.toFixed(1)} qty · net ${d.toFixed(1)} · ${q.n} aggregates`;
      scanAbsorb();
      const ab=c.trade&&c.book&&Math.min(c.tradeSeconds,c.bookSeconds)>=210?S.absorb.filter(a=>a.t>now()-45).map(a=>(a.side==='buy'?'Buy':'Sell')+' pressure/stall hint near '+a.p.toFixed(2)):[];
      $('#ofAbs').textContent=ab.length?ab.join(' · ')+' (unverified)':S.learning?'Pressure/stall: insufficient continuous local observations':'Pressure/stall: no hint in observed window';
      $('#ofServer').textContent=S.serverText+(S.serverSeen?' · checked '+Math.max(0,Math.floor((Date.now()-S.serverSeen)/1000))+'s ago':'');
      draw(cv);setTimeout(tick,400);
    };
    tick();
  }
  if(typeof document!=='undefined')document.addEventListener('visibilitychange',()=>{if(document.hidden){stop();stopServer();}});
  if(typeof window!=='undefined')window.addEventListener('pagehide',()=>{stop();stopServer();});
  return {mount,start,stop,state:S,draw,detect,_t:{parseTrade,parseBook,parseDepth,accept,coverage,browserStatus,formatServer,refreshFreshness}};
})();
if(typeof module!=='undefined')module.exports=OrderFlow;

/* Native OANDA price-bucket heatmap. Quotes are account-specific indicative
   available liquidity, NOT resting exchange orders, contract volume, or fills.
   Every cell is based on a sampled accepted provider event; no interpolation. */
const QuoteHeatmap=(()=>{
  const KEY='hzQuoteHeatmap', URL='/api/chart-quoted-liquidity', WINDOW=2100, MAX=420, POLL=5000;
  let enabled=false;try{enabled=localStorage.getItem(KEY)==='1';}catch{}
  let samples=[],epoch=null,environment=null,req=null,lastPoll=-Infinity,seen=0,sourceNow=0,state='waiting',dbg={cells:0};
  const chartCells=()=>typeof cells!=='undefined'?cells:[];
  const active=()=>typeof document!=='undefined'&&!document.hidden&&enabled&&chartCells().some(c=>c.sym==='XAUUSD'&&c.chart.sym==='XAUUSD'&&c.chart.end==null&&c.chart.el?.isConnected&&c.chart.el.getClientRects().length>0);
  function parse(d){
    if(d?.version!=='oanda-quoted-liquidity-v1'||d.source!=='OANDA XAU_USD account-specific quoted liquidity'||
       !['practice','live',null].includes(d.environment)||typeof d.epoch!=='string'||! /^[a-f0-9]{16}$/.test(d.epoch)||
       !Number.isFinite(d.as_of_s)||d.as_of_s<=0||!['observed','unavailable'].includes(d.state)||
       d.sample_interval_s!==5||d.history_window_s!==WINDOW||!Number.isSafeInteger(d.sample_count)||d.sample_count<0||d.sample_count>MAX||
       !Array.isArray(d.samples)||d.samples.length>MAX||d.samples.length>d.sample_count)return null;
    function side(rows,desc){
      if(!Array.isArray(rows)||rows.length<1||rows.length>64)return false;
      let prev=null,positive=false;
      for(const r of rows){
        if(!Array.isArray(r)||r.length!==2||!Number.isFinite(r[0])||r[0]<=0||r[0]>1e9||
           !Number.isFinite(r[1])||r[1]<0||r[1]>1e12||(prev!==null&&(desc?r[0]>=prev:r[0]<=prev)))return false;
        prev=r[0];positive||=r[1]>0;
      }
      return positive;
    }
    let prev=-Infinity;
    for(const r of d.samples){
      if(!Number.isFinite(r?.t)||r.t<=prev||r.t>d.as_of_s+3||r.t<d.as_of_s-WINDOW||
         !side(r.bids,true)||!side(r.asks,false)||r.bids[0][0]>r.asks[0][0])return null;
      prev=r.t;
    }
    return d;
  }
  function merge(d,at=Date.now()){
    if(epoch!==d.epoch||environment!==d.environment){samples=[];epoch=d.epoch;environment=d.environment;}
    const last=samples.at(-1)?.t??-Infinity;
    for(const r of d.samples)if(r.t>last)samples.push(r);
    samples=samples.filter(r=>r.t>=d.as_of_s-WINDOW&&r.t<=d.as_of_s+3).slice(-MAX);
    state=d.state;seen=at;sourceNow=d.as_of_s;
  }
  function statusText(){
    if(!seen)return state==='restricted'?'Sign in to view account quote liquidity':state==='unavailable'?'Broker quote buckets unavailable':'Waiting for sampled broker quote liquidity';
    if(Date.now()-seen>15000)return 'Source stale · previously observed samples only';
    if(state!=='observed')return 'Current broker depth unavailable · observed history only';
    const last=samples.at(-1);
    const age=last?Math.max(0,Math.floor(sourceNow-last.t+(Date.now()-seen)/1000)):null;
    return age===null?'No valid quote samples':age>15?'Latest sample stale · '+age+'s ago':'Latest sample '+age+'s ago · '+samples.length+' observed';
  }
  function clearStatus(ch){ch.quoteHeatmapStatus?.remove();ch.quoteHeatmapStatus=null;}
  function status(ch,line){
    if(typeof document==='undefined'||!ch.el)return;
    let el=ch.quoteHeatmapStatus;
    if(!el?.isConnected){
      el=document.createElement('div');el.className='quote-heatmap-status';el.setAttribute('aria-label','Quote liquidity heatmap data source');
      Object.assign(el.style,{position:'absolute',left:'42px',right:'64px',width:'fit-content',maxWidth:'calc(100% - 106px)',
        zIndex:'4',pointerEvents:'none',padding:'4px 7px',borderRadius:'5px',background:'rgba(8,10,14,.85)',color:'#d6dde6',
        font:'600 10px/1.35 system-ui,sans-serif',whiteSpace:'pre-line',overflowWrap:'anywhere'});
      ch.el.append(el);ch.quoteHeatmapStatus=el;
    }
    const legend=ch.el.parentElement?.querySelector('.leg')?.offsetHeight||0;
    el.style.top=Math.max(42,legend+7)+'px';
    if(el.textContent!==line)el.textContent=line;
  }
  function plot(ch,a,b,rows=samples){
    const points=[],tf=ch.tf*60,d=ch.d;
    if(![1,5,15,60,240,1440].includes(ch.tf)||!d?.t||!ch.sc||ch.n<1)return points;
    for(const r of rows){
      const last=ch.n-1,start=d.t[last];
      const i=r.t>=start&&r.t<start+tf?last:ch.idx(r.t);
      if(i<a||i>b||i<0||i>=ch.n)continue;
      const t=d.t[i];if(!Number.isFinite(t)||r.t<t||r.t>=t+tf)continue;
      const cx=ch.xOf(i)-ch.w/2+(r.t-t)/tf*ch.w;
      if(cx<0||cx>=ch.pw)continue;
      for(const side of ['bids','asks'])for(const [p,q] of r[side]){
        if(!(q>0))continue;
        const y=ch.y(p);if(Number.isFinite(y)&&y>=ch.sc.top&&y<ch.sc.top+ch.sc.h)points.push({x:cx,y,q,p,t:r.t,side});
      }
    }
    return points;
  }
  function draw(ch,a,b){
    dbg={cells:0};if(!enabled){clearStatus(ch);return;}
    if(ch.sym!=='XAUUSD'||ch.end!=null){status(ch,'Quote liquidity heatmap · XAUUSD live chart only');return;}
    const points=plot(ch,a,b),ctx=ch.x,top=points.reduce((m,r)=>Math.max(m,r.q),0);
    const width=Math.max(1,Math.min(4,ch.w/(ch.tf*60))),height=2;
    if(top>0){
      ctx.save();ctx.beginPath();ctx.rect(0,ch.sc.top,ch.pw,ch.sc.h);ctx.clip();
      for(const r of points){
        const f=Math.min(1,Math.sqrt(r.q/top));
        ctx.fillStyle=f>.7?'#ffd16e':f>.35?'#42b7f0':'#345d98';
        ctx.globalAlpha=.24+.55*f;
        ctx.fillRect(r.x-width/2,r.y-height/2,width,height);
      }
      ctx.restore();dbg={cells:points.length,source:'oanda_quoted_liquidity',samples:samples.length};
    }
    status(ch,'OANDA '+(environment||'')+' quote liquidity · account-specific\nNot resting exchange orders / executed volume\n'+statusText()+(points.length?' · colour by relative quoted size':' · no samples at visible prices/time'));
  }
  function stopRequest(){if(req){req.abort();req=null;}}
  async function poll(){
    if(!active()||req||Date.now()-lastPoll<POLL)return;
    const ctrl=new AbortController();req=ctrl;lastPoll=Date.now();
    const timer=setTimeout(()=>ctrl.abort(),8000);
    try{
      const last=samples.at(-1)?.t;
      const query=epoch&&last!=null?'?epoch='+encodeURIComponent(epoch)+'&after='+encodeURIComponent(last):'';
      const r=await fetch(URL+query,{cache:'no-store',signal:ctrl.signal});
      if(req!==ctrl||!active())return;
      if(r.status===401||r.status===403){samples=[];epoch=null;environment=null;seen=0;state='restricted';return;}
      if(!r.ok)throw Error();
      const raw=await r.text();if(raw.length>2000000)throw Error();
      const d=parse(JSON.parse(raw));
      if(req!==ctrl||!active())return;
      if(!d)throw Error();
      merge(d);
    }catch{if(req===ctrl){state='unavailable';}}
    finally{clearTimeout(timer);if(req===ctrl)req=null;for(const c of chartCells())c.chart.paint();}
  }
  function tick(){
    if(!active()){stopRequest();return;}
    poll();for(const c of chartCells())if(c.chart.sym==='XAUUSD')c.chart.paint();
  }
  function set(v){
    enabled=!!v;try{localStorage.setItem(KEY,enabled?'1':'0');}catch{}
    if(!enabled){stopRequest();samples=[];epoch=null;environment=null;seen=0;state='waiting';lastPoll=-Infinity;}
    for(const c of chartCells()){if(!enabled)clearStatus(c.chart);c.chart.paint();}
    if(enabled)tick();
  }
  if(typeof window!=='undefined'){
    setInterval(tick,1000);
    document.addEventListener('visibilitychange',()=>{if(document.hidden)stopRequest();else tick();});
    window.addEventListener('pagehide',stopRequest);
  }
  return {on:()=>enabled,set,toggle:()=>set(!enabled),draw,debug:()=>({...dbg}),_t:{parse,plot}};
})();
if(typeof window!=='undefined')window.QuoteHeatmap=QuoteHeatmap;
if(typeof module!=='undefined')module.exports.QuoteHeatmap=QuoteHeatmap;
