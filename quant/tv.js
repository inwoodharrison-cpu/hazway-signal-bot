/* The workspace around the chart: toolbars, watchlist, indicators, layouts, alerts, profiles, screener, export. */
const TV = (() => {
  const h = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }, keep = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { } };
  const P = load('hzTv', { theme: 'dark', volume: true, vp: '', patterns: false, watch: true, sync: true, custom: [], types: {} });
  const saveP = () => keep('hzTv', P);
  const NAMES = () => Object.keys(MK);

  /* ── prices: one store per market and base size, updated in place ── */
  const RAW = {}, PENDING = {}, ticksRaw = {};
  const parse = tx => { const d = { t: [], o: [], h: [], l: [], c: [], v: [] }; for (const L of tx.split('\n').slice(1)) { const q = L.split(','); if (q.length < 5) continue; d.t.push(+q[0]); d.o.push(+q[1]); d.h.push(+q[2]); d.l.push(+q[3]); d.c.push(+q[4]); d.v.push(+q[5] || 0); } return d; };
  async function raw(sym, res) {
    const k = sym + ':' + res; if (RAW[k]) return RAW[k];
    return PENDING[k] ||= (async () => { try { const r = await fetch(`data/${sym === GOLD && res < 60 ? 'xau' + res : sym + '_' + res}.csv`); if (!r.ok) throw new Error(`Prices for ${MK[sym].name} did not load. Try again in a moment.`); return RAW[k] = parse(await r.text()); } finally { delete PENDING[k]; } })();
  }
  const resOf = tf => tf >= 1440 ? 1440 : tf % 60 === 0 ? 60 : tf % 15 === 0 ? 15 : tf % 5 === 0 ? 5 : 1;
  function aggregate(b, tf) { const r = HQ.aggregate(b, tf); let from = 0; r.v = r.last.map(last => { let s = 0; for (; from <= last; from++) s += b.v?.[from] || 0; return s; }); return r; }
  const SPECIAL = { '1T': { ticks: 1 }, '10T': { ticks: 10 }, '100T': { ticks: 100 }, '1000T': { ticks: 1000 }, '1s': { secs: 1 }, '5s': { secs: 5 }, '10s': { secs: 10 }, '15s': { secs: 15 }, '30s': { secs: 30 } };
  const special = tf => tf < 1 ? SPECIAL[tfName(tf)] : null;
  async function ticks(sym) { const have = ticksRaw[sym] ||= []; const r = await fetch(`ticks?sym=${sym}&since=${have.length ? have[have.length - 1][0] : 0}`); if (r.ok) have.push(...(await r.json()).rows); if (have.length > 30000) have.splice(0, have.length - 30000); return have; }
  series = async function (sym, tf) {
    const key = sym + ':' + tf; if (cacheS[key]) return cacheS[key];
    if (MK[sym].spreadOf) return cacheS[key] = await spread(MK[sym].spreadOf, tf);
    if (special(tf)) { const d = Types.group(await ticks(sym), special(tf)); if (!d.t.length) throw new Error('No ticks in the last hour. The market is probably closed.'); return cacheS[key] = d; }
    const res = resOf(tf), b = await raw(sym, res);
    return cacheS[key] = tf === res ? { ...b } : aggregate(b, tf);
  };
  async function spread([a, op, b], tf) {
    const [x, y] = await Promise.all([series(a, tf), series(b, tf)]), at = new Map(y.t.map((t, i) => [t, i])), d = { t: [], o: [], h: [], l: [], c: [], v: [] }, f = op === '/' ? (p, q) => p / q : (p, q) => p - q;
    x.t.forEach((t, i) => { const j = at.get(t); if (j == null) return; const o = f(x.o[i], y.o[j]), c = f(x.c[i], y.c[j]), u = f(x.h[i], y.h[j]), v = f(x.l[i], y.l[j]); d.t.push(t); d.o.push(o); d.c.push(c); d.h.push(Math.max(o, c, Math.min(u, v) > 0 || op === '-' ? Math.max(o, c) : o)); d.l.push(Math.min(o, c)); d.v.push(0); });
    if (d.t.length < 30) throw new Error('Those two markets do not overlap enough on this timeframe');
    return d;
  }
  function addSpread(a, op, b) { const id = `${a}${op}${b}`; if (!MK[id]) { MK[id] = { name: id, dg: op === '/' ? 4 : 2, tick: op === '/' ? .0001 : .01, spread: 0, spreadOf: [a, op, b] }; $('#sym').add(new Option(id, id)); } setSym(id).catch(e => toast(e.message)); }

  let lastBarSeen = {};
  async function live() {
    if (document.hidden || Rep.on) return;
    const done = new Set(); let grew = false, changed = false;
    for (const c of cells) {
      if (MK[c.sym].spreadOf) continue;
      if (special(c.tf)) { const n = (ticksRaw[c.sym] || []).length; await ticks(c.sym); if (ticksRaw[c.sym].length !== n) { delete cacheS[c.sym + ':' + c.tf]; changed = true; } continue; }
      const res = resOf(c.tf), k = c.sym + ':' + res, d = RAW[k]; if (done.has(k) || !d?.t.length) continue; done.add(k);
      const r = await fetch(`live?sym=${c.sym}&res=${res}&since=${d.t[d.t.length - 1]}`); if (!r.ok) continue;
      for (const [t, o, hi, lo, cl, v] of (await r.json()).rows) {
        let i = d.t.length - 1; if (t < d.t[i]) continue;
        if (t > d.t[i]) { i++; grew = true; } else if (d.c[i] === cl && d.h[i] === hi && d.l[i] === lo) continue;
        d.t[i] = t; d.o[i] = o; d.h[i] = hi; d.l[i] = lo; d.c[i] = cl; d.v[i] = v; changed = true;
      }
      if (changed) for (const key in cacheS) if (key.startsWith(c.sym + ':')) delete cacheS[key];
    }
    if (!changed) return;
    if (grew) { ver++; for (const c of cells) { await drawCell(c); for (const id of c.scripts) { const s = S.scripts.find(x => x.id === id); if (!s) continue; await rerun(s, c).catch(() => { }); scriptAlerts(s, c); } } }
    else for (const c of cells) await drawCell(c);
    checkAlerts();
  }

  /* ── drawing each cell: chart types, hidden studies on rebuilt candles ── */
  const typeOf = () => P.types.main || 'candles';
  const baseDraw = drawCell;
  drawCell = async function (c) {
    await baseDraw(c);
    const type = typeOf(), ch = c.chart;
    if (Types.RECAST.includes(type)) { const d = await series(c.sym, c.tf); ch.setData(Types.transform(d, type, P.box?.[c.sym]), c.tf); ch.end = null; ch.scripts = []; ch.paint(); legend(c, null); }
  };
  const chartDraw = Chart.prototype.draw;
  Chart.prototype.draw = function () {
    const type = typeOf(), own = Types.OWN.includes(type), keepC = [K.up, K.dn];
    this.type = ['hollow', 'bars', 'line', 'area', 'heikin'].includes(type) ? type : own ? 'own' : 'candles';
    if (own) K.up = K.dn = 'rgba(0,0,0,0)';
    try { chartDraw.call(this); } finally { [K.up, K.dn] = keepC; }
    if (!this.d || !this.sc) return;
    if (own) { Types.paint(this, type); this.tag(this.d.c[this.n - 1], this.d.c[this.n - 1] >= this.d.o[this.n - 1] ? K.up : K.dn, '#fff'); }
    if (P.vp) profile(this); if (P.patterns) patterns(this);
  };
  function volume(ch) {
    const d = ch.d; if (!P.volume || !d?.v || !ch.sc) return; const [a, b] = ch.range(); let mx = 0; for (let i = a; i <= b; i++) mx = Math.max(mx, d.v[i] || 0); if (!mx) return;
    const x = ch.x, H = ch.sc.h * .16; x.save(); x.globalAlpha = .32; for (let i = a; i <= b && i < ch.n; i++) { x.fillStyle = d.c[i] >= d.o[i] ? '#089981' : '#f23645'; const v = (d.v[i] || 0) / mx * H; x.fillRect(ch.xOf(i) - ch.w * .35, ch.sc.h - v, Math.max(1, ch.w * .7), v); } x.restore();
  }

  /* ── volume profile and time-price profile, from the candles on screen ── */
  function bins(d, a, b, n, byTime) {
    let lo = Infinity, hi = -Infinity; for (let i = a; i <= b; i++) { lo = Math.min(lo, d.l[i]); hi = Math.max(hi, d.h[i]); }
    const step = (hi - lo) / n || 1, up = new Array(n).fill(0), dn = new Array(n).fill(0);
    for (let i = a; i <= b; i++) { const p = Math.max(0, Math.floor((d.l[i] - lo) / step)), q = Math.min(n - 1, Math.floor((d.h[i] - lo) / step)), v = (byTime ? 1 : d.v?.[i] || 1) / (q - p + 1), side = d.c[i] >= d.o[i] ? up : dn; for (let k = p; k <= q; k++) side[k] += byTime ? 1 : v; }
    const tot = up.map((v, k) => v + dn[k]), all = tot.reduce((s, v) => s + v, 0); let poc = 0; tot.forEach((v, k) => { if (v > tot[poc]) poc = k; });
    let l = poc, r = poc, got = tot[poc]; while (got < all * .7 && (l > 0 || r < n - 1)) { const A = l > 0 ? tot[l - 1] : -1, B = r < n - 1 ? tot[r + 1] : -1; if (B >= A) got += tot[++r]; else got += tot[--l]; }
    return { lo, step, up, dn, tot, poc, val: l, vah: r, max: tot[poc] || 1 };
  }
  function bars(ch, B, x0, width, dirRight) {
    const x = ch.x; B.tot.forEach((v, k) => { if (!v) return; const y1 = ch.y(B.lo + B.step * (k + 1)), y2 = ch.y(B.lo + B.step * k), wu = B.up[k] / B.max * width, wd = B.dn[k] / B.max * width, inside = k >= B.val && k <= B.vah, hgt = Math.max(1, y2 - y1 - 1); x.globalAlpha = inside ? .45 : .2; x.fillStyle = '#26a69a'; x.fillRect(dirRight ? x0 : x0 - wu - wd, y1, wu, hgt); x.fillStyle = '#ef5350'; x.fillRect(dirRight ? x0 + wu : x0 - wd, y1, wd, hgt); }); x.globalAlpha = 1;
    for (const [k, c, name] of [[B.poc, '#ab47bc', 'POC'], [B.vah, '#2962ff', 'VAH'], [B.val, '#2962ff', 'VAL']]) { const y = ch.y(B.lo + B.step * (k + .5)); x.strokeStyle = x.fillStyle = c; x.lineWidth = 1; x.beginPath(); x.moveTo(dirRight ? x0 : x0 - width, y); x.lineTo(dirRight ? x0 + width : x0, y); x.stroke(); x.textAlign = dirRight ? 'left' : 'right'; x.fillText(name, dirRight ? x0 + width + 3 : x0 - width - 3, y); }
  }
  function profile(ch) {
    const d = ch.d, [a, b0] = ch.range(), b = Math.min(b0, ch.n - 1); if (b <= a) return; const x = ch.x; x.save(); x.beginPath(); x.rect(0, 0, ch.pw, ch.sc.h); x.clip();
    if (P.vp === 'visible') bars(ch, bins(d, a, b, 48), ch.pw, ch.pw * .28, false);
    else { let s = a; const day = i => Math.floor((d.t[i] + 7200) / 86400); while (s > 0 && day(s - 1) === day(a)) s--; for (let i = s; i <= b; i++) if (i === b || day(i + 1) !== day(i)) { const w = (ch.xOf(i) - ch.xOf(s)) * .7; if (w > 24) bars(ch, bins(d, s, i, 30, P.vp === 'tpo'), ch.xOf(s), w, true); s = i + 1; } }
    x.restore();
  }

  /* ── automatic chart patterns: from confirmed swing points only ── */
  function findPatterns(d, n) {
    const k = 5, pv = []; for (let i = Math.max(k, n - 500); i < n - k; i++) { let H = true, L = true; for (let j = i - k; j <= i + k; j++) { if (j === i) continue; if (d.h[j] >= d.h[i]) H = false; if (d.l[j] <= d.l[i]) L = false; } if (H || L) { const p = { i, up: H, p: H ? d.h[i] : d.l[i] }, q = pv[pv.length - 1]; if (q && q.up === p.up) { if (p.up ? p.p > q.p : p.p < q.p) pv[pv.length - 1] = p; } else pv.push(p); } }
    let s = 0, c = 0; for (let i = Math.max(1, n - 100); i < n; i++, c++) s += d.h[i] - d.l[i]; const atr = s / (c || 1), out = [], same = (a, b) => Math.abs(a.p - b.p) < atr * .8;
    for (let i = 4; i < pv.length; i++) {
      const [a, b, c2, dd, e] = pv.slice(i - 4, i + 1);
      if (a.up === c2.up && c2.up === e.up) {
        const top = a.up; if (top ? c2.p > a.p + atr && c2.p > e.p + atr && same(a, e) : c2.p < a.p - atr && c2.p < e.p - atr && same(a, e)) out.push({ name: top ? 'Head and shoulders' : 'Inverse head and shoulders', pts: [a, b, c2, dd, e] });
        else { const flatH = top ? same(a, c2) && same(c2, e) : same(b, dd), rising = top ? b.p < dd.p - atr * .5 : a.p < c2.p && c2.p < e.p - atr * .5, falling = top ? a.p > c2.p && c2.p > e.p + atr * .5 : b.p > dd.p + atr * .5, flatL = top ? same(b, dd) : same(a, c2) && same(c2, e);
          if (flatH && rising) out.push({ name: 'Ascending triangle', pts: [a, b, c2, dd, e] }); else if (flatL && falling) out.push({ name: 'Descending triangle', pts: [a, b, c2, dd, e] }); }
      }
      const [x1, x2, x3] = pv.slice(i - 2, i + 1); if (x1.up === x3.up && same(x1, x3) && Math.abs(x2.p - x1.p) > atr * 2) out.push({ name: x1.up ? 'Double top' : 'Double bottom', pts: [x1, x2, x3] });
    }
    return out.slice(-4);
  }
  function patterns(ch) {
    const d = ch.d, x = ch.x; if (ch._pn !== d.t.length + ':' + ch.n || ch._pd !== d) { ch._pn = d.t.length + ':' + ch.n; ch._pd = d; ch._pat = findPatterns(d, ch.n); }
    x.save(); x.beginPath(); x.rect(0, 0, ch.pw, ch.sc.h); x.clip(); x.textAlign = 'center';
    for (const p of ch._pat) { x.strokeStyle = x.fillStyle = '#ff9800'; x.lineWidth = 1.5; x.beginPath(); p.pts.forEach((q, i) => i ? x.lineTo(ch.xOf(q.i), ch.y(q.p)) : x.moveTo(ch.xOf(q.i), ch.y(q.p))); x.stroke(); const m = p.pts[Math.floor(p.pts.length / 2)]; x.fillText(p.name, ch.xOf(m.i), ch.y(m.p) + (m.up ? -12 : 14)); }
    x.restore();
  }

  /* ── dialogs ── */
  const panel = (title, body) => { dlg(`<div class="tvh"><h2>${title}</h2><button class="q" id="tvx">Close</button></div>${body}`); $('#tvx').onclick = () => $('#dlg').close(); return $('#dlg'); };
  const onChart = () => cells.flatMap(c => c.scripts);
  async function addIndicator(I) {
    let s = S.scripts.find(x => x.lib === I.id);
    if (!s) { let code = I.code; if (I.file) { const r = await fetch(I.file); if (!r.ok) throw new Error('That script did not load'); code = await r.text(); } s = newScript(I.name, code, 'library'); s.lib = I.id; }
    await attach(s);
  }
  function indicators() {
    const d = panel('Indicators', `<input class="f2" id="iq" placeholder="Search" aria-label="Search indicators" style="width:100%"><div class="row" style="margin:10px 0"><button class="go" id="inew">Create indicator</button><button class="sec" id="ipaste">Paste Pine Script</button></div><div id="il"></div>`);
    const list = () => { const q = $('#iq').value.toLowerCase(), mine = S.scripts.filter(s => !String(s.lib || '').startsWith('b-')).map(s => ({ id: 's:' + s.id, group: 'My scripts', name: s.name, s })); let g = ''; $('#il').innerHTML = [...INDICATORS, ...mine].filter(i => i.name.toLowerCase().includes(q)).map(i => `${i.group !== g ? `<h3>${esc(g = i.group)}</h3>` : ''}<button class="irow" data-i="${esc(i.id)}"><span>${esc(i.name)}${i.about ? `<small>${esc(i.about)}</small>` : ''}</span></button>`).join(''); $('#il').querySelectorAll('[data-i]').forEach(b => b.onclick = () => { const id = b.dataset.i; d.close(); const I = INDICATORS.find(i => i.id === id); (I ? addIndicator(I) : attach(S.scripts.find(s => 's:' + s.id === id))).then(() => toast('Added to the chart')).catch(e => toast(e.message)); }); };
    $('#iq').oninput = list; list();
    $('#inew').onclick = () => { d.close(); const s = newScript('My indicator', NEW_INDICATOR); attach(s).then(() => { S.tab = 'code'; openTray(true); tab('code'); }); };
    $('#ipaste').onclick = () => { const p = panel('Paste Pine Script', `<p class="note">Open your script in TradingView's Pine Editor, select all, copy, and paste it here.</p><textarea class="f2" id="pp" rows="12" style="width:100%;font-family:monospace" aria-label="Pine Script"></textarea><div class="row" style="margin-top:10px"><button class="go" id="padd">Add to chart</button></div>`); $('#padd').onclick = () => { const code = $('#pp').value.trim(); if (!code) return; p.close(); const s = newScript(/(?:indicator|strategy)\s*\(\s*["']([^"']+)/.exec(code)?.[1] || 'Imported script', code); attach(s).catch(e => { toast(e.message); S.tab = 'code'; openTray(true); tab('code'); }); }; };
  }
  function intervals() {
    const btn = (n, m) => `<button class="sec" data-tf="${n}">${n}</button>`;
    const d = panel('Timeframe', `<h3>Ticks</h3><div class="row">${['1T', '10T', '100T', '1000T'].map(btn).join('')}</div><h3>Seconds</h3><div class="row">${['1s', '5s', '10s', '15s', '30s'].map(btn).join('')}</div><h3>Minutes, hours and longer</h3><div class="row">${['1m', '2m', '3m', '5m', '10m', '15m', '30m', '45m', '1h', '2h', '3h', '4h', '1D', '1W', '1M'].map(btn).join('')}</div><h3>Your own</h3><div class="row"><input class="f2" id="cn" type="number" min="1" value="7" style="width:90px" aria-label="Number"><select class="f2" id="cu" aria-label="Unit"><option value="s">seconds</option><option value="m" selected>minutes</option><option value="h">hours</option><option value="D">days</option></select><button class="go" id="cgo">Use it</button></div><p class="note">Tick and second charts cover the last hour of live prices.</p>`);
    d.querySelectorAll('[data-tf]').forEach(b => b.onclick = () => { d.close(); pickTf(b.dataset.tf); });
    $('#cgo').onclick = () => { const n = Math.max(1, Math.floor(+$('#cn').value || 1)), u = $('#cu').value; d.close(); pickTf(n + u); };
  }
  function defineTf(name) {
    const hit = TFS.find(t => t[0] === name); if (hit) return hit[1];
    const m = /^(\d+)([Tsm hDWM])$/.exec(name); if (!m) throw new Error('Unknown timeframe'); const n = +m[1];
    if (m[2] === 's' || m[2] === 'T') SPECIAL[name] ||= m[2] === 's' ? { secs: n } : { ticks: n };
    const v = m[2] === 's' ? n / 60 : m[2] === 'T' ? Math.min(.0165, n / 1e6) : n * { m: 1, h: 60, D: 1440, W: 10080, M: 43200 }[m[2]];
    TFS.push([name, v]); TFS.sort((a, b) => a[1] - b[1]); return v;
  }
  function pickTf(name) { const v = defineTf(name); if (!P.custom.includes(name)) { P.custom = [...P.custom, name].slice(-12); saveP(); } paintTf(); setTf(v).catch(e => toast(e.message)); }
  function chartType(t) { P.types.main = t; saveP(); $('#ctype').value = t; cells.forEach(c => { c.shown = null; drawCell(c); }); }
  function compare() {
    const opt = NAMES().filter(k => !MK[k].spreadOf).map(k => `<option value="${k}">${MK[k].name}</option>`).join('');
    const d = panel('Spread chart', `<div class="row"><select class="f2" id="sa" aria-label="First market">${opt}</select><select class="f2" id="so" aria-label="Operation"><option value="/">divided by</option><option value="-">minus</option></select><select class="f2" id="sb" aria-label="Second market">${opt}</select><button class="go" id="sgo">Show</button></div>`); $('#sa').value = GOLD; $('#sb').value = 'XAGUSD';
    $('#sgo').onclick = () => { d.close(); addSpread($('#sa').value, $('#so').value, $('#sb').value); };
  }
  async function exportData() {
    const c = cell(), d = await series(c.sym, c.tf), res = c.scripts.map(id => S.scripts.find(s => s.id === id)).filter(s => s?.res && !s.hide), cols = res.flatMap(s => s.res.plots.filter(p => !p.hide).map(p => ({ name: `${s.name}: ${p.title || 'plot'}`, data: p.data, from: s.res.from })));
    const q = v => `"${String(v).replace(/"/g, '""')}"`, rows = [['time (UTC)', 'open', 'high', 'low', 'close', 'volume', ...cols.map(x => q(x.name))].join(',')];
    d.t.forEach((t, i) => rows.push([new Date(t * 1000).toISOString(), d.o[i], d.h[i], d.l[i], d.c[i], d.v?.[i] ?? '', ...cols.map(x => { const v = x.data[i - x.from]; return v === v && v != null ? v : ''; })].join(',')));
    const a = h('a'); a.href = URL.createObjectURL(new Blob([rows.join('\n')], { type: 'text/csv' })); a.download = `${c.sym.replace('/', '-')}-${tfName(c.tf)}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
  function grid(n) { setLayout(n); setTimeout(() => cells.forEach(c => c.chart.size()), 50); }
  function layouts() {
    const L = load('hzLayouts', []);
    const d = panel('Layouts', `<h3>Charts on screen</h3><div class="row">${[1, 2, 4, 6, 8, 16].map(n => `<button class="sec" data-n="${n}">${n}</button>`).join('')}</div><label class="f" style="margin-top:10px;display:flex;gap:8px"><input type="checkbox" id="ls" ${P.sync ? 'checked' : ''}> Same market on every chart</label><h3>Saved layouts</h3>${L.map((l, i) => `<div class="item"><div><b>${esc(l.name)}</b></div><button class="sec" data-o="${i}">Open</button><button class="q" data-r="${i}">Delete</button></div>`).join('') || '<p class="note">None yet.</p>'}<div class="row"><input class="f2" id="ln" placeholder="Name this layout" aria-label="Layout name"><button class="go" id="ls2">Save current</button></div>`);
    $('#ls').onchange = e => { P.sync = e.target.checked; saveP(); };
    d.querySelectorAll('[data-n]').forEach(b => b.onclick = () => { d.close(); grid(+b.dataset.n); });
    d.querySelectorAll('[data-r]').forEach(b => b.onclick = () => { L.splice(+b.dataset.r, 1); keep('hzLayouts', L); d.close(); layouts(); });
    d.querySelectorAll('[data-o]').forEach(b => b.onclick = async () => { d.close(); const l = L[+b.dataset.o]; P.types.main = l.type; P.volume = l.volume; P.vp = l.vp; saveP(); setLayout(l.cells.length); for (let i = 0; i < l.cells.length; i++) { setActive(i); const q = l.cells[i], c = cell(); if (q.spread) addSpread(...q.spread); else c.sym = q.sym; c.tf = defineTf(q.tf); c.scripts = q.scripts.filter(id => S.scripts.some(s => s.id === id)); await drawCell(c); for (const id of c.scripts) await rerun(S.scripts.find(s => s.id === id), c).catch(() => { }); } setActive(0); });
    $('#ls2').onclick = () => { const name = $('#ln').value.trim(); if (!name) return; L.push({ name, type: typeOf(), volume: P.volume, vp: P.vp, cells: cells.map(c => ({ sym: c.sym, spread: MK[c.sym].spreadOf, tf: tfName(c.tf), scripts: c.scripts })) }); keep('hzLayouts', L); d.close(); toast('Layout saved'); };
  }

  /* ── alerts: price, moves, and any script's alertcondition. They run while this page is open. ── */
  let alerts = load('hzAlerts', []), quotes = {};
  const saveA = () => keep('hzAlerts', alerts);
  function ring(text) {
    toast(text); const log = load('hzAlertLog', []); log.unshift({ at: Date.now(), text }); keep('hzAlertLog', log.slice(0, 100));
    try { if (window.Notification?.permission === 'granted') new Notification('Hazway Quant', { body: text }); } catch { }
    try { const a = new AudioContext(), o = a.createOscillator(), g = a.createGain(); o.connect(g); g.connect(a.destination); o.frequency.value = 880; g.gain.setValueAtTime(.18, a.currentTime); g.gain.exponentialRampToValueAtTime(.001, a.currentTime + .6); o.start(); o.stop(a.currentTime + .6); setTimeout(() => a.close(), 900); } catch { }
  }
  const price = sym => priceNow(sym) || quotes[sym]?.price;
  function met(c, sym, was, now) { if (c.kind === 'above') return now >= c.value; if (c.kind === 'below') return now <= c.value; if (c.kind === 'cross') return was != null && (was - c.value) * (now - c.value) <= 0 && was !== now; if (c.kind === 'pct') { const p = quotes[sym]?.prev; return !!p && Math.abs(now / p - 1) * 100 >= c.value; } return false; }
  function checkAlerts() {
    let changed = false;
    for (const a of alerts) { if (!a.on) continue; const syms = a.sym === '*' ? Object.keys(quotes) : [a.sym]; for (const sym of syms) { const now = price(sym); if (!(now > 0)) continue; const was = (a.was ||= {})[sym]; a.was[sym] = now; if (a.conds.every(c => met(c, sym, was, now)) && !(a.fired?.[sym] && Date.now() - a.fired[sym] < (a.repeat ? 300000 : 1e15))) { (a.fired ||= {})[sym] = Date.now(); if (!a.repeat && a.sym !== '*') a.on = false; changed = true; ring(`${sym}: ${a.label} (now ${now.toFixed(MK[sym]?.dg ?? 2)})`); } } }
    if (changed) saveA();
  }
  const rung = {};
  function scriptAlerts(s, c) {
    if (!load('hzScriptAlerts', []).includes(s.id) || !s.res?.alerts) return;
    const last = s.res.T.length - 2;
    for (const a of s.res.alerts) { if (!a.hits.includes(last) && !a.hits.includes(last + 1)) continue; const key = s.id + a.title + s.res.T[last]; if (rung[key]) continue; rung[key] = 1; ring(`${c.sym} ${tfName(c.tf)}: ${a.message || a.title} (${s.name})`); }
  }
  function alertsDlg() {
    const c = cell(), now = price(c.sym), log = load('hzAlertLog', []), SA = load('hzScriptAlerts', []), here = onChart().map(id => S.scripts.find(s => s.id === id)).filter(Boolean);
    const cond = (n, on) => `<div class="row"><select class="f2" id="k${n}" aria-label="Condition">${on ? '' : '<option value="">no second condition</option>'}<option value="cross">crosses</option><option value="above">is above</option><option value="below">is below</option><option value="pct">moves on the day by %</option></select><input class="f2" id="v${n}" type="number" step="any" value="${on && now ? now.toFixed(MK[c.sym].dg) : ''}" style="width:120px" aria-label="Value"></div>`;
    const d = panel('Alerts', `<h3>New alert</h3><div class="row"><select class="f2" id="as" aria-label="Market"><option value="${c.sym}">${MK[c.sym].name}</option><option value="*">Whole watchlist</option></select></div>${cond(1, true)}${cond(2, false)}<div class="row"><label><input type="checkbox" id="ar"> Repeat (at most every 5 minutes)</label><button class="go" id="aa">Create</button></div>${here.length ? `<h3>Indicator alerts</h3>${here.map(s => `<label class="item"><input type="checkbox" data-s="${s.id}" ${SA.includes(s.id) ? 'checked' : ''}> ${esc(s.name)}</label>`).join('')}` : ''}<h3>Active</h3>${alerts.filter(a => a.on).map(a => `<div class="item"><div><b>${a.sym === '*' ? 'Watchlist' : a.sym}</b> ${esc(a.label)}</div><button class="q" data-d="${a.id}">Delete</button></div>`).join('') || '<p class="note">No alerts yet.</p>'}${log.length ? `<h3>History</h3>${log.slice(0, 15).map(l => `<p class="note">${new Date(l.at).toLocaleString('en-GB')} · ${esc(l.text)}</p>`).join('')}` : ''}<p class="note">Alerts ring while this page is open. They do not expire.</p>`);
    $('#aa').onclick = () => { const conds = [1, 2].map(n => ({ kind: $('#k' + n).value, value: +$('#v' + n).value })).filter(x => x.kind && x.value > 0); if (!conds.length) return toast('Enter a value'); try { window.Notification?.requestPermission(); } catch { } const words = { cross: 'crossed', above: 'above', below: 'below', pct: 'moved %' }; alerts.push({ id: uid(), sym: $('#as').value, conds, repeat: $('#ar').checked, on: true, label: conds.map(x => words[x.kind] + ' ' + x.value).join(' and ') }); saveA(); d.close(); toast('Alert set'); };
    d.querySelectorAll('[data-d]').forEach(b => b.onclick = () => { alerts = alerts.filter(a => a.id !== b.dataset.d); saveA(); d.close(); alertsDlg(); });
    d.querySelectorAll('[data-s]').forEach(b => b.onchange = () => { const set = new Set(load('hzScriptAlerts', [])); b.checked ? set.add(b.dataset.s) : set.delete(b.dataset.s); keep('hzScriptAlerts', [...set]); try { window.Notification?.requestPermission(); } catch { } });
  }

  /* ── watchlist ── */
  function watchlist() {
    const el = $('#wl'); if (!el || el.hidden) return;
    el.querySelector('tbody').innerHTML = NAMES().filter(k => !MK[k].spreadOf).map(k => { const q = quotes[k], ch = q?.prev ? (q.price / q.prev - 1) * 100 : null; return `<tr data-s="${k}" tabindex="0" class="${cell()?.sym === k ? 'on' : ''}"><td>${MK[k].name}</td><td>${q ? q.price.toFixed(MK[k].dg) : '…'}</td><td class="${sgn(ch)}">${ch == null ? '' : (ch > 0 ? '+' : '') + ch.toFixed(2) + '%'}</td></tr>`; }).join('');
    el.querySelectorAll('[data-s]').forEach(r => r.onclick = () => { openMarket(r.dataset.s); if (innerWidth < 861) toggleWatch(false); });
  }
  async function openMarket(k) { if (P.sync && cells.length > 1) { for (let i = 0; i < cells.length; i++) { setActive(i); await setSym(k).catch(e => toast(e.message)); } setActive(0); } else await setSym(k).catch(e => toast(e.message)); watchlist(); }
  async function pollQuotes() { if (document.hidden) return; const r = await fetch('quotes'); if (!r.ok) return; quotes = await r.json(); watchlist(); checkAlerts(); }
  function toggleWatch(v) { P.watch = v ?? !P.watch; saveP(); $('#wl').hidden = !P.watch; watchlist(); setTimeout(() => cells.forEach(c => c.chart.size()), 50); }

  /* ── screeners ── */
  const rsi = (c, n = 14) => { let u = 0, dn = 0; for (let i = 1; i < c.length; i++) { const d = c[i] - c[i - 1], g = Math.max(d, 0), l = Math.max(-d, 0); if (i <= n) { u += g / n; dn += l / n; } else { u = (u * (n - 1) + g) / n; dn = (dn * (n - 1) + l) / n; } } return dn ? 100 - 100 / (1 + u / dn) : 100; };
  const avg = a => a.reduce((s, v) => s + v, 0) / a.length;
  function screener() {
    const d = panel('Screener', `<div class="row"><button class="go" id="sm">Scan markets</button><button class="sec" id="sp">Run my script on every market</button></div><div id="so2" style="overflow:auto"></div>`);
    const names = NAMES().filter(k => !MK[k].spreadOf), out = () => $('#so2');
    const table = (head, rows) => `<table class="t"><thead><tr>${head.map(x => `<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table>`;
    const wire = () => out().querySelectorAll('[data-s]').forEach(r => r.onclick = () => { d.close(); openMarket(r.dataset.s); });
    $('#sm').onclick = async () => { out().innerHTML = '<p class="note">Scanning…</p>'; const rows = []; for (const k of names) { try { const q = await raw(k, 1440), c = q.c.slice(-200), n = c.length, last = c[n - 1], trend = last > avg(c.slice(-50)) ? (avg(c.slice(-20)) > avg(c.slice(-50)) ? 'Up' : 'Mixed') : (avg(c.slice(-20)) < avg(c.slice(-50)) ? 'Down' : 'Mixed'); rows.push({ k, day: (last / c[n - 2] - 1) * 100, week: (last / c[n - 6] - 1) * 100, month: (last / c[n - 22] - 1) * 100, rsi: rsi(c), trend }); } catch { } } rows.sort((a, b) => b.day - a.day); const pc = v => `<td class="${sgn(v)}">${v.toFixed(2)}%</td>`; out().innerHTML = table(['Market', 'Day', 'Week', 'Month', 'RSI 14', 'Trend'], rows.map(r => `<tr data-s="${r.k}"><td>${MK[r.k].name}</td>${pc(r.day)}${pc(r.week)}${pc(r.month)}<td>${r.rsi.toFixed(0)}</td><td>${r.trend}</td></tr>`)); wire(); };
    $('#sp').onclick = async () => { const s = S.scripts.find(x => x.id === S.sel) || S.scripts.find(x => onChart().includes(x.id)); if (!s) return out().innerHTML = '<p class="note">Add an indicator to the chart first.</p>'; const tf = Math.max(15, Math.round(cell().tf)), rows = []; for (const k of names) { out().innerHTML = `<p class="note">Running ${esc(s.name)} on ${MK[k].name}…</p>`; try { const r = await runCode(s.code, tf, { sym: k, params: s.params, bars: 1500 }), last = r.T.length - 1, vals = r.plots.filter(p => !p.hide).slice(0, 3).map(p => { const v = p.data[last]; return v === v && v != null ? (+v).toFixed(MK[k].dg) : 'no value'; }), sig = r.alerts.filter(a => a.hits.some(i => i >= last - 2)).map(a => a.title).concat(r.bt?.trades.some(t => t.i >= last - 2) ? ['New trade'] : []); rows.push(`<tr data-s="${k}"><td>${MK[k].name}</td><td>${vals.join(' / ')}</td><td>${esc(sig.join(', ')) || 'none'}</td></tr>`); } catch (e) { rows.push(`<tr><td>${MK[k].name}</td><td colspan="2">${esc(e.message)}</td></tr>`); } } out().innerHTML = `<p class="note">${esc(s.name)} on ${tfName(tf)}. Signals are from the last three candles.</p>` + table(['Market', 'Latest values', 'Signals'], rows); wire(); };
  }

  /* ── theme, bottom panel, toolbars ── */
  const THEMES = { dark: { bg: '#131722', grid: '#1f2433', ink: '#d1d4dc', mute: '#787b86', up: '#089981', dn: '#f23645', gold: '#2962ff', line: '#2a2e39', me: '#2962ff', ai: '#ab47bc' }, light: { bg: '#ffffff', grid: '#eef0f4', ink: '#131722', mute: '#6a6d78', up: '#2962ff', dn: '#131722', gold: '#2962ff', line: '#e0e3eb', me: '#2962ff', ai: '#8e24aa' } };
  function theme(name) { P.theme = THEMES[name] ? name : 'dark'; saveP(); Object.assign(K, THEMES[P.theme]); document.documentElement.dataset.theme = P.theme; cells.forEach(c => c.chart.paint()); }
  function openTray(v) { const open = v ?? document.body.classList.contains('notray'); document.body.classList.toggle('notray', !open); setTimeout(() => cells.forEach(c => c.chart.size()), 50); }
  function quantChat(v) { S.set.nochat = v != null ? !v : !S.set.nochat; document.body.classList.toggle('nochat', !!S.set.nochat); save('set'); if (innerWidth < 861) view(S.set.nochat ? 'chart' : 'chat'); setTimeout(() => cells.forEach(c => c.chart.size()), 50); }

  const ICON = { cursor: 'M6 3l12 9-6 1-3 6z', trend: 'M4 19L19 5M4 19h.1M19 5h.1', hline: 'M3 12h18M12 12h.1', fib: 'M4 5h16M4 10h16M4 14h16M4 19h16', rect: 'M4 6h16v12H4z', text: 'M5 5h14M12 5v14', long: 'M4 4h16v7H4zM4 13h16v7H4z', measure: 'M3 17L17 3l4 4L7 21zM7 13l2 2M11 9l2 2', magnet: 'M6 4v8a6 6 0 0012 0V4M6 8h4M14 8h4', lock: 'M6 11h12v9H6zM9 11V8a3 3 0 016 0v3', eye: 'M2 12s4-6 10-6 10 6 10 6-4 6-10 6S2 12 2 12zM12 10v4', trash: 'M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13', undo: 'M9 7L4 12l5 5M4 12h10a5 5 0 015 5' };
  const svg = k => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON[k]}"/></svg>`;
  function toolbar() {
    const bar = h('nav', '', ''); bar.id = 'tools'; bar.setAttribute('aria-label', 'Drawing tools');
    const groups = [['cursor', 'Cursor'], ['trend', 'Lines'], ['fib', 'Fibonacci'], ['rect', 'Shapes'], ['text', 'Text'], ['long', 'Trades and measuring']];
    bar.innerHTML = groups.map(([k, g]) => `<button data-g="${g}" title="${g}" aria-label="${g}">${svg(k)}</button>`).join('') + '<i></i>' + [['magnet', 'Snap to candles'], ['lock', 'Lock drawings'], ['eye', 'Hide drawings'], ['undo', 'Undo'], ['trash', 'Remove all drawings']].map(([k, t]) => `<button data-t="${k}" title="${t}" aria-label="${t}">${svg(k)}</button>`).join('');
    bar.querySelectorAll('[data-g]').forEach(b => b.onclick = e => { e.stopPropagation(); if (b.dataset.g === 'Cursor') return Draw.pick(null); const items = Object.entries(Draw.TOOLS).filter(([, v]) => v[2] === b.dataset.g).map(([k, v]) => [v[0], () => Draw.pick(k)]); if (b.dataset.g === 'Trades and measuring') items.push(['Eraser', () => Draw.pick('eraser')]); items.length === 1 ? items[0][1]() : pop(b, items); });
    bar.querySelectorAll('[data-t]').forEach(b => b.onclick = () => { const k = b.dataset.t; if (k === 'magnet') Draw.toggle('magnet'); if (k === 'lock') Draw.toggle('lock'); if (k === 'eye') Draw.toggle('hide'); if (k === 'undo') Draw.undo(); if (k === 'trash' && Draw.count(cell().sym) && confirm(`Remove all ${Draw.count(cell().sym)} drawings on ${MK[cell().sym].name}?`)) Draw.clear(cell().sym); });
    const style = h('div'); style.id = 'dstyle'; style.hidden = true;
    const sync = () => { const s = Draw.st; bar.querySelector('[data-t=magnet]').classList.toggle('on', s.magnet); bar.querySelector('[data-t=lock]').classList.toggle('on', s.lock); bar.querySelector('[data-t=eye]').classList.toggle('on', s.hide); bar.querySelectorAll('[data-g]').forEach(b => b.classList.toggle('on', s.tool ? (Draw.TOOLS[s.tool]?.[2] || 'Trades and measuring') === b.dataset.g : b.dataset.g === 'Cursor')); style.hidden = !s.sel && !s.tool; const col = s.sel?.color || s.color; style.innerHTML = `<b>${s.sel ? Draw.TOOLS[s.sel.kind][0] : s.tool === 'eraser' ? 'Eraser: tap a drawing' : Draw.TOOLS[s.tool]?.[0] || ''}</b>` + Draw.COLORS.map(c => `<button data-c="${c}" style="background:${c}" class="${c === col ? 'on' : ''}" aria-label="Colour ${c}"></button>`).join('') + `<select aria-label="Line width">${[1, 2, 3, 4].map(w => `<option ${w === (s.sel?.width || s.width) ? 'selected' : ''}>${w}</option>`).join('')}</select>` + (s.sel ? '<button class="del">Delete</button>' : '<button class="del">Cancel</button>'); style.querySelectorAll('[data-c]').forEach(b => b.onclick = () => Draw.style({ color: b.dataset.c })); style.querySelector('select').onchange = e => Draw.style({ width: +e.target.value }); style.querySelector('.del').onclick = () => Draw.st.sel ? Draw.remove() : Draw.pick(null); };
    Draw.onChange(sync); $('#work').prepend(bar); $('#cells').append(style); sync();
  }
  function header() {
    const top = $('#top .tools'), mk = (label, fn, id) => { const b = h('button', 'q', label); if (id) b.id = id; b.onclick = fn; return b; };
    $('#ctype').innerHTML = Types.LIST.map(([v, n]) => `<option value="${v}">${n}</option>`).join(''); $('#ctype').value = typeOf(); $('#ctype').onchange = e => chartType(e.target.value);
    $('#layout').hidden = true; $('#showChat').style.display = 'none';
    $('#tfs').after(mk('More', intervals, 'moreTf'));
    top.prepend(mk('Indicators', indicators, 'indBtn'), mk('Alerts', alertsDlg), mk('Screener', screener), mk('Layouts', layouts));
    top.append(mk('More tools', e => { e.stopPropagation(); pop(e.currentTarget, [[P.volume ? 'Hide volume' : 'Show volume', () => { P.volume = !P.volume; saveP(); cells.forEach(c => c.chart.paint()); }], ['Volume profile: visible range', () => setVp('visible')], ['Volume profile: each day', () => setVp('session')], ['Time price opportunity (TPO)', () => setVp('tpo')], P.vp ? ['Turn profile off', () => setVp('')] : null, [P.patterns ? 'Turn chart patterns off' : 'Auto chart patterns', () => { P.patterns = !P.patterns; saveP(); cells.forEach(c => c.chart.paint()); }], ['Spread chart', compare], ['Download chart data', () => exportData().catch(x => toast(x.message))], ['Long and short levels', () => $('#bothNow').click()], ['Import prices', () => $('#dataBtn').click()], [P.theme === 'dark' ? 'Light theme' : 'Dark theme', () => theme(P.theme === 'dark' ? 'light' : 'dark')], [document.body.classList.contains('notray') ? 'Show Pine editor and tester' : 'Hide Pine editor and tester', () => openTray()], ['Full screen', () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen?.()]]); }), mk('Watchlist', () => toggleWatch()), mk('Quant', () => quantChat(), 'quantBtn'));
    const wl = h('aside', '', '<h3>Watchlist</h3><table><thead><tr><th>Market</th><th>Last</th><th>Day</th></tr></thead><tbody></tbody></table>'); wl.id = 'wl'; wl.hidden = !P.watch || innerWidth < 1100; $('#work').append(wl);
  }
  function setVp(v) { P.vp = v; saveP(); cells.forEach(c => c.chart.paint()); }

  /* ── spoken or typed commands: act straight away ── */
  const WORDS = { one: 1, two: 2, three: 3, four: 4, five: 5, ten: 10, fifteen: 15, thirty: 30, forty: 45 };
  function command(text, dry) {
    const q = text.toLowerCase().replace(/^(hey |ok |okay )?(quant|jarvis)[, ]*/, '').replace(/[.!?]+$/, '').trim(); if (!q || q.length > 70) return false;
    const go = f => { if (!dry) f(); return true; }; let m;
    if ((m = /^(?:add|show|put on) (?:the )?(.+?)(?: indicator)?$/.exec(q))) { const alias = { rsi: 'b-rsi', macd: 'b-macd', 'bollinger': 'b-bb', 'bollinger bands': 'b-bb', 'ema': 'b-emas', 'emas': 'b-emas', 'supertrend': 'b-st', 'super trend': 'b-st', ichimoku: 'b-ichi', atr: 'b-atr', stochastic: 'b-stoch', 'sdp': 'b-sdp', 'sdp levels': 'b-sdp', 'key levels indicator': 'b-sdp', 'online boss': 'b-sdp', 'xau map': 'b-map', 'support and resistance': 'b-swing', 'fair value gaps': 'b-fvg', sessions: 'b-sess', 'pivot points': 'b-pivots' }, id = alias[m[1]]; if (id) return go(() => addIndicator(INDICATORS.find(i => i.id === id)).catch(e => toast(e.message))); }
    if (/^(remove|clear|hide) (all )?(the )?indicators$/.test(q)) return go(() => { cells.forEach(c => c.scripts = []); refresh(); tab(); save('ui'); });
    if (/^(remove|clear|delete) (all )?(the |my )?drawings$/.test(q)) return go(() => { Draw.clear(cell().sym); toast('Drawings removed. Undo brings them back.'); });
    if (/^(open |show )?(the )?indicators$/.test(q)) return go(indicators);
    if (/^(open |show )?(the )?alerts?$/.test(q)) return go(alertsDlg);
    if (/^(open |show |run )?(the )?screener$/.test(q)) return go(screener);
    if ((m = /^(?:set (?:an )?alert|alert me) (?:at |on )?([\d.,]+)$/.exec(q))) return go(() => { const v = +m[1].replace(/,/g, ''), c = cell(); alerts.push({ id: uid(), sym: c.sym, conds: [{ kind: 'cross', value: v }], on: true, label: 'crossed ' + v }); saveA(); toast(`Alert set at ${v}`); });
    if ((m = /^(?:go to |switch to |change to |show )?(?:the )?(\d+|one|two|three|four|five|ten|fifteen|thirty|forty)[ -]?(tick|second|minute|min|hour|day)s?(?: chart)?$/.exec(q))) return go(() => { const n = WORDS[m[1]] || +m[1]; pickTf(n + { tick: 'T', second: 's', minute: 'm', min: 'm', hour: 'h', day: 'D' }[m[2]]); });
    if ((m = /^(?:switch to |change to |go to |show )?(gold|silver|nasdaq|bitcoin|ethereum|dow|oil|dollar index|euro|pound)$/.exec(q))) return go(() => openMarket({ gold: 'XAUUSD', silver: 'XAGUSD', nasdaq: 'NAS100', bitcoin: 'BTCUSD', ethereum: 'ETHUSD', dow: 'US30', oil: 'USOIL', 'dollar index': 'DXY', euro: 'EURUSD', pound: 'GBPUSD' }[m[1]]));
    if ((m = /^(?:draw|use)(?: a| the)? (trend ?line|horizontal line|fib|fibonacci|rectangle|long position|short position)$/.exec(q))) return go(() => Draw.pick({ 'trend line': 'trend', trendline: 'trend', 'horizontal line': 'hline', fib: 'fib', fibonacci: 'fib', rectangle: 'rect', 'long position': 'long', 'short position': 'short' }[m[1]]));
    if (/^(light|white) (theme|mode|chart)$/.test(q)) return go(() => theme('light'));
    if (/^(dark|black) (theme|mode|chart)$/.test(q)) return go(() => theme('dark'));
    if (/^(show |turn on )?volume profile$/.test(q)) return go(() => setVp('visible'));
    if (/^(show |find )?(chart )?patterns$/.test(q)) return go(() => { P.patterns = true; saveP(); cells.forEach(c => c.chart.paint()); });
    if (/^(start )?(bar )?replay$/.test(q)) return go(() => { if (!Rep.on) Rep.start(); });
    if (/^(stop|end) replay$/.test(q)) return go(() => { if (Rep.on) Rep.stop(); });
    if (/^(show |hide |toggle )?(the )?watch ?list$/.test(q)) return go(() => toggleWatch());
    return false;
  }
  window.TVCmd = command;

  async function start() {
    P.custom.forEach(n => { try { defineTf(n); } catch { } });
    header(); toolbar(); theme(P.theme); document.body.classList.add('notray');
    if (innerWidth >= 861) { S.set.nochat = true; document.body.classList.add('nochat'); } else view('chart');
    const code = $('#tabs'); code?.addEventListener('click', () => openTray(true));
    pollQuotes(); setInterval(() => pollQuotes().catch(() => { }), 15000);
    let busy = false; setInterval(async () => { if (busy) return; busy = true; try { await live(); } catch (e) { console.warn('live', e.message); } busy = false; }, 5000);
  }
  return { start, volume, command, theme, addIndicator, P, findPatterns, bins, openTray };
})();
window.TV = TV;

// On the website questions go to Jarvis, so the local model picker does not apply there.
if (!['127.0.0.1', 'localhost'].includes(location.hostname)) document.querySelector('#model').style.display = 'none';
