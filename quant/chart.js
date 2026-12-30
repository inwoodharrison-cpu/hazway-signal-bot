/* Hazway Quant chart: one canvas, price pane plus a pane for each indicator that does not sit on price. */
const K = { bg: '#131417', grid: '#1e2025', ink: '#eaf2f5', mute: '#8fa6b3', up: '#3cc88f', dn: '#f0616d', gold: '#d7bb80', line: '#2b4252', me: '#6fd3e8', ai: '#b69cff' };
/* What the person picked in chart settings. */
const O = { tz: 'Europe/London', countdown: true, lastLine: true, percent: false, invert: false, crossStyle: 'dash', watermark: false, fs: 11.5, gridV: true, gridH: true, gradient: false, indexed: false, sessions: false, prevDay: false, nav: true };
const lonOff = t => HQ.tzOff(O.tz, t);
const lon = t => new Date((t + lonOff(t)) * 1000), P2 = n => String(n).padStart(2, '0'), MON = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
const fmtT = (t, tf) => { const d = lon(t); return `${d.getUTCDate()} ${MON[d.getUTCMonth()]}${tf >= 1440 ? ' ' + d.getUTCFullYear() : ' ' + P2(d.getUTCHours()) + ':' + P2(d.getUTCMinutes())}`; };
// Shared candle glyph used by interactive HazView and compact 3D market displays.
// The host supplies observed OHLC and coordinate transforms, never a second feed.
function paintCandleGlyph(x,{X,yo,yc,yh,yl,bw,c,wick=c,edge=null,type='candles',up=true,body=true,back=K.bg,wickWidth=1,minBody=1,half=bw/2}){
  x.fillStyle=x.strokeStyle=c;x.lineWidth=1;
  if(type==='bars'){x.fillRect(X,yh,1,yl-yh||1);x.fillRect(X-bw/2,yo,bw/2,1);x.fillRect(X,yc,bw/2,1);return;}
  x.fillStyle=wick;x.fillRect(X,yh,wickWidth,Math.max(1,yl-yh));x.fillStyle=c;
  if(!body)return;
  const top=Math.min(yo,yc),h=Math.max(minBody,Math.abs(yc-yo));
  if(type==='hollow'&&up){x.fillStyle=back;x.fillRect(X-half,top,bw,h);x.strokeRect(X-half+.5,top+.5,Math.max(1,bw-1),Math.max(1,h-1));}
  else{x.fillRect(X-half,top,bw,h);if(edge){x.strokeStyle=edge;x.strokeRect(X-half+.5,top+.5,Math.max(1,bw-1),Math.max(1,h-1));}}
}
class Chart {
  constructor(el, on) {
    this.el = el; this.on = on; this.cv = document.createElement('canvas'); this.cv.tabIndex = 0; this.cv.setAttribute('role', 'img'); this.cv.setAttribute('aria-label', 'Price chart. Drag to move, scroll or pinch to zoom.'); el.append(this.cv); this.x = this.cv.getContext('2d');
    // The crosshair is a cheap overlay: pointer movement no longer re-renders
    // candles, indicators, trade boxes and volume profiles every frame.
    this.crossCv = document.createElement('canvas');
    this.crossCv.setAttribute('aria-hidden', 'true');
    Object.assign(this.crossCv.style, { position: 'absolute', inset: '0', pointerEvents: 'none' });
    el.append(this.crossCv); this.crossX = this.crossCv.getContext('2d');
    this.d = null; this.tf = 15; this.w = 7; this.off = 6; this.scripts = []; this.draws = []; this.bot = []; this.callMarkers = []; this.scannerZones = []; this.notes = []; this.type = 'candles'; this.log = false; this.pz = 1; this.po = 0; this.hover = null; this.tool = null; this.sel = null; this.pt = new Map(); this.end = null; this.pos = [];
    this.dg = 2; this.ro = new ResizeObserver(() => this.size()); this.ro.observe(el); this.bind();
  }
  size() { const r = this.el.getBoundingClientRect(), q = Math.min(devicePixelRatio || 1, 2.5); if (!r.width || !r.height) return; if (this.W === r.width && this.H === r.height && this.pixelRatio === q) return; this.pixelRatio = q; this.W = r.width; this.H = r.height; this.cv.width = r.width * q; this.cv.height = r.height * q; this.cv.style.width = r.width + 'px'; this.cv.style.height = r.height + 'px'; this.x.setTransform(q, 0, 0, q, 0, 0); this.crossCv.width = this.cv.width; this.crossCv.height = this.cv.height; this.crossCv.style.width = this.cv.style.width; this.crossCv.style.height = this.cv.style.height; this.crossX.setTransform(q, 0, 0, q, 0, 0); this.paint(); }
  setData(d, tf) {
    if (tf !== this.tf) { this.off = 6; this.pz = 1; this.po = 0; this.viewStamp = null; this.hover = null; }
    this.d = d; this.tf = tf; this.ha = null; this.syncViewport(); this.paint();
  }
  // Data arrays can be mutated in place by the feed or replaced by a history
  // refresh. Retain the same timestamp at the same screen location when the
  // user is reading the past or has a finger down; at the live edge, follow.
  syncViewport() {
    const t = this.d?.t; if (!t?.length || !this.W) return;
    const old = this.viewStamp, n = t.length, last = t[n - 1];
    if (old && old.tf === this.tf && old.end == null && this.end == null &&
        (old.n !== n || old.first !== t[0] || old.last !== last || old.t !== t) &&
        (this.off < 0 || this.pt.size)) {
      let i = this.idx(old.anchor), oldDistance = old.distance;
      // If a refreshed history window dropped the anchor, don't invent it.
      if (t[i] !== old.anchor) { i = this.idx(old.last); oldDistance = 0; }
      if (t[i] === old.anchor || t[i] === old.last) {
        const delta = oldDistance - (n - 1 - i);
        this.off += delta;
        if (this.d0 && this.pt.size) this.d0.off += delta;
        if (this.pinch) this.pinch.off += delta;
      }
    }
    const i = Math.max(0, Math.min(n - 1, this.iOf(this.pw / 2)));
    this.viewStamp = { tf: this.tf, end: this.end, n, first: t[0], last, t, anchor: t[i], distance: n - 1 - i };
  }
  get n() { return this.end == null ? this.d.t.length : this.end; }
  get pw() { return this.W - 62; }
  xOf(i) { return this.pw - (this.n - 1 - i + this.off) * this.w - this.w / 2; }
  indexAt(x) { return this.n - 1 + this.off - (this.pw - x - this.w / 2) / this.w; }
  iOf(x) { return Math.round(this.indexAt(x)); }
  idx(t) { const a = this.d.t; let l = 0, h = a.length - 1; if (t > a[h]) return h + Math.round((t - a[h]) / (this.tf * 60)); while (l < h) { const m = (l + h + 1) >> 1; if (a[m] <= t) l = m; else h = m - 1; } return l; }
  tOf(i) { const a = this.d.t; return i < a.length ? a[Math.max(0, i)] : a[a.length - 1] + (i - a.length + 1) * this.tf * 60; }
  range() { return [Math.max(0, this.iOf(0) - 1), Math.min(this.n - 1, this.iOf(this.pw) + 1)]; }
  show(i0, i1) { const n = Math.max(10, i1 - i0); this.w = Math.max(.6, Math.min(this.footprint ? 160 : 40, this.pw / n)); this.off = -(this.n - 1 - i1); this.pz = 1; this.po = 0; this.paint(); }
  paint() { if (this.raf) return; this.raf = requestAnimationFrame(() => { this.raf = 0; try { this.draw(); this.externalRendered?.(); this.drawCross(); } catch (e) { console.error(e); } }); }
  paintCross() {
    // Data window is wired to the full draw hook; preserve its live values.
    if (document.getElementById?.('dwin')) { this.paint(); return; }
    if (this.raf || this.crossRaf) return;
    this.crossRaf = requestAnimationFrame(() => { this.crossRaf = 0; if (!this.raf) this.drawCross(); });
  }
  setHover(h) {
    if (!h && !this.hover) return;
    this.hover = h;
    if (!h) this.on.hover?.(null);
    this.paintCross();
  }
  drawCross() {
    const x = this.crossX; if (!x || !this.W || !this.H) return;
    x.clearRect(0, 0, this.W, this.H);
    if (!this.hover || this.pinch || !this.sc || !this.n) return;
    x.font = O.fs + 'px HV,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Ubuntu,sans-serif';
    x.textBaseline = 'middle';
    this.cross(this.hover, this.sc.h, this.H - 24, x);
  }
  y(p) { const s = this.sc, f = this.log ? Math.log(p) : p, k = (s.max - f) / (s.max - s.min); return s.top + (O.invert ? 1 - k : k) * s.h; }
  price(y) { const s = this.sc, k = (y - s.top) / s.h, f = s.max - (O.invert ? 1 - k : k) * (s.max - s.min); return this.log ? Math.exp(f) : f; }
  heikin() {
    // setData invalidates corrected history. Stream observations only
    // change the tail, so reuse all earlier Heikin-Ashi candles.
    const d=this.d, n=d.t.length;
    const r=this.ha && this.ha.n===n ? this.ha : {n,o:[],h:[],l:[],c:[]};
    for(let i=Math.max(0,r.c.length-1);i<n;i++){
      const close=(d.o[i]+d.h[i]+d.l[i]+d.c[i])/4;
      const open=i ? (r.o[i-1]+r.c[i-1])/2 : (d.o[i]+d.c[i])/2;
      r.o[i]=open; r.c[i]=close;
      r.h[i]=Math.max(d.h[i],open,close); r.l[i]=Math.min(d.l[i],open,close);
    }
    return this.ha=r;
  }
  draw() {
    const x = this.x, W = this.W, H = this.H; if (!W || !this.d?.t?.length || !this.n || W <= 62 || H <= 24) { this.sc = null; if(W&&H){x.fillStyle=K.bg;x.fillRect(0,0,W,H)} return; } this.syncViewport(); const pw = this.pw, ph = H - 24; let back = K.bg; if (O.gradient && K.bg2) { back = x.createLinearGradient(0, 0, 0, H); back.addColorStop(0, K.bg); back.addColorStop(1, K.bg2); } x.fillStyle = back; x.fillRect(0, 0, W, H); if (O.watermark && this.mark) { x.save(); x.fillStyle = K.mute; x.globalAlpha = .13; x.textAlign = 'center'; x.textBaseline = 'middle'; x.font = `700 ${Math.min(64, pw / 9)}px HV,sans-serif`; x.fillText(this.mark, pw / 2, ph * .45); x.restore(); } x.font = O.fs + 'px HV,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Ubuntu,sans-serif'; x.lineJoin = 'round';
    const subs = this.scripts.filter(s => s.res && !s.hide && !s.res.meta.overlay && s.res.plots.some(p => !p.hide)).slice(0, 8), sh = subs.length ? Math.min(ph * .55 / subs.length, ph * .22, 130) : 0, mh = ph - sh * subs.length, [a, b] = this.range(), d = this.type === 'heikin' ? this.heikin() : this.d;
    let mn = Infinity, mx = -Infinity; for (let i = a; i <= b; i++) { if (d.l[i] < mn) mn = d.l[i]; if (d.h[i] > mx) mx = d.h[i]; } if (mn > mx) { this.sc = null; x.fillStyle = K.mute; x.textAlign = 'center'; x.fillText('No candles here. Drag back to the price.', pw / 2, ph / 2); return; }
    if(this.positionFocus!=null&&this.end==null&&b===this.n-1){
      const t=(this.bot||[]).find(q=>q.id===this.positionFocus&&q.status==='OPEN');
      if(t)for(const q of this.positionLevels(t)){mn=Math.min(mn,q.price);mx=Math.max(mx,q.price);}
      else this.positionFocus=null;
    }
    for(const value of this.externalScalePrices?.(a,b)||[])if(Number.isFinite(value)&&value>0){mn=Math.min(mn,value);mx=Math.max(mx,value)}
    for(const q of this.draws)if((q.quick||q.studyTf)&&this.idx(q.t1)<=b&&this.idx(q.t1)<this.n){mn=Math.min(mn,q.p1,q.p2??q.p1);mx=Math.max(mx,q.p1,q.p2??q.p1)}
    const cmp = this.cmpLines(a, b); for (const c of cmp) for (const q of c.pts) { if (q.v < mn) mn = q.v; if (q.v > mx) mx = q.v; }
    if (this.log) { mn = Math.log(mn); mx = Math.log(mx); } const pad = (mx - mn || 1) * .09, mid = (mn + mx) / 2, half = ((mx - mn) / 2 + pad) / this.pz, sft = this.po * half * 2; this.sc = { top: 0, h: mh, min: mid - half + sft, max: mid + half + sft };
    const lo = this.price(mh), hi = this.price(0), st = nice((hi - lo) / Math.max(3, mh / 60)); x.lineWidth = 1; x.textBaseline = 'middle';
    x.save(); x.beginPath(); x.rect(0, 0, pw, mh); x.clip(); for (const s of this.scripts) if (s.res && !s.hide) for (let i = a; i <= b; i++) { const bg = s.res.bg?.[i - s.res.from]; if (bg) { x.fillStyle = bg; x.fillRect(this.xOf(i) - this.w / 2, 0, this.w + .5, mh); } }
    x.strokeStyle = O.gridH ? K.gridH || K.grid : 'rgba(0,0,0,0)'; for (let p = Math.ceil(lo / st) * st; p < hi; p += st) { const y = Math.round(this.y(p)) + .5; x.beginPath(); x.moveTo(0, y); x.lineTo(pw, y); x.stroke(); } x.restore();
    this.times(a, b, ph); if (O.sessions && this.tf < 240) this.sessions(a, b, mh); if (O.prevDay && this.tf < 1440) this.prevDay(a, b, mh);
    x.save(); x.beginPath(); x.rect(0, 0, pw, mh); x.clip(); this.tags = []; this.labelRects = [];
    const legendHeight = this.el.parentElement?.querySelector('.leg')?.offsetHeight || 0;
    this.labelTop = Math.min(Math.max(9,mh-20),Math.max(10,legendHeight+12));
    window.QuoteHeatmap?.draw(this,a,b);
    this.objects(a, b, false); this.shapes(false); this.externalLayers?.('bottom',a,b); const bw = Math.max(1, Math.floor(this.w * .68));
    const paint = {}; for (const s of this.scripts) if (s.res && !s.hide) for (let i = a; i <= b; i++) {
      const color = s.res.bars?.[i - s.res.from];
      if (color !== undefined) paint[i] = color;
    }
    if (this.type === 'line' || this.type === 'area') { x.beginPath(); for (let i = a; i <= b; i++) { const X = this.xOf(i), Y = this.y(d.c[i]); i === a ? x.moveTo(X, Y) : x.lineTo(X, Y); } x.strokeStyle = K.gold; x.lineWidth = 1.6; x.stroke(); if (this.type === 'area') { x.lineTo(this.xOf(b), mh); x.lineTo(this.xOf(a), mh); x.fillStyle = '#d7bb8022'; x.fill(); } }
    else for (let i = a; i <= b; i++) { const up=d.c[i]>=d.o[i],X=Math.round(this.xOf(i)*(this.pixelRatio||1))/(this.pixelRatio||1),c=paint[i]||(up?(K.cu||K.up):(K.cd||K.dn)),yo=this.y(d.o[i]),yc=this.y(d.c[i]);paintCandleGlyph(x,{X,yo,yc,yh:this.y(d.h[i]),yl:this.y(d.l[i]),bw,c,wick:paint[i]||(up?K.wu:K.wd)||c,edge:this.w>4?(paint[i]||(up?K.bu:K.bd)):null,type:this.type,up,body:this.type==='bars'||this.w>2&&!window.Footprint?.replaceBody(this,i,b),half:bw>>1}); }
    for (const s of this.scripts) if (s.res && !s.hide && s.res.meta.overlay) { this.plots(s, a, b, p => this.y(p)); for (const h of s.res.hlines) this.hl(h.price, h.color, h.title); } this.footprintMarks(a, b); this.playbookMarks(a, b); this.marks(a, b); this.trades(a, b); this.drawCmp(cmp); this.objects(a, b, true); this.shapes(true); if(!this.playbook&&typeof drawPaperBoxes==='function')drawPaperBoxes(this); this.botMarks(a,b); this.scannerZoneMarks(a,b); this.callMarks(a,b); this.teach(a, b);
    this.externalLayers?.('top',a,b); for (const p of this.pos) this.hl(p.price, p.color, p.text, true); x.restore();
    subs.forEach((s, k) => this.sub(s, a, b, mh + k * sh, sh)); x.fillStyle = back; x.fillRect(pw, 0, 62, ph); x.strokeStyle = K.line; x.beginPath(); x.moveTo(pw + .5, 0); x.lineTo(pw + .5, ph); x.moveTo(0, ph + .5); x.lineTo(W, ph + .5); x.stroke(); x.textAlign = 'left'; x.fillStyle = K.mute; for (let p = Math.ceil(lo / st) * st; p < hi; p += st) x.fillText(O.percent ? this.pct(p, a) : O.indexed ? (p / d.c[Math.max(0, a)] * 100).toFixed(2) : p.toFixed(Math.max(0, Math.min(this.dg, Math.ceil(-Math.log10(st)) + (st % 1 ? 1 : 0)))), pw + 7, this.y(p));
    subs.forEach((s, k) => { x.fillStyle = K.mute; const q = s._s; if (q) { x.fillText(sig(q[1]), pw + 7, mh + k * sh + 16); x.fillText(sig(q[0]), pw + 7, mh + k * sh + sh - 9); } });
    const L = this.n - 1, lp = this.d.c[L], up = lp >= this.d.o[L], lc = up ? K.up : K.dn;
    if (O.lastLine) { x.save(); x.globalAlpha = .7; x.setLineDash([2, 3]); x.strokeStyle = lc; x.beginPath(); x.moveTo(0, Math.round(this.y(lp)) + .5); x.lineTo(pw, Math.round(this.y(lp)) + .5); if (this.y(lp) > 0 && this.y(lp) < mh) x.stroke(); x.restore(); }
    this.tag(lp, lc, '#ffffff'); this.left = null;
    if (O.countdown && this.end == null) { const s = Math.ceil(this.d.t[L] + this.tf * 60 - Date.now() / 1000), y = this.y(lp); if (s > 0 && s <= this.tf * 60 && y > 0 && y < mh) { this.left = s; const t = s >= 86400 ? Math.floor(s / 86400) + 'd ' + Math.floor(s % 86400 / 3600) + 'h' : (s >= 3600 ? Math.floor(s / 3600) + ':' : '') + P2(Math.floor(s % 3600 / 60)) + ':' + P2(s % 60); x.fillStyle = lc; x.fillRect(pw + 1, y + 9, 61, 15); x.fillStyle = '#ffffff'; x.textAlign = 'left'; x.fillText(t, pw + 6, y + 17); } } if (this.rect) { x.fillStyle = '#6fd3e822'; x.strokeStyle = K.me; const r = this.rect; x.fillRect(r.x, r.y, r.w, r.h); x.strokeRect(r.x, r.y, r.w, r.h); }
  }
  /* other markets laid over this one, rebased to the first candle on screen so they compare as percentages */
  cmpLines(a, b) { const d = this.d; return (this.cmp || []).map(c => { const q = c.d; if (!q?.t.length) return null; let j = 0, l = 0, h = q.t.length - 1; while (l < h) { const m = (l + h + 1) >> 1; if (q.t[m] <= d.t[a]) l = m; else h = m - 1; } j = l; const base = q.c[j], p0 = d.c[a], pts = []; for (let i = a; i <= b && i < this.n; i++) { while (j + 1 < q.t.length && q.t[j + 1] <= d.t[i]) j++; if (q.t[j] <= d.t[i]) pts.push({ i, v: p0 * q.c[j] / base }); } return { ...c, pts, pc: pts.length ? (pts[pts.length - 1].v / p0 - 1) * 100 : 0 }; }).filter(Boolean); }
  drawCmp(cmp) { const x = this.x; cmp.forEach((c, k) => { x.strokeStyle = x.fillStyle = c.color; x.lineWidth = 1.5; x.beginPath(); c.pts.forEach((q, n) => n ? x.lineTo(this.xOf(q.i), this.y(q.v)) : x.moveTo(this.xOf(q.i), this.y(q.v))); x.stroke(); const l = c.pts[c.pts.length - 1]; if (!l) return; const t = `${c.sym} ${c.pc >= 0 ? '+' : ''}${c.pc.toFixed(2)}%`; x.textAlign = 'right'; x.textBaseline = 'middle'; x.fillText(t, this.pw - 6, this.y(l.v) - 9); }); }
  /* shade the Tokyo, London and New York sessions (London clock) */
  sessions(a, b, mh) { const x = this.x; for (let i = a; i <= b && i < this.n; i++) { const d = new Date((this.d.t[i] + HQ.tzOff('Europe/London', this.d.t[i])) * 1000), h = d.getUTCHours() + d.getUTCMinutes() / 60, c = h >= 13 && h < 21 ? '#2962ff' : h >= 7 && h < 13 ? '#089981' : h < 7 ? '#ab47bc' : null; if (!c) continue; x.globalAlpha = .06; x.fillStyle = c; x.fillRect(this.xOf(i) - this.w / 2, 0, this.w + .5, mh); } x.globalAlpha = 1; }
  /* yesterday's high, low and close, stepped across each day */
  prevDay(a, b, mh) { const x = this.x, d = this.d, day = t => Math.floor((t + 2 * 3600) / 86400); let i = a; while (i > 0 && day(d.t[i - 1]) === day(d.t[a])) i--; const prevOf = k => { let j = k - 1; if (j < 0) return null; const dd = day(d.t[j]); let h = -Infinity, l = Infinity; const c = d.c[j]; while (j >= 0 && day(d.t[j]) === dd) { h = Math.max(h, d.h[j]); l = Math.min(l, d.l[j]); j--; } return { h, l, c }; }; while (i <= b && i < this.n) { let e = i; while (e + 1 < this.n && day(d.t[e + 1]) === day(d.t[i])) e++; const p = prevOf(i); if (p) { const X0 = this.xOf(i) - this.w / 2, X1 = this.xOf(e) + this.w / 2; x.lineWidth = 1; x.setLineDash([5, 4]); for (const [v, col, name] of [[p.h, '#089981', 'PDH'], [p.l, '#f23645', 'PDL'], [p.c, '#8b8f9a', 'PDC']]) { const y = Math.round(this.y(v)) + .5; x.strokeStyle = x.fillStyle = col; x.beginPath(); x.moveTo(X0, y); x.lineTo(X1, y); x.stroke(); x.textAlign = 'left'; x.textBaseline = 'bottom'; x.fillText(name, Math.max(2, X0 + 3), y - 1); } x.setLineDash([]); } i = e + 1; } }
  pct(p, a) { const base = this.d.c[Math.max(0, a)], v = (p / base - 1) * 100; return (v > 0 ? '+' : '') + v.toFixed(2) + '%'; }
  tag(p, bg, fg, x = this.x) { const y = this.y(p); if (y < 0 || y > this.sc.h) return; x.fillStyle = bg; x.fillRect(this.pw + 1, y - 9, 61, 18); x.fillStyle = fg; x.textAlign = 'left'; x.textBaseline = 'middle'; x.fillText(p.toFixed(this.dg), this.pw + 6, y + .5); }
  footprintMarks(a, b) { if (this.footprint && window.Footprint) window.Footprint.draw(this, a, b); }
  playbookMarks(a, b) {
    const L = this.playbook; if (!L || this.end != null) return; const x = this.x, top = this.sc.top, bot = this.sc.top + this.sc.h;
    x.save();
    for (const e of L.emas || []) { x.strokeStyle = e.color; x.lineWidth = 1.5; x.globalAlpha = .9; x.beginPath(); let on = false; for (let i = a; i <= b; i++) { const v = e.vals[i]; if (!Number.isFinite(v)) continue; const X = this.xOf(i), Y = this.y(v); on ? x.lineTo(X, Y) : (x.moveTo(X, Y), on = true); } x.stroke(); }
    x.globalAlpha = 1;
    for (const h of L.levels || []) {
      const y = this.y(h.price); if (y < top || y > bot) continue;
      if (h.top !== h.bottom && h.top != null) { const y1 = this.y(h.top), y2 = this.y(h.bottom); x.globalAlpha = .1; x.fillStyle = h.color; x.fillRect(0, Math.min(y1, y2), this.pw, Math.max(2, Math.abs(y2 - y1))); x.globalAlpha = 1; }
      this.hl(h.price, h.color, h.title, h.dash);
    }
    x.restore();
  }
  hl(p, c, t, dash) { const x = this.x, y = Math.round(this.y(p)) + .5; x.strokeStyle = c; x.lineWidth = 1; x.setLineDash(dash ? [5, 4] : []); x.beginPath(); x.moveTo(0, y); x.lineTo(this.pw, y); x.stroke(); x.setLineDash([]); if (t) { x.fillStyle = c; x.textAlign = 'left'; x.fillText(t, 8, y - 8); } }
  times(a, b, ph) { const x = this.x, gap = Math.max(1, Math.ceil(84 / this.w)); x.textAlign = 'center'; let lx = -99, ld = null; for (let i = a; i <= b; i++) { const d = lon(this.d.t[i]), day = this.tf >= 1440 ? d.getUTCFullYear() * 12 + d.getUTCMonth() : d.getUTCDate(), nd = ld !== null && day !== ld; ld = day; const X = this.xOf(i); if ((nd && X - lx > 46) || (i % gap === 0 && X - lx > 78)) { if (O.gridV) { x.strokeStyle = K.gridV || K.grid; x.beginPath(); x.moveTo(Math.round(X) + .5, 0); x.lineTo(Math.round(X) + .5, ph); x.stroke(); } x.fillStyle = nd ? K.ink : K.mute; if (X > 24 && X < this.pw - 20) x.fillText(this.tf >= 1440 ? MON[d.getUTCMonth()] + ' ' + String(d.getUTCFullYear()).slice(2) : nd ? d.getUTCDate() + ' ' + MON[d.getUTCMonth()] : P2(d.getUTCHours()) + ':' + P2(d.getUTCMinutes()), X, ph + 13); lx = X; } } }
  plots(s, a, b, Y) { const x = this.x, f = s.res.from; for (const p of s.res.plots) { if (p.hide) continue; const st = p.style, z = Y(0); x.lineWidth = Math.min(4, p.width); x.strokeStyle = p.color; let pen = false, pc = p.color; x.beginPath(); for (let i = Math.max(a, f); i <= b; i++) { const v = p.data[i - f], X = this.xOf(i + (p.offset || 0)); if (v !== v || v === undefined) { if (st !== 'linebr' && st !== 'line' || p.colors) { } pen = false; continue; } const c = p.colors ? p.colors[i - f] : p.color, y = Y(v); if (st === 'histogram' || st === 'columns' || st === 'area' && 0) { x.fillStyle = c || pc; x.fillRect(X - Math.max(1, this.w * .6) / 2, Math.min(y, z), Math.max(1, this.w * .6), Math.max(1, Math.abs(z - y))); continue; } if (st === 'circles' || st === 'cross') { x.fillStyle = c || pc; x.fillRect(X - 1.5, y - 1.5, 3, 3); continue; } if (c !== pc) { x.stroke(); x.beginPath(); x.strokeStyle = c || '#0000'; pc = c; if (pen) x.moveTo(pen[0], pen[1]); } if (!pen) x.moveTo(X, y); else { if (st.startsWith('stepline')) x.lineTo(X, pen[1]); x.lineTo(X, y); } pen = [X, y]; } x.stroke(); } }
  sub(s, a, b, top, h) { const x = this.x, f = s.res.from; let mn = Infinity, mx = -Infinity; for (const p of s.res.plots) if (!p.hide) for (let i = Math.max(a, f); i <= b; i++) { const v = p.data[i - f]; if (v < mn) mn = v; if (v > mx) mx = v; } for (const q of s.res.hlines) { mn = Math.min(mn, q.price); mx = Math.max(mx, q.price); } if (!(mx > mn)) { mx = 1; mn = 0; } s._s = [mn, mx]; const Y = v => top + 10 + (mx - v) / (mx - mn) * (h - 18); x.save(); x.beginPath(); x.rect(0, top, this.pw, h); x.clip(); x.fillStyle = K.bg; x.fillRect(0, top, this.pw, h); x.strokeStyle = K.line; x.beginPath(); x.moveTo(0, top + .5); x.lineTo(this.pw, top + .5); x.stroke(); for (const q of s.res.hlines) { x.strokeStyle = q.color; x.setLineDash([3, 4]); x.beginPath(); x.moveTo(0, Y(q.price)); x.lineTo(this.pw, Y(q.price)); x.stroke(); x.setLineDash([]); } this.plots(s, a, b, Y); x.fillStyle = K.mute; x.textAlign = 'left'; x.fillText(s.name, 8, top + 12); x.restore(); }
  marks(a, b) { const x = this.x; x.textAlign = 'center'; for (const s of this.scripts) if (s.res && !s.hide) for (const m of s.res.marks) { const i = m.i + s.res.from; if (i < a || i > b) continue; const X = this.xOf(i), up = m.loc === 'belowbar', y = m.y !== undefined ? this.y(m.y) : m.loc === 'top' ? 14 : m.loc === 'bottom' ? this.sc.h - 14 : up ? this.y(this.d.l[i]) + 10 : this.y(this.d.h[i]) - 10; x.fillStyle = m.color; const u = /up/.test(m.shape), dn = /down/.test(m.shape); x.beginPath(); if (u || dn) { const q = u ? 1 : -1; x.moveTo(X, y - 5 * q); x.lineTo(X + 5, y + 4 * q); x.lineTo(X - 5, y + 4 * q); } else x.arc(X, y, 3, 0, 7); x.fill(); if (m.text && this.w > 3) x.fillText(m.text.split('\n')[0].slice(0, 18), X, up ? y + 14 : y - 13); } }
  trades(a, b) { const x = this.x; for (const s of this.scripts) if (s.res && !s.hide && s.res.bt) { const f = s.res.from; for (const t of s.res.bt.trades) { const i = t.i + f, j = t.xi + f; if (j < a || i > b || i >= this.n) continue; const X = this.xOf(i), Z = this.xOf(j), y = this.y(t.entry), z = this.y(t.exit), c = t.dir > 0 ? K.up : K.dn; if (j < this.n) { x.strokeStyle = t.pnl > 0 ? K.up : K.dn; x.setLineDash([3, 3]); x.beginPath(); x.moveTo(X, y); x.lineTo(Z, z); x.stroke(); x.setLineDash([]); x.fillStyle = t.pnl > 0 ? K.up : K.dn; x.fillRect(Z - 2.5, z - 2.5, 5, 5); } x.fillStyle = c; const q = t.dir; x.beginPath(); x.moveTo(X, y); x.lineTo(X - 5, y + 9 * q); x.lineTo(X + 5, y + 9 * q); x.fill(); } } }
  objects(a, b, top) { const x = this.x; for (const s of this.scripts) if (s.res && !s.hide && s.res.meta.overlay) { const f = s.res.from, bx = (v, loc) => loc === 'xloc.bar_time' ? this.xOf(this.idx(v / 1000)) : this.xOf(v + f); for (const o of s.res.objs) { if (this.end != null && o.bar + f >= this.n) continue; if (o.kind === 'box' && !top) { const l = bx(o.left, o.xloc), r = /right|both/.test(o.extend || '') ? this.pw : bx(o.right, o.xloc), t = this.y(o.top), q = this.y(o.bottom); if (HQ.isNa(o.top) || Math.max(l,r)<0 || Math.min(l,r)>this.pw || Math.max(t,q)<-20 || Math.min(t,q)>this.sc.h+20) continue; if (!HQ.isNa(o.bgcolor)) { x.fillStyle = o.bgcolor || '#2962ff33'; x.fillRect(l, t, r - l, q - t); } if (!HQ.isNa(o.border_color) && o.border_width !== 0) { x.strokeStyle = o.border_color || '#2962ff'; x.lineWidth = 1; x.strokeRect(l, t, r - l, q - t); } if (o.text) { x.fillStyle = o.text_color || K.ink; x.textAlign = 'right'; x.fillText(String(o.text).split('\n')[0], Math.min(r, this.pw) - 5, (t + q) / 2); } } if (o.kind === 'line' && top) { let X = bx(o.x1, o.xloc), Z = bx(o.x2, o.xloc), y = this.y(o.y1), z = this.y(o.y2); const e = o.extend || ''; if (Z !== X) { const m = (z - y) / (Z - X); if (/right|both/.test(e)) { z += m * (this.pw - Z); Z = this.pw; } if (/left|both/.test(e)) { y -= m * X; X = 0; } } if (HQ.isNa(o.color) || Math.max(X,Z)<-4 || Math.min(X,Z)>this.pw+4 || Math.max(y,z)<-4 || Math.min(y,z)>this.sc.h+4) continue; x.strokeStyle = o.color || '#2962ff'; x.lineWidth = o.width || 1; x.setLineDash(/dash/.test(o.style || '') ? [6, 4] : /dot/.test(o.style || '') ? [2, 3] : []); x.beginPath(); x.moveTo(X, y); x.lineTo(Z, z); x.stroke(); x.setLineDash([]); } if (o.kind === 'label' && top && o.text) { const level = s.res.meta.title === 'Hazway SDP Plus' && /^[SR] .*\/5/.test(o.text); const X = level ? this.pw : bx(o.x, o.xloc); if (X < -80 || X > this.pw + 80) continue; const i = Math.min(this.n - 1, Math.max(0, this.iOf(X))), y = o.yloc === 'yloc.abovebar' ? this.y(this.d.h[i]) - 14 : o.yloc === 'yloc.belowbar' ? this.y(this.d.l[i]) + 14 : this.y(o.y); const L = String(o.text).split('\n').slice(0, 4); const w = Math.max(...L.map(q => x.measureText(q).width)) + 10, h = L.length * 14 + 4, no = /none/.test(o.style || '') || HQ.isNa(o.color), left = /label_left/.test(o.style || ''), ly = /label_up/.test(o.style || '') ? y + 4 : left || no ? y - h / 2 : y - h - 4, lx = Math.max(2,Math.min(this.pw-Math.min(w,this.pw-4)-2,left ? X + 4 : X - w / 2)); if (level && this.labelRects?.some(r => r.r >= lx && ly < r.b + 1 && ly+h > r.t - 1)) continue; if (!no) { x.fillStyle = o.color || '#2962ff'; x.fillRect(lx, ly, Math.min(w,this.pw-4), h); } x.fillStyle = o.textcolor || (no ? K.ink : '#fff'); x.textAlign = 'left'; L.forEach((q, k) => x.fillText(q, lx + 5, ly + 9 + k * 14, Math.max(1,this.pw-lx-8))); if (this.labelRects && lx+w>=0 && ly+h>=0 && ly<this.sc.h) this.labelRects.push({l:lx,r:Math.min(this.pw,lx+w),t:ly,b:ly+h}); } } } }
  shapes(top) { const x = this.x; for (const s of this.draws) { if(s.paperBox)continue; const zone = s.kind === 'zone'; if (zone === top) continue; if (this.end != null && s.t1 && this.idx(s.t1) >= this.n) continue; const X = this.xOf(this.idx(s.t1 ?? this.d.t[0])), Z = s.t2 ? this.xOf(this.idx(s.t2)) : this.pw, c = s.color || (s.by === 'ai' ? K.ai : K.me), y = this.y(s.p1), z = s.p2 != null ? this.y(s.p2) : y; x.strokeStyle = x.fillStyle = c; x.lineWidth = this.sel === s ? 2.5 : 1.4; if (zone) { x.globalAlpha = .17; x.fillRect(X, Math.min(y, z), Z - X, Math.abs(z - y)); x.globalAlpha = 1; if (this.sel === s) x.strokeRect(X, Math.min(y, z), Z - X, Math.abs(z - y)); } else if (s.kind === 'text') { } else { x.setLineDash(s.dash ? [5, 4] : []); x.beginPath(); x.moveTo(s.kind === 'level' ? Math.max(0, X) : X, y); x.lineTo(Z, s.kind === 'level' ? y : z); x.stroke(); x.setLineDash([]); if (s.kind === 'fib') for (const r of [.236, .382, .5, .618, .786]) { const f = this.y(s.p2 + (s.p1-s.p2)*r); x.globalAlpha = .6; x.beginPath(); x.moveTo(X, f); x.lineTo(this.pw, f); x.stroke(); x.globalAlpha = 1; x.textAlign = 'left'; x.fillText(String(r), Math.max(4, X), f - 7); } } if (s.text) { x.fillStyle = c; x.textAlign = 'left'; const w = x.measureText(s.text).width; const tx = Math.max(6, Math.min(this.pw - w - 6, s.quick && s.color === '#ff8289' ? 8 : zone ? Math.max(X, 0) + 6 : s.kind === 'text' ? X : Z - w - 6)); const ty = zone ? Math.min(y, z) + 10 : y - 8; if (this.sel === s || !this.tags.some(q => Math.abs(q[2] - ty) < 13 && tx < q[1] + 6 && tx + w > q[0] - 6)) { this.tags.push([tx, tx + w, ty]); x.fillText(s.text, tx, ty); } } } }
  /* what an open bot trade is worth right now, in R, from the last price on this chart */
  liveR(t) { return Number.isFinite(t.live_r)?t.live_r:null; }
  placeCallLabel(width, preferredX, preferredY, direction=1) {
    const h=14, left=width/2+2, right=this.pw-width/2-2;
    const top=Math.max(9,this.labelTop||9), bottom=this.sc.h-9;
    if(right<left||bottom<top)return null;
    const x=Math.max(left,Math.min(right,preferredX));
    const y=Math.max(top,Math.min(bottom,preferredY)), rects=this.labelRects ||= [];
    const scan=[...new Set([y,...Array.from({length:8},(_,i)=>[y+direction*(i+1)*16,y-direction*(i+1)*16]).flat().map(v=>Math.max(top,Math.min(bottom,v)))])];
    // Exhaust nearby vertical slots before nudging sideways. Never send a label across the chart.
    const xs=[...new Set([x,...[-32,32,-64,64].map(v=>Math.max(left,Math.min(right,x+v)))])];
    for(const X of xs) for(const Y of scan) {
      const r={l:X-width/2,r:X+width/2,t:Y-h/2,b:Y+h/2};
      if(rects.some(q=>r.r+2>q.l&&r.l-2<q.r&&r.b+2>q.t&&r.t-2<q.b))continue;
      if((this.tags||[]).some(q=>Math.abs(q[2]-Y)<14&&r.r+2>q[0]&&r.l-2<q[1]))continue;
      rects.push(r);return {x:X,y:Y};
    }
    return null;
  }
  scannerZoneMarks(a,b) {
    if(this.playbook)return; // Scalp/Swing mode draws the few zones that matter itself
    // Exact current scanner snapshot; never paint today's zones in bar replay.
    if(this.end!=null||b!==this.n-1||!this.scannerZones?.length)return;
    const x=this.x,d=this.d,seen=new Set(),colours={orange:'#ffab50',blue:'#698dfd',purple:'#a88aff'},zc=z=>z.side>0?'#3db88e':'#e2706a';
    x.save();x.font='bold 10px HV,sans-serif';x.textAlign='center';x.textBaseline='middle';
    for(const z of this.scannerZones){
      const key=z.color+':'+z.top+':'+z.bottom;if(seen.has(key))continue;seen.add(key);
      if(z.born>d.t[b]+this.tf*60)continue;
      const left=Math.max(0,this.xOf(Math.max(a,Math.min(b,this.idx(z.born))))), y1=this.y(z.top),y2=this.y(z.bottom);
      if(Math.min(y1,y2)>this.sc.top+this.sc.h||Math.max(y1,y2)<0)continue;
      x.strokeStyle=x.fillStyle=zc(z);
      const top=Math.min(y1,y2), h=Math.max(2,Math.abs(y2-y1));
      x.globalAlpha=z.color==='purple'?.2:z.color==='blue'?.13:.09;x.fillRect(left,top,this.pw-left,h);x.globalAlpha=z.color==='purple'?.9:.6;x.setLineDash(z.color==='orange'?[2,3]:z.color==='blue'?[5,3]:[]);x.strokeRect(left,top,Math.max(1,this.pw-left),h);x.setLineDash([]);
      x.globalAlpha=1;
      const compact=this.pw<340, px=((z.top+z.bottom)/2).toFixed(this.dg), what=z.color==='purple'?(compact?'WEEKLY':'WEEKLY VOLUME'):(z.color==='orange'?'M5 ':'M15 ')+(z.side>0?(compact?'D':'DEMAND'):(compact?'S':'SUPPLY')),
        shared=this.sharedPOI&&z.color===this.sharedPOI.color&&z.born===this.sharedPOI.born&&z.top===this.sharedPOI.top&&z.bottom===this.sharedPOI.bottom&&z.side===(this.sharedPOI.side==='demand'?1:-1),
        label=(this.scannerZoneStale?'LAST SCAN ':shared?'POI ':'')+what+' '+px;
      const w=x.measureText(label).width+8, pos=this.placeCallLabel(w,this.pw-w/2-3,top-9,-1);
      if(pos) {
        if(Math.abs(pos.y-top)>14) { x.globalAlpha=.65;x.beginPath();x.moveTo(this.pw-4,top);x.lineTo(Math.max(pos.x-w/2,Math.min(pos.x+w/2,this.pw-4)),pos.y);x.stroke();x.globalAlpha=1; }
        x.save();x.globalAlpha=.92;x.fillStyle=K.bg;x.fillRect(pos.x-w/2,pos.y-7,w,14);x.restore();x.fillStyle=zc(z);x.fillText(label,pos.x,pos.y);
      }
    }
    x.restore();
  }
  callMarks(a,b) {
    const d=this.d, x=this.x, kinds={paper:'PAPER',signal:'SIGNAL',research:'RESEARCH',skipped:'SKIP',research_replay:'REPLAY',zone_watch:'WATCH',zone_entry:'LIVE TEST'};
    const span=this.tf*60, groups=new Map(), min=d.t[a], max=d.t[b]+span;
    for(const m of this.callMarkers||[]) {
      const at=m.plot_at??m.opened;
      if(at<min||at>=max) continue;
      const i=Math.min(b,this.idx(at));
      if(i<a||i>=this.n||at<d.t[i]||at>=d.t[i]+span) continue;
      const key=i+':'+m.kind+':'+m.side+':'+(m.watch_id||m.zone_color||'')+':'+(m.confirmation_at||'');
      if(groups.has(key)) { groups.get(key).count+=(m.count||1); continue; }
      groups.set(key,{...m,i,count:m.count||1});
    }
    x.save(); x.font='bold 10px HV,sans-serif'; x.textBaseline='middle'; x.textAlign='center';
    const occupied=new Map();
    // Simple view: every WATCH and LIVE TEST touch keeps its small triangle, but only the latest few get a text label, so a busy day is not a wall of boxes.
    const compact=!!window.HzSimple?.on(), isZone=m=>m.kind==='zone_watch'||m.kind==='zone_entry';
    const playOn=!!this.playbook;
    const labelled=new Set(playOn?[]:[...groups.values()].filter(isZone).sort((p,q)=>q.i-p.i).slice(0,3));
    for(const m of [...groups.values()].sort((a,b)=>(a.kind==='paper'?0:a.kind==='signal'?1:2)-(b.kind==='paper'?0:b.kind==='signal'?1:2))) {
      const X=this.xOf(m.i), rawY=this.y(m.plot_price??m.entry), Y=Math.max(3,Math.min(this.sc.top+this.sc.h-3,rawY)), offScale=Y!==rawY;
      if(offScale&&(m.kind==='zone_watch'||m.kind==='zone_entry'))continue; // price is outside this viewport, not a chart-edge reaction
      const buy=m.side==='BUY', zoneColours={orange:'#d6b35a',blue:'#6f94d8',purple:'#a68cf0'}, clr=m.zone_color?zoneColours[m.zone_color]||K.ai:m.kind==='paper'?(buy?K.up:K.dn):m.kind==='signal'?K.me:m.kind==='skipped'?K.gold:K.ai;
      const key=m.i+':'+m.side, n=occupied.get(key)||0; occupied.set(key,n+1);
      const label=kinds[m.kind]+' '+m.side+(m.count>1?' ×'+m.count:'')+(offScale?' ↕':'');
      const quiet=compact&&isZone(m)&&!labelled.has(m), w=x.measureText(label).width+8, pos=!quiet&&this.w>=3?this.placeCallLabel(w,X,Y+(buy?1:-1)*(14+n*14),buy?1:-1):null;
      x.strokeStyle=clr; x.fillStyle=clr; x.beginPath(); x.moveTo(X,Y); x.lineTo(X-4,Y+(buy?6:-6)); x.lineTo(X+4,Y+(buy?6:-6)); x.closePath(); if(m.kind==='paper') x.fill();else x.stroke();
      if(m.zone_color&&m.zone!=null&&m.zone_far!=null){let zy=this.y(m.zone),fy=this.y(m.zone_far);x.save();x.globalAlpha=.24;x.fillRect(Math.max(0,X-8),Math.min(zy,fy),16,Math.max(2,Math.abs(zy-fy)));x.restore();}
      if(pos) { const {x:lx,y:ly}=pos; x.beginPath();x.moveTo(X,Y);x.lineTo(Math.max(lx-w/2,Math.min(lx+w/2,X)),ly+(Y<ly?-7:7));x.stroke();x.fillStyle=K.bg;x.fillRect(lx-w/2,ly-7,w,14);x.strokeRect(lx-w/2,ly-7,w,14);x.fillStyle=clr;x.fillText(label,lx,ly); }
    }
    x.restore();
  }
  // Open positions are current observations, independent of historical labels.
  // Use actual stored targets and stops; never substitute floating profit for TP.
  positionLevels(t) {
    const sl=t.kind==='mt5'?t.sl:(t.trail_stop??t.sl), partial=t.exit_plan?.partial;
    const levels=[{price:t.entry,label:(t.kind==='mt5'?t.source:'PAPER')+' '+t.side,colour:t.side==='BUY'?K.up:K.dn,kind:'entry'}];
    // A stop that has followed price is shown as TRAIL SL, with where it started, so you can see it moving.
    const trailing=t.kind!=='mt5'&&Number.isFinite(t.sl)&&Number.isFinite(t.trail_stop)&&Math.abs(t.trail_stop-t.sl)>1e-9;
    if(Number.isFinite(sl)&&sl>0)levels.push({price:sl,label:trailing?'TRAIL SL':'SL',colour:K.dn,kind:'sl'});
    if(trailing&&t.sl>0)levels.push({price:t.sl,label:'START SL',colour:K.dn,kind:'start',faint:true});
    if(t.exit_plan?.mode==='partials'&&Array.isArray(partial?.targets)){
      partial.targets.forEach((q,i)=>{if(!q.filled&&Number.isFinite(q.price)&&q.price>0)levels.push({price:q.price,label:'TP'+(i+1)+' · '+Math.round(q.fraction*100)+'%',colour:K.up,kind:'tp'});});
    }else if(Number.isFinite(t.tp1)&&t.tp1>0)levels.push({price:t.tp1,label:'TP',colour:K.up,kind:'tp'});
    return levels.filter(q=>Number.isFinite(q.price)&&q.price>0);
  }
  openPositionMarks(t,a,b) {
    if(this.end!=null||b!==this.n-1||!Number.isFinite(t.entry)||t.entry<=0)return;
    // If the true entry preceded loaded history, extend from the left edge
    // without pretending a new entry happened on a later candle.
    const known=Number.isFinite(t.opened)&&t.opened>=this.d.t[0]&&t.opened<=this.d.t[b]+this.tf*60;
    const left=known?Math.max(0,Math.min(this.pw-5,this.xOf(this.idx(t.opened)))):0;
    const right=this.pw-3, x=this.x, levels=this.positionLevels(t), ye=this.y(t.entry);
    const clamp=v=>Math.max(0,Math.min(this.sc.h,v));
    const fill=(q,col)=>{if(!q||!Number.isFinite(q.price))return;const y=this.y(q.price);x.fillStyle=col;x.fillRect(left,Math.min(clamp(ye),clamp(y)),Math.max(0,right-left),Math.abs(clamp(ye)-clamp(y)));};
    x.save();x.font='bold 10px HV,sans-serif';x.textBaseline='middle';x.textAlign='center';
    const stop=levels.find(q=>q.kind==='sl'), targets=levels.filter(q=>q.kind==='tp');
    fill(stop,'rgba(242,54,69,.045)');fill(targets[0],'rgba(8,153,129,.045)');
    const edge={up:[],down:[]};
    for(const q of levels){
      const y=this.y(q.price), off=y<0?' ↑':y>this.sc.h?' ↓':'', py=clamp(y);
      if(off){edge[off.includes('↑')?'up':'down'].push(q);continue;}
      const label=q.label+' '+q.price.toFixed(this.dg), w=x.measureText(label).width+9;
      x.strokeStyle=q.colour;x.fillStyle=q.colour;x.lineWidth=q.kind==='sl'?1.4:1;x.globalAlpha=q.faint?.45:1;
      x.setLineDash(q.kind==='tp'?[5,4]:q.faint?[2,4]:[3,3]);x.beginPath();x.moveTo(left,y);x.lineTo(right,y);x.stroke();x.setLineDash([]);
      const pos=this.placeCallLabel(w,right-w/2-3,py,q.kind==='tp'?-1:1);
      if(pos){x.fillStyle=K.bg;x.fillRect(pos.x-w/2,pos.y-7,w,14);x.strokeStyle=q.colour;x.strokeRect(pos.x-w/2,pos.y-7,w,14);x.fillStyle=q.colour;x.fillText(label,pos.x,pos.y);}
      x.globalAlpha=1;
    }
    // Levels beyond the screen share one pill at that edge, nearest to price first, so TP2 is never read as TP1.
    for(const dir of ['up','down']){
      const list=edge[dir].sort((a,b)=>dir==='up'?a.price-b.price:b.price-a.price);if(!list.length)continue;
      const py=dir==='up'?5:this.sc.h-5, label=(dir==='up'?'↑ ':'↓ ')+list.map(q=>q.label.split(' · ')[0]+' '+q.price.toFixed(this.dg)).join(' · '), w=x.measureText(label).width+9;
      x.strokeStyle=x.fillStyle=list[0].colour;x.lineWidth=1;x.beginPath();x.moveTo(right-8,py+(dir==='up'?5:-5));x.lineTo(right-4,py);x.lineTo(right,py+(dir==='up'?5:-5));x.stroke();
      const pos=this.placeCallLabel(w,right-w/2-3,dir==='up'?py+12:py-12,dir==='up'?1:-1);
      if(pos){x.fillStyle=K.bg;x.fillRect(pos.x-w/2,pos.y-7,w,14);x.strokeStyle=list[0].colour;x.strokeRect(pos.x-w/2,pos.y-7,w,14);x.fillStyle=list[0].colour;x.fillText(label,pos.x,pos.y);}
    }
    if(known&&left>0&&ye>=0&&ye<=this.sc.h){x.fillStyle=levels[0].colour;x.beginPath();x.arc(left,ye,3,0,7);x.fill();}
    x.restore();
  }
  botMarks(a, b) {
    const d=this.d, rows=this.bot||[];
    for(const t of rows.filter(t=>t.status==='OPEN'))this.openPositionMarks(t,a,b);
    const closed=rows.filter(t=>t.status!=='OPEN'&&t.opened>=d.t[0]&&t.closed_at&&Number.isFinite(t.entry)&&Number.isFinite(t.sl));
    if(!closed.length||typeof Draw==='undefined')return;
    const newest=closed.reduce((m,t)=>t.opened>m.opened?t:m),f=v=>v.toFixed(this.dg);
    for(const t of [...closed].reverse()){
      const i=this.idx(t.opened),j=this.idx(t.closed_at);if(j<a||i>b||i>=this.n||(this.end!=null&&j>=this.n))continue;
      const buy=t.side==='BUY',x1=this.xOf(i),x2=Math.max(x1+36,this.xOf(j)),r=t.auto_r,rt=r==null?'':(r>0?'+':'')+(+r).toFixed(2)+'R';
      const risk=Math.abs(t.entry-t.sl)||1, full=t===newest, reach=t.tp1??(t.entry+(buy?1:-1)*Math.max(0,(r||0)*risk));
      Draw.position(this.x,{x1,x2,ye:this.y(t.entry),ys:this.y(t.sl),yt:this.y(reach),w:this.pw,sel:false,pin:true,   // finished paper trades: shaded box and one result label that stays with the trade, no Target/Stop pills sliding about
        top:t.tp1==null?'Closed result':`Target: ${f(t.tp1)}`,bottom:`Stop: ${f(t.sl)}`,
        mid:full?`Closed ${buy?'long':'short'} ${f(t.entry)} ${rt}`:`${buy?'L':'S'} ${rt}`,midFill:r>0?'#089981':r<0?'#f23645':'#434651'});
    }
  }
  teach(a, b) { const x = this.x; this.notes.forEach((n, k) => { const i = this.idx(n.t); if (i < a || i > b || i >= this.n) return; const X = this.xOf(i), y = this.y(this.d.h[i]) - 18; x.fillStyle = K.gold; x.beginPath(); x.arc(X, y, 9, 0, 7); x.fill(); x.fillStyle = '#14212b'; x.textAlign = 'center'; x.fillText(String(k + 1), X, y + .5); }); }
  cross(h, mh, ph, x = this.x) { const i = Math.max(0, Math.min(this.n - 1, this.iOf(h.x))), X = Math.round(this.xOf(i)) + .5; x.strokeStyle = K.cross || '#9fb4c077'; x.lineWidth = 1; x.setLineDash(O.crossStyle === 'solid' ? [] : O.crossStyle === 'dot' ? [1, 3] : [4, 4]); x.beginPath(); x.moveTo(X, 0); x.lineTo(X, ph); if (h.y < mh) { x.moveTo(0, h.y + .5); x.lineTo(this.pw, h.y + .5); } x.stroke(); x.setLineDash([]); if (h.y < mh) this.tag(this.price(h.y), K.line, K.ink, x); const t = fmtT(this.d.t[i], this.tf), w = x.measureText(t).width + 14; x.fillStyle = K.line; x.fillRect(Math.max(0, Math.min(this.pw - w, X - w / 2)), ph + 2, w, 20); x.fillStyle = K.ink; x.textAlign = 'center'; x.fillText(t, Math.max(w / 2, Math.min(this.pw - w / 2, X)), ph + 13); this.on.hover?.(i); }
  hit(px, py) { for (const s of [...this.draws].reverse()) { const X = this.xOf(this.idx(s.t1 ?? this.d.t[0])), Z = s.t2 ? this.xOf(this.idx(s.t2)) : this.pw, y = this.y(s.p1), z = s.p2 != null ? this.y(s.p2) : y; if (px < Math.min(X, Z) - 6 || px > Math.max(X, Z) + (s.kind === 'text' ? 120 : 6)) continue; if (s.kind === 'zone' ? py >= Math.min(y, z) - 3 && py <= Math.max(y, z) + 3 : Math.abs(py - (s.kind === 'line' ? y + (z - y) * (px - X) / (Z - X || 1) : y)) < 8) return s; } return null; }
  zoom(f, x) {
    if (!this.d?.t?.length) return;
    this.positionFocus=null;
    this.syncViewport();
    const i = this.indexAt(x);
    this.w = Math.max(.6, Math.min(this.footprint ? 160 : 40, this.w * f));
    this.off = i - (this.n - 1) + (this.pw - x) / this.w - .5;
    this.lim();
  }
  priceZoom(f, y, start = { pz: this.pz, po: this.po, sc: this.sc }) {
    if (!start.sc?.h) return;
    const z = start.sc, oldSpan = z.max - z.min;
    if (!(oldSpan > 0)) return;
    const pz = Math.max(.1, Math.min(20, start.pz * f)), span = oldSpan * start.pz / pz;
    const k = Math.max(0, Math.min(1, (y-z.top)/z.h)), v = .5 - (O.invert ? 1-k : k);
    this.pz = pz;
    this.po = (start.po * oldSpan + v * (oldSpan-span)) / span;
    this.paint();
  }
  stopHold() { clearTimeout(this.holdTimer); this.holdTimer = null; }
  stopGlide() { if (this.glideRaf) cancelAnimationFrame(this.glideRaf); this.glideRaf = 0; }
  glide(v) {
    if (typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    if (Math.abs(v) < .28) return;
    this.stopGlide(); v = Math.max(-1.25, Math.min(1.25, v));
    let last = performance.now(), elapsed = 0;
    const step = now => {
      this.glideRaf = 0; if (this.pt.size) return;
      const dt = Math.max(0, Math.min(now-last, 32)); last = now; elapsed += dt;
      this.syncViewport(); const prior = this.off;
      this.off -= v * dt / this.w; this.lim(); v *= Math.exp(-dt/155);
      if (elapsed < 580 && Math.abs(v) > .025 && this.off !== prior)
        this.glideRaf = requestAnimationFrame(step);
    };
    this.glideRaf = requestAnimationFrame(step);
  }
  bind() {
    const c = this.cv, at = e => { const r = c.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
    c.style.touchAction = 'none';
    c.addEventListener('wheel', e => {
      if (!this.d?.t?.length) return;
      e.preventDefault(); this.stopGlide(); this.syncViewport();
      const p = at(e), unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? this.H : 1;
      const dx=e.deltaX*unit, dy=e.deltaY*unit;
      const f = Math.exp(-Math.max(-180,Math.min(180,dy)) * .0018);
      if (p.x > this.pw) this.priceZoom(f,p.y);
      else if (e.shiftKey || Math.abs(dx) > Math.abs(dy)) { this.off -= (dx || dy)/this.w; this.lim(); }
      else this.zoom(f,p.x);
    }, { passive: false });
    c.addEventListener('pointerdown', e => {
      if (e.button > 0 || !this.d?.t?.length || (this.pt.size && (this.pt.size >= 2 || this.neu || this.mv || this.rect))) return;
      this.stopGlide(); this.stopHold(); clearTimeout(this.hoverTimer); this.positionFocus=null; this.syncViewport();
      this.on.active?.(); const p = at(e);
      try { c.setPointerCapture(e.pointerId); } catch { }
      this.pt.set(e.pointerId, p);
      this.d0 = { ...p, off: this.off, po: this.po, pz: this.pz, sc: this.sc && { ...this.sc }, moved: false };
      this.inspect = false; this.panMotion = null;
      if (this.pt.size === 2) {
        const [q, r] = [...this.pt.values()];
        this.pinch = { d: Math.max(1, Math.hypot(q.x-r.x,q.y-r.y)), off: this.off, w: this.w, x: (q.x+r.x)/2 };
        this.setHover(null); return;
      }
      if (!this.sc && this.tool) return;
      if (this.tool && p.x < this.pw) {
        const t = this.tOf(this.iOf(p.x)), pr = +this.price(p.y).toFixed(this.dg);
        if (this.tool === 'area') this.rect = { x: p.x, y: p.y, w: 0, h: 0 };
        else { this.neu = { id: 'd' + Date.now(), by: 'me', kind: this.tool, t1: t, p1: pr, ...(this.tool === 'level' || this.tool === 'text' ? {} : { t2: t, p2: pr }) }; this.draws.push(this.neu); }
        this.paint(); return;
      }
      const hit = this.sc && p.x < this.pw && this.hit(p.x, p.y);
      // With a finger, dragging the chart must never carry a level or line with it: a line only moves once it is selected (tap it first), then drag it.
      const grab = hit && (e.pointerType === 'mouse' || this.sel === hit);
      this.sel = hit || null;
      if (grab) this.mv = { s: hit, o: { ...hit }, i: this.iOf(p.x), p: this.price(p.y) };
      this.on.select?.(this.sel);
      if (e.pointerType !== 'mouse' && !grab && p.x < this.pw) {
        this.setHover(null);
        this.panMotion = { x:p.x, at:performance.now(), v:0 };
        // A tap inspects one candle; a deliberate hold then drags the
        // crosshair rather than moving the chart underneath the finger.
        this.holdTimer = setTimeout(() => {
          if (this.pt.size===1 && !this.d0.moved && !this.pinch) {
            this.inspect=true; this.setHover(this.pt.values().next().value);
          }
        }, 300);
      }
      this.paint();
    });
    c.addEventListener('pointermove', e => {
      const p = at(e); if (!this.d?.t?.length) return;
      if (!this.pt.has(e.pointerId)) { if (e.pointerType === 'mouse' && !this.pt.size) this.setHover(p); return; }
      this.syncViewport(); this.pt.set(e.pointerId,p);
      if (this.pinch && this.pt.size === 2) {
        const [q,r] = [...this.pt.values()], start = this.pinch;
        const f = Math.hypot(q.x-r.x,q.y-r.y) / start.d;
        this.w = Math.max(.6, Math.min(40, start.w*f));
        this.off = start.off + (this.pw-(q.x+r.x)/2)/this.w - (this.pw-start.x)/start.w;
        this.lim(); return;
      }
      const z = this.d0; if (!z) return;
      if (Math.abs(p.x-z.x)+Math.abs(p.y-z.y)>4) { z.moved=true; this.stopHold(); }
      if (this.inspect) { this.setHover(p); return; }
      if (this.rect) this.rect={x:Math.min(p.x,z.x),y:Math.min(p.y,z.y),w:Math.abs(p.x-z.x),h:Math.abs(p.y-z.y)};
      else if (this.neu) {
        if (this.neu.p2 != null) { this.neu.t2=this.tOf(this.iOf(p.x)); this.neu.p2=+this.price(p.y).toFixed(this.dg); }
        else this.neu.p1=+this.price(p.y).toFixed(this.dg);
      } else if (this.mv) {
        const m=this.mv, dp=this.price(p.y)-m.p, di=this.iOf(p.x)-m.i, mvT=t=>this.tOf(this.idx(t)+di);
        m.s.p1=+(m.o.p1+dp).toFixed(this.dg);
        if (m.o.p2!=null) m.s.p2=+(m.o.p2+dp).toFixed(this.dg);
        if (m.o.t1) m.s.t1=mvT(m.o.t1); if (m.o.t2) m.s.t2=mvT(m.o.t2);
      } else if (z.x>this.pw) this.priceZoom(Math.exp((z.y-p.y)/160),z.y,z);
      else {
        if (e.pointerType !== 'mouse' && !z.moved) return;
        this.off=z.off-(p.x-z.x)/this.w;
        if ((this.pz!==1 || e.shiftKey) && this.sc?.h) this.po=z.po+(p.y-z.y)/this.sc.h*(O.invert?-1:1);
        if (this.panMotion) {
          const now=performance.now(), dt=now-this.panMotion.at;
          if (dt>0) this.panMotion.v=.6*this.panMotion.v+.4*(p.x-this.panMotion.x)/dt;
          this.panMotion.x=p.x;this.panMotion.at=now;
        }
        this.setHover(null); this.lim(); return;
      }
      if (e.pointerType==='mouse') this.setHover(p);
      this.paint();
    });
    const up = e => {
      if (!this.pt.has(e.pointerId)) return;
      const cancel=e.type==='pointercancel'||e.type==='lostpointercapture', wasPinch=!!this.pinch, p=at(e);
      const motion=this.panMotion, dragging=this.d0?.moved;
      this.stopHold(); this.pt.delete(e.pointerId);
      if (this.pinch && this.pt.size===1) {
        const remaining=this.pt.values().next().value;
        this.d0={...remaining,off:this.off,po:this.po,pz:this.pz,sc:this.sc&&{...this.sc},moved:true};
      }
      if (this.pt.size<2) this.pinch=null;
      if (this.pt.size) { this.paint(); return; }
      if (this.rect) {
        const r=this.rect;this.rect=null;
        if (!cancel && r.w>8) this.on.area?.({t1:this.tOf(this.iOf(r.x)),t2:this.tOf(this.iOf(r.x+r.w)),hi:this.price(r.y),lo:this.price(r.y+r.h)});
        this.tool=null;this.on.tool?.();
      }
      if (this.neu) {
        const n=this.neu; this.neu=null; this.tool=null;
        if (cancel || (n.p2!=null && !dragging)) this.draws=this.draws.filter(x=>x!==n);
        else this.on.drawn?.(n);
        this.on.tool?.();
      }
      if (this.mv) { if (cancel) Object.assign(this.mv.s,this.mv.o); else if (dragging) this.on.drawn?.(this.mv.s); this.mv=null; }
      if (e.pointerType !== 'mouse') {
        if (!cancel && !wasPinch && (!dragging || this.inspect) && p.x<this.pw) this.setHover(p);
        else this.setHover(null);
        clearTimeout(this.hoverTimer);
        if (this.hover) this.hoverTimer=setTimeout(()=>{if(!this.pt.size)this.setHover(null)},1600);
        if (!cancel && !wasPinch && !this.inspect && dragging && motion && performance.now()-motion.at<90) this.glide(motion.v);
      } else if (!cancel) this.setHover(p);
      this.inspect=false;this.panMotion=null;this.paint();
    };
    c.addEventListener('pointerup',up);c.addEventListener('pointercancel',up);c.addEventListener('lostpointercapture',up);
    c.addEventListener('pointerleave',()=>{if(!this.pt.size)this.setHover(null)});
    c.addEventListener('dblclick',()=>{this.stopGlide();this.pz=1;this.po=0;this.off=6;this.paint()});
    c.addEventListener('keydown',e=>{
      const k={ArrowLeft:5,ArrowRight:-5}[e.key];
      if(k){this.stopGlide();this.off-=k;this.lim();e.preventDefault()}
      if(e.key==='+'||e.key==='=')this.zoom(1.15,this.pw/2);
      if(e.key==='-')this.zoom(.87,this.pw/2);
      if((e.key==='Delete'||e.key==='Backspace')&&this.sel)this.on.del?.(this.sel);
    });
  }
  lim() { if (!this.d?.t?.length) return; this.off = Math.min(this.pw / this.w * .8, Math.max(-Math.max(0,this.n-12), this.off)); this.paint(); }
}
const nice = v => { const p = 10 ** Math.floor(Math.log10(v)), m = v / p; return (m < 1.5 ? 1 : m < 3.5 ? 2.5 : m < 7.5 ? 5 : 10) * p; }, sig = v => Math.abs(v) >= 1000 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2);

// The full HazView and embedded price charts instantiate the same renderer.
if(typeof globalThis!=='undefined')globalThis.HazwayChartCore={Chart,K,O,paintCandleGlyph};
