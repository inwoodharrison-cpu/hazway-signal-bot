/* HazView extras: compare, object tree, data window, drawing settings, indicator templates, favourite tools, line alerts, on-chart buttons. */
const More = (() => {
  const $1 = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const get = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }, set = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { } };
  const open = (title, body) => { dlg(`<div class="tvh"><h2>${title}</h2><button class="q" id="tvx">Close</button></div>${body}`); $1('#tvx').onclick = () => $1('#dlg').close(); return $1('#dlg'); };
  const toolName = k => Draw.TOOLS[k]?.[0] || k;
  const repaint = () => cells.forEach(c => c.chart.paint());

  /* ── compare ── */
  const CC = ['#ff9800', '#ab47bc', '#00bcd4', '#ffd600', '#f06292'];
  let cmp = get('hzCompare', []);
  async function loadCmp(c) {
    const out = [];
    for (let i = 0; i < cmp.length; i++) { const sym = cmp[i]; if (sym === c.sym) continue; try { out.push({ sym, color: CC[i % CC.length], d: await series(sym, c.tf) }); } catch { /* that market has no candles this small */ } }
    c.chart.cmp = out; c.chart.paint(); return out;
  }
  const applyCmp = () => Promise.all(cells.map(loadCmp));
  function compare() {
    const names = Object.keys(MK).filter(k => !MK[k].spreadOf);
    const d = open('Compare', `<p class="note">Lay other markets over this chart. Each line starts level with the first candle on screen, so you see which moved more.</p>${names.map(k => `<label class="item"><input type="checkbox" data-k="${k}" ${cmp.includes(k) ? 'checked' : ''}> ${MK[k].name}</label>`).join('')}`);
    $$('[data-k]', d).forEach(b => b.onchange = async () => { cmp = $$('[data-k]:checked', d).map(x => x.dataset.k).slice(0, 5); set('hzCompare', cmp); const got = await loadCmp(cell()); applyCmp(); if (b.checked && b.dataset.k !== cell().sym && !got.some(g => g.sym === b.dataset.k)) toast(`${MK[b.dataset.k].name} has 15 minute candles and up`); });
  }

  /* ── object tree ── */
  function tree() {
    const c = cell(), list = Draw.list(c.sym), scripts = c.scripts.map(id => S.scripts.find(s => s.id === id)).filter(Boolean);
    const row = (kind, i, name, hidden, locked) => `<div class="item trow"><button class="q tname" data-sel="${kind}:${i}">${esc(name)}</button><span>${kind === 'd' ? `<button class="sec" data-al="${i}">${list[i].alert ? 'Alert on' : 'Alert'}</button><button class="sec" data-lock="${i}">${locked ? 'Unlock' : 'Lock'}</button>` : ''}<button class="sec" data-hide="${kind}:${i}">${hidden ? 'Show' : 'Hide'}</button><button class="sec" data-del="${kind}:${i}">Remove</button></span></div>`;
    const d = open('Object tree', `<h3>Indicators</h3>${scripts.map((s, i) => row('s', i, s.name, s.hide)).join('') || '<p class="note">None on this chart.</p>'}<h3>Drawings on ${MK[c.sym].name}</h3>${list.map((s, i) => row('d', i, toolName(s.kind) + (s.text ? `: ${s.text}` : ''), s.hidden, s.locked)).reverse().join('') || '<p class="note">None yet. Pick a tool on the left and tap the chart.</p>'}`);
    const at = v => { const [k, i] = v.split(':'); return [k, +i]; };
    $$('[data-sel]', d).forEach(b => b.onclick = () => { const [k, i] = at(b.dataset.sel); d.close(); if (k === 'd') { Draw.select(list[i]); const ch = c.chart, j = ch.idx(list[i].pts[0].t), [a, z] = ch.range(); if (j < a || j > z) TV.ui.goTo(list[i].pts[0].t); } });
    $$('[data-hide]', d).forEach(b => b.onclick = () => { const [k, i] = at(b.dataset.hide); if (k === 'd') Draw.edit(list[i], { hidden: !list[i].hidden }); else { scripts[i].hide = !scripts[i].hide; save('scripts', scripts[i].id); refresh(); } tree(); });
    $$('[data-del]', d).forEach(b => b.onclick = () => { const [k, i] = at(b.dataset.del); if (k === 'd') Draw.delete(list[i]); else { c.scripts = c.scripts.filter(x => x !== scripts[i].id); save('ui'); refresh(); } tree(); });
    $$('[data-lock]', d).forEach(b => b.onclick = () => { const s = list[+b.dataset.lock]; Draw.edit(s, { locked: !s.locked }); tree(); });
    $$('[data-al]', d).forEach(b => b.onclick = () => { lineAlert(list[+b.dataset.al]); tree(); });
  }

  /* ── data window: the numbers under the crosshair ── */
  let dw = null;
  function dataWindow(v) {
    const want = v ?? !dw; set('hzDataWin', want);
    if (!want) { dw?.remove(); dw = null; return; }
    if (dw) return;
    dw = el('aside'); dw.id = 'dwin'; dw.setAttribute('aria-label', 'Data window'); $1('#cells').append(dw); fill(cell()?.chart);
  }
  function fill(ch) {
    if (!dw || !ch?.d?.t.length || !ch.sc) return;
    const i = Math.max(0, Math.min(ch.n - 1, ch.hover ? ch.iOf(ch.hover.x) : ch.n - 1)), d = ch.d, f = v => v.toFixed(ch.dg), prev = d.c[i - 1] ?? d.o[i], chg = d.c[i] - prev;
    const rows = [['Time', fmtT(d.t[i], ch.tf)], ['Open', f(d.o[i])], ['High', f(d.h[i])], ['Low', f(d.l[i])], ['Close', f(d.c[i])], ['Change', `${chg >= 0 ? '+' : ''}${f(chg)} (${(chg / prev * 100).toFixed(2)}%)`], ['Range', f(d.h[i] - d.l[i])], d.v?.[i] ? ['Volume', Math.round(d.v[i]).toLocaleString()] : null];
    for (const s of ch.scripts) if (s.res && !s.hide) for (const p of s.res.plots.filter(p => !p.hide).slice(0, 6)) { const v = p.data[i - s.res.from]; if (typeof v === 'number' && v === v) rows.push([p.title || s.name, f(v)]); }
    const html = `<div class="dwh"><b>Data window</b><button class="q" aria-label="Close data window">Close</button></div>` + rows.filter(Boolean).map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('');
    if (dw._h !== html) { dw._h = html; dw.innerHTML = html; $1('button', dw).onclick = () => dataWindow(false); }
  }

  /* ── drawing settings: colours, levels, exact price and time ── */
  const DEF = Object.fromEntries(Object.entries(Draw.REC).filter(([, v]) => v.levels).map(([k, v]) => [k, v.levels]));
  const FILLS = ['rect', 'ellipse', 'circle', 'triangle', 'rrect', 'polygon', 'channel', 'flat', 'disjoint', 'regression', 'xabcd', 'prange', 'drange', 'measure', 'arc', 'gannbox', 'note', 'callout'];
  const local = t => new Date((t + lonOff(t)) * 1000).toISOString().slice(0, 16), fromLocal = v => { const t = Date.parse(v + 'Z') / 1000; return t - lonOff(t); };
  function drawing(s = Draw.st.sel) {
    if (!s) return toast('Tap a drawing first');
    const ch = cell().chart, lv = DEF[s.kind];
    const d = open(toolName(s.kind), `<div class="srow"><span>Line colour</span><span class="sctl"><button class="cchip" id="dc"><span style="background:${s.color}"></span></button></span></div>
      ${FILLS.includes(s.kind) ? `<div class="srow"><span>Fill colour</span><span class="sctl"><button class="cchip" id="df"><span style="background:${s.fill || s.color}"></span></button></span></div><div class="srow"><span>Fill strength</span><span class="sctl"><input type="range" id="da" min="0" max="100" value="${Math.round((s.fillA ?? .16) * 100)}"></span></div>` : ''}
      ${s.kind === 'trend' ? `<div class="srow"><span>Carry on left</span><span class="sctl"><input type="checkbox" id="xl" ${s.extL ? 'checked' : ''}></span></div><div class="srow"><span>Carry on right</span><span class="sctl"><input type="checkbox" id="xr" ${s.extR ? 'checked' : ''}></span></div>` : ''}
      ${lv ? `<label class="f">Levels, separated by commas<input id="dl" value="${(s.levels || lv).join(', ')}"></label>` : ''}
      <h3>Exact points</h3>${(s.pts.length > 12 ? s.pts.slice(0, 2) : s.pts).map((p, i) => `<div class="srow"><span>Point ${i + 1}</span><span class="sctl"><input type="number" step="any" data-p="${i}" value="${p.p}" aria-label="Price ${i + 1}" style="width:105px"><input type="datetime-local" data-t="${i}" value="${local(p.t)}" aria-label="Time ${i + 1}"></span></div>`).join('')}
      ${s.kind === 'long' || s.kind === 'short' ? `<label class="f">Reward for each 1 risked<input id="drr" type="number" step="0.1" min="0.1" value="${+(Math.abs(s.pts[2].p - s.pts[0].p) / (Math.abs(s.pts[0].p - s.pts[1].p) || 1)).toFixed(2)}"></label>` : ''}
      <div class="row" style="margin-top:12px"><button class="sec" id="dsave">Save as my default</button><button class="sec" id="dreset">Back to recommended</button></div>
      <div class="row" style="margin-top:8px"><button class="sec" id="dal">${s.alert ? 'Turn line alert off' : 'Alert when price crosses'}</button><button class="sec" id="dfav">${fav.includes(s.kind) ? 'Remove from favourites' : 'Add tool to favourites'}</button></div>`);
    $1('#dc', d).onclick = () => { d.close(); Pro.pick(s.color, v => Draw.edit(s, { color: v }), 'Line colour'); };
    const df = $1('#df', d); if (df) { df.onclick = () => { d.close(); Pro.pick(s.fill || s.color, v => Draw.edit(s, { fill: v }), 'Fill colour'); }; $1('#da', d).oninput = e => Draw.edit(s, { fillA: e.target.value / 100 }); }
    const xl = $1('#xl', d); if (xl) { xl.onchange = () => Draw.edit(s, { extL: xl.checked }); $1('#xr', d).onchange = e => Draw.edit(s, { extR: e.target.checked }); }
    const dl = $1('#dl', d); if (dl) dl.onchange = () => { const v = dl.value.split(',').map(Number).filter(Number.isFinite).slice(0, 16); Draw.edit(s, { levels: v.length ? v : undefined }); };
    const point = (i, patch) => Draw.edit(s, { pts: s.pts.map((p, k) => k === i ? { ...p, ...patch } : p) });
    $$('[data-p]', d).forEach(x => x.onchange = () => { if (x.value) point(+x.dataset.p, { p: +x.value }); });
    $$('[data-t]', d).forEach(x => x.onchange = () => { if (x.value) point(+x.dataset.t, { t: fromLocal(x.value) }); });
    const drr = $1('#drr', d); if (drr) drr.onchange = () => { const v = +drr.value, [e, sl, tp] = s.pts; if (v > 0) Draw.edit(s, { pts: [e, sl, { ...tp, p: +(e.p + (s.kind === 'long' ? 1 : -1) * Math.abs(e.p - sl.p) * v).toFixed(ch.dg) }] }); };
    $1('#dsave', d).onclick = () => { Draw.saveDefault(s); toast(`New ${toolName(s.kind).toLowerCase()} drawings will use these settings`); d.close(); };
    $1('#dreset', d).onclick = () => { Draw.reset(s); Draw.style({}); toast('Back to the recommended settings'); d.close(); };
    $1('#dal', d).onclick = () => { lineAlert(s); d.close(); };
    $1('#dfav', d).onclick = () => { toggleFav(s.kind); d.close(); };
  }

  /* ── alerts from drawn lines ── */
  const LINES = ['hline', 'hray', 'trend', 'ray', 'extline', 'arrow', 'infoline', 'trendangle'];
  function lineAlert(s) {
    if (!LINES.includes(s.kind)) return toast('Line alerts work on straight lines');
    Draw.edit(s, { alert: !s.alert });
    if (s.alert) { try { window.Notification?.requestPermission(); } catch { } toast('Alert on. It works while HazView is open.'); } else toast('Line alert off');
  }
  const side = {};
  function lineValue(s, t) {
    const [a, b] = s.pts;
    if (s.kind === 'hline') return a.p; if (s.kind === 'hray') return t >= a.t ? a.p : null;
    if (!b || a.t === b.t) return null;
    const [l, r] = a.t < b.t ? [a, b] : [b, a];
    if (t < l.t && s.kind !== 'extline') return null;
    if (t > r.t && !['ray', 'extline'].includes(s.kind) && !s.extR) return null;
    return a.p + (b.p - a.p) * (t - a.t) / (b.t - a.t);
  }
  function checkLines() {
    for (const c of cells) {
      const d = c.chart.d; if (!d?.t.length || c.chart.end != null) continue;
      const price = d.c[d.c.length - 1], t = d.t[d.t.length - 1];
      for (const s of Draw.list(c.sym)) {
        if (!s.alert) continue;
        const v = lineValue(s, t); if (v == null) continue;
        const now = price > v ? 1 : price < v ? -1 : 0, was = side[s.id]; if (now) side[s.id] = now;
        if (was && now && was !== now) TV.ui.ring(`${MK[c.sym].name} crossed your ${toolName(s.kind).toLowerCase()} at ${v.toFixed(c.chart.dg)}`);
      }
    }
  }

  /* ── indicator templates ── */
  function templates() {
    const T = get('hzTemplates', []), c = cell(), on = c.scripts.map(id => S.scripts.find(s => s.id === id)).filter(Boolean);
    const d = open('Indicator templates', `<p class="note">Save the set of indicators on this chart, with their settings, and put it back in one tap.</p><div class="row"><input class="f2" id="tn" placeholder="Name, for example Gold scalping" aria-label="Template name" maxlength="40"><button class="go" id="ts">Save this set</button></div>${T.map((t, i) => `<div class="item"><div><b>${esc(t.name)}</b><small>${esc(t.items.map(x => x.name).join(', '))}</small></div><button class="sec" data-use="${i}">Use</button><button class="q" data-rm="${i}">Delete</button></div>`).join('') || '<p class="note">Nothing saved yet.</p>'}`);
    $1('#ts', d).onclick = () => { const name = $1('#tn', d).value.trim(); if (!name) return toast('Give it a name'); if (!on.length) return toast('Add an indicator first'); T.unshift({ name, items: on.map(s => ({ name: s.name, lib: s.lib, code: s.lib ? null : s.code, params: s.params })) }); set('hzTemplates', T.slice(0, 30)); templates(); };
    $$('[data-rm]', d).forEach(b => b.onclick = () => { T.splice(+b.dataset.rm, 1); set('hzTemplates', T); templates(); });
    $$('[data-use]', d).forEach(b => b.onclick = async () => {
      d.close(); c.scripts = [];
      const all = [...INDICATORS, ...LIB];
      for (const it of T[+b.dataset.use].items) {
        try {
          let s = S.scripts.find(x => it.lib ? x.lib === it.lib : x.code === it.code);
          if (!s) s = it.lib ? await fromLib(all.find(x => x.id === it.lib)) : newScript(it.name, it.code, 'me');
          s.params = { ...it.params }; await attach(s);
        } catch (e) { toast(`${it.name} did not load`); }
      }
      save('ui'); refresh();
    });
  }

  /* ── favourite tools ── */
  let fav = get('hzFavs', []);
  function toggleFav(k) { fav = fav.includes(k) ? fav.filter(x => x !== k) : [...fav, k].slice(0, 10); set('hzFavs', fav); favBar(); }
  function favBar() {
    $1('#favs')?.remove(); if (!fav.length) return;
    const bar = el('div'); bar.id = 'favs'; bar.innerHTML = fav.map(k => `<button data-k="${k}">${esc(toolName(k))}</button>`).join('');
    $$('[data-k]', bar).forEach(b => b.onclick = () => Draw.pick(b.dataset.k)); $1('#cells').append(bar); lit();
  }
  const lit = () => $$('#favs [data-k]').forEach(b => b.classList.toggle('on', Draw.st.tool === b.dataset.k));
  function allTools() {
    const groups = [...new Set(Object.values(Draw.TOOLS).map(v => v[2]))];
    const d = open('All drawing tools', `<p class="note">Tap a name to draw with it. Tap the star to keep it on the chart.</p>${groups.map(g => `<h3>${g}</h3><div class="tgrid">${Object.entries(Draw.TOOLS).filter(([, v]) => v[2] === g).map(([k, v]) => `<span><button class="tpick" data-k="${k}">${v[0]}</button><button class="star ${fav.includes(k) ? 'on' : ''}" data-f="${k}" aria-label="Favourite ${v[0]}" aria-pressed="${fav.includes(k)}">${fav.includes(k) ? '\u2605' : '\u2606'}</button></span>`).join('')}</div>`).join('')}`);
    $$('.tpick', d).forEach(b => b.onclick = () => { d.close(); Draw.pick(b.dataset.k); });
    $$('.star', d).forEach(b => b.onclick = () => { toggleFav(b.dataset.f); const on = fav.includes(b.dataset.f); b.classList.toggle('on', on); b.textContent = on ? '\u2605' : '\u2606'; b.setAttribute('aria-pressed', on); });
  }

  /* ── zoom and scroll buttons on each chart ── */
  function nav(c) {
    let n = $1('.cnav', c.el);
    if (!O.nav) return n?.remove();
    if (n) return;
    n = el('div', 'cnav'); n.innerHTML = [['out', 'Zoom out', '\u2212'], ['in', 'Zoom in', '+'], ['left', 'Scroll back', '\u2039'], ['right', 'Scroll forward', '\u203a'], ['end', 'Back to latest price', '\u00bb']].map(([k, t, s]) => `<button data-n="${k}" title="${t}" aria-label="${t}">${s}</button>`).join('');
    $$('[data-n]', n).forEach(b => b.onclick = () => { const ch = c.chart, k = b.dataset.n; if (k === 'in') ch.zoom(1.25, ch.pw / 2); else if (k === 'out') ch.zoom(.8, ch.pw / 2); else if (k === 'end') { Object.assign(ch, { off: 6, pz: 1, po: 0 }); ch.paint(); } else { ch.off += (k === 'left' ? 1 : -1) * Math.round(ch.pw / ch.w / 4); ch.lim(); } });
    c.el.append(n);
  }

  function goToDate() {
    const d = open('Go to date', `<div class="row"><input class="f2" type="date" id="gd" aria-label="Date" min="2003-05-05"><button class="go" id="gg">Go</button></div>`);
    $1('#gg', d).onclick = () => { const v = $1('#gd', d).value; if (!v) return; d.close(); TV.ui.goTo(Date.parse(v + 'T08:00Z') / 1000).catch(e => toast(e.message)); };
  }

  function keys(e) {
    if (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName) || $1('#dlg').open) return;
    const k = e.key.toLowerCase(), ch = cell()?.chart; if (!ch) return;
    if (e.altKey && k === 'g') { e.preventDefault(); goToDate(); }
    else if (e.altKey && k === 'a') { e.preventDefault(); TV.ui.alerts(); }
    else if (e.altKey && k === 'r') { e.preventDefault(); Object.assign(ch, { off: 6, pz: 1, po: 0, w: 7 }); ch.paint(); }
    else if ((e.ctrlKey || e.metaKey) && e.key === 'ArrowUp') { e.preventDefault(); ch.zoom(1.2, ch.pw / 2); }
    else if ((e.ctrlKey || e.metaKey) && e.key === 'ArrowDown') { e.preventDefault(); ch.zoom(.83, ch.pw / 2); }
    else if (!e.altKey && !e.ctrlKey && !e.metaKey && e.target !== ch.cv && !Draw.st.sel && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) { e.preventDefault(); ch.off += e.key === 'ArrowLeft' ? 3 : -3; ch.lim(); }
    else if (e.key === '/') { e.preventDefault(); $1('#indBtn')?.click(); }
  }

  const items = () => [['Compare markets', compare], ['All drawing tools', allTools], ['Object tree', tree], [dw ? 'Close data window' : 'Data window', () => dataWindow()], ['Indicator templates', templates], ['Go to date', goToDate]];

  function init() {
    const od = Chart.prototype.draw;
    Chart.prototype.draw = function () { od.call(this); if (dw && this === cell()?.chart) fill(this); };
    Draw.onChange(lit);
    document.addEventListener('keydown', keys);
    setInterval(() => { if (typeof cells === 'undefined') return; cells.forEach(c => { nav(c); if (cmp.length && c.chart.d && (c.cmpKey !== c.sym + c.tf + cmp.join())) { c.cmpKey = c.sym + c.tf + cmp.join(); loadCmp(c); } else if (!cmp.length && c.chart.cmp?.length) { c.chart.cmp = []; c.chart.paint(); } }); checkLines(); }, 1500);
    favBar(); if (get('hzDataWin', false)) dataWindow(true);
  }
  return { init, items, compare, tree, drawing, templates, allTools, goToDate, dataWindow, lineValue };
})();
