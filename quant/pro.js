/* HazView chart tools: colour picker, chart settings, right-click menu, picture of the chart, drawing style bar, shortcuts. */
const Pro = (() => {
  const U = () => TV.ui, $1 = (s, r = document) => r.querySelector(s), all = (s, r = document) => [...r.querySelectorAll(s)];
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };

  /* ── colour ── */
  const hex2 = v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0');
  const toRgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
  const toHsv = h => { const [r, g, b] = toRgb(h).map(v => v / 255), mx = Math.max(r, g, b), d = mx - Math.min(r, g, b); let H = !d ? 0 : mx === r ? ((g - b) / d + 6) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; return [H * 60, mx ? d / mx : 0, mx]; };
  const fromHsv = (H, S, V) => '#' + [5, 3, 1].map(n => { const k = (n + H / 60) % 6; return hex2(255 * (V - V * S * Math.max(0, Math.min(k, 4 - k, 1)))); }).join('');
  const hsl = (h, s, l) => { const a = s * Math.min(l, 1 - l), f = n => { const k = (n + h / 30) % 12; return hex2(255 * (l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)))); }; return '#' + f(0) + f(8) + f(4); };
  const HUES = [0, 28, 45, 90, 145, 172, 195, 217, 265, 320];
  const SWATCHES = [...Array.from({ length: 10 }, (_, i) => hsl(220, .06, 1 - i / 9)), ...HUES.map(h => hsl(h, .88, .55)), ...[.84, .72, .62, .42, .3, .18].flatMap(l => HUES.map(h => hsl(h, .72, l)))];
  const recent = () => { try { return JSON.parse(localStorage.getItem('hzRecent') || '[]'); } catch { return []; } };
  const remember = c => { try { localStorage.setItem('hzRecent', JSON.stringify([c, ...recent().filter(x => x !== c)].slice(0, 10))); } catch { } };

  function wheel(cv) {
    const n = cv.width, x = cv.getContext('2d'), img = x.createImageData(n, n), R = n / 2;
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const dx = i - R + .5, dy = j - R + .5, d = Math.hypot(dx, dy); if (d > R) continue; const c = toRgb(fromHsv((Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360, Math.min(1, d / (R - 1)), 1)), k = (j * n + i) * 4; img.data[k] = c[0]; img.data[k + 1] = c[1]; img.data[k + 2] = c[2]; img.data[k + 3] = 255 * Math.min(1, R - d); }
    x.putImageData(img, 0, 0);
  }
  function pick(value, onChange, title = 'Colour') {
    let d = $1('#cpk'); if (!d) { d = el('dialog'); d.id = 'cpk'; document.body.append(d); d.addEventListener('click', e => { if (e.target === d) d.close(); }); }
    let [H, S, V] = toHsv(value.slice(0, 7)), A = value.length > 7 ? parseInt(value.slice(7, 9), 16) / 255 : 1;
    const out = () => fromHsv(H, S, V) + (A < .995 ? hex2(A * 255) : '');
    const sw = c => `<button class="sw" data-v="${c}" style="background:${c}" aria-label="Colour ${c}" title="${c}"></button>`;
    d.innerHTML = `<div class="tvh"><h2>${title}</h2><button class="sec" id="cpx">Done</button></div>
      <div class="swg">${SWATCHES.map(sw).join('')}</div>${recent().length ? `<div class="swg rec">${recent().map(sw).join('')}</div>` : ''}
      <div class="cpw"><div class="whl"><canvas id="whl" width="360" height="360" aria-label="Colour wheel"></canvas><i id="dot"></i></div>
      <div class="cps"><label>Brightness<input type="range" id="cpv" min="0" max="100"></label><label>Solid<input type="range" id="cpa" min="0" max="100"></label>
      <div class="hexr"><span id="chip"></span><input id="cph" maxlength="9" spellcheck="false" aria-label="Hex colour"></div></div></div>`;
    const show = skipHex => { const c = out(), r = 50 * S, a = H * Math.PI / 180; $1('#dot', d).style.cssText = `left:${50 + r * Math.cos(a)}%;top:${50 + r * Math.sin(a)}%;background:${fromHsv(H, S, V)}`; $1('#whl', d).style.filter = `brightness(${.25 + .75 * V})`; $1('#cpv', d).value = V * 100; $1('#cpa', d).value = A * 100; $1('#chip', d).style.background = c; if (!skipHex) $1('#cph', d).value = c.toUpperCase(); };
    const set = skipHex => { show(skipHex); onChange(out()); };
    const cv = $1('#whl', d); wheel(cv);
    const at = e => { const r = cv.getBoundingClientRect(), dx = e.clientX - r.left - r.width / 2, dy = e.clientY - r.top - r.height / 2; H = (Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360; S = Math.min(1, Math.hypot(dx, dy) / (r.width / 2)); if (V < .15) V = 1; set(); };
    cv.onpointerdown = e => { cv.setPointerCapture(e.pointerId); at(e); cv.onpointermove = at; }; cv.onpointerup = cv.onpointercancel = () => { cv.onpointermove = null; };
    $1('#cpv', d).oninput = e => { V = e.target.value / 100; set(); }; $1('#cpa', d).oninput = e => { A = e.target.value / 100; set(); };
    $1('#cph', d).oninput = e => { let v = e.target.value.trim(); if (v[0] !== '#') v = '#' + v; if (!/^#([0-9a-f]{6}|[0-9a-f]{8})$/i.test(v)) return; [H, S, V] = toHsv(v); A = v.length > 7 ? parseInt(v.slice(7), 16) / 255 : 1; set(true); };
    all('.sw', d).forEach(b => b.onclick = () => { [H, S, V] = toHsv(b.dataset.v); set(); });
    $1('#cpx', d).onclick = () => d.close(); d.onclose = () => remember(out());
    d.showModal(); show();
  }

  /* ── chart settings ── */
  const TABS = [['symbol', 'Candles'], ['status', 'Status line'], ['scales', 'Scales and lines'], ['canvas', 'Canvas'], ['looks', 'Looks']];
  let tabNow = 'symbol';
  const colourNow = k => (U().P.colors || {})[k] || K[k] || (k === 'wu' || k === 'bu' ? K.up : k === 'wd' || k === 'bd' ? K.dn : k === 'bg2' ? K.bg : k === 'cross' ? '#9fb4c0' : K.grid);
  const save = () => { U().saveP(); U().apply(); };
  const colour = (k, v) => { (U().P.colors ||= {})[k] = v; save(); };
  const opt = (k, v) => { (U().P.opt ||= {})[k] = v; save(); };
  const chip = (k, label) => `<button class="cchip" data-c="${k}" title="${label}" aria-label="${label}"><span style="background:${colourNow(k)}"></span></button>`;
  const row = (label, ...kids) => `<div class="srow"><span>${label}</span><span class="sctl">${kids.join('')}</span></div>`;
  const sw = (k, on) => `<label class="sw1"><input type="checkbox" data-o="${k}" ${on ? 'checked' : ''} aria-label="${k}"><i></i></label>`;
  const sel = (k, list, cur) => `<select data-s="${k}" aria-label="${k}">${list.map(([v, n]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${n}</option>`).join('')}</select>`;
  const ZONES = [['Europe/London', 'London'], ['UTC+0', 'UTC'], ['America/New_York', 'New York'], ['America/Chicago', 'Chicago'], ['America/Los_Angeles', 'Los Angeles'], ['Europe/Berlin', 'Berlin'], ['Asia/Dubai', 'Dubai'], ['Asia/Hong_Kong', 'Hong Kong'], ['Asia/Tokyo', 'Tokyo'], ['Asia/Singapore', 'Singapore']];
  const userLooks = () => U().P.looks || [];

  function body() {
    const c = cell(), P = U().P;
    if (tabNow === 'symbol') return `<h3>Chart type</h3><div class="chips">${Types.LIST.map(([v, n]) => `<button class="sec" data-ty="${v}" aria-pressed="${v === U().typeOf()}">${n}</button>`).join('')}</div>
      <h3>Colours, rising then falling</h3>${row('Candle body', chip('up', 'Rising candle'), chip('dn', 'Falling candle'))}${row('Borders', chip('bu', 'Rising border'), chip('bd', 'Falling border'))}${row('Wicks', chip('wu', 'Rising wick'), chip('wd', 'Falling wick'))}
      <h3>Data</h3>${row('Decimal places', sel('dg', [['', 'Default'], [0, '0'], [1, '1'], [2, '2'], [3, '3'], [5, '5']], O.dg ?? ''))}${row('Time zone', sel('tz', ZONES, O.tz))}`;
    if (tabNow === 'status') return `${row('Market name', sw('stName', O.stName !== false))}${row('Open, high, low, close', sw('stOHLC', O.stOHLC === true))}${row('Change', sw('stChange', O.stChange !== false))}${row('Indicator names', sw('stTitles', O.stTitles !== false))}${row('Volume bars', sw('volume', P.volume))}`;
    if (tabNow === 'scales') return `${row('Countdown to candle close', sw('countdown', O.countdown))}${row('Current price line', sw('lastLine', O.lastLine))}${row('Percentage scale', sw('percent', O.percent))}${row('Log scale', sw('log', c.chart.log))}${row('Upside down', sw('invert', O.invert))}${row('Indexed to 100', sw('indexed', O.indexed))}${row('Session shading', sw('sessions', O.sessions))}${row('Previous day high and low', sw('prevDay', O.prevDay))}${row('Zoom buttons on the chart', sw('nav', O.nav))}${row('Crosshair line', sel('crossStyle', [['dash', 'Dashed'], ['dot', 'Dotted'], ['solid', 'Solid']], O.crossStyle))}${row('Crosshair colour', chip('cross', 'Crosshair'))}${row('Text size', sel('fs', [[10, 'Small'], [11.5, 'Normal'], [13, 'Large'], [15, 'Extra large']], O.fs))}`;
    if (tabNow === 'canvas') return `${row('Background', chip('bg', 'Background'))}${row('Fade to a second colour', sw('gradient', O.gradient), chip('bg2', 'Bottom colour'))}${row('Upright grid lines', sw('gridV', O.gridV), chip('gridV', 'Upright grid colour'))}${row('Level grid lines', sw('gridH', O.gridH), chip('gridH', 'Level grid colour'))}${row('Watermark', sw('watermark', O.watermark))}${row('Space on the right', sel('right', [[2, 'None'], [6, 'Small'], [20, 'Medium'], [50, 'Large']], O.right ?? 6))}`;
    return `<h3>Ready-made</h3><div class="chips">${Object.entries(U().PRESETS).map(([n, k]) => `<button class="sec look" data-look="${n}"><i style="background:${k.up || '#089981'}"></i><i style="background:${k.dn || '#f23645'}"></i>${n}</button>`).join('')}</div>
      <h3>Yours</h3><div class="chips">${userLooks().map((l, i) => `<span class="mine"><button class="sec look" data-mine="${i}"><i style="background:${l.colors.up || K.up}"></i><i style="background:${l.colors.dn || K.dn}"></i>${esc(l.name)}</button><button data-del="${i}" aria-label="Delete ${esc(l.name)}" title="Delete">×</button></span>`).join('') || '<p class="note">Save the way your chart looks now and get it back in one tap.</p>'}</div>
      <div class="hexr"><input id="lookName" maxlength="30" placeholder="Name this look" aria-label="Name this look"><button class="go" id="lookSave">Save</button></div>`;
  }
  /* Changes show on the chart straight away and are kept only with Save. Cancel, or closing the window, puts it back. */
  let before = null;
  function takeBack() {
    if (!before) return; const P = U().P, was = before; before = null;
    P.colors = was.colors; P.opt = was.opt; P.volume = was.volume; cells.forEach((c, i) => { c.chart.log = was.log[i]; });
    U().theme(was.theme); $('#ctype').value = was.type; U().chartType(was.type); cells.forEach(c => drawCell(c));
  }
  function settings(tab) {
    if (tab) tabNow = tab;
    const P0 = U().P; before ||= { colors: { ...P0.colors }, opt: { ...P0.opt }, volume: P0.volume, theme: P0.theme, type: U().typeOf(), log: cells.map(c => c.chart.log) };
    dlg(`<div class="tvh"><h2>Chart settings</h2><button class="sec" id="tvx">Cancel</button></div><div class="set"><nav>${TABS.map(([k, n]) => `<button data-tab="${k}" aria-selected="${k === tabNow}">${n}</button>`).join('')}</nav><div class="pane">${body()}</div></div><div class="setf"><button class="sec" id="setReset">Reset to default</button><button class="go" id="setSave">Save</button></div>`, null, takeBack);
    const d = $('#dlg'), again = () => { const y = $1('.pane', d).scrollTop; settings(); $1('.pane', $('#dlg')).scrollTop = y; };
    d.classList.add('wide'); d.addEventListener('close', () => d.classList.remove('wide'), { once: true });
    $1('#tvx', d).onclick = () => d.close();
    $1('#setSave', d).onclick = () => { before = null; U().saveP(); d.close(); toast('Saved'); };
    all('[data-tab]', d).forEach(b => b.onclick = () => settings(b.dataset.tab));
    all('[data-c]', d).forEach(b => b.onclick = () => pick(colourNow(b.dataset.c).slice(0, 9).match(/^#[0-9a-f]{6}([0-9a-f]{2})?$/i)?.[0] || '#2a2d34', v => { colour(b.dataset.c, v); b.firstElementChild.style.background = v; }, b.title));
    all('[data-o]', d).forEach(i => i.onchange = () => { const k = i.dataset.o, on = i.checked; if (k === 'log') { cells.forEach(c => { c.chart.log = on; c.chart.paint(); }); return; } if (k === 'volume') { U().P.volume = on; return save(); } opt(k, on); cells.forEach(c => drawCell(c)); });
    all('[data-s]', d).forEach(s => s.onchange = () => { const k = s.dataset.s, v = s.value; opt(k, k === 'tz' || k === 'crossStyle' ? v : v === '' ? undefined : +v); if (k === 'right') cells.forEach(c => c.chart.off = +v); cells.forEach(c => drawCell(c)); });
    all('[data-ty]', d).forEach(b => b.onclick = () => { all('[data-ty]', d).forEach(x => x.setAttribute('aria-pressed', x === b)); $('#ctype').value = b.dataset.ty; U().chartType(b.dataset.ty); });
    all('[data-look]', d).forEach(b => b.onclick = () => { U().P.colors = { ...U().PRESETS[b.dataset.look] }; U().theme(b.dataset.look === 'Paper' ? 'light' : 'dark'); });
    all('[data-mine]', d).forEach(b => b.onclick = () => { const l = userLooks()[+b.dataset.mine]; U().P.colors = { ...l.colors }; U().P.opt = { ...l.opt }; U().theme(l.theme); cells.forEach(c => drawCell(c)); });
    all('[data-del]', d).forEach(b => b.onclick = () => { U().P.looks.splice(+b.dataset.del, 1); U().saveP(); again(); });
    const ls = $1('#lookSave', d); if (ls) ls.onclick = () => { const name = $1('#lookName', d).value.trim(); if (!name) return toast('Give it a name first'); (U().P.looks ||= []).push({ name, theme: U().P.theme, colors: { ...U().P.colors }, opt: { ...U().P.opt } }); U().saveP(); again(); };
    $1('#setReset', d).onclick = () => { U().P.colors = {}; U().P.opt = {}; cells.forEach(c => { c.chart.log = false; }); U().theme(U().P.theme); cells.forEach(c => drawCell(c)); again(); };
  }

  /* ── picture of the chart ── */
  function snapshot() {
    const c = cell(), cv = c.chart.cv, out = document.createElement('canvas'); out.width = cv.width; out.height = cv.height; const x = out.getContext('2d'), q = cv.width / c.chart.W;
    x.drawImage(cv, 0, 0); x.scale(q, q); x.fillStyle = K.ink; x.font = '600 13px HV,sans-serif'; x.fillText(`${c.sym} ${tfName(c.tf)}  ·  HazView`, 10, 18);
    out.toBlob(async b => {
      const name = `HazView-${c.sym}-${tfName(c.tf)}-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-')}.png`, file = new File([b], name, { type: 'image/png' });
      if (matchMedia('(pointer:coarse)').matches && navigator.canShare?.({ files: [file] })) return navigator.share({ files: [file] }).catch(() => { });
      const a = el('a'); a.href = URL.createObjectURL(b); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    });
  }

  /* ── right-click ── */
  /* Right-click (press and hold on a phone): everything you can do from the spot you pressed. */
  function menu(e) {
    const c = cells.find(k => k.chart.cv === e.target); if (!c || !c.chart.sc) return; e.preventDefault();
    openMenu(c, e.clientX, e.clientY);
  }
  function openMenu(c, x, yy) {
    setActive(cells.indexOf(c));
    const ch = c.chart, r = ch.cv.getBoundingClientRect(), px = x - r.left, y = yy - r.top;
    const inPlot = y < ch.sc.h && px < ch.pw, price = y < ch.sc.h ? ch.price(y).toFixed(ch.dg) : null, t = ch.tOf(Math.max(0, ch.iOf(px)));
    const on = inPlot ? Draw.pickAt(ch, px, y) : null;
    const at = { getBoundingClientRect: () => new DOMRect(x, yy, 0, 0) };
    const sub = items => () => setTimeout(() => pop(at, items), 0), jv = text => () => Jarvis.handle(text, false, TVBasic);
    const put = (kind, pts) => () => Draw.create(ch, c.sym, kind, pts);
    const later = n => ch.tOf(ch.idx(t) + n), p = +price;
    const draw = price ? [
      [`Horizontal line at ${price}`, put('hline', [{ t, p }])],
      [`Ray from here`, put('hray', [{ t, p }])],
      ['Vertical line here', put('vline', [{ t, p }])],
      ['Zone here', put('rect', [{ t, p: ch.price(y - 14) }, { t: later(20), p: ch.price(y + 14) }])],
      ['Long position from here', put('long', [{ t, p }])],
      ['Short position from here', put('short', [{ t, p }])],
      ['Text here', put('text', [{ t, p }])]
    ] : [];
    const lines = on ? [
      [`Settings for this drawing`, () => More.drawing(on)],
      [on.text ? 'Edit its wording' : 'Give it a label', () => Draw.editText(on)],
      ['Duplicate it', () => { Draw.copy(on); Draw.paste(); }],
      [on.locked ? 'Unlock it' : 'Lock it in place', () => Draw.edit(on, { locked: !on.locked })],
      ['Delete it', () => Draw.delete(on)]
    ] : [];
    setTimeout(() => pop(at, [
      ...lines,
      ['Reset the view', () => { Object.assign(ch, { pz: 1, po: 0, off: O.right ?? 6, w: 7 }); ch.paint(); }, 'Back to the latest candle'],
      ['Analyse this chart', jv('analyse the chart'), 'Jarvis marks it up and reads it'],
      ['Mark the zones  ›', sub([['Strongest zones', jv('mark the zones')], ['On every timeframe', jv('mark the zones on all timeframes')], ['Order blocks', jv('mark order blocks')], ['Fair value gaps', jv('mark fair value gaps')], ['Supply and demand', jv('mark supply and demand')], ['Support and resistance', jv('mark support and resistance')], ['Liquidity', jv('mark liquidity')], ['Previous day and Asia levels', jv('mark key levels')], ['Trend lines', jv('draw trend lines')], ['Fibonacci on the last swing', jv('draw the fib')]])],
      price ? ['Draw here  ›', sub(draw)] : null,
      price ? [`Alert me at ${price}`, () => TV.command(`set alert at ${price}`)] : null,
      price ? [`Copy ${price}`, () => navigator.clipboard?.writeText(price).then(() => toast('Copied ' + price))] : null,
      ['Paste drawing', () => Draw.paste()],
      ['Change timeframe  ›', sub([1, 5, 15, 30, 60, 240, 1440, 10080].map(m => [tfName(m) + (m === c.tf ? '  •' : ''), () => setTf(m).catch(k => toast(k.message))]))],
      ['Add an indicator', () => TVBasic('indicators')],
      ['Bot trades on or off', () => TVBasic('toggle bot trades')],
      ['Pine editor', () => Editor.open()],
      ['Object tree', () => More.tree()],
      ['Compare markets', () => More.compare()],
      ['Save a picture', snapshot],
      ['Chart settings', () => settings()],
      ['Clean up the chart…', () => cleanUp(c), 'Choose what to take off']
    ]), 0);
  }
  function cleanUp(c) {
    const n = Draw.count(c.sym), k = c.scripts.length;
    const row = (id, label, on) => `<label class="srow"><span>${label}</span><span class="sctl"><input type="checkbox" id="${id}" ${on ? 'checked' : ''}></span></label>`;
    dlg(`<h2>Clean up the chart</h2><p class="note">Tick what to take off. Your saved scripts are kept, and drawings come back with Undo.</p><form>${row('cd', `Drawings and zones (${n})`, true)}${row('ci', `Indicators (${k})`, true)}${row('cb', 'Bot trades', true)}<div class="row" style="margin-top:12px"><button class="go">Take them off</button></div></form>`, () => {
      const v = id => document.querySelector('#' + id).checked;
      if (v('cd')) { Jarvis.stop(c.sym); Draw.clear(c.sym); }
      if (v('ci')) for (const id of [...c.scripts]) detach({ id });
      if (v('cb')) TVBasic('hide bot trades');
      document.querySelector('#dlg').close(); toast('Chart cleaned');
    });
  }
  /* A finger held still for half a second opens the same menu. */
  function hold() {
    let timer = 0, at = null;
    const stop = () => { clearTimeout(timer); timer = 0; };
    $('#cells').addEventListener('pointerdown', e => {
      stop(); if (e.pointerType === 'mouse' || !e.isPrimary || Draw.st.tool) return;
      const c = cells.find(k => k.chart.cv === e.target); if (!c?.chart.sc) return;
      at = { x: e.clientX, y: e.clientY };
      timer = setTimeout(() => {
        timer = 0; openMenu(c, at.x, at.y);
        // lifting the finger sends one click, which must not close the menu that just opened
        const eat = k => { k.stopPropagation(); k.preventDefault(); window.removeEventListener('click', eat, true); };
        window.addEventListener('click', eat, true);
        window.addEventListener('pointerup', () => setTimeout(() => window.removeEventListener('click', eat, true), 400), { once: true, capture: true });
      }, 550);
    }, true);
    $('#cells').addEventListener('pointermove', e => { if (timer && (!e.isPrimary || Math.hypot(e.clientX - at.x, e.clientY - at.y) > 9)) stop(); }, true);
    for (const n of ['pointerup', 'pointercancel']) $('#cells').addEventListener(n, stop, true);
  }

  /* ── style bar for the drawing you picked ── */
  function drawBar() {
    let bar = $1('#dstyle2'); const s = Draw.st.sel;
    if (!s) return bar?.remove();
    if (!bar) { bar = el('div'); bar.id = 'dstyle2'; $('#cells').append(bar); }
    bar.innerHTML = `<button class="cchip" data-a1="col" title="Colour" aria-label="Colour"><span style="background:${s.color}"></span></button>
      <select data-a1="width" aria-label="Line thickness">${[1, 2, 3, 4, 6].map(w => `<option value="${w}" ${(s.width || 2) === w ? 'selected' : ''}>${w} px</option>`).join('')}</select>
      <select data-a1="dash" aria-label="Line style">${[['', 'Solid'], ['dash', 'Dashed'], ['dot', 'Dotted']].map(([v, n]) => `<option value="${v}" ${(s.dash || '') === v ? 'selected' : ''}>${n}</option>`).join('')}</select>
      ${['text'].includes(s.kind) ? '<button data-a1="text">Edit text</button>' : ''}<button data-a1="more">Settings</button><button data-a1="copy">Duplicate</button><button data-a1="del" class="bad">Delete</button>`;
    $1('[data-a1=col]', bar).onclick = () => pick(s.color, v => { Draw.style({ color: v }); }, 'Drawing colour');
    $1('[data-a1=width]', bar).onchange = e => Draw.style({ width: +e.target.value });
    $1('[data-a1=dash]', bar).onchange = e => Draw.style({ dash: e.target.value });
    const t = $1('[data-a1=text]', bar); if (t) t.onclick = () => Draw.editText(s);
    $1('[data-a1=copy]', bar).onclick = () => { const up = cell().chart.sc, step = (up.max - up.min) * .03; { Draw.copy(s); Draw.paste(); } };
    $1('[data-a1=more]', bar).onclick = () => More.drawing(s);
    $1('[data-a1=del]', bar).onclick = () => Draw.remove();
  }

  /* ── keys: type a market name, or a number then Enter for the timeframe ── */
  let typed = '';
  function keys(e) {
    if (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName) || $('#dlg').open || e.ctrlKey || e.metaKey) return;
    if (e.altKey) { const k = e.key.toLowerCase(); if (k === 's') { e.preventDefault(); snapshot(); } if (k === 'i') { e.preventDefault(); opt('invert', !O.invert); } if (k === 'p') { e.preventDefault(); opt('percent', !O.percent); } return; }
    if (/^\d$/.test(e.key)) { typed += e.key; return toast(`Timeframe: ${typed} minutes. Press Enter.`); }
    if (e.key === 'Enter' && typed) { const n = +typed; typed = ''; e.preventDefault(); return void setTf(n).catch(x => toast(x.message)); }
    if (e.key === 'Escape') typed = '';
    if (/^[a-z]$/i.test(e.key) && !typed) { e.preventDefault(); U().search(e.key); }
  }

  function init() {
    $('#cells').addEventListener('contextmenu', menu);
    hold();
    Draw.onChange(drawBar);
    document.addEventListener('keydown', keys);
    setInterval(() => { if (!document.hidden && O.countdown) cells.forEach(c => { if (c.chart.left) c.chart.paint(); }); }, 1000);
  }
  return { init, settings, pick, snapshot };
})();
