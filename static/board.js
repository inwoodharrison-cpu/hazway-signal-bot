/* Hazway Auto's live board: the panels around the brain. Everything on it comes from /api/scanner/state.
   Between scans it walks through the latest results one market at a time, in the order below, and finishes before the next scan is due. */
window.HazwayBoard = (() => {
const T = { bg: '#09090A', card: '#101012', ink: '#F6F5F2', mute: '#BDBCB8', soft: '#1E1E21', lip: '#232326', brand: '#F2C462', up: '#27E58D', dn: '#FF4D6A', warn: '#FFB020', idle: '#4A4950' }, FONT = 'Geist, system-ui, sans-serif';
const COL = ['#FAAA1A', '#2F74F2', '#9246DA', '#12B5A2', '#F2591C', '#E22A7B', '#86C522'];
const GROUP = { 'FX MAJORS': ['Major FX', 0], METALS: ['Metals', 1], INDICES: ['Indices', 2], 'FX CROSSES': ['Cross FX', 3], CRYPTO: ['Crypto', 4], ENERGY: ['Energy', 5], 'BONDS & SOFTS': ['Softs', 6] };
const LAY = {
  ph: { w: 370, h: 1066, cx: 181, cy: 280, ac: 5, box: { belt: [0, 0, 370, 58], state: [0, 66, 370, 34], stage: [0, 108, 370, 320], checks: [0, 436, 128, 112], chart: [136, 436, 234, 112], dial: [0, 556, 118, 134], groups: [126, 556, 118, 134], why: [252, 556, 118, 134], limits: [0, 698, 370, 50], agents: [0, 756, 370, 150], list: [0, 914, 370, 48], log: [0, 970, 370, 96] } },
  pc: { w: 1416, h: 844, cx: 702, cy: 392, ac: 9, p: 1.35, ask: [312, 790, 792, 54], box: { belt: [0, 0, 1416, 88, 1.5], checks: [0, 100, 300, 254, 1.9], dial: [0, 366, 144, 200, 1.45], groups: [156, 366, 144, 200, 1.45], limits: [0, 578, 300, 266, 1.75], state: [312, 100, 792, 40, 1.2], stage: [312, 150, 792, 476, 1.4], agents: [312, 634, 792, 84, 1], list: [312, 726, 792, 56, 1.2], chart: [1116, 100, 300, 254, 1.25], why: [1116, 366, 300, 232, 1.6], log: [1116, 610, 300, 234, 1.2] } } };
const TITLE = { checks: 'Checks', dial: 'Score', groups: 'Groups', limits: 'Limits', why: 'Ruled out' };
const CHECK = ['Score', 'Spread', 'Best in group', 'Market open', 'Entry'], OUT = ['Low score', 'Wide spread', 'Beaten', 'Closed', 'No entry'];
const AG = ['listener', 'analyst', 'head', 'risk', 'manager', 'archive', 'notifier', 'health', 'doctor', 'news', 'macro', 'regime', 'structure', 'liquidity', 'smc', 'atlas', 'etf', 'tide', 'crowd', 'copy', 'dappa', 'researcher', 'optimizer', 'vault', 'coach'];
const AN = { listener: 'Scanner', analyst: 'Scorer', head: 'Head', risk: 'Risk', manager: 'Manager', archive: 'Tracker', notifier: 'Telegram', health: 'Health', doctor: 'Doctor', news: 'News', macro: 'Dollar', regime: 'Regime', structure: 'Structure', liquidity: 'Liquidity', smc: 'SMC', atlas: 'Levels', etf: 'ETF flows', tide: 'Funds', crowd: 'Crowd', copy: 'Copy', dappa: 'Dappzway', researcher: 'Backtest', optimizer: 'Optimizer', vault: 'Validator', coach: 'Weekly' };
// one colour for each agent, spread round the wheel so neighbours never match
const NEON = ['#00f6ff', '#ff14d6', '#39ff14', '#fff200', '#ff7a00', '#8a2bff', '#00ffa3', '#1f7bff', '#ff2e88', '#b4ff00', '#d500ff', '#00c2ff', '#ffc400'], AC = AG.map((_, i) => NEON[i % NEON.length]);
const clamp = (x, a, b) => Math.min(b, Math.max(a, x)), eo = (x) => 1 - Math.pow(1 - clamp(x, 0, 1), 3), back = (x) => { x = clamp(x, 0, 1); return 1 + 2.4 * Math.pow(x - 1, 3) + 1.4 * Math.pow(x - 1, 2); };
const ease2 = (u) => { u = clamp(u, 0, 1); return u * u * (3 - 2 * u); };
const cap = (s) => { s = String(s || ''); return s.charAt(0).toUpperCase() + s.slice(1); }, short = (s, n) => s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s, one = (v) => Math.max(v, 100 - v);
const cash = (v, c, d) => { try { return new Intl.NumberFormat('en-GB', { style: 'currency', currency: c || 'GBP', maximumFractionDigits: d, minimumFractionDigits: d }).format(v); } catch { return Number(v).toFixed(d) + ' ' + c; } };
const signed = (v, c) => (v >= 0 ? '+' : '\u2212') + cash(Math.abs(v), c, 2);
// which of the five checks stopped it. 5 means it cleared them all
const stopAt = (v) => !v ? 3 : v.pass ? 5 : /trails|same bet/.test(v.why) ? 2 : /spread/.test(v.why) ? 1 : v.gate === 1 ? 0 : /closed|outside|not live|delayed|no price|not enough price/.test(v.why) ? 3 : 4;

class Board {
  constructor(host, on) {
    this.on = on; this.host = host; this.calm = matchMedia('(prefers-reduced-motion: reduce)'); this.t = 0; this.pop = []; this.logs = []; this.list = []; this.tx = {}; this.cnt = [0, 0, 0, 0, 0]; this.ag = {}; this.bad = []; this.off = null; this.nd = 50; this.seen = null; this.shown = false; this.pk = []; this.ck = 0;
    host.innerHTML = '<div class="bdIn"><div class="bdCards"></div><canvas role="img" aria-label="Hazway Auto working through the latest scan"></canvas><canvas aria-hidden="true"></canvas><div class="bdTx" aria-hidden="true"></div><div class="bdTap"></div><div class="bdAsk"></div></div>';
    const q = (s) => host.querySelector(s); this.root = q('.bdIn'); this.cards = q('.bdCards'); [this.ea, this.eb] = host.querySelectorAll('canvas'); this.ed = q('.bdTx'); this.ec = q('.bdTap'); this.ask = q('.bdAsk');
    const e = this.ec; let d = null, mv = 0; const at = (p) => { const r = e.getBoundingClientRect(); return [(p.clientX - r.left) / r.width * this.L.w, (p.clientY - r.top) / r.height * this.L.h]; };
    e.addEventListener('pointerdown', (p) => { d = at(p); mv = 0; });
    e.addEventListener('pointermove', (p) => { if (!d) return; const c = at(p), dx = c[0] - d[0]; mv += Math.abs(dx) + Math.abs(c[1] - d[1]); d = c; if (this.w) this.w.turn(dx * .012); });
    e.addEventListener('pointerup', () => { if (d && mv < 7) this.tap(d[0], d[1]); d = null; }); e.addEventListener('pointercancel', () => { d = null; });
    if (window.ResizeObserver) new ResizeObserver(() => this.fit()).observe(host); addEventListener('resize', () => this.fit());
    if (window.IntersectionObserver) new IntersectionObserver((r) => { this.hid = !r[r.length - 1].isIntersecting; }).observe(host);
    setInterval(() => { if (this.shown && !document.hidden && !this.hid) this.fit(); }, 1200);
    let last = performance.now(); const loop = (n) => { requestAnimationFrame(loop); const dt = clamp((n - last) / 1000, 0, .05), real = clamp((n - last) / 1000, 0, 90); last = n; if (!this.shown || document.hidden || this.hid || !this.D || !this.L) return; this.clk += this.calm.matches ? real : real - dt; this.lag = Math.min(.5, real) - dt;
      if (this.calm.matches) { this.ct = (this.ct ?? 0) + real;
        if (this.ct >= 1) { this.ct %= 1; for (let i = 0; i < 20; i++) this.step(.05, i < 19, 1); }
        return;
      }
      this.ct = 0;
      this.step(dt); };
    requestAnimationFrame(loop);
  }
  // ── a new scan arrived ──
  data(D) {
    const fresh = !this.D || D.ts !== this.D.ts || !!D.gold_mode !== !!this.D.gold_mode; this.D = D; this.money(); this.crew(); if (fresh) this.setups(); if (!fresh) { this.trades(); return; }
    const G = D.groups.map((g) => ({ n: (GROUP[g.name] || [cap(g.name.toLowerCase())])[0], s: g.score, gi: (GROUP[g.name] || [0, 6])[1] })), old = this.MK ? this.MK.map((m) => m.s).join() : '';
    const V = {}; D.verdicts.forEach((v) => { if (v.origin === 'scanner' && !V[v.s]) V[v.s] = v; }); const S = {}; [...D.longs, ...D.shorts].forEach((c) => { S[c.s] = c; });
    this.GR = G; this.MK = D.markets.slice(0, 199).map((m) => ({ s: m.s, v: m.raw, gi: (GROUP[m.g] || [0, 6])[1], path: m.path && m.path.length > 1 ? m.path : [0, 0], c: S[m.s] || null, fl: stopAt(V[m.s]), why: V[m.s] ? cap(V[m.s].why) : 'No result' })).sort((a, b) => a.gi - b.gi || (a.s < b.s ? -1 : 1));
    const n = this.MK.length, sl = this.MK.filter((m) => m.c).length, ps = Math.max(.12, Math.min(.5, ((D.every || 60) - 5 - sl * 1.1) / Math.max(1, n - sl))); this.ORD = []; { let step = 47; const gcd = (a, b) => b ? gcd(b, a % b) : a; while (n > 1 && gcd(step, n) > 1) step++; for (let i = 0, k = 0; i < n; i++) { k = (k + step) % n; this.ORD.push(k); } }
    this.DUR = this.ORD.map((i) => this.MK[i].c ? 1.1 : ps); this.AT = []; this.DUR.reduce((a, d) => { this.AT.push(a); return a + d; }, 0); this.ps = ps; this.SL = sl;
    const age = Date.now() / 1000 - D.ts, first = this.n == null; this.n = -1; this.cnt = [0, 0, 0, 0, 0]; this.list = []; this.off = null; this.look = null; this.done = new Uint8Array(200); this.m = this.ORD[0]; this.ft = 9; this.stamp = 1; this.bar = Array(7).fill(0);
    this.clk = first && age > 3 && age < (D.every || 60) ? age : -.6; if (this.w && old && old === this.MK.map((m) => m.s).join()) this.w.set(this.MK); else this.make();
    while (this.n < n - 1 && this.clk > this.AT[this.n + 1] + this.DUR[this.n + 1]) this.count(++this.n);
    if (this.e) { const i = this.MK.findIndex((m) => m.s === this.e.x.sym); if (i >= 0) this.begin(i, 9); }
    if (!this.L) this.fit(true); this.trades();
  }
  count(k, live) { const m = this.MK[this.ORD[k]]; if (m.fl < 5) this.cnt[m.fl]++; if (m.c) this.list.unshift({ s: m.c, t: 9 }); this.done[this.ORD[k]] = m.c ? 2 : 1; if (live && this.w) this.w.count(this.ORD[k]); }
  // the account: MT5 when it is connected and you are signed in, otherwise the paper one
  money() {
    const D = this.D, m = D.private && D.mt5 && D.mt5.live ? D.mt5 : null, R = D.rules;
    if (m) { const base = m.day_start || m.balance, day = m.equity - base, mine = m.positions.filter((p) => p.magic === 20270202), ids = new Set(mine.map((p) => p.comment || p.ticket)); this.ac = { c: m.currency, bal: m.equity, day, stop: base * R.daily_stop_pct / 100, per: m.equity * R.risk_pct / 100, open: ids.size, tag: m.demo ? 'MT5 demo' : 'MT5 real', max: R.max_open }; }
    else { const P = D.paper, day = (D.today_r || 0) * P.per_r; this.ac = { c: 'GBP', bal: P.equity, day, stop: P.start * R.daily_stop_pct / 100, per: P.per_r, open: D.paper_open.length, tag: 'paper', max: null }; }
    this.on.money(this.ac);
  }
  // open trades, and the moment one opens or closes
  trades() {
    const D = this.D, m = D.private && D.mt5 && D.mt5.live ? D.mt5 : null, per = this.ac.per || 1, now = {};
    if (m) m.positions.filter((p) => p.magic === 20270202).forEach((p) => { const k = 'm' + p.ticket, rr = Math.abs(p.open - p.sl) > 0 && p.tp ? Math.abs(p.tp - p.open) / Math.abs(p.open - p.sl) : 2, o = this.seen && this.seen[k]; now[k] = { k, sym: p.sym, side: p.side, r: p.profit / per, cash: p.profit, c: m.currency, px: [p.open, p.sl, p.tp], rr: o ? o.rr : clamp(rr, .3, 20), real: 1 }; });
    else D.paper_open.forEach((p) => { const k = 'p' + p.s + p.opened; now[k] = { k, sym: p.s, side: p.side, r: p.r, cash: p.r * per, c: 'GBP', px: p.px, rr: p.rr || 2 }; });
    // what an MT5 trade really made: its last seen profit plus whatever the account moved since, leaving out the other trades
    const book = m ? { eq: m.equity, p: Object.fromEntries(m.positions.map((p) => [p.ticket, p.profit])) } : null, was = this.book, gone = was && book ? Object.keys(was.p).filter((t) => !(t in book.p)) : []; this.book = book;
    const made = gone.length === 1 ? was.p[gone[0]] + book.eq - was.eq - Object.keys(book.p).reduce((s, t) => s + book.p[t] - (was.p[t] || 0), 0) : null;
    const src = m ? 'm' : 'p'; if (this.seen && this.src === src) {
      Object.values(now).forEach((x) => { if (!this.seen[x.k]) this.event('open', x); });
      Object.values(this.seen).forEach((x) => { if (now[x.k]) return; const late = x.real && !(m.closed || []).some((c) => c.pos === x.k.slice(1)); if (late && gone[0] === x.k.slice(1) && made != null) x.made = made; if (late && (x.miss = (x.miss || 0) + 1) < 4) { now[x.k] = { ...x, off: 1 }; return; }   // MT5 sends the reason it closed a moment later
        const q = !x.real && D.paper_closed.find((c) => 'p' + c.s === x.k.slice(0, c.s.length + 1) && c.side === x.side), real = x.real && x.made != null, deal = x.real && (m.closed || []).find((c) => c.pos === x.k.slice(1)), money = q ? q.r * per : deal ? deal.net : real ? x.made : x.cash;
        this.event(money >= 0 ? 'win' : 'loss', { ...x, r: money / per, cash: money, about: x.real && !real && !deal, end: q ? q.status : deal ? deal.end : null }); });
    }
    // an idea that is waiting for your yes
    const id = D.private && D.ideas ? D.ideas.map((i) => i.id) : null; if (id && this.ids) D.ideas.forEach((i) => { if (!this.ids.has(i.id) && !(this.q || []).some((e) => e.x.sym === i.sym)) this.event('call', { sym: i.sym, side: i.side, px: i.px && [i.px.entry, i.px.stop, i.px.target], rr: i.rr }); }); this.ids = id && new Set(id);
    this.seen = now; this.src = src; this.open_ = Object.values(now).filter((x) => !x.off);
  }
  event(k, x) { (this.q = this.q || []).push({ k, x, t: 0, done: 0 }); if (this.q.length > 4) this.q.splice(0, this.q.length - 4); }
  crew() {
    const A = this.D.agents || {}; AG.forEach((k) => { const a = A[k] || { s: 'idle' }, o = this.ag[k]; if (!o) { this.ag[k] = { ...a, hit: -9 }; return; } if (a.at && a.at !== o.at) { if (a.why === 'shut') o.seen = this.t; else (this.runs = this.runs || []).push({ i: AG.indexOf(k), at: a.at, bad: a.s === 'failed', why: a.why }); } Object.assign(o, a); });
    if (this.runs) this.runs.sort((a, b) => String(a.at).localeCompare(String(b.at)));
    this.bad = AG.filter((k) => this.ag[k].s === 'failed');
  }
  // a market that has just shown a setup it didn't have a moment ago
  setups() {
    const now = new Set((this.D.alerts || []).map((a) => a.s + '|' + a.side + '|' + a.tag)), was = this.tags; this.tags = now; if (!was) return;
    (this.D.alerts || []).filter((a) => !was.has(a.s + '|' + a.side + '|' + a.tag)).slice(0, 6).forEach((a) => (this.runs = this.runs || []).push({ sym: a.s, tag: cap(String(a.tag).toLowerCase()) }));
  }
  // real events are played one at a time, so each can be seen: the agent's colour runs down a cable and its name shows
  play(dt) {
    this.wait = (this.wait || 0) - dt; const el = this.tag || (this.tag = Object.assign(this.root.appendChild(document.createElement('div')), { className: 'bdRun' }));
    if (this.wait <= 0 && this.runs && this.runs.length) {
      const e = this.runs.shift(); this.wait = this.runs.length > 8 ? .22 : .45; let name, c;
      if (e.sym) { const i = this.MK.findIndex((m) => m.s === e.sym); c = i >= 0 ? COL[this.MK[i].gi] : T.brand; name = e.sym + ' \u00b7 ' + e.tag; if (this.w && i >= 0) this.w.spot(i); this.log(e.sym, e.tag + ' found', c); }
      else { const k = AG[e.i]; c = e.bad ? T.dn : AC[e.i]; name = AN[k]; this.ag[k].hit = this.t; if (this.w) this.w.work(e.i, c); this.flow('agents', 'stage', c); this.log(name, e.bad ? (e.why === 'telegram' ? 'Telegram connection dropped' : 'Found a problem') : 'Ran', c); }
      el.textContent = name; el.style.setProperty('--c', c); this.tagT = 0;
    }
    this.tagT = (this.tagT == null ? 9 : this.tagT) + dt; const b = this.L.box.stage, z = this.pc ? 6 : 4;
    el.style.opacity = this.tagT < 1.1 && !this.e ? 1 : 0; el.style.left = (this.L.cx + z) + 'px'; el.style.top = (b[1] + 6) + 'px';
  }
  show(on) { this.shown = on; if (on) { this.fit(); if (this.D && !this.w) this.make(); } }
  fit(force) {
    const w = this.host.clientWidth; if (!w || !this.D) return; const pc = innerWidth >= 1000, L = pc ? LAY.pc : LAY.ph, k = pc ? Math.min(w / L.w, Math.max(.74, (innerHeight - (this.host.getBoundingClientRect().top + scrollY) - 12) / L.h)) : Math.min(w >= 700 ? 1.7 : 2, w / L.w), dpr = window.devicePixelRatio || 1, r = this.host.getBoundingClientRect().width / w || 1, q = clamp(dpr * k * r, 1, pc ? 1.65 : 3), ch = force || pc !== this.pc;
    if (!ch && Math.abs(k - this.k) < .002 && Math.abs(q - this.q_) < .02) return; this.pc = pc; this.k = k; this.L = L; this.q_ = q;
    this.root.style.cssText = `width:${L.w}px;height:${L.h}px;transform:scale(${k});left:${(w - L.w * k) / 2}px`; this.host.style.height = L.h * k + 'px'; this.ea.width = Math.round(L.w * q); this.ea.height = Math.round(L.h * q); this.g = this.ea.getContext('2d');
    if (ch) { this.ed.textContent = ''; this.tx = {}; this.pe = []; this.cards.innerHTML = Object.keys(L.box).filter((n) => n !== 'stage').map((n) => { const b = L.box[n], z = b[4] || 1; return `<div style="left:${b[0]}px;top:${b[1]}px;width:${b[2]}px;height:${b[3]}px;padding:${8 * z}px ${10 * z}px;font-size:${13 * z}px">${n === 'limits' && b[3] < 70 ? '' : TITLE[n] || ''}</div>`; }).join('');
      const a = L.ask; this.ask.style.cssText = a ? `left:${a[0]}px;top:${a[1]}px;width:${a[2]}px;height:${a[3]}px` : 'display:none'; this.on.ask(a ? this.ask : null); this.make(); } else if (this.w) this.w.ratio(q);
  }
  make() {
    if (!this.L || !this.MK || !window.HazwayBrain) return; if (this.w) { try { this.w.dispose(); } catch {} this.w = null; const c = this.eb.cloneNode(); delete c.dataset.recovery; this.eb.replaceWith(c); this.eb = c; } const b = this.L.box.stage;
    const canvas = this.eb;
    if (this.pc && !canvas.dataset.recovery) {
      canvas.dataset.recovery = '1';
      canvas.addEventListener('webglcontextlost', event => {
        event.preventDefault();
        if (this.eb === canvas) canvas.classList.add('bdNo');
      });
      canvas.addEventListener('webglcontextrestored', () => {
        if (this.eb === canvas) this.make();
      });
    }
    try { const gold = this.D.gold_mode && this.MK.length === 1;   // gold alone: every fold and cable of the brain is gold
      this.w = window.HazwayBrain.wall(this.eb, gold ? Array.from({ length: 48 }, (_, i) => ({ ...this.MK[0], v: i % 2 ? 40 : 60, gi: i % 7 })) : this.MK, gold ? ['#FFC93C', '#E8A317', '#FFDF7E', '#C8860D', '#F2B134', '#FFE9A8', '#B7791F'] : COL, { x: b[0], y: b[1], w: b[2], h: b[3], dark: true, dpr: this.q_ }); this.eb.classList.remove('bdNo'); } catch { this.w = null; Object.assign(this.eb.style, { left: b[0] + 'px', top: b[1] + 'px', width: b[2] + 'px', height: b[3] + 'px' }); this.eb.classList.add('bdNo'); }
  }
  tap(x, y) { const B = this.L.box, hit = (n) => x > B[n][0] && x < B[n][0] + B[n][2] && y > B[n][1] && y < B[n][1] + B[n][3];
    // the middle of the H is Jarvis; its cables are still the markets
    if (hit('stage')) { const s = B.stage; if (Math.hypot(x - s[0] - s[2] / 2, y - s[1] - s[3] / 2) < s[2] * .17) this.talk(); else if (this.w) { const i = this.w.pick(x - s[0], y - s[1]); if (i >= 0) this.peek(i % this.MK.length); } }
    else if (hit('belt')) { const z = B.belt[4] || 1, k = Math.round(((x - B.belt[0]) / z - B.belt[2] / z / 2 + this.off) / 66); if (k >= 0 && k < this.MK.length) this.peek(this.ORD[k]); }
    else if (hit('list')) { const z = B.list[4] || 1, i = Math.floor(((x - B.list[0]) / z - 72) / 84), q = this.list[i]; if (i >= 0 && q) this.on.card(q.s.s); }
    else if (hit('chart') || hit('checks')) { const c = this.MK[this.m].c; if (c) this.on.card(c.s); }
    else if (hit('limits')) this.on.go('auto'); else if (hit('why')) this.on.go('markets'); else if (hit('agents')) this.on.go('bots'); }
  talk() { if (window.TK && window.TK.tap) window.TK.tap(); }
  // the H is Jarvis's face: a label under it says what Jarvis is doing, and the brain beats while it speaks
  jarvis(dt) {
    let el = this.jv;
    if (!el) { el = this.jv = this.root.appendChild(document.createElement('button')); el.type = 'button'; el.className = 'bdJv'; el.innerHTML = '<i></i><span></span>'; el.onclick = (e) => { e.stopPropagation(); this.talk(); }; el.onpointerup = (e) => e.stopPropagation(); }
    const m = document.documentElement.dataset.jarvis || 'standby', b = this.L.box.stage;
    if (el.dataset.s !== m) { el.dataset.s = m; el.lastChild.textContent = m === 'speak' ? 'Jarvis is speaking' : m === 'listen' ? 'Say "Jarvis"' : m === 'active' ? 'Listening' : 'Tap the H to talk'; if (m !== 'standby' && this.w) this.w.voice(.09); }
    if (m === 'speak' && (this.vt = (this.vt || 0) + dt) > .42) { this.vt = 0; if (this.w) this.w.voice(.055); }
    el.style.left = (this.L.cx + (this.pc ? 6 : 4)) + 'px'; el.style.top = (b[1] + b[3] - (this.pc ? 40 : 34)) + 'px'; el.style.display = this.e ? 'none' : '';
  }
  peek(i) { this.look = { t: 0 }; this.begin(i, 2.6); }
  begin(i, d) { this.m = i; this.ft = 0; this.beat = d; this.stamp = 0; this.ck = 0; const m = this.MK[i]; this.K = m.c ? 1.25 : clamp(this.ps / .7, .25, .62); this.bar[m.gi] = 1; this.flow('belt', 'stage', COL[m.gi]); }
  popup(x, y, s, c, big) { this.pop.push({ x, y, s, c, t: 0, big }); if (this.pop.length > 6) this.pop.shift(); }
  log(n, v, c) { this.logs.unshift({ n, v, c, t: 0 }); if (this.logs.length > 14) this.logs.pop(); }
  P(n) { const b = this.L.box[n], z = b[4] || 1, q = this.q_; this.cp = b; this.cn = n; this.g.setTransform(q * z, 0, 0, q * z, q * b[0], q * b[1]); return [0, 0, b[2] / z, b[3] / z]; }
  step(dt, quiet, still) {
    this.t += dt; const n = this.MK.length, w = this.w; if (this.q && this.q.length && !this.e) { this.e = this.q.shift(); const x = this.e.x, i = this.MK.findIndex((m) => m.s === x.sym); if (i >= 0) this.begin(i, 9); const [a, , c] = this.say(this.e); this.log(x.sym, x.cash == null || this.e.k === 'open' ? a : a + ', ' + (x.about ? 'about ' : '') + signed(x.cash, x.c), c); if (w) w.mood('#5b7bff', 0); if (w && !this.calm.matches) w.moment(this.e.k === 'call' ? 'open' : this.e.k, i); }
    const e = this.e; this.ft += dt; if (!still) this.clk += dt; if (this.look && (this.look.t += dt) > 2.6) this.look = null;
    while (this.clk >= 0 && this.n < n - 1 && this.clk >= this.AT[this.n + 1]) { this.n++; this.count(this.n, 1); if (this.list[0] && this.MK[this.ORD[this.n]].c) this.list[0].t = 0; if (!this.look && !e) this.begin(this.ORD[this.n], this.DUR[this.n]); else if (w) w.pulse(this.ORD[this.n]); }
    if (!this.stamp && this.MK[this.m]) { const K = this.K || 1, tc = [.18, .27, .36, .45, .54].map((x) => x * K), rows = Math.min(5, this.MK[this.m].fl + 1), nck = tc.filter((q, i) => this.ft > q && i < rows).length; if (nck > this.ck) { this.ck = nck; this.flow('stage', 'checks', T.brand); } }
    if (e) { e.t += dt + Math.max(0, still ? 0 : this.lag || 0); if (!e.done && (e.k === 'win' || e.k === 'loss') && e.t > .12) { e.done = 1; if (w) w.mood(e.k === 'win' ? '#12C46B' : '#FF1F4F', 1); } if (e.t > (e.k === 'open' || e.k === 'call' ? 5.5 : 4.6)) { this.e = null; if (w) w.mood('#5b7bff', 0); } }
    const D = this.D, nx = D.news.next, soon = nx && nx.in_min <= 30; this.soon = soon;
    if (w) w.sys({ done: this.done, auto: D.auto && !D.paused ? 1 : 0, news: soon ? 1 : 0, level: e && e.k === 'open' ? clamp(e.x.r >= 0 ? e.x.r / e.x.rr : e.x.r, -1, 1) || .02 : null });
    this.draw(dt); this.sweep(); if (w) w.frame(this.t, dt, quiet); this.over(dt);
  }
  // panel text lives in the page itself, one clipped layer per panel, and is only touched when it changes
  txt(s, x, y, size, wt, c, al) {
    let n = this.cn; const b = this.cp; if (this.sub) { n += '2'; x -= this.sub; } const g = this.g, Q = this.tx[n] || (this.tx[n] = this.panel(b, this.sub || 0)), k = Q.n++, e = Q.e[k] || (Q.e[k] = this.span(Q.d)), z = (size < 13 ? size + (size < 11 ? .9 : 1) : size) + (this.pc && n === 'agents' ? 1.2 : 0), a = Math.round(g.globalAlpha * 100) / 100, sx = al === 'center' ? '-50%' : al === 'right' ? '-100%' : '0', w = size >= 28 ? 500 : wt >= 700 ? 600 : wt >= 600 ? 500 : 450;
    const f = z + '|' + w + '|' + c + '|' + a, tf = 'translate(' + Math.round(x * 4) / 4 + 'px,' + Math.round((y - z * .355) * 4) / 4 + 'px) translateX(' + sx + ')'; s = String(s);
    if (e.f !== f) { e.f = f; e.style.cssText = 'font-size:' + z + 'px;font-weight:' + w + ';color:' + c + ';opacity:' + a + ';letter-spacing:' + (z >= 26 ? '-.035em' : z >= 15 ? '-.012em' : '0') + ';transform:' + tf; e.t = tf; e.h = 0; }
    if (e.t !== tf) { e.t = tf; e.style.transform = tf; } if (e.s !== s) { e.s = s; e.textContent = s; } if (e.h) { e.h = 0; e.style.display = ''; }
  }
  span(d) { const e = document.createElement('span'); d.appendChild(e); return e; }
  panel(b, sub) { const d = document.createElement('div'), z = b[4] || 1; d.style.cssText = `left:${b[0] + sub * z}px;top:${b[1]}px;width:${b[2] / z - sub}px;height:${b[3] / z}px;transform:scale(${z})`; this.ed.appendChild(d); return { d, e: [], n: 0 }; }
  sweep() { Object.values(this.tx).forEach((Q) => { for (let i = Q.n; i < Q.e.length; i++) if (!Q.e[i].h) { Q.e[i].h = 1; Q.e[i].style.display = 'none'; } Q.n = 0; }); }
  rr(x, y, w, h, r, c) { const g = this.g; g.fillStyle = c; g.beginPath(); g.roundRect(x, y, w, h, r); g.fill(); }
  mark(X, Y, r, ok, p) { const g = this.g, c = ok ? T.up : T.dn; g.fillStyle = T.card; g.beginPath(); g.arc(X, Y, r * Math.min(1.1, p), 0, 7); g.fill(); g.strokeStyle = c; g.lineWidth = 1.2; g.stroke(); g.lineCap = 'round'; g.beginPath(); const q = r * .36; if (!ok) { g.moveTo(X - q, Y - q); g.lineTo(X + q, Y + q); g.moveTo(X + q, Y - q); g.lineTo(X - q, Y + q); } else { g.moveTo(X - q * 1.15, Y); g.lineTo(X - q * .3, Y + q * .9); g.lineTo(X + q * 1.2, Y - q * .9); } g.stroke(); }
  draw(dt) {
    const g = this.g, L = this.L, BX = L.box, t = this.ft, MK = this.MK, m = MK[this.m], s = m.c, e = this.e, D = this.D, fl = m.fl, sc = s ? s.score : Math.round(one(m.v)), col = COL[m.gi], A = this.ac, N = MK.length;
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, this.ea.width, this.ea.height); const K = this.K || 1, tc = [.18, .27, .36, .45, .54].map((x) => x * K), rows = Math.min(5, fl + 1), tv = tc[rows - 1] + .04;
    let [x, y, W, H] = this.P('chart'); const nm = s ? s.name || s.s : m.s; this.txt(short(nm, 16), 10, 21, 15, 600, T.ink); this.txt(sc, W - 10, 21, 16, 700, T.ink, 'right'); this.txt((s ? s.side === 'BUY' : m.v >= 50) ? 'Buy side' : 'Sell side', W - 34, 20, 12, 600, T.mute, 'right');
    const cx = 10, cw = W - 60, cy = 32, ch = H - 42, pr = clamp((t - .02) / (s ? .5 : .24), 0, 1);
    if (s && s.k && s.k.length) { const V_ = s.lv, all = s.k.flat().concat(V_.stop, V_.target ?? [], 0), hi = Math.max(...all), lo = Math.min(...all), Y = (v) => cy + (hi - v) / (hi - lo || 1) * ch, ys = [[Y(V_.target), T.up, 'Target'], [Y(0), T.ink, 'Entry'], [Y(V_.stop), T.dn, 'Stop']]; if (V_.target == null) ys.shift(); g.lineWidth = 1; ys.forEach((q) => { const i = q[2] === 'Entry' ? 1 : 0; g.strokeStyle = q[1]; g.globalAlpha = i === 1 ? .8 : .6; g.setLineDash(i === 1 ? [] : [3, 3]); g.beginPath(); g.moveTo(cx, q[0]); g.lineTo(cx + cw, q[0]); g.stroke(); }); g.setLineDash([]); g.globalAlpha = 1; ys.sort((a, b) => a[0] - b[0]); for (let n = 1; n < ys.length; n++) ys[n][0] = Math.max(ys[n][0], ys[n - 1][0] + 12); const over = Math.max(0, ys[ys.length - 1][0] + 4 - (H - 6)); ys.forEach((q) => this.txt(q[2], cx + cw + 6, q[0] + 4 - over, 11, 600, q[1])); const st = cw * .94 / s.k.length, nn = pr * s.k.length; s.k.forEach((b, i) => { if (i > nn) return; const X = cx + i * st, a = Y(Math.max(b[0], b[3])); g.fillStyle = b[3] >= b[0] ? T.up : T.dn; g.fillRect(X + st * .36, Y(b[1]), 1, Math.max(1, Y(b[2]) - Y(b[1]))); g.fillRect(X, a, st * .74, Math.max(1.5, Math.abs(Y(b[0]) - Y(b[3])))); }); }
    else { const a = m.path, hi = Math.max(...a), lo = Math.min(...a), P = (i) => [cx + i * (cw + 40) / (a.length - 1), cy + 2 + (hi - a[i]) / (hi - lo || 1) * (ch - 4)], q = pr * (a.length - 1), i0 = Math.floor(q), f = q - i0; let hx = cx, hy = cy; g.beginPath(); for (let i = 0; i <= i0; i++) { const p = P(i); i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]); hx = p[0]; hy = p[1]; } if (f && i0 < a.length - 1) { const A_ = P(i0), B_ = P(i0 + 1); hx = A_[0] + (B_[0] - A_[0]) * f; hy = A_[1] + (B_[1] - A_[1]) * f; g.lineTo(hx, hy); } g.strokeStyle = col; g.lineWidth = 2; g.lineJoin = 'round'; g.stroke(); g.lineTo(hx, cy + ch); g.lineTo(cx, cy + ch); g.closePath(); g.globalAlpha = .18; g.fillStyle = col; g.fill(); g.globalAlpha = 1; }
    [x, y, W, H] = this.P('checks'); const rh = Math.min(20, (H - 38) / 4.4); CHECK.forEach((n, i) => { const Y = 34 + i * rh, on = t > tc[i] && i < rows, X = W - 17; this.txt(n, 10, Y + 4, 12, 600, on ? T.ink : T.mute); g.fillStyle = T.soft; g.beginPath(); g.arc(X, Y, 6.5, 0, 7); g.fill(); if (on) this.mark(X, Y, 6.5, i !== fl, back((t - tc[i]) / .1)); });
    [x, y, W, H] = this.P('dial'); const dx = W / 2, dy = H / 2 + 11, need = Math.round(D.rules.min_score); this.nd += ((t > .04 ? sc : this.nd) - this.nd) * Math.min(1, dt * 22); const A0 = (v) => (140 + v * 2.6) * Math.PI / 180; g.lineCap = 'round'; g.lineWidth = 2; g.strokeStyle = T.soft; g.beginPath(); g.arc(dx, dy, 36, A0(0), A0(100)); g.stroke(); g.strokeStyle = T.brand; g.lineWidth = 2.5; g.beginPath(); g.arc(dx, dy, 36, A0(0), A0(Math.max(1, this.nd))); g.stroke(); g.strokeStyle = T.ink; g.lineWidth = 2; g.beginPath(); g.moveTo(dx + Math.cos(A0(need)) * 41, dy + Math.sin(A0(need)) * 41); g.lineTo(dx + Math.cos(A0(need)) * 45, dy + Math.sin(A0(need)) * 45); g.stroke(); this.txt(Math.round(this.nd), dx, dy + 11, 32, 300, T.ink, 'center'); this.txt(need + ' to trade', dx, dy + 45, 11, 600, T.mute, 'center');
    [x, y, W, H] = this.P('groups'); const GR = this.GR, gs = (W - 18) / Math.max(1, GR.length); let cur = null; GR.forEach((q, i) => { const X = 9 + i * gs, c = 11, l = Math.round(clamp(q.s / 80, 0, 1) * c), on = q.gi === m.gi, h = (H - 56) / c; if (on) cur = q; for (let k = 0; k < c; k++) { g.fillStyle = k < l ? (on ? T.brand : T.idle) : T.soft; g.fillRect(X + gs * .24, H - 24 - (k + 1) * h, gs * .3, h * .66); } }); if (cur) this.txt(cur.n + ' ' + cur.s, W / 2, H - 9, 11, 600, T.mute, 'center');
    [x, y, W, H] = this.P('limits'); { const thin = H < 70, lw = thin ? W / 3 : W, lost = Math.max(0, -A.day), cur_ = (v) => cash(v, A.c, 0); [['Open', A.max ? A.open + ' of ' + A.max : A.open + ' on paper', clamp(A.open / (A.max || D.rules.max_open), 0, 1), T.brand], ['Lost today', cur_(lost) + ' of ' + cur_(A.stop), clamp(lost / (A.stop || 1), 0, 1), T.dn], ['Per trade', cash(A.per, A.c, A.per < 10 ? 2 : 0) + ' (' + D.rules.risk_pct + '%)', 1, T.brand]].forEach((q, i) => { const Y = thin ? 18 : 38 + i * 34, X = thin ? i * lw : 0; this.txt(q[0], X + 10, Y, 11, 600, T.mute); this.txt(q[1], X + 10, Y + 14, 12, 700, T.ink); this.rr(X + 10, Y + 20, lw - 20, 1, 0, T.soft); if (q[2]) this.rr(X + 10, Y + 19.5, (lw - 20) * q[2], 2, 1, q[3]); }); }
    [x, y, W, H] = this.P('why'); const out = Math.max(1, ...this.cnt); OUT.forEach((n, i) => { const Y = 35 + i * (H - 44) / 4.45, k = this.cnt[i] / out; this.txt(n, 10, Y, 11, 600, T.mute); this.txt(this.cnt[i], W - 10, Y, 12, 700, T.ink, 'right'); this.rr(10, Y + 5.5, W - 20, 1, 0, T.soft); if (k) this.rr(10, Y + 5, Math.max(4, (W - 20) * k), 2, 1, T.brand); });
    const done = clamp(this.n + 1, 0, N), left = clamp(Math.ceil((D.every || 60) - this.clk), 0, D.every || 60), late = this.clk > (D.every || 60) + 140;
    [x, y, W, H] = this.P('belt'); { const c = W / 2, tgt = Math.max(0, this.look ? this.ORD.indexOf(this.m) : this.n) * 66; if (this.off == null || Math.abs(tgt - this.off) > 900) this.off = tgt; this.off += (tgt - this.off) * Math.min(1, dt * 16); const O = this.off; g.save(); g.beginPath(); g.roundRect(0, 0, W, H, 8); g.clip(); const c0 = Math.round(O / 66), hw = Math.ceil(c / 66) + 1; this.rr(0, H - 9, W, 1, 0, T.soft); for (let k = c0 - hw; k <= c0 + hw; k++) { if (k < 0 || k >= N) continue; const i = this.ORD[k], on = i === this.m, X = c + k * 66 - O, Y = H - 16 - (on && t < this.beat - .06 ? eo(t / .08) * 3 : 0); g.beginPath(); g.roundRect(X - 30, Y - 30, 60, 30, 4); g.fillStyle = on ? T.soft : T.card; g.fill(); g.strokeStyle = on ? T.brand : T.lip; g.lineWidth = 1; g.stroke(); this.rr(X - 10, Y - 5, 20, 1.5, 0, COL[MK[i].gi]); this.txt(MK[i].s, X, Y - 12, MK[i].s.length > 7 ? 9.5 : 10.5, 600, on ? T.ink : T.mute, 'center'); if (k < this.n || (on && this.stamp)) this.mark(X + 26, Y - 29, 6, !!MK[i].c, on ? back((t - tv) / .1) : 1); } g.restore(); }
    [x, y, W, H] = this.P('stage'); this.txt(done, 12, 34, 34, 300, T.ink); this.txt(D.gold_mode ? 'XAUUSD only' : 'of ' + N, 12, 52, 11, 500, T.mute); this.txt(left ? left + 's' : 'Due', W - 12, H - 28, 30, 300, late ? T.warn : T.ink, 'right'); this.txt(late ? 'scan is late' : 'to next scan', W - 12, H - 12, 12, 600, late ? T.warn : T.mute, 'right');
    [x, y, W, H] = this.P('state'); const bn = this.bad.map((k) => AN[k]), O_ = this.open_ && this.open_[0], st = D.kill && D.kill.on ? [T.dn, 'Kill switch is on, no new trades', ''] : D.paused ? [T.warn, 'Paused, no new trades', ''] : e ? [this.say(e)[2], e.x.sym + ', ' + this.say(e)[0].toLowerCase(), e.k === 'call' ? '' : e.x.real ? 'MT5' : 'Paper'] : bn.length ? [T.dn, bn.includes('Telegram') ? 'Telegram connection dropped' : short(bn.join(' and '), 28) + ' reported a problem', 'Alert'] : !D.news.ok ? [T.warn, 'News calendar unverified, entries blocked', ''] : this.soon ? [T.warn, 'High-impact news soon, new trades held', D.news.next.in_min + ' min'] : O_ && !this.look ? [O_.cash >= 0 ? T.up : T.dn, O_.sym + ' trade open, ' + signed(O_.cash, O_.c) + (this.open_.length > 1 ? ', and ' + (this.open_.length - 1) + ' more' : ''), O_.real ? 'MT5' : 'Paper'] : this.n >= N - 1 && this.stamp && !this.look ? [T.brand, this.SL ? this.SL + ' shortlisted this scan' : 'Nothing good enough this scan', D.session.open ? 'Session open' : 'Out of hours'] : [this.stamp ? (s ? T.brand : T.mute) : T.brand, short(nm, 14) + ': ' + (this.stamp ? short((s ? 'shortlisted, ' : '') + m.why.charAt(0).toLowerCase() + m.why.slice(1), 38) : 'checking ' + CHECK[Math.min(rows - 1, tc.filter((q) => t > q).length)].toLowerCase()), m.v >= 50 ? 'Points up' : 'Points down']; g.fillStyle = st[0]; g.beginPath(); g.arc(17, H / 2, 3, 0, 7); g.fill(); this.txt(st[1], 30, H / 2 + 4.5, 13, 500, T.ink); if (st[2] && st[1].length + st[2].length < (this.pc ? 90 : 50)) this.txt(st[2], W - 12, H / 2 + 4, 12, 600, T.mute, 'right');
    [x, y, W, H] = this.P('agents'); const nc = L.ac, cA = (W - 16) / nc, rA = (H - 32) / Math.ceil(25 / nc); let live = 0, shut = 0; AG.forEach((k, i) => { const a = this.ag[k] || { s: 'idle', hit: -9 }, X = 8 + (i % nc) * cA, Y = 26 + Math.floor(i / nc) * rA, on = a.s === 'ok' || a.s === 'running', f = a.s === 'failed', h = clamp(1 - (this.t - a.hit) / .9, 0, 1); live += on; shut += !on && !f && a.why === 'shut'; this.rr(X, Y + rA - 3, cA - 8, 1, 0, T.soft); g.fillStyle = f ? T.dn : h > 0 ? AC[i] : on ? T.brand : T.idle; g.beginPath(); g.arc(X + 4, Y + rA / 2 - 2, f || on ? 2.6 : 1.8, 0, 7); g.fill(); this.txt(AN[k], X + 11, Y + rA / 2 + 2, 10.5, on || f ? 600 : 500, f ? T.dn : on || h > .3 ? T.ink : T.mute); if (this.w) this.w.agent(i, 0, 0, on || f || h > 0, on, f); }); const bad = this.bad.length, idle = 25 - live - bad - shut; this.txt('Agents', 10, 17, 12, 600, T.mute); this.txt([live + ' working', shut ? shut + ' waiting for the market' : '', idle && !shut ? idle + ' idle' : '', bad ? bad + ' alert' + (bad > 1 ? 's' : '') : ''].filter(Boolean).join(', '), W - 10, 17, 12, 600, bad ? T.dn : T.mute, 'right');
    [x, y, W, H] = this.P('list'); this.txt('Shortlist', 10, 20, 12, 600, T.mute); this.txt(this.list.length + ' of ' + this.SL, 10, 36, 13, 700, T.ink); g.save(); g.beginPath(); g.rect(68, 0, W - 72, H); g.clip(); this.sub = 68; let X = 72; this.list.slice(0, Math.ceil((W - 72) / 84)).forEach((q, i) => { q.t += dt; const p = eo(q.t / .25), wd = 84, b = q.s.side === 'BUY', a = q.s.name || q.s.s; if (i === 0) X -= (1 - p) * wd; g.strokeStyle = T.lip; g.lineWidth = 1; g.beginPath(); g.roundRect(X, 7, wd - 6, H - 14, 4); g.stroke(); this.rr(X, 13, 1.5, H - 26, 0, T.brand); this.txt(a.length > 9 ? q.s.s : a, X + 10, 21, 11, 600, T.ink); this.txt((b ? 'Buy ' : 'Sell ') + q.s.score, X + 10, 35, 12, 700, b ? T.up : T.dn); X += wd; }); this.sub = 0; g.restore();
    [x, y, W, H] = this.P('log'); g.save(); this.logs.slice(0, Math.floor((H - 6) / 17)).forEach((q, i) => { q.t += dt; const Y = 18 + i * 17 - (1 - eo(this.logs[0].t / .1)) * 17; g.globalAlpha = Math.max(.45, 1 - i * .09); g.fillStyle = q.c; g.beginPath(); g.arc(14, Y - 4, 2, 0, 7); g.fill(); this.txt(short(q.n, 13), 24, Y, 11.5, 600, T.ink); this.txt(short(q.v, this.pc ? 27 : 36), W - 12, Y, 11.5, 500, T.mute, 'right'); g.globalAlpha = 1; }); g.restore();
    if (!this.stamp && t > tv && !e) { this.stamp = 1; this.log(nm, (s ? 'Shortlisted, ' + m.why.charAt(0).toLowerCase() + m.why.slice(1) : m.why), col); this.flow('checks', s ? 'list' : 'why', s ? T.up : col); }
    if (this.w && this.ft < 8) this.w.orb(this.m);
    this.xfer(dt); this.play(dt); this.jarvis(dt);
  }
  // a hand-off between two panels: the facing edges light up, sender first. Nothing is drawn over the text.
  flow(a, b, c) {
    if (this.calm.matches || !this.L || !this.L.box[a] || !this.L.box[b]) return;
    const o = this.pk.find((x) => x.a === a && x.b === b); if (o) { o.c = c; o.t = Math.min(o.t, .4); return; }
    this.pk.push({ a, b, c, t: 0 });
  }
  edge(A, B) {
    const dx = Math.max(B[0] - A[0] - A[2], A[0] - B[0] - B[2]), dy = Math.max(B[1] - A[1] - A[3], A[1] - B[1] - B[3]), x = A[0], y = A[1], w = A[2], h = A[3];
    if (dy >= dx) { const e = B[1] > y ? y + h : y; return [x + w / 2, e, w / 2 - 12, 0]; }
    const e = B[0] > x ? x + w : x; return [e, y + h / 2, 0, h / 2 - 12];
  }
  xfer(dt) {
    const g = this.g, q = this.q_, L = this.L; if (!L || !g || !this.pk.length) return;
    g.setTransform(q, 0, 0, q, 0, 0); g.lineCap = 'round'; g.lineWidth = 1.5;
    for (let i = this.pk.length - 1; i >= 0; i--) {
      const o = this.pk[i]; o.t += dt / .7; if (o.t >= 1) { this.pk.splice(i, 1); continue; }
      const A = L.box[o.a], B = L.box[o.b]; g.strokeStyle = o.c;
      [[this.edge(A, B), o.t / .45, 1], [this.edge(B, A), (o.t - .3) / .7, 0]].forEach(([e, u, out]) => {
        if (u <= 0 || u >= 1) return; const r = out ? 1 - eo(u) : eo(u);
        g.globalAlpha = Math.sin(Math.min(1, u * 1.6 + .2) * Math.PI / 2) * (1 - u * u);
        g.beginPath(); g.moveTo(e[0] - e[2] * r, e[1] - e[3] * r); g.lineTo(e[0] + e[2] * r, e[1] + e[3] * r); g.stroke();
      });
    }
    g.globalAlpha = 1;
  }
  // what a trade moment says: heading, line under it, colour
  say(e) {
    const x = e.x, buy = x.side === 'BUY', way = (buy ? 'Buy ' : 'Sell ') + x.sym, p = (v) => typeof v === 'number' ? String(+v.toPrecision(7)) : v, lv = x.px && x.px[1] ? 'Entry ' + p(x.px[0]) + ', stop ' + p(x.px[1]) + (+x.px[2] ? ', target ' + p(x.px[2]) : '') : '';
    if (e.k === 'open') return ['Trade opened', lv, T.brand, way]; if (e.k === 'call') return ['Trade called', lv, T.brand, way];
    const w = e.k === 'win', end = x.end === 'TARGET' ? 'Target hit' : x.end === 'STOP' ? (w ? 'Stopped out in profit' : 'Stop hit') : x.end === 'TIME' ? 'Closed on time limit' : w ? 'Closed in profit' : 'Closed at a loss';
    return [end, way + (x.r != null && isFinite(x.r) ? ', ' + (x.r >= 0 ? '+' : '\u2212') + Math.abs(x.r).toFixed(1) + 'R' : ''), w ? T.up : T.dn, end];
  }
  // the plate over the foot of the H, and a line that runs up round the stage from it
  moment() {
    const e = this.e, M = this.me || (this.me = (() => { const d = document.createElement('div'); d.className = 'bdMo'; d.setAttribute('role', 'status'); d.innerHTML = '<div><b></b><i></i></div><div><b></b><i></i></div>'; this.root.appendChild(d); return { d, t: d.querySelectorAll('b,i') }; })());
    if (!e) { if (M.on) { M.on = null; M.d.style.display = 'none'; } return; }
    const x = e.x, [name, sub, c, head] = this.say(e), life = e.k === 'open' || e.k === 'call' ? 5.5 : 4.6, still = this.calm.matches, b = this.L.box.stage, open = e.k === 'open' || e.k === 'call', u = still ? 1 : Math.min(eo((e.t - .1) / .32), 1 - Math.pow(clamp((e.t - life + .3) / .3, 0, 1), 2));
    if (M.on !== e) { M.on = e; const pc = this.pc, w = pc ? 480 : 346, h = pc ? 86 : 74; M.d.style.cssText = `left:${this.L.cx + (pc ? 6 : 4) - w / 2}px;top:${b[1] + b[3] - h - (pc ? 12 : 8)}px;width:${w}px;height:${h}px;--c:${c};--k:${pc ? 1.18 : 1}`; M.t[0].textContent = head; M.t[1].textContent = sub; M.t[3].textContent = e.k === 'call' ? 'needs your yes' : x.real ? 'MT5' : 'paper'; }
    const v = open ? (x.rr ? (+x.rr).toFixed(1) + 'R' : '') : (x.about ? '\u2248 ' : '') + signed(x.cash * (still ? 1 : Math.max(.001, eo((e.t - .25) / .8))), x.c); if (M.t[2].textContent !== v) M.t[2].textContent = v;
    M.d.style.clipPath = `inset(0 ${(1 - u) * 50}% 0 ${(1 - u) * 50}%)`;
    const g = this.g, q = this.q_, r = still ? 1 : ease2((e.t - .1) / .75), X = b[0] + 1, Y = b[1] + 1, W = b[2] - 2, H = b[3] - 2, half = W + H; g.setTransform(q, 0, 0, q, 0, 0); g.lineCap = 'round'; g.lineWidth = 2; g.strokeStyle = c; g.globalAlpha = 1 - clamp((e.t - life + .7) / .7, 0, 1);
    [1, -1].forEach((s) => { const mx = X + W / 2; g.setLineDash([half * r, 9999]); g.beginPath(); g.moveTo(mx, Y + H); g.arcTo(mx + s * W / 2, Y + H, mx + s * W / 2, Y, 8); g.arcTo(mx + s * W / 2, Y, mx, Y, 8); g.lineTo(mx, Y); g.stroke(); }); g.setLineDash([]); g.globalAlpha = 1;
  }
  over(dt) {
    this.moment();
    this.pop = this.pop.filter((p) => (p.t += dt) < (p.big ? 2.6 : .6)); const E = this.pe || (this.pe = []); this.pop.forEach((o, i) => { const e = E[i] || (E[i] = this.span(this.ed)), Lf = 2.6, kk = back(o.t / .12) * (this.L.p || 1), f = 1 - clamp((o.t - Lf + .25) / .25, 0, 1); e.className = 'bdPop'; e.textContent = o.s; e.style.cssText = `border-color:${o.c};color:${o.c};opacity:${f};transform:translate(${o.x}px,${o.y - eo(o.t / Lf) * 18}px) translate(-50%,-50%) scale(${kk})`; }); for (let i = this.pop.length; i < E.length; i++) E[i].style.cssText = 'display:none';
  }
}
return { mount: (host, on) => new Board(host, on) };
})();
