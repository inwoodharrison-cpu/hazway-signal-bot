/* Finds real structure in the candles: order blocks, fair value gaps, supply and demand, support and
   resistance, liquidity, session levels. Every rule is written out here, so a mark always means something.
   Pure functions of the candles: no drawing, no page. */
'use strict';
const Marks = (() => {
  const LOOK = 900;      // candles searched, newest first

  function atrSeries(d, n = 14) {
    const out = new Array(d.t.length); let a = d.h[0] - d.l[0];
    for (let i = 0; i < d.t.length; i++) { const tr = i ? Math.max(d.h[i] - d.l[i], Math.abs(d.h[i] - d.c[i - 1]), Math.abs(d.l[i] - d.c[i - 1])) : a; a = i < n ? (a * i + tr) / (i + 1) : (a * (n - 1) + tr) / n; out[i] = a; }
    return out;
  }
  const from = (d, end) => Math.max(20, end - LOOK);
  const confirmedEnd=d=>Array.isArray(d.complete)?d.complete.lastIndexOf(true):d.t.length-2;

  /* What has happened to a zone since it formed. side 1 = below price (buyers), -1 = above (sellers). */
  function since(d, i, end, side, lo, hi) {
    let touches = 0, inside = false;
    for (let k = i; k <= end; k++) {
      if (side > 0 ? d.c[k] < lo : d.c[k] > hi) return null;                 // closed through it: finished
      const now = side > 0 ? d.l[k] <= hi : d.h[k] >= lo;
      if (now && !inside) touches++; inside = now;
    }
    return touches;
  }

  /* Fair value gap: three candles where the first and third do not overlap. Only the unfilled part is kept. */
  function fvg(d, end, atr) {
    const out = [];
    for (let i = from(d, end) + 2; i <= end; i++) for (const side of [1, -1]) {
      let lo = side > 0 ? d.h[i - 2] : d.h[i], hi = side > 0 ? d.l[i] : d.l[i - 2];
      if (hi - lo < .25 * atr[i]) continue;
      for (let k = i + 1; k <= end; k++) { if (side > 0) hi = Math.min(hi, d.l[k]); else lo = Math.max(lo, d.h[k]); if (hi <= lo) break; }
      if (hi - lo < .1 * atr[end]) continue;
      out.push({ kind: 'fvg', side, lo, hi, i: i - 2, born: i, touches: 0, power: Math.abs(d.c[i - 1] - d.o[i - 1]) / atr[i] });
    }
    return out;
  }

  /* Order block: the last opposite candle before a strong move that breaks the previous swing. */
  function ob(d, end, atr) {
    const out = [], used = new Set();
    for (let j = from(d, end) + 10; j < end; j++) for (const side of [1, -1]) {
      if (side > 0 ? d.c[j] >= d.o[j] : d.c[j] <= d.o[j]) continue;
      if (j + 1 <= end && (side > 0 ? d.c[j + 1] < d.o[j + 1] : d.c[j + 1] > d.o[j + 1])) continue;   // not the last opposite candle
      let prior = side > 0 ? -Infinity : Infinity;
      for (let k = j - 10; k <= j; k++) prior = side > 0 ? Math.max(prior, d.h[k]) : Math.min(prior, d.l[k]);
      let broke = 0, reach = 0;
      for (let k = j + 1; k <= Math.min(end, j + 4); k++) { if (side > 0 ? d.c[k] > prior : d.c[k] < prior) broke = broke || k; reach = Math.max(reach, side > 0 ? d.h[k] - d.h[j] : d.l[j] - d.l[k]); }
      if (!broke || reach < 1.5 * atr[j] || used.has(side + ':' + broke)) continue;
      const touches = since(d, broke + 1, end, side, d.l[j], d.h[j]);
      if (touches == null) continue;
      used.add(side + ':' + broke); out.push({ kind: 'ob', side, lo: d.l[j], hi: d.h[j], i: j, born: broke, touches, power: reach / atr[j] });
    }
    return out;
  }

  /* Supply and demand: one to four small candles (the base), then price leaves hard. */
  function supplyDemand(d, end, atr) {
    const out = []; let skip = -1;
    for (let i = from(d, end) + 5; i < end; i++) {
      if (i <= skip) continue;
      const small = k => Math.abs(d.c[k] - d.o[k]) <= .55 * (d.h[k] - d.l[k]) && d.h[k] - d.l[k] <= 1.2 * atr[k];
      if (!small(i)) continue;
      let j = i; while (j < end-1 && j - i < 3 && small(j + 1)) j++;
      let lo = Infinity, hi = -Infinity; for (let k = i; k <= j; k++) { lo = Math.min(lo, d.l[k]); hi = Math.max(hi, d.h[k]); }
      if (hi - lo > 1.8 * atr[j]) continue;
      for (const side of [1, -1]) {
        let left = 0, reach = 0;
        for (let k = j + 1; k <= Math.min(end, j + 3); k++) { if (side > 0 ? d.c[k] > hi : d.c[k] < lo) left = left || k; reach = Math.max(reach, side > 0 ? d.h[k] - hi : lo - d.l[k]); }
        if (!left || reach < 2 * atr[j]) continue;
        const touches = since(d, left + 1, end, side, lo, hi);
        if (touches == null) continue;
        out.push({ kind: side > 0 ? 'demand' : 'supply', side, lo, hi, i, born: left, touches, power: reach / atr[j] }); skip = j;
      }
    }
    return out;
  }

  function swings(d, end, width = 5) {
    const out = [];
    for (let i = from(d, end) + width; i <= end - width; i++) {
      let top = true, bot = true;
      for (let k = i - width; k <= i + width; k++) { if (k === i) continue; if (d.h[k] >= d.h[i]) top = false; if (d.l[k] <= d.l[i]) bot = false; }
      if (top) out.push({ i, p: d.h[i], top: true }); if (bot) out.push({ i, p: d.l[i], top: false });
    }
    return out;
  }

  /* Support and resistance: swing points that keep turning price at about the same place (two or more). */
  function sr(d, end, atr) {
    const S = swings(d, end).sort((a, b) => a.p - b.p), out = [], tol = .6 * atr[end], price = d.c[end];
    for (let i = 0; i < S.length;) {
      let j = i; while (j + 1 < S.length && S[j + 1].p - S[i].p <= tol) j++;
      const g = S.slice(i, j + 1); i = j + 1;
      if (g.length < 2) continue;
      const lo = g[0].p, hi = g[g.length - 1].p, mid = (lo + hi) / 2, side = mid < price ? 1 : -1;
      const born0 = Math.max(...g.map(x => x.i)), half = Math.max((hi - lo) / 2, .1 * atr[end]);
      let broken = false; for (let k = born0 + 1; k <= end; k++) if (side > 0 ? d.c[k] < mid - half : d.c[k] > mid + half) { broken = true; break; }
      if (broken) continue;                                                    // closed through since its last touch
      out.push({ kind: 'sr', side, lo: mid - Math.max((hi - lo) / 2, .1 * atr[end]), hi: mid + Math.max((hi - lo) / 2, .1 * atr[end]), level: +mid, i: Math.min(...g.map(x => x.i)), born: Math.max(...g.map(x => x.i)), touches: g.length, power: g.length });
    }
    return out;
  }

  /* Liquidity: two or more highs (or lows) at almost exactly the same price that have not been taken yet. */
  function liquidity(d, end, atr) {
    const S = swings(d, end, 3), out = [], tol = .12 * atr[end];
    for (const top of [true, false]) {
      const L = S.filter(x => x.top === top);
      for (let a = L.length - 1; a > 0; a--) for (let b = a - 1; b >= 0; b--) {
        if (Math.abs(L[a].p - L[b].p) > tol) continue;
        const level = top ? Math.max(L[a].p, L[b].p) : Math.min(L[a].p, L[b].p);
        let taken = false; for (let k = L[b].i + 1; k <= end; k++) if (top ? d.h[k] > level : d.l[k] < level) { taken = true; break; }
        if (!taken && !out.some(z => z.side === (top ? -1 : 1) && Math.abs(z.level - level) <= 3 * tol)) out.push({ kind: 'liq', side: top ? -1 : 1, lo: level, hi: level, level, i: L[b].i, born: L[a].i, touches: 2, power: 2 });
        break;
      }
    }
    return out;
  }

  const hourFormat=new Intl.DateTimeFormat('en-GB',{hour:'2-digit',hourCycle:'h23',timeZone:'Europe/London'});
  const ukHour = t => +hourFormat.format(t * 1000);
  const dayKey = t => Math.floor((t + 2 * 3600) / 86400);                              // the trading day turns over at 22:00 UTC
  const weekKey = t => Math.floor((dayKey(t) + 3) / 7);

  /* Yesterday's, last week's and the Asian session's high and low. Needs candles of an hour or less for Asia. */
  function sessions(d, end) {
    const out = [], level = (name, p, i) => out.push({ kind: 'level', name, side: p < d.c[end] ? 1 : -1, lo: p, hi: p, level: p, i, born: i, touches: 1, power: 3 });
    const prior = (key, label) => {
      const now = key(d.t[end]); let i = end; while (i >= 0 && key(d.t[i]) === now) i--;
      if (i < 0) return; const last = key(d.t[i]); let hi = -Infinity, lo = Infinity, hiI = i, loI = i;
      while (i >= 0 && key(d.t[i]) === last) { if (d.h[i] > hi) { hi = d.h[i]; hiI = i; } if (d.l[i] < lo) { lo = d.l[i]; loI = i; } i--; }
      if (i < 0) return; level(`${label} high`, hi, hiI); level(`${label} low`, lo, loI);
    };
    prior(dayKey, 'Previous day'); prior(weekKey, 'Previous week');
    if (end > 1 && d.t[end] - d.t[end - 1] <= 3600) {
      const today = dayKey(d.t[end]); let hi = -Infinity, lo = Infinity, hiI = -1, loI = -1;
      for (let i = end; i >= 0 && dayKey(d.t[i]) === today; i--) { const h = ukHour(d.t[i]); if (h >= 0 && h < 7) { if (d.h[i] > hi) { hi = d.h[i]; hiI = i; } if (d.l[i] < lo) { lo = d.l[i]; loI = i; } } }
      if (hiI >= 0) { level('Asia high', hi, hiI); level('Asia low', lo, loI); }
    }
    return out;
  }

  /* Trend lines: join the last two rising swing lows, or falling swing highs, if no candle has closed through. */
  function trendlines(d, end, atr) {
    const S = swings(d, end, 6), out = [];
    for (const top of [false, true]) {
      const L = S.filter(x => x.top === top);
      search: for (let b = L.length - 1; b > 0; b--) for (let a = b - 1; a >= Math.max(0, b - 6); a--) {
        const A = L[a], B = L[b], slope = (B.p - A.p) / (B.i - A.i);
        if (top ? slope >= 0 : slope <= 0) continue;
        let ok = true; for (let k = A.i + 1; k <= end; k++) { const y = A.p + slope * (k - A.i); if (top ? d.c[k] > y + .15 * atr[k] : d.c[k] < y - .15 * atr[k]) { ok = false; break; } }
        if (ok) { out.push({ kind: 'trend', side: top ? -1 : 1, a: A, b: B, slope }); break search; }
      }
    }
    return out;
  }

  // ICT/SMC vocabulary: all events become known only after a confirmed
  // swing and a closed break or rejection candle. Drawings are annotations.
  function structure(d,end,width=5){
    const sw=swings(d,end,width),out=[];let high=null,low=null,side=0,j=0;
    for(let i=from(d,end);i<=end;i++){
      while(j<sw.length&&sw[j].i+width<=i){const p=sw[j++];if(p.top)high=p;else low=p;}
      for(const [p,dir] of [[high,1],[low,-1]])if(p&&(dir>0?d.c[i]>p.p:d.c[i]<p.p)){
        out.push({kind:side&&side!==dir?'choch':'bos',side:dir,p:p.p,i:p.i,born:i});
        side=dir;if(dir>0)high=null;else low=null;
      }
    }
    return out;
  }
  function sweeps(d,end,width=3){
    const out=[];
    for(const p of swings(d,end,width)){
      for(let i=p.i+width+1;i<=end;i++){
        const crossed=p.top?d.h[i]>p.p:d.l[i]<p.p;if(!crossed)continue;
        if(p.top?d.c[i]<p.p:d.c[i]>p.p)out.push({kind:'sweep',side:p.top?-1:1,p:p.p,i:p.i,born:i,w:p.top?d.h[i]:d.l[i]});
        break; // first take of that level only
      }
    }
    return out.sort((a,b)=>b.born-a.born);
  }
  function inverseFvg(d,end,atr){
    const out=[];
    for(let i=from(d,end)+2;i<end;i++)for(const original of [1,-1]){
      const lo=original>0?d.h[i-2]:d.h[i],hi=original>0?d.l[i]:d.l[i-2];
      if(hi-lo<.25*atr[i])continue;
      let flipped=-1;for(let k=i+1;k<=end;k++)if(original>0?d.c[k]<lo:d.c[k]>hi){flipped=k;break}
      if(flipped<0)continue;
      const side=-original,touches=since(d,flipped+1,end,side,lo,hi);if(touches==null)continue;
      out.push({kind:'ifvg',side,lo,hi,i:i-2,born:flipped,touches,power:Math.abs(d.c[flipped]-d.o[flipped])/Math.max(1e-9,atr[flipped])});
    }
    return out;
  }
  /* The biggest recent swing, for a Fibonacci. */
  function swingLeg(d, end) {
    let hi = end, lo = end;
    for (let i = Math.max(0, end - 150); i <= end; i++) { if (d.h[i] > d.h[hi]) hi = i; if (d.l[i] < d.l[lo]) lo = i; }
    return hi > lo ? { a: { i: lo, p: d.l[lo] }, b: { i: hi, p: d.h[hi] } } : { a: { i: hi, p: d.h[hi] }, b: { i: lo, p: d.l[lo] } };
  }

  const FIND = { fvg, ifvg:inverseFvg, ob, sd: supplyDemand, sr, liq: liquidity };
  const overlap = (a, b, pad) => a.lo <= b.hi + pad && b.lo <= a.hi + pad;

  /* Score each zone: how hard price left, whether it is untouched, what else agrees there, how near it is. */
  function rank(zones, others, price, atr) {
    for (const z of zones) {
      const agree = [...new Set(others.filter(o => o !== z && o.kind !== z.kind && overlap(z, o, .2 * atr) && (o.side === z.side || o.kind === 'level')).map(o => o.kind))];
      const dist = Math.max(0, z.side > 0 ? price - z.hi : z.lo - price) / atr;
      z.agree = agree;
      z.score = Math.min(z.power, 6) + (z.kind === 'sr' ? Math.min(z.touches, 5) : z.touches === 0 ? 3 : z.touches === 1 ? 1 : 0) + 2 * agree.length - dist / 6;
    }
    return zones.sort((a, b) => b.score - a.score);
  }

  /* kinds: any of fvg, ob, sd, sr, liq. Returns the best `each` above and below price, never two on top of each other. */
  function best(d, kinds, each = 3, end = confirmedEnd(d)) {
    if(end<30)return [];
    const atr = atrSeries(d), price = d.c[d.t.length - 1], all = {};
    for (const k of Object.keys(FIND)) all[k] = k==="ifvg"&&!kinds.includes(k)?[]:FIND[k](d, end, atr);
    const others = [...Object.values(all).flat(), ...sessions(d, end)];
    const pool = kinds.flatMap(k => all[k]).filter(z => z.side > 0 ? z.lo < price : z.hi > price);
    const out = [];
    for (const side of [-1, 1]) {
      let n = 0;
      for (const z of rank(pool.filter(z => z.side === side), others, price, atr[end])) {
        if (n >= each) break;
        if (z.hi - z.lo > 4 * atr[end] || out.some(o => overlap(o, z, .15 * atr[end]))) continue;
        out.push(z); n++;
      }
    }
    return out.sort((a, b) => b.lo - a.lo);
  }

  /* A level is finished once a candle has closed through it. */
  const closedThrough = (d, from, end, side, lo, hi) => { for (let k = from; k <= end; k++) if (side > 0 ? d.c[k] < lo : d.c[k] > hi) return true; return false; };

  /* One figure out of five: how hard price left, untouched or not, what else agrees, how many timeframes. */
  function strength(z) {
    const base = z.kind === 'sr' ? Math.min(z.touches - 1, 3) : Math.min(z.power, 6) / 2.5 + (z.touches === 0 ? 1 : 0);
    return Math.max(1, Math.min(5, Math.round(.6 + base + .6 * (z.agree?.length || 0) + .9 * ((z.tfs?.length || 1) - 1))));
  }

  /* Zones found on several timeframes, joined up: the biggest timeframe keeps the zone and records who agrees. */
  function correlate(sets, price, each, pad) {
    const all = sets.flatMap(s => s.zones.map(z => ({ ...z, tf: s.tf }))).sort((a, b) => b.tf - a.tf || b.score - a.score), kept = [];
    for (const z of all) {
      const same = kept.find(k => k.side === z.side && overlap(k, z, pad));
      if (same) { if (!same.tfs.includes(z.tf)) same.tfs.push(z.tf); if (z.kind !== same.kind && !same.agree.includes(z.kind)) same.agree.push(z.kind); }
      else kept.push({ ...z, tfs: [z.tf], agree: [...(z.agree || [])] });
    }
    for (const z of kept) z.strength = strength(z);
    const gap = z => Math.max(0, z.side > 0 ? price - z.hi : z.lo - price);
    return [-1, 1].flatMap(side => kept.filter(z => z.side === side).sort((a, b) => b.strength - a.strength || gap(a) - gap(b)).slice(0, each)).sort((a, b) => b.lo - a.lo);
  }

  return { confirmedEnd, closedThrough, strength, correlate, atrSeries, fvg, ob, inverseFvg, structure, sweeps, swings, supplyDemand, sr, liquidity, sessions, trendlines, swingLeg, best };
})();
if (typeof module === 'object') module.exports = Marks;
