/* Drawing tools: an overlay on the chart canvas. Points are kept as (time, price), so drawings stay put on every timeframe. */
const Draw = (() => {
  const KEY = 'hzDraws', COLORS = ['#2962ff', '#f23645', '#089981', '#ffd600', '#ff9800', '#ab47bc', '#00bcd4', '#d1d4dc', '#131722'];
  const FIB = [0, .236, .382, .5, .618, .65, .786, 1];          // .618 to .65 is the golden pocket
  const EXTL = [0, .618, 1, 1.272, 1.414, 1.618, 2.618];
  /* The recommended starting settings for each tool. Every one can be changed, and saved as the person's own. */
  const zoneFill = { width: 1, fillA: .14 }, thin = { width: 1 };
  const REC = {
    fib: { width: 1, levels: FIB }, fibext: { width: 1, levels: EXTL }, fibchannel: { width: 1, levels: [0, .382, .5, .618, 1, 1.618, 2.618] },
    fibfan: { width: 1, levels: [.382, .5, .618] }, fibarcs: { width: 1, levels: [.382, .5, .618, 1] }, fibcircles: { width: 1, levels: [.382, .5, .618, 1, 1.618] },
    fibtime: { width: 1, levels: [0, 1, 2, 3, 5, 8, 13, 21, 34] }, trend: { width: 2 }, ray: { width: 2 }, extline: { width: 2 }, hline: { width: 1 }, hray: { width: 1 },
    vline: thin, cross: thin, rect: zoneFill, ellipse: zoneFill, circle: zoneFill, triangle: zoneFill, channel: { width: 1, fillA: .1 },
    brush: { width: 2 }, highlighter: { width: 14 }, long: { width: 1, rr: 2 }, short: { width: 1, rr: 2 }
  };
  const PREF = 'hzDrawPrefs'; let prefs = {}; try { prefs = JSON.parse(localStorage.getItem(PREF) || '{}'); } catch { }
  const STYLE = ['color', 'width', 'dash', 'fill', 'fillA', 'levels', 'extL', 'extR', 'rr'];
  const keepPrefs = () => { try { localStorage.setItem(PREF, JSON.stringify(prefs)); } catch { } };
  const rrOf = s => Math.abs(s.pts[2].p - s.pts[0].p) / (Math.abs(s.pts[0].p - s.pts[1].p) || 1);
  function saveDefault(s) { const o = {}; for (const k of STYLE) if (s[k] !== undefined) o[k] = s[k]; if (s.kind === 'long' || s.kind === 'short') o.rr = +rrOf(s).toFixed(2); prefs[s.kind] = o; keepPrefs(); }
  function reset(s) { delete prefs[s.kind]; keepPrefs(); for (const k of STYLE) delete s[k]; Object.assign(s, { color: st.color, width: 2 }, REC[s.kind] || {}); }
  const EXT = [0, .618, 1, 1.272, 1.618, 2.618];
  /* id: [name, clicks needed (0 = drag freehand), group] */
  const TOOLS = {
    trend: ['Trend line', 2, 'Lines'], ray: ['Ray', 2, 'Lines'], extline: ['Extended line', 2, 'Lines'], arrow: ['Arrow', 2, 'Lines'],
    hline: ['Horizontal line', 1, 'Lines'], hray: ['Horizontal ray', 1, 'Lines'], vline: ['Vertical line', 1, 'Lines'], cross: ['Cross line', 1, 'Lines'], channel: ['Parallel channel', 3, 'Lines'], infoline: ['Info line', 2, 'Lines'], trendangle: ['Trend angle', 2, 'Lines'], flat: ['Flat top or bottom', 3, 'Lines'], disjoint: ['Disjoint channel', 4, 'Lines'], regression: ['Regression channel', 2, 'Lines'], pitchfork: ['Pitchfork', 3, 'Lines'], schiff: ['Schiff pitchfork', 3, 'Lines'], modschiff: ['Modified Schiff pitchfork', 3, 'Lines'], inpitch: ['Inside pitchfork', 3, 'Lines'],
    fib: ['Fib retracement', 2, 'Fibonacci'], fibext: ['Fib extension', 3, 'Fibonacci'], fibtime: ['Fib time zones', 2, 'Fibonacci'], fibchannel: ['Fib channel', 3, 'Fibonacci'], fibfan: ['Fib speed fan', 2, 'Fibonacci'], fibarcs: ['Fib arcs', 2, 'Fibonacci'], fibcircles: ['Fib circles', 2, 'Fibonacci'], gannbox: ['Gann box', 2, 'Fibonacci'], gannfan: ['Gann fan', 2, 'Fibonacci'],
    xabcd: ['XABCD pattern', 5, 'Patterns'], abcd: ['ABCD pattern', 4, 'Patterns'], hns: ['Head and shoulders', 7, 'Patterns'], tripat: ['Triangle pattern', 4, 'Patterns'], impulse: ['Elliott impulse (1-5)', 6, 'Patterns'], abc: ['Elliott correction (ABC)', 4, 'Patterns'],
    rect: ['Rectangle', 2, 'Shapes'], ellipse: ['Ellipse', 2, 'Shapes'], triangle: ['Triangle', 3, 'Shapes'], circle: ['Circle', 2, 'Shapes'], arrowup: ['Arrow up', 1, 'Shapes'], arrowdown: ['Arrow down', 1, 'Shapes'], brush: ['Brush', 0, 'Shapes'], highlighter: ['Highlighter', 0, 'Shapes'], rrect: ['Rotated rectangle', 3, 'Shapes'], arc: ['Arc', 3, 'Shapes'], path: ['Path (double-tap to end)', -1, 'Shapes'], polygon: ['Polygon (double-tap to end)', -1, 'Shapes'],
    text: ['Text', 1, 'Text'], pricelabel: ['Price label', 1, 'Text'], note: ['Note', 1, 'Text'], callout: ['Callout', 2, 'Text'], flag: ['Flag', 1, 'Text'], sticker: ['Sticker', 1, 'Text'],
    long: ['Long position', 1, 'Trades and measuring'], short: ['Short position', 1, 'Trades and measuring'], prange: ['Price range', 2, 'Trades and measuring'], drange: ['Date range', 2, 'Trades and measuring'], measure: ['Measure', 2, 'Trades and measuring'], avwap: ['Anchored VWAP', 1, 'Trades and measuring'], frvp: ['Range volume profile', 2, 'Trades and measuring'], forecast: ['Forecast', 2, 'Trades and measuring']
  };
  let all = {}; try { all = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch { }
  const st = { tool: null, sel: null, pending: null, drag: null, magnet: false, lock: false, hide: false, keep: false, color: COLORS[0], width: 2 }, undo = [], charts = [], listeners = [];
  const WAVE = { xabcd: 'XABCD', abcd: 'ABCD', impulse: '012345', abc: '0ABC', tripat: 'ABCD', hns: null };
  const FREE = k => k === 'brush' || k === 'highlighter';
  const symOf = ch => (typeof cells !== 'undefined' && cells.find(c => c.chart === ch)?.sym) || 'XAUUSD';
  const list = ch => all[symOf(ch)] ||= [];
  const store = () => { try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { } };
  const redo = []; let clip = null;
  const snapshot = () => { undo.push(JSON.stringify(all)); if (undo.length > 60) undo.shift(); redo.length = 0; };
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
    const s = { id: 'x' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), kind, pts, color: st.color, width: st.width, dash: st.dash, ...REC[kind], ...prefs[kind] };
    if (kind === 'long' || kind === 'short') { const [e] = pts, r = risk(ch), k = kind === 'long' ? 1 : -1, t2 = ch.tOf(ch.idx(e.t) + 24); s.pts = [e, { t: t2, p: +(e.p - k * r).toFixed(ch.dg) }, { t: t2, p: +(e.p + k * r * (s.rr || 2)).toFixed(ch.dg) }]; }
    return s;
  }
  const seg = (x, a, b) => { x.beginPath(); x.moveTo(a.x, a.y); x.lineTo(b.x, b.y); x.stroke(); };
  const far = (a, b, W) => { const dx = b.x - a.x, dy = b.y - a.y; if (!dx && !dy) return b; const k = (Math.abs(W) * 3 + 2000) / Math.hypot(dx, dy); return { x: b.x + dx * k, y: b.y + dy * k }; };
  const tag = (x, text, px, py, color, align = 'left') => { x.textAlign = align; x.textBaseline = 'middle'; x.fillStyle = color; x.fillText(text, px, py); };

  /* the name written on a line or zone, kept in view while the chart is moved */
  function named(ch, s, x) {
    if (!s.text || !['rect', 'hline', 'hray', 'trend'].includes(s.kind)) return;
    const P = s.pts.map(q => ({ x: X(ch, q.t), y: Y(ch, q.p) })), [a, b] = P, font = x.font;
    x.font = '600 11px Inter,system-ui,sans-serif'; x.globalAlpha = 1; x.setLineDash([]);
    const w = x.measureText(s.text).width;
    let px = 8, py = a.y - 8;
    if (s.kind === 'rect' && b) { px = Math.max(8, Math.min(a.x, b.x) + 6); py = Math.min(a.y, b.y) + 9; }
    else if (s.kind === 'hray') px = Math.max(8, a.x + 6);
    else if (s.kind === 'trend' && b) { px = b.x + 6; py = b.y - 8; }
    px = Math.max(8, Math.min(px, ch.pw - w - 8));
    tag(x, s.text, px, py, s.color); x.font = font;
  }

  function paintOne(ch, s, sel) {
    const x = ch.x, W = ch.pw, P = s.pts.map(q => ({ x: X(ch, q.t), y: Y(ch, q.p), t: q.t, p: q.p })), [a, b, c] = P, col = s.color, f = v => v.toFixed(ch.dg);
    x.strokeStyle = col; x.fillStyle = col; x.lineWidth = s.width || 2; x.setLineDash(s.dash === 'dash' ? [8, 6] : s.dash === 'dot' ? [2, 4] : []); x.globalAlpha = 1;
    const fill = alpha => { const was = x.fillStyle; x.globalAlpha = s.fillA ?? alpha; x.fillStyle = s.fill || col; x.fill(); x.fillStyle = was; x.globalAlpha = 1; };
    const poly = (pts, close) => { x.beginPath(); pts.forEach((q, i) => i ? x.lineTo(q.x, q.y) : x.moveTo(q.x, q.y)); if (close) x.closePath(); };
    const font = x.font, label = (t, q, up) => tag(x, t, q.x, q.y + (up ? -12 : 13), col, 'center');
    switch (s.kind) {
      case 'trend': if (b) seg(x, s.extL ? far(b, a, W) : a, s.extR ? far(a, b, W) : b); break;
      case 'ray': if (b) seg(x, a, far(a, b, W)); break;
      case 'extline': if (b) seg(x, far(b, a, W), far(a, b, W)); break;
      case 'arrow': if (b) { seg(x, a, b); const g = Math.atan2(b.y - a.y, b.x - a.x); x.beginPath(); x.moveTo(b.x, b.y); x.lineTo(b.x - 12 * Math.cos(g - .4), b.y - 12 * Math.sin(g - .4)); x.lineTo(b.x - 12 * Math.cos(g + .4), b.y - 12 * Math.sin(g + .4)); x.closePath(); x.fill(); } break;
      case 'hline': seg(x, { x: 0, y: a.y }, { x: W, y: a.y }); tag(x, f(a.p), W - 6, a.y - 8, col, 'right'); break;
      case 'hray': seg(x, a, { x: W, y: a.y }); tag(x, f(a.p), W - 6, a.y - 8, col, 'right'); break;
      case 'vline': seg(x, { x: a.x, y: 0 }, { x: a.x, y: ch.sc.h }); break;
      case 'cross': seg(x, { x: 0, y: a.y }, { x: W, y: a.y }); seg(x, { x: a.x, y: 0 }, { x: a.x, y: ch.sc.h }); break;
      case 'channel': if (b) { seg(x, a, b); if (c) { const slope = (b.y - a.y) / (b.x - a.x || 1), off = c.y - (a.y + slope * (c.x - a.x)), a2 = { x: a.x, y: a.y + off }, b2 = { x: b.x, y: b.y + off }; seg(x, a2, b2); x.beginPath(); x.moveTo(a.x, a.y); x.lineTo(b.x, b.y); x.lineTo(b2.x, b2.y); x.lineTo(a2.x, a2.y); x.closePath(); fill(.1); x.setLineDash([6, 5]); x.lineWidth = 1; seg(x, { x: a.x, y: a.y + off / 2 }, { x: b.x, y: b.y + off / 2 }); x.setLineDash([]); } } break;
      case 'infoline': if (b) { seg(x, a, b); const d = b.p - a.p; tag(x, `${d >= 0 ? '+' : ''}${f(d)} (${(d / a.p * 100).toFixed(2)}%)  ${Math.abs(ch.idx(b.t) - ch.idx(a.t))} bars`, (a.x + b.x) / 2 + 8, (a.y + b.y) / 2 - 10, col); } break;
      case 'pitchfork': if (b) { if (!c) { seg(x, a, b); break; } const m = { x: (b.x + c.x) / 2, y: (b.y + c.y) / 2 }, run = p => ({ x: p.x + (m.x - a.x), y: p.y + (m.y - a.y) }); seg(x, a, far(a, m, W)); seg(x, b, far(b, run(b), W)); seg(x, c, far(c, run(c), W)); seg(x, b, c); } break;
      case 'fibtime': if (b) { const i0 = ch.idx(a.t), step = ch.idx(b.t) - i0; if (step) for (const k of [0, 1, 2, 3, 5, 8, 13, 21, 34]) { const X1 = ch.xOf(i0 + k * step); if (X1 < 0 || X1 > W) continue; seg(x, { x: X1, y: 0 }, { x: X1, y: ch.sc.h }); tag(x, String(k), X1 + 4, ch.sc.h - 10, col); } } break;
      case 'circle': if (b) { x.beginPath(); x.arc(a.x, a.y, Math.hypot(b.x - a.x, b.y - a.y), 0, 7); fill(.16); x.stroke(); } break;
      case 'arrowup': case 'arrowdown': { const k = s.kind === 'arrowup' ? 1 : -1; x.beginPath(); x.moveTo(a.x, a.y); x.lineTo(a.x - 9, a.y + 11 * k); x.lineTo(a.x - 4, a.y + 11 * k); x.lineTo(a.x - 4, a.y + 22 * k); x.lineTo(a.x + 4, a.y + 22 * k); x.lineTo(a.x + 4, a.y + 11 * k); x.lineTo(a.x + 9, a.y + 11 * k); x.closePath(); x.fill(); break; }
      case 'pricelabel': { const t = f(a.p), w = x.measureText(t).width + 14; x.beginPath(); x.moveTo(a.x, a.y); x.lineTo(a.x + 9, a.y - 12); x.lineTo(a.x + 9 + w, a.y - 12); x.lineTo(a.x + 9 + w, a.y - 32); x.lineTo(a.x + 9, a.y - 32); x.closePath(); x.fill(); tag(x, t, a.x + 16, a.y - 22, '#fff'); break; }
      case 'rect': if (b) { x.beginPath(); x.rect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y)); fill(.16); x.stroke(); } break;
      case 'ellipse': if (b) { x.beginPath(); x.ellipse((a.x + b.x) / 2, (a.y + b.y) / 2, Math.abs(b.x - a.x) / 2, Math.abs(b.y - a.y) / 2, 0, 0, 7); fill(.16); x.stroke(); } break;
      case 'triangle': if (b) { x.beginPath(); x.moveTo(a.x, a.y); x.lineTo(b.x, b.y); if (c) x.lineTo(c.x, c.y); x.closePath(); fill(.16); x.stroke(); } break;
      case 'trendangle': if (b) { seg(x, a, b); const g = Math.atan2(a.y - b.y, b.x - a.x); x.setLineDash([3, 3]); seg(x, a, { x: a.x + 60, y: a.y }); x.beginPath(); x.arc(a.x, a.y, 36, -Math.max(0, g), -Math.min(0, g)); x.stroke(); tag(x, `${(g * 180 / Math.PI).toFixed(1)}°`, a.x + 44, a.y - (g > 0 ? 12 : -12), col); } break;
      case 'flat': if (b) { seg(x, a, b); if (c) { const p = { x: a.x, y: c.y }, q = { x: b.x, y: c.y }; poly([a, b, q, p], true); fill(.1); seg(x, p, q); } } break;
      case 'disjoint': { const d = P[3]; if (b) seg(x, a, b); if (d) { seg(x, c, d); poly([a, b, d, c], true); fill(.1); } break; }
      case 'regression': if (b) { const i0 = Math.max(0, Math.min(ch.idx(a.t), ch.idx(b.t))), i1 = Math.min(ch.n - 1, Math.max(ch.idx(a.t), ch.idx(b.t))), n = i1 - i0 + 1; if (n < 2) { seg(x, a, b); break; } let sx = 0, sy = 0, sxy = 0, sxx = 0; for (let i = i0; i <= i1; i++) { const k = i - i0, v = ch.d.c[i]; sx += k; sy += v; sxy += k * v; sxx += k * k; } const m = (n * sxy - sx * sy) / (n * sxx - sx * sx || 1), q = (sy - m * sx) / n; let dev = 0; for (let i = i0; i <= i1; i++) dev += (ch.d.c[i] - q - m * (i - i0)) ** 2; dev = 2 * Math.sqrt(dev / n); const at = o => [{ x: ch.xOf(i0), y: ch.y(q + o) }, { x: ch.xOf(i1), y: ch.y(q + m * (n - 1) + o) }]; const [u1, u2] = at(dev), [l1, l2] = at(-dev), [m1, m2] = at(0); poly([u1, u2, l2, l1], true); fill(.1); seg(x, u1, u2); seg(x, l1, l2); x.setLineDash([6, 5]); seg(x, m1, m2); } break;
      case 'schiff': case 'modschiff': case 'inpitch': if (b) { if (!c) { seg(x, a, b); break; } const m = { x: (b.x + c.x) / 2, y: (b.y + c.y) / 2 }, o = s.kind === 'schiff' ? { x: a.x, y: (a.y + b.y) / 2 } : s.kind === 'modschiff' ? { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 } : { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, dir = s.kind === 'inpitch' ? { x: c.x - o.x, y: c.y - o.y } : { x: m.x - o.x, y: m.y - o.y }, run = p => ({ x: p.x + dir.x, y: p.y + dir.y }); x.setLineDash([4, 4]); seg(x, a, b); seg(x, b, c); x.setLineDash([]); seg(x, o, far(o, run(o), W)); seg(x, b, far(b, run(b), W)); seg(x, c, far(c, run(c), W)); } break;
      case 'fibchannel': if (b) { seg(x, a, b); if (c) { const off = c.y - (a.y + (b.y - a.y) / (b.x - a.x || 1) * (c.x - a.x)); x.lineWidth = 1; for (const k of s.levels || [0, .382, .5, .618, 1, 1.618, 2.618]) { seg(x, { x: a.x, y: a.y + off * k }, { x: b.x, y: b.y + off * k }); tag(x, String(k), b.x + 5, b.y + off * k, col); } } } break;
      case 'fibfan': if (b) { x.lineWidth = 1; for (const k of s.levels || [.236, .382, .5, .618, .786, 1]) { const q = { x: b.x, y: a.y + (b.y - a.y) * k }; seg(x, a, far(a, q, W)); tag(x, String(k), q.x + 4, q.y, col); const r = { x: a.x + (b.x - a.x) * k, y: b.y }; if (k < 1) seg(x, a, far(a, r, W)); } } break;
      case 'fibarcs': case 'fibcircles': if (b) { x.lineWidth = 1; seg(x, a, b); const R = Math.hypot(b.x - a.x, b.y - a.y), o = s.kind === 'fibarcs' ? b : a, down = b.y < a.y; for (const k of s.levels || [.236, .382, .5, .618, 1, 1.618]) { x.beginPath(); x.arc(o.x, o.y, R * k, s.kind === 'fibarcs' && !down ? Math.PI : 0, s.kind === 'fibarcs' ? (down ? Math.PI : 2 * Math.PI) : 7); x.stroke(); tag(x, String(k), o.x + 3, o.y + R * k * (s.kind === 'fibarcs' && !down ? -1 : 1), col); } } break;
      case 'gannbox': if (b) { x.lineWidth = 1; poly([a, { x: b.x, y: a.y }, b, { x: a.x, y: b.y }], true); fill(.06); x.stroke(); for (const k of [.25, .382, .5, .618, .75]) { seg(x, { x: a.x + (b.x - a.x) * k, y: a.y }, { x: a.x + (b.x - a.x) * k, y: b.y }); seg(x, { x: a.x, y: a.y + (b.y - a.y) * k }, { x: b.x, y: a.y + (b.y - a.y) * k }); } seg(x, a, b); } break;
      case 'gannfan': if (b) { x.lineWidth = 1; for (const [n, k] of [['1x8', 8], ['1x4', 4], ['1x3', 3], ['1x2', 2], ['1x1', 1], ['2x1', .5], ['3x1', 1 / 3], ['4x1', .25], ['8x1', .125]]) { const q = { x: b.x, y: a.y + (b.y - a.y) * k }; seg(x, a, far(a, q, W)); if (k <= 1) tag(x, n, q.x + 4, q.y, col); else tag(x, n, a.x + (b.x - a.x) / k + 4, b.y, col); } } break;
      case 'xabcd': case 'abcd': case 'impulse': case 'abc': case 'tripat': { if (P.length < 2) break; if (s.kind === 'xabcd' && P.length >= 3) { poly(P.slice(0, 3), true); fill(.1); if (P.length >= 5) { poly(P.slice(2, 5), true); fill(.1); } } if (s.kind === 'tripat' && P.length >= 4) { poly([a, c, P[3], b], true); fill(.1); seg(x, a, far(a, c, b.x - a.x)); } poly(P); x.stroke(); P.forEach((q, i) => label(WAVE[s.kind][i] === '0' ? '' : WAVE[s.kind][i], q, i ? q.y < P[i - 1].y : q.y < P[1].y)); const rat = (i, j, k, l) => P[l] && label(Math.abs((P[l].p - P[k].p) / (P[j].p - P[i].p || 1)).toFixed(3), { x: (P[k].x + P[l].x) / 2, y: (P[k].y + P[l].y) / 2 }, true); if (s.kind === 'xabcd') { rat(0, 1, 1, 2); rat(1, 2, 2, 3); rat(2, 3, 3, 4); } if (s.kind === 'abcd') { rat(0, 1, 1, 2); rat(1, 2, 2, 3); } break; }
      case 'hns': { if (P.length < 2) break; poly(P); x.stroke(); if (P.length >= 5) { x.setLineDash([6, 5]); seg(x, far(P[4], P[2], W / 8), far(P[2], P[4], W / 8)); } [['Left shoulder', 1], ['Head', 3], ['Right shoulder', 5]].forEach(([t, i]) => P[i] && label(t, P[i], P[i].y < P[i - 1].y)); break; }
      case 'rrect': if (b) { if (!c) { seg(x, a, b); break; } const dx = b.x - a.x, dy = b.y - a.y, l = Math.hypot(dx, dy) || 1, nx = -dy / l, ny = dx / l, h = (c.x - a.x) * nx + (c.y - a.y) * ny; poly([a, b, { x: b.x + nx * h, y: b.y + ny * h }, { x: a.x + nx * h, y: a.y + ny * h }], true); fill(.16); x.stroke(); } break;
      case 'arc': if (b) { x.beginPath(); x.moveTo(a.x, a.y); if (c) { x.quadraticCurveTo(2 * c.x - (a.x + b.x) / 2, 2 * c.y - (a.y + b.y) / 2, b.x, b.y); fill(.12); } else x.lineTo(b.x, b.y); x.stroke(); } break;
      case 'path': { poly(P); x.stroke(); if (P.length > 1) { const q = P[P.length - 1], r = P[P.length - 2], g = Math.atan2(q.y - r.y, q.x - r.x); poly([q, { x: q.x - 11 * Math.cos(g - .4), y: q.y - 11 * Math.sin(g - .4) }, { x: q.x - 11 * Math.cos(g + .4), y: q.y - 11 * Math.sin(g + .4) }], true); x.fill(); } break; }
      case 'polygon': poly(P, true); fill(.16); x.stroke(); break;
      case 'highlighter': x.lineJoin = x.lineCap = 'round'; x.globalAlpha = .3; x.lineWidth = (s.width || 2) * 7; poly(P); x.stroke(); x.globalAlpha = 1; x.lineCap = 'butt'; break;
      case 'note': case 'callout': { const q = s.kind === 'callout' ? b : { x: a.x, y: a.y - 34 }; if (!q) break; const t = s.text || 'Note', w = Math.min(260, x.measureText(t).width + 18); seg(x, a, q); x.beginPath(); x.arc(a.x, a.y, 3.5, 0, 7); x.fill(); x.beginPath(); x.roundRect(q.x - w / 2, q.y - 13, w, 26, 6); x.fillStyle = s.fill || col; x.fill(); tag(x, t, q.x, q.y, '#fff', 'center'); s.tw = w; break; }
      case 'flag': seg(x, a, { x: a.x, y: a.y - 30 }); poly([{ x: a.x, y: a.y - 30 }, { x: a.x + 20, y: a.y - 24 }, { x: a.x, y: a.y - 17 }], true); x.fill(); if (s.text) tag(x, s.text, a.x + 24, a.y - 24, col); break;
      case 'sticker': x.font = `${18 + (s.width || 2) * 6}px system-ui,sans-serif`; tag(x, s.text || '🔥', a.x, a.y, col, 'center'); x.font = font; break;
      case 'forecast': if (b) { x.setLineDash([6, 5]); seg(x, a, b); x.setLineDash([]); x.beginPath(); x.arc(b.x, b.y, 4, 0, 7); x.fill(); tag(x, `${f(a.p)} to ${f(b.p)}  (${b.p >= a.p ? '+' : ''}${((b.p - a.p) / a.p * 100).toFixed(2)}%)`, b.x + 8, b.y, col); } break;
      case 'avwap': { const i0 = Math.max(0, ch.idx(a.t)), hi = ch.iOf(W) + 1; let pv = 0, vv = 0, pen = false, last; x.beginPath(); for (let i = i0; i < Math.min(ch.n, hi); i++) { const v = ch.d.v?.[i] || 1; pv += (ch.d.h[i] + ch.d.l[i] + ch.d.c[i]) / 3 * v; vv += v; const X1 = ch.xOf(i), Y1 = ch.y(pv / vv); last = { x: X1, y: Y1, p: pv / vv }; pen ? x.lineTo(X1, Y1) : x.moveTo(X1, Y1); pen = true; } x.stroke(); if (last) tag(x, `VWAP ${f(last.p)}`, Math.min(W - 6, last.x + 8), last.y - 10, col, last.x > W - 100 ? 'right' : 'left'); break; }
      case 'frvp': if (b) { const i0 = Math.max(0, Math.min(ch.idx(a.t), ch.idx(b.t))), i1 = Math.min(ch.n - 1, Math.max(ch.idx(a.t), ch.idx(b.t))); if (i1 < i0) break; let lo = Infinity, hi = -Infinity; for (let i = i0; i <= i1; i++) { lo = Math.min(lo, ch.d.l[i]); hi = Math.max(hi, ch.d.h[i]); } const N = 30, st_ = (hi - lo) / N || 1, up = Array(N).fill(0), dn = Array(N).fill(0); for (let i = i0; i <= i1; i++) { const v = ch.d.v?.[i] || 1, k0 = Math.max(0, Math.floor((ch.d.l[i] - lo) / st_)), k1 = Math.min(N - 1, Math.floor((ch.d.h[i] - lo) / st_)); for (let k = k0; k <= k1; k++) (ch.d.c[i] >= ch.d.o[i] ? up : dn)[k] += v / (k1 - k0 + 1); } const max = Math.max(...up.map((v, k) => v + dn[k])) || 1, x0 = ch.xOf(i0), wd = Math.max(60, ch.xOf(i1) - x0) * .7; let poc = 0; for (let k = 0; k < N; k++) { if (up[k] + dn[k] > up[poc] + dn[poc]) poc = k; const y0 = ch.y(lo + (k + 1) * st_), hh = Math.max(1, ch.y(lo + k * st_) - y0 - 1), w1 = up[k] / max * wd, w2 = dn[k] / max * wd; x.globalAlpha = .45; x.fillStyle = K.up; x.fillRect(x0, y0, w1, hh); x.fillStyle = K.dn; x.fillRect(x0 + w1, y0, w2, hh); } x.globalAlpha = 1; const yp = ch.y(lo + (poc + .5) * st_); seg(x, { x: x0, y: yp }, { x: ch.xOf(i1), y: yp }); tag(x, `POC ${f(lo + (poc + .5) * st_)}`, x0 + 4, yp - 9, col); x.lineWidth = 1; x.setLineDash([4, 4]); seg(x, { x: x0, y: 0 }, { x: x0, y: ch.sc.h }); seg(x, { x: ch.xOf(i1), y: 0 }, { x: ch.xOf(i1), y: ch.sc.h }); } break;
      case 'brush': x.lineJoin = 'round'; x.lineCap = 'round'; x.beginPath(); P.forEach((q, i) => i ? x.lineTo(q.x, q.y) : x.moveTo(q.x, q.y)); x.stroke(); x.lineCap = 'butt'; break;
      case 'text': x.font = `${12 + (s.width || 2) * 2}px "Schibsted Grotesk",system-ui,sans-serif`; tag(x, s.text || 'Text', a.x, a.y, col); s.tw = x.measureText(s.text || 'Text').width; x.font = '12px "Schibsted Grotesk",system-ui,sans-serif'; break;
      case 'fib': if (b) { const l = Math.min(a.x, b.x), r = Math.max(a.x, b.x, l + 60); const lv = s.levels || FIB; if (lv.includes(.618) && lv.includes(.65)) { const y1 = Y(ch, b.p + (a.p - b.p) * .618), y2 = Y(ch, b.p + (a.p - b.p) * .65); x.globalAlpha = .18; x.fillStyle = '#f0b90b'; x.fillRect(l, Math.min(y1, y2), r - l, Math.abs(y2 - y1)); x.globalAlpha = 1; x.fillStyle = col; } for (const k of s.levels || FIB) { const p = b.p + (a.p - b.p) * k, y = Y(ch, p); x.strokeStyle = k === .618 || k === .65 ? '#f0b90b' : col; x.lineWidth = 1; seg(x, { x: l, y }, { x: r, y }); tag(x, `${+(k * 100).toFixed(1)}  ${f(p)}`, r + 6, y, x.strokeStyle); } x.setLineDash([4, 4]); x.strokeStyle = col; seg(x, a, b); x.setLineDash([]); } break;
      case 'fibext': if (b) { x.lineWidth = 1; seg(x, a, b); if (c) { seg(x, b, c); for (const k of s.levels || EXTL) { const p = c.p + (b.p - a.p) * k, y = Y(ch, p); seg(x, { x: c.x, y }, { x: c.x + 130, y }); tag(x, `${k}  ${f(p)}`, c.x + 136, y, col); } } } break;
      case 'long': case 'short': { const [e, sl, tp] = P, r = Math.max(tp.x, e.x + 40), risk = Math.abs(e.p - sl.p) || 1, gain = Math.abs(tp.p - e.p), pc = v => (v / e.p * 100).toFixed(2);
        position(x, { x1: e.x, x2: r, ye: e.y, ys: sl.y, yt: tp.y, w: ch.pw, sel: true, top: `Target: ${f(tp.p)}  (${f(gain)}, ${pc(gain)}%)`, bottom: `Stop: ${f(sl.p)}  (${f(risk)}, ${pc(risk)}%)`, mid: `${s.kind === 'long' ? 'Long' : 'Short'} ${f(e.p)}   Risk/reward ${(gain / risk).toFixed(2)}` }); break; }
      case 'prange': case 'drange': case 'measure': if (b) { const up = b.p >= a.p, cc = s.kind === 'measure' ? (up ? '#089981' : '#f23645') : col; x.fillStyle = x.strokeStyle = cc; x.beginPath(); x.rect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y)); fill(.16); const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2; if (s.kind !== 'drange') seg(x, { x: mx, y: a.y }, { x: mx, y: b.y }); if (s.kind !== 'prange') seg(x, { x: a.x, y: my }, { x: b.x, y: my }); const bars = ch.idx(b.t) - ch.idx(a.t), mins = Math.round((b.t - a.t) / 60), dur = Math.abs(mins) >= 1440 ? (mins / 1440).toFixed(1) + 'd' : Math.abs(mins) >= 60 ? Math.floor(mins / 60) + 'h ' + Math.abs(mins % 60) + 'm' : mins + 'm'; const price = `${up ? '+' : ''}${f(b.p - a.p)} (${((b.p - a.p) / a.p * 100).toFixed(2)}%)`, time = `${bars} bars, ${dur}`; tag(x, s.kind === 'prange' ? price : s.kind === 'drange' ? time : price + '   ' + time, mx, Math.min(a.y, b.y) - 10, K.ink, 'center'); } break;
    }
    if (sel) for (const q of FREE(s.kind) ? [a, P[P.length - 1]] : P) { x.beginPath(); x.arc(q.x, q.y, 5.5, 0, 7); x.fillStyle = K.bg; x.fill(); x.strokeStyle = '#2962ff'; x.lineWidth = 2; x.stroke(); }
  }

  /* One long / short position: green to the target, red to the stop, the entry line, and a label pill on each */
  function position(x, o) {
    const w = o.x2 - o.x1, cx = Math.max(o.x1 + w / 2, 4), up = o.yt < o.ye;
    x.save(); x.font = '12px "Schibsted Grotesk",system-ui,sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
    x.fillStyle = 'rgba(8,153,129,.22)'; x.fillRect(o.x1, Math.min(o.ye, o.yt), w, Math.abs(o.yt - o.ye));
    x.fillStyle = 'rgba(242,54,69,.22)'; x.fillRect(o.x1, Math.min(o.ye, o.ys), w, Math.abs(o.ys - o.ye));
    x.strokeStyle = '#787b86'; x.lineWidth = 1; x.beginPath(); x.moveTo(o.x1, Math.round(o.ye) + .5); x.lineTo(o.x2, Math.round(o.ye) + .5); x.stroke();
    const pill = (text, y, fill) => { const tw = x.measureText(text).width + 16, l = o.pin ? o.x1 + 4 : Math.max(2, Math.min(cx - tw / 2, (o.w || 1e9) - tw - 2)); x.fillStyle = fill; x.beginPath(); x.roundRect(l, y - 10, tw, 20, 4); x.fill(); x.fillStyle = '#fff'; x.fillText(text, l + tw / 2, y + .5); };
    if (o.sel !== false) { pill(o.top, o.yt + (up ? -12 : 12) - (Math.abs(o.yt - o.ye) < 16 ? (o.ys > o.ye ? 14 : -14) : 0), '#089981'); pill(o.bottom, o.ys + (up ? 12 : -12), '#f23645'); }
    pill(o.mid, o.ye, o.midFill || '#434651');
    x.restore();
  }

  function render(ch) {
    if (!ch.d || !ch.sc) return;
    const x = ch.x; x.save(); x.beginPath(); x.rect(0, 0, ch.pw, ch.sc.h); x.clip();
    if (!st.hide) for (const s of list(ch)) if (!s.hidden && !(ch.end != null && ch.idx(s.pts[0].t) >= ch.n)) { paintOne(ch, s, st.sel === s); named(ch, s, x); }
    if (st.pending && st.pending.ch === ch) paintOne(ch, st.pending.shape, true);
    x.restore();
  }

  const dist = (px, py, a, b) => { const dx = b.x - a.x, dy = b.y - a.y, l = dx * dx + dy * dy, k = l ? Math.max(0, Math.min(1, ((px - a.x) * dx + (py - a.y) * dy) / l)) : 0; return Math.hypot(px - a.x - k * dx, py - a.y - k * dy); };
  function hit(ch, px, py, slack) {
    if (st.hide) return null;
    const W = ch.pw;
    for (const s of [...list(ch)].reverse()) {
      if (s.hidden) continue;
      const P = s.pts.map(q => ({ x: X(ch, q.t), y: Y(ch, q.p), p: q.p })), [a, b, c] = P;
      for (let i = 0; i < P.length; i++) if (!FREE(s.kind) && Math.hypot(px - P[i].x, py - P[i].y) < slack + 4) return { s, handle: i };
      const near = (p, q) => dist(px, py, p, q) < slack, inBox = (p, q) => px >= Math.min(p.x, q.x) - 4 && px <= Math.max(p.x, q.x) + 4 && py >= Math.min(p.y, q.y) - 4 && py <= Math.max(p.y, q.y) + 4;
      let ok = false;
      const chain = (pts, close) => pts.some((q, i) => i && near(pts[i - 1], q)) || (close && pts.length > 2 && near(pts[pts.length - 1], pts[0]));
      if (WAVE[s.kind] !== undefined || s.kind === 'path' || s.kind === 'polygon') ok = chain(P, s.kind === 'polygon');
      else if (FREE(s.kind)) ok = chain(P);
      else if (s.kind === 'trend' || s.kind === 'arrow' || s.kind === 'infoline' || s.kind === 'trendangle' || s.kind === 'forecast') ok = near(a, b);
      else if (s.kind === 'flat') ok = near(a, b) || near({ x: a.x, y: c.y }, { x: b.x, y: c.y });
      else if (s.kind === 'disjoint') ok = near(a, b) || near(c, P[3]);
      else if (s.kind === 'schiff' || s.kind === 'modschiff' || s.kind === 'inpitch' || s.kind === 'arc' || s.kind === 'rrect') ok = chain(P, true);
      else if (s.kind === 'fibchannel') ok = near(a, b) || near(b, c);
      else if (s.kind === 'fibfan' || s.kind === 'fibarcs' || s.kind === 'fibcircles' || s.kind === 'gannfan') ok = near(a, b);
      else if (s.kind === 'note' || s.kind === 'callout') { const q = s.kind === 'callout' ? b : { x: a.x, y: a.y - 34 }; ok = near(a, q) || (Math.abs(px - q.x) < (s.tw || 60) / 2 && Math.abs(py - q.y) < 15); }
      else if (s.kind === 'flag' || s.kind === 'sticker') ok = Math.abs(px - a.x) < 22 && py > a.y - 34 && py < a.y + 18;
      else if (s.kind === 'avwap') ok = Math.abs(px - a.x) < 24 && Math.abs(py - a.y) < 40;
      else if (s.kind === 'pitchfork') ok = near(a, { x: (b.x + c.x) / 2, y: (b.y + c.y) / 2 }) || near(b, c);
      else if (s.kind === 'fibtime') ok = Math.abs(px - a.x) < slack || Math.abs(px - b.x) < slack;
      else if (s.kind === 'circle') ok = Math.hypot(px - a.x, py - a.y) <= Math.hypot(b.x - a.x, b.y - a.y) + slack;
      else if (s.kind === 'arrowup' || s.kind === 'arrowdown') ok = Math.abs(px - a.x) < 12 && Math.abs(py - a.y - (s.kind === 'arrowup' ? 11 : -11)) < 16;
      else if (s.kind === 'pricelabel') ok = px >= a.x - 4 && px <= a.x + 90 && py >= a.y - 34 && py <= a.y + 4;
      else if (s.kind === 'ray') ok = near(a, far(a, b, W));
      else if (s.kind === 'extline') ok = near(far(b, a, W), far(a, b, W));
      else if (s.kind === 'hline') ok = Math.abs(py - a.y) < slack;
      else if (s.kind === 'hray') ok = Math.abs(py - a.y) < slack && px >= a.x - slack;
      else if (s.kind === 'vline') ok = Math.abs(px - a.x) < slack;
      else if (s.kind === 'cross') ok = Math.abs(px - a.x) < slack || Math.abs(py - a.y) < slack;
      else if (s.kind === 'channel') { const off = c.y - (a.y + (b.y - a.y) / (b.x - a.x || 1) * (c.x - a.x)); ok = near(a, b) || near({ x: a.x, y: a.y + off }, { x: b.x, y: b.y + off }); }
      else if (s.kind === 'triangle') ok = near(a, b) || near(b, c) || near(c, a);
            else if (s.kind === 'text') ok = px >= a.x - 4 && px <= a.x + (s.tw || 60) + 4 && Math.abs(py - a.y) < 14;
      else if (s.kind === 'fib') ok = (s.levels || FIB).some(k => Math.abs(py - Y(ch, b.p + (a.p - b.p) * k)) < slack && px >= Math.min(a.x, b.x) && px <= Math.max(a.x, b.x, Math.min(a.x, b.x) + 60));
      else if (s.kind === 'fibext') ok = near(a, b) || near(b, c);
      else if (s.kind === 'long' || s.kind === 'short') ok = px >= a.x - 4 && px <= Math.max(c.x, a.x + 40) && py >= Math.min(b.y, c.y) && py <= Math.max(b.y, c.y);
      else ok = inBox(a, b);
      if (ok) return { s, handle: -1 };
    }
    return null;
  }

  /* Words on the chart are typed into the app's own box: browser pop-ups are blocked in some app views. */
  const WORDY = ['text', 'note', 'callout', 'flag', 'sticker'];
  function editText(shape, fresh) {
    const sticker = shape.kind === 'sticker', was = shape.text || (sticker ? '\u{1F525}' : '');
    dlg(`<h2>${sticker ? 'Sticker' : WORDY.includes(shape.kind) ? 'Text on the chart' : 'Label'}</h2><form><input class="f2" id="dtx" maxlength="80" autocomplete="off" aria-label="${sticker ? 'Emoji' : 'Text'}" placeholder="${sticker ? 'Type an emoji' : 'Type your text'}" style="width:100%"><div class="row" style="margin-top:12px"><button class="go">Save</button><button type="button" class="sec" data-x>Cancel</button></div></form>`, () => { shape.text = document.querySelector('#dtx').value.trim().slice(0, 80); shape.typed = true; drop(); store(); emit(); repaint(); });
    const box = document.querySelector('#dtx'), d = document.querySelector('#dlg'); box.value = was; box.focus(); box.select();
    // a new text with nothing typed leaves nothing behind
    const drop = () => { if (!shape.text && ['text', 'sticker', 'note', 'callout'].includes(shape.kind)) { for (const k in all) all[k] = all[k].filter(o => o !== shape); if (st.sel === shape) st.sel = null; store(); emit(); repaint(); } };
    d.addEventListener('close', () => { setTimeout(() => { if (fresh && !shape.typed) drop(); }, 0); }, { once: true });
  }

  function finish(ch, shape) {
    snapshot(); list(ch).push(shape); store(); st.pending = null; st.sel = shape;
    if (!st.keep) st.tool = null;
    if (WORDY.includes(shape.kind)) editText(shape, true);
    if (shape.kind === 'measure') { st.sel = null; }
    emit(); repaint();
  }
  function endMany() { const p = st.pending; if (!p?.many) return; p.shape.pts.pop(); if (p.shape.pts.length > 1) finish(p.ch, p.shape); else { st.pending = null; repaint(); } }
  function attach(ch) {
    ch.cv.addEventListener('dblclick', e => {
      if (st.pending?.many) { e.stopImmediatePropagation(); endMany(); return; }
      if (st.sel && st.sel.kind && !st.tool && (WORDY.includes(st.sel.kind) || ['rect', 'hline', 'hray', 'trend'].includes(st.sel.kind))) { e.stopImmediatePropagation(); editText(st.sel); }
    }, { capture: true });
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
        if (need < 0) { const pend = st.pending; if (!pend || pend.ch !== ch) { st.pending = { ch, shape: make(ch, st.tool, [{ t: q.t, p: q.p }, { t: q.t, p: q.p }]), set: 1, many: true }; } else { const pts = pend.shape.pts; pts[pts.length - 1] = { t: q.t, p: q.p }; const prev = pts[pts.length - 2]; if (pts.length > 2 && Math.hypot(X(ch, prev.t) - q.x, Y(ch, prev.p) - q.y) < 9) return endMany(); pts.push({ t: q.t, p: q.p }); pend.set = pts.length - 1; } return repaint(); }
        if (need === 0) { st.pending = { ch, shape: make(ch, st.tool, [{ t: q.t, p: q.p }]), brush: true }; return; }
        if (need === 1) return finish(ch, make(ch, st.tool, [{ t: q.t, p: q.p }]));
        if (!st.pending || st.pending.ch !== ch) { st.pending = { ch, shape: make(ch, st.tool, [{ t: q.t, p: q.p }, { t: q.t, p: q.p }]), set: 1, down: q }; repaint(); return; }
        const s = st.pending.shape; s.pts[st.pending.set] = { t: q.t, p: q.p }; st.pending.set++;
        if (st.pending.set >= need) return finish(ch, s);
        s.pts.push({ t: q.t, p: q.p }); return repaint();
      }
      const h = hit(ch, q.x, q.y, slack);
      if (!h) { if (st.sel) { st.sel = null; emit(); repaint(); } return; }
      // With a finger, putting it down near a level only selects it and the chart still pans. A line moves only when it was already selected before this touch.
      if (e.pointerType !== 'mouse' && st.sel !== h.s) { st.sel = h.s; emit(); repaint(); return; }
      stop(e); ch.on.active?.(); c.setPointerCapture(e.pointerId); st.sel = h.s; emit(); repaint();
      if (!st.lock && !h.s.locked) st.drag = { ch, s: h.s, handle: h.handle, from: q, pts: h.s.pts.map(p => ({ ...p, i: ch.idx(p.t) })), moved: false };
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
        if (pend.many) return stop(e);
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
    const k0 = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
    if (mod && k0 === 'z') { e.preventDefault(); e.shiftKey ? api.redo() : api.undo(); }
    if (mod && k0 === 'y') { e.preventDefault(); api.redo(); }
    if (mod && k0 === 'c' && st.sel && !String(getSelection())) api.copy();
    if (mod && k0 === 'v' && clip) { e.preventDefault(); api.paste(); }
    if (e.key === 'Enter' && st.pending?.many) { e.preventDefault(); endMany(); }
    if (st.sel && !mod && !e.altKey && /^Arrow/.test(e.key)) { e.preventDefault(); e.stopImmediatePropagation(); api.nudge(e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0, e.key === 'ArrowUp' ? 1 : e.key === 'ArrowDown' ? -1 : 0); }
    if (e.altKey) { const k = { t: 'trend', h: 'hline', j: 'hray', v: 'vline', f: 'fib', r: 'rect' }[e.key.toLowerCase()]; if (k) { e.preventDefault(); api.pick(k); } }
  }, { capture: true });

  const api = {
    TOOLS, COLORS, st, REC, position, pickAt: (ch, x, y) => { const h = hit(ch, x, y, 10); if (h) { st.sel = h.s; emit(); repaint(); } return h?.s || null; },
    create(ch, sym, kind, pts) { snapshot(); const s = make(ch, kind, pts); (all[sym] ||= []).push(s); st.sel = s; store(); emit(); repaint(); if (WORDY.includes(kind)) editText(s, true); return s; }, saveDefault, reset, editText, onChange: f => listeners.push(f),
    copy(s = st.sel) { if (s) { clip = JSON.stringify(s); } },
    paste() { if (typeof cell !== 'function') return; if (!clip) return void toast('Copy a drawing first, then paste it'); const c = cell(), s = JSON.parse(clip), ch = c.chart; snapshot(); s.id = 'x' + Date.now().toString(36); const shift = ch.price(ch.sc.h / 2 - 24) - ch.price(ch.sc.h / 2); s.pts = s.pts.map(p => ({ t: p.t, p: +(p.p + shift).toFixed(ch.dg + 1) })); (all[c.sym] ||= []).push(s); st.sel = s; store(); emit(); repaint(); },
    nudge(dx, dy) { const s = st.sel; if (!s || s.locked || st.lock) return; const ch = cell().chart; snapshot(); const step = Math.abs(ch.price(0) - ch.price(2)); s.pts = s.pts.map(p => ({ t: dx ? ch.tOf(Math.max(0, ch.idx(p.t) + dx)) : p.t, p: +(p.p + dy * step).toFixed(ch.dg + 1) })); store(); repaint(); },
    select(s) { st.sel = s; emit(); repaint(); },
    edit(s, patch) { snapshot(); Object.assign(s, patch); store(); emit(); repaint(); },
    delete(s) { snapshot(); for (const k in all) all[k] = all[k].filter(o => o !== s); if (st.sel === s) st.sel = null; store(); emit(); repaint(); },
    everything: () => all, save: store,
    redo() { const v = redo.pop(); if (!v) return; undo.push(JSON.stringify(all)); all = JSON.parse(v); st.sel = null; store(); emit(); repaint(); },
    pick(k) { st.tool = k; st.pending = null; st.sel = null; emit(); repaint(); },
    toggle(k) { st[k] = !st[k]; emit(); repaint(); },
    style(patch) { Object.assign(st, patch); if (st.sel) { snapshot(); Object.assign(st.sel, patch); store(); } emit(); repaint(); },
    remove() { if (!st.sel) return; snapshot(); for (const k in all) all[k] = all[k].filter(s => s !== st.sel); st.sel = null; store(); emit(); repaint(); },
    clear(sym) { snapshot(); all[sym] = []; st.sel = null; st.pending = null; store(); emit(); repaint(); },
    undo() { const v = undo.pop(); if (!v) return; redo.push(JSON.stringify(all)); all = JSON.parse(v); st.sel = null; st.pending = null; store(); emit(); repaint(); },
    depth: () => undo.length,
    count: sym => (all[sym] || []).length, list: sym => all[sym] || [],
    add(sym, kind, pts, extra) { snapshot(); (all[sym] ||= []).push({ id: 'x' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5), kind, pts, color: st.color, width: st.width, ...extra }); store(); repaint(); }
  };
  return api;
})();
