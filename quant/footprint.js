/* Footprint: every candle shows the volume traded at each price, sellers hitting the bid on the left and buyers lifting the ask on the right.
   Real trades only: live from the Binance USDT-M perpetual (XAUUSDT, BTCUSDT, ETHUSDT) over a WebSocket, with the last hours back-filled from its public
   aggTrades history. No key, nothing simulated. It is one venue, not your broker's own tape, and sizes are the contract quantity (ounces for gold).
   Candles from before the data starts, or across a dropped connection, are left as plain candles instead of showing a partial picture. */
const Footprint = (() => {
  const MAP = { XAUUSD: ['XAUUSDT', .01], BTCUSD: ['BTCUSDT', .1], ETHUSD: ['ETHUSDT', .01] };
  const KEY = 'hzFootprint', RATIO = 3, STEPS = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000];
  const COL = { buy: '#3db88e', sell: '#e2706a', ink: '#b9c3cf', dim: '#7d8896', poc: '#d6b35a' };
  let on = false; try { on = localStorage.getItem(KEY) === '1'; } catch { }
  const store = {}; let dbg = { cells: 0, circles: 0, candles: 0, stacked: 0 };

  // ---------- data (pure, tested in node) ----------
  const newStore = (sym, tick) => ({ sym, tick, mins: new Map(), from: null, gaps: [], lastWsId: -Infinity, trades: 0, ws: null, status: 'idle', loaded: 0, want: 0, lastT: 0 });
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
  const gapped = (st, t0, t1) => st.from === null || t0 < st.from || st.gaps.some(g => t0 < g[1] && t1 > g[0]);
  const fq = v => v >= 10000 ? Math.round(v / 1000) + 'K' : v >= 1000 ? (v / 1000).toFixed(1) + 'K' : v >= 10 ? String(Math.round(v)) : v >= 1 ? v.toFixed(1) : v > 0 ? v.toFixed(2) : '';

  // ---------- live feed ----------
  const post = (st, m) => { st.status = m; try { allCells().forEach(c => { if (c.chart.footprint?.sym === st.sym) c.chart.paint(); }); } catch { } };
  const allCells = () => (typeof cells !== 'undefined' ? cells : []);
  function connect(st) {
    if (st.ws || typeof WebSocket === 'undefined') return;
    let first = true, wsFirstT = Infinity;
    const open = () => {
      const ws = st.ws = new WebSocket('wss://fstream.binance.com/stream?streams=' + st.sym.toLowerCase() + '@trade');
      ws.onmessage = e => { try { const d = JSON.parse(e.data).data || {}; if (d.e !== 'trade') return;
        const id = +d.t; if (id <= st.lastWsId) return; st.lastWsId = id; if (first) { wsFirstT = +d.T; first = false; }
        ingest(st, id, +d.T, +d.p, +d.q, !!d.m); st.live = Date.now(); if (st.status !== 'live' && st.loadDone) st.status = 'live'; } catch { } };
      ws.onopen = () => { st.wsFails = 0; if (st.dropped) { st.gaps.push([Math.floor(st.dropped / 1000) - 1, Math.floor(Date.now() / 1000) + 1]); st.dropped = 0; } };
      ws.onclose = () => { st.ws = null; st.wsFails = (st.wsFails || 0) + 1; if (!st.stop) { st.dropped = st.dropped || Date.now(); first = false; setTimeout(open, 2000); } };
      ws.onerror = () => { try { ws.close(); } catch { } };
    };
    open();
    // history: newest hour first, then older ones, until the wanted depth is loaded
    st.backfill = async () => {
      if (st.busy) return; st.busy = true; post(st, 'loading');
      try {
        while (!st.stop && st.loaded < st.want) {
          await new Promise(r => setTimeout(r, 100)); if (!isFinite(wsFirstT) && st.loaded === 0) { await new Promise(r => setTimeout(r, 900)); if (!isFinite(wsFirstT)) continue; }
          const endMs = st.loaded === 0 ? st.lastT + 1 : (st.from - 0) * 1000 - 1, startMs = endMs - 3600 * 1000 + 1; let url = null, n = 0, fromId = null;
          for (;;) {
            url = 'https://fapi.binance.com/fapi/v1/aggTrades?symbol=' + st.sym + '&limit=1000&' + (fromId === null ? 'startTime=' + startMs + '&endTime=' + endMs : 'fromId=' + fromId);
            const r = await fetch(url); if (!r.ok) throw new Error('http ' + r.status); const rows = await r.json(); if (!rows.length) break;
            let stop = false; for (const t of rows) { if (+t.T > endMs || (st.loaded === 0 && +t.T >= wsFirstT)) { stop = true; break; } ingest(st, +t.a, +t.T, +t.p, +t.q, !!t.m); n++; }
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
  function ensure(ch, symKey, wantSec) {
    const m = MAP[symKey]; if (!m) return null; let st = store[m[0]]; if (!st) st = store[m[0]] = newStore(m[0], m[1]);
    st.stop = false; connect(st); st.want = Math.max(st.want, Math.min(24 * 3600, wantSec || 4 * 3600));
    if (!st.busy && st.loaded < st.want && !st.error) st.backfill && st.backfill();
    return st;
  }

  // ---------- drawing ----------
  function draw(ch, a, b) {
    const fp = ch.footprint; if (!fp || ch.end != null) return; const st = store[fp.sym]; const x = ch.x, d = ch.d, tf = ch.tf * 60; dbg = { cells: 0, circles: 0, candles: 0, stacked: 0 };
    const hud = (txt) => { x.save(); x.font = '600 11px system-ui,sans-serif'; x.textAlign = 'left'; x.textBaseline = 'middle'; const w = x.measureText(txt).width + 14, y = ch.sc.top + ch.sc.h - 20; x.fillStyle = 'rgba(8,10,14,.82)'; x.fillRect(6, y - 10, w, 20); x.fillStyle = '#d6dde6'; x.fillText(txt, 13, y); x.restore(); };
    if (!st) return;
    if (ch.w >= 26 && a < ch.n) { const need = Date.now() / 1000 - d.t[Math.max(0, a)]; if (need > st.want && st.want < 24 * 3600) ensure(ch, fp.key, need + 3600); }
    const ref = d.c[Math.min(b, ch.n - 1)], px = Math.abs(ch.y(ref + 1) - ch.y(ref)), step = nice(px, st.tick, 10), rowH = px * step;
    const wide = ch.w >= 42 && rowH >= 9, fs = Math.max(7, Math.min(11, rowH * .72));
    const vols = [], cache = [];
    for (let i = Math.max(0, a - 30); i <= Math.min(b, ch.n - 1); i++) { const t0 = d.t[i], t1 = t0 + tf; if (gapped(st, t0, t1)) { cache[i] = null; continue; } const L = levels(st, t0, t1, step), A = analyse(L.rows, st.tick, L.k); cache[i] = A; if (A) vols.push([i, A.vol]); }
    // Binance futures gold and your broker's gold differ by a few dollars (the basis), so the footprint is shifted to sit on the candles:
    // the offset is the median gap between the middle of each candle's traded range here and on your chart.
    const gaps = []; for (let i = Math.max(0, a - 30); i <= Math.min(b, ch.n - 1); i++) { const A = cache[i]; if (!A || !A.list.length) continue; let lo = Infinity, hi = -Infinity; for (const l of A.list) { if (l.r < lo) lo = l.r; if (l.r > hi) hi = l.r; } gaps.push(((lo + hi + 1) / 2) * A.k * st.tick - (d.h[i] + d.l[i]) / 2); }
    gaps.sort((p, q) => p - q); const off = gaps.length >= 3 ? gaps[gaps.length >> 1] : 0; dbg.offset = off; st.offset = off;
    const fy = p => ch.y(p - off);
    x.save(); x.beginPath(); x.rect(0, 0, ch.pw, ch.sc.h); x.clip(); x.textBaseline = 'middle';
    for (let i = a; i <= Math.min(b, ch.n - 1); i++) {
      const A = cache[i]; if (!A) continue; dbg.candles++; const X = ch.xOf(i), up = d.c[i] >= d.o[i], col = up ? COL.buy : COL.sell, half = ch.w * .42;
      // stacked imbalance zones run right until price closes through them
      for (const s of A.stacked) { const lo = fy((s.hi + 1) * A.k * st.tick), hi = fy(s.lo * A.k * st.tick), top = Math.min(lo, hi), h = Math.abs(hi - lo); let end = ch.pw;
        for (let j = i + 1; j <= Math.min(b, ch.n - 1); j++) { if (s.side > 0 ? d.c[j] < s.lo * A.k * st.tick : d.c[j] > (s.hi + 1) * A.k * st.tick) { end = ch.xOf(j); break; } }
        x.globalAlpha = .13; x.fillStyle = s.side > 0 ? COL.buy : COL.sell; x.fillRect(X - half, top, Math.max(2, end - X + half), Math.max(2, h)); x.globalAlpha = .55; x.fillRect(X - half, top, Math.max(2, end - X + half), 1); x.globalAlpha = 1; dbg.stacked++; }
      // candle body as a bold line, then the volume at each price
      x.fillStyle = col; const yo = ch.y(d.o[i]), yc = ch.y(d.c[i]); if (ch.w >= 26) x.fillRect(X - 1, Math.min(yo, yc), 3, Math.max(2, Math.abs(yc - yo)));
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
      const A = cache[i], r = Math.max(10, Math.min(Math.max(14, ch.w * .9), 9 * Math.sqrt(v / m))), X = ch.xOf(i), Y = fy(A.pocPrice + A.k * st.tick / 2), c = A.delta >= 0 ? COL.buy : COL.sell;
      x.globalAlpha = .22; x.fillStyle = c; x.beginPath(); x.arc(X, Y, r, 0, 7); x.fill(); x.globalAlpha = .9; x.strokeStyle = c; x.lineWidth = 1.5; x.stroke(); x.globalAlpha = 1; dbg.circles++; }
    x.restore();
    const hh = t => new Date(t * 1000).toISOString().slice(11, 16) + ' UTC', since = (st.from ? ' · data from ' + hh(st.from) : '') + (Math.abs(off) >= .05 ? ' · Binance gold is ' + (off > 0 ? '+' : '−') + Math.abs(off).toFixed(2) + ' vs your chart, shifted to match' : '');
    let msg;
    if ((st.wsFails || 0) >= 2 && !st.trades) msg = 'cannot reach the Binance trade feed from this network';
    else if (!st.trades) msg = st.ws ? 'connected, waiting for the first trades…' : 'connecting to the Binance trade feed…';
    else if (!wide) msg = 'zoom in (pinch the chart) so each candle is wide enough to read';
    else if (!dbg.candles) msg = 'collecting trades, the first full ' + ch.tf + 'm candle will be ready at ' + hh(Math.ceil(((st.from || Date.now() / 1000) + 1) / tf) * tf) + (st.status === 'loading' ? ' (loading history…)' : '');
    else msg = st.status === 'loading' ? 'loading history…' : st.status === 'error' ? 'history unavailable (' + st.error + '), live trades only' : 'live';
    hud('Footprint · ' + st.sym + ' (Binance)' + since + ' · ' + msg);
  }

  // ---------- control ----------
  function apply() {
    for (const c of allCells()) {
      if (!on) { if (c.chart.footprint) { c.chart.footprint = null; c.chart.paint(); } continue; }
      const m = MAP[c.sym]; if (!m) { c.chart.footprint = null; continue; }
      const had = c.chart.footprint; ensure(c.chart, c.sym, 4 * 3600); c.chart.footprint = { sym: m[0], key: c.sym }; if (!had) { const k = Math.max(4, Math.min(9, Math.floor(c.chart.pw / 60))); if (c.chart.n) c.chart.show(c.chart.n - k, c.chart.n + 1); } if (!had || had.sym !== m[0]) c.chart.paint();
    }
  }
  // keep new charts and symbol changes in step, and redraw as trades arrive
  if (typeof window !== 'undefined') setInterval(() => { if (!on) return; apply(); for (const c of allCells()) if (c.chart.footprint) c.chart.paint(); }, 1000);
  function set(v) { on = !!v; try { localStorage.setItem(KEY, on ? '1' : '0'); } catch { } apply();
    if (on && typeof toast === 'function') toast(allCells().some(c => MAP[c.sym]) ? 'Footprint on: reading each price level needs a few seconds of live trades' : 'Footprint needs real trade data: it works on Gold, Bitcoin and Ethereum'); }
  const api = { on: () => on, set, toggle: () => set(!on), apply, supported: s => !!MAP[s], debug: () => ({ ...dbg }), store, draw, _t: { ingest, levels, analyse, newStore, nice, fq, gapped } };
  if (typeof module !== 'undefined') module.exports = api;
  return api;
})();
if (typeof window !== 'undefined') window.Footprint = Footprint;
