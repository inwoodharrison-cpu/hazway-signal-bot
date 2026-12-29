/* Hazway Quant engine: reads Pine Script, runs it bar by bar on real candles, and simulates the orders.
   Own implementation. Runs in a Web Worker in the page and in Node for tests. */
(function (root) {
'use strict';
const isNa = x => x === null || x === undefined || x !== x;
class PineError extends Error { constructor(msg, line) { super(line ? `Line ${line}: ${msg}` : msg); this.line = line; } }

/* ───────── 1. Tokens ───────── */
const OPS = ['=>', ':=', '+=', '-=', '*=', '/=', '%=', '==', '!=', '<=', '>=', '+', '-', '*', '/', '%', '<', '>', '=', '?', ':', ',', '.', '(', ')', '[', ']'];
const JOIN_END = new Set(['+', '-', '*', '/', '%', '==', '!=', '<', '>', '<=', '>=', '?', ':', ',', '=', ':=', '+=', '-=', '*=', '/=', 'and', 'or', 'not', '.']);
const JOIN_START = new Set(['+', '*', '/', '%', '==', '!=', '<', '>', '<=', '>=', '?', ':', 'and', 'or', ',', ')', ']']);
function lex(src) {
  const out = [], lines = src.replace(/\r\n?/g, '\n').replace(/\t/g, '    ').replace(/\u00a0/g, ' ').split('\n');
  const ind = [0]; let depth = 0, cont = false;
  for (let n = 0; n < lines.length; n++) {
    const L = lines[n], line = n + 1; let i = 0;
    while (L[i] === ' ') i++;
    if (i >= L.length || (L[i] === '/' && L[i + 1] === '/')) continue;
    const toks = [];
    const width = i;
    while (i < L.length) {
      const c = L[i];
      if (c === ' ') { i++; continue; }
      if (c === '/' && L[i + 1] === '/') break;
      if (c === '"' || c === "'") {
        let s = '', j = i + 1;
        while (j < L.length && L[j] !== c) { if (L[j] === '\\') { j++; s += L[j] === 'n' ? '\n' : L[j] === 't' ? '\t' : L[j]; } else s += L[j]; j++; }
        if (j >= L.length) throw new PineError('This text is missing its closing quote', line);
        toks.push({ t: 'str', v: s, line }); i = j + 1; continue;
      }
      if (c === '#') { const m = /^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?/.exec(L.slice(i)); if (!m) throw new PineError('Bad colour code', line); toks.push({ t: 'color', v: hzCol(m[0]), line }); i += m[0].length; continue; }
      const num = /^(\d+\.?\d*([eE][+-]?\d+)?|\.\d+([eE][+-]?\d+)?)/.exec(L.slice(i));
      if (num) { toks.push({ t: 'num', v: +num[0], line }); i += num[0].length; continue; }
      const id = /^[A-Za-z_]\w*/.exec(L.slice(i));
      if (id) { toks.push({ t: ['and', 'or', 'not'].includes(id[0]) ? 'op' : 'id', v: id[0], line }); i += id[0].length; continue; }
      const op = OPS.find(o => L.startsWith(o, i));
      if (!op) throw new PineError(`Unexpected character "${c}"`, line);
      toks.push({ t: 'op', v: op, line }); i += op.length;
    }
    const last = out[out.length - 1];
    const joined = depth > 0 || cont || (out.length && last.t !== 'dedent' && (toks[0].t === 'op' && JOIN_START.has(toks[0].v) || width % 4 !== 0 && width > ind[ind.length - 1]));
    if (!joined) {
      if (out.length) out.push({ t: 'nl', v: '\n', line });
      if (width > ind[ind.length - 1]) { ind.push(width); out.push({ t: 'indent', v: '', line }); }
      while (width < ind[ind.length - 1]) { ind.pop(); out.push({ t: 'dedent', v: '', line }); }
      if (width !== ind[ind.length - 1]) throw new PineError('The indentation does not line up with the block above', line);
    }
    for (const k of toks) { if (k.t === 'op') { if (k.v === '(' || k.v === '[') depth++; if (k.v === ')' || k.v === ']') depth = Math.max(0, depth - 1); } out.push(k); }
    const e = toks[toks.length - 1]; cont = e.t === 'op' && JOIN_END.has(e.v);
  }
  out.push({ t: 'nl', v: '\n', line: lines.length });
  while (ind.length > 1) { ind.pop(); out.push({ t: 'dedent', v: '', line: lines.length }); }
  out.push({ t: 'eof', v: 'end of script', line: lines.length });
  return out;
}

/* ───────── 2. Syntax tree ───────── */
const TYPES = new Set(['int', 'float', 'bool', 'string', 'color', 'line', 'label', 'box', 'table', 'linefill', 'array', 'map', 'matrix', 'polyline']);
const QUAL = new Set(['const', 'input', 'simple', 'series']);
function parse(src) {
  const T = lex(src); let p = 0, uid = 1; const udts = new Set();
  const pk = (k = 0) => T[Math.min(p + k, T.length - 1)], is = (v, k = 0) => pk(k).v === v && (pk(k).t === 'op' || pk(k).t === 'id');
  const fail = (m, t = pk()) => { throw new PineError(m, t.line); };
  const eat = v => is(v) ? T[p++] : fail(`Expected "${v}" but found "${pk().v === '\n' ? 'end of line' : pk().v}"`);
  const N = (k, o, line) => Object.assign({ k, id: uid++, line: line || pk().line }, o);
  const ident = () => pk().t === 'id' ? T[p++].v : fail(`Expected a name but found "${pk().v === '\n' ? 'end of line' : pk().v}"`);
  function skipType() { // returns true if a type was consumed
    if (['for', 'if', 'while', 'switch', 'else', 'to', 'by', 'in'].includes(pk().v)) return false;
    const s = p; while (QUAL.has(pk().v) && pk(1).t === 'id') p++;
    if (pk().t === 'id' && (TYPES.has(pk().v) || udts.has(pk().v) || pk(1).t === 'id' || (is('.', 1) && pk(3).t === 'id' && !is('(', 3)))) {
      p++; if (is('.')) { p += 2; } if (is('<')) { let d = 0; do { if (is('<')) d++; if (is('>')) d--; p++; } while (d && pk().t !== 'eof'); }
      if (is('[') && is(']', 1)) p += 2;
      if (pk().t === 'id') return true;
    }
    if (p > s && pk().t === 'id' && s !== p && QUAL.has(T[p - 1].v)) return true;
    p = s; return false;
  }
  function block() {
    if (pk().t === 'nl') p++;
    if (pk().t !== 'indent') fail('Expected an indented block (4 spaces)');
    p++; const b = [];
    while (pk().t !== 'dedent' && pk().t !== 'eof') { if (pk().t === 'nl') { p++; continue; } line(b); }
    if (pk().t === 'dedent') p++;
    return b;
  }
  function line(b) {
    b.push(stmt());
    while (is(',')) { p++; b.push(stmt()); }
    if (pk().t === 'nl') p++; else if (pk().t !== 'dedent' && pk().t !== 'eof' && pk().t !== 'indent' && T[p - 1].t !== 'dedent') fail(`Unexpected "${pk().v}"`);
    else if (pk().t === 'indent') fail('This line is indented but nothing above it opens a block');
  }
  function funcDecl() {
    const s = p; let method = false;
    if (is('method') && pk(1).t === 'id') { method = true; p++; }
    if (pk().t !== 'id' || !is('(', 1)) { p = s; return null; }
    let q = p + 1, d = 0; do { if (T[q].t === 'op') { if (T[q].v === '(') d++; if (T[q].v === ')') d--; } q++; } while (d && T[q] && T[q].t !== 'eof');
    if (!T[q] || T[q].v !== '=>') { p = s; return null; }
    const ln = pk().line, name = ident(); p++; const params = [];
    while (!is(')')) { skipType(); const nm = ident(); let def = null; if (is('=')) { p++; def = expr(); } params.push({ name: nm, def }); if (is(',')) p++; }
    p++; eat('=>');
    const body = pk().t === 'nl' ? block() : inlineBody();
    return N('func', { name, params, body, method }, ln);
  }
  function inlineBody() { const b = [stmt()]; while (is(',')) { p++; b.push(stmt()); } return b; }
  function stmt() {
    const ln = pk().line, v = pk().v;
    if (pk().t === 'id') {
      if (v === 'import' || v === 'export') { if (v === 'import') fail('Imported libraries are not available here. Paste the library functions into the script instead'); p++; return stmt(); }
      if (v === 'break' || v === 'continue') { p++; return N(v, {}, ln); }
      if (v === 'type' && pk(1).t === 'id') { p++; const name = ident(); udts.add(name); if (pk().t === 'nl') p++; if (pk().t !== 'indent') fail('Expected the fields of this type'); p++; const fields = []; while (pk().t !== 'dedent' && pk().t !== 'eof') { if (pk().t === 'nl') { p++; continue; } if (is('varip')) p++; skipType(); const nm = ident(); let def = null; if (is('=')) { p++; def = expr(); } fields.push({ name: nm, def }); } p++; return N('type', { name, fields }, ln); }
      if (v === 'enum' && pk(1).t === 'id') { p++; const name = ident(); if (pk().t === 'nl') p++; p++; const fields = []; while (pk().t !== 'dedent' && pk().t !== 'eof') { if (pk().t === 'nl') { p++; continue; } const nm = ident(); let title = nm; if (is('=')) { p++; title = T[p++].v; } fields.push([nm, title]); } p++; return N('enum', { name, fields }, ln); }
      const f = funcDecl(); if (f) return f;
      let persist = false; if ((v === 'var' || v === 'varip') && pk(1).t === 'id') { persist = true; p++; }
      const s = p; const typed = skipType();
      if (pk().t === 'id' && is('=', 1)) { const name = ident(); p++; return N('decl', { name, persist, init: rhs() }, ln); }
      if (persist) fail('Expected "name = value" after var');
      if (typed) p = s;
    }
    if (is('[')) { // tuple declaration
      let q = p, d = 0; do { if (T[q].t === 'op') { if (T[q].v === '[') d++; if (T[q].v === ']') d--; } q++; } while (d && T[q].t !== 'eof');
      if (T[q].v === '=') { p++; const names = []; while (!is(']')) { names.push(ident()); if (is(',')) p++; } p++; eat('='); return N('tuple', { names, init: rhs() }, ln); }
    }
    const e = rhs();
    if (pk().t === 'op' && [':=', '+=', '-=', '*=', '/=', '%='].includes(pk().v)) {
      const op = T[p++].v; if (e.k !== 'id' && e.k !== 'mem') fail('Only a variable can be given a new value');
      const val = rhs(); return N('set', { to: e, val: op === ':=' ? val : N('bin', { op: op[0], a: e, b: val }, ln) }, ln);
    }
    return N('expr', { e }, ln);
  }
  function rhs() {
    const ln = pk().line;
    if (pk().t === 'id') {
      if (is('if')) { p++; const c = expr(), then = block(); let els = null; if (pk().t === 'nl' && is('else', 1)) p++; if (is('else')) { p++; els = is('if') ? [N('expr', { e: rhs() }, ln)] : block(); } return N('if', { c, then, els }, ln); }
      if (is('for')) {
        p++; if (is('[')) { p++; const i = ident(); eat(','); const x = ident(); eat(']'); eat('in'); const a = expr(); return N('forin', { i, x, a, body: block() }, ln); }
        const x = ident(); if (is('in')) { p++; const a = expr(); return N('forin', { i: null, x, a, body: block() }, ln); }
        eat('='); const a = expr(); eat('to'); const b = expr(); let by = null; if (is('by')) { p++; by = expr(); } return N('for', { x, a, b, by, body: block() }, ln);
      }
      if (is('while')) { p++; const c = expr(); return N('while', { c, body: block() }, ln); }
      if (is('switch')) {
        p++; const on = pk().t === 'nl' ? null : expr(); if (pk().t === 'nl') p++; if (pk().t !== 'indent') fail('Expected the cases of this switch'); p++; const cases = [];
        while (pk().t !== 'dedent' && pk().t !== 'eof') { if (pk().t === 'nl') { p++; continue; } let c = null; if (!is('=>')) c = expr(); eat('=>'); cases.push({ c, body: pk().t === 'nl' ? block() : inlineBody() }); }
        p++; return N('switch', { on, cases }, ln);
      }
    }
    return expr();
  }
  const LV = [['or'], ['and'], ['==', '!='], ['<', '>', '<=', '>='], ['+', '-'], ['*', '/', '%']];
  function expr() { const ln = pk().line, c = bin(0); if (is('?')) { p++; const a = expr(); eat(':'); return N('tern', { c, a, b: expr() }, ln); } return c; }
  function bin(l) { if (l === LV.length) return unary(); let a = bin(l + 1); while (pk().t === 'op' && LV[l].includes(pk().v)) { const ln = pk().line, op = T[p++].v; a = N('bin', { op, a, b: bin(l + 1) }, ln); } return a; }
  function unary() { const ln = pk().line; if (is('-') || is('+') || is('not')) { const op = T[p++].v; return N('un', { op, a: unary() }, ln); } return post(); }
  function post() {
    let a = prim();
    for (;;) {
      const ln = pk().line;
      if (is('.')) { p++; a = N('mem', { o: a, name: ident() }, ln); continue; }
      if (is('[')) { p++; const n = expr(); eat(']'); a = N('hist', { a, n }, ln); continue; }
      if (is('<') && (a.k === 'mem' || a.k === 'id') && ['new'].includes(a.name)) { let d = 0; do { if (is('<')) d++; if (is('>')) d--; p++; } while (d && pk().t !== 'eof'); continue; }
      if (is('(') && (a.k === 'id' || a.k === 'mem')) { p++; const args = [], named = {}; while (!is(')')) { if (pk().t === 'id' && is('=', 1)) { const n = ident(); p++; named[n] = expr(); } else args.push(expr()); if (is(',')) p++; else if (!is(')')) fail(`Expected "," or ")" but found "${pk().v}"`); } p++; a = N('call', { f: a, args, named }, ln); continue; }
      return a;
    }
  }
  function prim() {
    const t = pk();
    if (t.t === 'num') { p++; return N('lit', { v: t.v }, t.line); }
    if (t.t === 'str' || t.t === 'color') { p++; return N('lit', { v: t.v }, t.line); }
    if (is('(')) { p++; const e = expr(); eat(')'); return e; }
    if (is('[')) { p++; const items = []; while (!is(']')) { items.push(expr()); if (is(',')) p++; } p++; return N('list', { items }, t.line); }
    if (t.t === 'id') { if (['if', 'for', 'while', 'switch'].includes(t.v)) return rhs(); p++; if (t.v === 'true' || t.v === 'false') return N('lit', { v: t.v === 'true' }, t.line); if (t.v === 'na' && !is('(')) return N('lit', { v: NaN }, t.line); return N('id', { name: t.v }, t.line); }
    fail(t.v === '\n' ? 'This line ends too early' : `Unexpected "${t.v}"`);
  }
  const body = [];
  while (pk().t !== 'eof') { if (pk().t === 'nl') { p++; continue; } line(body); }
  return { body, count: uid };
}

/* ───────── 3. Time ───────── */
const DAY = 86400;
const nthSun = (y, m, n) => { const d = new Date(Date.UTC(y, m, 1)).getUTCDay(); return Date.UTC(y, m, 1 + (7 - d) % 7 + (n - 1) * 7) / 1000; };
const lastSun = (y, m) => { const e = new Date(Date.UTC(y, m + 1, 0)); return Date.UTC(y, m + 1, 0 - e.getUTCDay()) / 1000; };
const dst = {}; const yOf = t => new Date(t * 1000).getUTCFullYear();
function tzOff(tz, t) {
  if (!tz) tz = 'America/New_York';
  const y = yOf(t), k = dst[y] || (dst[y] = [nthSun(y, 2, 2) + 7 * 3600, nthSun(y, 10, 1) + 6 * 3600, lastSun(y, 2) + 3600, lastSun(y, 9) + 3600]);
  const us = t >= k[0] && t < k[1] ? 1 : 0, eu = t >= k[2] && t < k[3] ? 1 : 0;
  const z = { 'America/New_York': -5 + us, 'EST5EDT': -5 + us, 'America/Chicago': -6 + us, 'America/Los_Angeles': -8 + us, 'Europe/London': eu, 'Europe/Paris': 1 + eu, 'Europe/Berlin': 1 + eu, 'Europe/Zurich': 1 + eu, 'Asia/Tokyo': 9, 'Asia/Dubai': 4, 'Asia/Hong_Kong': 8, 'Asia/Singapore': 8, 'Asia/Shanghai': 8, 'Asia/Kolkata': 5.5, 'UTC': 0, 'GMT': 0, 'Etc/UTC': 0 }[tz];
  if (z !== undefined) return z * 3600;
  const m = /^(?:UTC|GMT)([+-]\d{1,2})(?::?(\d\d))?$/.exec(tz); if (m) return (+m[1]) * 3600 + Math.sign(+m[1] || 1) * (+(m[2] || 0)) * 60;
  throw new PineError(`Time zone "${tz}" is not known here`);
}
const sessDay = t => Math.floor((t + tzOff('America/New_York', t) + 7 * 3600) / DAY); // gold's day runs 17:00 to 17:00 New York
function bucket(t, tf) {
  if (tf < 240) return Math.floor(t / (tf * 60));
  if (tf < 1440) { const l = t + tzOff('America/New_York', t) + 7 * 3600; return Math.floor(l / (tf * 60)); }
  const d = sessDay(t); if (tf === 1440) return d; if (tf === 10080) return Math.floor((d + 3) / 7);
  const x = new Date(d * DAY * 1000); return x.getUTCFullYear() * 12 + x.getUTCMonth();
}
function tfMin(s, cur) {
  if (s === '' || isNa(s)) return cur; s = String(s).toUpperCase();
  const m = /^(\d*)([SDWM]?)$/.exec(s); if (!m) throw new PineError(`Timeframe "${s}" is not valid`);
  const n = +(m[1] || 1); if (m[2] === 'S') throw new PineError('Second-based timeframes are not available');
  return m[2] === 'D' ? 1440 * n : m[2] === 'W' ? 10080 : m[2] === 'M' ? 43200 : n;
}
function aggregate(d, tf) { // d: {t,o,h,l,c}
  const r = { t: [], o: [], h: [], l: [], c: [], last: [] }; let k = null, j = -1;
  for (let i = 0; i < d.t.length; i++) { const b = bucket(d.t[i], tf); if (b !== k) { k = b; j++; r.t.push(tf < 240 ? b * tf * 60 : d.t[i]); r.o.push(d.o[i]); r.h.push(d.h[i]); r.l.push(d.l[i]); r.c.push(d.c[i]); r.last.push(i); } else { if (d.h[i] > r.h[j]) r.h[j] = d.h[i]; if (d.l[i] < r.l[j]) r.l[j] = d.l[i]; r.c[j] = d.c[i]; r.last[j] = i; } }
  return r;
}

/* ───────── 4. Built-in functions ───────── */
/* One calm palette for every script colour: reds are coral, greens teal, blues slate, ambers one gold, purples one violet. Applied to named colours and #hex literals so no two scripts clash. */
const HZ_REMAP = (() => { const m = {}, set = (c, list) => list.split(' ').forEach(x => m[x.toUpperCase()] = c);
  set('E2706A', 'F23645 EF5350 E5484D FF6B7D F0616D FF5252 FF1744 F44336 E53935 FF4D4D'); set('9C4A47', 'A8323E B71C1C');
  set('3DB88E', '089981 26A69A 3EE6A0 2ECC8F 3FB950 4CAF50 00E676 00C853 66BB6A 4CD6A0 3CC88F'); set('2E8F70', '12805C 00796B');
  set('6F94D8', '2962FF 6FA8FF 4AA3FF 448AFF 2196F3 42A5F5 698DFD'); set('3F69A8', '1E5FA8 1565C0');
  set('D6B35A', 'FF9800 FFB300 FF6D00 D4A800 FFD166 FFAB50 FDD835 FFC107 F1BF56 FFEB3B E3C35A FFA726');
  set('A68CF0', 'AB47BC B48CFF 9C27B0 E040FB BA68C8 A88AFF'); set('8470C9', '7E57C2 5E35B1');
  return m; })();
const hzCol = c => { const k = c.slice(1, 7).toUpperCase(), r = HZ_REMAP[k]; return r ? '#' + r + c.slice(7) : c; };
const COL0 = { aqua: '#00BCD4', black: '#363A45', blue: '#2962FF', fuchsia: '#E040FB', gray: '#787B86', green: '#4CAF50', lime: '#00E676', maroon: '#880E4F', navy: '#311B92', olive: '#808000', orange: '#FF9800', purple: '#9C27B0', red: '#F23645', silver: '#B2B5BE', teal: '#089981', white: '#FFFFFF', yellow: '#FDD835' };
const COL = {}; for (const k in COL0) COL[k] = hzCol(COL0[k]);
const hx = n => Math.max(0, Math.min(255, Math.round(n))).toString(16).padStart(2, '0');
const B = {}; const def = (sig, fn) => { const m = /^([\w.]+)\((.*)\)$/.exec(sig); B[m[1]] = { p: m[2] ? m[2].split(',') : [], fn }; };
const win = (s, x) => { (s.a || (s.a = [])).push(x); return s.a; };
const need = (n, f) => { if (isNa(n)) return true; if (n < 1) throw new PineError(`${f} needs a length of 1 or more`); return false; };
const over = (a, n, f, z) => { if (a.length < n) return NaN; let r = z; for (let i = a.length - n; i < a.length; i++) { if (isNa(a[i])) return NaN; r = f(r, a[i], i - a.length + n); } return r; };
const sma = (a, n) => over(a, n, (r, x) => r + x, 0) / n;
const ema = (s, x, n, k) => { if (isNa(x)) return s.v === undefined ? NaN : s.v; if (s.v === undefined) { win(s, x); if (s.a.length < n) return NaN; s.v = sma(s.a, n); s.a = null; return s.v; } return s.v += k * (x - s.v); };
const wma = (a, n) => over(a, n, (r, x, i) => r + x * (i + 1), 0) / (n * (n + 1) / 2);
const varc = (a, n, biased = true) => { const m = sma(a, n); return isNa(m) ? NaN : over(a, n, (r, x) => r + (x - m) ** 2, 0) / (biased ? n : n - 1); };
const sub = (s, k) => s[k] || (s[k] = {});
const hi = (a, n) => { if (a.length < n) return NaN; let r = -Infinity; for (let i = a.length - n; i < a.length; i++) if (a[i] > r) r = a[i]; return r === -Infinity ? NaN : r; };
const lo = (a, n) => { if (a.length < n) return NaN; let r = Infinity; for (let i = a.length - n; i < a.length; i++) if (a[i] < r) r = a[i]; return r === Infinity ? NaN : r; };
const TR = (c, hl = true) => { const d = c.d, i = c.i; return i ? Math.max(d.h[i] - d.l[i], Math.abs(d.h[i] - d.c[i - 1]), Math.abs(d.l[i] - d.c[i - 1])) : hl ? d.h[i] - d.l[i] : NaN; };
const rma = (s, x, n) => ema(s, x, n, 1 / n), atr = (c, s, n) => rma(s, TR(c), n);
const ma = { sma: (c, s, x, n) => sma(win(s, x), n), ema: (c, s, x, n) => ema(s, x, n, 2 / (n + 1)), rma: (c, s, x, n) => rma(s, x, n), wma: (c, s, x, n) => wma(win(s, x), n), hma: (c, s, x, n) => { const a = win(s, x), h = Math.floor(n / 2); return wma(win(sub(s, 'q'), 2 * wma(a, h) - wma(a, n)), Math.floor(Math.sqrt(n))); } };
for (const k in ma) def(`ta.${k}(source,length)`, (c, s, x, n) => need(n, 'ta.' + k) ? NaN : ma[k](c, s, x, Math.floor(n)));
def('ta.swma(source)', (c, s, x) => { const a = win(s, x), i = a.length - 1; return i < 3 ? NaN : (a[i] + 2 * a[i - 1] + 2 * a[i - 2] + a[i - 3]) / 6; });
def('ta.vwma(source,length)', c => { c.noVol('ta.vwma'); return NaN; });
def('ta.obv()', c => { c.noVol('ta.obv'); return NaN; });
def('ta.mfi(series,length)', c => { c.noVol('ta.mfi'); return NaN; });
def('ta.vwap(source,anchor,stdev_mult)', c => { c.noVol('ta.vwap'); return NaN; });
def('ta.alma(series,length,offset,sigma)', (c, s, x, n, o = 0.85, g = 6) => { const m = o * (n - 1), w = n / g; let W = 0; const r = over(win(s, x), n, (q, v, i) => { const k = Math.exp(-((i - m) ** 2) / (2 * w * w)); W += k; return q + v * k; }, 0); return r / W; });
def('ta.rsi(source,length)', (c, s, x, n) => { const p = s.p; s.p = x; const d = isNa(p) ? NaN : x - p, u = rma(sub(s, 'u'), Math.max(d, 0), n), v = rma(sub(s, 'd'), Math.max(-d, 0), n); return isNa(u) ? NaN : v === 0 ? 100 : u === 0 ? 0 : 100 - 100 / (1 + u / v); });
def('ta.tr(handle_na)', (c, s, h = false) => TR(c, h)); def('ta.atr(length)', (c, s, n) => atr(c, s, n));
def('ta.macd(source,fastlen,slowlen,siglen)', (c, s, x, f, l, g) => { const m = ma.ema(c, sub(s, 'f'), x, f) - ma.ema(c, sub(s, 's'), x, l), q = ma.ema(c, sub(s, 'g'), m, g); return [m, q, m - q]; });
def('ta.stdev(source,length,biased)', (c, s, x, n, b = true) => Math.sqrt(varc(win(s, x), n, b))); def('ta.variance(source,length,biased)', (c, s, x, n, b = true) => varc(win(s, x), n, b));
def('ta.dev(source,length)', (c, s, x, n) => { const a = win(s, x), m = sma(a, n); return over(a, n, (r, v) => r + Math.abs(v - m), 0) / n; });
def('ta.bb(series,length,mult)', (c, s, x, n, m) => { const a = win(s, x), b = sma(a, n), d = m * Math.sqrt(varc(a, n)); return [b, b + d, b - d]; });
def('ta.bbw(series,length,mult)', (c, s, x, n, m) => { const a = win(s, x); return 2 * m * Math.sqrt(varc(a, n)) / sma(a, n) * 100; });
def('ta.kc(series,length,mult,useTrueRange)', (c, s, x, n, m, t = true) => { const b = ma.ema(c, sub(s, 'b'), x, n), r = ma.ema(c, sub(s, 'r'), t ? TR(c) : c.d.h[c.i] - c.d.l[c.i], n); return [b, b + r * m, b - r * m]; });
def('ta.stoch(source,high,low,length)', (c, s, x, h, l, n) => { const H = hi(win(sub(s, 'h'), h), n), L = lo(win(sub(s, 'l'), l), n); return H === L ? 0 : 100 * (x - L) / (H - L); });
def('ta.wpr(length)', (c, s, n) => { const H = hi(win(sub(s, 'h'), c.d.h[c.i]), n), L = lo(win(sub(s, 'l'), c.d.l[c.i]), n); return 100 * (c.d.c[c.i] - H) / (H - L); });
def('ta.cci(source,length)', (c, s, x, n) => { const a = win(s, x), m = sma(a, n); return (x - m) / (0.015 * over(a, n, (r, v) => r + Math.abs(v - m), 0) / n); });
const back = (s, x, n) => { const a = win(s, x); return n < a.length ? a[a.length - 1 - n] : NaN; };
def('ta.mom(source,length)', (c, s, x, n) => x - back(s, x, n)); def('ta.change(source,length)', (c, s, x, n = 1) => { const b = back(s, x, n); return typeof x === 'boolean' ? !isNa(b) && b !== x : x - b; });
def('ta.roc(source,length)', (c, s, x, n) => { const b = back(s, x, n); return 100 * (x - b) / b; });
const hl2 = (name, f, k) => { def(`ta.${name}(source,length)`, (c, s, x, n) => n === undefined ? f(win(s, c.d[k][c.i]), x) : f(win(s, x), n)); };
hl2('highest', hi, 'h'); hl2('lowest', lo, 'l');
const barsTo = (f, k) => (c, s, x, n) => { if (n === undefined) { n = x; x = c.d[k][c.i]; } const a = win(s, x), v = f(a, n); if (isNa(v)) return NaN; for (let i = 0; i < n; i++) if (a[a.length - 1 - i] === v) return -i; return NaN; };
def('ta.highestbars(source,length)', barsTo(hi, 'h')); def('ta.lowestbars(source,length)', barsTo(lo, 'l'));
const crs = w => (c, s, a, b) => { const p = s.p, q = s.q; s.p = a; s.q = b; if (isNa(p) || isNa(q)) return false; const u = a > b && p <= q, d = a < b && p >= q; return w > 0 ? u : w < 0 ? d : u || d; };
def('ta.crossover(source1,source2)', crs(1)); def('ta.crossunder(source1,source2)', crs(-1)); def('ta.cross(source1,source2)', crs(0));
def('ta.barssince(condition)', (c, s, x) => { if (x === true) s.i = c.i; return s.i === undefined ? NaN : c.i - s.i; });
def('ta.valuewhen(condition,source,occurrence)', (c, s, k, x, n) => { const a = s.a || (s.a = []); if (k === true) a.push(x); return n < a.length ? a[a.length - 1 - n] : NaN; });
const piv = (sg, k) => (c, s, x, l, r) => { if (r === undefined) { r = l; l = x; x = c.d[k][c.i]; } const a = win(s, x), m = a.length - 1 - r; if (m - l < 0) return NaN; const v = a[m]; if (isNa(v)) return NaN; for (let i = m - l; i <= m + r; i++) if (i !== m && (i < m ? sg * a[i] > sg * v : sg * a[i] >= sg * v)) return NaN; return v; };
def('ta.pivothigh(source,leftbars,rightbars)', piv(1, 'h')); def('ta.pivotlow(source,leftbars,rightbars)', piv(-1, 'l'));
def('ta.supertrend(factor,atrPeriod)', (c, s, f, n) => { const a = atr(c, sub(s, 'a'), n), m = (c.d.h[c.i] + c.d.l[c.i]) / 2, pc = c.i ? c.d.c[c.i - 1] : NaN, x = c.d.c[c.i]; let u = m + f * a, l = m - f * a; const pl = isNa(s.l) ? 0 : s.l, pu = isNa(s.u) ? 0 : s.u; if (!(l > pl || pc < pl)) l = pl; if (!(u < pu || pc > pu)) u = pu; let d; if (isNa(s.pa)) d = 1; else if (s.st === pu) d = x > u ? -1 : 1; else d = x < l ? 1 : -1; s.l = l; s.u = u; s.pa = a; s.st = d < 0 ? l : u; return [isNa(a) ? NaN : s.st, d]; });
def('ta.dmi(diLength,adxSmoothing)', (c, s, n, g) => { const d = c.d, i = c.i, u = i ? d.h[i] - d.h[i - 1] : NaN, v = i ? d.l[i - 1] - d.l[i] : NaN, t = rma(sub(s, 't'), TR(c), n), P = 100 * rma(sub(s, 'p'), isNa(u) ? NaN : u > v && u > 0 ? u : 0, n) / t, M = 100 * rma(sub(s, 'm'), isNa(v) ? NaN : v > u && v > 0 ? v : 0, n) / t, z = P + M; return [P, M, 100 * rma(sub(s, 'x'), Math.abs(P - M) / (z === 0 ? 1 : z), g)]; });
def('ta.linreg(source,length,offset)', (c, s, x, n, o = 0) => { const a = win(s, x); let sx = 0, sy = 0, xy = 0, xx = 0; if (over(a, n, (r, v, i) => { sx += i; sy += v; xy += i * v; xx += i * i; return 0; }, 0) !== 0) return NaN; const m = (n * xy - sx * sy) / (n * xx - sx * sx || 1), b = (sy - m * sx) / n; return b + m * (n - 1 - o); });
def('ta.cum(source)', (c, s, x) => s.v = (s.v || 0) + (isNa(x) ? 0 : x));
def('ta.rising(source,length)', (c, s, x, n) => { const a = win(s, x), k = a.length - 1; if (k < n) return false; for (let i = 0; i < n; i++) if (!(a[k - i] > a[k - i - 1])) return false; return true; });
def('ta.falling(source,length)', (c, s, x, n) => { const a = win(s, x), k = a.length - 1; if (k < n) return false; for (let i = 0; i < n; i++) if (!(a[k - i] < a[k - i - 1])) return false; return true; });
def('ta.percentrank(source,length)', (c, s, x, n) => { const a = win(s, x), k = a.length - 1; if (k < n) return NaN; let q = 0; for (let i = 1; i <= n; i++) if (a[k - i] <= x) q++; return 100 * q / n; });
def('ta.median(source,length)', (c, s, x, n) => { const a = win(s, x); if (a.length < n) return NaN; return median(a.slice(-n)); });
def('ta.range(source,length)', (c, s, x, n) => { const a = win(s, x); return hi(a, n) - lo(a, n); });
def('ta.correlation(source1,source2,length)', (c, s, x, y, n) => { const a = win(sub(s, 'a'), x), b = win(sub(s, 'b'), y), p = win(sub(s, 'p'), x * y); return (sma(p, n) - sma(a, n) * sma(b, n)) / Math.sqrt(varc(a, n) * varc(b, n)); });
def('ta.sar(start,inc,max)', (c, s, st, inc, mx) => { const d = c.d, i = c.i; if (!i) return NaN; if (s.r === undefined) { s.up = d.c[i] > d.c[i - 1]; s.r = s.up ? d.l[i - 1] : d.h[i - 1]; s.e = s.up ? d.h[i] : d.l[i]; s.af = st; return s.r; } let r = s.r + s.af * (s.e - s.r); if (s.up) { r = Math.min(r, d.l[i - 1], i > 1 ? d.l[i - 2] : Infinity); if (d.l[i] < r) { s.up = false; r = Math.max(s.e, d.h[i]); s.e = d.l[i]; s.af = st; } else if (d.h[i] > s.e) { s.e = d.h[i]; s.af = Math.min(s.af + inc, mx); } } else { r = Math.max(r, d.h[i - 1], i > 1 ? d.h[i - 2] : -Infinity); if (d.h[i] > r) { s.up = true; r = Math.min(s.e, d.l[i]); s.e = d.h[i]; s.af = st; } else if (d.l[i] < s.e) { s.e = d.l[i]; s.af = Math.min(s.af + inc, mx); } } return s.r = r; });
const median = a => { a = a.filter(x => !isNa(x)).sort((x, y) => x - y); const m = a.length >> 1; return a.length ? a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2 : NaN; };
for (const k of ['abs', 'ceil', 'floor', 'exp', 'log', 'log10', 'sqrt', 'sin', 'cos', 'tan', 'asin', 'acos', 'atan', 'sign']) def(`math.${k}(number)`, (c, s, x) => Math[k](x));
def('math.max()', (c, s, ...a) => Math.max(...a)); def('math.min()', (c, s, ...a) => Math.min(...a)); def('math.avg()', (c, s, ...a) => a.reduce((x, y) => x + y, 0) / a.length);
def('math.pow(base,exponent)', (c, s, a, b) => a ** b); def('math.round(number,precision)', (c, s, x, p = 0) => { const k = 10 ** p; return Math.round(x * k) / k; });
def('math.round_to_mintick(number)', (c, s, x) => Math.round(x / tk(c)) * tk(c)); def('math.sum(source,length)', (c, s, x, n) => over(win(s, x), n, (r, v) => r + v, 0));
def('math.random(min,max,seed)', (c, s, a = 0, b = 1, z = 7) => { s.r = ((s.r === undefined ? z * 7919 : s.r) * 1103515245 + 12345) % 2147483648; return a + (b - a) * s.r / 2147483648; });
def('math.todegrees(r)', (c, s, x) => x * 180 / Math.PI); def('math.toradians(d)', (c, s, x) => x * Math.PI / 180);
def('nz(source,replacement)', (c, s, x, r = 0) => isNa(x) ? r : x); def('na(x)', (c, s, x) => isNa(x)); def('fixnan(source)', (c, s, x) => isNa(x) ? (s.v === undefined ? NaN : s.v) : s.v = x);
def('int(x)', (c, s, x) => Math.trunc(x)); def('float(x)', (c, s, x) => +x); def('bool(x)', (c, s, x) => typeof x === 'boolean' ? x : !isNa(x) && x !== 0); def('string(x)', (c, s, x) => x); def('color(x)', (c, s, x) => x);
for (const k of ['line', 'label', 'box', 'table']) def(`${k}(x)`, (c, s, x) => x);
/* text */
const fmt = (x, f) => { if (isNa(x)) return 'NaN'; if (typeof x !== 'number') return Array.isArray(x) ? '[' + x.map(v => fmt(v)).join(', ') + ']' : String(x); if (f === 'format.mintick') return x.toFixed(2); if (f === 'format.percent') return x.toFixed(2) + '%'; if (typeof f === 'string' && /[#0]/.test(f)) { const m = /\.([#0]+)/.exec(f), d = m ? m[1].length : 0, z = m ? (m[1].match(/0/g) || []).length : 0; let r = x.toFixed(d); if (d > z) r = r.replace(new RegExp(`(\\.\\d{${z}}\\d*?)0+$`), '$1').replace(/\.$/, ''); return r + (f.includes('%') ? '%' : ''); } return String(+x.toFixed(10)); };
def('str.tostring(value,format)', (c, s, x, f) => fmt(x, f)); def('str.format(formatString)', (c, s, f, ...a) => f.replace(/\{(\d+)(?:,number,([^}]*))?[^}]*\}/g, (_, i, q) => fmt(a[+i], q)));
def('str.length(s)', (c, s, x) => x.length); def('str.contains(s,q)', (c, s, x, q) => x.includes(q)); def('str.startswith(s,q)', (c, s, x, q) => x.startsWith(q)); def('str.endswith(s,q)', (c, s, x, q) => x.endsWith(q)); def('str.upper(s)', (c, s, x) => x.toUpperCase()); def('str.lower(s)', (c, s, x) => x.toLowerCase()); def('str.trim(s)', (c, s, x) => x.trim());
def('str.replace(s,t,r,occurrence)', (c, s, x, t, r) => x.replace(t, r)); def('str.replace_all(s,t,r)', (c, s, x, t, r) => x.split(t).join(r)); def('str.split(s,sep)', (c, s, x, q) => x.split(q)); def('str.substring(s,b,e)', (c, s, x, a, b) => x.substring(a, b)); def('str.tonumber(s)', (c, s, x) => parseFloat(x)); def('str.pos(s,q)', (c, s, x, q) => { const i = x.indexOf(q); return i < 0 ? NaN : i; }); def('str.repeat(s,n,sep)', (c, s, x, n, q = '') => Array(n).fill(x).join(q));
def('str.format_time(time,format,timezone)', (c, s, t, f = 'yyyy-MM-dd HH:mm', z) => { const d = new Date(t + tzOff(z, t / 1000) * 1000), P = n => String(n).padStart(2, '0'); return f.replace(/yyyy/g, d.getUTCFullYear()).replace(/MM/g, P(d.getUTCMonth() + 1)).replace(/dd/g, P(d.getUTCDate())).replace(/HH/g, P(d.getUTCHours())).replace(/mm/g, P(d.getUTCMinutes())); });
/* colour */
def('color.new(color,transp)', (c, s, x, t = 0) => isNa(x) ? NaN : x.slice(0, 7) + hx((100 - t) * 2.55)); def('color.rgb(red,green,blue,transp)', (c, s, r, g, b, t = 0) => '#' + hx(r) + hx(g) + hx(b) + hx((100 - t) * 2.55));
def('color.from_gradient(value,bottom_value,top_value,bottom_color,top_color)', (c, s, v, a, b, x, y) => { if (isNa(v)) return NaN; const k = Math.max(0, Math.min(1, (v - a) / (b - a))), g = i => parseInt(x.substr(i, 2), 16) * (1 - k) + parseInt(y.substr(i, 2), 16) * k; return '#' + hx(g(1)) + hx(g(3)) + hx(g(5)); });
def('color.r(c)', (c, s, x) => parseInt(x.substr(1, 2), 16)); def('color.g(c)', (c, s, x) => parseInt(x.substr(3, 2), 16)); def('color.b(c)', (c, s, x) => parseInt(x.substr(5, 2), 16)); def('color.t(c)', (c, s, x) => x.length > 7 ? 100 - parseInt(x.substr(7, 2), 16) / 2.55 : 0);
/* arrays and maps */
const at = (a, i, f) => { if (!Array.isArray(a)) throw new PineError(`${f}: this is not an array`); if (i < 0) i += a.length; if (!(i >= 0 && i < a.length)) throw new PineError(`${f}: position ${i} is outside an array of ${a.length}`); return i; };
def('array.new(size,initial_value)', (c, s, n = 0, v = NaN) => Array(n).fill(v)); for (const k of ['float', 'int', 'bool', 'string', 'color', 'line', 'label', 'box']) B['array.new_' + k] = B['array.new'];
def('array.from()', (c, s, ...a) => a); def('array.push(id,value)', (c, s, a, v) => { a.push(v); if (a.length > 100000) throw new PineError('An array grew past 100,000 items'); }); def('array.pop(id)', (c, s, a) => a.length ? a.pop() : NaN); def('array.shift(id)', (c, s, a) => a.length ? a.shift() : NaN); def('array.unshift(id,value)', (c, s, a, v) => { a.unshift(v); });
def('array.get(id,index)', (c, s, a, i) => a[at(a, i, 'array.get')]); def('array.set(id,index,value)', (c, s, a, i, v) => { a[at(a, i, 'array.set')] = v; }); def('array.size(id)', (c, s, a) => isNa(a) ? 0 : a.length); def('array.clear(id)', (c, s, a) => { a.length = 0; }); def('array.insert(id,index,value)', (c, s, a, i, v) => { a.splice(i, 0, v); }); def('array.remove(id,index)', (c, s, a, i) => a.splice(at(a, i, 'array.remove'), 1)[0]);
def('array.first(id)', (c, s, a) => a[at(a, 0, 'array.first')]); def('array.last(id)', (c, s, a) => a[at(a, -1, 'array.last')]); const nums = a => a.filter(x => !isNa(x));
def('array.max(id,nth)', (c, s, a, n = 0) => { const q = nums(a).sort((x, y) => y - x); return n < q.length ? q[n] : NaN; }); def('array.min(id,nth)', (c, s, a, n = 0) => { const q = nums(a).sort((x, y) => x - y); return n < q.length ? q[n] : NaN; });
def('array.sum(id)', (c, s, a) => nums(a).reduce((x, y) => x + y, 0)); def('array.avg(id)', (c, s, a) => { const q = nums(a); return q.reduce((x, y) => x + y, 0) / q.length; }); def('array.median(id)', (c, s, a) => median(a)); def('array.stdev(id)', (c, s, a) => { const q = nums(a); return Math.sqrt(varc(q, q.length)); }); def('array.range(id)', (c, s, a) => Math.max(...nums(a)) - Math.min(...nums(a)));
def('array.sort(id,order)', (c, s, a, o) => { const k = o === 'order.descending' ? -1 : 1; a.sort((x, y) => x < y ? -k : x > y ? k : 0); }); def('array.sort_indices(id,order)', (c, s, a, o) => { const k = o === 'order.descending' ? -1 : 1; return a.map((_, i) => i).sort((x, y) => a[x] < a[y] ? -k : a[x] > a[y] ? k : x - y); }); def('array.binary_search(id,val)', (c, s, a, v) => a.indexOf(v)); def('array.reverse(id)', (c, s, a) => { a.reverse(); }); def('array.indexof(id,value)', (c, s, a, v) => a.indexOf(v)); def('array.includes(id,value)', (c, s, a, v) => a.includes(v)); def('array.slice(id,from,to)', (c, s, a, x, y) => a.slice(x, y)); def('array.concat(id1,id2)', (c, s, a, b) => { a.push(...b); return a; }); def('array.copy(id)', (c, s, a) => a.slice()); def('array.join(id,separator)', (c, s, a, q = ',') => a.map(x => fmt(x)).join(q)); def('array.fill(id,value,from,to)', (c, s, a, v, x = 0, y) => { a.fill(v, x, y); });
def('array.percentile_linear_interpolation(id,percentage)', (c, s, a, p) => { const q = nums(a).sort((x, y) => x - y), k = p / 100 * (q.length - 1), f = Math.floor(k); return q[f] + (k - f) * ((q[f + 1] ?? q[f]) - q[f]); });
def('map.new()', () => new Map()); def('map.put(id,key,value)', (c, s, m, k, v) => { m.set(k, v); }); def('map.get(id,key)', (c, s, m, k) => m.has(k) ? m.get(k) : NaN); def('map.contains(id,key)', (c, s, m, k) => m.has(k)); def('map.remove(id,key)', (c, s, m, k) => { m.delete(k); }); def('map.keys(id)', (c, s, m) => [...m.keys()]); def('map.values(id)', (c, s, m) => [...m.values()]); def('map.size(id)', (c, s, m) => m.size); def('map.clear(id)', (c, s, m) => m.clear());
/* time */
const parts = (c, t, z) => { if (isNa(t)) t = c.d.t[c.i] * 1000; return new Date(t + tzOff(z, t / 1000) * 1000); };
const TP = { hour: d => d.getUTCHours(), minute: d => d.getUTCMinutes(), second: d => d.getUTCSeconds(), dayofweek: d => d.getUTCDay() + 1, dayofmonth: d => d.getUTCDate(), month: d => d.getUTCMonth() + 1, year: d => d.getUTCFullYear(), weekofyear: d => Math.ceil(((d - Date.UTC(d.getUTCFullYear(), 0, 1)) / 864e5 + 1) / 7) };
for (const k in TP) def(`${k}(time,timezone)`, (c, s, t, z) => TP[k](parts(c, t, z)));
const inSess = (c, spec, z) => { const d = parts(c, NaN, z), m = d.getUTCHours() * 60 + d.getUTCMinutes(), [hrs, days] = spec.split(':'); return hrs.split(',').some(h => { const q = /^(\d\d)(\d\d)-(\d\d)(\d\d)$/.exec(h.trim()); if (!q) throw new PineError(`Session "${spec}" is not valid. Use the form 0800-1700`); const a = +q[1] * 60 + +q[2], b = +q[3] * 60 + +q[4], on = a < b ? m >= a && m < b : m >= a || m < b; return on && (!days || days.includes(String(d.getUTCDay() + 1))); }); };
def('time(timeframe,session,timezone)', (c, s, tf, q, z) => { if (q && !inSess(c, q, z)) return NaN; const m = tfMin(tf, c.tf); if (m <= c.tf) return c.d.t[c.i] * 1000; const b = bucket(c.d.t[c.i], m); if (s.b !== b) { s.b = b; s.t = c.d.t[c.i] * 1000; } return s.t; }); B.time_close = { p: B.time.p, fn: (c, s, ...a) => B.time.fn(c, s, ...a) + tfMin(a[0], c.tf) * 6e4 };
def('timestamp()', (c, s, ...a) => { if (a.length === 1) { const t = Date.parse(a[0]); if (isNa(t)) throw new PineError(`Date "${a[0]}" could not be read`); return t; } let z; if (typeof a[0] === 'string') z = a.shift(); const u = Date.UTC(a[0], a[1] - 1, a[2], a[3] || 0, a[4] || 0, a[5] || 0) / 1000; return (u - tzOff(z, u)) * 1000; });
def('timeframe.in_seconds(timeframe)', (c, s, x = '') => tfMin(x, c.tf) * 60); def('timeframe.change(timeframe)', (c, s, x) => { const b = bucket(c.d.t[c.i], tfMin(x, c.tf)), r = s.b !== undefined && s.b !== b; s.b = b; return r; });
/* drawing objects */
const draw = (kind, sig, keys) => { def(`${kind}.new(${sig})`, (c, s, ...a) => { const o = { kind }; keys.forEach((k, i) => { if (a[i] !== undefined) o[k] = a[i]; }); o.bar = c.i; if (!c.sub) c.out.objs.push(o); return o; }); def(`${kind}.delete(id)`, (c, s, o) => { if (o && o.kind) o.dead = true; }); def(`${kind}.copy(id)`, (c, s, o) => { const q = { ...o }; c.out.objs.push(q); return q; }); for (const k of keys) { def(`${kind}.set_${k}(id,v)`, (c, s, o, v) => { if (o && o.kind) o[k] = v; }); def(`${kind}.get_${k}(id)`, (c, s, o) => o && o.kind ? o[k] : NaN); } };
draw('line', 'x1,y1,x2,y2,xloc,extend,color,style,width', ['x1', 'y1', 'x2', 'y2', 'xloc', 'extend', 'color', 'style', 'width']);
draw('label', 'x,y,text,xloc,yloc,color,style,textcolor,size,textalign,tooltip', ['x', 'y', 'text', 'xloc', 'yloc', 'color', 'style', 'textcolor', 'size', 'textalign', 'tooltip']);
draw('box', 'left,top,right,bottom,border_color,border_width,border_style,extend,xloc,bgcolor,text,text_size,text_color', ['left', 'top', 'right', 'bottom', 'border_color', 'border_width', 'border_style', 'extend', 'xloc', 'bgcolor', 'text', 'text_size', 'text_color']);
const set2 = (n, a, b) => def(`${n}(id,x,y)`, (c, s, o, x, y) => { if (o && o.kind) { o[a] = x; o[b] = y; } }); set2('line.set_xy1', 'x1', 'y1'); set2('line.set_xy2', 'x2', 'y2'); set2('label.set_xy', 'x', 'y'); set2('box.set_lefttop', 'left', 'top'); set2('box.set_rightbottom', 'right', 'bottom');
def('line.get_price(id,x)', (c, s, o, x) => o.y1 + (o.y2 - o.y1) * (x - o.x1) / (o.x2 - o.x1 || 1));
/* data */
def('ticker.heikinashi(symbol)', () => { throw new PineError('Heikin Ashi data is not available here'); });
def('runtime.error(message)', (c, s, m) => { throw new PineError(`The script stopped itself: ${m}`); }); for (const k of ['log.info', 'log.warning', 'log.error']) def(`${k}(message)`, (c, s, m) => { c.out.logs.push(fmt(m)); if (c.out.logs.length > 200) c.out.logs.shift(); });

/* Functions that need the call site as well as the values */
const SP = {};
const spec = (sig, fn) => { const m = /^([\w.]+)\((.*)\)$/.exec(sig); SP[m[1]] = { p: m[2].split(','), fn }; };
const slot = (c, n, list, mk) => { let o = c.sites[n.id]; if (!o) { o = c.sites[n.id] = mk(); list.push(o); } return o; };
spec('plot(series,title,color,linewidth,style,trackprice,histbase,offset,join,editable,show_last,display)', (c, n, a) => { if (c.sub) return; const o = slot(c, n, c.out.plots, () => ({ title: a.title || 'Plot ' + (c.out.plots.length + 1), color: a.color || COL.blue, width: a.linewidth || 1, style: String(a.style || 'plot.style_line').slice(11), hide: a.display === 'display.none', data: [], colors: null, offset: a.offset || 0 })); o.data[c.i] = isNa(a.series) ? NaN : +a.series; if (a.color !== undefined && a.color !== o.color && !o.colors) o.colors = Array(c.i).fill(o.color); if (o.colors) o.colors[c.i] = isNa(a.color) ? null : a.color; return o; });
spec('hline(price,title,color,linestyle,linewidth)', (c, n, a) => c.sub ? null : slot(c, n, c.out.hlines, () => ({ price: a.price, title: a.title || '', color: a.color || COL.gray })));
const mark = (dflt) => (c, n, a) => { if (c.sub) return; const v = a.series; if (isNa(v) || v === false || v === 0) return; c.out.marks.push({ i: c.i + (a.offset || 0), loc: String(a.location || 'location.abovebar').slice(9), shape: String(a.style || dflt).replace('shape.', ''), color: isNa(a.color) ? COL.blue : a.color, text: a.text || a.char || '', title: a.title || '', y: a.location === 'location.absolute' ? v : undefined }); };
spec('plotshape(series,title,style,location,color,offset,text,textcolor,editable,size,show_last,display)', mark('shape.xcross')); spec('plotchar(series,title,char,location,color,offset,text,textcolor,editable,size)', mark('char')); spec('plotarrow(series,title,colorup,colordown)', (c, n, a) => { if (!c.sub && a.series) c.out.marks.push({ i: c.i, loc: a.series > 0 ? 'belowbar' : 'abovebar', shape: a.series > 0 ? 'arrowup' : 'arrowdown', color: a.series > 0 ? COL.green : COL.red, text: '' }); });
spec('fill(a,b,color,title)', () => { }); spec('bgcolor(color,offset,editable,show_last,title)', (c, n, a) => { if (!c.sub && !isNa(a.color)) c.out.bg[c.i + (a.offset || 0)] = a.color; }); spec('barcolor(color,offset)', (c, n, a) => { if (!c.sub && !isNa(a.color)) c.out.bars[c.i] = a.color; });
spec('alertcondition(condition,title,message)', (c, n, a) => { if (c.sub) return; const o = slot(c, n, c.out.alerts, () => ({ id: n.id, title: a.title || 'Alert', message: a.message || '', hits: [] })); if (a.condition === true && c.confirmed(c.i)) o.hits.push(c.i); });
spec('alert(message,freq)', (c, n, a) => { if (c.sub) return; const o = slot(c, n, c.out.alerts, () => ({ id: n.id, title: 'alert()', message: '', hits: [], messages: {} })); if (c.confirmed(c.i)) { o.hits.push(c.i); o.message = fmt(a.message); o.messages[c.i] = o.message; } });
spec('indicator(title,shorttitle,overlay,format,precision)', (c, n, a) => { c.out.meta = { kind: 'indicator', title: a.title || 'Indicator', overlay: !!a.overlay }; });
spec('strategy(title,shorttitle,overlay,format,precision,scale,pyramiding,calc_on_order_fills,calc_on_every_tick,max_bars_back,backtest_fill_limits_assumption,default_qty_type,default_qty_value,initial_capital,currency,slippage,commission_type,commission_value,process_orders_on_close)', (c, n, a) => { if (!c.out.meta) { c.out.meta = { kind: 'strategy', title: a.title || 'Strategy', overlay: a.overlay !== false }; c.bk.init(a); } });
const inp = type => (c, n, a) => { let o = c.sites[n.id]; if (!o) { const base = String(a.title || 'Input ' + (c.out.inputs.length + 1)); let key = base, q = 2; while (c.out.inputs.some(x => x.key === key)) key = `${base} (${q++})`; const ty = type || (typeof a.defval === 'boolean' ? 'bool' : typeof a.defval === 'number' ? 'float' : 'string'); let v = c.params && key in c.params ? c.params[key] : a.defval; if (ty === 'int') v = Math.round(+v); if (ty === 'float' || ty === 'price') v = +v; if (ty === 'source' && typeof v === 'string') { o = { src: v }; } o = c.sites[n.id] = { v, src: ty === 'source' && typeof v === 'string' ? v : null }; c.out.inputs.push({ key, type: ty, def: ty === 'source' ? 'close' : a.defval, value: ty === 'source' ? (o.src || 'close') : v, min: a.minval, max: a.maxval, step: a.step, options: a.options, group: a.group }); } return o.src ? SER[o.src](c) : type === 'source' ? a.defval : o.v; };
const IP = 'defval,title,minval,maxval,step,tooltip,inline,group,confirm,display,options';
spec(`input(defval,title,tooltip,inline,group,display)`, inp()); spec(`input.int(${IP})`, inp('int')); spec(`input.float(${IP})`, inp('float')); spec(`input.price(${IP})`, inp('price'));
for (const [k, t] of [['bool', 'bool'], ['color', 'color'], ['source', 'source'], ['time', 'int'], ['text_area', 'string'], ['symbol', 'string']]) spec(`input.${k}(defval,title,tooltip,inline,group,confirm,display)`, inp(t));
for (const k of ['string', 'session', 'timeframe', 'enum']) spec(`input.${k}(defval,title,options,tooltip,inline,group,confirm,display)`, inp('string'));
/* strategy orders */
spec('strategy.entry(id,direction,qty,limit,stop,oca_name,oca_type,comment,alert_message,disable_alert)', (c, n, a) => { if (!c.sub) c.bk.entry(a); }); spec('strategy.order(id,direction,qty,limit,stop,oca_name,oca_type,comment)', (c, n, a) => { if (!c.sub) c.bk.entry(a, true); });
spec('strategy.exit(id,from_entry,qty,qty_percent,profit,limit,loss,stop,trail_price,trail_points,trail_offset,oca_name,comment)', (c, n, a) => { if (!c.sub) c.bk.exit(a); });
spec('strategy.close(id,comment,qty,qty_percent,alert_message,immediately)', (c, n, a) => { if (!c.sub) c.bk.close(a.id, a); }); spec('strategy.close_all(comment,alert_message,immediately)', (c, n, a) => { if (!c.sub) c.bk.close(null, a); });
spec('strategy.cancel(id)', (c, n, a) => { delete c.bk.pend[a.id]; delete c.bk.exits[a.id]; }); spec('strategy.cancel_all(x)', c => { c.bk.pend = {}; c.bk.exits = {}; });
for (const k of ['entry_price', 'exit_price', 'profit', 'entry_bar_index', 'exit_bar_index', 'size', 'entry_id', 'entry_time', 'exit_time']) { const get = (t, c) => !t ? NaN : k === 'entry_price' ? t.entry : k === 'exit_price' ? t.exit : k === 'profit' ? (t.pnl ?? NaN) : k === 'entry_bar_index' ? t.i : k === 'exit_bar_index' ? t.xi : k === 'size' ? t.dir * t.qty : k === 'entry_id' ? t.id : k === 'entry_time' ? c.d.t[t.i] * 1000 : c.d.t[t.xi] * 1000; spec(`strategy.closedtrades.${k}(n)`, (c, n, a) => get(c.bk.trades[a.n], c)); spec(`strategy.opentrades.${k}(n)`, (c, n, a) => get(c.bk.lots[a.n], c)); }
for (const k of ['max_drawdown', 'max_intraday_loss', 'max_position_size', 'allow_entry_in', 'max_cons_loss_days', 'max_intraday_filled_orders']) spec(`strategy.risk.${k}(value,type)`, c => c.warn(`strategy.risk.${k} is not applied in this test`));

/* series and constants */
const tk = c => c.opt.tick || 0.01, own = c => c.opt.sym || 'XAUUSD';
const SER = { open: c => c.d.o[c.i], high: c => c.d.h[c.i], low: c => c.d.l[c.i], close: c => c.d.c[c.i], hl2: c => (c.d.h[c.i] + c.d.l[c.i]) / 2, hlc3: c => (c.d.h[c.i] + c.d.l[c.i] + c.d.c[c.i]) / 3, ohlc4: c => (c.d.o[c.i] + c.d.h[c.i] + c.d.l[c.i] + c.d.c[c.i]) / 4, hlcc4: c => (c.d.h[c.i] + c.d.l[c.i] + 2 * c.d.c[c.i]) / 4,
  volume: c => { c.noVol('volume'); return NaN; }, bar_index: c => c.i, last_bar_index: c => c.d.t.length - 1, time: c => c.d.t[c.i] * 1000, time_close: c => (c.d.t[c.i] + c.tf * 60) * 1000, timenow: c => c.d.t[c.d.t.length - 1] * 1000, last_bar_time: c => c.d.t[c.d.t.length - 1] * 1000, time_tradingday: c => sessDay(c.d.t[c.i]) * DAY * 1000,
  'ta.tr': c => TR(c, false), 'ta.vwap': c => { c.noVol('ta.vwap'); return NaN; }, 'ta.obv': c => { c.noVol('ta.obv'); return NaN; },
  'barstate.isfirst': c => c.i === 0, 'barstate.islast': c => c.i === c.d.t.length - 1, 'barstate.isconfirmed': c => c.confirmed(c.i), 'barstate.ishistory': c => c.confirmed(c.i), 'barstate.isrealtime': c => !c.confirmed(c.i), 'barstate.isnew': () => true, 'barstate.islastconfirmedhistory': c => c.i === c.d.t.length - 1,
  'syminfo.tickerid': c => own(c), 'syminfo.ticker': c => own(c), 'syminfo.mintick': c => tk(c), 'syminfo.pointvalue': () => 1, 'syminfo.currency': () => 'USD', 'syminfo.type': () => 'commodity', 'syminfo.timezone': () => 'America/New_York', 'syminfo.prefix': () => 'OANDA', 'syminfo.root': c => own(c), 'syminfo.description': c => own(c), 'syminfo.session': () => '1800-1700',
  'timeframe.period': c => c.tf >= 10080 ? '1W' : c.tf >= 1440 ? '1D' : String(c.tf), 'timeframe.multiplier': c => c.tf >= 1440 ? 1 : c.tf, 'timeframe.isintraday': c => c.tf < 1440, 'timeframe.isminutes': c => c.tf < 1440, 'timeframe.isdaily': c => c.tf === 1440, 'timeframe.isweekly': c => c.tf === 10080, 'timeframe.ismonthly': c => c.tf === 43200, 'timeframe.isdwm': c => c.tf >= 1440, 'timeframe.isseconds': () => false,
  'strategy.position_size': c => c.bk.size(), 'strategy.position_avg_price': c => c.bk.avg(), 'strategy.equity': c => c.bk.equity(c.d.c[c.i]), 'strategy.netprofit': c => c.bk.bal - c.bk.cap, 'strategy.openprofit': c => c.bk.equity(c.d.c[c.i]) - c.bk.bal, 'strategy.initial_capital': c => c.bk.cap, 'strategy.opentrades': c => c.bk.lots.length, 'strategy.closedtrades': c => c.bk.trades.length, 'strategy.wintrades': c => c.bk.trades.filter(t => t.pnl > 0).length, 'strategy.losstrades': c => c.bk.trades.filter(t => t.pnl < 0).length, 'strategy.position_entry_name': c => c.bk.lots[0]?.id ?? '', 'strategy.max_drawdown': c => c.bk.ddMax, 'strategy.account_currency': () => 'GBP',
  'math.pi': () => Math.PI, 'math.e': () => Math.E, 'math.phi': () => 1.618033988749895, 'strategy.long': () => 'long', 'strategy.short': () => 'short', 'chart.fg_color': () => '#e8eef2', 'chart.bg_color': () => '#101820' };
for (const k in TP) SER[k] = c => TP[k](parts(c, NaN));
['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'].forEach((k, i) => SER['dayofweek.' + k] = () => i + 1); for (const k in COL) SER['color.' + k] = () => COL[k];
const CONST_NS = new Set(['shape', 'location', 'size', 'plot', 'line', 'label', 'box', 'extend', 'xloc', 'yloc', 'position', 'text', 'display', 'format', 'barmerge', 'strategy', 'alert', 'session', 'order', 'font', 'hline', 'currency', 'scale', 'adjustment', 'backadjustment', 'settlement_as_close', 'earnings', 'dividends', 'splits', 'syminfo', 'table']);

/* ───────── 5. Turn the tree into functions ───────── */
class Brk { } class Cnt { } const BRK = new Brk(), CNT = new Cnt();
class Frame { constructor(vars, path) { this.v = []; this.h = []; this.on = []; this.s = {}; this.f = {}; this.vars = vars; this.path = path; } commit(i) { for (const d of this.vars) if (d.hist) (this.h[d.x] || (this.h[d.x] = []))[i] = this.v[d.x]; } }
function compile(src) {
  const tree = parse(src), funcs = {}, methods = {}, types = {}, enums = {};
  let scope = null, fnc = null; const gvars = [];
  const push = () => { scope = { m: new Map(), up: scope }; }, pop = () => { scope = scope.up; };
  const declare = (name, persist) => { const list = fnc ? fnc.vars : gvars, d = { name, x: list.length, hist: false, persist, g: !fnc }; list.push(d); scope.m.set(name, d); return d; };
  const find = name => { for (let s = scope; s; s = s.up) if (s.m.has(name)) return s.m.get(name); return null; };
  const path = n => n.k === 'id' ? n.name : n.k === 'mem' ? (path(n.o) ? path(n.o) + '.' + n.name : null) : null;
  const rootId = n => n.k === 'mem' ? rootId(n.o) : n.k === 'id' ? n.name : null;
  const E = (n, m) => { throw new PineError(m, n.line); };
  const guard = (n, f) => (c, f0) => { try { return f(c, f0); } catch (e) { if (e instanceof PineError && !e.line) throw new PineError(e.message, n.line); if (!(e instanceof PineError)) throw new PineError(e instanceof TypeError ? 'This works on something that is na (empty) here. Check it with na() first' : e.message, n.line); throw e; } };
  const getv = d => d.g ? c => c.G.v[d.x] : (c, f) => f.v[d.x], setv = d => d.g ? (c, f, v) => { c.G.v[d.x] = v; } : (c, f, v) => { f.v[d.x] = v; };
  function ex(n) {
    switch (n.k) {
      case 'lit': { const v = n.v; return () => v; }
      case 'id': { const d = find(n.name); if (d) return getv(d); if (SER[n.name]) return SER[n.name]; if (B[n.name] || SP[n.name] || funcs[n.name]) E(n, `"${n.name}" is a function and needs brackets after it`); E(n, `"${n.name}" has not been defined`); }
      case 'mem': {
        const r = rootId(n), p = path(n); if (r && !find(r)) { if (enums[r]) { const f = enums[r].find(x => x[0] === n.name); if (!f) E(n, `${r} has no "${n.name}"`); return () => f[1]; } if (SER[p]) return SER[p]; if (CONST_NS.has(r)) return () => p; E(n, `"${p}" is not known here`); }
        const o = ex(n.o), k = n.name; return guard(n, (c, f) => { const v = o(c, f); if (isNa(v)) throw new PineError(`"${k}" was read from something empty (na)`); return v[k]; });
      }
      case 'un': { const a = ex(n.a); return n.op === '-' ? (c, f) => -a(c, f) : n.op === '+' ? a : (c, f) => { const v = a(c, f); return isNa(v) || v === false || v === 0; }; }
      case 'bin': {
        const a = ex(n.a), b = ex(n.b), t = v => v === true || (typeof v === 'number' && v === v && v !== 0);
        switch (n.op) {
          case 'and': return (c, f) => t(a(c, f)) && t(b(c, f)); case 'or': return (c, f) => t(a(c, f)) || t(b(c, f));
          case '+': return (c, f) => a(c, f) + b(c, f); case '-': return (c, f) => a(c, f) - b(c, f); case '*': return (c, f) => a(c, f) * b(c, f); case '/': return (c, f) => { const y = b(c, f), x = a(c, f); return y === 0 ? NaN : x / y; }; case '%': return (c, f) => a(c, f) % b(c, f);
          case '<': return (c, f) => a(c, f) < b(c, f); case '>': return (c, f) => a(c, f) > b(c, f); case '<=': return (c, f) => a(c, f) <= b(c, f); case '>=': return (c, f) => a(c, f) >= b(c, f);
          case '==': return (c, f) => a(c, f) === b(c, f); case '!=': return (c, f) => { const x = a(c, f), y = b(c, f); return !isNa(x) && !isNa(y) && x !== y; };
        }
      }
      case 'tern': { const q = ex(n.c), a = ex(n.a), b = ex(n.b); return (c, f) => q(c, f) === true ? a(c, f) : b(c, f); }
      case 'list': { const it = n.items.map(ex); return (c, f) => it.map(x => x(c, f)); }
      case 'hist': {
        const off = ex(n.n), chk = v => { if (isNa(v)) return NaN; v = Math.floor(v); if (v < 0) throw new PineError('A script cannot look forward: the number in [ ] must be 0 or more'); return v; };
        if (n.a.k === 'id') { const d = find(n.a.name); if (d) { d.hist = true; const now = getv(d); return guard(n, (c, f) => { const o = chk(off(c, f)); if (o === 0) return now(c, f); const h = (d.g ? c.G : f).h[d.x]; const v = h && h[c.i - o]; return v === undefined ? NaN : v; }); } const S = { open: 'o', high: 'h', low: 'l', close: 'c' }[n.a.name]; if (S) return guard(n, (c, f) => { const j = c.i - chk(off(c, f)); return j >= 0 ? c.d[S][j] : NaN; }); if (n.a.name === 'time') return guard(n, (c, f) => { const j = c.i - chk(off(c, f)); return j >= 0 ? c.d.t[j] * 1000 : NaN; }); }
        const a = ex(n.a), id = n.id; return guard(n, (c, f) => { const s = f.s[id] || (f.s[id] = []); s[c.i] = a(c, f); const v = s[c.i - chk(off(c, f))]; return v === undefined ? NaN : v; });
      }
      case 'call': return call(n);
      case 'if': { const q = ex(n.c), a = blk(n.then), b = n.els ? blk(n.els) : null; return (c, f) => q(c, f) === true ? a(c, f) : b ? b(c, f) : NaN; }
      case 'switch': { const on = n.on && ex(n.on), cs = n.cases.map(x => [x.c && ex(x.c), blk(x.body)]); return (c, f) => { const v = on && on(c, f); for (const [q, b] of cs) if (!q || (on ? q(c, f) === v : q(c, f) === true)) return b(c, f); return NaN; }; }
      case 'for': { const a = ex(n.a), b = ex(n.b), by = n.by && ex(n.by); push(); const d = declare(n.x), set = setv(d), body = blk(n.body); pop(); return guard(n, (c, f) => { const x = a(c, f), y = b(c, f); if (isNa(x) || isNa(y)) return NaN; const st = Math.abs(by ? by(c, f) : 1) * (y >= x ? 1 : -1); if (!st) throw new PineError('This loop never moves'); let r = NaN; for (let i = x; st > 0 ? i <= y : i >= y; i += st) { c.tick(); set(c, f, i); const v = body(c, f); if (v === BRK) break; if (v !== CNT) r = v; } return r; }); }
      case 'forin': { const a = ex(n.a); push(); const di = n.i && declare(n.i), d = declare(n.x), si = di && setv(di), set = setv(d), body = blk(n.body); pop(); return guard(n, (c, f) => { let q = a(c, f); if (q instanceof Map) q = [...q.entries()]; let r = NaN; for (let i = 0; i < q.length; i++) { c.tick(); if (si) si(c, f, i); set(c, f, q[i]); const v = body(c, f); if (v === BRK) break; if (v !== CNT) r = v; } return r; }); }
      case 'while': { const q = ex(n.c), body = blk(n.body); return guard(n, (c, f) => { let r = NaN; while (q(c, f) === true) { c.tick(); const v = body(c, f); if (v === BRK) break; if (v !== CNT) r = v; } return r; }); }
    }
    E(n, 'This part of the script is not supported');
  }
  const TYPED = v => Array.isArray(v) ? 'array' : v instanceof Map ? 'map' : typeof v === 'string' ? 'str' : v && v.kind ? v.kind : null;
  function userCall(n, fn, argx) {
    const id = n.id; if (argx.length > fn.params.length) E(n, `${fn.name}() takes ${fn.params.length} values, not ${argx.length}`);
    return (c, f) => { let q = f.f[id]; if (!q) q = f.f[id] = new Frame(fn.vars, f.path + '/' + id); const vals = fn.params.map((p, i) => argx[i] ? argx[i](c, f) : p.def ? p.def(c, q) : NaN); if (++c.depth > 60) throw new PineError(`${fn.name}() calls itself too deeply`, n.line); vals.forEach((v, i) => { q.v[fn.params[i].d.x] = v; }); const r = fn.run(c, q); q.commit(c.i); c.depth--; return r; };
  }
  function order(n, params, name, args = n.args) { const out = args.map(ex); for (const k in n.named) { const i = params.indexOf(k); if (i < 0) { if (B[name] || SP[name]) { ex(n.named[k]); continue; } E(n, `${name}() has no setting called "${k}"`); } out[i] = ex(n.named[k]); } return out; }
  function call(n) {
    const p = path(n.f), r = rootId(n.f), local = r && find(r);
    if (p && !local && !(n.f.k === 'mem' && SER[path(n.f.o)] && !B[p] && !SP[p])) {
      if (n.f.k === 'id' && funcs[p]) { const fn = funcs[p]; return userCall(n, fn, order(n, fn.params.map(x => x.name), p)); }
      if (types[r] && n.f.k === 'mem') { const T = types[r]; if (n.f.name === 'new') { const a = order(n, T.map(x => x.name), p); return (c, f) => { const o = {}; T.forEach((x, i) => { o[x.name] = a[i] ? a[i](c, f) : x.def ? x.def(c, f) : NaN; }); return o; }; } if (n.f.name === 'copy') { const a = ex(n.args[0]); return (c, f) => ({ ...a(c, f) }); } }
      if (p === 'request.security') return security(n);
      if (p.startsWith('request.')) E(n, `${p} needs data this app does not have`);
      if (r === 'table') { const a = [...n.args, ...Object.values(n.named)].map(ex); return (c, f) => { if (p !== 'table.new' && c.i < c.d.t.length - 1) return; c.warn('Tables are not drawn on this chart. They will show in TradingView'); return { kind: 'table' }; }; }
      if (r === 'matrix' || r === 'polyline' || r === 'linefill') E(n, `${r} functions are not supported here yet`);
      if (SP[p]) { const S = SP[p], a = order(n, S.p, p), ks = S.p; return guard(n, (c, f) => { const o = {}; for (let i = 0; i < ks.length; i++) if (a[i]) o[ks[i]] = a[i](c, f); return S.fn(c, n, o); }); }
      if (B[p]) { const S = B[p], a = order(n, S.p, p), fn = S.fn, id = n.id; for (let i = 0; i < a.length; i++) if (!a[i]) a[i] = () => undefined; const [x, y, z] = a; if (a.length === 1) return guard(n, (c, f) => fn(c, f.s[id] || (f.s[id] = {}), x(c, f))); if (a.length === 2) return guard(n, (c, f) => fn(c, f.s[id] || (f.s[id] = {}), x(c, f), y(c, f))); if (a.length === 3) return guard(n, (c, f) => fn(c, f.s[id] || (f.s[id] = {}), x(c, f), y(c, f), z(c, f))); return guard(n, (c, f) => fn(c, f.s[id] || (f.s[id] = {}), ...a.map(g => g(c, f)))); }
      E(n, `${p}() is not available${/^(sma|ema|rsi|crossover|crossunder|highest|lowest|atr|security|study|stoch|macd|change|valuewhen|barssince|pivothigh|pivotlow|tostring)$/.test(p) ? '. This is old Pine: use the ta., str. or request. version' : ' here'}`);
    }
    if (n.f.k !== 'mem') E(n, 'This cannot be called like a function');
    const o = ex(n.f.o), m = n.f.name;
    if (methods[m]) { const fn = methods[m]; const a = order({ ...n, args: [] }, fn.params.map(x => x.name), m, []); n.args.forEach((x, i) => { a[i + 1] = ex(x); }); a[0] = o; return userCall(n, fn, a); }
    const a = n.args.map(ex), nm = Object.entries(n.named).map(([k, v]) => [k, ex(v)]), id = n.id;
    return guard(n, (c, f) => { const v = o(c, f); if (isNa(v)) { if (m === 'delete' || m.startsWith('set_')) return; throw new PineError(`.${m}() was used on something empty (na)`); } if (m === 'copy' && !TYPED(v)) return { ...v }; if (v.kind === 'table') return; const k = TYPED(v) + '.' + m, S = B[k]; if (!S) throw new PineError(`.${m}() is not available here`); const q = [v, ...a.map(g => g(c, f))]; for (const [kk, g] of nm) q[S.p.indexOf(kk)] = g(c, f); return S.fn(c, f.s[id] || (f.s[id] = {}), ...q); });
  }
  function security(n) {
    const names = ['symbol', 'timeframe', 'expression', 'gaps', 'lookahead', 'ignore_invalid_symbol', 'currency', 'calc_bars_count'];
    const expr = n.named.expression || n.args[2];
    // Only a literal positive offset on every expression can prove that
    // lookahead_on does not expose the current HTF candle's future close.
    const literalOffsets = x => x && x.k === 'hist' && x.n.k === 'lit' && Number.isInteger(x.n.v) && x.n.v > 0 ? [x.n.v] :
      x && x.k === 'list' && x.items.length && x.items.every(y => literalOffsets(y).length) ? x.items.flatMap(literalOffsets) : [];
    // A named user function may explicitly return such a value or tuple.
    // Inspect only its terminal expression: do not recursively expand other
    // calls or infer history through branches, arguments or dynamic offsets.
    // This bounded proof cannot chase recursive function definitions.
    const terminal = expr?.k === 'call' && expr.f.k === 'id' && !find(expr.f.name) ? funcs[expr.f.name]?.returnExpr : null;
    const safeOffsets = literalOffsets(terminal || expr);
    const nested = x => x && typeof x === 'object' && (x.k === 'call' && path(x.f) === 'request.security' ||
      Object.values(x).some(v => typeof v === 'object' && nested(v)));
    if (nested(expr)) E(n, 'Nested request.security calls are not supported here; the script was not run');
    const a = order(n, names, 'request.security');
    if (!a[2]) E(n, 'request.security needs a symbol, a timeframe and a value');
    const id = n.id;
    const empty = v => Array.isArray(v) ? v.map(() => NaN) : NaN;
    return guard(n, (c, f) => {
      const key = f.path + ':' + id;
      const sym = String(a[0](c, f)), tf = tfMin(a[1](c, f), c.tf);
      const matches = sym.split(':').pop().toUpperCase() === own(c) || own(c) === 'XAUUSD' && /^(XAUUSD|GOLD)$/i.test(sym.split(':').pop());
      if (c.sub) {
        // Do not substitute the current symbol/timeframe for an unsupported
        // dependency, including a request made indirectly by a function.
        if (c.securityDepth) { c.unsafeSecurity = true; return NaN; }
        if (!matches || tf !== c.tf) return empty(a[2](c, f));
        c.securityDepth++;
        let v; try { v = a[2](c, f); } finally { c.securityDepth--; }
        (c.cap[key] || (c.cap[key] = []))[c.i] = v;
        return v;
      }
      let s = c.sec[key];
      if (!s) {
        if (!matches) { c.warn(`${sym} data is not loaded, so parts that use it stay empty`); s = c.sec[key] = { dead: true }; }
        else if (tf < c.tf) { c.warn('Part of this script reads a smaller timeframe than the chart, so that part stays empty. Use a smaller chart timeframe to see it'); s = c.sec[key] = { dead: true }; }
        else {
          const on = a[4] ? a[4](c, f) === 'barmerge.lookahead_on' : false;
          const gaps = a[3] ? a[3](c, f) === 'barmerge.gaps_on' : false;
          if (tf > c.tf && on && !safeOffsets.length) throw new PineError('Unsafe request.security lookahead_on: every expression must use a positive literal history offset, such as close[1]. The script was not run to avoid future leakage.', n.line);
          s = c.sec[key] = { tf, on, gaps, offsets: on ? safeOffsets : [] };
          if (tf > c.tf) s.run = c.higher(tf);
        }
      }
      if (s.dead) return empty(a[2](c, f));
      if (!s.run) return a[2](c, f);
      const R = s.run, j = s.on ? R.map[c.i] : R.done[c.i], v = R.cap[key];
      const sparse = s.gaps && (c.i > 0 && (s.on ? R.map[c.i - 1] : R.done[c.i - 1]) === j);
      const unavailable = s.on && s.offsets.some(k => R.complete[j - k] !== true);
      const z = !sparse && !unavailable && j >= 0 && v ? v[j] : undefined;
      return z === undefined ? empty(v && v.find(Array.isArray)) : z;
    });
  }
  function st(n) {
    switch (n.k) {
      case 'expr': return ex(n.e); case 'break': return () => BRK; case 'continue': return () => CNT;
      case 'decl': { const v = ex(n.init), d = declare(n.name, n.persist), set = setv(d); if (!n.persist) return (c, f) => { const x = v(c, f); set(c, f, x); return x; }; return (c, f) => { const F = d.g ? c.G : f; if (!F.on[d.x]) { F.on[d.x] = true; F.v[d.x] = v(c, f); } return F.v[d.x]; }; }
      case 'tuple': { const v = ex(n.init), ds = n.names.map(x => declare(x)), ss = ds.map(setv); return guard(n, (c, f) => { const x = v(c, f); if (!Array.isArray(x)) { if (isNa(x)) { ss.forEach(s => s(c, f, NaN)); return; } throw new PineError('The right side does not give a list of values'); } ss.forEach((s, i) => s(c, f, x[i])); return x; }); }
      case 'set': { const v = ex(n.val); if (n.to.k === 'id') { const d = find(n.to.name); if (!d) E(n, `"${n.to.name}" has not been defined. Use = the first time and := after that`); const set = setv(d); return (c, f) => { const x = v(c, f); set(c, f, x); return x; }; } const o = ex(n.to.o), k = n.to.name; return guard(n, (c, f) => { const t = o(c, f); if (isNa(t)) throw new PineError(`"${k}" was set on something empty (na)`); return t[k] = v(c, f); }); }
      case 'type': types[n.name] = n.fields.map(x => ({ name: x.name, def: x.def && ex(x.def) })); return () => { }; case 'enum': enums[n.name] = n.fields; return () => { };
      case 'func': { if (fnc) E(n, 'A function cannot be defined inside another one'); const tail = n.body[n.body.length - 1]; const fn = { name: n.name, vars: [], params: null, run: null, returnExpr: tail?.k === 'expr' ? tail.e : null }; const defs = n.params.map(x => x.def && ex(x.def)); fnc = fn; push(); fn.params = n.params.map((x, i) => ({ name: x.name, def: defs[i], d: declare(x.name) })); fn.run = blk(n.body, true); pop(); fnc = null; if (n.method) methods[n.name] = fn; funcs[n.name] = fn; return () => { }; }
    }
    return ex(n);
  }
  function blk(b, flat) { if (!flat) push(); const s = b.map(st), k = s.length; if (!flat) pop(); if (k === 1) return s[0]; return (c, f) => { let r = NaN; for (let i = 0; i < k; i++) { r = s[i](c, f); if (r === BRK || r === CNT) return r; } return r; }; }
  push(); const steps = tree.body.map(st), run = (c, f) => { for (let i = 0; i < steps.length; i++) steps[i](c, f); };
  // on a higher timeframe pass only the requested value matters, so a drawing step that fails there is skipped
  const soft = (c, f) => { for (let i = 0; i < steps.length; i++) try { steps[i](c, f); } catch (e) { if (/too long/.test(e.message)) throw e; c.depth = 0; } };
  return { run, soft, gvars, src };
}

/* ───────── 6. Broker: fills orders on the next candle, with the spread, worst case first ───────── */
class Broker {
  constructor(o) { this.o = o; this.cap = this.bal = o.capital; this.lots = []; this.trades = []; this.pend = {}; this.exits = {}; this.now = []; this.pyr = 0; this.eq = []; this.peak = this.cap; this.ddMax = 0; this.ddPct = 0; this.sp = o.spread / 2; this.qt = 'fixed'; this.qv = 1; this.slip = 0; this.ct = null; this.cv = 0; this.noStop = 0; this.bust = false; this.tick = o.tick || 0.01; }
  init(a) { this.pyr = a.pyramiding || 0; this.qt = String(a.default_qty_type || 'strategy.fixed').slice(9); this.qv = a.default_qty_value || 1; this.poc = a.process_orders_on_close === true; if (this.o.sizing === 'script') { if (a.initial_capital) this.cap = this.bal = this.peak = a.initial_capital; } this.slip = (a.slippage || 0) * this.tick; this.ct = a.commission_type; this.cv = a.commission_value || 0; }
  size() { return this.lots.reduce((s, l) => s + l.dir * l.qty, 0); } avg() { let q = 0, v = 0; for (const l of this.lots) { q += l.qty; v += l.qty * l.entry; } return q ? v / q : NaN; }
  fx() { return this.o.sizing === 'script' ? this.o.fx || 1 : 1; }
  equity(px) { let e = this.bal; for (const l of this.lots) e += l.dir * (px - l.dir * this.sp - l.entry) * l.qty / this.fx(); return e; }
  entry(a, raw) { if (isNa(a.direction)) return; const d = a.direction === 'long' || a.direction === true ? 1 : -1; this.pend[a.id] = { id: a.id, d, qty: a.qty, limit: isNa(a.limit) ? null : a.limit, stop: isNa(a.stop) ? null : a.stop, raw, comment: a.comment }; }
  exit(a) { const n = x => isNa(x) ? null : x; this.exits[a.id + '|' + (a.from_entry || '')] = { id: a.id, from: a.from_entry || '', qty: n(a.qty), pct: n(a.qty_percent), stop: n(a.stop), limit: n(a.limit), profit: n(a.profit), loss: n(a.loss), tp: n(a.trail_price), tpt: n(a.trail_points), to: n(a.trail_offset), comment: a.comment }; }
  close(id, a) { this.now.push({ id, qty: isNa(a.qty) ? null : a.qty, pct: isNa(a.qty_percent) ? null : a.qty_percent, why: a.comment || 'Closed by rule' }); }
  fee(px, q) { return this.ct === 'strategy.commission.percent' ? px * q * this.cv / 100 / this.fx() : this.ct === 'strategy.commission.cash_per_contract' ? q * this.cv : this.ct === 'strategy.commission.cash_per_order' ? this.cv : 0; }
  shut(l, px, i, why, q = l.qty) { q = Math.min(q, l.qty); const sh = q / l.qty, risk = l.risk * sh, f = l.fee * sh + this.fee(px, q), pnl = l.dir * (px - l.entry) * q / this.fx() - f; this.bal += pnl; this.trades.push({ id: l.id, dir: l.dir, i: l.i, xi: i, entry: l.entry, exit: px, qty: q, pnl, r: risk ? pnl / risk : NaN, stop: l.stop0, why, mfe: l.mfe, mae: l.mae, bal: this.bal }); l.qty -= q; l.risk -= risk; l.fee *= 1 - sh; if (l.qty < 1e-9) this.lots.splice(this.lots.indexOf(l), 1); }
  stopFor(id, px, d) { let s = null; for (const k in this.exits) { const e = this.exits[k]; if (e.from && e.from !== id) continue; const v = e.stop ?? (e.loss != null ? px - d * e.loss * this.tick : e.tpt != null && e.to != null ? null : null); if (v != null && (s == null || d * v > d * s)) s = v; } return s; }
  fill(o, px, i, late) {
    const cur = this.size(); if (cur * o.d < 0) { for (const l of [...this.lots]) this.shut(l, px, i, 'Reversed'); } else if (!o.raw && this.lots.length > this.pyr) return; if (this.bust) return;
    const st = this.stopFor(o.id, px, o.d), gone = st != null && o.d * (px - st) <= 0, gap = st == null ? 0 : gone ? Math.max(Math.abs((this.pc ?? px) - st), this.tick) : Math.max(Math.abs(px - st), this.tick), eq = this.equity(px); let q; if (eq <= 0) { this.bust = true; return; }
    if (this.o.sizing === 'risk') { if (st != null) q = eq * this.o.risk / 100 / gap; else { q = eq / px; this.noStop++; } } else q = !isNa(o.qty) ? o.qty : this.qt === 'percent_of_equity' ? eq * this.qv / 100 * this.fx() / px : this.qt === 'cash' ? this.qv * this.fx() / px : this.qv;
    if (!(q > 0)) return; this.lots.push({ id: o.id, dir: o.d, entry: px, qty: q, i, stop0: st, risk: gap * q / this.fx(), fee: this.fee(px, q), best: px, mfe: 0, mae: 0, late, q0: q, done: {} });
  }
  open(d, i, px) { // market orders at a price
    for (const n of this.now) for (const l of [...this.lots]) if (n.id === null || l.id === n.id) this.shut(l, px - l.dir * (this.sp + this.slip), i, n.why, n.qty ?? (n.pct != null ? l.qty * n.pct / 100 : l.qty));
    this.now = []; for (const k in this.pend) { const o = this.pend[k]; if (o.limit == null && o.stop == null) { delete this.pend[k]; this.fill(o, px + o.d * (this.sp + this.slip), i, false); } }
  }
  bar(d, i) {
    this.pc = i ? d.c[i - 1] : d.o[i]; const O = d.o[i], H = d.h[i], L = d.l[i], s = this.sp; if (!this.poc) this.open(d, i, O);
    for (const k in this.pend) { const o = this.pend[k]; if (o.limit == null && o.stop == null) continue; const hi = H + s * o.d, lo = L + s * o.d, op = O + s * o.d; let px = null; if (o.stop != null && o.limit == null) { if (o.d > 0 ? hi >= o.stop : lo <= o.stop) px = (o.d > 0 ? Math.max(o.stop, op) : Math.min(o.stop, op)) + o.d * this.slip; } else if (o.stop == null) { if (o.d > 0 ? lo <= o.limit : hi >= o.limit) px = o.d > 0 ? Math.min(o.limit, op) : Math.max(o.limit, op); } else if (o.d > 0 ? hi >= o.stop : lo <= o.stop) { o.stop = null; } if (px != null) { delete this.pend[k]; this.fill(o, px, i, true); } }
    for (const l of [...this.lots]) {
      const h = H - s * l.dir, w = L - s * l.dir, o = O - s * l.dir, D = l.dir, late = l.late && l.i === i;
      for (const k in this.exits) {
        const e = this.exits[k]; if (e.from && e.from !== l.id || l.done[k] || l.qty < 1e-9) continue;
        let sl = e.stop ?? (e.loss != null ? l.entry - D * e.loss * this.tick : null); const tp = e.limit ?? (e.profit != null ? l.entry + D * e.profit * this.tick : null); let tr = false;
        if (e.to != null && (e.tp != null || e.tpt != null)) { const act = e.tp ?? l.entry + D * e.tpt * this.tick; if (D * (l.best - act) >= 0) { const t = l.best - D * e.to * this.tick; if (sl == null || D * t > D * sl) { sl = t; tr = true; } } }
        const q = e.qty ?? (e.pct != null ? l.q0 * e.pct / 100 : l.qty); const first = l.i === i;
        if (sl != null && (D > 0 ? w <= sl : h >= sl)) { const px = late ? sl : D > 0 ? Math.min(sl, o) : Math.max(sl, o); l.mae = Math.min(l.mae, D * (px - l.entry)); l.done[k] = 1; this.shut(l, px - D * this.slip, i, tr ? 'Trailing stop' : Math.abs(sl - l.entry) < this.tick * 2 ? 'Breakeven' : 'Stop', q); continue; }
        if (tp != null && !late && (D > 0 ? h >= tp : w <= tp)) { const px = first ? tp : D > 0 ? Math.max(tp, o) : Math.min(tp, o); l.done[k] = 1; l.mfe = Math.max(l.mfe, D * (px - l.entry)); this.shut(l, px, i, 'Target', q); }
      }
      if (l.qty > 1e-9) { const b = D > 0 ? h : w, a = D > 0 ? w : h; if (D * (b - l.best) > 0) l.best = b; l.mfe = Math.max(l.mfe, D * (b - l.entry)); l.mae = Math.min(l.mae, D * (a - l.entry)); }
    }
    if (!this.lots.length && !Object.keys(this.pend).length) this.exits = {};
  }
  after(d, i) { if (this.poc) this.open(d, i, d.c[i]); const e = this.equity(d.c[i]); this.eq.push(e); if (e > this.peak) this.peak = e; const x = this.peak - e; if (x > this.ddMax) this.ddMax = x; if (x / this.peak > this.ddPct) this.ddPct = x / this.peak; }
}

/* ───────── 7. Run ───────── */
class Ctx {
  constructor(prog, d, tf, opt, sub) { this.prog = prog; this.d = d; this.tf = tf; this.opt = opt; this.sub = !!sub; this.params = opt.params; this.i = 0; this.G = new Frame(prog.gvars, 'g'); this.sites = {}; this.sec = {}; this.hi = {}; this.cap = {}; this.depth = 0; this.securityDepth = 0; this.loops = 0; this.t0 = Date.now(); this.warns = new Set(); this.out = { meta: null, plots: [], hlines: [], marks: [], bg: {}, bars: {}, objs: [], alerts: [], inputs: [], logs: [] }; this.bk = new Broker({ capital: 10000, spread: 0.3, risk: 1, sizing: 'risk', fx: 1, ...opt.broker }); }
  warn(m) { this.warns.add(m); } noVol(f) { this.warn(`${f} needs volume, and this price history does not use it, so it reads as empty here`); }
  tick() { if ((++this.loops & 4095) === 0 && Date.now() - this.t0 > (this.opt.limit || 40000)) throw new PineError('The script is taking too long. Shorten its loops or the test period'); }
  confirmed(i) { return Array.isArray(this.opt.confirmed) ? this.opt.confirmed[i] === true : i < this.d.t.length - 1; }
  higher(tf) {
    if (this.hi[tf]) return this.hi[tf];
    const h = aggregate(this.d, tf), complete = [];
    for (let j = 0; j < h.last.length; j++) {
      const i = h.last[j], first = j ? h.last[j - 1] + 1 : 0;
      complete[j] = bucket(this.d.t[i] + this.tf * 60, tf) !== bucket(this.d.t[i], tf);
      if (tf < 240) complete[j] = complete[j] && bucket(this.d.t[first] - this.tf * 60, tf) !== bucket(this.d.t[first], tf);
      for (let k = first; complete[j] && k <= i; k++) complete[j] = this.confirmed(k) && (tf >= 240 || k === first || this.d.t[k] - this.d.t[k-1] === this.tf * 60);
    }
    const s = new Ctx(this.prog, h, tf, { ...this.opt, confirmed: complete }, true);
    s.t0 = this.t0; s.exec();
    if (s.unsafeSecurity) throw new PineError('Nested request.security calls are not supported here; the script was not run');
    const map = [], done = []; let j = 0, latest = -1;
    for (let i = 0; i < this.d.t.length; i++) {
      while (h.last[j] < i) j++;
      map[i] = j;
      if (h.last[j] === i && complete[j]) latest = j;
      done[i] = latest;
    }
    for (const w of s.warns) this.warns.add(w);
    return this.hi[tf] = { cap: s.cap, map, done, complete };
  }
  exec() { const n = this.d.t.length, st = () => !this.sub && this.out.meta && this.out.meta.kind === 'strategy'; for (let i = 0; i < n; i++) { this.i = i; this.depth = 0; if (st()) this.bk.bar(this.d, i); this.sub ? this.prog.soft(this, this.G) : this.prog.run(this, this.G); if (st()) this.bk.after(this.d, i); this.G.commit(i); if ((i & 511) === 0 && Date.now() - this.t0 > (this.opt.limit || 40000)) throw new PineError('The script is taking too long on this much history. Shorten the test period'); } return this; }
}
function stats(trades, eq, cap, times) {
  const w = trades.filter(t => t.pnl > 0), l = trades.filter(t => t.pnl <= 0), sum = a => a.reduce((s, t) => s + t.pnl, 0), gp = sum(w), gl = -sum(l), rs = trades.map(t => t.r).filter(x => !isNa(x)); let run = 0, worst = 0, pk = cap, dd = 0, dp = 0; for (const t of trades) { run = t.pnl <= 0 ? run + 1 : 0; worst = Math.max(worst, run); } for (const e of eq) { if (e > pk) pk = e; dd = Math.max(dd, pk - e); dp = Math.max(dp, (pk - e) / pk); }
  const end = eq.length ? eq[eq.length - 1] : cap, days = {}; eq.forEach((e, i) => { days[sessDay(times[i])] = e; }); const v = Object.values(days), rt = v.map((x, i) => x / (i ? v[i - 1] : cap) - 1), m = rt.reduce((a, b) => a + b, 0) / (rt.length || 1), sd = Math.sqrt(rt.reduce((a, b) => a + (b - m) ** 2, 0) / (rt.length || 1)); const yrs = times.length ? Math.max((times[times.length - 1] - times[0]) / (365.25 * DAY), 0.01) : 1;
  return { trades: trades.length, wins: w.length, winRate: trades.length ? w.length / trades.length * 100 : 0, net: end - cap, netPct: (end / cap - 1) * 100, grossProfit: gp, grossLoss: gl, pf: gl ? gp / gl : gp ? 99 : 0, avgR: rs.length ? rs.reduce((a, b) => a + b, 0) / rs.length : null, totalR: rs.reduce((a, b) => a + b, 0), avgWin: w.length ? gp / w.length : 0, avgLoss: l.length ? gl / l.length : 0, maxDD: dd, maxDDPct: dp * 100, losingRun: worst, sharpe: sd ? m / sd * Math.sqrt(252) : 0, perWeek: trades.length / (yrs * 52.18), long: trades.filter(t => t.dir > 0).length, short: trades.filter(t => t.dir < 0).length, end };
}
function run(src, data, tf, opt = {}) { // data columns t,o,h,l,c at the chart timeframe
  const c = new Ctx(compile(src), data, tf, opt).exec(), o = c.out; if (!o.meta) throw new PineError('The script needs an indicator() or strategy() line at the top', 1);
  const live = o.objs.filter(x => !x.dead), keep = {}; const objs = live.reverse().filter(x => (keep[x.kind] = (keep[x.kind] || 0) + 1) <= 120).reverse();
  if (o.marks.length > 6000) o.marks = o.marks.slice(-6000);
  for (const pl of o.plots) for (let i = 0; i < data.t.length; i++) if (pl.data[i] === undefined) pl.data[i] = NaN;
  const r = { ...o, objs, tf, warns: [...c.warns], n: data.t.length, confirmed: data.t.map((_, i) => c.confirmed(i)) };
  if (o.meta.kind === 'strategy') { const b = c.bk; r.bt = { cap: b.cap, trades: b.trades, eq: b.eq, open: b.lots.map(l => ({ id: l.id, dir: l.dir, entry: l.entry, i: l.i, stop: l.stop0 })), noStop: b.noStop, bust: b.bust, stats: stats(b.trades, b.eq, b.cap, data.t) }; if (b.noStop) r.warns.push(`${b.noStop} trade${b.noStop > 1 ? 's' : ''} had no stop loss, so the size was the full account with no risk limit`); }
  return r;
}
/* ───────── 8. Studies on results ───────── */
function rng(seed) { let s = seed >>> 0; return () => { s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
const pct = (a, p) => a[Math.min(a.length - 1, Math.max(0, Math.round(p * (a.length - 1))))];
function monte(trades, cap, runs = 2000) { // reshuffled with replacement: what other orders of the same trades could have looked like
  const f = trades.map(t => t.pnl / (t.bal - t.pnl)); if (f.length < 10) return null; const R = rng(11), ends = [], dds = [], bands = []; const steps = Math.min(60, f.length), grid = Array.from({ length: steps + 1 }, () => []); let loss = 0;
  for (let k = 0; k < runs; k++) { let e = 1, p = 1, d = 0; grid[0].push(1); let g = 1; for (let i = 1; i <= f.length; i++) { e *= 1 + f[Math.floor(R() * f.length)]; if (e > p) p = e; d = Math.max(d, 1 - e / p); while (g <= steps && i >= g * f.length / steps) { grid[g].push(e); g++; } } ends.push(e); dds.push(d); if (e < 1) loss++; }
  for (const g of grid) { g.sort((a, b) => a - b); bands.push([pct(g, .05) * cap, pct(g, .25) * cap, pct(g, .5) * cap, pct(g, .75) * cap, pct(g, .95) * cap]); } ends.sort((a, b) => a - b); dds.sort((a, b) => a - b);
  return { runs, bands, lossChance: loss / runs * 100, end5: (pct(ends, .05) - 1) * 100, end50: (pct(ends, .5) - 1) * 100, end95: (pct(ends, .95) - 1) * 100, dd50: pct(dds, .5) * 100, dd95: pct(dds, .95) * 100 };
}
function prop(trades, times, rule) { // starts a new challenge on every trading day in the test
  const f = trades.map(t => ({ g: t.pnl / (t.bal - t.pnl), d: sessDay(times[t.xi]) })); if (f.length < 10) return null; const d0 = sessDay(times[0]), d1 = sessDay(times[times.length - 1]); let pass = 0, daily = 0, total = 0, slow = 0, n = 0; const took = [];
  for (let s = d0; s <= d1 - 5; s++) { if ([5, 6].includes((s + 4) % 7)) continue; let e = 1, day = null, ds = 1, res = null, act = new Set(); for (const t of f) { if (t.d < s) continue; if (rule.days && t.d > s + rule.days) { res = 'slow'; break; } if (t.d !== day) { day = t.d; ds = e; } act.add(t.d); e += t.g; if (e <= 1 - rule.max / 100) { res = 'total'; break; } if (e <= ds - rule.daily / 100) { res = 'daily'; break; } if (e >= 1 + rule.target / 100 && act.size >= (rule.min || 0)) { res = 'pass'; took.push(t.d - s); break; } } if (!res) { if (!rule.days || d1 < s + rule.days) continue; res = 'slow'; } n++; if (res === 'pass') pass++; else if (res === 'daily') daily++; else if (res === 'total') total++; else slow++; }
  took.sort((a, b) => a - b); return { n, pass, daily, total, slow, rate: n ? pass / n * 100 : 0, days: took.length ? pct(took, .5) : null };
}
function wilson(k, n) { if (!n) return [0, 0]; const z = 1.96, p = k / n, d = 1 + z * z / n, m = p + z * z / (2 * n), s = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)); return [(m - s) / d * 100, (m + s) / d * 100]; }
const HQ = { run, compile, aggregate, stats, monte, prop, wilson, tfMin, bucket, sessDay, tzOff, PineError, isNa };
if (typeof module !== 'undefined' && module.exports) module.exports = HQ; else root.HQ = HQ;
})(typeof self !== 'undefined' ? self : globalThis);
