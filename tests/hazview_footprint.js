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
process.exit(fails ? 1 : 0);
