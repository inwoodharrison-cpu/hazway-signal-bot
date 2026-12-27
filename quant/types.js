/* Chart types and timeframes beyond plain candles. Every transform starts from real candles. */
const Types = (() => {
  const LIST = [['candles', 'Candles'], ['hollow', 'Hollow candles'], ['bars', 'Bars'], ['volc', 'Volume candles'], ['line', 'Line'], ['step', 'Step line'], ['area', 'Area'], ['baseline', 'Baseline'], ['columns', 'Columns'], ['hlc', 'High-low-close area'], ['heikin', 'Heikin Ashi'], ['renko', 'Renko'], ['range', 'Range bars'], ['linebreak', 'Three line break'], ['kagi', 'Kagi'], ['pnf', 'Point and figure']];
  const RECAST = ['renko', 'range', 'linebreak', 'kagi', 'pnf'];
  const nice = v => { const p = 10 ** Math.floor(Math.log10(v)), f = v / p; return (f < 1.5 ? 1 : f < 3.5 ? 2.5 : f < 7.5 ? 5 : 10) * p; };
  function boxSize(d) { const n = d.t.length; let s = 0, k = 0; for (let i = Math.max(0, n - 500); i < n; i++, k++) s += d.h[i] - d.l[i]; return nice((s / (k || 1)) || 1); }
  function transform(d, type, box) {
    box = box || boxSize(d);
    const r = { t: [], o: [], h: [], l: [], c: [], v: [], box }, push = (t, o, h, l, c, v = 0) => { const last = r.t[r.t.length - 1]; r.t.push(last >= t ? last + .001 : t); r.o.push(o); r.h.push(h); r.l.push(l); r.c.push(c); r.v.push(v); };
    const n = d.t.length, from = Math.max(0, n - 12000); if (!n) return r;
    if (type === 'renko') { let base = Math.round(d.c[from] / box) * box, dir = 0; for (let i = from; i < n; i++) { const c = d.c[i]; for (let k = 0; k < 400; k++) { if (c >= base + box * (dir < 0 ? 2 : 1)) { if (dir < 0) base += box; push(d.t[i], base, base + box, base, base + box); base += box; dir = 1; } else if (c <= base - box * (dir > 0 ? 2 : 1)) { if (dir > 0) base -= box; push(d.t[i], base, base, base - box, base - box); base -= box; dir = -1; } else break; } } }
    else if (type === 'range') { let o = d.o[from], h = o, l = o, t = d.t[from], v = 0; for (let i = from; i < n; i++) { v += d.v?.[i] || 0; const up = d.c[i] >= d.o[i]; for (const p of up ? [d.o[i], d.l[i], d.h[i], d.c[i]] : [d.o[i], d.h[i], d.l[i], d.c[i]]) { let k = 0; while ((Math.max(h, p) - Math.min(l, p)) > box && k++ < 400) { const c = p > h ? l + box : h - box; push(t, o, Math.max(h, c), Math.min(l, c), c, v); o = h = l = c; t = d.t[i]; v = 0; } h = Math.max(h, p); l = Math.min(l, p); } } push(t, o, h, l, d.c[n - 1], v); }
    else if (type === 'linebreak') { push(d.t[from], d.o[from], Math.max(d.o[from], d.c[from]), Math.min(d.o[from], d.c[from]), d.c[from]); for (let i = from + 1; i < n; i++) { const c = d.c[i], k = r.t.length - 1, hi = Math.max(...r.h.slice(-3)), lo = Math.min(...r.l.slice(-3)), up = r.c[k] >= r.o[k]; if (c > hi) { const o = up ? r.c[k] : r.o[k]; push(d.t[i], o, c, o, c); } else if (c < lo) { const o = up ? r.o[k] : r.c[k]; push(d.t[i], o, o, c, c); } } }
    else if (type === 'kagi' || type === 'pnf') { const rev = (type === 'pnf' ? 3 : 2) * box; let dir = 0, a = d.c[from], b = a, t = d.t[from]; const col = () => push(t, a, Math.max(a, b), Math.min(a, b), b); for (let i = from + 1; i < n; i++) { const c = d.c[i]; if (!dir) { if (Math.abs(c - a) >= box) { dir = Math.sign(c - a); b = c; } } else if ((c - b) * dir > 0) b = c; else if ((b - c) * dir >= rev) { col(); a = b; b = c; dir = -dir; t = d.t[i]; } } col(); }
    else return d;
    return r.t.length ? r : d;
  }
  /* Styles the base chart does not draw are painted over a blank candle layer. */
  const OWN = ['volc', 'step', 'baseline', 'columns', 'hlc', 'kagi', 'pnf'];
  function paint(ch, type) {
    const x = ch.x, d = ch.d, [a, b] = ch.range(), X = i => ch.xOf(i), Y = p => ch.y(p), w = ch.w;
    x.save(); x.beginPath(); x.rect(0, 0, ch.pw, ch.sc.h); x.clip();
    if (type === 'step') { x.beginPath(); for (let i = a; i <= b; i++) { if (i === a) x.moveTo(X(i), Y(d.c[i])); else { x.lineTo(X(i), Y(d.c[i - 1])); x.lineTo(X(i), Y(d.c[i])); } } x.strokeStyle = '#2962ff'; x.lineWidth = 1.6; x.stroke(); }
    else if (type === 'baseline') { let mn = Infinity, mx = -Infinity; for (let i = a; i <= b; i++) { mn = Math.min(mn, d.c[i]); mx = Math.max(mx, d.c[i]); } const base = Y((mn + mx) / 2); for (const [c, top, h] of [['#089981', 0, base], ['#f23645', base, ch.sc.h - base]]) { x.save(); x.beginPath(); x.rect(0, top, ch.pw, h); x.clip(); x.beginPath(); for (let i = a; i <= b; i++) i === a ? x.moveTo(X(i), Y(d.c[i])) : x.lineTo(X(i), Y(d.c[i])); x.strokeStyle = c; x.lineWidth = 1.8; x.stroke(); x.lineTo(X(b), base); x.lineTo(X(a), base); x.globalAlpha = .18; x.fillStyle = c; x.fill(); x.restore(); } x.setLineDash([4, 4]); x.strokeStyle = '#787b86'; x.beginPath(); x.moveTo(0, base); x.lineTo(ch.pw, base); x.stroke(); x.setLineDash([]); }
    else if (type === 'columns') for (let i = a; i <= b; i++) { x.fillStyle = d.c[i] >= d.o[i] ? K.up : K.dn; x.fillRect(X(i) - w * .35, Y(d.c[i]), Math.max(1, w * .7), ch.sc.h - Y(d.c[i])); }
    else if (type === 'hlc') { x.beginPath(); for (let i = a; i <= b; i++) i === a ? x.moveTo(X(i), Y(d.h[i])) : x.lineTo(X(i), Y(d.h[i])); for (let i = b; i >= a; i--) x.lineTo(X(i), Y(d.l[i])); x.closePath(); x.fillStyle = '#2962ff22'; x.fill(); for (const [k, c] of [['h', '#089981'], ['l', '#f23645'], ['c', '#2962ff']]) { x.beginPath(); for (let i = a; i <= b; i++) i === a ? x.moveTo(X(i), Y(d[k][i])) : x.lineTo(X(i), Y(d[k][i])); x.strokeStyle = c; x.lineWidth = 1.3; x.stroke(); } }
    else if (type === 'volc') { let mx = 0; for (let i = a; i <= b; i++) mx = Math.max(mx, d.v?.[i] || 0); for (let i = a; i <= b; i++) { const c = d.c[i] >= d.o[i] ? K.up : K.dn, bw = Math.max(1, w * (mx ? .25 + .75 * (d.v?.[i] || 0) / mx : .68)); x.fillStyle = c; x.fillRect(Math.round(X(i)), Y(d.h[i]), 1, Y(d.l[i]) - Y(d.h[i]) || 1); x.fillRect(X(i) - bw / 2, Math.min(Y(d.o[i]), Y(d.c[i])), bw, Math.max(1, Math.abs(Y(d.c[i]) - Y(d.o[i])))); } }
    else if (type === 'kagi') { x.lineWidth = 1; let yang = true; for (let i = a; i <= b; i++) { const up = d.c[i] > d.o[i]; if (i > 1) { if (up && d.c[i] > Math.max(d.o[i - 1], d.c[i - 1])) yang = true; if (!up && d.c[i] < Math.min(d.o[i - 1], d.c[i - 1])) yang = false; } x.strokeStyle = yang ? '#089981' : '#f23645'; x.lineWidth = yang ? 3 : 1.2; x.beginPath(); x.moveTo(X(i), Y(d.o[i])); x.lineTo(X(i), Y(d.c[i])); if (i < d.t.length - 1) x.lineTo(X(i + 1), Y(d.c[i])); x.stroke(); } }
    else if (type === 'pnf') { const box = d.box, s = Math.max(2, Math.min(w * .7, Math.abs(Y(0) - Y(box)) * .8)) / 2; x.lineWidth = 1.3; for (let i = a; i <= b; i++) { const up = d.c[i] > d.o[i]; x.strokeStyle = up ? '#089981' : '#f23645'; for (let p = d.l[i], k = 0; p <= d.h[i] + box / 2 && k < 200; p += box, k++) { const cx = X(i), cy = Y(p); x.beginPath(); if (up) { x.moveTo(cx - s, cy - s); x.lineTo(cx + s, cy + s); x.moveTo(cx + s, cy - s); x.lineTo(cx - s, cy + s); } else x.arc(cx, cy, s, 0, 7); x.stroke(); } } }
    x.restore();
  }
  function group(rows, tf) { // ticks or 1m candles into seconds / tick bars
    const r = { t: [], o: [], h: [], l: [], c: [], v: [] }; let k = null, j = -1, count = 0;
    for (const [t, bid, ask] of rows) { const p = (bid + ask) / 2, b = tf.ticks ? Math.floor(count++ / tf.ticks) : Math.floor(t / tf.secs); if (b !== k) { k = b; j++; r.t.push(tf.ticks ? t : b * tf.secs); r.o.push(p); r.h.push(p); r.l.push(p); r.c.push(p); r.v.push(1); } else { r.h[j] = Math.max(r.h[j], p); r.l[j] = Math.min(r.l[j], p); r.c[j] = p; r.v[j]++; } }
    return r;
  }
  return { LIST, RECAST, OWN, transform, paint, group, boxSize };
})();
