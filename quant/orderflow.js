/* Order flow tab: a heatmap of resting orders, with a bubble for the executed trades at each price.
   Real data, free: the public Binance XAUUSDT perpetual (executed trades and the order book). It is not your broker's own volume,
   but it is real gold order flow and moves with spot gold. The browser talks to Binance directly; nothing is sent to our server. */
const OrderFlow = (() => {
  const STEP = .25, HALF = 80;                        // stored price resolution and half-width of the stored book ($20)
  const WS = 'wss://fstream.binance.com/stream?streams=xauusdt@trade/xauusdt@bookTicker';
  const SNAP = 'https://fapi.binance.com/fapi/v1/depth?symbol=XAUUSDT&limit=1000';
  const S = { ws: null, snapTimer: 0, cols: [], trades: [], mids: [], absorb: [], learning: true, mid: null, status: 'Connecting…', paused: false, retry: 0, opt: { bucket: .5, mins: 15, big: 0 } };
  const now = () => Date.now() / 1000;
  const esc = s => String(s).replace(/[&<>"']/g, x => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[x]));

  function trim() {
    const keep = now() - 35 * 60;
    while (S.cols.length && S.cols[0].t < keep) S.cols.shift();
    while (S.trades.length && S.trades[0].t < keep) S.trades.shift();
    while (S.mids.length && S.mids[0][0] < keep) S.mids.shift();
    while (S.absorb.length && S.absorb[0].t < keep) S.absorb.shift();
  }
  function onTrade(d) {
    const p = +d.p, q = +d.q, t = (d.T || Date.now()) / 1000;
    if (!(p > 0 && q > 0)) return;
    S.mid = p; if (!S.paused) S.trades.push({ t, p, q, buy: d.m === false });   // m=true means the buyer was the resting side, so the seller hit it
  }
  function onBook(d) { const b = +d.b, a = +d.a; if (b > 0 && a > 0) { S.mid = (a + b) / 2; if (!S.paused) { const l = S.mids[S.mids.length - 1]; if (!l || now() - l[0] >= .25) S.mids.push([now(), S.mid]); } } }
  function connect() {
    if (S.ws && S.ws.readyState <= 1) return;
    try { S.ws = new WebSocket(WS); } catch (e) { S.status = 'Could not connect'; return; }
    S.ws.onopen = () => { S.status = 'Live'; S.retry = 0; };
    S.ws.onmessage = e => { try { const m = JSON.parse(e.data); if (m.stream.includes('@trade')) onTrade(m.data); else onBook(m.data); } catch { } };
    S.ws.onclose = () => { S.status = 'Reconnecting…'; S.ws = null; if (S.running) setTimeout(connect, Math.min(15000, 1000 * ++S.retry)); };
    S.ws.onerror = () => { try { S.ws.close(); } catch { } };
  }
  async function snap() {
    if (S.paused || document.hidden || S.mid == null) return;
    try {
      const r = await fetch(SNAP, { cache: 'no-store' }); if (!r.ok) throw Error(r.status);
      const j = await r.json(), lo = Math.floor(S.mid / STEP) - HALF, arr = new Float32Array(HALF * 2);
      for (const [p, q] of [...j.bids, ...j.asks]) { const i = Math.floor(+p / STEP) - lo; if (i >= 0 && i < arr.length) arr[i] += +q; }
      S.cols.push({ t: now(), lo, arr }); trim();
    } catch { S.status = 'Order book unavailable. Retrying…'; }
  }
  function start() {
    if (S.running) return; S.running = true; connect();
    S.snapTimer = setInterval(snap, 1000);
  }
  function stop() { S.running = false; clearInterval(S.snapTimer); try { S.ws?.close(); } catch { } S.ws = null; }


  /* Absorption: a lot of one side's market orders hit, but price did not move their way, so resting orders on the other side soaked it up.
     Heavy buying that goes nowhere = buyers absorbed (sellers holding the level, bearish). Heavy selling that goes nowhere = sellers absorbed (bullish).
     "Heavy" and "went nowhere" are measured against the last ten minutes of this same market, so it adapts to quiet and busy sessions. */
  const med = a => { if (!a.length) return 0; const b = [...a].sort((x, y) => x - y); return b[Math.floor(b.length / 2)]; };
  function detect(t1 = now(), trades = S.trades, mids = S.mids) {
    const W = 30, N = 18; let have = 0; const bv = [], sv = [], rg = [];
    for (let i = 1; i <= N; i++) {
      const a = t1 - (i + 1) * W, b = t1 - i * W, m = mids.filter(q => q[0] >= a && q[0] < b);
      if (m.length < 8) continue; have++;
      let u = 0, d = 0; for (const q of trades) if (q.t >= a && q.t < b) (q.buy ? (u += q.q) : (d += q.q));
      bv.push(u); sv.push(d); rg.push(Math.max(...m.map(q => q[1])) - Math.min(...m.map(q => q[1])));
    }
    S.learning = have < 6; if (S.learning) return [];
    const w0 = t1 - W, m = mids.filter(q => q[0] >= w0); if (m.length < 8) return [];
    const typ = Math.max(.3, med(rg)), disp = m[m.length - 1][1] - m[0][1];
    let u = 0, d = 0, up = 0, dp = 0; for (const q of trades) if (q.t >= w0) { if (q.buy) { u += q.q; up += q.p * q.q; } else { d += q.q; dp += q.p * q.q; } }
    const out = [], need = side => Math.max(4, 2.5 * med(side));
    if (u >= need(bv) && u > 1.5 * d && disp <= .25 * typ) out.push({ side: 'buy', p: up / u, vol: u, t: t1, move: disp });
    if (d >= need(sv) && d > 1.5 * u && disp >= -.25 * typ) out.push({ side: 'sell', p: dp / d, vol: d, t: t1, move: disp });
    return out;
  }
  function scanAbsorb() {
    if (S.paused) return;
    for (const e of detect()) { const last = [...S.absorb].reverse().find(a => a.side === e.side); if (!last || e.t - last.t > 25) S.absorb.push(e); else if (e.vol > last.vol) { last.vol = e.vol; last.p = e.p; } }
  }

  const ramp = v => v < .25 ? `rgba(24,52,96,${.25 + v * 2})` : v < .55 ? `rgb(${30 + (v - .25) * 100},${90 + (v - .25) * 330},${150 + (v - .25) * 250})` : v < .8 ? `rgb(${60 + (v - .55) * 700},${190 + (v - .55) * 120},255)` : `rgb(255,${225 + (v - .8) * 120},${110 - (v - .8) * 300})`;

  function draw(cv) {
    const dpr = devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight; if (!w || !h) return;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
    const x = cv.getContext('2d'); x.setTransform(dpr, 0, 0, dpr, 0, 0); x.fillStyle = '#0d1824'; x.fillRect(0, 0, w, h);
    const t1 = now(), t0 = t1 - S.opt.mins * 60, padR = 54, padB = 18, W = w - padR, H = h - padB;
    const mids = S.mids.filter(m => m[0] >= t0), trades = S.trades.filter(t => t.t >= t0);
    if (!mids.length && !trades.length) { x.fillStyle = '#8b94a3'; x.font = '13px system-ui'; x.fillText(S.status === 'Live' ? 'Waiting for trades…' : S.status, 14, 24); return; }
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
    x.strokeStyle = '#e8edf5'; x.lineWidth = 1.5; x.beginPath(); mids.forEach((m, i) => i ? x.lineTo(X(m[0]), Y(m[1])) : x.moveTo(X(m[0]), Y(m[1]))); x.stroke();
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
      const txt = (buy ? 'BUYERS ABSORBED ▼ ' : 'SELLERS ABSORBED ▲ ') + a.vol.toFixed(0) + ' oz', tw = x.measureText(txt).width + 12, lx = Math.min(W - tw - 2, Math.max(2, cx - tw)), ly = buy ? cy - 22 : cy + 6;
      x.fillStyle = 'rgba(13,24,36,.92)'; x.fillRect(lx, ly, tw, 16); x.lineWidth = 1; x.strokeRect(lx, ly, tw, 16); x.fillStyle = col; x.textAlign = 'left'; x.textBaseline = 'middle'; x.fillText(txt, lx + 6, ly + 8);
    }
    // axes
    x.textAlign = 'left'; x.textBaseline = 'middle'; x.font = '10px system-ui'; x.fillStyle = '#9aa4b2';
    const stepP = span > 20 ? 5 : span > 8 ? 2 : span > 4 ? 1 : .5;
    for (let p = Math.ceil(lo / stepP) * stepP; p < hi; p += stepP) { const y = Y(p); x.fillStyle = 'rgba(255,255,255,.06)'; x.fillRect(0, y, W, 1); x.fillStyle = '#9aa4b2'; x.fillText(p.toFixed(2), W + 6, y); }
    x.textBaseline = 'alphabetic'; x.textAlign = 'center';
    for (let m = 0; m <= S.opt.mins; m += S.opt.mins > 15 ? 5 : S.opt.mins > 5 ? 3 : 1) { const t = t1 - m * 60; x.fillStyle = '#9aa4b2'; x.fillText(m ? '-' + m + 'm' : 'now', Math.min(W - 12, X(t)), h - 4); }
    if (S.mid != null) { const y = Y(S.mid); x.fillStyle = '#2962ff'; x.fillRect(W, y - 8, padR, 16); x.fillStyle = '#fff'; x.textAlign = 'left'; x.textBaseline = 'middle'; x.fillText(S.mid.toFixed(2), W + 6, y); }
  }
  function stats() {
    const t = now() - 60, r = S.trades.filter(q => q.t >= t); let b = 0, s = 0, big = 0; for (const q of r) { (q.buy ? (b += q.q) : (s += q.q)); big = Math.max(big, q.q); }
    return { b, s, big, n: r.length };
  }
  function mount(P) {
    start();
    P.innerHTML = `<div class="ofhead"><b>Order flow</b> <span class="mu">XAUUSDT perpetual on Binance · real trades and order book · free</span>
      <div class="row"><span id="ofStatus" class="note"></span>
      <select id="ofBucket" aria-label="Price bucket"><option value="0.25">$0.25 rows</option><option value="0.5">$0.50 rows</option><option value="1">$1 rows</option><option value="2">$2 rows</option></select>
      <select id="ofMins" aria-label="Time window"><option value="5">5 min</option><option value="15">15 min</option><option value="30">30 min</option></select>
      <select id="ofBig" aria-label="Bubble size filter"><option value="0">All trades</option><option value="1">1 oz and up</option><option value="5">5 oz and up</option><option value="20">20 oz and up</option></select>
      <button class="sec" id="ofPause">Pause</button> <button class="sec" id="ofFoot">Footprint on chart</button></div>
      <p class="note" id="ofStats"></p><p class="note" id="ofAbs"></p></div>
      <canvas id="ofCanvas" style="width:100%;height:calc(100% - 134px);min-height:220px;display:block;border-radius:8px"></canvas>
      <p class="note">Bubbles are executed trades (green = buyers hit the ask, red = sellers hit the bid), sized by amount in ounces. Amber BUYERS ABSORBED means lots of buying hit but price did not rise, so sellers are soaking it up (bearish). Cyan SELLERS ABSORBED is the opposite (bullish). The heatmap is resting orders: brighter means more waiting at that price. This is Binance's gold market, not your broker's, so sizes differ from spot gold, but the buying and selling pressure is real.</p>`;
    const $ = q => P.querySelector(q), cv = $('#ofCanvas');
    $('#ofBucket').value = S.opt.bucket; $('#ofMins').value = S.opt.mins; $('#ofBig').value = S.opt.big;
    $('#ofBucket').onchange = e => S.opt.bucket = +e.target.value; $('#ofMins').onchange = e => S.opt.mins = +e.target.value; $('#ofBig').onchange = e => S.opt.big = +e.target.value;
    $('#ofPause').textContent = S.paused ? 'Resume' : 'Pause';
    $('#ofFoot').onclick = () => { window.Footprint?.set(true); document.querySelector('[data-v=chart]')?.click(); document.body.classList.add('notray'); };
    $('#ofPause').onclick = e => { S.paused = !S.paused; e.target.textContent = S.paused ? 'Resume' : 'Pause'; };
    const tick = () => {
      if (!document.body.contains(cv)) return;
      const q = stats(), d = q.b - q.s;
      $('#ofStatus').textContent = S.status + (S.paused ? ' · paused' : '');
      $('#ofStats').innerHTML = `Last minute: <b style="color:#4cd6a0">${q.b.toFixed(1)} oz bought</b> · <b style="color:#ff695a">${q.s.toFixed(1)} oz sold</b> · net <b style="color:${d >= 0 ? '#4cd6a0' : '#ff695a'}">${d >= 0 ? '+' : ''}${d.toFixed(1)}</b> · biggest ${q.big.toFixed(1)} oz · ${q.n} trades`;
      scanAbsorb(); const ab = S.absorb.filter(a => a.t > now() - 45).map(a => a.side === 'buy' ? 'Buyers are being absorbed (sellers holding around ' + a.p.toFixed(2) + ')' : 'Sellers are being absorbed (buyers holding around ' + a.p.toFixed(2) + ')');
      $('#ofAbs').innerHTML = ab.length ? '<b style="color:#ffb020">' + ab.join(' · ') + '</b>' : S.learning ? 'Absorption: learning this market\'s normal volume (about 3 minutes)…' : 'Absorption: none right now';
      draw(cv); setTimeout(tick, 400);
    };
    tick();
  }
  return { mount, start, stop, state: S, draw, detect };
})();
