/* The Pine editor: a full-screen place to create, edit, search, rename and delete indicators and strategies.
   Scripts are the same ones the chart runs, so anything saved here shows up everywhere else. */
'use strict';
const Editor = (() => {
  const q1 = (q, el = document) => el.querySelector(q);
  const isStrategy = code => /^\s*strategy\s*\(/m.test(code);
  const NEW = {
    indicator: ['My indicator', '//@version=6\nindicator("My indicator", overlay=true)\n\nlength = input.int(20, "Length", minval=1)\nplot(ta.ema(close, length), "Average", color=#2962ff, linewidth=2)\n'],
    strategy: ['My strategy', '//@version=6\nstrategy("My strategy", overlay=true, initial_capital=10000, default_qty_type=strategy.percent_of_equity, default_qty_value=100)\n\nfastLen = input.int(20, "Fast average", minval=2)\nslowLen = input.int(60, "Slow average", minval=5)\nstopAtr = input.float(2.0, "Stop (ATRs)", step=0.1)\nreward  = input.float(2.0, "Target (times the stop)", step=0.1)\n\nfast = ta.ema(close, fastLen)\nslow = ta.ema(close, slowLen)\natr  = ta.atr(14)\n\nif ta.crossover(fast, slow) and strategy.position_size == 0\n    strategy.entry("Buy", strategy.long)\n    strategy.exit("Buy exit", "Buy", stop=close - atr * stopAtr, limit=close + atr * stopAtr * reward)\nif ta.crossunder(fast, slow) and strategy.position_size == 0\n    strategy.entry("Sell", strategy.short)\n    strategy.exit("Sell exit", "Sell", stop=close + atr * stopAtr, limit=close - atr * stopAtr * reward)\n\nplot(fast, "Fast", color=#26a69a)\nplot(slow, "Slow", color=#ef5350)\n'],
  };
  let el = null, doc = null, dirty = false, undo = null;      // doc: what is in the editor. doc.s is the saved script, if there is one.

  const mine = () => [...S.scripts].reverse();
  const builtIn = () => INDICATORS.filter(i => !S.scripts.some(s => s.lib === i.id));
  const starters = () => LIB.filter(l => !S.scripts.some(s => s.lib === l.id));
  const onChart = id => cells.some(c => c.scripts.includes(id));

  function build() {
    el = document.createElement('section'); el.id = 'pine'; el.hidden = true; el.tabIndex = -1; el.setAttribute('aria-label', 'Pine editor');
    el.innerHTML = `<header><b>Pine editor</b><button class="sec" id="pnewI">New indicator</button><button class="sec" id="pnewS">New strategy</button><span class="grow"></span><button class="sec" id="pback">Back to list</button><button class="sec" id="pclose">Close</button></header>
<div class="pbody"><aside><input id="pq" type="search" placeholder="Search indicators and strategies" aria-label="Search indicators and strategies" autocomplete="off">
<div class="pfilter" role="group" aria-label="Show"><button data-f="all" aria-pressed="true">All</button><button data-f="indicator" aria-pressed="false">Indicators</button><button data-f="strategy" aria-pressed="false">Strategies</button></div><div id="plist"></div></aside>
<main><div class="pbar"><input id="pname" aria-label="Script name" maxlength="70" autocomplete="off"><span id="pkind"></span><span class="grow"></span>
<button class="go" id="padd">Add to chart</button><button class="sec" id="psave">Save</button><button class="sec" id="pdup">Make a copy</button><button class="sec" id="pmore">More</button><button class="sec danger" id="pdel">Delete</button></div>
<div class="pcode"><pre id="pgut" aria-hidden="true"></pre><div class="pwrap"><pre id="phl" aria-hidden="true"></pre><textarea id="psrc" spellcheck="false" autocapitalize="off" autocorrect="off" wrap="off" aria-label="Pine Script code"></textarea></div></div>
<div id="pout" role="status"></div><div class="pfoot"><span id="ppos">Line 1, column 1</span><span class="grow"></span><span>Pine Script v6</span><span class="phint">Ctrl+S saves, Ctrl+Enter runs</span></div></main></div>`;
    document.body.append(el);
    q1('#pclose', el).onclick = close;
    q1('#pback', el).onclick = () => el.classList.remove('editing');
    q1('#pnewI', el).onclick = () => create('indicator');
    q1('#pnewS', el).onclick = () => create('strategy');
    q1('#pq', el).oninput = list;
    el.querySelectorAll('[data-f]').forEach(b => b.onclick = () => { el.querySelectorAll('[data-f]').forEach(x => x.setAttribute('aria-pressed', x === b)); list(); });
    const t = q1('#psrc', el);
    t.oninput = () => { dirty = true; gutter(); state(); };
    t.onscroll = follow; t.onkeyup = t.onclick = t.onselect = where;
    t.onkeydown = e => { if (e.key === 'Tab' && !e.shiftKey) { e.preventDefault(); t.setRangeText('    ', t.selectionStart, t.selectionEnd, 'end'); t.oninput(); } if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); } };
    q1('#pname', el).oninput = () => { dirty = true; state(); };
    q1('#psave', el).onclick = () => { save_(); };
    q1('#padd', el).onclick = run;
    q1('#pdup', el).onclick = duplicate;
    q1('#pdel', el).onclick = remove;
    q1('#pmore', el).onclick = e => { e.stopPropagation(); more(e.currentTarget); };
    // Keys typed while the editor is open belong to the editor, not to the chart behind it.
    window.addEventListener('keydown', e => {
      if (el.hidden || $('#dlg').open) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); e.stopPropagation(); save_(); return; }
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); return; }
      if (!el.contains(e.target)) e.stopPropagation();
    }, true);
  }

  /* Colouring like a proper code editor: a highlighted copy sits exactly behind the text you type in. */
  const TOKEN = /(\/\/[^\n]*)|("(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?)|(#[0-9a-fA-F]{6,8}\b|\b\d+(?:\.\d+)?\b)|\b(if|else|for|while|switch|var|varip|and|or|not|true|false|import|export|method|type|to|by|break|continue|in)\b|\b(indicator|strategy|library|plot\w*|hline|fill|bgcolor|barcolor|alert\w*|input|ta|math|str|array|map|matrix|color|line|label|box|table|request|syminfo|timeframe|barstate|size|shape|location|position|format)\b|\b([A-Za-z_]\w*)(?=\()|\b(open|high|low|close|volume|time|hl2|hlc3|ohlc4|bar_index|na)\b/g;
  const KIND = ['c', 's', 'n', 'k', 'b', 'f', 'v'];
  const paintCode = () => { q1('#phl', el).innerHTML = q1('#psrc', el).value.replace(/[&<>]|$/g, m => m === '&' ? '\u0001' : m === '<' ? '\u0002' : m === '>' ? '\u0003' : m).replace(TOKEN, (m, ...g) => `<i class="t${KIND[g.findIndex((x, i) => i < 7 && x !== undefined)]}">${m}</i>`).replace(/\u0001/g, '&amp;').replace(/\u0002/g, '&lt;').replace(/\u0003/g, '&gt;') + '\n '; };
  const follow = () => { const t = q1('#psrc', el); q1('#pgut', el).scrollTop = t.scrollTop; q1('#phl', el).style.transform = `translate(${-t.scrollLeft}px, ${-t.scrollTop}px)`; };
  const where = () => { const t = q1('#psrc', el), up = t.value.slice(0, t.selectionStart).split('\n'); q1('#ppos', el).textContent = `Line ${up.length}, column ${up[up.length - 1].length + 1}`; };
  function gutter() { q1('#pgut', el).textContent = q1('#psrc', el).value.split('\n').map((_, i) => i + 1).join('\n') + '\n '; paintCode(); follow(); }

  function list() {
    const q = q1('#pq', el).value.trim().toLowerCase(), f = q1('[data-f][aria-pressed="true"]', el).dataset.f;
    const kind = x => x.code != null ? (isStrategy(x.code) ? 'strategy' : 'indicator') : 'indicator';
    const match = x => (f === 'all' || kind(x) === f) && (!q || `${x.name} ${x.about || ''} ${x.group || ''} ${x.code || ''}`.toLowerCase().includes(q));
    const row = (key, x, note) => `<button class="prow" data-k="${esc(key)}" aria-current="${doc?.key === key}"><span>${esc(x.name)}</span><small>${esc(note)}</small></button>`;
    const group = (title, rows) => rows.length ? `<h3>${esc(title)}</h3>${rows.join('')}` : '';
    const own = mine().filter(match).map(s => row('s:' + s.id, s, `${isStrategy(s.code) ? 'Strategy' : 'Indicator'}${onChart(s.id) ? ', on the chart' : ''}`));
    const hz = builtIn().filter(i => i.group === 'Hazway' && match(i)).map(i => row('b:' + i.id, i, i.about || 'Indicator'));
    const st = starters().filter(match).map(l => row('l:' + l.id, l, isStrategy(l.code || '') ? 'Strategy' : 'Indicator'));
    const groups = [...new Set(INDICATORS.map(i => i.group))].filter(g => g !== 'Hazway');
    q1('#plist', el).innerHTML = group('My scripts', own) + group('Hazway', hz) + group('Ready-made strategies and scripts', st)
      + groups.map(g => group(g, builtIn().filter(i => i.group === g && match(i)).map(i => row('b:' + i.id, i, 'Built in')))).join('')
      || '<p class="note">Nothing matches that. Try another word, or make a new one.</p>';
    if (undo) { q1('#plist', el).insertAdjacentHTML('afterbegin', `<div class="pundo"><span>Deleted "${esc(undo.s.name)}"</span><button class="sec" id="pundo">Undo</button></div>`); q1('#pundo', el).onclick = undo.back; }
    q1('#plist', el).querySelectorAll('[data-k]').forEach(b => b.onclick = () => leave(() => openKey(b.dataset.k)));
  }

  /* Never throw away typing without asking. */
  function leave(then) {
    if (!dirty) return then();
    dlg(`<h2>Save your changes?</h2><p class="note">"${esc(q1('#pname', el).value)}" has changes that are not saved.</p><form><div class="row"><button class="go">Save</button><button type="button" class="sec" id="pdrop">Discard changes</button><button type="button" class="sec" data-x>Keep editing</button></div></form>`, () => { save_(); then(); });
    $('#pdrop').onclick = () => { $('#dlg').close(); dirty = false; then(); };
  }

  async function source(x) {
    if (x.code != null) return x.code;
    const r = await fetch(x.file); if (!r.ok) throw new Error('That script did not load'); return r.text();
  }

  async function openKey(key) {
    const [type, id] = [key[0], key.slice(2)];
    try {
      if (type === 's') { const s = S.scripts.find(x => x.id === id); if (!s) return; load({ key, s, name: s.name, code: s.code }); }
      else { const x = (type === 'b' ? INDICATORS : LIB).find(i => i.id === id); load({ key, lib: x, name: x.name, code: await source(x) }); }
    } catch (e) { toast(e.message); }
  }

  function load(d) {
    doc = d; dirty = false;
    q1('#pname', el).value = d.name; const t = q1('#psrc', el); t.value = d.code; t.setSelectionRange(0, 0); t.scrollTop = 0; t.scrollLeft = 0;
    el.classList.add('editing'); gutter(); where(); state(); output(); list();
  }

  function state() {
    const code = q1('#psrc', el).value, s = doc?.s;
    q1('#pkind', el).textContent = `${isStrategy(code) ? 'Strategy' : 'Indicator'}${dirty ? ', not saved' : s ? ', saved' : doc?.lib ? ', ready-made' : ', not saved yet'}`;
    q1('#padd', el).textContent = s && onChart(s.id) ? 'Update chart' : 'Add to chart';
    q1('#psave', el).disabled = !!s && !dirty;
    q1('#pdel', el).hidden = !s;
    q1('#pdup', el).hidden = !s && !doc?.lib;
  }

  /* Save what is in the editor. A ready-made script is never changed: your edit becomes your own copy. */
  function save_() {
    if (!doc) return null;
    const code = q1('#psrc', el).value, typed = q1('#pname', el).value.trim();
    if (!code.trim()) { toast('There is no code to save'); return null; }
    let s = doc.s;
    if (!s) {
      const changed = doc.lib && (code !== doc.code || typed !== doc.lib.name);
      s = newScript(typed || 'My script', code, 'me');
      if (doc.lib) { if (!changed) { s.lib = doc.lib.id; s.by = 'library'; } else if (typed === doc.lib.name) s.name = `${typed} (mine)`.slice(0, 70); }
    } else {
      if (s.code !== code) { s.versions = [...(s.versions || []), { at: Date.now(), code: s.code }].slice(-12); s.code = code; delete s.lib; s.stress = null; }
      s.name = typed || s.name;
    }
    save('scripts', s.id); doc = { key: 's:' + s.id, s, name: s.name, code }; dirty = false;
    q1('#pname', el).value = s.name; state(); list(); refresh(); tab();
    toast('Saved');
    return s;
  }

  async function run() {
    const s = dirty || !doc?.s ? save_() : doc.s; if (!s) return;
    output('<p class="note">Running on the chart…</p>');
    try { await attach(s); output(); toast('On the chart'); }
    catch (e) { output(); jumpTo(e.line); }
    state(); list();
  }

  function jumpTo(line) {
    if (!line) return; const t = q1('#psrc', el), L = t.value.split('\n'), at = L.slice(0, line - 1).join('\n').length + (line > 1 ? 1 : 0);
    t.focus(); t.setSelectionRange(at, at + (L[line - 1] || '').length); t.scrollTop = Math.max(0, (line - 4) * 19);
  }

  function output(html) {
    const out = q1('#pout', el); if (html != null) { out.innerHTML = html; return; }
    const s = doc?.s;
    if (s?.err) { out.innerHTML = `<p class="bad">${s.line && !s.err.startsWith('Line ') ? `Line ${s.line}: ` : ''}${esc(s.err)}</p><div class="row">${s.line ? '<button class="sec" id="pline">Go to the line</button>' : ''}<button class="sec" id="pfix">Help me fix it</button></div>`; if (s.line) q1('#pline', out).onclick = () => jumpTo(s.line); q1('#pfix', out).onclick = () => ScriptHelp.fix(s); return; }
    const b = s?.res?.bt;
    if (b && onChart(s.id)) {
      const a = b.stats, n = (l, v, c = '') => `<div><b class="${c}">${v}</b><span>${l}</span></div>`;
      out.innerHTML = `<div class="pnums">${n('Net result', gbp(a.net), a.net >= 0 ? 'good' : 'bad')}${n('Profit factor', a.pf.toFixed(2), a.pf > 1 ? 'good' : 'bad')}${n('Won', a.winRate.toFixed(0) + '%')}${n('Trades', a.trades)}${n('Worst drop', a.maxDDPct.toFixed(1) + '%')}</div>${a.trades < 100 ? `<p class="note">Only ${a.trades} trades, which is too few to trust.</p>` : ''}<button class="sec" id="prep">Full strategy report</button>`;
      q1('#prep', out).onclick = () => { S.sel = s.id; S.tab = 'results'; close(true); document.body.classList.remove('notray'); if (innerWidth < 861) view('tray'); tab('results'); setTimeout(() => cells.forEach(c => c.chart.size()), 60); };
      return;
    }
    out.innerHTML = `<p class="note">${s ? (onChart(s.id) ? 'Running on the chart.' : 'Press Add to chart to run it. Strategies show their test results here.') : doc?.lib ? 'You can run this as it is. Change anything and saving makes your own copy.' : 'Write your Pine Script, then press Add to chart.'}</p>`;
  }

  function create(kind) {
    leave(() => { const [name, code] = NEW[kind]; let n = name, i = 2; while (S.scripts.some(s => s.name === n)) n = `${name} ${i++}`; load({ key: 'new', name: n, code: code.replace(`"${name}"`, `"${n}"`) }); dirty = true; state(); });
  }

  function duplicate() {
    const code = q1('#psrc', el).value, name = `${q1('#pname', el).value.trim()} copy`.slice(0, 70);
    const s = newScript(name, code, 'me'); save('scripts', s.id); load({ key: 's:' + s.id, s, name: s.name, code }); tab(); toast('Copy made');
  }

  function remove() {
    const s = doc?.s; if (!s) return;
    dlg(`<h2>Delete ${esc(s.name)}?</h2><p class="note">It comes off the chart and out of My scripts.</p><form><div class="row"><button class="go">Delete</button><button type="button" class="sec" data-x>Keep it</button></div></form>`, () => {
      const was = onChart(s.id); detach(s); S.scripts = S.scripts.filter(x => x !== s); Store.del('scripts', s.id);
      doc = null; dirty = false;
      undo = { s, back: () => { undo = null; S.scripts.push(s); save('scripts', s.id); load({ key: 's:' + s.id, s, name: s.name, code: s.code }); if (was) attach(s).catch(() => { }); tab(); } };
      blank(); refresh(); tab(); output('<p class="note">Pick a script on the left, or make a new one.</p>');
    });
  }

  function blank() {
    q1('#pname', el).value = ''; q1('#psrc', el).value = ''; q1('#pkind', el).textContent = ''; q1('#pdel', el).hidden = true; gutter(); list(); el.classList.remove('editing');
  }

  function more(btn) {
    const s = doc?.s, code = q1('#psrc', el).value;
    const items = [
      s && onChart(s.id) ? ['Remove from chart', () => { detach(s); state(); list(); output(); }] : null,
      s ? ['Explain this', () => ScriptHelp.explain(save_() || s)] : null,
      s ? [isStrategy(code) ? 'Improve this strategy' : 'Make it a strategy', () => { const x = save_(); if (x) ScriptHelp.improve(x); }] : null,
      s && /input[.(]/.test(code) ? ['Settings (inputs)', () => ScriptHelp.inputs(s)] : null,
      ['Copy the code', () => navigator.clipboard?.writeText(code).then(() => toast('Copied'), () => toast('Copy was blocked'))],
      ['Download as a file', () => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([code], { type: 'text/plain' })); a.download = (q1('#pname', el).value.replace(/[^\w -]+/g, '').trim() || 'script') + '.pine'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000); }],
      s?.versions?.length ? ['Earlier versions', versions] : null,
    ].filter(Boolean);
    pop(btn, items);
  }

  function versions() {
    const s = doc.s, when = t => new Date(t).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
    dlg(`<h2>Earlier versions</h2>${[...s.versions].reverse().map((v, i) => `<div class="item"><div>${when(v.at)}<small>${v.code.split('\n').length} lines</small></div><button class="sec" data-v="${s.versions.length - 1 - i}">Open</button></div>`).join('')}<p class="note">Opening one puts it in the editor. Nothing changes until you save.</p>`);
    document.querySelectorAll('#dlg [data-v]').forEach(b => b.onclick = () => { $('#dlg').close(); q1('#psrc', el).value = s.versions[+b.dataset.v].code; dirty = true; gutter(); state(); });
  }

  async function open(id) {
    if (!el) build();
    el.hidden = false; document.body.classList.add('pine'); list();
    if (id) return void await openKey('s:' + id);
    if (dirty && doc) { el.classList.add('editing'); return; }
    const cur = S.scripts.find(s => s.id === S.sel) || mine().find(s => onChart(s.id)) || mine()[0];
    if (cur) await openKey('s:' + cur.id); else await openKey('b:b-sdp');
    if (innerWidth < 861) el.classList.remove('editing'); else { const t = q1('#psrc', el); t.focus({ preventScroll: true }); t.scrollTop = 0; follow(); }
    if (innerWidth < 861) el.focus();
  }

  function close(force) {
    if (!el || el.hidden) return;
    const done = () => { el.hidden = true; document.body.classList.remove('pine'); setTimeout(() => cells.forEach(c => c.chart.size()), 50); };
    if (force === true) return done();
    leave(done);
  }

  window.addEventListener('beforeunload', e => { if (dirty) e.preventDefault(); });
  return { open, close, create: async kind => { await open(); create(kind); }, get isOpen() { return !!el && !el.hidden; } };
})();
