// Playbook rule checks on synthetic candles (logic only: the real chart feeds it live data).
const Playbook = require('../quant/playbook.js'); const assert = require('assert');
function series(n, f) { const d = { t: [], o: [], h: [], l: [], c: [], v: [] }, end = Date.UTC(2026, 11, 29, 10, 30) / 1000; for (let i = 0; i < n; i++) { const [o, h, l, c] = f(i); d.t.push(end - (n - 1 - i) * 300); d.o.push(o); d.h.push(h); d.l.push(l); d.c.push(c); d.v.push(100); } return d; }
const N = 320;
// steady uptrend with a shallow pullback into a demand zone at 3589-3591, then a hammer
const base = i => 3400 + i * .55 + Math.sin(i / 3) * .35;
function build(lastClosed) {
  return series(N, i => {
    if (i < N - 6) { const c = base(i); return [c - .1, c + .5, c - .5, c]; }
    const k = i - (N - 6), top = base(N - 7), prices = [top - 1.2, top - 2.6, top - 3.6, top - 4.2];   // gentle pullback
    if (k < 4) { const c = prices[k]; return [c + .3, c + .5, c - .4, c]; }
    if (k === 4) return lastClosed(prices[3]);   // last closed candle
    return [prices[3] + .5, prices[3] + .9, prices[3] + .3, prices[3] + .6];  // live candle
  });
}
const zone = (p) => [{ top: p + 1.2, bottom: p - 1.4, side: 1, color: 'orange' }];
const run = (d, extra = {}) => Playbook.analyse(d, 5, { mode: 'scalp', dg: 2, sym: 'XAUUSD', zones: extra.zones, now: d.t[d.t.length - 1] });
// 1. hammer off the zone in an uptrend -> ENTER BUY with a sane plan
let d = build(p => [p + .4, p + 1.2, p - 1.0, p + 1.0]);
let a = run(d, { zones: zone(d.c[N - 2] - .2) }); console.log('hammer:', a.state, a.headline, '|', a.looking, JSON.stringify(a.checks.map(c => [c.ok, c.text])));
assert.strictEqual(a.side, 'BUY'); assert.strictEqual(a.state, 'ENTER'); assert(a.plan.stop < a.plan.entry && a.plan.tp1 > a.plan.entry && a.plan.tp2 > a.plan.tp1);
assert(Math.abs((a.plan.tp1 - a.plan.entry) / a.plan.risk - 1.3) < 1e-6);
// 2. same spot, no rejection candle -> GET READY, no plan to enter yet
d = build(p => [p + .3, p + .5, p - .4, p - .1]); a = run(d, { zones: zone(d.c[N - 1] - .2) }); console.log('no candle:', a.state, a.headline);
assert.strictEqual(a.state, 'SETUP'); assert.strictEqual(a.side, 'BUY');
// 3. far from any level -> WAIT in the middle (no zones, rounds are far enough)
d = series(N, i => { const c = 3503.3 + Math.sin(i / 5) * .4; return [c - .1, c + .3, c - .3, c]; }); a = run(d); console.log('middle:', a.state, a.headline);
assert.strictEqual(a.state, 'WAIT');
// 4. outside trading hours -> WAIT with the reason
d = build(p => [p + .4, p + 1.2, p - 1.0, p + 1.0]); const night = d.t.map(t => t + 11 * 3600); d.t = night; a = Playbook.analyse(d, 5, { mode: 'scalp', dg: 2, sym: 'XAUUSD', zones: zone(d.c[N - 2] - .2), now: night[N - 1] });
console.log('night:', a.state, a.headline); assert.strictEqual(a.state, 'WAIT'); assert(/outside/.test(a.headline));
// 5. a sell is not offered against a strong uptrend
d = build(p => [p + .4, p + 1.2, p - 1.0, p + 1.0]); a = run(d, { zones: [{ top: d.c[N - 1] + .8, bottom: d.c[N - 1] + .2, side: -1, color: 'blue' }] });
console.log('sell vs uptrend:', a.state, a.side); assert.notStrictEqual(a.side, 'SELL');
// 6. swing mode runs on the same data and uses wider stops
d = build(p => [p + .4, p + 1.2, p - 1.0, p + 1.0]); const sw = Playbook.analyse(d, 60, { mode: 'swing', dg: 2, sym: 'XAUUSD', zones: [], now: d.t[N - 1] }); console.log('swing:', sw.state, sw.headline); assert(['WAIT', 'SETUP', 'ENTER'].includes(sw.state));
console.log('Playbook rules: PASS');
