/* Every built-in indicator must run on every timeframe in HazView's engine. Run from the repo root: node tests/hazview_builtin_indicators.js */
const fs = require('node:fs'), HQ = require('../quant/engine.js');
global.window = global; global.localStorage = { getItem: () => null, setItem() {} };
const src = fs.readFileSync('quant/indicators.js', 'utf8') + '\nmodule.exports = INDICATORS;';
const m = { exports: {} }; new Function('module', src)(m);
function candles(tf, n = 3000) { let s = 5, r = () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296; const d = { t: [], o: [], h: [], l: [], c: [], v: [] }; let p = 3500, t = 1766514600; for (let i = 0; i < n; i++) { const o = p, c = o + (r() - .5) * 4, h = Math.max(o, c) + r() * 2, l = Math.min(o, c) - r() * 2; d.t.push(t); d.o.push(o); d.h.push(h); d.l.push(l); d.c.push(c); d.v.push(1000 + r() * 500); p = c; t += tf * 60; } return d; }
const bad = []; let n = 0;
for (const x of m.exports.filter(x => x.code)) for (const tf of [1, 5, 15, 60, 240, 1440]) { n++; try { const o = HQ.run(x.code, candles(tf), tf, { sym: 'XAUUSD' }); if (!o.meta) bad.push(x.name + ' ' + tf + 'm: no meta'); } catch (e) { bad.push(x.name + ' ' + tf + 'm: ' + e.message); } }
if (bad.length) { console.log(bad.join('\n')); process.exit(1); }
console.log('Built-in indicators PASS (' + n + ' runs)');
require('./hazview_price_efficiency.js');
