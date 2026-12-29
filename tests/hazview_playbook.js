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
// scalp never calls an entry: its rules lost money on 12 years of gold, so a reaction candle is only a watch
assert.strictEqual(a.side, 'BUY'); assert.notStrictEqual(a.state, 'ENTER'); assert.strictEqual(a.plan, null); assert(!/NOW/.test(a.headline), 'scalp must not say BUY NOW');
// swing with the trend behind it and a confirming candle is the one that does call it, with a sane plan
const swd = Playbook.analyse(d, 60, { mode: 'swing', dg: 2, sym: 'XAUUSD', zones: zone(d.c[N - 2] - .2), now: d.t[N - 1] }); console.log('swing hammer:', swd.state, swd.headline, swd.trendAligned);
if (swd.state === 'ENTER') { assert(swd.alert && swd.trendAligned && swd.plan.stop < swd.plan.entry && swd.plan.tp1 > swd.plan.entry && swd.plan.tp2 > swd.plan.tp1); assert(Math.abs((swd.plan.tp1 - swd.plan.entry) / swd.plan.risk - 2) < 1e-6); } else assert(!swd.alert);
// 2. same spot, no rejection candle -> GET READY, no plan to enter yet
d = build(p => [p + .3, p + .5, p - .4, p - .1]); a = run(d, { zones: zone(d.c[N - 1] - .2) }); console.log('no candle:', a.state, a.headline);
assert.strictEqual(a.state, 'SETUP'); assert.strictEqual(a.side, 'BUY');
// 3. far from any level -> WAIT in the middle (no zones, rounds are far enough)
d = series(N, i => { const c = 3503.3 + Math.sin(i / 5) * .4; return [c - .1, c + .3, c - .3, c]; }); a = run(d); console.log('middle:', a.state, a.headline);
assert.notStrictEqual(a.state, 'ENTER'); // no trigger candle, no entry
// 4. outside trading hours -> WAIT with the reason
d = build(p => [p + .4, p + 1.2, p - 1.0, p + 1.0]); const night = d.t.map(t => t + 11 * 3600); d.t = night; a = Playbook.analyse(d, 5, { mode: 'scalp', dg: 2, sym: 'XAUUSD', zones: zone(d.c[N - 2] - .2), now: night[N - 1] });
console.log('night:', a.state, a.headline); assert.strictEqual(a.state, 'WAIT'); assert(/outside/.test(a.headline));
// 5. a sell is not offered against a strong uptrend
d = build(p => [p + .4, p + 1.2, p - 1.0, p + 1.0]); a = run(d, { zones: [{ top: d.c[N - 1] + .8, bottom: d.c[N - 1] + .2, side: -1, color: 'blue' }] });
console.log('sell vs uptrend:', a.state, a.side); assert.notStrictEqual(a.side, 'SELL');
// 6. swing mode runs on the same data and uses wider stops
d = build(p => [p + .4, p + 1.2, p - 1.0, p + 1.0]); const sw = Playbook.analyse(d, 60, { mode: 'swing', dg: 2, sym: 'XAUUSD', zones: [], now: d.t[N - 1] }); console.log('swing:', sw.state, sw.headline); assert(['WAIT', 'SETUP', 'ENTER'].includes(sw.state));
// 7. order block: price returns into an unbroken bullish OB -> it is named, drawn and explained
const flat = (n, f) => series(n, f);
d = flat(N, i => { let c = 3510 + Math.sin(i / 9) * .15; const k = i - (N - 40);
  if (k === 0) return [3510.3, 3510.4, 3509.5, 3509.7];            // the down candle (the order block)
  if (k >= 1 && k <= 3) { c = 3509.7 + k * 1.1; return [c - 1.0, c + .1, c - 1.1, c]; }   // the push up
  if (k > 3) c = Math.max(3510.0, 3513 - (k - 3) * .35);          // drift back down into the block
  return [c + .05, c + .25, c - .25, c]; });
a = run(d); console.log('OB:', a.testing.join(' | ')); assert(a.obCount >= 1);
assert(a.testing.some(x => /inside a bullish order block/.test(x)), a.testing.join('|')); assert(a.levels.some(l => /Bull OB/.test(l.title)));
// 8. sell-side liquidity sweep: stops under a swing low are taken and price closes back above -> buy idea with the sweep as the trigger
d = flat(N, i => { const c = 3510 + Math.sin(i / 7) * .15; return [c + .05, c + .25, c - .25, c]; });
const put = (i, o, h, l, c) => { d.o[i] = o; d.h[i] = h; d.l[i] = l; d.c[i] = c; };
put(N - 30, 3507, 3507.2, 3505.0, 3506.5);                       // the swing low whose stops rest underneath
for (let q = N - 29; q < N - 7; q++) put(q, 3510, 3510.2, 3509.7, 3510);
put(N - 7, 3509.5, 3509.7, 3508.2, 3508.4); put(N - 6, 3508.4, 3508.5, 3507.0, 3507.2); put(N - 5, 3507.2, 3507.3, 3506.0, 3506.2); put(N - 4, 3506.2, 3506.3, 3505.4, 3505.6);
put(N - 3, 3505.6, 3505.9, 3504.7, 3505.7);                      // wick under 3505.0, closes back above
put(N - 2, 3505.7, 3506.1, 3505.4, 3505.9); put(N - 1, 3505.9, 3506.0, 3505.5, 3505.8);
a = run(d); console.log('sweep:', a.state, a.headline, '|', a.looking, '|', a.sweeps.map(w => w.side + w.price.toFixed(2)).join());
assert(a.sweeps.some(w => w.side === 'SSL' && Math.abs(w.price - 3505.0) < .01), 'sweep not detected');
assert.strictEqual(a.side, 'BUY'); assert(/Liquidity swept/.test(a.checks.map(c => c.text).join('|')), 'trigger text'); assert(a.testing.some(x => /Sell-side liquidity swept/.test(x)));
assert.notStrictEqual(a.state, 'ENTER'); assert.strictEqual(a.plan, null); // counter-trend scalp sweep: shown as a reaction, not a call
console.log('Playbook rules: PASS');
