/* Playbook: a visual scalp / swing assistant. In a mode it sets the chart up for that style (decluttered, trend lines, the levels that matter),
   says in words what it is looking for, whether to wait or look for a trade, and gives an entry, stop and targets when the rules line up.
   It is a rule checklist on the live chart data. It does not predict, it does not place orders, and it says plainly why it is waiting. */
const Playbook = (() => {
  const PROF = {
    scalp: { name: 'Scalp', ema: [20, 50], piv: 3, look: 150, near: .7, stop: .5, minStop: .8, maxStop: 2.2, tgt: 2.2, minRR: 1.3, sess: true },
    swing: { name: 'Swing', ema: [50, 200], piv: 5, look: 500, near: 1.0, stop: 1.0, minStop: 1.5, maxStop: 3, tgt: 2.5, minRR: 2, sess: false }
  };
  const ema = (a, n) => { const k = 2 / (n + 1), o = new Array(a.length); let e = a[0]; for (let i = 0; i < a.length; i++) { e = i ? a[i] * k + e * (1 - k) : a[0]; o[i] = e; } return o; };
  const atrSeries = (d, n = 14) => { const o = new Array(d.c.length).fill(NaN); let s = 0; for (let i = 1; i < d.c.length; i++) { const tr = Math.max(d.h[i] - d.l[i], Math.abs(d.h[i] - d.c[i - 1]), Math.abs(d.l[i] - d.c[i - 1])); s += tr; if (i > n) { s -= Math.max(d.h[i - n] - d.l[i - n], Math.abs(d.h[i - n] - d.c[i - n - 1]), Math.abs(d.l[i - n] - d.c[i - n - 1])); } if (i >= n) o[i] = s / n; } return o; };
  const med = a => { const b = a.filter(Number.isFinite).sort((x, y) => x - y); return b.length ? b[Math.floor(b.length / 2)] : NaN; };
  const fmt = (v, dg) => Number(v).toFixed(dg);
  const COL = { res: '#e2706a', sup: '#3db88e', mid: '#8a9bb0', vwap: '#a68cf0', zone: '#a68cf0', stop: '#e2706a', tp: '#3db88e', entry: '#e8edf2', liq: '#d6b35a' };

  function analyse(d, tf, o = {}) {
    const P = PROF[o.mode] || PROF.scalp, n = d?.c?.length || 0, dg = o.dg ?? 2;
    if (n < 60) return { state: 'WAIT', headline: 'WAIT: not enough candles loaded yet', looking: 'Scroll or change timeframe to load more history.', checks: [], levels: [], emas: [], plan: null };
    const atrs = atrSeries(d), atr = atrs[n - 1] || atrs.filter(Number.isFinite).pop(), p = d.c[n - 1], now = o.now ?? d.t[n - 1];
    const e1 = ema(d.c, P.ema[0]), e2 = ema(d.c, P.ema[1]), slope = (e1[n - 1] - e1[n - 6]) / atr;
    const bias = p > e1[n - 1] && e1[n - 1] > e2[n - 1] && slope > .1 ? 'up' : p < e1[n - 1] && e1[n - 1] < e2[n - 1] && slope < -.1 ? 'down' : 'flat';
    // levels
    const L = [], add = (price, label, kind, str, top = price, bottom = price) => { if (Number.isFinite(price)) L.push({ price, label, kind, str, top: Math.max(top, bottom), bottom: Math.min(top, bottom) }); };
    const day = t => Math.floor(t / 86400), week = t => Math.floor((t / 86400 + 3) / 7), key = o.mode === 'swing' ? week : day, cur = key(d.t[n - 1]);
    let pH = -Infinity, pL = Infinity, tH = -Infinity, tL = Infinity, prevKey = null, vs = 0, vw = 0;
    for (let i = n - 1; i >= Math.max(0, n - P.look * 3); i--) {
      const k = key(d.t[i]);
      if (k === cur) { tH = Math.max(tH, d.h[i]); tL = Math.min(tL, d.l[i]); if (d.v && o.mode !== 'swing') { const w = d.v[i] || 0; vs += w; vw += w * (d.h[i] + d.l[i] + d.c[i]) / 3; } }
      else { if (prevKey === null) prevKey = k; if (k === prevKey) { pH = Math.max(pH, d.h[i]); pL = Math.min(pL, d.l[i]); } else break; }
    }
    const per = o.mode === 'swing' ? 'week' : 'day';
    if (Number.isFinite(pH) && pH > -Infinity) { add(pH, 'Prior ' + per + ' high', 'ph', 4); add(pL, 'Prior ' + per + ' low', 'pl', 4); }
    if (Number.isFinite(tH) && tH > -Infinity) { add(tH, (o.mode === 'swing' ? 'Week' : 'Today') + ' high', 'th', 3); add(tL, (o.mode === 'swing' ? 'Week' : 'Today') + ' low', 'tl', 3); }
    if (vs > 0) add(vw / vs, 'VWAP', 'vwap', 3);
    const k = P.piv, from = Math.max(k, n - P.look), pivH = [], pivL = [];
    for (let i = n - 1 - k; i >= from; i--) {
      let hi = true, lo = true; for (let j = i - k; j <= i + k; j++) { if (d.h[j] > d.h[i]) hi = false; if (d.l[j] < d.l[i]) lo = false; }
      if (hi) { add(d.h[i], 'Swing high', 'sh', 2); pivH.push(i); } if (lo) { add(d.l[i], 'Swing low', 'sl', 2); pivL.push(i); }
    }
    // order blocks: the last opposite candle before a strong push (1.6 ATR in 3 candles) that price has not closed through since
    const hhmm = i => new Date(d.t[i] * 1000).toISOString().slice(11, 16), obs = [];
    for (let i = n - 5; i >= Math.max(1, n - P.look); i--) {
      const ai = atrs[i] || atr; let hiMax = -Infinity, loMin = Infinity; for (let j = i + 1; j <= i + 3; j++) { hiMax = Math.max(hiMax, d.h[j]); loMin = Math.min(loMin, d.l[j]); }
      const bull = d.c[i] < d.o[i] && hiMax - d.c[i] >= 1.6 * ai, bear = d.c[i] > d.o[i] && d.c[i] - loMin >= 1.6 * ai; if (!bull && !bear) continue;
      let mit = false; for (let j = i + 4; j < n; j++) if (bull ? d.c[j] < d.l[i] : d.c[j] > d.h[i]) { mit = true; break; }
      if (!mit && !obs.some(o => o.bull === bull && o.i > i && o.i - i <= 3)) obs.push({ i, bull, top: d.h[i], bottom: d.l[i] });
    }
    const nearOB = bull => obs.filter(o => o.bull === bull && Math.abs((o.top + o.bottom) / 2 - p) <= 10 * atr && (bull ? o.bottom <= p + .3 * atr : o.top >= p - .3 * atr)).sort((a, b) => b.i - a.i).slice(0, 2);
    for (const o of nearOB(true)) add((o.top + o.bottom) / 2, 'Bull OB', 'obd', 5, o.top, o.bottom);
    for (const o of nearOB(false)) add((o.top + o.bottom) / 2, 'Bear OB', 'obs', 5, o.top, o.bottom);
    // liquidity: stops rest above untaken swing highs (buy-side, BSL) and below untaken swing lows (sell-side, SSL). A wick through one that closes back inside is a sweep.
    const bsl = [], ssl = [], sweeps = [];
    for (const i of pivH) { const lvl = d.h[i]; let j = -1; for (let q = i + k + 1; q < n; q++) if (d.h[q] > lvl) { j = q; break; }
      if (j < 0) bsl.push({ i, price: lvl }); else if (n - 1 - j <= 6 && d.c[j] < lvl && d.c.slice(j, n).every(c => c < lvl)) sweeps.push({ side: 'BSL', price: lvl, wick: d.h[j], j }); }
    for (const i of pivL) { const lvl = d.l[i]; let j = -1; for (let q = i + k + 1; q < n; q++) if (d.l[q] < lvl) { j = q; break; }
      if (j < 0) ssl.push({ i, price: lvl }); else if (n - 1 - j <= 6 && d.c[j] > lvl && d.c.slice(j, n).every(c => c > lvl)) sweeps.push({ side: 'SSL', price: lvl, wick: d.l[j], j }); }
    const eq = (arr, x) => arr.some(y => y !== x && Math.abs(y.price - x.price) < .15 * atr);
    const bslUp = bsl.filter(x => x.price > p).sort((a, b) => a.price - b.price)[0], sslDn = ssl.filter(x => x.price < p).sort((a, b) => b.price - a.price)[0];
    if (bslUp) add(bslUp.price, (eq(bsl, bslUp) ? 'Equal highs · BSL' : 'BSL'), 'bsl', 4);
    if (sslDn) add(sslDn.price, (eq(ssl, sslDn) ? 'Equal lows · SSL' : 'SSL'), 'ssl', 4);
    const step = Math.pow(10, Math.floor(Math.log10(p))) / 100, r0 = Math.round(p / step) * step;
    for (let q = -2; q <= 2; q++) add(r0 + q * step, 'Round ' + fmt(r0 + q * step, step < 1 ? 2 : 0), 'rn', 1);
    const zn = { orange: 'M5', blue: 'M15', purple: 'Weekly' };
    for (const z of o.zones || []) add((z.top + z.bottom) / 2, (zn[z.color] || 'Zone') + (z.side > 0 ? ' demand' : ' supply'), z.side > 0 ? 'zd' : 'zs', z.color === 'purple' ? 6 : 5, z.top, z.bottom);
    // merge near-duplicates (keep the stronger)
    L.sort((a, b) => a.price - b.price); const M = [];
    for (const l of L) { const q = M[M.length - 1]; if (q && Math.abs(q.price - l.price) < .3 * atr && !(/^(z|ob)/.test(q.kind) && /^(z|ob)/.test(l.kind))) { if (l.str > q.str) M[M.length - 1] = l; } else M.push(l); }
    // support / resistance relative to price
    const dem = l => l.kind === 'zd' || l.kind === 'obd', sup0 = l => l.kind === 'zs' || l.kind === 'obs', liq = l => l.kind === 'bsl' || l.kind === 'ssl';
    const sup = M.filter(l => liq(l) ? false : dem(l) ? l.bottom <= p + .15 * atr : sup0(l) ? false : l.top <= p + .15 * atr).sort((a, b) => b.top - a.top);
    const res = M.filter(l => liq(l) ? false : sup0(l) ? l.top >= p - .15 * atr : dem(l) ? false : l.bottom >= p - .15 * atr).sort((a, b) => a.bottom - b.bottom);
    const dS = l => l ? Math.max(0, p - l.top) / atr : Infinity, dR = l => l ? Math.max(0, l.bottom - p) / atr : Infinity;
    // market state
    const hr = new Date(now * 1000).getUTCHours(), crypto = /BTC|ETH/.test(o.sym || ''), active = !P.sess || crypto || (hr >= 7 && hr < 20);
    const lively = !(atr < .55 * med(atrs.slice(-120)));
    const kk = n - 2, rng = d.h[kk] - d.l[kk] || 1e-9, body = Math.abs(d.c[kk] - d.o[kk]), lw = Math.min(d.o[kk], d.c[kk]) - d.l[kk], uw = d.h[kk] - Math.max(d.o[kk], d.c[kk]);
    const trig = (side, lv) => side === 'BUY'
      ? (d.l[kk] <= lv.top + .2 * atr && d.c[kk] > lv.bottom && lw >= .45 * rng && d.c[kk] >= d.l[kk] + .6 * rng ? 'rejection' : (d.c[kk - 1] < lv.top && d.c[kk] > lv.top && body >= .5 * rng ? 'reclaim' : null))
      : (d.h[kk] >= lv.bottom - .2 * atr && d.c[kk] < lv.top && uw >= .45 * rng && d.c[kk] <= d.h[kk] - .6 * rng ? 'rejection' : (d.c[kk - 1] > lv.bottom && d.c[kk] < lv.bottom && body >= .5 * rng ? 'reclaim' : null));
    const sS = sup[0], rR = res[0];
    let side = null, lv = null;
    const okB = sS && dS(sS) <= P.near && bias !== 'down', okS = rR && dR(rR) <= P.near && bias !== 'up';
    if (okB && (!okS || dS(sS) <= dR(rR))) { side = 'BUY'; lv = sS; } else if (okS) { side = 'SELL'; lv = rR; }
    let sweepTrig = false; const sw = sweeps.sort((a, b) => b.j - a.j)[0];
    if (sw) { const buyS = sw.side === 'SSL', ok = true, pseudo = buyS ? { price: sw.price, top: sw.price, bottom: sw.wick, label: 'SSL sweep', str: 5, kind: 'sweep' } : { price: sw.price, top: sw.wick, bottom: sw.price, label: 'BSL sweep', str: 5, kind: 'sweep' }, dd = buyS ? Math.max(0, p - pseudo.top) / atr : Math.max(0, pseudo.bottom - p) / atr;
      if (ok && dd <= P.near * 1.5) { side = buyS ? 'BUY' : 'SELL'; lv = pseudo; sweepTrig = true; } }
    // Only the few lines that matter: the two nearest strong levels each side, the one it is trading from, and VWAP. Minor swing points and round numbers appear only if there is nothing stronger.
    const keep = new Set(); if (lv) keep.add(lv);
    for (const list of [sup, res]) { const strong = list.filter(l => l.str >= 3).slice(0, 2); strong.forEach(l => keep.add(l)); list.filter(l => l.str < 3).slice(0, 2 - strong.length).forEach(l => keep.add(l)); }
    for (const l of M) if (liq(l)) keep.add(l);
    const vw0 = M.find(l => l.kind === 'vwap'); if (vw0 && Math.abs(vw0.price - p) <= 8 * atr) keep.add(vw0);
    const levelsOut = [...keep].map(l => ({ price: l.price, top: l.top, bottom: l.bottom, kind: l.kind, title: (l.kind === 'rn' ? 'Round' : l.label) + ' ' + fmt(l.price, dg), color: dem(l) ? COL.sup : sup0(l) ? COL.res : liq(l) ? COL.liq : l.kind === 'vwap' ? COL.vwap : l.price > p ? COL.res : COL.sup, dash: l.str < 4 }));
    const testing = [], inBand = l => p >= l.bottom - .3 * atr && p <= l.top + .3 * atr, ago = i => { const m = Math.round((now - d.t[i]) / 60); return m < 90 ? m + ' min ago' : Math.round(m / 60) + 'h ago'; };
    for (const o of obs.filter(o => inBand(o))) testing.push(`Price is inside a ${o.bull ? 'bullish' : 'bearish'} order block ${fmt(o.bottom, dg)} to ${fmt(o.top, dg)}, formed ${ago(o.i)} and not broken since`);
    for (const z of o.zones || []) if (inBand(z)) testing.push(`Price is inside the ${zn[z.color] || ''} ${z.side > 0 ? 'demand' : 'supply'} zone ${fmt(z.bottom, dg)} to ${fmt(z.top, dg)}`);
    for (const w of sweeps.slice(0, 2)) testing.push(w.side === 'SSL' ? `Sell-side liquidity swept: stops under ${fmt(w.price, dg)} were taken ${ago(w.j)} and price closed back above` : `Buy-side liquidity swept: stops over ${fmt(w.price, dg)} were taken ${ago(w.j)} and price closed back below`);
    if (bslUp) testing.push(`Buy-side liquidity (stops above) at ${fmt(bslUp.price, dg)}${eq(bsl, bslUp) ? ', equal highs' : ''}, ${((bslUp.price - p) / atr).toFixed(1)} ATR away. Price is drawn to it`);
    if (sslDn) testing.push(`Sell-side liquidity (stops below) at ${fmt(sslDn.price, dg)}${eq(ssl, sslDn) ? ', equal lows' : ''}, ${((p - sslDn.price) / atr).toFixed(1)} ATR away. Price is drawn to it`);
    const emas = [{ vals: e1, color: '#d6b35a', title: 'EMA ' + P.ema[0] }, { vals: e2, color: '#6f94d8', title: 'EMA ' + P.ema[1] }];
    const out = { state: 'WAIT', side: null, bias, atr, price: p, levels: levelsOut, emas, plan: null, checks: [], headline: '', looking: '', mode: o.mode, testing, obCount: obs.length, sweeps };
    const stretched = Math.abs(p - e1[n - 1]) > 2.5 * atr;
    if (!active) { out.headline = 'WAIT: outside London and New York hours'; out.looking = 'Scalps work best 07:00 to 20:00 UK time on gold, when spreads are tight and price moves. Levels are marked so you are ready for the open.'; return out; }
    if (!lively) { out.headline = 'WAIT: the market is too quiet'; out.looking = 'Candles are much smaller than normal, so a scalp would barely cover the spread. I will say when it wakes up.'; return out; }
    if (!side) {
      const a = sS ? fmt(sS.top, dg) + ' (' + sS.label + ')' : 'no support nearby', b = rR ? fmt(rR.bottom, dg) + ' (' + rR.label + ')' : 'no resistance nearby';
      out.headline = 'WAIT: price is in the middle';
      out.looking = `Price ${fmt(p, dg)} is between support ${a} and resistance ${b}. Trend is ${bias === 'flat' ? 'sideways' : bias}. ` + (bias === 'up' ? 'I only want buys off support while the trend is up, ' : bias === 'down' ? 'I only want sells off resistance while the trend is down, ' : 'I will take either side, ') + 'once price comes within ' + P.near + ' ATR of a level and a candle rejects it.';
      return out;
    }
    const buy = side === 'BUY', t = sweepTrig ? 'sweep' : trig(side, lv), dist = buy ? dS(lv) : dR(lv);
    const over = stretched && t !== 'sweep';   // a sweep reversal is expected to start from a stretched price
    let stop = buy ? lv.bottom - P.stop * atr : lv.top + P.stop * atr; if (Math.abs(p - stop) < P.minStop * atr) stop = buy ? p - P.minStop * atr : p + P.minStop * atr;
    const risk = Math.abs(p - stop), tp1 = buy ? p + P.minRR * risk : p - P.minRR * risk, liqT = buy ? bslUp : sslDn, useLiq = liqT && Math.abs(liqT.price - p) >= (P.minRR + .3) * risk, tp2 = useLiq ? liqT.price : buy ? p + P.tgt * risk : p - P.tgt * risk;
    const opp = (buy ? res : sup).find(l => l.str >= 3), room = !opp || (buy ? opp.bottom - p : p - opp.top) >= P.minRR * risk, tooFar = risk > P.maxStop * atr;
    const broke = buy ? p < lv.bottom - .2 * atr : p > lv.top + .2 * atr;
    const trendOk = bias === (buy ? 'up' : 'down');
    out.checks = [
      { ok: trendOk, text: trendOk ? `Trend is ${bias} (price and the ${P.ema[0]} and ${P.ema[1]} EMAs line up)` : bias === 'flat' ? 'Trend is sideways, so this is a range trade' : `Trend is ${bias}, so this is a counter-trend reversal: take the first target` },
      { ok: !broke && dist <= P.near, text: broke ? `${lv.label} ${fmt(buy ? lv.bottom : lv.top, dg)} has broken` : `Price is ${dist.toFixed(1)} ATR from ${buy ? 'support' : 'resistance'} ${fmt(buy ? lv.top : lv.bottom, dg)} (${lv.label})` },
      { ok: !!t, text: t ? (t === 'sweep' ? `Liquidity swept: ${buy ? 'sell-side stops below' : 'buy-side stops above'} ${fmt(lv.price, dg)} were taken and price closed back ${buy ? 'above' : 'below'}, a classic reversal trigger` : t === 'rejection' ? 'Last candle rejected the level with a wick and closed away from it' : 'Last candle closed back through the level with a strong body') : 'Waiting for a candle to reject the level' },
      { ok: room && !tooFar, text: tooFar ? `Stop would need to be ${(risk / atr).toFixed(1)} ATR away, too wide` : room ? `Room to the first target (${P.minRR}R) with nothing in the way` : `${opp.label} ${fmt(buy ? opp.bottom : opp.top, dg)} is in the way before ${P.minRR}R` },
      { ok: !over, text: over ? 'Price is stretched far from the average, do not chase' : 'Price is not stretched' }
    ];
    out.plan = { entry: p, stop, tp1, tp2, risk, rr1: P.minRR, rr2: +(Math.abs(tp2 - p) / risk).toFixed(1), tp2Liq: !!useLiq };
    out.side = side; out.level = lv; out.trigger = t; out.levelKind = lv.kind; out.levelStr = lv.str; out.trendAligned = trendOk; out.rr = { tp1: P.minRR };
    const planLines = [{ price: p, title: 'ENTRY ' + fmt(p, dg), color: COL.entry, dash: true }, { price: stop, title: 'STOP ' + fmt(stop, dg), color: COL.stop, dash: true }, { price: tp1, title: 'TP1 ' + fmt(tp1, dg), color: COL.tp, dash: true }, { price: tp2, title: 'TP2 ' + fmt(tp2, dg), color: COL.tp, dash: true }];
    if (broke || tooFar || !room || over) {
      out.state = 'WAIT'; out.plan = null; out.headline = 'WAIT: ' + (broke ? 'the level broke, setup is dead' : tooFar ? 'stop would be too wide' : !room ? 'not enough room to target' : 'price is stretched');
      out.looking = 'A ' + side.toLowerCase() + ' idea was forming at ' + lv.label + ' but it fails a rule above. No trade.'; return out;
    }
    out.alert = o.mode === 'swing' && !!t && trendOk && !(broke || tooFar || !room || over);   // alert-grade: only the swing rules with the trend behind them held up on 2012-2025 gold data
    // A call to act is only made for the setup type that held up on 12 years of gold data: Swing, with the trend behind it and a candle confirming. Everything else is a watch, never "buy now".
    if (t && out.alert) { out.state = 'ENTER'; out.headline = `${side} NOW`; out.looking = `${side === 'BUY' ? 'Buyers' : 'Sellers'} defended ${lv.label} ${fmt(buy ? lv.top : lv.bottom, dg)} and the trend agrees. Entry ${fmt(p, dg)}, stop ${fmt(stop, dg)} (idea is wrong if it closes beyond that), first target ${fmt(tp1, dg)}, second ${fmt(tp2, dg)}.`; out.levels = out.levels.concat(planLines); }
    else if (t) { out.state = 'SETUP'; out.plan = null; out.headline = `WATCHING: price reacted at ${lv.label}`; out.looking = o.mode === 'scalp' ? `A candle reacted at ${lv.label} ${fmt(buy ? lv.top : lv.bottom, dg)}, but scalp setups did not make money in testing on 12 years of gold data, so I am not calling an entry. Use the levels as context.` : `A candle reacted at ${lv.label} ${fmt(buy ? lv.top : lv.bottom, dg)}, but the trend is ${bias === 'flat' ? 'sideways' : 'against it'}, and only trend-backed swing setups held up in testing, so no entry call.`; }
    else { out.state = 'SETUP'; out.plan = null; out.headline = `WATCHING the ${buy ? 'buy' : 'sell'} area`; out.looking = `Price is ${buy ? 'at support' : 'at resistance'} ${fmt(buy ? lv.top : lv.bottom, dg)} (${lv.label}). No candle has confirmed it, so there is nothing to act on. If it closes ${buy ? 'below ' + fmt(lv.bottom - .2 * atr, dg) : 'above ' + fmt(lv.top + .2 * atr, dg)} the area is off.`; }
    return out;
  }

  // ---------- on-chart assistant ----------
  const K = 'hzPlaybook', hidden = new Set(); let mode = 'off', open = false, lastState = null, el = null, timer = 0, restoreFull = false, last = null;
  // One closed-bar adapter for both the chart assistant and Coach. A live
  // forming bar, future replay suffix or today's zones cannot trigger a drill.
  function observe(d,tf,o={}){
    tf=Number(tf);const wait=(headline,looking)=>({state:'WAIT',headline,looking,checks:[],levels:[],emas:[],plan:null,observedThrough:null});
    if(!Number.isFinite(tf)||tf<=0||!Array.isArray(d?.complete))return wait('WAIT: confirmed candles unavailable','Wait for provider-confirmed data.');
    const now=Number.isFinite(o.now)?o.now:Math.floor(Date.now()/1000),through=Number.isFinite(o.through)?Math.min(o.through,now):now;
    const n=Math.min(Number.isFinite(o.count)?o.count:d.t?.length||0,d.t?.length||0),clean={t:[],o:[],h:[],l:[],c:[],v:[]};
    for(let i=0;i<n;i++){
      if(d.complete[i]!==true)continue;
      const v=[d.t[i],d.o?.[i],d.h?.[i],d.l?.[i],d.c?.[i]];
      if(!v.every(Number.isFinite)||v[0]+tf*60>through||v[3]<=0||v[3]>Math.min(v[1],v[4])||v[2]<Math.max(v[1],v[4])||(clean.t.length&&v[0]<=clean.t.at(-1)))continue;
      ['t','o','h','l','c'].forEach((k,j)=>clean[k].push(v[j]));clean.v.push(Number.isFinite(d.v?.[i])?d.v[i]:0);
    }
    if(clean.t.length<60)return wait('WAIT: not enough confirmed candles','Load more completed chart history or a shorter timeframe.');
    const closedAt=clean.t.at(-1)+tf*60,replay=!!o.replay;
    const zones=!replay&&o.sym==='XAUUSD'&&Array.isArray(o.zones)&&Number.isFinite(o.zoneCheckedAt)&&o.zoneCheckedAt<=now&&now-o.zoneCheckedAt<=30?o.zones.filter(z=>Number.isFinite(z.born)&&z.born<=closedAt):[];
    const a=analyse(clean,tf,{...o,now:replay?closedAt:now,zones});
    a.observedThrough=closedAt;a.replay=replay;a.context='confirmed chart bars';
    if(!replay&&now-closedAt>Math.max(tf*120,120)){a.state='WAIT';a.plan=null;a.headline='WAIT: latest confirmed chart bar is stale';a.looking='Historical levels are visible but no current setup is inferred from stale data.';}
    return a;
  }
  const esc = s => String(s).replace(/[&<>"']/g, x => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[x]));
  try { mode = localStorage.getItem(K) || 'off'; if (!PROF[mode]) mode = 'off'; } catch { }
  function hideOthers() { try { for (const sc of S.scripts) if (!sc.hide && allCells().some(c => c.scripts.includes(sc.id))) { sc.hide = true; hidden.add(sc.id); } } catch { } allCells().forEach(c => c.chart.paint()); }
  function showOthers() { try { for (const sc of S.scripts) if (hidden.has(sc.id)) sc.hide = false; } catch { } hidden.clear(); allCells().forEach(c => c.chart.paint()); }
  function setMode(m) {
    if (m === mode) return; const was = mode; mode = m; try { localStorage.setItem(K, m); } catch { }
    if (m !== 'off' && was === 'off' && window.HzSimple && !window.HzSimple.on()) { restoreFull = true; window.HzSimple.toggle(true); }
    if (m !== 'off' && was === 'off') hideOthers();
    if (m === 'off') { showOthers(); allCells().forEach(c => { c.chart.playbook = null; c.chart.paint(); }); if (restoreFull && window.HzSimple?.on()) window.HzSimple.toggle(false); restoreFull = false; }
    open = m !== 'off' ? innerWidth >= 861 : open; lastState = null; tick();
  }
  const allCells = () => (typeof cells !== 'undefined' ? cells : []);
  const stateColour = s => s === 'ENTER' ? '#3ad98b' : s === 'SETUP' ? '#ffb020' : '#9aa4b2';
  function ui() {
    if (el) return el; el = document.createElement('div'); el.id = 'playbook';
    el.style.cssText = 'position:fixed;z-index:25;font:12px/1.4 system-ui,sans-serif;color:#e6e9ef;max-width:min(330px,calc(100vw - 16px));pointer-events:none';
    el.addEventListener('click', e => { const m = e.target.closest('[data-pm]'); if (m) { setMode(m.dataset.pm); return; } if (e.target.closest('[data-pt]')) { open = !open; draw(); } });
    document.body.appendChild(el); return el;
  }
  function place() {
    const c = allCells()[0]?.chart; if (!c?.cv || !el) return; const r = c.cv.getBoundingClientRect();
    el.style.left = Math.round(r.left + 8) + 'px'; el.style.top = Math.round(r.top + 38) + 'px'; el.style.display = r.width ? '' : 'none';
  }
  function draw() {
    const e = ui(), a = last, tag = mode === 'off' ? 'Playbook' : PROF[mode].name.toUpperCase() + ' · ' + (a ? a.state === 'ENTER' ? a.side + ' NOW' : a.state === 'SETUP' ? 'SET UP ' + a.side : 'WAIT' : '…');
    const col = mode === 'off' ? '#9aa4b2' : stateColour(a?.state);
    let h = `<button data-pt style="pointer-events:auto;cursor:pointer;background:rgba(13,24,36,.94);color:${col};border:1px solid ${col};border-radius:14px;padding:4px 10px;font:700 11px system-ui">${esc(tag)} ${open ? '▾' : '▸'}</button>`;
    if (open) {
      const btn = (m, t) => `<button data-pm="${m}" style="pointer-events:auto;cursor:pointer;flex:1;padding:5px 0;border-radius:6px;border:1px solid ${mode === m ? '#2962ff' : '#344'};background:${mode === m ? '#2962ff' : 'transparent'};color:#fff;font:600 11px system-ui">${t}</button>`;
      h += `<div style="pointer-events:auto;margin-top:6px;background:rgba(13,24,36,.96);border:1px solid #2a3a4e;border-radius:10px;padding:10px;max-height:62vh;overflow:auto">
        <div style="display:flex;gap:6px;margin-bottom:8px">${btn('off', 'Off')}${btn('scalp', 'Scalp')}${btn('swing', 'Swing')}</div>`;
      if (mode === 'off') h += `<div style="color:#9aa4b2">Pick Scalp or Swing and I will set your chart up for it, mark the levels that matter, and tell you whether to wait or look for a trade. I never place orders.</div>`;
      else if (!a) h += '<div style="color:#9aa4b2">Reading the chart…</div>';
      else {
        h += `<div style="font:700 14px system-ui;color:${stateColour(a.state)};margin-bottom:4px">${esc(a.headline)}</div><div style="margin-bottom:8px">${esc(a.looking)}</div>`;
        if (a.testing?.length) h += '<div style="margin-bottom:8px"><b style="color:#cfd6e2">What price is testing</b>' + a.testing.map(t => `<div style="color:#d8c27a">• ${esc(t)}</div>`).join('') + '</div>';
        if (a.checks.length) h += '<div style="margin-bottom:8px">' + a.checks.map(c => `<div style="color:${c.ok ? '#8fe3bd' : '#c0a15a'}">${c.ok ? '✓' : '○'} ${esc(c.text)}</div>`).join('') + '</div>';
        if (a.plan) { const q = a.plan, f = v => fmt(v, a.dg); h += `<div style="margin-bottom:8px;border-top:1px solid #2a3a4e;padding-top:6px"><b>Plan (${a.side})</b><br>Entry ${f(q.entry)} · Stop ${f(q.stop)}<br>TP1 ${f(q.tp1)} (${q.rr1}R) · TP2 ${f(q.tp2)} (${q.rr2}R${q.tp2Liq ? ', the liquidity pool' : ''})</div>`; }
        h += `<div style="border-top:1px solid #2a3a4e;padding-top:6px;color:#9aa4b2"><b style="color:#cfd6e2">What I've set up on your chart</b><br>Hidden your other indicators and markers so only this stays, the ${PROF[mode].ema[0]} and ${PROF[mode].ema[1]} EMA trend lines, and ${a.levels.length} key levels (order blocks, supply and demand zones, buy-side and sell-side liquidity, VWAP and the range). Green lines are support, red are resistance. It follows whatever timeframe you open.</div>`;
      }
      h += '<div style="margin-top:8px;color:#778;font-size:10px">Rule-based checklist on live prices. Not advice, not a prediction. No order is placed.</div></div>';
    }
    e.innerHTML = h; place();
  }
  function tick() {
    ui(); const cs = allCells(), c = cs[0]?.chart;
    if (mode === 'off' || !c?.d) { last = null; draw(); return; }
    try {
      const replay=typeof Rep!=='undefined'&&Rep.on, zone=window.HzZoneContext?.()||{}, now=Math.floor(Date.now()/1000);
      const a = observe(c.d, c.tf, { mode, zones:zone.zones||[], zoneCheckedAt:zone.checkedAt, dg:c.dg,sym:cs[0].sym,now,replay,through:replay?Rep.t+Rep.tf*60:now,count:c.n }); a.dg = c.dg; last = a; if (a.state === 'ENTER' && lastState !== 'ENTER') open = true; lastState = a.state;
      c.playbook = { levels: a.levels, emas: a.emas, state: a.state }; c.paint();
    } catch (e) { console.error(e); }
    draw();
  }
  function start() { if (typeof document === 'undefined' || timer) return; timer = setInterval(() => { if (!document.hidden) tick(); }, 1500); addEventListener('resize', () => place()); setTimeout(() => { if (mode !== 'off') hideOthers(); tick(); }, 900); }
  if (typeof document !== 'undefined') (document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', start) : start());
  return { analyse, observe, set: setMode, mode: () => mode, state: () => last, tick, PROF };
})();
if (typeof module !== 'undefined') module.exports = Playbook;
