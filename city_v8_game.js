// Game layer for the city: live trade tracker, city level, outcome moments, sky atmosphere.
// Read-only. Everything shown comes from /api/city/desk and /api/live-quote.
const PIP = .1;
const LEVELS = [['Outpost', 0], ['Town', 5], ['City', 15], ['Metropolis', 35], ['Capital', 70], ['Empire', 120]];
const CLOSED = { TP2: ['TARGET HIT', 'win'], BE: ['TP1 BANKED', 'win'], BE0: ['BREAKEVEN', 'even'], SL: ['STOPPED OUT', 'loss'] };

export function initCityGame({ T, scene, camera, isInside, lighting, markDirty, compact }) {
  const css = document.createElement('style');
  css.textContent = `
#hzGame{position:fixed;z-index:12;right:18px;top:58px;width:290px;color:#eef5fc;font:12px/1.4 system-ui;background:linear-gradient(160deg,#0b1420ee,#070c14ee);border:1px solid #e7c57c38;border-radius:16px;box-shadow:0 12px 40px #0009;overflow:hidden;font-variant-numeric:tabular-nums}
#hzGame[hidden]{display:none}
#hzGame .hd{display:flex;align-items:center;gap:8px;padding:11px 13px;cursor:pointer}
#hzGame .hd b{font-size:10px;letter-spacing:.16em;color:#e7c57c}
#hzGame .hd span{margin-left:auto;color:#8fa6bc}
#hzGame .body{padding:0 13px 13px}#hzGame.min .body{display:none}
#hzGame .lvl{display:flex;justify-content:space-between;align-items:baseline}
#hzGame .lvl strong{font-size:17px;letter-spacing:.02em}
#hzGame .xp{height:5px;border-radius:9px;background:#ffffff12;margin:7px 0 4px;overflow:hidden}
#hzGame .xp i{display:block;height:100%;background:linear-gradient(90deg,#9b7b35,#f3d58f);transition:width .8s}
#hzGame small{color:#8fa6bc}
#hzGame .stats{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:10px}
#hzGame .stats div{background:#ffffff08;border-radius:10px;padding:7px;text-align:center}
#hzGame .stats b{display:block;font-size:15px}
#hzGame .meter{margin-top:10px}#hzGame .meter .bar{height:5px;border-radius:9px;background:#ffffff12;margin-top:4px;overflow:hidden}
#hzGame .meter .bar i{display:block;height:100%;transition:width .8s;background:#3ee6a0}#hzGame .meter.warning .bar i{background:#f3d58f}#hzGame .meter.locked .bar i{background:#ff6b7d}
#hzGame .meter .row{display:flex;justify-content:space-between}
#hzGame .form{display:flex;gap:4px;margin-top:10px;align-items:center}#hzGame .form i{width:9px;height:9px;border-radius:50%;background:#ffffff22}
#hzGame .form i.w{background:#3ee6a0}#hzGame .form i.l{background:#ff6b7d}#hzGame .form i.e{background:#f3d58f}#hzGame .form small{margin-left:auto}
#hzGame .note{margin-top:8px;font-size:11px;color:#8fa6bc}#hzGame .note b{color:#eef5fc}
#hzGame .trade{margin-top:10px;background:#ffffff08;border-radius:12px;padding:10px}
#hzGame .top{display:flex;justify-content:space-between;align-items:center}
#hzGame .side{font-weight:700;letter-spacing:.08em}
#hzGame .pips{font-size:22px;font-weight:700}
#hzGame .g{color:#3ee6a0}#hzGame .r{color:#ff6b7d}#hzGame .y{color:#f3d58f}
#hzGame .track{position:relative;height:6px;border-radius:9px;margin:13px 4px 20px;background:linear-gradient(90deg,#ff5d6e55,#ffffff14 30%,#2fd08a55)}
#hzGame .mark{position:absolute;top:-3px;width:2px;height:12px;background:#ffffff55;transform:translateX(-1px)}
#hzGame .mark em{position:absolute;top:14px;left:50%;transform:translateX(-50%);font:600 9px system-ui;color:#8fa6bc;white-space:nowrap}
#hzGame .mark.stop{background:#f3d58f;box-shadow:0 0 8px #f3d58f}
#hzGame .dot{position:absolute;top:-4px;width:14px;height:14px;border-radius:50%;background:#fff;box-shadow:0 0 12px 3px currentColor;transform:translateX(-7px);transition:left .6s}
#hzGame .state{font-size:11px}
#hzMoment{position:fixed;inset:0;z-index:30;pointer-events:none;display:grid;place-items:center;opacity:0}
#hzMoment.on{animation:hzm 4.6s ease both}
#hzMoment div{text-align:center;padding:22px 48px;border-radius:22px;background:#060b12d9;border:1px solid currentColor;box-shadow:0 0 90px -10px currentColor}
#hzMoment b{display:block;font:800 clamp(28px,5vw,58px)/1 system-ui;letter-spacing:.06em}
#hzMoment span{display:block;margin-top:9px;font:600 15px system-ui;color:#eef5fc}
#hzMoment.win{color:#3ee6a0}#hzMoment.even{color:#f3d58f}#hzMoment.loss{color:#ff6b7d}
@keyframes hzm{0%{opacity:0;transform:scale(.92)}12%,78%{opacity:1;transform:none}100%{opacity:0}}
#hzGlow{position:fixed;inset:0;z-index:5;pointer-events:none;opacity:0;transition:opacity 1.2s,box-shadow 1.2s;box-shadow:inset 0 0 120px 10px currentColor}
#hzGlow.g{color:#3ee6a055;opacity:1}#hzGlow.r{color:#ff6b7d55;opacity:1}
#hzQuiet{position:fixed;z-index:14;right:10px;bottom:10px;display:none;padding:9px 14px;border-radius:999px;background:#0b1420cc;color:#eef5fc;border:1px solid #e7c57c38;font:600 12px system-ui}
body.hz-quiet #hzQuiet{display:block}body.hz-quiet #hz-right-dock,body.hz-quiet #hz-left-dock,body.hz-quiet #hz-mobile-nav,body.hz-quiet #hz-mobile-header,body.hz-quiet #hzGame,body.hz-quiet #hz-desk-chip,body.hz-quiet #hz-brain-feed,body.hz-quiet #mobile-primary,body.hz-quiet #hz-bottom-dock,body.hz-quiet header{display:none!important}
#hzGame .dot2{width:8px;height:8px;border-radius:50%;background:#8fa6bc;display:inline-block;margin-left:6px}#hzGame .dot2.ok{background:#3ee6a0;box-shadow:0 0 8px #3ee6a0}#hzGame .dot2.stale{background:#ff6b7d;box-shadow:0 0 8px #ff6b7d}
#hzGame .warn{margin-top:8px;padding:7px 9px;border-radius:9px;background:#ff6b7d22;color:#ffb0ba;font-size:11px}
body.mobile-ui #hzGame .body{max-height:46vh;overflow:auto}
#hzBar{position:fixed;z-index:13;left:50%;transform:translateX(-50%);top:58px;display:flex;align-items:center;gap:10px;padding:7px 14px;border-radius:999px;background:#0b1420ee;border:1px solid #e7c57c38;color:#eef5fc;font:600 12px system-ui;box-shadow:0 8px 28px #0008;cursor:pointer;font-variant-numeric:tabular-nums;white-space:nowrap;max-width:calc(100vw - 16px)}
#hzBar[hidden]{display:none}#hzBar .s{letter-spacing:.08em}#hzBar .g{color:#3ee6a0}#hzBar .r{color:#ff6b7d}#hzBar .y{color:#f3d58f}#hzBar small{color:#8fa6bc}
body.mobile-ui #hzBar{top:calc(env(safe-area-inset-top) + 104px)}
body.mobile-ui #mobile-primary{left:50%!important;right:auto!important;transform:translateX(-50%);max-width:70vw}
body.mobile-ui #mobile-music-slot,body.mobile-ui #mobile-fullscreen,body.mobile-ui #hz-brain-feed,body.mobile-ui #hz-desk-chip{display:none!important}
body.mobile-ui #hz-mobile-header{grid-template-columns:minmax(0,1fr) minmax(62px,auto)}
body.mobile-ui #hz-mobile-nav>button:not(#mobile-fullscreen){max-width:none}
#mobile-menu .hzmore a,#mobile-menu .hzmore button{display:block;box-sizing:border-box;width:100%;min-height:44px;padding:12px;margin:0;border-radius:10px;background:#15232c;color:#eef2f6;border:1px solid #8cbac17a;font:600 14px system-ui;text-align:center;text-decoration:none}
body.mobile-ui #hzGame{right:8px;left:8px;top:auto;width:auto;bottom:calc(env(safe-area-inset-bottom) + 70px);border-radius:14px}body.mobile-ui #hzGame .hd{padding:9px 13px}body.mobile-ui #hzGame .body{padding:0 13px 11px}body.mobile-ui #hzGame .stats{margin-top:8px}
@media (prefers-reduced-motion:reduce){#hzMoment.on{animation-duration:3s}#hzGame *{transition:none!important}}`;
  document.head.append(css);

  const el = (parent, tag, cls = '', text = '') => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== '') e.textContent = text; parent.append(e); return e; };
  const glowEl = el(document.body, 'div'); glowEl.id = 'hzGlow';
  const quietBtn = el(document.body, 'button', '', 'Exit quiet view'); quietBtn.id = 'hzQuiet'; quietBtn.onclick = () => document.body.classList.remove('hz-quiet');
  const root = el(document.body, 'aside'); root.id = 'hzGame'; root.hidden = true;
  const head = el(root, 'div', 'hd'); el(head, 'b', '', 'HAZWAY · PAPER'); const caret = el(head, 'span'); const hdot = document.createElement('i'); hdot.className = 'dot2'; head.querySelector('b').after(hdot);
  const body = el(root, 'div', 'body');
  let min = compact(); try { const v = localStorage.getItem('hazway.city.game.min'); if (v !== null) min = v === '1'; } catch {}
  const applyMin = () => { root.classList.toggle('min', min); caret.textContent = min ? 'show' : 'hide'; };
  head.onclick = () => { min = !min; try { localStorage.setItem('hazway.city.game.min', min ? '1' : '0'); } catch {} applyMin(); };
  applyMin();
  const qb = el(head, 'em', '', 'quiet'); qb.style.cssText = 'font-style:normal;color:#8fa6bc;margin-left:auto;margin-right:10px'; head.querySelector('span').style.marginLeft = '0';
  qb.onclick = e => { e.stopPropagation(); document.body.classList.add('hz-quiet'); };
  addEventListener('keydown', e => { if (e.key === 'q' && !e.ctrlKey && !e.metaKey && !/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) document.body.classList.toggle('hz-quiet'); });
  const bar = el(document.body, 'div'); bar.id = 'hzBar'; bar.hidden = true;
  bar.onclick = () => { min = false; try { localStorage.setItem('hazway.city.game.min', '0'); } catch {} applyMin(); };
  function renderBar() {
    const t = openTrade(), g = data?.game; bar.hidden = !t || isInside();
    { const d = t && price != null ? (price - t.entry) * (t.side === 'BUY' ? 1 : -1) : 0; glowEl.className = isInside() || !t ? '' : d > 0 ? 'g' : d < 0 ? 'r' : ''; }
    if (bar.hidden) return;
    const dir = t.side === 'BUY' ? 1 : -1, pips = price == null ? null : (price - t.entry) * dir / PIP, safe = t.status === 'TP1' || t.risk_free;
    bar.replaceChildren();
    el(bar, 'span', 's ' + (dir > 0 ? 'g' : 'r'), t.side + ' GOLD');
    el(bar, 'span', pips > 0 ? 'g' : pips < 0 ? 'r' : '', pips == null ? '…' : (pips > 0 ? '+' : '') + pips.toFixed(0) + ' pips');
    el(bar, 'small', safe ? 'y' : '', safe ? 'risk free' : 'stop at ' + Math.round(Math.abs(t.entry - t.sl) / PIP) + ' pips');
  }
  const moment = el(document.body, 'div'); moment.id = 'hzMoment';
  const mBox = el(moment, 'div'), mTitle = el(mBox, 'b'), mSub = el(mBox, 'span');

  let data = null, price = null, known = null, busy = false, quoteBusy = false;
  const queue = []; let showing = false;
  function announce(title, sub, tone) { queue.push([title, sub, tone]); if (!showing) next(); }
  function next() {
    const n = queue.shift(); showing = !!n; if (!n) return;
    mTitle.textContent = n[0]; mSub.textContent = n[1]; moment.className = '';
    void moment.offsetWidth; moment.className = 'on ' + n[2];
    setTimeout(() => { moment.className = ''; next(); }, 4700);
  }

  function milestones(g) {
    let lv = 0; while (lv + 1 < LEVELS.length && g.r >= LEVELS[lv + 1][1]) lv++;
    let seen = null; try { seen = localStorage.getItem('hazway.city.level'); localStorage.setItem('hazway.city.level', String(lv)); } catch {}
    if (seen !== null && lv > Number(seen)) announce('LEVEL UP', 'You reached ' + LEVELS[lv][0], 'win');
    const key = g.streak >= 3 ? 'w' + g.streak : '';
    let last = null; try { last = localStorage.getItem('hazway.city.streak'); if (key !== last) localStorage.setItem('hazway.city.streak', key); } catch {}
    if (key && key !== last && g.streak % 1 === 0 && [3, 5, 8, 10].includes(g.streak)) announce(g.streak + ' WINS IN A ROW', 'Nice run', 'win');
  }
  function detect(trades) {
    const now = new Map(trades.map(t => [t.id, t]));
    if (known) for (const t of trades) {
      const old = known.get(t.id), who = t.side + ' GOLD @ ' + Number(t.entry).toFixed(2);
      if (!old) { if (t.status === 'OPEN') announce('NEW TRADE', who, 'even'); continue; }
      if (old.status !== t.status) {
        if (t.status === 'TP1') announce('TP1 HIT', who, 'win');
        else if (CLOSED[t.status]) announce(CLOSED[t.status][0], who, CLOSED[t.status][1]);
      } else if (t.status === 'OPEN' && t.risk_free && !old.risk_free) announce('+80 PIPS', 'Stop to entry · ' + who, 'even');
    }
    known = now;
  }

  const openTrade = () => data?.game?.trades.find(t => t.status === 'OPEN' || t.status === 'TP1');
  function render() {
    renderBar(); const g = data?.game; root.hidden = !g || isInside(); if (!g) return;
    body.replaceChildren();
    let i = 0; while (i + 1 < LEVELS.length && g.r >= LEVELS[i + 1][1]) i++;
    const nextL = LEVELS[i + 1], lvl = el(body, 'div', 'lvl');
    el(lvl, 'strong', '', LEVELS[i][0]); el(lvl, 'small', '', 'Level ' + (i + 1));
    const bar = el(el(body, 'div', 'xp'), 'i');
    bar.style.width = (nextL ? Math.max(0, Math.min(100, (g.r - LEVELS[i][1]) / (nextL[1] - LEVELS[i][1]) * 100)) : 100) + '%';
    el(body, 'small', '', nextL ? (nextL[1] - g.r).toFixed(1) + 'R to ' + nextL[0] : 'Top level');
    const stats = el(body, 'div', 'stats');
    const stat = (v, label, cls = '') => { const d = el(stats, 'div'); el(d, 'b', cls, v); el(d, 'small', '', label); };
    const today = data.risk?.today_r ?? 0, sign = v => (v > 0 ? '+' : '') + v.toFixed(1) + 'R';
    stat(sign(today), 'Today', today > 0 ? 'g' : today < 0 ? 'r' : '');
    stat(sign(g.r), 'All time', g.r > 0 ? 'g' : g.r < 0 ? 'r' : '');
    stat(g.closed ? Math.round(g.wins / g.closed * 100) + '%' : '–', 'Win rate');
    const wk = g.week;
    if (wk && wk.n) { const n = el(body, 'div', 'note'); el(n, 'b', '', 'This week ' + (wk.r > 0 ? '+' : '') + wk.r.toFixed(1) + 'R'); n.append(' · ' + wk.n + (wk.n === 1 ? ' trade' : ' trades') + ' · best ' + (wk.best > 0 ? '+' : '') + wk.best.toFixed(1) + 'R · worst ' + wk.worst.toFixed(1) + 'R'); }
    const hl = data.health; hdot.className = 'dot2 ' + (hl ? hl.state : '');
    if (hl?.state === 'stale') el(body, 'div', 'warn', 'Prices are stale' + (hl.age_s != null ? ' (' + Math.round(hl.age_s / 60) + ' min)' : '') + '. Trades are not being tracked right now.');
    if (hl?.waiting) { const n = el(body, 'div', 'note'); el(n, 'b', '', hl.waiting + (hl.waiting === 1 ? ' limit order' : ' limit orders')); n.append(' waiting for a pullback'); }
    if (g.month?.length) { const n = el(body, 'div', 'note'); el(n, 'b', '', 'This month '); n.append(g.month.map(m => m.name + ' ' + (m.r > 0 ? '+' : '') + m.r.toFixed(1) + 'R').join(' · ')); }
    const rk = data.risk;
    if (rk) {
      const used = Math.max(0, Math.min(100, -Math.min(0, rk.today_r) / rk.limit_r * 100));
      const m = el(body, 'div', 'meter ' + rk.state), row = el(m, 'div', 'row');
      el(row, 'small', '', 'Daily loss limit'); el(row, 'small', '', rk.state === 'locked' ? 'Locked for today' : Math.max(0, rk.limit_r + Math.min(0, rk.today_r)).toFixed(1) + 'R left');
      el(el(m, 'div', 'bar'), 'i').style.width = Math.max(used, 3) + '%';
    }
    if (g.form?.length) {
      const f = el(body, 'div', 'form');
      for (const st of [...g.form].reverse()) el(f, 'i', st === 'SL' ? 'l' : st === 'BE0' ? 'e' : 'w');
      if (Math.abs(g.streak) >= 2) el(f, 'small', g.streak > 0 ? 'g' : 'r', Math.abs(g.streak) + (g.streak > 0 ? ' wins in a row' : ' losses in a row'));
    }
    const rel = data.release;
    if (rel) {
      const mins = Math.round((Date.parse(rel.time) - Date.now()) / 60000);
      if (mins > -15 && mins < 360) { const n = el(body, 'div', 'note'); el(n, 'b', '', mins > 0 ? (mins >= 60 ? Math.floor(mins / 60) + 'h ' + mins % 60 + 'm' : mins + ' min') : 'Now'); n.append(' · ' + rel.title); }
    }
    const lead = data.agents?.[0];
    if (lead && lead.trades >= 3) { const n = el(body, 'div', 'note'); n.append('Top agent '); el(n, 'b', '', lead.agent); n.append(' · ' + (lead.r > 0 ? '+' : '') + lead.r.toFixed(1) + 'R'); }
    const t = openTrade(), box = el(body, 'div', 'trade');
    if (!t) { el(box, 'small', '', 'No trade open. The agents are scanning.'); return; }
    const dir = t.side === 'BUY' ? 1 : -1, top = el(box, 'div', 'top');
    el(top, 'span', 'side ' + (dir > 0 ? 'g' : 'r'), t.side + ' XAUUSD');
    const pips = price == null ? null : (price - t.entry) * dir / PIP;
    el(top, 'span', 'pips ' + (pips > 0 ? 'g' : pips < 0 ? 'r' : ''), pips == null ? '…' : (pips > 0 ? '+' : '') + pips.toFixed(0));
    const span = (t.tp2 - t.sl) * dir, at = p => Math.max(0, Math.min(100, (p - t.sl) * dir / span * 100));
    const track = el(box, 'div', 'track'), safe = t.status === 'TP1' || t.risk_free;
    const mark = (p, label, cls = '') => { const m = el(track, 'i', 'mark ' + cls); m.style.left = at(p) + '%'; el(m, 'em', '', label); };
    mark(t.sl, safe ? '' : 'SL', safe ? '' : 'stop'); mark(t.entry, safe ? 'SL · entry' : 'Entry', safe ? 'stop' : ''); mark(t.tp1, 'TP1'); mark(t.tp2, 'TP2');
    if (price != null) { const d = el(track, 'i', 'dot ' + (pips >= 0 ? 'g' : 'r')); d.style.left = at(price) + '%'; }
    el(box, 'div', 'state ' + (safe ? 'y' : ''), t.status === 'TP1' ? 'TP1 banked. Running the rest risk free.' : t.risk_free ? 'Risk free. Stop is at entry.' : 'Stop moves to entry at +80 pips.');
  }

  async function poll() {
    if (busy || document.hidden) return; busy = true;
    try {
      const r = await fetch('/api/city/desk', { cache: 'no-store', signal: AbortSignal.timeout(10000) });
      if (!r.ok) throw Error();
      data = await r.json(); if (data.game) { detect(data.game.trades); milestones(data.game); }
    } catch {} finally { busy = false; }
    render();
  }
  async function quote() {
    if (quoteBusy || document.hidden || !openTrade()) return; quoteBusy = true;
    try {
      const r = await fetch('/api/live-quote', { cache: 'no-store', signal: AbortSignal.timeout(5000) });
      const q = (await r.json()).quote; price = q && q.streaming && Number.isFinite(q.price) ? q.price : null;
    } catch { price = null; } finally { quoteBusy = false; }
    render();
  }
  poll(); setInterval(poll, 10000); setInterval(quote, 2000);

  // Atmosphere: stars at night, a soft sun or moon glow. Two draw calls in total.
  const n = compact() ? 350 : 900, pos = new Float32Array(n * 3);
  let seed = 7; const rnd = () => ((seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296);
  for (let k = 0; k < n; k++) { const a = rnd() * Math.PI * 2, y = .08 + rnd() * .92, q = Math.sqrt(1 - y * y); pos.set([Math.cos(a) * q * 390, y * 390, Math.sin(a) * q * 390], k * 3); }
  const geo = new T.BufferGeometry(); geo.setAttribute('position', new T.BufferAttribute(pos, 3));
  const stars = new T.Points(geo, new T.PointsMaterial({ color: 0xdce8ff, size: 1.7, sizeAttenuation: false, transparent: true, opacity: .85, depthWrite: false, fog: false }));
  const c = document.createElement('canvas'); c.width = c.height = 128;
  const x = c.getContext('2d'), grad = x.createRadialGradient(64, 64, 0, 64, 64, 64);
  grad.addColorStop(0, 'rgba(255,255,255,1)'); grad.addColorStop(.12, 'rgba(255,255,255,.75)'); grad.addColorStop(.35, 'rgba(255,255,255,.16)'); grad.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = grad; x.fillRect(0, 0, 128, 128);
  const glow = new T.Sprite(new T.SpriteMaterial({ map: new T.CanvasTexture(c), transparent: true, depthWrite: false, fog: false, blending: T.AdditiveBlending, toneMapped: false }));
  stars.frustumCulled = false; scene.add(stars, glow);
  const looks = { day: [0xffedc2, 150, [150, 190, 100], .7], dusk: [0xff9e4f, 210, [-300, 75, 190], .9], night: [0xbfd0ff, 95, [-150, 210, -265], .75] };
  let last = '';
  function sky() {
    const inside = isInside(), key = lighting() + inside;
    if (key === last) return; last = key;
    const [color, size, p, opacity] = looks[lighting()] || looks.day;
    glow.material.color.set(color); glow.material.opacity = opacity; glow.scale.set(size, size, 1); glow.position.set(...p);
    glow.visible = !inside; stars.visible = !inside && lighting() !== 'day';
    stars.material.opacity = lighting() === 'night' ? .85 : .3;
    markDirty(); render();
  }
  sky(); setInterval(sky, 400);

  // Phone: the extra shortcuts live in the menu instead of on the screen.
  const menu = document.getElementById('mobile-menu');
  if (menu) new MutationObserver(() => {
    if (menu.querySelector('.hzmore') || ![...menu.querySelectorAll('h3')].some(h => h.textContent === 'Workspace')) return;
    const h = el(menu, 'h3', '', 'More'), grid = el(menu, 'div', 'mm-grid hzmore');
    const act = (label, id) => { const b = el(grid, 'button', '', label); b.onclick = () => { menu.close(); document.getElementById(id)?.click(); }; };
    const q = el(grid, 'button', '', 'Quiet view'); q.onclick = () => { menu.close(); document.body.classList.add('hz-quiet'); }; act('Trading desk', 'hz-desk-chip'); act('Spotify', 'room-music-toggle');
    for (const [label, href] of [['The league', '/competition'], ['Took vs skipped', '/skipped'], ['Review', '/review']]) { const a = el(grid, 'a', '', label); a.href = href; }
  }).observe(menu, { childList: true });
}
