// Footprint maths on known trades: volume per price, delta, imbalances, stacked imbalances, gaps.
const F = require('../quant/footprint.js'), T = F._t; let fails = 0;
const ok = (c, m) => { console.log((c ? 'PASS ' : 'FAIL ') + m); if (!c) fails++; };
const st = T.newStore('XAUUSDT', .01);
// candle 1 minute at t=600s..660s: prices 100.00 .. 100.03
let id = 1; const tr = (sec, p, q, sell) => T.ingest(st, id++, sec * 1000 + 5, p, q, sell);
tr(600, 100.00, 5, true); tr(600, 100.00, 2, false); tr(601, 100.01, 20, false); tr(602, 100.01, 3, true); tr(603, 100.02, 25, false); tr(604, 100.03, 30, false); tr(605, 100.02, 1, true);
const L = T.levels(st, 600, 660, .01), A = T.analyse(L.rows, .01, L.k);
ok(A.list.length === 4, '4 price rows');
const by = p => A.list.find(l => Math.abs(l.price - p) < 1e-9);
ok(by(100.00).bid === 5 && by(100.00).ask === 2, 'sellers 5 / buyers 2 at 100.00');
ok(Math.abs(A.vol - 86) < 1e-9, 'total volume 86 (5+2+20+3+25+30+1)');
ok(Math.abs(A.delta - (2 + 20 + 25 + 30 - 5 - 3 - 1)) < 1e-9, 'delta = buys - sells = 68');
ok(by(100.01).buyImb && by(100.02).buyImb && by(100.03).buyImb, 'buy imbalance: 20 vs 5, 25 vs 3, 30 vs 1 on the row below (3x)');
ok(A.stacked.length === 1 && A.stacked[0].side === 1, 'three buy imbalances in a row make one stacked zone');
ok(A.pocPrice === 100.03, 'point of control is the busiest row');
// coarser rows merge the same trades with nothing lost
const L2 = T.levels(st, 600, 660, .02), A2 = T.analyse(L2.rows, .01, L2.k);
ok(Math.abs(A2.vol - A.vol) < 1e-9 && Math.abs(A2.delta - A.delta) < 1e-9, 'merging rows keeps total volume and delta exact');
// a candle outside the data, or across a dropped connection, is not drawn
st.gaps.push([1200, 1260]);
ok(T.gapped(st, 300, 360) && !T.gapped(st, 600, 660) && T.gapped(st, 1200, 1260) && T.gapped(st, 1230, 1290), 'before the data and across a gap are skipped');
ok(T.nice(2000, .01, 10) === .01 && T.nice(100, .01, 10) === .1 && T.nice(1, .01, 10) === 10, 'row size grows as the chart is zoomed out');
ok(T.fq(1234) === '1.2K' && T.fq(86) === '86' && T.fq(0) === '', 'numbers print compactly');
// absorption: heavy buying into resistance that price does not follow, then the sellers take over
{
  const n = 14, d = { t: [], o: [], h: [], l: [], c: [] };
  for (let i = 0; i < n; i++) { d.t.push(1000 + i * 60); d.o.push(2000); d.h.push(2001); d.l.push(1999); d.c.push(2000); }
  d.o[11] = 2000; d.h[11] = 2006; d.l[11] = 1999.5; d.c[11] = 2000.4;          // pushed up to 2006 and closed back near the open
  d.o[12] = 2000.4; d.h[12] = 2000.8; d.l[12] = 1996; d.c[12] = 1996.5;        // next candle: sellers take over
  const cache = [], vols = [];
  for (let i = 0; i < n; i++) { cache[i] = { vol: 100, delta: 5 }; vols.push([i, 100]); }
  cache[11] = { vol: 400, delta: 160 }; vols[11][1] = 400; cache[12] = { vol: 300, delta: -120 }; vols[12][1] = 300;
  const ch = { d, n, scannerZones: [{ top: 2008, bottom: 2005, side: -1 }] };
  const R = T.absorption(ch, cache, vols, 0, n - 1);
  const hit = R.out.find(e => e.i === 11);
  ok(hit && hit.side === -1 && hit.took === true && /supply zone/.test(hit.level), 'buyers absorbed at supply, then sellers take over');
  ch.scannerZones = [{ top: 2030, bottom: 2025, side: -1 }];
  ok(!T.absorption(ch, cache, vols, 0, n - 1).out.some(e => e.i === 11), 'the same candle away from any level is not marked');
  cache[11] = { vol: 400, delta: -160 }; ch.scannerZones = [{ top: 2008, bottom: 2005, side: -1 }];
  ok(!T.absorption(ch, cache, vols, 0, n - 1).out.some(e => e.i === 11 && e.side === -1), 'selling pressure into resistance is not buyers absorbed');
}
process.exit(fails ? 1 : 0);
