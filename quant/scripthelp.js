/* What the script menu does: explain, turn into a strategy, improve, fix.
   All of it works here in the page. Jarvis on the site can add to it when the owner is signed in. */
'use strict';
const ScriptHelp = (() => {
  const isStrategy = code => /^\s*strategy\s*\(/m.test(code);
  const title = s => `<h2>${esc(s.name)}</h2>`;
  const listOf = (head, items) => items.length ? `<h3>${head}</h3><ul class="sh">${items.map(x => `<li>${x}</li>`).join('')}</ul>` : '';
  const uniq = a => [...new Set(a)];
  const noComment = line => line.replace(/("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|\/\/.*$/g, (m, str) => str || '').trimEnd();

  /* the first argument of a call, respecting brackets and quotes */
  function args(text, at) {
    const out = []; let depth = 0, cur = '', q = '';
    for (let i = at; i < text.length; i++) {
      const c = text[i];
      if (q) { cur += c; if (c === q && text[i - 1] !== '\\') q = ''; continue; }
      if (c === '"' || c === "'") { q = c; cur += c; continue; }
      if (c === '(' || c === '[') depth++;
      if (c === ')' || c === ']') { if (!depth) break; depth--; }
      if (c === ',' && !depth) { out.push(cur.trim()); cur = ''; continue; }
      cur += c;
    }
    out.push(cur.trim()); return out;
  }
  const calls = (code, name) => { const out = [], re = new RegExp(`(^|[^\\w.])${name.replace('.', '\\.')}\\s*\\(`, 'g'); let m; while ((m = re.exec(code))) out.push({ at: m.index + m[1].length, a: args(code, m.index + m[0].length) }); return out; };
  const text = v => (/^["'](.*)["']$/.exec(v || '') || [])[1];
  const named = (a, key) => (a.find(x => new RegExp(`^${key}\\s*=`).test(x)) || '').replace(/^\w+\s*=\s*/, '');

  const WORDS = { ema: 'exponential moving average', sma: 'simple moving average', rma: 'smoothed average', wma: 'weighted average', vwma: 'volume-weighted average', hma: 'Hull moving average', vwap: 'VWAP (average price by volume)', rsi: 'RSI (momentum, 0 to 100)', macd: 'MACD (momentum)', atr: 'ATR (how far price moves)', stoch: 'stochastic', cci: 'CCI', mfi: 'money flow', bb: 'Bollinger bands', stdev: 'how spread out price is', highest: 'highest price over a period', lowest: 'lowest price over a period', pivothigh: 'swing highs', pivotlow: 'swing lows', crossover: 'lines crossing up', crossunder: 'lines crossing down', supertrend: 'SuperTrend', sar: 'parabolic SAR', dmi: 'ADX and direction', linreg: 'line of best fit', change: 'change from earlier candles', cross: 'lines crossing' };

  /* what the script does, read from its own code */
  function describe(src, about) {
    const code = src.split('\n').map(noComment).join('\n');
    const intro = src.split('\n').slice(0, 30).filter(l => /^\/\/(?!@)/.test(l)).map(l => l.replace(/^\/+\s?/, '')).filter(l => /[a-z]{3}/i.test(l)).slice(0, 5);
    const plots = uniq(['plot', 'plotshape', 'plotchar', 'hline'].flatMap(n => calls(code, n)).map(c => text(named(c.a, 'title')) || text(c.a[1]) || text(named(c.a, 'text'))).filter(Boolean));
    const draws = [[/\bline\.new\b/, 'price lines'], [/\bbox\.new\b/, 'boxes (zones)'], [/\blabel\.new\b/, 'labels'], [/\btable\.new\b/, 'a table'], [/\bbgcolor\s*\(/, 'background shading'], [/\bbarcolor\s*\(/, 'candle colouring']].filter(x => x[0].test(code)).map(x => x[1]);
    const inputs = uniq([...code.matchAll(/(^|[^\w.])input(?:\.\w+)?\s*\(/g)].map(m => { const a = args(code, m.index + m[0].length); return text(named(a, 'title')) || text(a[1]); }).filter(Boolean));
    const used = uniq([...code.matchAll(/\bta\.(\w+)/g)].map(m => WORDS[m[1]]).filter(Boolean));
    const alerts = uniq(calls(code, 'alertcondition').map(c => text(named(c.a, 'title')) || text(c.a[1])).filter(Boolean));
    const lines = code.split('\n'), trades = [];
    lines.forEach((l, i) => {
      const m = /strategy\.entry\s*\(\s*(["'][^"']*["'])?\s*,?\s*(strategy\.(long|short))?/.exec(l); if (!m) return;
      let j = i; const indent = l.search(/\S/); while (j > 0 && !(lines[j].search(/\S/) >= 0 && lines[j].search(/\S/) < indent && /^\s*(if|else)/.test(lines[j]))) j--;
      const when = /^\s*(else\s+)?if\b/.test(lines[j]) ? lines[j].trim().replace(/^(else\s+)?if\s+/, '') : '';
      trades.push(`${/short/.test(l) ? 'Sells' : 'Buys'}${when ? ` when <code>${esc(when)}</code>` : ''}`);
    });
    const exits = calls(code, 'strategy.exit').map(c => [named(c.a, 'stop') && `stop at <code>${esc(named(c.a, 'stop'))}</code>`, named(c.a, 'limit') && `target at <code>${esc(named(c.a, 'limit'))}</code>`].filter(Boolean).join(', ')).filter(Boolean);
    const signals = signalList(src).filter(x => x.kind === 'var').map(x => `<b>${esc(x.label)}</b> when <code>${esc(x.expr.slice(0, 160))}</code>`);
    const kind = isStrategy(src) ? 'This is a <b>strategy</b>: it places test trades and shows how they would have done.' : 'This is an <b>indicator</b>: it draws on the chart. It does not place trades.';
    return `<p>${kind}</p>${about ? `<p>${esc(about)}</p>` : ''}${intro.length ? `<p class="note">${intro.map(esc).join('<br>')}</p>` : ''}`
      + listOf('What it shows on the chart', [...plots.slice(0, 14).map(esc), ...draws])
      + listOf('What it works from', used.slice(0, 10).map(esc))
      + listOf(isStrategy(src) ? 'When it trades' : 'Signals', uniq([...trades, ...signals]).slice(0, 8))
      + listOf('How it gets out', uniq(exits).slice(0, 4))
      + listOf('Alerts it can raise', alerts.slice(0, 8).map(esc))
      + listOf('Settings you can change', inputs.slice(0, 16).map(esc));
  }

  /* things in an indicator that can be traded: its own buy/sell conditions, alerts and plotted lines */
  function signalList(src) {
    const lines = src.split('\n').map(noComment), code = lines.join('\n'), out = [], names = new Set();
    lines.forEach(l => {
      const m = /^(?:(?:var|bool)\s+)*([A-Za-z_]\w*)\s*=(?!=)\s*(.+)$/.exec(l); if (!m) return;
      const [, name, expr] = m; if (names.has(name)) return;
      if (!/(^|_)(buy|sell|long|short|bull|bear)|(Buy|Sell|Long|Short|Bull|Bear)/.test(name)) return;
      if (!/(\band\b|\bor\b|\bnot\b|[<>]=?|==|ta\.cross)/.test(expr) || /^(input|color|plot|line|label|box|str|array)\b/.test(expr) || /\?/.test(expr) || /\b(and|or|not)$/.test(expr)) return;
      names.add(name); out.push({ kind: 'var', label: name, value: name, expr, side: /sell|short|bear/i.test(name) ? -1 : 1 });
    });
    calls(code, 'alertcondition').forEach(c => { const t = text(named(c.a, 'title')) || text(c.a[1]), e = c.a[0]; if (t && e && !/\n/.test(e) && !names.has(e)) out.push({ kind: 'alert', label: `Alert: ${t}`, value: `(${e})`, expr: e, side: /sell|short|bear|down|below|under/i.test(t) ? -1 : 1 }); });
    const overlay = /overlay\s*=\s*true/.test(code);
    calls(code, 'plot').slice(0, 8).forEach((c, i) => {
      const e = c.a[0]; if (!e || /\n/.test(e) || /\?|:=/.test(e) || code.lastIndexOf('\n', c.at) !== c.at - 1) return;   // only plots written at the top level
      const t = text(named(c.a, 'title')) || text(c.a[1]) || `line ${i + 1}`;
      out.push({ kind: 'plot', label: overlay ? `Price crosses above ${t}` : `${t} turns up through its average`, value: overlay ? `ta.crossover(close, ${e})` : `ta.crossover(${e}, ta.sma(${e}, 9))`, side: 1 });
      out.push({ kind: 'plot', label: overlay ? `Price crosses below ${t}` : `${t} turns down through its average`, value: overlay ? `ta.crossunder(close, ${e})` : `ta.crossunder(${e}, ta.sma(${e}, 9))`, side: -1 });
    });
    out.push({ kind: 'basic', label: 'Price crosses above the 50 average', value: 'ta.crossover(close, ta.ema(close, 50))', side: 1 }, { kind: 'basic', label: 'Price crosses below the 50 average', value: 'ta.crossunder(close, ta.ema(close, 50))', side: -1 });
    return out;
  }

  function strategyCode(src, buy, sell, stop, rr) {
    let code = src.replace(/^(\s*)indicator(\s*\()/m, '$1strategy$2').replace(/,\s*(timeframe|timeframe_gaps)\s*=\s*("[^"]*"|\w+)/g, '');
    const side = (name, when, long) => when ? `if (${when}) and strategy.position_size == 0\n    strategy.entry("${name}", strategy.${long ? 'long' : 'short'})\n    strategy.exit("${name} exit", "${name}", stop=close ${long ? '-' : '+'} hzAtr * ${stop}, limit=close ${long ? '+' : '-'} hzAtr * ${stop * rr})\n` : '';
    return `${code.trimEnd()}\n\n// Added by HazView: trade the signals, with a stop measured from recent movement\nhzAtr = ta.atr(14)\n${side('Buy', buy, true)}${side('Sell', sell, false)}`;
  }

  async function ready(s) {
    if (s.res?.inputs && !s.err) return true;
    toast('Running it first'); try { await attach(s); return true; } catch (e) { toast(e.message); return false; }
  }

  /* Jarvis on the website: reads this one script. Owner sign-in needed. */
  async function askJarvis(s, task, box, btn) {
    btn.disabled = true; btn.textContent = 'Jarvis is reading it…';
    try {
      const r = await fetch('/api/scanner/ask/script', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'x-hazway-request': '1' }, body: JSON.stringify({ task, name: s.name, code: s.code.slice(0, 60000), error: s.err || '' }) });
      if (r.status === 401 || r.status === 403) box.innerHTML = '<p class="note">Sign in on the Hazway Auto page first, then try again.</p>';
      else { const j = await r.json(); box.innerHTML = j.ok ? `<h3>Jarvis says</h3><p style="white-space:pre-wrap">${esc(j.text)}</p>` : `<p class="note">${{ off: 'Jarvis is not switched on for the site.', full: 'Jarvis has used up its free allowance for now. Try again later.', busy: 'Jarvis is busy. Try again in a moment.' }[j.why] || 'Jarvis did not answer. Try again.'}</p>`; }
    } catch { box.innerHTML = '<p class="note">Jarvis could not be reached from here.</p>'; }
    btn.hidden = true;
  }
  const jarvisBit = label => `<div id="shj"></div><div class="row" style="margin-top:12px"><button class="sec" id="shask">${label}</button><button class="sec" id="shopen">Open the code</button><button class="go" id="shok">Done</button></div>`;
  const wire = (s, task) => { $('#shask').onclick = () => askJarvis(s, task, $('#shj'), $('#shask')); $('#shopen').onclick = () => { $('#dlg').close(); Editor.open(s.id); }; $('#shok').onclick = () => $('#dlg').close(); };

  function explain(s) {
    const about = (INDICATORS.find(i => i.id === s.lib) || LIB.find(l => l.id === s.lib))?.about;
    dlg(`${title(s)}${describe(s.code, about)}${jarvisBit('Ask Jarvis to explain more')}`); wire(s, 'explain'); $('#dlg').scrollTop = 0;
  }

  function makeStrategy(s) {
    if (isStrategy(s.code)) return improve(s);
    const sig = signalList(s.code), first = d => (sig.find(x => x.side === d && x.kind === 'var') || sig.find(x => x.side === d && x.kind === 'alert') || sig.find(x => x.side === d));
    const opts = (d, pick) => sig.map((x, i) => `<option value="${i}" ${x === pick ? 'selected' : ''}>${esc(x.label)}</option>`).join('') + '<option value="">Never</option>';
    dlg(`<h2>Make ${esc(s.name)} a strategy</h2><p class="note">Choose what it should trade on. You get a new copy, so the indicator stays as it is.</p><form><div class="grid"><label class="f">Buy when<select id="shb">${opts(1, first(1))}</select></label><label class="f">Sell when<select id="shs">${opts(-1, first(-1))}</select></label><label class="f">Stop (ATRs)<input id="shst" type="number" step="0.1" min="0.2" value="2"></label><label class="f">Target (times the stop)<input id="shrr" type="number" step="0.1" min="0.2" value="2"></label></div><div class="row" style="margin-top:14px"><button class="go">Build and test it</button><button type="button" class="sec" data-x>Cancel</button></div></form>`, async () => {
      const get = id => { const v = $(id).value; return v === '' ? '' : sig[+v].value; };
      const buy = get('#shb'), sell = get('#shs'), stop = +$('#shst').value || 2, rr = +$('#shrr').value || 2;
      if (!buy && !sell) return toast('Choose at least one of buy or sell');
      const n = newScript(`${s.name} (strategy)`.slice(0, 70), strategyCode(s.code, buy, sell, stop, rr), 'me'); n.params = { ...s.params }; save('scripts', n.id);
      toast('Building and testing it');
      try { detach(s); await attach(n); } catch { }
      await Editor.open(n.id);
    });
  }

  /* Try each number setting higher and lower on the first 70% of history, then check the winner on the rest. */
  async function improve(s) {
    if (!isStrategy(s.code)) return makeStrategy(s);
    if (!await ready(s)) return Editor.open(s.id);
    const nums = (s.res.inputs || []).filter(i => (i.type === 'int' || i.type === 'float') && !i.options && +i.value > 0).slice(0, 8);
    const head = `<h2>Improve ${esc(s.name)}</h2>`;
    if (!nums.length) { dlg(`${head}<p class="note">This strategy has no number settings to tune. Add some with <code>input.int</code> or <code>input.float</code>, or ask Jarvis for ideas.</p>${jarvisBit('Ask Jarvis for ideas')}`); return wire(s, 'improve'); }
    dlg(`${head}<p class="note" id="shp">Testing…</p><div id="shr"></div><div class="row"><button class="sec" id="shstop">Stop</button></div>`);
    let stopped = false; $('#shstop').onclick = () => { stopped = true; $('#dlg').close(); };
    const T = s.res.T, cut = T[Math.floor(T.length * .7)], end = T[T.length - 1] + 1, start = T[0], c = cells.find(x => x.scripts.includes(s.id)) || cell();
    const test = async (params, from, to) => (await runCode(s.code, c.tf, { sym: c.sym, params, from, to })).bt.stats;
    try {
      const base = await test(s.params, start, cut), tries = [];
      for (const i of nums) for (const k of [.5, .75, 1.5, 2]) { const v = i.type === 'int' ? Math.max(1, Math.round(i.value * k)) : +(i.value * k).toFixed(2); if (v !== +i.value && !tries.some(t => t.key === i.key && t.v === v)) tries.push({ key: i.key, v, was: i.value }); }
      let best = null;
      for (let n = 0; n < tries.length; n++) {
        if (stopped || !$('#shp')) return;
        $('#shp').textContent = `Testing change ${n + 1} of ${tries.length}: ${tries[n].key} ${tries[n].v}`;
        const st = await test({ ...s.params, [tries[n].key]: tries[n].v }, start, cut).catch(() => null);
        if (st && st.trades >= Math.min(30, base.trades) && st.net > (best?.st.net ?? base.net)) best = { ...tries[n], st };
        await new Promise(r => setTimeout(r, 0));
      }
      if (stopped || !$('#shp')) return;
      if (!best) { $('#shp').textContent = `Tried ${tries.length} changes. None did better than your settings, so nothing is changed.`; $('#shstop').textContent = 'Close'; return; }
      const after = await test({ ...s.params, [best.key]: best.v }, cut, end), now = await test(s.params, cut, end), held = after.net > now.net && after.net > 0;
      const row = (l, a, b) => `<tr><td>${l}</td><td>${gbp(a.net)}<small> ${a.trades} trades, PF ${a.pf.toFixed(2)}</small></td><td>${gbp(b.net)}<small> ${b.trades} trades, PF ${b.pf.toFixed(2)}</small></td></tr>`;
      $('#shp').textContent = `Best change found: ${best.key} from ${best.was} to ${best.v}.`;
      $('#shr').innerHTML = `<table class="t"><tr><th></th><th>Now</th><th>With the change</th></tr>${row('Older 70% (used to choose)', base, best.st)}${row('Newest 30% (never seen)', now, after)}</table><p class="note">${held ? 'It also did better on the newest part, which it was not chosen on.' : after.net <= 0 ? 'On the newest part it still lost money, so this is not worth using.' : 'On the newest part it did not beat your settings, so it was probably luck.'}</p>${held ? '<div class="row"><button class="go" id="shuse">Use this setting</button></div>' : ''}`;
      $('#shstop').textContent = 'Close';
      if (held) $('#shuse').onclick = async () => { s.params = { ...s.params, [best.key]: best.v }; save('scripts', s.id); $('#dlg').close(); await attach(s).catch(e => toast(e.message)); toast('Setting changed'); };
    } catch (e) { if ($('#shp')) $('#shp').textContent = e.message; }
  }

  function fix(s) {
    dlg(`${title(s)}<p class="bad">${esc(s.err || 'No error at the moment.')}</p>${s.line ? `<p class="note">Line ${s.line}: <code>${esc((s.code.split('\n')[s.line - 1] || '').trim())}</code></p>` : ''}${jarvisBit('Ask Jarvis how to fix it')}`); wire(s, 'fix');
  }

  async function inputs(s) { if (await ready(s)) inputsForm(s); }

  return { explain, makeStrategy, improve, fix, inputs, describe, signalList, strategyCode };
})();
