/* Every script in HazView's menu must load and run in HazView's own engine, and SDP Plus must show only its key levels and zones.
   Candles are generated (gold-like random walk), so this needs no data and no sign-in. Run from the repo root: node tests/hazview_library_scripts.js */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const HQ = require('../quant/engine.js');

function candles(tfMin, n = 5000, seed = 777) {
  let s = seed; const rnd = () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
  const d = { t: [], o: [], h: [], l: [], c: [], v: [] }; let p = 3500, t = 1766514600;
  for (let i = 0; i < n; i++) {
    const o = p, c = o + Math.sin(i / 300) * .35 + (rnd() - .5) * 4, h = Math.max(o, c) + rnd() * 1.8, l = Math.min(o, c) - rnd() * 1.8;
    d.t.push(t); d.o.push(o); d.h.push(h); d.l.push(l); d.c.push(c); d.v.push(1000 + rnd() * 500); p = c; t += tfMin * 60;
  }
  return d;
}
const files = [...new Set([...fs.readFileSync('quant/indicators.js', 'utf8').matchAll(/file: '(lib\/[^']+)'/g), ...fs.readFileSync('quant/library.js', 'utf8').matchAll(/file: '(lib\/[^']+)'/g)].map(m => m[1]))];
assert.ok(files.length >= 12, 'expected the Hazway scripts in the menu, found ' + files.length);
const bad = [];
for (const f of files) {
  const src = fs.readFileSync('quant/' + f, 'utf8');
  for (const tf of [1, 5, 15, 60, 240, 1440]) {                                  // every script works on every timeframe
    let out;
    try { out = HQ.run(src, candles(tf), tf, { sym: 'XAUUSD' }); }
    catch (e) { bad.push(f + ' on ' + tf + 'm: ' + e.message); continue; }
    assert.ok(out.meta && ['indicator', 'strategy'].includes(out.meta.kind), f + ' has no indicator() or strategy()');
  }
}

assert.equal(bad.join('\n'), '', 'scripts that fail on some timeframes');

// SDP Plus: key-only by default, everything with the switch off
{
  const src = fs.readFileSync('quant/lib/sdp-levels.txt', 'utf8'), d = candles(15, 6000);
  const count = r => ({
    zones: r.objs.filter(o => o.kind === 'box' && typeof o.bgcolor === 'string').length,
    allZones: r.objs.filter(o => o.kind === 'box').length,
    levels: r.objs.filter(o => o.kind === 'line' && o.extend).length,
  });
  const key = count(HQ.run(src, d, 15, { sym: 'XAUUSD' }));
  const all = count(HQ.run(src.replace('input.bool(true, "Show only the key levels and zones near price (off = show everything)"', 'input.bool(false, "all"'), d, 15, { sym: 'XAUUSD' }));
  assert.ok(key.zones <= 4, 'key zones: at most 2 each side, got ' + key.zones);
  assert.ok(key.levels <= 3 + 3 + 3 + 1, 'key levels: at most 3 each side plus the purple volume lines, got ' + key.levels);
  assert.equal(all.zones, all.allZones, 'with the switch off every zone is visible');
  assert.ok(all.levels > key.levels && all.allZones > key.zones, 'the switch must show more than key-only does');
}
console.log('HazView library scripts and SDP Plus key-only mode: PASS (' + files.length + ' scripts)');
