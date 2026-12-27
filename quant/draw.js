/* Drawing tools: an overlay on the chart canvas. Points are kept as (time, price), so drawings stay put on every timeframe. */
const Draw = (() => {
  const KEY = 'hzDraws', COLORS = ['#2962ff', '#f23645', '#089981', '#ffd600', '#ff9800', '#ab47bc', '#00bcd4', '#d1d4dc', '#131722'];
  const FIB = [0, .236, .382, .5, .618, .65, .71, .786, .882, 1];
  const EXT = [0, .618, 1, 1.272, 1.618, 2.618];
  /* id: [name, clicks needed (0 = drag freehand), group] */
  const TOOLS = {
    trend: ['Trend line', 2, 'Lines'], ray: ['Ray', 2, 'Lines'], extline: ['Extended line', 2, 'Lines'], arrow: ['Arrow', 2, 'Lines'],
    hline: ['Horizontal line', 1, 'Lines'], hray: ['Horizontal ray', 1, 'Lines'], vline: ['Vertical line', 1, 'Lines'], cross: ['Cross line', 1, 'Lines'], channel: ['Parallel channel', 3, 'Lines'],
    fib: ['Fib retracement', 2, 'Fibonacci'], fibext: ['Fib extension', 3, 'Fibonacci'],
    rect: ['Rectangle', 2, 'Shapes'], ellipse: ['Ellipse', 2, 'Shapes'], triangle: ['Triangle', 3, 'Shapes'], brush: ['Brush', 0, 'Shapes'],
    text: ['Text', 1, 'Text'],
    long: ['Long position', 1, 'Trades and measuring'], short: ['Short position', 1, 'Trades and measuring'], prange: ['Price range', 2, 'Trades and measuring'], drange: ['Date range', 2, 'Trades and measuring'], measure: ['Measure', 2, 'Trades and measuring']
  };
  let all = {}; try { all = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch { }
  const st = { tool: null, sel: null, pending: null, drag: null, magnet: false, lock: false, hide: false, keep: false, color: COLORS[0], width: 2 }, undo = [], charts = [], listeners = [];
  const symOf = ch => (typeof cells !== 'undefined' && cells.find(c => c.chart === ch)?.sym) || 'XAUUSD';
  const list = ch => all[symOf(ch)] ||= [];
  const store = () => { try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { } };
  const snapshot = () => { undo.push(JSON.stringify(all)); if (undo.length > 60) undo.shift(); };
  const repaint = () => charts.forEach(c => c.el.isConnected && c.paint());
  const emit = () => listeners.forEach(f => f());
  const X = (ch, t) => ch.xOf(ch.idx(t)), Y = (ch, p) => ch.y(p);

  function point(ch, e) {
    const r = ch.cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, i = ch.iOf(x);
    let p = ch.price(y);
    if (st.magnet && i >= 0 && i < ch.d.t.length) { let best = 14; for (const v of [ch.d.o[i], ch.d.h[i], ch.d.l[i], ch.d.c[i]]) { const d = Math.abs(ch.y(v) - y); if (d < best) { best = d; p = v; } } }
    return { x, y, t: ch.tOf(Math.max(0, i)), p: +p.toFixed(ch.dg + 1) };
  }
  const risk = ch => { const n = ch.d.t.length - 1; let s = 0, k = 0; for (let i = Math.max(1, n - 14); i <= n; i++, k++) s += ch.d.h[i] - ch.d.l[i]; return (s / (k || 1)) * 1.5 || 1; };
  function make(ch, kind, pts) {
    const s = { id: 'x' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), kind, pts, color: st.color, width: st.width };
    if (kind === 'long' || kind === 'short') { const [e] = pts, r = risk(ch), k = kind === 'long' ? 1 : -1, t2 = ch.tOf(ch.idx(e.t) + 24); s.pts = [e, { t: t2, p: +(e.p - k * r).toFixed(ch.dg) }, { t: t2, p: +(e.p + k * r * 2).toFixed(ch.dg) }]; }
    return s;
  }
  const seg = (x, a, b) => { x.beginPath(); x.moveTo(a.x, a.y); x.lineTo(b.x, b.y); x.stroke(); };
  const far = (a, b, W) => { const dx = b.x - a.x, dy = b.y - a.y; if (!dx && !dy) return b; const k = (Math.abs(W) * 3 + 2000) / Math.hypot(dx, dy); return { x: b.x + dx * k, y: b.y + dy * k }; };
  const tag = (x, text, px, py, color, align = 'left') => { x.textAlign = align; x.textBaseline = 'middle'; x.fillStyle = color; x.fillText(text, px, py); };

  function paintOne(ch, s, sel) {
    const x = ch.x, W = ch.pw, P = s.pts.map(q => ({ x: X(ch, q.t), y: Y(ch, q.p), t: q.t, p: q.p })), [a, b, c] = P, col = s.color, f = v => v.toFixed(ch.dg);
    x.strokeStyle = col; x.fillStyle = col; x.lineWidth = s.width || 2; x.setLineDash([]); x.globalAlpha = 1;
    const fill = alpha => { x.globalAlpha = alpha; x.fill(); x.globalAlpha = 1; };
    switch (s.kind) {
      case 'trend': if (b) seg(x, a, b); break;
      case 'ray': if (b) seg(x, a, far(a, b, W)); break;
      case 'extline': if (b) seg(x, far(b, a, W), far(a, b, W)); break;
      case 'arrow': if (b) { seg(x, a, b); const g = Math.atan2(b.y - a.y, b.x - a.x); x.beginPath(); x.moveTo(b.x, b.y); x.lineTo(b.x - 12 * Math.cos(g - .4), b.y - 12 * Math.sin(g - .4)); x.lineTo(b.x - 12 * Math.cos(g + .4), b.y - 12 * Math.sin(g + .4)); x.closePath(); x.fill(); } break;
      case 'hline': seg(x, { x: 0, y: a.y }, { x: W, y: a.y }); tag(x, f(a.p), W - 6, a.y - 8, col, 'right'); break;
      case 'hray': seg(x, a, { x: W, y: a.y }); tag(x, f(a.p), W - 6, a.y - 8, col, 'right'); break;
      case 'vline': seg(x, { x: a.x, y: 0 }, { x: a.x, y: ch.sc.h }); break;
      case 'cross': seg(x, { x: 0, y: a.y }, { x: W, y: a.y }); seg(x, { x: a.x, y: 0 }, { x: a.x, y: ch.sc.h }); break;
      case 'channel': if (b) { seg(x, a, b); if (c) { const slope = (b.y - a.y) / (b.x - a.x || 1), off = c.y - (a.y + slope * (c.x - a.x)), a2 = { x: a.x, y: a.y + off }, b2 = { x: b.x, y: b.y + off }; seg(x, a2, b2); x.beginPath(); x.moveTo(a.x, a.y); x.lineTo(b.x, b.y); x.lineTo(b2.x, b2.y); x.lineTo(a2.x, a2.y); x.closePath(); fill(.1); x.setLineDash([6, 5]); x.lineWidth = 1; seg(x, { x: a.x, y: a.y + off / 2 }, { x: b.x, y: b.y + off / 2 }); x.setLineDash([]); } } break;
      case 'rect': if (b) { x.beginPath(); x.rect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y)); fill(.16); x.stroke(); } break;
      case 'ellipse': if (b) { x.beginPath(); x.ellipse((a.x + b.x) / 2, (a.y + b.y) / 2, Math.abs(b.x - a.x) / 2, Math.abs(b.y - a.y) / 2, 0, 0, 7); fill(.16); x.stroke(); } break;
      case 'triangle': if (b) { x.beginPath(); x.moveTo(a.x, a.y); x.lineTo(b.x, b.y); if (c) x.lineTo(c.x, c.y); x.closePath(); fill(.16); x.stroke(); } break;
      case 'brush': x.lineJoin = 'round'; x.lineCap = 'round'; x.beginPath(); P.forEach((q, i) => i ? x.lineTo(q.x, q.y) : x.moveTo(q.x, q.y)); x.stroke(); x.lineCap = 'butt'; break;
      case 'text': x.font = `${12 + (s.width || 2) * 2}px "Schibsted Grotesk",system-ui,sans-serif`; tag(x, s.text || 'Text', a.x, a.y, col); s.tw = x.measureText(s.text || 'Text').width; x.font = '12px "Schibsted Grotesk",system-ui,sans-serif'; break;
      case 'fib': if (b) { const l = Math.min(a.x, b.x), r = Math.max(a.x, b.x, l + 60); for (const k of FIB) { const p = b.p + (a.p - b.p) * k, y = Y(ch, p); x.strokeStyle = k >= .618 && k <= .882 ? '#2962ff' : col; x.lineWidth = 1; seg(x, { x: l, y }, { x: r, y }); tag(x, `${+(k * 100).toFixed(1)}  ${f(p)}`, r + 6, y, x.strokeStyle); } x.setLineDash([4, 4]); x.strokeStyle = col; seg(x, a, b); x.setLineDash([]); } break;
      case 'fibext': if (b) { x.lineWidth = 1; seg(x, a, b); if (c) { seg(x, b, c); for (const k of EXT) { const p = c.p + (b.p - a.p) * k, y = Y(ch, p); seg(x, { x: c.x, y }, { x: c.x + 130, y }); tag(x, `${k}  ${f(p)}`, c.x + 136, y, col); } } } break;
      case 'long': case 'short': { const [e, sl, tp] = P, r = Math.max(tp.x, e.x + 40), rr = Math.abs(tp.p - e.p) / (Math.abs(e.p - sl.p) || 1); x.globalAlpha = .2; x.fillStyle = '#089981'; x.fillRect(e.x, Math.min(e.y, tp.y), r - e.x, Math.abs(tp.y - e.y)); x.fillStyle = '#f23645'; x.fillRect(e.x, Math.min(e.y, sl.y), r - e.x, Math.abs(sl.y - e.y)); x.globalAlpha = 1; x.lineWidth = 1.5; x.strokeStyle = '#787b86'; seg(x, { x: e.x, y: e.y }, { x: r, y: e.y }); tag(x, `Target ${f(tp.p)}  (${f(Math.abs(tp.p - e.p))})`, e.x + 5, tp.y + (tp.y < e.y ? -8 : 9), '#089981'); tag(x, `Stop ${f(sl.p)}  (${f(Math.abs(e.p - sl.p))})`, e.x + 5, sl.y + (sl.y > e.y ? 9 : -8), '#f23645'); tag(x, `Entry ${f(e.p)}   R:R ${rr.toFixed(2)}`, e.x + 5, e.y - 8, K.ink); break; }
      case 'prange': case 'drange': case 'measure': if (b) { const up = b.p >= a.p, cc = s.kind === 'measure' ? (up ? '#089981' : '#f23645') : col; x.fillStyle = x.strokeStyle = cc; x.beginPath(); x.rect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y)); fill(.16); const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2; if (s.kind !== 'drange') seg(x, { x: mx, y: a.y }, { x: mx, y: b.y }); if (s.kind !== 'prange') seg(x, { x: a.x, y: my }, { x: b.x, y: my }); const bars = ch.idx(b.t) - ch.idx(a.t), mins = Math.round((b.t - a.t) / 60), dur = Math.abs(mins) >= 1440 ? (mins / 1440).toFixed(1) + 'd' : Math.abs(mins) >= 60 ? Math.floor(mins / 60) + 'h ' + Math.abs(mins % 60) + 'm' : mins + 'm'; const price = `${up ? '+' : ''}${f(b.p - a.p)} (${((b.p - a.p) / a.p * 100).toFixed(2)}%)`, time = `${bars} bars, ${dur}`; tag(x, s.kind === 'prange' ? price : s.kind === 'drange' ? time : price + '   ' + time, mx, Math.min(a.y, b.y) - 10, K.ink, 'center'); } break;
    }
    if (sel) for (const q of s.kind === 'brush' ? [a, P[P.length - 1]] : P) { x.beginPath(); x.arc(q.x, q.y, 5.5, 0, 7); x.fillStyle = K.bg; x.fill(); x.strokeStyle = '#2962ff'; x.lineWidth = 2; x.stroke(); }
  }

  function render(ch) {
    if (!ch.d || !ch.sc) return;
    const x = ch.x; x.save(); x.beginPath(); x.rect(0, 0, ch.pw, ch.sc.h); x.clip();
    if (!st.hide) for (const s of list(ch)) if (!(ch.end != null && ch.idx(s.pts[0].t) >= ch.n)) paintOne(ch, s, st.sel === s);
    if (st.pending && st.pending.ch === ch) paintOne(ch, st.pending.shape, true);
    x.restore();
  }

  const dist = (px, py, a, b) => { const dx = b.x - a.x, dy = b.y - a.y, l = dx * dx + dy * dy, k = l ? Math.max(0, Math.min(1, ((px - a.x) * dx + (py - a.y) * dy) / l)) : 0; return Math.hypot(px - a.x - k * dx, py - a.y - k * dy); };
  function hit(ch, px, py, slack) {
    if (st.hide) return null;
    const W = ch.pw;
    for (const s of [...list(ch)].reverse()) {
      const P = s.pts.map(q => ({ x: X(ch, q.t), y: Y(ch, q.p), p: q.p })), [a, b, c] = P;
      for (let i = 0; i < P.length; i++) if (s.kind !== 'brush' && Math.hypot(px - P[i].x, py - P[i].y) < slack + 4) return { s, handle: i };
      const near = (p, q) => dist(px, py, p, q) < slack, inBox = (p, q) => px >= Math.min(p.x, q.x) - 4 && px <= Math.max(p.x, q.x) + 4 && py >= Math.min(p.y, q.y) - 4 && py <= Math.max(p.y, q.y) + 4;
      let ok = false;
      if (s.kind === 'trend' || s.kind === 'arrow') ok = near(a, b);
      else if (s.kind === 'ray') ok = near(a, far(a, b, W));
      else if (s.kind === 'extline') ok = near(far(b, a, W), far(a, b, W));
      else if (s.kind === 'hline') ok = Math.abs(py - a.y) < slack;
      else if (s.kind === 'hray') ok = Math.abs(py - a.y) < slack && px >= a.x - slack;
      else if (s.kind === 'vline') ok = Math.abs(px - a.x) < slack;
      else if (s.kind === 'cross') ok = Math.abs(px - a.x) < slack || Math.abs(py - a.y) < slack;
      else if (s.kind === 'channel') { const off = c.y - (a.y + (b.y - a.y) / (b.x - a.x || 1) * (c.x - a.x)); ok = near(a, b) || near({ x: a.x, y: a.y + off }, { x: b.x, y: b.y + off }); }
      else if (s.kind === 'triangle') ok = near(a, b) || near(b, c) || near(c, a);
      else if (s.kind === 'brush') ok = P.some((q, i) => i && near(P[i - 1], q));
      else if (s.kind === 'text') ok = px >= a.x - 4 && px <= a.x + (s.tw || 60) + 4 && Math.abs(py - a.y) < 14;
      else if (s.kind === 'fib') ok = FIB.some(k => Math.abs(py - Y(ch, b.p + (a.p - b.p) * k)) < slack && px >= Math.min(a.x, b.x) && px <= Math.max(a.x, b.x, Math.min(a.x, b.x) + 60));
      else if (s.kind === 'fibext') ok = near(a, b) || near(b, c);
      else if (s.kind === 'long' || s.kind === 'short') ok = px >= a.x - 4 && px <= Math.max(c.x, a.x + 40) && py >= Math.min(b.y, c.y) && py <= Math.max(b.y, c.y);
      else ok = inBox(a, b);
      if (ok) return { s, handle: -1 };
    }
    return null;
  }

  function finish(ch, shape) {
    snapshot(); list(ch).push(shape); store(); st.pending = null; st.sel = shape;
    if (!st.keep) st.tool = null;
    if (shape.kind === 'text') { const t = prompt('Text on the chart'); if (t) shape.text = t.slice(0, 80); else list(ch).pop(); store(); }
    if (shape.kind === 'measure') { st.sel = null; }
    emit(); repaint();
  }
  function attach(ch) {
    charts.push(ch);
    const c = ch.cv, stop = e => { e.stopImmediatePropagation(); e.preventDefault(); };
    c.addEventListener('pointerdown', e => {
      if (!ch.d || !ch.sc || e.button > 0) return;
      const q = point(ch, e); if (q.x > ch.pw || q.y > ch.sc.h) return;
      const slack = e.pointerType === 'mouse' ? 7 : 14;
      if (st.tool === 'eraser') { const h = hit(ch, q.x, q.y, slack); if (h) { snapshot(); list(ch).splice(list(ch).indexOf(h.s), 1); store(); repaint(); } return stop(e); }
      if (st.tool) {
        stop(e); ch.on.active?.(); c.setPointerCapture(e.pointerId);
        const need = TOOLS[st.tool][1];
        if (need === 0) { st.pending = { ch, shape: make(ch, st.tool, [{ t: q.t, p: q.p }]), brush: true }; return; }
        if (need === 1) return finish(ch, make(ch, st.tool, [{ t: q.t, p: q.p }]));
        if (!st.pending || st.pending.ch !== ch) { st.pending = { ch, shape: make(ch, st.tool, [{ t: q.t, p: q.p }, { t: q.t, p: q.p }]), set: 1, down: q }; repaint(); return; }
        const s = st.pending.shape; s.pts[st.pending.set] = { t: q.t, p: q.p }; st.pending.set++;
        if (st.pending.set >= need) return finish(ch, s);
        s.pts.push({ t: q.t, p: q.p }); return repaint();
      }
      const h = hit(ch, q.x, q.y, slack);
      if (!h) { if (st.sel) { st.sel = null; emit(); repaint(); } return; }
      stop(e); ch.on.active?.(); c.setPointerCapture(e.pointerId); st.sel = h.s; emit(); repaint();
      if (!st.lock) st.drag = { ch, s: h.s, handle: h.handle, from: q, pts: h.s.pts.map(p => ({ ...p, i: ch.idx(p.t) })), moved: false };
    }, { capture: true });
    c.addEventListener('pointermove', e => {
      if (st.drag && st.drag.ch === ch) {
        const q = point(ch, e), d = st.drag, di = ch.iOf(q.x) - ch.iOf(d.from.x), dy = q.y - d.from.y;
        if (!d.moved) { if (Math.abs(q.x - d.from.x) + Math.abs(dy) < 3) return stop(e); snapshot(); d.moved = true; }
        const move = (p, sameTime) => ({ t: sameTime ? p.t : ch.tOf(Math.max(0, p.i + di)), p: +ch.price(ch.y(p.p) + dy).toFixed(ch.dg + 1) });
        if (d.handle < 0) d.s.pts = d.pts.map(p => move(p));
        else if ((d.s.kind === 'long' || d.s.kind === 'short')) {
          if (d.handle === 0) d.s.pts = d.pts.map(p => move(p));
          else { d.s.pts[d.handle] = { t: q.t, p: q.p }; const o = d.handle === 1 ? 2 : 1; d.s.pts[o] = { t: q.t, p: d.s.pts[o].p }; }
        } else d.s.pts[d.handle] = { t: q.t, p: q.p };
        repaint(); return stop(e);
      }
      const pend = st.pending;
      if (pend && pend.ch === ch) {
        const q = point(ch, e);
        if (pend.brush) pend.shape.pts.push({ t: q.t, p: q.p });
        else pend.shape.pts[pend.set] = { t: q.t, p: q.p };
        repaint(); return stop(e);
      }
    }, { capture: true });
    const up = e => {
      if (st.drag && st.drag.ch === ch) { st.drag = null; store(); return stop(e); }
      const pend = st.pending;
      if (pend && pend.ch === ch) {
        if (pend.brush) { if (pend.shape.pts.length > 1) finish(ch, pend.shape); else st.pending = null; }
        else if (pend.down && TOOLS[pend.shape.kind][1] === 2) { const q = point(ch, e); if (Math.hypot(q.x - pend.down.x, q.y - pend.down.y) > 14) { pend.shape.pts[1] = { t: q.t, p: q.p }; finish(ch, pend.shape); } else pend.down = null; }
        return stop(e);
      }
      if (st.tool) stop(e);
    };
    c.addEventListener('pointerup', up, { capture: true }); c.addEventListener('pointercancel', up, { capture: true });
  }

  const od = Chart.prototype.draw, ob = Chart.prototype.bind;
  Chart.prototype.draw = function () { od.call(this); if (window.TV?.volume) window.TV.volume(this); render(this); };
  Chart.prototype.bind = function () { attach(this); ob.call(this); };

  document.addEventListener('keydown', e => {
    if (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    if (e.key === 'Escape') { st.tool = null; st.pending = null; st.sel = null; emit(); repaint(); }
    if ((e.key === 'Delete' || e.key === 'Backspace') && st.sel) { e.preventDefault(); api.remove(); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); api.undo(); }
    if (e.altKey) { const k = { t: 'trend', h: 'hline', j: 'hray', v: 'vline', f: 'fib', r: 'rect' }[e.key.toLowerCase()]; if (k) { e.preventDefault(); api.pick(k); } }
  });

  const api = {
    TOOLS, COLORS, st, onChange: f => listeners.push(f),
    pick(k) { st.tool = k; st.pending = null; st.sel = null; emit(); repaint(); },
    toggle(k) { st[k] = !st[k]; emit(); repaint(); },
    style(patch) { Object.assign(st, patch); if (st.sel) { snapshot(); Object.assign(st.sel, patch); store(); } emit(); repaint(); },
    remove() { if (!st.sel) return; snapshot(); for (const k in all) all[k] = all[k].filter(s => s !== st.sel); st.sel = null; store(); emit(); repaint(); },
    clear(sym) { snapshot(); all[sym] = []; st.sel = null; st.pending = null; store(); emit(); repaint(); },
    undo() { const v = undo.pop(); if (!v) return; all = JSON.parse(v); st.sel = null; st.pending = null; store(); emit(); repaint(); },
    count: sym => (all[sym] || []).length, list: sym => all[sym] || [],
    add(sym, kind, pts, extra) { snapshot(); (all[sym] ||= []).push({ id: 'x' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), kind, pts, color: st.color, width: st.width, ...extra }); store(); repaint(); }
  };
  return api;
})();
