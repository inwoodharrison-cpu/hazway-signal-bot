// Game layer for the city: live trade tracker, city level, outcome moments, sky atmosphere.
// Read-only. Everything shown comes from /api/city/desk and /api/live-quote.
const PIP = .1;
const LEVELS = [['Outpost', 0], ['Town', 5], ['City', 15], ['Metropolis', 35], ['Capital', 70], ['Empire', 120]];
const CLOSED = { TP2: ['TARGET HIT', 'win'], BE: ['TP1 BANKED', 'win'], BE0: ['BREAKEVEN', 'even'], SL: ['STOPPED OUT', 'loss'], EOD: ['DAY-END EXIT', 'even'] };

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
#hzGame details{margin-top:10px;background:#ffffff08;border-radius:10px;padding:7px 9px}#hzGame summary{cursor:pointer;font-size:11px;letter-spacing:.08em;color:#e7c57c;list-style:none}#hzGame summary::-webkit-details-marker{display:none}
#hzGame .goal{display:flex;gap:7px;align-items:baseline;font-size:11px;margin-top:5px;color:#c9d6e3}#hzGame .goal i{font-style:normal;width:12px;color:#8fa6bc}#hzGame .goal.d{color:#eef5fc}#hzGame .goal.d i{color:#3ee6a0}#hzGame .goal em{margin-left:auto;font-style:normal;color:#8fa6bc}
#hzGame .badges{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}#hzGame .badges span{font-size:10px;padding:3px 7px;border-radius:99px;background:#ffffff0d;color:#6f8399}#hzGame .badges span.d{background:#e7c57c26;color:#f3d58f}
#hzGame .sess{display:flex;justify-content:space-between;margin-top:8px;font-size:11px;color:#8fa6bc}#hzGame .sess b{color:#eef5fc;font-weight:600}
#hzGame .rvbtn{margin-top:10px;width:100%;padding:8px;border-radius:10px;border:1px solid #e7c57c55;background:#e7c57c14;color:#f3d58f;font:600 11px system-ui;letter-spacing:.08em;cursor:pointer}
#hzReview{position:fixed;inset:0;z-index:10050;display:none;align-items:center;justify-content:center;background:#050a12cc}#hzReview.on{display:flex}
#hzReview .card{width:min(420px,92vw);max-height:84vh;overflow:auto;background:linear-gradient(160deg,#0f1a2a,#080e17);border:1px solid #e7c57c44;border-radius:18px;padding:22px;color:#eef5fc;font:14px/1.5 system-ui}
#hzReview h2{margin:0 0 4px;font-size:11px;letter-spacing:.18em;color:#e7c57c;font-weight:700}#hzReview .big{font-size:34px;font-weight:700;margin:6px 0}#hzReview p{margin:6px 0;color:#c9d6e3}
#hzReview .nav{display:flex;justify-content:space-between;margin-top:18px}#hzReview button{background:#ffffff12;color:#eef5fc;border:0;border-radius:10px;padding:10px 16px;font:600 13px system-ui;cursor:pointer}#hzReview button.p{background:#e7c57c;color:#1a1305}
#hzReview .dots{display:flex;gap:5px;justify-content:center;margin-top:12px}#hzReview .dots i{width:6px;height:6px;border-radius:50%;background:#ffffff22}#hzReview .dots i.on{background:#e7c57c}
#hzReview .rw{display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid #ffffff10;font-size:13px}#hzReview .g{color:#3ee6a0}#hzReview .r{color:#ff6b7d}
#hzLooks{position:fixed;inset:0;z-index:10050;display:none;align-items:center;justify-content:center;background:#050a12b0}#hzLooks.on{display:flex}
#hzLooks .card{width:min(380px,92vw);max-height:86vh;overflow:auto;background:linear-gradient(160deg,#0f1a2a,#080e17);border:1px solid #e7c57c44;border-radius:18px;padding:18px;color:#eef5fc;font:14px/1.4 system-ui}
#hzLooks h2{margin:0 0 10px;font-size:11px;letter-spacing:.18em;color:#e7c57c}#hzLooks button{display:block;width:100%;text-align:left;margin-top:8px;padding:11px 13px;border-radius:12px;border:1px solid #ffffff18;background:#ffffff0a;color:#eef5fc;font:inherit;cursor:pointer}
#hzLooks button.on{border-color:#e7c57c;background:#e7c57c1a}#hzLooks button b{display:block;font-size:14px}#hzLooks button span{font-size:12px;color:#9fb2c6}#hzLooks small{display:block;margin-top:12px;color:#8fa6bc}
#hzLookBtn{position:fixed;z-index:12;left:18px;bottom:18px;padding:9px 16px;border-radius:99px;border:1px solid #e7c57c66;background:#0b1420dd;color:#f3d58f;font:700 12px system-ui;letter-spacing:.1em;cursor:pointer}
body.hz-quiet #hzLookBtn,body.mobile-ui #hzLookBtn{display:none}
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
    { const d = t?.live_r ?? 0; glowEl.className = isInside() || !t ? '' : d > 0 ? 'g' : d < 0 ? 'r' : ''; }
    if (bar.hidden) return;
    const dir = t.side === 'BUY' ? 1 : -1, pips = price == null ? null : (price - t.entry) * dir / PIP, safe = t.status === 'TP1' || t.risk_free;
    bar.replaceChildren();
    el(bar, 'span', 's ' + (dir > 0 ? 'g' : 'r'), t.side + ' ' + (t.symbol || 'GOLD'));
    const lr = t.live_r, open = data.game.trades.filter(q => q.status === 'OPEN').length;
    el(bar, 'span', lr > 0 ? 'g' : lr < 0 ? 'r' : '', lr == null ? '…' : (lr > 0 ? '+' : '') + lr.toFixed(2) + 'R');
    el(bar, 'small', '', open > 1 ? open + ' open' : markNote(t));
  }
  const moment = el(document.body, 'div'); moment.id = 'hzMoment';
  const mBox = el(moment, 'div'), mTitle = el(mBox, 'b'), mSub = el(mBox, 'span');

  let goalsOpen = false, data = null, price = null, known = null, busy = false, quoteBusy = false;
  const queue = []; let showing = false;
  let announce = function(title, sub, tone) { queue.push([title, sub, tone]); if (!showing) next(); };
  function next() {
    const n = queue.shift(); showing = !!n; if (!n) return;
    mTitle.textContent = n[0]; mSub.textContent = n[1]; moment.className = '';
    void moment.offsetWidth; moment.className = 'on ' + n[2];
    setTimeout(() => { moment.className = ''; next(); }, 4700);
  }

  function milestones(g) {
    let lv = 0; while (lv + 1 < LEVELS.length && g.r >= LEVELS[lv + 1][1]) lv++;
    let seen = null; try { seen = localStorage.getItem('hazway.auto.level'); localStorage.setItem('hazway.auto.level', String(lv)); } catch {}
    if (seen !== null && lv > Number(seen)) announce('LEVEL UP', 'You reached ' + LEVELS[lv][0], 'win');
    const key = g.streak >= 3 ? 'w' + g.streak : '';
    let last = null; try { last = localStorage.getItem('hazway.auto.streak'); if (key !== last) localStorage.setItem('hazway.auto.streak', key); } catch {}
    if (key && key !== last && g.streak % 1 === 0 && [3, 5, 8, 10].includes(g.streak)) announce(g.streak + ' WINS IN A ROW', 'Nice run', 'win');
  }
  function detect(trades) {
    const now = new Map(trades.map(t => [t.id, t]));
    if (known) for (const t of trades) {
      const old = known.get(t.id), who = t.side + ' ' + (t.symbol || 'GOLD') + ' · ' + (t.setup || '');
      if (!old) { if (t.status === 'OPEN') announce('NEW TRADE', who, 'even'); continue; }
      if (old.status !== t.status) {
        if (t.status === 'TP1') announce('TP1 HIT', who, 'win');
        else if (CLOSED[t.status]) closedMoment(t, who);
      } else if (t.status === 'OPEN' && t.risk_free && !old.risk_free) announce('+80 PIPS', 'Stop to entry · ' + who, 'even');
    }
    known = now;
  }


  // The team reacts to every closed trade. Plain lines, picked from the trade id so they don't repeat in a row.
  const LINES = {
    win: ['Manager: banked. Clean trade.', 'Risk: the stop was never close.', 'Coach: logged for the Sunday review.', 'Analyst: setup played out as scored.'],
    loss: ['Risk: loss held to plan.', 'Manager: the stop did its job.', 'Coach: will go through it on Sunday.', 'Analyst: one loss is inside the backtest.'],
    even: ['Manager: out at entry, nothing lost.', 'Risk: protected the account.', 'Coach: noted.']
  };
  function closedMoment(t, who) {
    let tone = CLOSED[t.status][1], title = CLOSED[t.status][0];
    if (t.status === 'EOD') { tone = t.r > 0.05 ? 'win' : t.r < -0.05 ? 'loss' : 'even'; title = 'DAY-END EXIT ' + (t.r > 0 ? '+' : '') + (t.r ?? 0).toFixed(1) + 'R'; }
    const pick = LINES[tone][Number(t.id) % LINES[tone].length];
    const g = data?.game; let extra = '';
    if (tone === 'loss' && g && g.streak <= -2) extra = ' · Risk: ' + Math.abs(g.streak) + ' stops in a row, stepping back is fine';
    announce(title, who + ' · ' + pick + extra, tone);
  }

  // Weekly review, stepped through in the city. Uses what the desk already knows plus /api/review.
  const rvRoot = el(document.body, 'div'); rvRoot.id = 'hzReview'; rvRoot.onclick = e => { if (e.target === rvRoot) rvRoot.classList.remove('on'); };
  async function openReview() {
    let rv = null; try { rv = await (await fetch('/api/review', { cache: 'no-store', signal: AbortSignal.timeout(8000) })).json(); } catch {}
    const g = data?.game; if (!g) return; const sg = v => (v > 0 ? '+' : '') + v.toFixed(1) + 'R';
    const slides = [];
    slides.push(c => { el(c, 'h2', '', 'YOUR WEEK'); el(c, 'div', 'big ' + (g.week.r > 0 ? 'g' : g.week.r < 0 ? 'r' : ''), sg(g.week.r));
      el(c, 'p', '', g.week.n + (g.week.n === 1 ? ' trade' : ' trades') + ' closed' + (g.week.n ? ' · best ' + sg(g.week.best) + ' · worst ' + sg(g.week.worst) : '') + '.');
      const w = data.risk; if (w && w.week_limit_r) el(c, 'p', '', 'Weekly loss limit: ' + Math.max(0, w.week_limit_r + Math.min(0, w.week_r)).toFixed(1) + 'R left.'); });
    if (rv?.rows?.length) slides.push(c => { el(c, 'h2', '', 'EACH STRATEGY VS ITS BACKTEST');
      for (const r of rv.rows) { const row = el(c, 'div', 'rw'); el(row, 'span', '', r.name); el(row, 'span', r.week_R > 0 ? 'g' : r.week_R < 0 ? 'r' : '', r.week_trades + ' trades · ' + sg(r.week_R)); }
      const f = rv.rows.filter(r => r.state === 'flag'); el(c, 'p', '', f.length ? f.map(r => r.name + ': ' + r.verdict).join(' ') : 'Nothing is outside what the backtest allows.'); });
    if (g.ghost && g.ghost.n) slides.push(c => { el(c, 'h2', '', 'REAL VS BACKTEST, THIS MONTH'); el(c, 'div', 'big', sg(g.ghost.actual));
      el(c, 'p', '', 'The backtest says the same ' + g.ghost.n + ' trades should have made ' + sg(g.ghost.expected) + ', after spread. ' + (g.ghost.n < 20 ? 'That is too few trades to read much into.' : g.ghost.actual >= g.ghost.expected ? 'You are at or above the backtest.' : 'You are behind the backtest. Check spreads and fills.')); });
    const sp = data.health?.spread; if (sp) slides.push(c => { el(c, 'h2', '', 'WHAT GOLD COST YOU'); el(c, 'div', 'big', (sp.median * 100).toFixed(0) + 'c');
      el(c, 'p', '', 'Typical spread over the last 7 days. The worst 5% was ' + (sp.p95 * 100).toFixed(0) + 'c and the widest ' + (sp.max * 100).toFixed(0) + 'c. The backtest assumed 30 to 60c.'); });
    slides.push(c => { el(c, 'h2', '', 'GOALS'); const all = [...g.goals.weekly]; for (const x of all) { const row = el(c, 'div', 'rw'); el(row, 'span', '', x.label); el(row, 'span', x.done ? 'g' : '', x.done ? 'done' : 'not yet'); }
      el(c, 'p', '', g.goals.badges.filter(b => b.done).length + ' of ' + g.goals.badges.length + ' badges earned.'); const a = el(c, 'p'); const l = el(a, 'a', '', 'Took vs skipped trades'); l.href = '/skipped'; l.style.color = '#f3d58f'; });
    let i = 0;
    const draw = () => { rvRoot.replaceChildren(); const card = el(rvRoot, 'div', 'card'); slides[i](card);
      const dots = el(card, 'div', 'dots'); slides.forEach((_, k) => el(dots, 'i', k === i ? 'on' : ''));
      const nav = el(card, 'div', 'nav'); const back = el(nav, 'button', '', i ? 'Back' : 'Close'); back.onclick = () => { if (i) { i--; draw(); } else rvRoot.classList.remove('on'); };
      const nx = el(nav, 'button', 'p', i < slides.length - 1 ? 'Next' : 'Done'); nx.onclick = () => { if (i < slides.length - 1) { i++; draw(); } else rvRoot.classList.remove('on'); }; };
    draw(); rvRoot.classList.add('on');
  }

  let lastSession = null;
  function goalMoments(g) {
    const uk = new Date(Date.now() + 0), dayKey = uk.toISOString().slice(0, 10), wkKey = (() => { const d = new Date(uk); d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7)); return d.toISOString().slice(0, 10); })();
    let seen = {}; try { seen = JSON.parse(localStorage.getItem('hazway.auto.goals') || '{}'); } catch {}
    const first = Object.keys(seen).length === 0 && !localStorage.getItem('hazway.auto.goals.init');
    const keys = [];
    for (const x of g.goals?.daily || []) if (x.done && x.id === 'trade') keys.push(['d' + dayKey + x.id, 'GOAL DONE', x.label]);
    for (const x of g.goals?.weekly || []) if (x.done && (x.id === 'green' || x.id === 'five')) keys.push(['w' + wkKey + x.id, 'WEEKLY GOAL', x.label]);
    for (const b of g.goals?.badges || []) if (b.done) keys.push(['b' + b.id, 'BADGE EARNED', b.label]);
    for (const [k, t, sub] of keys) if (!seen[k]) { seen[k] = 1; if (!first) announce(t, sub, 'win'); }
    try { localStorage.setItem('hazway.auto.goals', JSON.stringify(seen)); localStorage.setItem('hazway.auto.goals.init', '1'); } catch {}
    const sid = g.session?.id;
    if (sid && lastSession && sid !== lastSession && sid !== 'quiet') announce(g.session.name.toUpperCase() + ' SESSION', 'The market is moving into ' + g.session.name, 'even');
    if (sid) lastSession = sid;
  }

  const markNote=t=>!Number.isFinite(t.live_r)?'Mark unavailable':!Number.isFinite(t.mark_at)||t.mark_at>Date.now()/1000?'Recorded mark · time unknown':Date.now()/1000-t.mark_at>300?'Recorded mark · stale':'Recorded paper mark';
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
    if (g.session) {
      const s2 = el(body, 'div', 'sess'), left = (g.session.until - new Date().getUTCHours() + 24) % 24;
      el(s2, 'b', '', g.session.name); el(s2, 'span', '', g.session.id === 'quiet' ? 'low activity' : 'changes in about ' + (left || 24) + 'h');
    }
    if (g.goals) {
      const done = [...g.goals.daily, ...g.goals.weekly].filter(x => x.done).length, tot = g.goals.daily.length + g.goals.weekly.length;
      const dt2 = el(body, 'details'); dt2.open = goalsOpen; dt2.ontoggle = () => { goalsOpen = dt2.open; };
      el(dt2, 'summary', '', 'GOALS · ' + done + '/' + tot + ' · ' + g.goals.badges.filter(b => b.done).length + ' badges');
      const grp = (title, list) => { el(dt2, 'small', '', title).style.cssText = 'display:block;margin-top:8px';
        for (const x of list) { const r = el(dt2, 'div', 'goal' + (x.done ? ' d' : '')); el(r, 'i', '', x.done ? '✓' : '○'); el(r, 'span', '', x.label); if (x.of) el(r, 'em', '', x.progress + '/' + x.of); } };
      grp('Today', g.goals.daily); grp('This week', g.goals.weekly);
      const bd = el(dt2, 'div', 'badges'); for (const b of g.goals.badges) el(bd, 'span', b.done ? 'd' : '', b.label);
    }
    const wk = g.week;
    if (wk && wk.n) { const n = el(body, 'div', 'note'); el(n, 'b', '', 'This week ' + (wk.r > 0 ? '+' : '') + wk.r.toFixed(1) + 'R'); n.append(' · ' + wk.n + (wk.n === 1 ? ' trade' : ' trades') + ' · best ' + (wk.best > 0 ? '+' : '') + wk.best.toFixed(1) + 'R · worst ' + wk.worst.toFixed(1) + 'R'); }
    const hl = data.health; hdot.className = 'dot2 ' + (hl ? hl.state : '');
    if (hl?.state === 'stale') el(body, 'div', 'warn', 'Prices are stale' + (hl.age_s != null ? ' (' + Math.round(hl.age_s / 60) + ' min)' : '') + '. Trades are not being tracked right now.');
    if (hl?.waiting) { const n = el(body, 'div', 'note'); el(n, 'b', '', hl.waiting + (hl.waiting === 1 ? ' limit order' : ' limit orders')); n.append(' waiting for a pullback'); }
    if (g.month?.length) { const n = el(body, 'div', 'note'); el(n, 'b', '', 'This month '); n.append(g.month.map(m => m.name + ' ' + (m.r > 0 ? '+' : '') + m.r.toFixed(1) + 'R').join(' · ')); }
    const gh = g.ghost;
    if (gh && gh.n >= 3) {
      const mx = Math.max(Math.abs(gh.actual), Math.abs(gh.expected), .5), bw = v => Math.max(3, Math.abs(v) / mx * 100) + '%';
      const m2 = el(body, 'div', 'meter'); const row = el(m2, 'div', 'row'); el(row, 'small', '', 'This month vs backtest');
      el(row, 'small', '', gh.n + ' trades');
      const mkBar = (label, v, color) => { const r2 = el(m2, 'div', 'row'); r2.style.marginTop = '5px'; el(r2, 'small', '', label); el(r2, 'small', v >= 0 ? 'g' : 'r', (v > 0 ? '+' : '') + v.toFixed(1) + 'R'); const b2 = el(el(m2, 'div', 'bar'), 'i'); b2.style.width = bw(v); b2.style.background = color; };
      mkBar('Real', gh.actual, gh.actual >= gh.expected ? '#3ee6a0' : '#f3d58f'); mkBar('Backtest says', gh.expected, '#7f93a8');
    }
    const rv = el(body, 'button', 'rvbtn', 'Weekly review'); rv.onclick = () => openReview();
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
    if (lead && lead.trades >= 3) { const n = el(body, 'div', 'note'); n.append('Top strategy '); el(n, 'b', '', lead.agent); n.append(' · ' + (lead.r > 0 ? '+' : '') + lead.r.toFixed(1) + 'R'); }
    const t = openTrade(), box = el(body, 'div', 'trade');
    if (!t) { el(box, 'small', '', 'No trade open. Hazway Auto is scanning.'); return; }
    const dir = t.side === 'BUY' ? 1 : -1, top = el(box, 'div', 'top');
    el(top, 'span', 'side ' + (dir > 0 ? 'g' : 'r'), t.side + ' ' + (t.symbol || 'XAUUSD'));
    const pips = price == null ? null : (price - t.entry) * dir / PIP;
    el(top, 'span', 'pips ' + (t.live_r > 0 ? 'g' : t.live_r < 0 ? 'r' : ''), t.live_r == null ? '…' : (t.live_r > 0 ? '+' : '') + t.live_r.toFixed(2) + 'R');
    if (t.entry == null) { el(box, 'small', '', t.setup + '. Sign in to see the levels.'); return; }
    const stop=t.trail_stop??t.sl, partial=t.exit_plan?.partial;
    const targets=partial?.targets?.filter(q=>!q.filled&&Number.isFinite(q.price))||[];
    const levels=[{p:stop,label:'Current SL',cls:'stop'},{p:t.entry,label:'Entry'},...targets.map(q=>({p:q.price,label:'TP '+q.r+'R'}))];
    if(!partial&&Number.isFinite(t.tp2))levels.push({p:t.tp2,label:'Target'});
    const valid=levels.filter(v=>Number.isFinite(v.p));
    const current=Number.isFinite(t.now)&&Number.isFinite(t.quote_at)&&Date.now()/1000-t.quote_at<=300&&t.quote_at<=Date.now()/1000?t.now:null;
    const vals=valid.map(v=>v.p).concat(current==null?[]:[current]);
    const lo=Math.min(...vals),hi=Math.max(...vals),at=p=>5+90*(p-lo)/(hi-lo||1);
    const track=el(box,'div','track');
    for(const v of valid){const m=el(track,'i','mark '+(v.cls||''));m.style.left=at(v.p)+'%';el(m,'em','',v.label);}
    if(current!=null){const d=el(track,'i','dot '+((current-t.entry)*dir>=0?'g':'r'));d.style.left=at(current)+'%';}
    el(box,'div','state',markNote(t)+(current==null?' · quote unavailable':' · '+t.quote_basis+' quote'));
    if(partial)el(box,'small','',Math.round(partial.remaining*100)+'% remaining · '+partial.realized_r.toFixed(2)+'R banked'+(partial.be_after_tp1?' · BE floor after TP1':''));
    else if(!Number.isFinite(t.tp2))el(box,'small','','No fixed TP · stored stop / rule exit');
  }

  async function poll() {
    if (busy || document.hidden) return; busy = true;
    try {
      const r = await fetch('/api/city/desk', { cache: 'no-store', signal: AbortSignal.timeout(10000) });
      if (!r.ok) throw Error();
      data = await r.json(); if (data.game) { detect(data.game.trades); milestones(data.game); goalMoments(data.game); }
    } catch {} finally { busy = false; }
    render();
  }
  async function quote() {
    if (quoteBusy || document.hidden) return;
    const t=openTrade();price = Number.isFinite(t?.now)&&Number.isFinite(t.quote_at)&&Date.now()/1000-t.quote_at<=300&&t.quote_at<=Date.now()/1000?t.now:null;               // each trade carries its own market's price
    render(); spireSync();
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

  // The Spire: a tower of light over the plaza. Its tiers are your city level, its colour is your mood,
  // and an open trade climbs it from stop to target. Drawn with a handful of additive meshes.
  const H = 46, spire = new T.Group(); spire.visible = false; scene.add(spire);
  const glowMat = (c, o) => new T.MeshBasicMaterial({ color: c, transparent: true, opacity: o, depthWrite: false, blending: T.AdditiveBlending, toneMapped: false, fog: false });
  const core = new T.Mesh(new T.CylinderGeometry(.32, .32, H, 10, 1, true), glowMat(0xf3d58f, .5)); core.position.y = H / 2; spire.add(core);
  const halo = new T.Mesh(new T.CylinderGeometry(1.1, 1.1, H, 12, 1, true), glowMat(0xf3d58f, .08)); halo.position.y = H / 2; spire.add(halo);
  const tiers = LEVELS.map((_, i) => { const m = new T.Mesh(new T.TorusGeometry(2.6 + i * .5, .14, 6, 44), glowMat(0xf3d58f, .85)); m.rotation.x = Math.PI / 2; m.position.y = 2 + i * 2.4; spire.add(m); return m; });
  const marks = {}; for (const [k, c] of [['sl', 0xff6b7d], ['entry', 0xffffff], ['tp1', 0x7fe9b8], ['tp2', 0x3ee6a0]]) { const m = new T.Mesh(new T.TorusGeometry(1.9, .1, 6, 36), glowMat(c, .9)); m.rotation.x = Math.PI / 2; m.visible = false; spire.add(m); marks[k] = m; }
  const orb = new T.Mesh(new T.SphereGeometry(.9, 14, 10), glowMat(0xffffff, .95)); orb.visible = false; spire.add(orb);
  const pulse = new T.Mesh(new T.TorusGeometry(3, .2, 6, 48), glowMat(0x3ee6a0, 0)); pulse.rotation.x = Math.PI / 2; spire.add(pulse);
  const MOOD = { hot: 0xffd36a, warm: 0xf3d58f, calm: 0x9fc4e8, cold: 0xff8a6b, locked: 0x8a2a36 };
  const SESS = { asia: 0xb7a3ff, london: 0xffd88a, overlap: 0xffffff, newyork: 0x8fd0ff, quiet: 0x8fa6bc };
  let spireY = 40, placedFor = -1, orbY = 0, orbTo = 0, pulseT = 0, pulseAt = 0, loopOn = false;
  function place() {
    const box = new T.Box3(), b2 = new T.Box3(); let top = 0;
    scene.traverse(o => {
      if (!o.isMesh || o.parent === spire || spire.children.includes(o)) return;
      try { b2.setFromObject(o); if (b2.isEmpty()) return; const cx = (b2.min.x + b2.max.x) / 2, cz = (b2.min.z + b2.max.z) / 2; if (Math.hypot(cx, cz) < 38 && b2.max.y < 160) top = Math.max(top, b2.max.y); } catch {}
    });
    spireY = Math.max(24, Math.min(90, top + 6)); spire.position.set(0, spireY, 0); placedFor = scene.children.length;
  }
  function level() { const r = data?.game?.r ?? 0; let i = 0; while (i + 1 < LEVELS.length && r >= LEVELS[i + 1][1]) i++; return i; }
  function mood() {
    const g = data?.game, rk = data?.risk; if (!g) return 'calm';
    if (rk?.state === 'locked') return 'locked';
    if (g.streak >= 3) return 'hot'; if (g.streak <= -2 || rk?.state === 'warning') return 'cold';
    return (g.week?.r ?? 0) > 0 || (g.r ?? 0) > 0 ? 'warm' : 'calm';
  }
  function spireSync() {
    const show = !!data?.game && !isInside(); spire.visible = show; if (!show) return;
    if (placedFor !== scene.children.length) place();
    const col = MOOD[mood()], lv = level(), sess = SESS[data.game.session?.id] ?? 0xffffff;
    core.material.color.set(col); halo.material.color.set(col); core.material.opacity = mood() === 'locked' ? .22 : mood() === 'hot' ? .8 : .5;
    tiers.forEach((m, i) => { m.visible = i <= lv; m.material.color.set(i === lv ? sess : col); m.material.opacity = i === lv ? 1 : .7; });
    const t = openTrade(); const k = (p) => 4 + (H - 8) * Math.max(0, Math.min(1, p));
    if (t && Number.isFinite(t.sl) && Number.isFinite(t.tp2) && t.tp2!==t.sl && t.entry != null) {
      const dir = t.side === 'BUY' ? 1 : -1, span = (t.tp2 - t.sl) * dir, at = p => (p - t.sl) * dir / span;
      const safe = t.status === 'TP1' || t.risk_free;
      marks.sl.position.y = k(0); marks.entry.position.y = k(at(t.entry)); marks.tp1.position.y = k(at(t.tp1)); marks.tp2.position.y = k(1);
      marks.sl.material.color.set(safe ? 0xf3d58f : 0xff6b7d); for (const m of Object.values(marks)) m.visible = true;
      const f = price == null ? at(t.entry) : at(price); orbTo = k(f);
      const up = price == null ? 0 : (price - t.entry) * dir; orb.material.color.set(up > 0 ? 0x3ee6a0 : up < 0 ? 0xff6b7d : 0xffffff); orb.visible = price!=null;
      if (!loopOn) { orbY = orbTo; }
    } else { for (const m of Object.values(marks)) m.visible = false; orb.visible = false; }
    markDirty(); startLoop();
  }
  function burst(color) { pulse.material.color.set(color); pulseT = 1; pulseAt = performance.now(); startLoop(); }
  function startLoop() {
    if (loopOn) return; loopOn = true; let prev = 0;
    const tick = now => {
      if (!spire.visible) { loopOn = false; return; }
      if (now - prev > 33) {
        prev = now; let moving = false;
        if (orb.visible && Math.abs(orbTo - orbY) > .02) { orbY += (orbTo - orbY) * .12; moving = true; } orb.position.y = orbY;
        if (pulseT > 0) { const p = Math.min(1, (now - pulseAt) / 1600); pulse.scale.setScalar(1 + p * 5); pulse.position.y = 2 + level() * 2.4 + p * 14; pulse.material.opacity = (1 - p) * .8; moving = true; if (p >= 1) { pulseT = 0; pulse.material.opacity = 0; } }
        if (moving) markDirty(); else { loopOn = false; return; }
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }
  const announce0 = announce; announce = (t, sub, tone) => { announce0(t, sub, tone); if (tone === 'win') burst(0x3ee6a0); else if (tone === 'loss') burst(0xff6b7d); };
  setInterval(spireSync, 1000);

  // Looks: try the city a different way. Camera height and distance, light and colour mood. Nothing else changes.
  const LOOKS = [
    ['Default', 'The city as it is', 185, 108, 'auto', ''],
    ['High map', 'Almost straight down, like a strategy game', 50, 260, 'day', 'saturate(1.1)'],
    ['Street level', 'Low and close, like you are in it', 120, 16, 'dusk', 'contrast(1.08) saturate(1.15)'],
    ['Neon night', 'Dark, vivid and glowing', 160, 80, 'night', 'saturate(1.45) contrast(1.12) hue-rotate(-8deg)'],
    ['Golden hour', 'Warm low sun', 200, 60, 'dusk', 'sepia(.18) saturate(1.25)'],
    ['Cold blue', 'Cool, calm and clinical', 190, 120, 'night', 'hue-rotate(28deg) saturate(.95) brightness(1.06)'],
    ['Close and cinematic', 'Tighter, like a film shot', 105, 48, 'dusk', 'contrast(1.1) saturate(1.2)']
  ];
  const bigCanvas = () => [...document.querySelectorAll('canvas')].sort((a, b) => b.width * b.height - a.width * a.height)[0];
  function setLighting(mode) {
    if (mode === 'auto') return; // leave the user's own lighting choice alone
    const btn = [...document.querySelectorAll('button')].find(b => /^Lighting:/.test(b.textContent));
    for (let k = 0; btn && k < 4 && btn.textContent.replace('Lighting: ', '') !== mode; k++) btn.click();
  }
  function applyLook(i, save = true) {
    const L = LOOKS[i] || LOOKS[0]; const c = bigCanvas();
    if (c) c.style.filter = L[5] || '';
    if (window.__hzSetView) window.__hzSetView(L[2], L[3]);
    if (i) setLighting(L[4]);
    if (save) try { localStorage.setItem('hazway.city.look', String(i)); } catch {}
    markDirty();
  }
  const lkRoot = el(document.body, 'div'); lkRoot.id = 'hzLooks';
  lkRoot.onclick = e => { if (e.target === lkRoot) lkRoot.classList.remove('on'); };
  function openLooks() {
    lkRoot.replaceChildren(); const card = el(lkRoot, 'div', 'card'); el(card, 'h2', '', 'CHOOSE A LOOK');
    let cur = 0; try { cur = Number(localStorage.getItem('hazway.city.look') || 0); } catch {}
    LOOKS.forEach((L, i) => { const b = el(card, 'button', i === cur ? 'on' : '', ''); el(b, 'b', '', L[0]); el(b, 'span', '', L[1]); b.onclick = () => { applyLook(i); lkRoot.classList.remove('on'); }; });
    el(card, 'small', '', 'Pick one and look at the city. You can come back and change it any time.');
    lkRoot.classList.add('on');
  }
  const lkBtn = el(document.body, 'button', '', 'Look'); lkBtn.id = 'hzLookBtn'; lkBtn.onclick = openLooks;
  setTimeout(() => { let v = 0; try { v = Number(localStorage.getItem('hazway.city.look') || 0); } catch {} if (v) applyLook(v, false); }, 3500);

  // Phone: the extra shortcuts live in the menu instead of on the screen.
  const menu = document.getElementById('mobile-menu');
  if (menu) new MutationObserver(() => {
    if (menu.querySelector('.hzmore') || ![...menu.querySelectorAll('h3')].some(h => h.textContent === 'Workspace')) return;
    const h = el(menu, 'h3', '', 'More'), grid = el(menu, 'div', 'mm-grid hzmore');
    const act = (label, id) => { const b = el(grid, 'button', '', label); b.onclick = () => { menu.close(); document.getElementById(id)?.click(); }; };
    const q = el(grid, 'button', '', 'Quiet view'); q.onclick = () => { menu.close(); document.body.classList.add('hz-quiet'); }; act('Trading desk', 'hz-desk-chip'); const lb = el(grid, 'button', '', 'Look of the city'); lb.onclick = () => { menu.close(); openLooks(); }; const rb = el(grid, 'button', '', 'Weekly review'); rb.onclick = () => { menu.close(); openReview(); }; act('Spotify', 'room-music-toggle');
    for (const [label, href] of [['Hazway Auto', '/scanner'], ['Took vs skipped', '/skipped'], ['Review', '/review']]) { const a = el(grid, 'a', '', label); a.href = href; }
  }).observe(menu, { childList: true });
}
