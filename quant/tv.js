/* The workspace around the chart: toolbars, watchlist, indicators, layouts, alerts, profiles, screener, export. */
/* Chart feed math. Provider REST candles are mid-price OHLC, with an explicit
   completion flag. Stream quotes are observations, not replacement history. */
const HZFeed = (() => {
  const F = ['t', 'o', 'h', 'l', 'c', 'v', 'complete'];
  const empty = () => ({ t: [], o: [], h: [], l: [], c: [], v: [], complete: [] });
  const valid = ([t,o,h,l,c,v]) => [t,o,h,l,c,v].every(Number.isFinite) && t >= 0 &&
    o > 0 && c > 0 && l > 0 && v >= 0 && l <= Math.min(o,c) && h >= Math.max(o,c);
  const mid = (bid, ask) => Number.isFinite(bid) && Number.isFinite(ask) && bid > 0 && ask >= bid ? (bid + ask) / 2 : NaN;
  // OANDA REST daily alignment is UTC midnight, and the desk aggregates its
  // H4 candles on UTC multiples. Pine's own exchange-session bucketing stays
  // separate; changing chart periods must not change the strategy engine.
  function bucket(t, tf, name = '') {
    const n = String(name).match(/^(\d+)M$/);
    if (n || (!name && tf >= 43200 && tf % 43200 === 0)) {
      const count = n ? +n[1] : tf / 43200, d = new Date(t*1000), month = d.getUTCFullYear()*12+d.getUTCMonth();
      const start = Math.floor(month/count)*count;
      return Date.UTC(Math.floor(start/12),start%12,1)/1000;
    }
    const span = tf*60, anchor = /W$/.test(name) || (!name && tf%10080===0) ? 345600 : 0; // Monday UTC
    return Math.floor((t-anchor)/span)*span+anchor;
  }
  function end(t, tf, name = '') {
    const n = String(name).match(/^(\d+)M$/);
    if (n || (!name && tf >= 43200 && tf % 43200 === 0)) {
      const d = new Date(t*1000);
      return Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+(n ? +n[1] : tf/43200),1)/1000;
    }
    return t+tf*60;
  }
  function parse(tx, completedThrough = -1) {
    const d = empty();
    for (const line of tx.split('\n').slice(1)) {
      const q=line.split(','); if(q.length<5)continue;
      const row=q.slice(0,6).map(Number); if(row.length===5)row.push(0);
      if(!valid(row) || (d.t.length && row[0]<=d.t[d.t.length-1]))continue;
      row.push(row[0]<=completedThrough);
      F.forEach((k,i)=>d[k].push(row[i]));
    }
    return d;
  }
  function aggregate(d, tf, name, base) {
    const r=empty(); let j=-1, previous=null, count=0;
    // Sub-H4 bars must contain every aligned constituent. H4 and calendar
    // periods can legitimately span scheduled closures; preserve their
    // existing policy until a session-aware completeness rule is available.
    const strict=tf<240 && tf%base===0;
    const finish=()=>{if(strict&&j>=0&&count!==tf/base)r.complete[j]=false;};
    for(let i=0;i<d.t.length;i++){
      const t=bucket(d.t[i],tf,name);
      if(t!==previous) {
        finish(); count=0;
        j++; F.forEach(k=>r[k].push(k==='t'?t:k==='complete'?d.complete[i]===true:d[k][i])); previous=t;
      } else {
        r.h[j]=Math.max(r.h[j],d.h[i]); r.l[j]=Math.min(r.l[j],d.l[i]); r.c[j]=d.c[i];
        r.v[j]+=d.v[i]||0; r.complete[j]=r.complete[j] && d.complete[i]===true;
      }
      if(strict&&d.t[i]!==t+count*base*60)r.complete[j]=false;
      count++;
    }
    finish();
    if(j>=0 && d.t.at(-1)+base*60 < end(r.t[j],tf,name))r.complete[j]=false;
    return r;
  }
  function locate(a,t){let l=0,h=a.length;while(l<h){const m=(l+h)>>1;if(a[m]<t)l=m+1;else h=m;}return l;}
  function observe(d, t, price, at, observations) {
    if(!Number.isFinite(price)||price<=0||!Number.isFinite(at)||!d.t.length)return false;
    const i=d.t.length-1, last=d.t[i];
    if(t<last || t===last&&d.complete[i]) return false;
    if(t===last){d.c[i]=price; d.h[i]=Math.max(d.h[i],price); d.l[i]=Math.min(d.l[i],price);}
    else {const row=[t,price,price,price,price,0,false];F.forEach((k,i)=>d[k].push(row[i]));}
    if(observations){
      const q=observations.get(t);
      observations.set(t,{at,price,h:Math.max(q?.h??price,price),l:Math.min(q?.l??price,price)});
      while(observations.size>32)observations.delete(observations.keys().next().value);
    }
    return t!==last;
  }
  function reconcile(d, rows, observations) {
    let changed=false, completed=false, inserted=false;
    for (const raw of rows) {
      const row=raw.slice(0,6).map(Number); if(!valid(row))continue;
      const [t,o,h,l,c,v]=row, complete=raw[6]===true, i=locate(d.t,t), exists=d.t[i]===t;
      // Late partial snapshots must never overwrite an already confirmed bar.
      if(exists&&d.complete[i]&&!complete)continue;
      const q=observations?.get(t);
      // REST owns the open and volume; if still forming, keep the exact most
      // recent streamed close and observed high/low. Once complete, REST owns
      // every field including corrected extrema, irrespective of local ticks.
      const next=[t,o,complete||!q?h:Math.max(h,q.h),complete||!q?l:Math.min(l,q.l),complete||!q?c:q.price,v,complete];
      if(exists&&F.every((k,j)=>d[k][i]===next[j]))continue;
      if(complete){completed=true; observations?.delete(t);}
      changed=true;
      if(!exists){inserted=true;F.forEach((k,j)=>d[k].splice(i,0,next[j]));}
      else F.forEach((k,j)=>d[k][i]=next[j]);
    }
    return {changed,completed,inserted};
  }
  function accept(last, price, at, source) {
    return Number.isFinite(price)&&price>0&&Number.isFinite(at)&&at>=0&&
      (!last || at>last.at || (at===last.at && price!==last.price && source==='stream' && last.source==='stream'));
  }
  function status(last, now, sampled=false, replay=false) {
    if(replay)return {text:'Replay',live:false};
    if(!last || now-last.at>15 || last.at>now+2)return {text:'No fresh quote',live:false};
    if(sampled||last.source==='sample')return {text:'5s samples',live:false};
    return {text:'Live',live:true};
  }
  return {F,empty,valid,mid,bucket,end,parse,aggregate,observe,reconcile,accept,status};
})();

const TV = (() => {
  const h = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }, keep = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { } };
  const P = load('hzTv', { theme: 'dark', volume: true, vp: '', patterns: false, watch: true, sync: true, custom: [], types: {} });
  const saveP = () => keep('hzTv', P);
  const NAMES = () => Object.keys(MK);

  /* ── prices: one store per market and base size, updated in place ── */
  const RAW = {}, PENDING = {}, ticksRaw = {}, SYNC = {}, OBS = {};
  const parse = HZFeed.parse;
  const csvData = async r => {
    const header=r.headers.get('X-Completed-Through');
    return parse(await r.text(), header==null ? -1 : Number(header));
  };
  async function raw(sym, res) {
    const k = sym + ':' + res; if (RAW[k]) return RAW[k];
    return PENDING[k] ||= (async () => { try { const r = await fetch(`data/${sym === GOLD && res < 60 ? 'xau' + res : sym + '_' + res}.csv`); if (!r.ok) throw new Error(`Prices for ${MK[sym].name} did not load. Try again in a moment.`); const d = await csvData(r); SYNC[k] = d.t[d.t.length - 1]; OBS[k] = new Map(); return RAW[k] = d; } finally { delete PENDING[k]; } })();
  }
  const resOf = tf => tf >= 1440 && tf % 1440 === 0 ? 1440 : tf % 60 === 0 ? 60 : tf % 15 === 0 ? 15 : tf % 5 === 0 ? 5 : 1;
  function aggregate(b, tf) { return HZFeed.aggregate(b, tf, tfName(tf), resOf(tf)); }
  const SPECIAL = { '1T': { ticks: 1 }, '10T': { ticks: 10 }, '100T': { ticks: 100 }, '1000T': { ticks: 1000 }, '1s': { secs: 1 }, '5s': { secs: 5 }, '10s': { secs: 10 }, '15s': { secs: 15 }, '30s': { secs: 30 } };
  const special = tf => tf < 1 ? SPECIAL[tfName(tf)] : null;
  const tickRequests = new Map();
  function ticks(sym) {
    if (!tickRequests.has(sym)) {
      tickRequests.set(sym, fetchTicks(sym).finally(() => tickRequests.delete(sym)));
    }
    return tickRequests.get(sym);
  }
  async function fetchTicks(sym) { const have = ticksRaw[sym] ||= []; const r = await fetch(`ticks?sym=${sym}&since=${have.length ? have[have.length - 1][0] : 0}`); if (r.ok) have.push(...(await r.json()).rows); if (have.length > 30000) have.splice(0, have.length - 30000); return have; }
  series = async function (sym, tf) {
    const key = sym + ':' + tf; if (cacheS[key]) return cacheS[key];
    if (MK[sym].spreadOf) return cacheS[key] = await spread(MK[sym].spreadOf, tf);
    if (special(tf)) { const d = Types.group(await ticks(sym), special(tf)); d.complete=d.t.map(()=>false); if (!d.t.length) throw new Error('No ticks in the last hour. The market is probably closed.'); return cacheS[key] = d; }
    const res = resOf(tf), b = await raw(sym, res);
    // Another pane may have built this aggregate during the same fetch.
    if (cacheS[key]) return cacheS[key];
    return cacheS[key] = tf === res ? { ...b } : aggregate(b, tf);
  };
  async function spread([a, op, b], tf) {
    const [x, y] = await Promise.all([series(a, tf), series(b, tf)]), at = new Map(y.t.map((t, i) => [t, i])), d = HZFeed.empty(), f = op === '/' ? (p, q) => p / q : (p, q) => p - q;
    x.t.forEach((t, i) => { const j = at.get(t); if (j == null) return; const o = f(x.o[i], y.o[j]), c = f(x.c[i], y.c[j]), u = f(x.h[i], y.h[j]), v = f(x.l[i], y.l[j]); d.t.push(t); d.o.push(o); d.c.push(c); d.h.push(Math.max(o, c, Math.min(u, v) > 0 || op === '-' ? Math.max(o, c) : o)); d.l.push(Math.min(o, c)); d.v.push(0); d.complete.push(x.complete?.[i]===true && y.complete?.[j]===true); });
    if (d.t.length < 30) throw new Error('Those two markets do not overlap enough on this timeframe');
    return d;
  }
  function addSpread(a, op, b) { const id = `${a}${op}${b}`; if (!MK[id]) { MK[id] = { name: id, dg: op === '/' ? 4 : 2, tick: op === '/' ? .0001 : .01, spread: 0, spreadOf: [a, op, b] }; $('#sym').add(new Option(id, id)); } setSym(id).catch(e => toast(e.message)); }

  const redrawPending=new Set();
  let redrawBusy=false, redrawFrame=0, refreshScripts=false;
  function paintQuotes(sym) {
    // Chart.paint already coalesces quotes into one animation frame.
    for(const c of cells) if(c.sym===sym){
      c.chart.paint();
      if(c.chart.hover || c.legendFrame)continue;
      c.legendFrame=requestAnimationFrame(()=>{
        c.legendFrame=0;
        if(!c.chart.hover && c.el.isConnected)legend(c,null);
      });
    }
  }
  function queueRedraw(sym,scripts=false) {
    redrawPending.add(sym); refreshScripts ||= scripts;
    if(!redrawBusy&&!redrawFrame)redrawFrame=requestAnimationFrame(flushRedraw);
  }
  async function flushRedraw(){
    redrawFrame=0; if(redrawBusy||document.hidden||Rep.on)return;
    if(!redrawPending.size)return;
    redrawBusy=true; const wanted=new Set(redrawPending), studies=refreshScripts;
    redrawPending.clear(); refreshScripts=false;
    try{
      // The worker's version is shared across charts. Refresh their displayed
      // studies together only on a new or corrected completed bar.
      if(studies)ver++;
      for(const c of cells){
        if(!studies&&!wanted.has(c.sym)&&!MK[c.sym].spreadOf)continue;
        await drawCell(c);
      }
      if(studies)for(const c of cells)for(const id of c.scripts){
        const s=S.scripts.find(x=>x.id===id);if(!s)continue;
        try{await rerun(s,c);scriptAlerts(s,c);}catch{}
      }
      checkAlerts();
    }catch(e){console.warn('chart refresh',e.message);}
    finally{
      redrawBusy=false;if(redrawPending.size&&!redrawFrame)redrawFrame=requestAnimationFrame(flushRedraw);
    }
  }
  async function live(targets=cells,signal) {
    if (document.hidden || Rep.on) return;
    const done = new Set();
    for (const c of targets) {
      const sym=c.sym;
      if (MK[sym].spreadOf) continue;
      if (special(c.tf)) {
        const tickKey = sym + ':ticks';
        if (done.has(tickKey)) continue;
        done.add(tickKey);
        const n=ticksRaw[sym]?.at(-1)?.[0];await ticks(sym);
        if(ticksRaw[sym]?.at(-1)?.[0]!==n){dropCache(sym);queueRedraw(sym);}
        continue;
      }
      const res = resOf(c.tf), k = sym + ':' + res, d = RAW[k]; if (done.has(k) || !d?.t.length) continue; done.add(k);
      // Re-fetch a recent overlap, not just the last streamed tick. This
      // repairs late official closes and their corrected OHLC/volume.
      const synced = SYNC[k] ?? d.t[d.t.length - 1], since=Math.max(0,synced-res*120);
      const r = await fetch(`live?sym=${sym}&res=${res}&since=${synced}&overlap=2`,{signal,cache:"no-store"}); if (!r.ok || Rep.on) continue;
      let rows = (await r.json()).rows || [];
      if (rows.length >= 500 && rows[0][0] > since) {
        const all = await fetch(`data/${sym === GOLD && res < 60 ? 'xau' + res : sym + '_' + res}.csv`,{signal,cache:"no-store"}); if (!all.ok||Rep.on) continue;
        const f = await csvData(all);
        rows=[];
        for(let i=f.t.length-1;i>=0 && f.t[i]>=since;i--)rows.push(HZFeed.F.map(k=>f[k][i]));
        rows.reverse();
      }
      if(signal?.aborted || document.hidden || Rep.on)return;
      const out=HZFeed.reconcile(d,rows,OBS[k]);
      if(rows.length)SYNC[k]=Math.max(SYNC[k]??0,rows[rows.length-1][0]);
      if(out.changed){dropCache(sym);queueRedraw(sym,out.completed||out.inserted);}
    }
  }

  /* ── drawing each cell: chart types, hidden studies on rebuilt candles ── */
  const typeOf = () => P.types.main || 'candles';
  const baseDraw = drawCell;
  drawCell = async function (c) {
    const sym=c.sym, tf=c.tf;
    await baseDraw(c);
    if (!c.hvMark && c.chart?.el && document.querySelector('#brand svg')) {
      const mark=document.querySelector('#brand svg').cloneNode(true);
      mark.removeAttribute('id');
      mark.setAttribute('aria-hidden','true');
      mark.setAttribute('focusable','false');
      mark.setAttribute('viewBox','0 0 32 32');
      Object.assign(mark.style,{position:'absolute',left:'10px',bottom:'34px',width:'28px',height:'28px',pointerEvents:'none',opacity:'.78',userSelect:'none'});
      c.chart.el.append(mark);
      c.hvMark=mark;
    }
    if (sym!==c.sym || tf!==c.tf) return;
    const type = typeOf(), ch = c.chart;
    if (Types.RECAST.includes(type)) { const d = await series(sym, tf); if(sym!==c.sym || tf!==c.tf || type!==typeOf())return; ch.setData(Types.transform(d, type, P.box?.[c.sym]), c.tf); ch.end = null; ch.scripts = []; ch.paint(); legend(c, null); }
  };
  const chartDraw = Chart.prototype.draw;
  Chart.prototype.draw = function () {
    const type = typeOf(), own = Types.OWN.includes(type), keepC = [K.up, K.dn];
    this.type = ['hollow', 'bars', 'line', 'area', 'heikin'].includes(type) ? type : own ? 'own' : 'candles';
    if (own) K.up = K.dn = 'rgba(0,0,0,0)';
    try { chartDraw.call(this); } finally { [K.up, K.dn] = keepC; }
    if (!this.d || !this.sc) return;
    if (own) { Types.paint(this, type); this.tag(this.d.c[this.n - 1], this.d.c[this.n - 1] >= this.d.o[this.n - 1] ? K.up : K.dn, '#fff'); }
    if (P.vp) profile(this); if (P.patterns) patterns(this);
    nearStart(this);
  };
  function volume(ch) {
    const d = ch.d; if (!P.volume || !d?.v || !ch.sc) return; const [a, b] = ch.range(); let mx = 0; for (let i = a; i <= b; i++) mx = Math.max(mx, d.v[i] || 0); if (!mx) return;
    const x = ch.x, H = ch.sc.h * .16; x.save(); x.globalAlpha = .32; for (let i = a; i <= b && i < ch.n; i++) { x.fillStyle = d.c[i] >= d.o[i] ? '#3db88e' : '#e2706a'; const v = (d.v[i] || 0) / mx * H; x.fillRect(ch.xOf(i) - ch.w * .35, ch.sc.h - v, Math.max(1, ch.w * .7), v); } x.restore();
  }

  /* ── volume profile and time-price profile, from the candles on screen ── */
  function bins(d, a, b, n, byTime) {
    let lo = Infinity, hi = -Infinity; for (let i = a; i <= b; i++) { lo = Math.min(lo, d.l[i]); hi = Math.max(hi, d.h[i]); }
    const step = (hi - lo) / n || 1, up = new Array(n).fill(0), dn = new Array(n).fill(0);
    for (let i = a; i <= b; i++) { const p = Math.max(0, Math.floor((d.l[i] - lo) / step)), q = Math.min(n - 1, Math.floor((d.h[i] - lo) / step)), v = (byTime ? 1 : d.v?.[i] || 1) / (q - p + 1), side = d.c[i] >= d.o[i] ? up : dn; for (let k = p; k <= q; k++) side[k] += byTime ? 1 : v; }
    const tot = up.map((v, k) => v + dn[k]), all = tot.reduce((s, v) => s + v, 0); let poc = 0; tot.forEach((v, k) => { if (v > tot[poc]) poc = k; });
    let l = poc, r = poc, got = tot[poc]; while (got < all * .7 && (l > 0 || r < n - 1)) { const A = l > 0 ? tot[l - 1] : -1, B = r < n - 1 ? tot[r + 1] : -1; if (B >= A) got += tot[++r]; else got += tot[--l]; }
    return { lo, step, up, dn, tot, poc, val: l, vah: r, max: tot[poc] || 1 };
  }
  function bars(ch, B, x0, width, dirRight) {
    const x = ch.x; B.tot.forEach((v, k) => { if (!v) return; const y1 = ch.y(B.lo + B.step * (k + 1)), y2 = ch.y(B.lo + B.step * k), wu = B.up[k] / B.max * width, wd = B.dn[k] / B.max * width, inside = k >= B.val && k <= B.vah, hgt = Math.max(1, y2 - y1 - 1); x.globalAlpha = inside ? .45 : .2; x.fillStyle = '#26a69a'; x.fillRect(dirRight ? x0 : x0 - wu - wd, y1, wu, hgt); x.fillStyle = '#ef5350'; x.fillRect(dirRight ? x0 + wu : x0 - wd, y1, wd, hgt); }); x.globalAlpha = 1;
    for (const [k, c, name] of [[B.poc, '#a68cf0', 'POC'], [B.vah, '#6f94d8', 'VAH'], [B.val, '#6f94d8', 'VAL']]) { const y = ch.y(B.lo + B.step * (k + .5)); x.strokeStyle = x.fillStyle = c; x.lineWidth = 1; x.beginPath(); x.moveTo(dirRight ? x0 : x0 - width, y); x.lineTo(dirRight ? x0 + width : x0, y); x.stroke(); x.textAlign = dirRight ? 'left' : 'right'; x.fillText(name, dirRight ? x0 + width + 3 : x0 - width - 3, y); }
  }
  function profile(ch) {
    const d = ch.d, [a, b0] = ch.range(), b = Math.min(b0, ch.n - 1); if (b <= a) return; const x = ch.x; x.save(); x.beginPath(); x.rect(0, 0, ch.pw, ch.sc.h); x.clip();
    if (P.vp === 'visible') bars(ch, bins(d, a, b, 48), ch.pw, ch.pw * .28, false);
    else { let s = a; const day = i => Math.floor((d.t[i] + 7200) / 86400); while (s > 0 && day(s - 1) === day(a)) s--; for (let i = s; i <= b; i++) if (i === b || day(i + 1) !== day(i)) { const w = (ch.xOf(i) - ch.xOf(s)) * .7; if (w > 24) bars(ch, bins(d, s, i, 30, P.vp === 'tpo'), ch.xOf(s), w, true); s = i + 1; } }
    x.restore();
  }

  /* ── automatic chart patterns: from confirmed swing points only ── */
  function findPatterns(d, n) {
    const k = 5, pv = []; for (let i = Math.max(k, n - 500); i < n - k; i++) { let H = true, L = true; for (let j = i - k; j <= i + k; j++) { if (j === i) continue; if (d.h[j] >= d.h[i]) H = false; if (d.l[j] <= d.l[i]) L = false; } if (H || L) { const p = { i, up: H, p: H ? d.h[i] : d.l[i] }, q = pv[pv.length - 1]; if (q && q.up === p.up) { if (p.up ? p.p > q.p : p.p < q.p) pv[pv.length - 1] = p; } else pv.push(p); } }
    let s = 0, c = 0; for (let i = Math.max(1, n - 100); i < n; i++, c++) s += d.h[i] - d.l[i]; const atr = s / (c || 1), out = [], same = (a, b) => Math.abs(a.p - b.p) < atr * .8;
    for (let i = 4; i < pv.length; i++) {
      const [a, b, c2, dd, e] = pv.slice(i - 4, i + 1);
      if (a.up === c2.up && c2.up === e.up) {
        const top = a.up; if (top ? c2.p > a.p + atr && c2.p > e.p + atr && same(a, e) : c2.p < a.p - atr && c2.p < e.p - atr && same(a, e)) out.push({ name: top ? 'Head and shoulders' : 'Inverse head and shoulders', pts: [a, b, c2, dd, e] });
        else { const flatH = top ? same(a, c2) && same(c2, e) : same(b, dd), rising = top ? b.p < dd.p - atr * .5 : a.p < c2.p && c2.p < e.p - atr * .5, falling = top ? a.p > c2.p && c2.p > e.p + atr * .5 : b.p > dd.p + atr * .5, flatL = top ? same(b, dd) : same(a, c2) && same(c2, e);
          if (flatH && rising) out.push({ name: 'Ascending triangle', pts: [a, b, c2, dd, e] }); else if (flatL && falling) out.push({ name: 'Descending triangle', pts: [a, b, c2, dd, e] }); }
      }
      const [x1, x2, x3] = pv.slice(i - 2, i + 1); if (x1.up === x3.up && same(x1, x3) && Math.abs(x2.p - x1.p) > atr * 2) out.push({ name: x1.up ? 'Double top' : 'Double bottom', pts: [x1, x2, x3] });
    }
    return out.slice(-4);
  }
  function patterns(ch) {
    const d = ch.d, x = ch.x; if (ch._pn !== d.t.length + ':' + ch.n || ch._pd !== d) { ch._pn = d.t.length + ':' + ch.n; ch._pd = d; ch._pat = findPatterns(d, ch.n); }
    x.save(); x.beginPath(); x.rect(0, 0, ch.pw, ch.sc.h); x.clip(); x.textAlign = 'center';
    for (const p of ch._pat) { x.strokeStyle = x.fillStyle = '#ff9800'; x.lineWidth = 1.5; x.beginPath(); p.pts.forEach((q, i) => i ? x.lineTo(ch.xOf(q.i), ch.y(q.p)) : x.moveTo(ch.xOf(q.i), ch.y(q.p))); x.stroke(); const m = p.pts[Math.floor(p.pts.length / 2)]; x.fillText(p.name, ch.xOf(m.i), ch.y(m.p) + (m.up ? -12 : 14)); }
    x.restore();
  }

  /* ── dialogs ── */
  const panel = (title, body) => { dlg(`<div class="tvh"><h2>${title}</h2><button class="q" id="tvx">Close</button></div>${body}`); $('#tvx').onclick = () => $('#dlg').close(); return $('#dlg'); };
  const onChart = () => cells.flatMap(c => c.scripts);
  async function addIndicator(I) {
    let s = S.scripts.find(x => x.lib === I.id);
    if (s) await freshen(s, I);
    if (!s) { let code = I.code; if (I.file) { const r = await fetch(I.file); if (!r.ok) throw new Error('That script did not load'); code = await r.text(); } s = newScript(I.name, code, 'library'); s.lib = I.id; }
    await attach(s);
  }
  function indicators() {
    const d = panel('Indicators', `<input class="f2" id="iq" placeholder="Search" aria-label="Search indicators" style="width:100%"><div class="row" style="margin:10px 0"><button class="go" id="inew">Create indicator</button><button class="sec" id="ipaste">Paste Pine Script</button><button class="sec" id="iclear">Clear chart</button></div><div id="il"></div>`);
    const list = () => { const q = $('#iq').value.toLowerCase(), mine = S.scripts.filter(s => !String(s.lib || '').startsWith('b-')).map(s => ({ id: 's:' + s.id, group: 'My scripts', name: s.name, s })); let g = ''; $('#il').innerHTML = [{ id: 'x-footprint', group: 'Order flow', name: 'Footprint / quote activity' + (window.Footprint?.on() ? ' (on, tap to turn off)' : ''), about: 'Separate-venue executed footprint when available; Gold also shows OANDA price-update activity (not trade volume) when venue data is unavailable.' }, {id:'x-heatmap', group:'Order flow',name:'OANDA quote liquidity heatmap'+(window.QuoteHeatmap?.on()?' (on, tap to turn off)':''),about:'Observed account-specific broker quote buckets, not exchange resting orders or fills.'}, ...INDICATORS, ...mine].filter(i => [i.name, i.id, i.about, i.group].some(v => String(v || '').toLowerCase().includes(q))).map(i => `${i.group !== g ? `<h3>${esc(g = i.group)}</h3>` : ''}<button class="irow" data-i="${esc(i.id)}"><span>${esc(i.name)}${i.about ? `<small>${esc(i.about)}</small>` : ''}</span></button>`).join(''); $('#il').querySelectorAll('[data-i]').forEach(b => b.onclick = () => { const id = b.dataset.i; d.close(); if (innerWidth < 861) view('chart'); if(id==='x-heatmap'){window.QuoteHeatmap.toggle();return;} if (id === 'x-footprint') { window.Footprint.toggle(); return; } const I = INDICATORS.find(i => i.id === id); (I ? addIndicator(I) : attach(S.scripts.find(s => 's:' + s.id === id))).then(() => toast('Added to the chart')).catch(e => toast(e.message)); }); };
    $('#iq').oninput = list; list();
    $('#inew').onclick = () => { d.close(); Editor.create('indicator'); };
    $('#iclear').onclick = () => { d.close(); clearChart().then(m => toast(m + ' Ctrl+Z or "undo" brings it back.')); };
    $('#ipaste').onclick = () => { const p = panel('Paste Pine Script', `<p class="note">Open your script in TradingView's Pine Editor, select all, copy, and paste it here.</p><textarea class="f2" id="pp" rows="12" style="width:100%;font-family:monospace" aria-label="Pine Script"></textarea><div class="row" style="margin-top:10px"><button class="go" id="padd">Add to chart</button></div>`); $('#padd').onclick = () => { const code = $('#pp').value.trim(); if (!code) return; p.close(); const s = newScript(/(?:indicator|strategy)\s*\(\s*["']([^"']+)/.exec(code)?.[1] || 'Imported script', code); attach(s).catch(e => { toast(e.message); S.tab = 'code'; openTray(true); tab('code'); }); }; };
  }
  const defaultPins = ['1m','5m','15m','1h','4h','1D'];
  const validTf = n => typeof n === 'string' && /^[1-9]\d{0,5}[TsmhDWM]$/.test(n);
  function pins() {
    const list = Array.isArray(P.pins) ? [...new Set(P.pins.filter(validTf))].slice(0,6) : [];
    return list.length ? list : [...defaultPins];
  }
  function intervals() {
    const groups = [
      ['Minutes','1m 2m 3m 5m 10m 15m 30m 45m'], ['Hours','1h 2h 3h 4h'],
      ['Longer','1D 1W 1M'], ['Ticks','1T 10T 100T 1000T'], ['Seconds','1s 5s 10s 15s 30s']
    ];
    const known = groups.flatMap(g => g[1].split(' '));
    const extra = [...new Set([...pins(), ...P.custom, ...TFS.map(t=>t[0])])].filter(n=>validTf(n) && !known.includes(n));
    const row = ([label,names]) => '<h3>'+label+'</h3><div class="tfGrid">'+names.split(' ').map(n =>
      '<button class="sec" data-tf="'+n+'">'+(n==='1D'?'D':n)+'</button>').join('')+'</div>';
    const d = panel('Timeframe','<section id="tfMenu"><button class="q" id="editPins">Edit favourites</button><small id="pinHelp" aria-live="polite"></small>'+
      groups.slice(0,3).map(row).join('')+
      '<details><summary>Ticks &amp; seconds</summary>'+groups.slice(3).map(row).join('')+
      '<p class="note">Tick and second charts use 5-second close samples for recent history, not a full tick archive.</p></details>'+
      '<details><summary>Custom interval</summary><div class="row"><input class="f2" id="cn" type="number" min="1" max="999999" required value="7" style="width:82px" aria-label="Number"><select class="f2" id="cu" aria-label="Unit"><option value="s">seconds</option><option value="m" selected>minutes</option><option value="h">hours</option><option value="D">days</option></select><button class="go" id="cgo">Use it</button></div></details>'+
      (extra.length ? row(['Custom',extra.join(' ')]) : '')+'</section>');
    let edit = false;
    const refresh = () => {
      $('#editPins').textContent = edit ? 'Done' : 'Edit favourites';
      $('#pinHelp').textContent = edit ? 'Tap to pin or unpin · '+pins().length+'/6' : '';
      d.querySelectorAll('[data-tf]').forEach(b => {
        const n = b.dataset.tf;
        b.setAttribute('aria-pressed', String(edit ? pins().includes(n) : cell().tf === defineTf(n)));
        b.onclick = () => {
          if (!edit) { d.close(); pickTf(n); return; }
          const next = pins(), i = next.indexOf(n);
          if (i < 0 && next.length >= 6) { $('#pinHelp').textContent = 'Unpin an interval first'; return; }
          if (i >= 0 && next.length === 1) { $('#pinHelp').textContent = 'Keep one favourite'; return; }
          if (i < 0) next.push(n); else next.splice(i,1);
          P.pins = next; saveP(); paintTf(); refresh();
        };
      });
    };
    $('#editPins').onclick = () => { edit = !edit; refresh(); };
    refresh();
    $('#cgo').onclick = () => { if (!$('#cn').reportValidity()) return; const n = +$('#cn').value, u = $('#cu').value; d.close(); pickTf(n + u); };
  }
  function defineTf(name) {
    const hit = TFS.find(t => t[0] === name); if (hit) return hit[1];
    const m = /^(\d+)([Tsm hDWM])$/.exec(name); if (!m) throw new Error('Unknown timeframe'); const n = +m[1];
    if (m[2] === 's' || m[2] === 'T') SPECIAL[name] ||= m[2] === 's' ? { secs: n } : { ticks: n };
    const v = m[2] === 's' ? n / 60 : m[2] === 'T' ? Math.min(.0165, n / 1e6) : n * { m: 1, h: 60, D: 1440, W: 10080, M: 43200 }[m[2]];
    TFS.push([name, v]); TFS.sort((a, b) => a[1] - b[1]); return v;
  }
  async function goTf(mins,canContinue=()=>true) {
    if (!TFS.some(t => t[1] === mins)) defineTf(mins % 43200 === 0 ? mins / 43200 + 'M' : mins % 10080 === 0 ? mins / 10080 + 'W' : mins % 1440 === 0 ? mins / 1440 + 'D' : mins % 60 === 0 ? mins / 60 + 'h' : mins + 'm');
    paintTf(); await setTf(mins,canContinue);
  }
  function pickTf(name) { if (innerWidth < 861) view('chart'); const v = defineTf(name); if (!P.custom.includes(name)) { P.custom = [...P.custom, name].slice(-12); saveP(); } paintTf(); return setTf(v).catch(e => toast(e.message)); }
  function chartType(t) { if (innerWidth < 861) view('chart'); P.types.main = t; saveP(); $('#ctype').value = t; cells.forEach(c => { c.shown = null; drawCell(c); }); }
  function compare() {
    const opt = NAMES().filter(k => !MK[k].spreadOf).map(k => `<option value="${k}">${MK[k].name}</option>`).join('');
    const d = panel('Spread chart', `<div class="row"><select class="f2" id="sa" aria-label="First market">${opt}</select><select class="f2" id="so" aria-label="Operation"><option value="/">divided by</option><option value="-">minus</option></select><select class="f2" id="sb" aria-label="Second market">${opt}</select><button class="go" id="sgo">Show</button></div>`); $('#sa').value = GOLD; $('#sb').value = 'XAGUSD';
    $('#sgo').onclick = () => { d.close(); addSpread($('#sa').value, $('#so').value, $('#sb').value); };
  }
  async function exportData() {
    const c = cell(), d = await series(c.sym, c.tf), res = c.scripts.map(id => S.scripts.find(s => s.id === id)).filter(s => s?.res && !s.hide), cols = res.flatMap(s => s.res.plots.filter(p => !p.hide).map(p => ({ name: `${s.name}: ${p.title || 'plot'}`, data: p.data, from: s.res.from })));
    const q = v => `"${String(v).replace(/"/g, '""')}"`, rows = [['time (UTC)', 'open', 'high', 'low', 'close', 'volume', ...cols.map(x => q(x.name))].join(',')];
    d.t.forEach((t, i) => rows.push([new Date(t * 1000).toISOString(), d.o[i], d.h[i], d.l[i], d.c[i], d.v?.[i] ?? '', ...cols.map(x => { const v = x.data[i - x.from]; return v === v && v != null ? v : ''; })].join(',')));
    const a = h('a'); a.href = URL.createObjectURL(new Blob([rows.join('\n')], { type: 'text/csv' })); a.download = `${c.sym.replace('/', '-')}-${tfName(c.tf)}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
  function grid(n) { setLayout(n); setTimeout(() => cells.forEach(c => c.chart.size()), 50); }
  function layouts() {
    const L = load('hzLayouts', []);
    const d = panel('Layouts', `<h3>Charts on screen</h3><div class="row">${[1, 2, 4, 6, 8, 16].map(n => `<button class="sec" data-n="${n}">${n}</button>`).join('')}</div><label class="f" style="margin-top:10px;display:flex;gap:8px"><input type="checkbox" id="ls" ${P.sync ? 'checked' : ''}> Same market on every chart</label><h3>Saved layouts</h3>${L.map((l, i) => `<div class="item"><div><b>${esc(l.name)}</b></div><button class="sec" data-o="${i}">Open</button><button class="q" data-r="${i}">Delete</button></div>`).join('') || '<p class="note">None yet.</p>'}<div class="row"><input class="f2" id="ln" placeholder="Name this layout" aria-label="Layout name"><button class="go" id="ls2">Save current</button></div>`);
    $('#ls').onchange = e => { P.sync = e.target.checked; saveP(); };
    d.querySelectorAll('[data-n]').forEach(b => b.onclick = () => { d.close(); grid(+b.dataset.n); });
    d.querySelectorAll('[data-r]').forEach(b => b.onclick = () => { L.splice(+b.dataset.r, 1); keep('hzLayouts', L); d.close(); layouts(); });
    d.querySelectorAll('[data-o]').forEach(b => b.onclick = async () => { d.close(); const l = L[+b.dataset.o]; P.types.main = l.type; P.volume = l.volume; P.vp = l.vp; saveP(); setLayout(l.cells.length); for (let i = 0; i < l.cells.length; i++) { setActive(i); const q = l.cells[i], c = cell(); if (q.spread) addSpread(...q.spread); else c.sym = q.sym; c.tf = defineTf(q.tf); c.scripts = q.scripts.filter(id => S.scripts.some(s => s.id === id)); await drawCell(c); for (const id of c.scripts) await rerun(S.scripts.find(s => s.id === id), c).catch(() => { }); } setActive(0); });
    $('#ls2').onclick = () => { const name = $('#ln').value.trim(); if (!name) return; L.push({ name, type: typeOf(), volume: P.volume, vp: P.vp, cells: cells.map(c => ({ sym: c.sym, spread: MK[c.sym].spreadOf, tf: tfName(c.tf), scripts: c.scripts })) }); keep('hzLayouts', L); d.close(); toast('Layout saved'); };
  }

  /* ── alerts: price, moves, and any script's alertcondition. They run while this page is open. ── */
  let alerts = load('hzAlerts', []), quotes = {};
  const saveA = () => keep('hzAlerts', alerts);
  function ring(text) {
    toast(text); const log = load('hzAlertLog', []); log.unshift({ at: Date.now(), text }); keep('hzAlertLog', log.slice(0, 100));
    try { if (window.Notification?.permission === 'granted') new Notification('HazView', { body: text }); } catch { }
    try { const a = new AudioContext(), o = a.createOscillator(), g = a.createGain(); o.connect(g); g.connect(a.destination); o.frequency.value = 880; g.gain.setValueAtTime(.18, a.currentTime); g.gain.exponentialRampToValueAtTime(.001, a.currentTime + .6); o.start(); o.stop(a.currentTime + .6); setTimeout(() => a.close(), 900); } catch { }
  }
  const price = sym => priceNow(sym) || quotes[sym]?.price;
  function met(c, sym, was, now) { if (c.kind === 'above') return now >= c.value; if (c.kind === 'below') return now <= c.value; if (c.kind === 'cross') return was != null && (was - c.value) * (now - c.value) <= 0 && was !== now; if (c.kind === 'pct') { const p = quotes[sym]?.prev; return !!p && Math.abs(now / p - 1) * 100 >= c.value; } return false; }
  function checkAlerts() {
    let changed = false;
    for (const a of alerts) { if (!a.on) continue; const syms = a.sym === '*' ? Object.keys(quotes) : [a.sym]; for (const sym of syms) { const now = price(sym); if (!(now > 0)) continue; const was = (a.was ||= {})[sym]; a.was[sym] = now; if (a.conds.every(c => met(c, sym, was, now)) && !(a.fired?.[sym] && Date.now() - a.fired[sym] < (a.repeat ? 300000 : 1e15))) { (a.fired ||= {})[sym] = Date.now(); if (!a.repeat && a.sym !== '*') a.on = false; changed = true; ring(`${sym}: ${a.label} (now ${now.toFixed(MK[sym]?.dg ?? 2)})`); } } }
    if (changed) saveA();
  }
  function scriptAlerts(s, c) {
    const r = s.res, d = c.chart.d;
    if (Rep.on || !load('hzScriptAlerts', []).includes(s.id) || !r?.alerts || r.sym !== c.sym || r.tf !== c.tf || !d?.t.length) return;
    // Only the latest provider-confirmed candle is eligible. A backdated
    // indicator test, forming candle, or a result for another chart cannot ring.
    let latest = d.t.length - 1;
    while (latest >= 0 && !(Array.isArray(d.complete) ? d.complete[latest] === true : latest < d.t.length - 1)) latest--;
    if (latest < 0) return;
    const time = d.t[latest], hit = r.T.lastIndexOf(time);
    if (hit < 0 || r.confirmed?.[hit] !== true) return;
    const rung = load('hzScriptAlertRung', {});
    for (let i = 0; i < r.alerts.length; i++) {
      const a = r.alerts[i];
      if (!a.hits.includes(hit)) continue;
      const key = JSON.stringify([s.id, c.sym, c.tf, a.id ?? i, a.title]);
      if ((rung[key] || 0) >= time) continue;
      rung[key] = time;
      // Write before ringing, so tab refresh cannot repeat the same alert.
      keep('hzScriptAlertRung', rung);
      ring(`${c.sym} ${tfName(c.tf)}: ${a.messages?.[hit] || a.message || a.title} (${s.name})`);
    }
  }
  function alertsDlg() {
    const c = cell(), now = price(c.sym), log = load('hzAlertLog', []), SA = load('hzScriptAlerts', []), here = onChart().map(id => S.scripts.find(s => s.id === id)).filter(Boolean);
    const cond = (n, on) => `<div class="row"><select class="f2" id="k${n}" aria-label="Condition">${on ? '' : '<option value="">no second condition</option>'}<option value="cross">crosses</option><option value="above">is above</option><option value="below">is below</option><option value="pct">moves on the day by %</option></select><input class="f2" id="v${n}" type="number" step="any" value="${on && now ? now.toFixed(MK[c.sym].dg) : ''}" style="width:120px" aria-label="Value"></div>`;
    const d = panel('Alerts', `<h3>New alert</h3><div class="row"><select class="f2" id="as" aria-label="Market"><option value="${c.sym}">${MK[c.sym].name}</option><option value="*">Whole watchlist</option></select></div>${cond(1, true)}${cond(2, false)}<div class="row"><label><input type="checkbox" id="ar"> Repeat (at most every 5 minutes)</label><button class="go" id="aa">Create</button></div>${here.length ? `<h3>Indicator alerts</h3>${here.map(s => `<label class="item"><input type="checkbox" data-s="${s.id}" ${SA.includes(s.id) ? 'checked' : ''}> ${esc(s.name)}</label>`).join('')}` : ''}<h3>Active</h3>${alerts.filter(a => a.on).map(a => `<div class="item"><div><b>${a.sym === '*' ? 'Watchlist' : a.sym}</b> ${esc(a.label)}</div><button class="q" data-d="${a.id}">Delete</button></div>`).join('') || '<p class="note">No alerts yet.</p>'}${log.length ? `<h3>History</h3>${log.slice(0, 15).map(l => `<p class="note">${new Date(l.at).toLocaleString('en-GB')} · ${esc(l.text)}</p>`).join('')}` : ''}<p class="note">Alerts ring while this page is open. They do not expire.</p>`);
    $('#aa').onclick = () => { const conds = [1, 2].map(n => ({ kind: $('#k' + n).value, value: +$('#v' + n).value })).filter(x => x.kind && x.value > 0); if (!conds.length) return toast('Enter a value'); try { window.Notification?.requestPermission(); } catch { } const words = { cross: 'crossed', above: 'above', below: 'below', pct: 'moved %' }; alerts.push({ id: uid(), sym: $('#as').value, conds, repeat: $('#ar').checked, on: true, label: conds.map(x => words[x.kind] + ' ' + x.value).join(' and ') }); saveA(); d.close(); toast('Alert set'); };
    d.querySelectorAll('[data-d]').forEach(b => b.onclick = () => { alerts = alerts.filter(a => a.id !== b.dataset.d); saveA(); d.close(); alertsDlg(); });
    d.querySelectorAll('[data-s]').forEach(b => b.onchange = () => { const set = new Set(load('hzScriptAlerts', [])); b.checked ? set.add(b.dataset.s) : set.delete(b.dataset.s); keep('hzScriptAlerts', [...set]); try { window.Notification?.requestPermission(); } catch { } });
  }

  /* ── watchlist ── */
  function markets(){
    const dlgEl=panel('Markets',`<input class="f2" id="hvFind" type="search" aria-label="Search markets" placeholder="Search symbol or market" style="width:100%">
      <div id="hvList" style="max-height:60dvh;overflow:auto;font-variant-numeric:tabular-nums"></div>
      <p id="hvEmpty" hidden>No matching markets</p>`);
    const list=$('#hvList'), search=$('#hvFind'), liveQuotes={}, sockets=[];
    const icons={XAUUSD:'Au',XAGUSD:'Ag',EURUSD:'🇪🇺',GBPUSD:'🇬🇧',USDJPY:'🇯🇵',BTCUSD:'₿',ETHUSD:'Ξ',DXY:'$',USOIL:'Oil',GER40:'40',UK100:'100',NAS100:'NQ',SPX500:'500',US30:'30',US2000:'2K'};
    const keys=NAMES().filter(k=>!MK[k].spreadOf && Object.hasOwn(icons,k));
    const rows=keys.map(k=>{
      const b=h('button','',`${logo(k)}
        <span style="flex:1;text-align:left"><strong>${esc(k)}</strong><br><small>${esc(MK[k].name)}</small></span>
        <span style="text-align:right"><strong></strong><br><small></small><br><small></small></span>`);
      b.style.cssText='width:100%;display:flex;align-items:center;gap:9px;background:transparent;color:inherit;border:0;border-bottom:1px solid var(--ln);padding:8px 1px;cursor:pointer;font-size:14px';
      b.onclick=()=>{dlgEl.close();openMarket(k);};
      list.append(b);
      return {k,b,fields:b.lastElementChild.querySelectorAll('strong,small')};
    });
    search.oninput=()=>{
      const term=search.value.toLowerCase().replace(/[ /]/g,'');
      let count=0;
      for(const {k,b} of rows){
        const match=(k+MK[k].name).toLowerCase().replace(/ /g,'').includes(term);
        b.style.display=match?'flex':'none';if(match)count++;
      }
      $('#hvEmpty').hidden=!!count;
    };
    const paint=()=>{
      const now=Date.now()/1000;
      for(const {k,fields:[value,delta,status]} of rows){
        const q=quotes[k], tick=liveQuotes[k], live=tick && now-tick.timestamp<=15 && tick.timestamp<=now+2;
        const px=live?tick.price:q?.price, valid=Number.isFinite(px)&&px>0;
        const fmt=n=>n.toLocaleString('en-GB',{minimumFractionDigits:MK[k].dg,maximumFractionDigits:MK[k].dg});
        value.textContent=valid?fmt(px):'—';
        const diff=valid && q?.prev>0?px-q.prev:null;
        const sign=diff>0?'+':'';
        delta.textContent=diff==null?'':sign+fmt(diff)+'  '+sign+(100*diff/q.prev).toFixed(2)+'%';
        delta.style.color=!diff?'inherit':diff>0?'#079c80':'#e04755';
        status.textContent=live?'Live':valid&&Number.isFinite(q.time)?(now-q.time>360?'Stale · ':'5m · ')+new Date(q.time*1000).toISOString().slice(5,16).replace('T',' '):'Unavailable';
      }
    };
    function disconnect(){for(const s of sockets.splice(0))s.close();}
    function connect(){
      disconnect();
      if(document.hidden || !dlgEl.open || !list.isConnected)return;
      pollQuotes().catch(()=>{});
      const symbols=keys.filter(k=>k!=='DXY');
      for(let i=0;i<symbols.length;i+=8){
        const batch=symbols.slice(i,i+8);
        const socket=new EventSource('/api/live-stream?syms='+batch.join(','));
        sockets.push(socket);
        socket.onmessage=e=>{
          try{
            const q=JSON.parse(e.data);
            if(batch.includes(q.sym)&&q.source==='OANDA'&&Number.isFinite(q.price)&&q.price>0&&Number.isFinite(q.timestamp)&&q.timestamp<=Date.now()/1000+2&&q.timestamp>=(liveQuotes[q.sym]?.timestamp||0))liveQuotes[q.sym]=q;
          }catch{}
        };
      }
    }
    const timer=setInterval(()=>{
      if(!list.isConnected||!dlgEl.open){stop();return;}
      if(!document.hidden)paint();
    },500);
    function stop(){disconnect();clearInterval(timer);document.removeEventListener('visibilitychange',connect);dlgEl.removeEventListener('close',stop);}
    dlgEl.addEventListener('close',stop);
    document.addEventListener('visibilitychange',connect);
    paint();connect();
  }
  /* Round logo badges for the watchlist. Drawn in CSS so they work offline. Pairs show both currencies. */
  const LOGO = {
    XAUUSD: [['#d9b45b', '#3a2c07', 'Au']], XAGUSD: [['#c5ccd6', '#2b3340', 'Ag']], USOIL: [['#1d2733', '#e8eaf0', '🛢']],
    NAS100: [['#1b6ef3', '#fff', 'N']], SPX500: [['#d6283b', '#fff', 'S&P']], US30: [['#12306b', '#fff', 'DJ']], US2000: [['#0f8f84', '#fff', 'R']],
    GER40: [['linear-gradient(#111 33%,#dd0000 33% 66%,#ffce00 66%)', '#fff', '']], UK100: [['#1c2a5e', '#fff', 'UK']],
    DXY: [['#2f8f55', '#fff', '$']], EURUSD: [['#1f4fbf', '#ffd400', '€'], ['#2f8f55', '#fff', '$']], GBPUSD: [['#c8102e', '#fff', '£'], ['#2f8f55', '#fff', '$']],
    USDJPY: [['#2f8f55', '#fff', '$'], ['#f4f4f4', '#bc002d', '¥']], BTCUSD: [['#f7931a', '#fff', '₿']], ETHUSD: [['#5a6bd8', '#fff', 'Ξ']]
  };
  const logo = k => `<span class="lgw">${(LOGO[k] || [['#3a4150', '#fff', k.slice(0, 2)]]).map(([bg, fg, t]) => `<i class="lg" style="background:${bg};color:${fg}">${t}</i>`).join('')}</span>`;
  function watchlist() {
    const el = $('#wl'); if (!el || el.hidden) return;
    el.querySelector('tbody').innerHTML = NAMES().filter(k => !MK[k].spreadOf).map(k => { const q = quotes[k], ch = q?.prev ? (q.price / q.prev - 1) * 100 : null, d = MK[k].dg, diff = q?.prev ? q.price - q.prev : null, sg = diff > 0 ? '+' : ''; return `<tr data-s="${k}" tabindex="0" class="${cell()?.sym === k ? 'on' : ''}"><td colspan="3"><div class="wr">${logo(k)}<span class="wn"><b>${k}</b><small>${MK[k].name}</small></span><span class="wp"><b>${q ? q.price.toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d }) : '…'}</b><small class="${sgn(ch)}">${diff == null ? '' : sg + diff.toFixed(d) + '  ' + sg + ch.toFixed(2) + '%'}</small></span></div></td></tr>`; }).join('');
    el.querySelectorAll('[data-s]').forEach(r => r.onclick = () => { openMarket(r.dataset.s); if (innerWidth < 861) toggleWatch(false); });
  }
  async function openMarket(k) { if (innerWidth < 861) view('chart'); if (P.sync && cells.length > 1) { for (let i = 0; i < cells.length; i++) { setActive(i); await setSym(k).catch(e => toast(e.message)); } setActive(0); } else await setSym(k).catch(e => toast(e.message)); watchlist(); }
  async function pollQuotes() { if (document.hidden) return; const r = await fetch('quotes'); if (!r.ok) return; quotes = await r.json(); watchlist(); checkAlerts(); }
  function toggleWatch(v) { const wl = $('#wl'); P.watch = v ?? wl.hidden; saveP(); wl.hidden = !P.watch; watchlist(); setTimeout(() => cells.forEach(c => c.chart.size()), 50); }

  /* ── screeners ── */
  const rsi = (c, n = 14) => { let u = 0, dn = 0; for (let i = 1; i < c.length; i++) { const d = c[i] - c[i - 1], g = Math.max(d, 0), l = Math.max(-d, 0); if (i <= n) { u += g / n; dn += l / n; } else { u = (u * (n - 1) + g) / n; dn = (dn * (n - 1) + l) / n; } } return dn ? 100 - 100 / (1 + u / dn) : 100; };
  const avg = a => a.reduce((s, v) => s + v, 0) / a.length;
  function screener() {
    const d = panel('Screener', `<div class="row"><button class="go" id="sm">Scan markets</button><button class="sec" id="sp">Run my script on every market</button></div><div id="so2" style="overflow:auto"></div>`);
    const names = NAMES().filter(k => !MK[k].spreadOf), out = () => $('#so2');
    const table = (head, rows) => `<table class="t"><thead><tr>${head.map(x => `<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table>`;
    const wire = () => out().querySelectorAll('[data-s]').forEach(r => r.onclick = () => { d.close(); openMarket(r.dataset.s); });
    $('#sm').onclick = async () => { out().innerHTML = '<p class="note">Scanning…</p>'; const rows = []; for (const k of names) { try { const q = await raw(k, 1440), c = q.c.slice(-200), n = c.length, last = c[n - 1], trend = last > avg(c.slice(-50)) ? (avg(c.slice(-20)) > avg(c.slice(-50)) ? 'Up' : 'Mixed') : (avg(c.slice(-20)) < avg(c.slice(-50)) ? 'Down' : 'Mixed'); const bt = await fetch(`/api/chart-trades?sym=${k}`).then(r => r.ok ? r.json() : null).then(j => j?.trades || []).catch(() => []), open = bt.find(t => !t.closed_at), bot = open ? `${open.side === 'BUY' ? 'Buy' : 'Sell'} open` : bt.length ? `${bt.length} trades` : ''; rows.push({ k, bot, day: (last / c[n - 2] - 1) * 100, week: (last / c[n - 6] - 1) * 100, month: (last / c[n - 22] - 1) * 100, rsi: rsi(c), trend }); } catch { } } rows.sort((a, b) => b.day - a.day); const pc = v => `<td class="${sgn(v)}">${v.toFixed(2)}%</td>`; out().innerHTML = table(['Market', 'Day', 'Week', 'Month', 'RSI 14', 'Trend', 'Hazway Auto'], rows.map(r => `<tr data-s="${r.k}"><td>${MK[r.k].name}</td>${pc(r.day)}${pc(r.week)}${pc(r.month)}<td>${r.rsi.toFixed(0)}</td><td>${r.trend}</td><td>${r.bot}</td></tr>`)); wire(); };
    $('#sp').onclick = async () => { const s = S.scripts.find(x => x.id === S.sel) || S.scripts.find(x => onChart().includes(x.id)); if (!s) return out().innerHTML = '<p class="note">Add an indicator to the chart first.</p>'; const tf = Math.max(15, Math.round(cell().tf)), rows = []; for (const k of names) { out().innerHTML = `<p class="note">Running ${esc(s.name)} on ${MK[k].name}…</p>`; try { const r = await runCode(s.code, tf, { sym: k, params: s.params, bars: 1500 }), last = r.T.length - 1, vals = r.plots.filter(p => !p.hide).slice(0, 3).map(p => { const v = p.data[last]; return v === v && v != null ? (+v).toFixed(MK[k].dg) : 'no value'; }), sig = r.alerts.filter(a => a.hits.some(i => i >= last - 2)).map(a => a.title).concat(r.bt?.trades.some(t => t.i >= last - 2) ? ['New trade'] : []); rows.push(`<tr data-s="${k}"><td>${MK[k].name}</td><td>${vals.join(' / ')}</td><td>${esc(sig.join(', ')) || 'none'}</td></tr>`); } catch (e) { rows.push(`<tr><td>${MK[k].name}</td><td colspan="2">${esc(e.message)}</td></tr>`); } } out().innerHTML = `<p class="note">${esc(s.name)} on ${tfName(tf)}. Signals are from the last three candles.</p>` + table(['Market', 'Latest values', 'Signals'], rows); wire(); };
  }

  /* ── theme, bottom panel, toolbars ── */
  const THEMES = { dark: { bg: '#000000', grid: '#151515', ink: '#d1d4dc', mute: '#787b86', up: '#089981', dn: '#f23645', cu: '#2962ff', cd: '#000000', wu: '#2962ff', bu: '#2962ff', wd: '#b2b5be', bd: '#b2b5be', gold: '#2962ff', line: '#242424', me: '#2962ff', ai: '#ab47bc' }, light: { bg: '#ffffff', grid: '#eef0f4', ink: '#131722', mute: '#6a6d78', up: '#2962ff', dn: '#131722', gold: '#2962ff', line: '#e0e3eb', me: '#2962ff', ai: '#8e24aa' } };
  const nextMode=()=>P.theme==='dark'?'light':'dark';
  const toggleMode=()=>theme(nextMode());
  function theme(name) { P.theme = THEMES[name] ? name : 'dark'; saveP(); document.documentElement.dataset.theme = P.theme; applyColours();
  }
  /* ── candle and background colours, as the person picked them ── */
  const BASE_O = { ...O }; const lum = hex => { const n = parseInt(hex.slice(1, 7), 16); return (.299 * (n >> 16) + .587 * (n >> 8 & 255) + .114 * (n & 255)) / 255; };
  function applyColours() {
    const own = Object.fromEntries(Object.entries(P.colors || {}).filter(([, v]) => /^#[0-9a-f]{6}([0-9a-f]{2})?$/i.test(v)));
    Object.assign(O, BASE_O, P.opt || {}); if (P.grid === false) O.gridV = O.gridH = false;
    Object.assign(K, { cu: null, cd: null, wu: null, wd: null, bu: null, bd: null, bg2: null, cross: null, gridV: null, gridH: null }, THEMES[P.theme], own);
    // Candles default to blue and black (black ones get a light outline so they show on a black chart). Colours you pick replace them.
    if (own.up) { K.cu = own.up; K.wu = K.bu = null; } if (own.dn) { K.cd = own.dn; K.wd = K.bd = null; }
    if (own.bg) Object.assign(K, lum(own.bg) > .55 ? { ink: '#131722', mute: '#5c606b', grid: own.grid || '#00000014' } : { ink: '#d6d8de', mute: '#8b8f9a', grid: own.grid || '#ffffff12' });
    cells.forEach(c => c.chart.paint());
  }
  const PRESETS = { 'HazView': {}, 'TradingView': { bg: '#131722', up: '#089981', dn: '#f23645' }, 'Pure black': { bg: '#000000', up: '#00e676', dn: '#ff1744' }, 'Blue and white': { bg: '#0e1420', up: '#2962ff', dn: '#e8eaf0' }, 'Gold': { bg: '#101010', up: '#d9b45b', dn: '#6f7480' }, 'Paper': { bg: '#ffffff', up: '#089981', dn: '#f23645' } };
  function openTray(v) { const mobile = innerWidth < 861; const open = v ?? (mobile ? document.body.dataset.v !== 'tray' : document.body.classList.contains('notray')); document.body.classList.toggle('notray', !open); if (mobile) view(open ? 'tray' : 'chart'); setTimeout(() => cells.forEach(c => c.chart.size()), 50); }
  /* Simple view: one tap strips the chart to what matters before a trade: candles, the few nearest levels and zones, and the call markers.
     It remembers what was on so the second tap puts everything back exactly as it was. */
  const SIMPLE_PARAMS = { 'Fib from the last range': false, 'Blue inefficiency zones (FVG)': false, 'Key levels each side of price': 2, 'Key zones each side of price': 1, 'Show only the key levels and zones near price (off = show everything)': true };
  async function simpleView(want) {
    const on = want ?? !P.simple; if (on === !!P.simple) { toast(on ? 'Simple view is already on' : 'Full view is already on'); return; }
    const sdp = () => S.scripts.filter(s => /Hazway SDP Plus/i.test(s.name) && cells.some(c => c.scripts.includes(s.id)));
    if (on) {
      P.simple = { volume: P.volume, vp: P.vp, patterns: P.patterns, research: P.algorithmResearchMarks, skipped: P.skippedMarks, replay: P.replayMarks, params: {} };
      P.volume = false; P.vp = ''; P.patterns = false; P.algorithmResearchMarks = false; P.skippedMarks = false; P.replayMarks = false;
      for (const s of sdp()) { P.simple.params[s.id] = s.params ? JSON.parse(JSON.stringify(s.params)) : null; s.params = { ...(s.params || {}), ...SIMPLE_PARAMS }; }
    } else {
      const o = P.simple; P.volume = o.volume; P.vp = o.vp; P.patterns = o.patterns; P.algorithmResearchMarks = o.research; P.skippedMarks = o.skipped; P.replayMarks = o.replay;
      for (const s of sdp()) { if (s.id in o.params) s.params = o.params[s.id] || undefined; else if (s.params) { const q = { ...s.params }; for (const k in SIMPLE_PARAMS) delete q[k]; s.params = Object.keys(q).length ? q : undefined; } }
      P.simple = null;
    }
    saveP(); cells.forEach(c => c.chart.paint());
    toast(on ? 'Simple view: candles, nearest levels and zones, and call markers only' : 'Full view back on');
    for (const s of sdp()) { try { await attach(s); } catch (e) { toast(e.message); } }
    cells.forEach(c => c.chart.paint());
  }
  window.HzZones = () => SCANNER_ZONES;
  window.HzZoneContext = () => ({zones:SCANNER_ZONES,checkedAt:ZONES_CHECKED_AT});
  window.HzSimple = { on: () => !!P.simple, params: SIMPLE_PARAMS, toggle: simpleView, state: () => ({ simple: !!P.simple, volume: P.volume }) };
  function quantChat(v) { S.set.nochat = v != null ? !v : !S.set.nochat; document.body.classList.toggle('nochat', !!S.set.nochat); save('set'); if (innerWidth < 861) view(S.set.nochat ? 'chart' : 'chat'); setTimeout(() => cells.forEach(c => c.chart.size()), 50); }

  const ICON = { clear: 'M4 6h16M9 6V4h6v2M7 6l1 14h8l1-14M10 10v6M14 10v6M3 3l18 18', abcd: 'M3 18l5-11 4 7 4-9 5 13', redo: 'M15 7l5 5-5 5M20 12H10a5 5 0 00-5 5', cursor: 'M6 3l12 9-6 1-3 6z', trend: 'M4 19L19 5M4 19h.1M19 5h.1', hline: 'M3 12h18M12 12h.1', fib: 'M4 5h16M4 10h16M4 14h16M4 19h16', rect: 'M4 6h16v12H4z', text: 'M5 5h14M12 5v14', long: 'M4 4h16v7H4zM4 13h16v7H4z', measure: 'M3 17L17 3l4 4L7 21zM7 13l2 2M11 9l2 2', magnet: 'M6 4v8a6 6 0 0012 0V4M6 8h4M14 8h4', lock: 'M6 11h12v9H6zM9 11V8a3 3 0 016 0v3', eye: 'M2 12s4-6 10-6 10 6 10 6-4 6-10 6S2 12 2 12zM12 10v4', trash: 'M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13', undo: 'M9 7L4 12l5 5M4 12h10a5 5 0 015 5' };
  const svg = k => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON[k]}"/></svg>`;
  function toolbar() {
    const bar = h('nav', '', ''); bar.id = 'tools'; bar.setAttribute('aria-label', 'Drawing tools');
    const groups = [['cursor', 'Cursor'], ['trend', 'Lines'], ['fib', 'Fibonacci'], ['abcd', 'Patterns'], ['rect', 'Shapes'], ['text', 'Text'], ['long', 'Trades and measuring']];
    bar.innerHTML = groups.map(([k, g]) => `<button data-g="${g}" title="${g}" aria-label="${g}">${svg(k)}</button>`).join('') + '<i></i>' + [['magnet', 'Snap to candles'], ['lock', 'Lock drawings'], ['eye', 'Hide drawings'], ['undo', 'Undo'], ['redo', 'Redo'], ['trash', 'Remove all drawings'], ['clear', 'Clear the whole chart: indicators, drawings and overlays']].map(([k, t]) => `<button data-t="${k}" title="${t}" aria-label="${t}">${svg(k)}</button>`).join('');
    bar.querySelectorAll('[data-g]').forEach(b => b.onclick = e => { e.stopPropagation(); if (b.dataset.g === 'Cursor') return Draw.pick(null); const items = Object.entries(Draw.TOOLS).filter(([, v]) => v[2] === b.dataset.g).map(([k, v]) => [v[0], () => Draw.pick(k)]); if (b.dataset.g === 'Trades and measuring') items.push(['Eraser', () => Draw.pick('eraser')]); items.push(['All tools and favourites', () => More.allTools()]); pop(b, items); });
    bar.querySelectorAll('[data-t]').forEach(b => b.onclick = () => { const k = b.dataset.t; if (k === 'magnet') Draw.toggle('magnet'); if (k === 'lock') Draw.toggle('lock'); if (k === 'eye') Draw.toggle('hide'); if (k === 'undo') Draw.undo(); if (k === 'redo') Draw.redo(); if (k === 'trash' && Draw.count(cell().sym) && confirm(`Remove all ${Draw.count(cell().sym)} drawings on ${MK[cell().sym].name}?`)) clearDrawings(); if (k === 'clear') clearChart().then(m => toast(m + ' Undo brings it back.')); });
    const sync = () => { const s = Draw.st; bar.querySelector('[data-t=magnet]').classList.toggle('on', s.magnet); bar.querySelector('[data-t=lock]').classList.toggle('on', s.lock); bar.querySelector('[data-t=eye]').classList.toggle('on', s.hide); bar.querySelectorAll('[data-g]').forEach(b => b.classList.toggle('on', s.tool ? (Draw.TOOLS[s.tool]?.[2] || 'Trades and measuring') === b.dataset.g : b.dataset.g === 'Cursor')); };
    Draw.onChange(sync); $('#work').prepend(bar); sync();
  }
  /* ── header, bottom bar and symbol search ── */
  const G = { code: 'M9 7l-5 5 5 5M15 7l5 5-5 5', full: 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5', home: 'M4 11l8-7 8 7M6 10v10h12V10M10 20v-6h4v6', compare: 'M12 5v14M5 12h14', tree: 'M4 6h16M8 12h12M8 18h12', camera: 'M4 8h3l2-3h6l2 3h3v11H4zM12 10a3.5 3.5 0 100 7 3.5 3.5 0 000-7z', cog: 'M12 9a3 3 0 100 6 3 3 0 000-6zM19.4 13.5l1.6 1.2-2 3.4-1.9-.8a7.600 7.6 0 01-2.6 1.5L14.200 21h-4.4l-.3-2.2a7.6 7.6 0 01-2.6-1.5l-1.9.8-2-3.4 1.6-1.2a7.6 7.6 0 010-3L3 9.3l2-3.4 1.9.8a7.6 7.6 0 012.6-1.5L9.8 3h4.4l.3 2.2a7.6 7.6 0 012.6 1.5l1.9-.8 2 3.4-1.6 1.2a7.6 7.6 0 010 3z', bot: 'M7 8h10a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2zM12 4v4M9.5 13.5h.01M14.5 13.5h.01M3 13v2M21 13v2', search: 'M11 4a7 7 0 100 14 7 7 0 000-14zM16.5 16.5L21 21', fx: 'M4 19c3 0 3-14 7-14M5 11h6M13 11l6 8M19 11l-6 8', alert: 'M12 8v5l3 2M12 5a8 8 0 100 16 8 8 0 000-16zM4 6l3-3M20 6l-3-3', replay: 'M11 7L5 12l6 5zM19 7l-6 5 6 5z', layout: 'M4 4h16v16H4zM12 4v16M12 12h8', scan: 'M4 5h16l-6 7v6l-4 2v-8z', hist: 'M12 4c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3zM4 7v10c0 1.7 3.6 3 8 3s8-1.3 8-3V7M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3', list: 'M8 6h12M8 12h12M8 18h12M4 6h.1M4 12h.1M4 18h.1', spark: 'M12 3l2.2 6.8L21 12l-6.8 2.2L12 21l-2.2-6.8L3 12l6.8-2.2z', more: 'M5 12h.1M12 12h.1M19 12h.1', candles: 'M7 3v4M7 17v4M4.5 7h5v10h-5zM17 5v3M17 15v4M14.5 8h5v7h-5z', chev: 'M7 10l5 5 5-5', pencil: 'M4 20l1-4L16 5l3 3L8 19zM14 7l3 3', gear: 'M12 9a3 3 0 100 6 3 3 0 000-6zM12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1', mic: 'M12 4a2.5 2.5 0 012.5 2.5v5a2.5 2.5 0 01-5 0v-5A2.5 2.5 0 0112 4zM6 11a6 6 0 0012 0M12 17v4' };
  const ic = k => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${G[k]}"/></svg>`;
  const mk = (icon, label, fn, id, cls = '') => { const b = h('button', 'hb ' + cls, ic(icon) + (label ? `<span>${label}</span>` : '')); if (id) b.id = id; b.title = b.ariaLabel = label || id; if (fn) b.onclick = fn; return b; };
  const sep = () => h('i', 'sep');
  const moreItems = () => [
    ...(innerWidth>=861 ? [[P.theme==='dark'?'Light mode':'Dark mode',toggleMode],['Markets',markets],['Text chat',()=>quantChat(true)]] : []),
    ['Trading coach', () => Coach.open()], ['Lot size calculator', () => Coach.open('lots')],
    ['Pine editor', () => Editor.open()], ['Full screen', fullScreen],
    innerWidth < 1081 ? ['Bot trades', botDlg] : null, innerWidth < 861 ? ['Alerts', alertsDlg] : null, innerWidth < 1081 ? ['Screener', screener] : null, innerWidth < 861 ? ['Layouts', layouts] : null, innerWidth < 861 ? ['Replay', () => $('#replayBtn').click()] : null, innerWidth < 861 ? ['Watchlist', () => toggleWatch()] : null, ['Gold call markers', markersDlg], ['Visible range stats', rangeStats], ['Load older history', historyMenu],
    ['Quote liquidity heatmap: '+(window.QuoteHeatmap?.on()?'On':'Off')+' (tap to change)',()=>window.QuoteHeatmap?.toggle()],
    ['Footprint: ' + (Footprint.on() ? 'On' : 'Off') + ' (tap to change)', () => Footprint.toggle()],
    ['Playbook: ' + ({ off: 'Off', scalp: 'Scalp', swing: 'Swing' }[Playbook.mode()]) + ' (tap to change)', () => { const o = ['off', 'scalp', 'swing']; Playbook.set(o[(o.indexOf(Playbook.mode()) + 1) % 3]); }], [P.simple ? 'Full view (show everything)' : 'Simple view (less clutter)', () => simpleView()], ['Order flow', () => { openTray(true); tab('flow'); }], ['Chart settings', () => Pro.settings()], ['Save a picture of the chart', () => Pro.snapshot()], [P.volume ? 'Hide volume' : 'Show volume', () => { P.volume = !P.volume; saveP(); cells.forEach(c => c.chart.paint()); }], ['Volume profile: visible range', () => setVp('visible')], ['Volume profile: each day', () => setVp('session')], ['Time price opportunity (TPO)', () => setVp('tpo')], P.vp ? ['Turn profile off', () => setVp('')] : null, [P.patterns ? 'Turn chart patterns off' : 'Auto chart patterns', () => { P.patterns = !P.patterns; saveP(); cells.forEach(c => c.chart.paint()); }], ...More.items(), ['Spread chart', compare], ['Back to Hazway Auto', () => openHazwayWorkspace('live')], ['Download chart data', () => exportData().catch(x => toast(x.message))], ['Long and short levels', () => $('#bothNow').click()], [(innerWidth < 861 ? document.body.dataset.v !== 'tray' : document.body.classList.contains('notray')) ? 'Show Pine editor and tester' : 'Hide Pine editor and tester', () => openTray()], ['Testing settings', () => $('#setBtn').click()], ['Full screen', () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen?.()]];
  const chartTypeDlg = () => Pro.settings('symbol');
  function symbolSearch(first) {
    const d = panel('Symbol search', '<input id="symq" placeholder="Market or command, for example bot trades" aria-label="Search markets and commands" autocomplete="off"><div id="symr"></div>');
    const ACTS = [['Trading coach', 'Plan, practise, journal and learn', () => Coach.open()], ['Lot size calculator', 'Calculate lot size from risk and stop', () => Coach.open('lots')], ['Bot trades', 'Put Hazway Auto trades on the chart', showBot], ['Pine editor', 'Create and edit indicators and strategies', () => Editor.open()], ['New indicator', 'Start a blank indicator', () => Editor.create('indicator')], ['New strategy', 'Start a strategy you can test', () => Editor.create('strategy')], ['Indicators', 'Add one to the chart', indicators], ['Screener', 'Every market side by side', screener], ['Alerts', 'Price alerts', alertsDlg], ['Compare', 'Another market on the same chart', () => More.compare()], ['Chart settings', 'Colours and style', () => Pro.settings()], ['Full screen', 'HazView on its own', fullScreen]];
    const paint = () => {
      const q = $('#symq').value.toLowerCase().trim(), acts = q ? ACTS.filter(a => a[0].toLowerCase().includes(q)) : [];
      const marks = NAMES().filter(k => (k + ' ' + MK[k].name).toLowerCase().includes(q));
      const cmd = q && !acts.length && !marks.length && window.TVCmd(q, true);
      $('#symr').innerHTML = acts.map(a => `<button class="symrow" data-a2="${ACTS.indexOf(a)}"><b>${a[0]}</b><span>${a[1]}</span></button>`).join('') + (cmd ? `<button class="symrow" data-cmd><b>Do it</b><span>${esc(q)}</span></button>` : '') + marks.map(k => `<button class="symrow" data-k="${k}"><b>${k}</b><span>${MK[k].name}</span></button>`).join('') || '<p class="note">No market or command matches that.</p>';
      $('#symr').querySelectorAll('[data-k]').forEach(b => b.onclick = () => { d.close(); openMarket(b.dataset.k); });
      $('#symr').querySelectorAll('[data-a2]').forEach(b => b.onclick = () => { d.close(); ACTS[+b.dataset.a2][2](); });
      $('#symr').querySelector('[data-cmd]')?.addEventListener('click', () => { d.close(); window.TVCmd(q); });
    };
    $('#symq').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('#symr button')?.click(); } };
    $('#symq').oninput = paint; if (typeof first === 'string') $('#symq').value = first; paint(); if (innerWidth >= 861) $('#symq').focus();
  }
  function mobileActions(anchor) {
    const buckets = new Map(['Chart','Analysis','History & replay','Workspace'].map(title => [title, []]));
    const seen = new Set();
    for (const item of moreItems().filter(Boolean)) {
      const name = item[0];
      if (name === 'Full screen' && seen.has(name)) continue;
      seen.add(name);
      const group = /history|replay|testing|tester/i.test(name) ? 'History & replay'
        : /theme|layout|chart settings|full screen|picture|simple view|full view|playbook|footprint|heatmap|order flow/i.test(name) ? 'Chart'
        : /visible range|volume|profile|patterns|spread chart|opportunity|levels|screener/i.test(name) ? 'Analysis' : 'Workspace';
      buckets.get(group).push(item);
    }
    buckets.get('Chart').unshift(['Chart type', chartTypeDlg]);
    buckets.get('Workspace').push(['About HazView', () => $('#brand').click()]);
    const menu = () => pop(anchor, [
      [P.theme==='dark'?'Light mode':'Dark mode',toggleMode], ['Markets',markets],
      ['Trading coach',()=>Coach.open()], ['Lot size calculator',()=>Coach.open('lots')], ['Bot trades',botDlg], ['Gold call markers',markersDlg], ['Alerts',alertsDlg], ['Text chat',()=>quantChat(true)], ['Order flow',()=>{openTray(true);tab('flow')}], ['Tests',()=>openTray(true)],
      ...Array.from(buckets, ([title,items]) => [title+' ›', () => pop(anchor, [
        ['‹ Back',menu], ...items.filter(([name])=>!['Trading coach','Lot size calculator','Bot trades','Alerts'].includes(name))
      ])])
    ]);
    menu();
  }
  function startJarvis(event) {
    // Keep the original tap for WebKit microphone permission. Bypass
    // the generic mobile tab handler, which would reopen the chat pane.
    event.stopPropagation();
    if(innerWidth<861){
      const watch=$('#wl');
      if(watch)watch.hidden=true;
      document.body.classList.remove('drawing');
      $('#penBtn')?.setAttribute('aria-pressed','false');
      view('chart');
    }
    // open() is idempotent. Only the explicit end-call action hangs up.
    Voice.open();
  }
  function header() {
    const top = $('#top'), tools = $('#top .tools');
    $('#ctype').innerHTML = Types.LIST.map(([v, n]) => `<option value="${v}">${n}</option>`).join(''); $('#ctype').value = typeOf(); $('#ctype').onchange = e => chartType(e.target.value);
    $('#layout').hidden = true; $('#showChat').style.display = 'none'; $('#sym').hidden = true;
    const logo=document.querySelector('#brand svg');
    logo?.querySelector('rect')?.setAttribute('fill','#171b22');
    document.querySelectorAll('#brand svg, #boot svg, #hvAway svg').forEach(svg=>svg.querySelectorAll('path').forEach((p,i)=>p.setAttribute('fill',i ? THEMES.light.up : '#fff')));
    const symb = mk('search', 'XAUUSD', () => symbolSearch(), 'symBtn'); $('#brand').after(symb, sep());
    $('#tfs').after(mk('chev', '', intervals, 'moreTf'), sep(), mk('candles', '', chartTypeDlg, 'typeBtn'), mk('fx', 'Indicators', indicators, 'indBtn'), mk('compare', 'Compare', () => More.compare(), 'cmpBtn', 'desk'), mk('alert', 'Alert', alertsDlg, 'alBtn', 'desk'), mk('code', 'Pine editor', () => Editor.open(), 'peBtn', 'desk'), mk('replay', 'Replay', () => $('#replayBtn').click(), 'rpBtn', 'desk'), mk('layout', 'Layout', layouts, 'layBtn', 'desk'), mk('pencil', 'Draw', () => { const show = document.body.dataset.v !== 'chart' || !document.body.classList.contains('drawing'); view('chart'); document.body.classList.toggle('drawing', show); $('#penBtn').setAttribute('aria-pressed', String(show)); }, 'penBtn', 'phone'));
    tools.prepend(mk('bot', 'Bot trades', botDlg, 'botBtn', 'desk'), mk('hist', 'History', historyMenu, 'histBtn', 'desk'), mk('scan', 'Screener', screener, 'scanBtn', 'desk'), mk('list', '', () => toggleWatch(), 'wlBtn', 'desk'));
    $('#callBtn').innerHTML = ic('mic'); $('#callBtn').className = 'hb'; $('#callBtn').title = 'Talk to Jarvis'; $('#callBtn').ariaLabel = 'Talk to Jarvis';
    tools.append(mk('full', '', () => fullScreen(), 'fsBtn', 'desk'), mk('camera', '', () => Pro.snapshot(), 'shotBtn', 'desk'), mk('cog', '', () => Pro.settings(), 'cfgBtn', 'desk'), $('#callBtn'), mk('more', 'More', e => { e.stopPropagation(); if (innerWidth < 861) mobileActions(e.currentTarget); else pop(e.currentTarget, moreItems()); }, 'dotBtn'), mk('home', 'Hazway Auto', () => { location.href = '/scanner'; }, 'homeBtn', 'desk'), mk('mic', 'Jarvis', startJarvis, 'quantBtn', 'desk accent'));
    ['#replayBtn', '#setBtn', '#dataBtn', '#bothNow'].forEach(q => $(q).style.display = 'none');
    const wl = h('aside', '', '<h3>Watchlist</h3><table><thead><tr><th>Symbol</th><th>Last</th><th>Chg%</th></tr></thead><tbody></tbody></table>'); wl.id = 'wl'; wl.hidden = !P.watch || innerWidth < 1100; $('#work').append(wl);
    const foot = h('footer', '', RANGES.map(([k]) => `<button data-r="${k}">${k}</button>`).join('') + '<button id="goDate">Go to date</button><span class="grow"></span><span id="hstat" role="status"></span><span id="lstat"><i></i><b>Connecting</b></span><time id="clock"></time>'); foot.id = 'foot'; const build = $('#buildVersion'); if (build) { const badge = build.cloneNode(true); badge.removeAttribute('id'); foot.append(badge); } $('#desk').append(foot);
    foot.querySelectorAll('[data-r]').forEach(b => b.onclick = () => { foot.querySelectorAll('[data-r]').forEach(x => x.setAttribute('aria-pressed', x === b)); setRange(b.dataset.r).catch(e => toast(e.message)); });
    document.fonts?.load('12px HV').then(() => cells.forEach(c => c.chart.paint())).catch(() => { });
    const rangeButton = h('button','phone','Range ⌄');
    rangeButton.id = 'mobileRange';
    rangeButton.onclick = e => {
      e.stopPropagation();
      pop(rangeButton, Array.from(foot.querySelectorAll('[data-r]'), b => [b.textContent, () => b.click()]));
    };
    foot.prepend(rangeButton);
    $('#goDate').onclick = () => { const d = panel('Go to date', '<input id="gd" type="date" min="2003-05-05" aria-label="Date"><div class="row"><button class="go" id="gdgo">Go</button></div>'); $('#gdgo').onclick = () => { const t = Date.parse($('#gd').value) / 1000; if (!t) return; d.close(); goTo(t).catch(e => toast(e.message)); }; };
    const nav = $('#mob');
    if(nav && !$('#hvMarkets')){
      nav.querySelector('[data-v=tray]')?.remove();
      const chat=nav.querySelector('[data-v=chat]');
      chat.textContent='Jarvis';
      chat.onclick=startJarvis;
      chat.title='Start Jarvis call';
      const makeTab=(id,label,action)=>{
        const button=h('button','',label);
        button.id=id; button.type='button'; button.onclick=action;
        return button;
      };
      nav.prepend(makeTab('hvMarkets','Markets',markets),nav.querySelector('[data-v=chart]'),chat,
        makeTab('hvHistory','History',botDlg),makeTab('hvSettings','Settings',()=>Pro.settings()));
    }
    const TIPS = { symBtn: 'Change market', moreTf: 'More timeframes', typeBtn: 'Candles, colours and chart type', indBtn: 'Add an indicator', alBtn: 'Set a price alert', rpBtn: 'Replay the past', layBtn: 'Split into more charts', penBtn: 'Drawing tools', botBtn: 'Show what your bot traded', histBtn: 'Load older history', scanBtn: 'Scan all markets', wlBtn: 'Show or hide the watchlist', dotBtn: 'More', quantBtn: 'Start Jarvis call', shotBtn: 'Save a picture of the chart', cfgBtn: 'Chart settings' };
    for (const [id, tip] of Object.entries(TIPS)) { const b = $('#' + id); if (b) { b.title = tip; b.ariaLabel = tip; } }
    setInterval(() => { const s = cell()?.sym; if (s && symb.querySelector('span').textContent !== s) symb.querySelector('span').textContent = s; $('#clock').textContent = new Date().toLocaleTimeString('en-GB', { timeZone: 'Europe/London' }) + ' UK'; const f=HZFeed.status(lastQuote[s],Date.now()/1000,!!special(cell()?.tf),Rep.on), st=$('#lstat'); st.classList.toggle('on',f.live); if(st.querySelector('b').textContent!==f.text)st.querySelector('b').textContent=f.text; }, 500);
  }

  /* ── long history: fetched in blocks, oldest added in front of what is loaded ── */
  const DONE = {}, CHUNKS = {}, BUSYH = {}; const MAXBARS = 900000;
  const chunkStart = (res, id) => res === 1 ? Date.UTC(+id.slice(0, 4), +id.slice(5) - 1, 1) / 1000 : res === 1440 ? 0 : Date.UTC(+id, 0, 1) / 1000;
  async function olderBlock(sym, res) {
    const k = sym + ':' + res, d = await raw(sym, res); if (d.t.length >= MAXBARS) return 0;
    CHUNKS[k] ||= (await (await fetch(`history-index?sym=${sym}&res=${res}`)).json()).chunks; const done = DONE[k] ||= new Set();
    const list = CHUNKS[k].filter(id => !done.has(id) && chunkStart(res, id) < d.t[0]).reverse(); let empty = 0;
    for (const id of list) {
      const r = await fetch(`history?sym=${sym}&res=${res}&chunk=${id}`); if (!r.ok) throw new Error('Older prices did not load. Try again.');
      const add = parse(await r.text()); done.add(id); let n = 0; while (n < add.t.length && add.t[n] < d.t[0]) n++;
      if (n) { for (const key of HZFeed.F) d[key] = (key==='complete'?Array(n).fill(true):add[key].slice(0,n)).concat(d[key]); return n; }
      if (++empty > 3) break;
    }
    return 0;
  }
  function dropCache(sym) { for (const key in cacheS) if (key.startsWith(sym + ':')) delete cacheS[key]; }
  const status = tx => { const e = $('#hstat'); if (e) e.textContent = tx; };
  async function ensureBack(sym, tf, from) {
    const res = resOf(tf), k = sym + ':' + res; if (MK[sym].spreadOf || special(tf)) return;
    if (BUSYH[k]) return BUSYH[k];
    return BUSYH[k] = (async () => {
      let added = 0;
      try {
        for (;;) {
          const d = await raw(sym, res); if (d.t[0] <= from) break;
          status(`Loading history: back to ${new Date(d.t[0] * 1000).getUTCFullYear()}, ${d.t.length.toLocaleString('en-GB')} candles`);
          const n = await olderBlock(sym, res); if (!n) break; added += n; dropCache(sym); ver++;
          for (const c of cells) if (c.sym === sym) await drawCell(c);
        }
        if (added) for (const c of cells) if (c.sym === sym) for (const id of c.scripts) await rerun(S.scripts.find(s => s.id === id), c).catch(() => { });
      } finally { delete BUSYH[k]; status(''); }
      return added;
    })();
  }
  function rangeStats() {
    const c=cell(), ch=c.chart, d=ch.d;
    if (!d?.t.length || !ch.pw) return toast('Wait for the chart to load.');
    const a=Math.max(0,Math.ceil(ch.indexAt(0))), b=Math.min(ch.n-1,Math.floor(ch.indexAt(ch.pw)));
    if (b<a) return toast('Move the chart back to the candles.');
    let hi=a, lo=a, up=0, down=0, confirmed=0;
    for (let i=a;i<=b;i++) {
      if (d.h[i]>d.h[hi]) hi=i;
      if (d.l[i]<d.l[lo]) lo=i;
      if (d.c[i]>d.o[i]) up++;
      if (d.c[i]<d.o[i]) down++;
      if (d.complete?.[i]===true) confirmed++;
    }
    const px=v=>v.toFixed(ch.dg), stamp=i=>esc(fmtT(d.t[i],c.tf));
    const delta=d.c[b]-d.o[a], pct=d.o[a] ? (100*delta/d.o[a]).toFixed(2)+'%' : '—';
    panel('Visible range stats', `<p class="note">${esc(c.sym)} · ${esc(tfName(c.tf))} · ${b-a+1} bars<br>${stamp(a)} – ${stamp(b)}</p>
      <p>Open to close <b>${px(delta)} (${pct})</b></p>
      <p>High <b>${px(d.h[hi])}</b> · ${stamp(hi)}</p>
      <p>Low <b>${px(d.l[lo])}</b> · ${stamp(lo)}</p>
      <p>Range <b>${px(d.h[hi]-d.l[lo])}</b></p>
      <p>${up} up · ${down} down · ${b-a+1-up-down} flat</p>
      <p class="note">Snapshot of chart data including forming bars. ${Array.isArray(d.complete)?confirmed+' confirmed.':'Confirmation unavailable.'}</p>`);
  }
  function historyMenu() {
    const c = cell(), now = Date.now() / 1000, opts = [['1 year', 1], ['3 years', 3], ['5 years', 5], ['10 years', 10], ['Everything available', 40]];
    const d = panel('Load history for backtests', `<p class="note">${MK[c.sym].name}, ${tfName(c.tf)}. Gold goes back to 2003. Longer spans take a while the first time; strategies are then tested on all of it.</p>` + opts.map(([n, y]) => `<button class="irow" data-y="${y}">${n}</button>`).join(''));
    d.querySelectorAll('[data-y]').forEach(b => b.onclick = () => { d.close(); ensureBack(c.sym, c.tf, now - b.dataset.y * 365.25 * 86400).then(() => toast(`${cell().chart.d.t.length.toLocaleString('en-GB')} candles loaded`)).catch(e => toast(e.message)); });
  }
  const RANGES = [['1D', 1, 1], ['5D', 5, 7], ['1M', 30, 31], ['3M', 60, 92], ['6M', 240, 183], ['1Y', 1440, 366], ['5Y', 10080, 1830], ['All', 10080, 14600]];
  async function setRange(key) {
    const [, tf, days] = RANGES.find(r => r[0] === key); await setTf(tf); const c = cell(), d = c.chart.d, from = d.t[d.t.length - 1] - days * 86400; await ensureBack(c.sym, tf, from);
    const ch = c.chart; ch.show(Math.max(0, ch.idx(Math.max(from, ch.d.t[0]))), ch.n - 1 + 4);
  }
  async function goTo(t) {
    const c = cell(); await ensureBack(c.sym, c.tf, t - 86400 * 3); const ch = c.chart, i = ch.idx(Math.max(t, ch.d.t[0])); ch.off = -(ch.n - 1 - Math.min(ch.n - 1, i + Math.floor(ch.pw / ch.w / 2))); ch.pz = 1; ch.po = 0; ch.paint();
  }
  // Scrolling back near the first candle fetches the block before it.
  let lastAsk = 0;
  function nearStart(ch) {
    const c = cells.find(x => x.chart === ch); if (!c || !ch.d || ch.range()[0] > 150 || Date.now() - lastAsk < 1500 || MK[c.sym].spreadOf || special(c.tf) || Types.RECAST.includes(typeOf())) return;
    const res = resOf(c.tf), d = RAW[c.sym + ':' + res]; if (!d?.t.length || BUSYH[c.sym + ':' + res] || d.atStart) return; lastAsk = Date.now();
    ensureBack(c.sym, c.tf, d.t[0] - 1).then(n => { if (!n) d.atStart = true; }).catch(e => status(e.message));
  }

  /* ── tick by tick ── */
  let tickBusy=false, es=null, watching='', pollN=0;
  const lastQuote={}, pushed={};
  function onTick(sym,price,at,source='stream') {
    if(!MK[sym]||MK[sym].spreadOf||Rep.on||!HZFeed.accept(lastQuote[sym],price,at,source))return false;
    lastQuote[sym]={price,at,source};
    const visible=cells.filter(c=>c.sym===sym&&!special(c.tf));
    // Direct series share RAW arrays. Capture a new-bar boundary before
    // applying the observation so studies do not miss that bar transition.
    const fresh=visible.some(c=>{
      const d=cacheS[sym+':'+c.tf];
      return d?.t.length && HZFeed.bucket(at,c.tf,tfName(c.tf))>d.t.at(-1);
    });
    for(const res of [1,5,15,60,1440]){
      const k=sym+':'+res, d=RAW[k];if(!d?.t.length)continue;
      HZFeed.observe(d,HZFeed.bucket(at,res),price,at,OBS[k]);
    }
    // Update only derived candle arrays; direct arrays were mutated above.
    // Any cached chart of the same symbol must move, not just active cells.
    for(const [k,d] of Object.entries(cacheS)){
      if(!k.startsWith(sym+':')||!d?.t.length)continue;
      const tf=Number(k.slice(sym.length+1));if(special(tf)||tf===resOf(tf))continue;
      HZFeed.observe(d,HZFeed.bucket(at,tf,tfName(tf)),price,at);
    }
    if(fresh||visible.some(c=>!cacheS[sym+':'+c.tf]||Types.RECAST.includes(typeOf())))queueRedraw(sym,fresh);
    paintQuotes(sym);
    checkAlerts();
    return true;
  }
  function networkQuote(sym,price,at,source) {
    at=Number(at);price=Number(price);
    // Do not re-label old/replayed quotes with the newer timestamp. Stale
    // packets and exact duplicates are discarded instead.
    if(!Number.isFinite(at)||at>Date.now()/1000+2)return false;
    return onTick(sym,price,at,source);
  }
  // A suspended tab can retain an open-looking socket and a stalled REST read.
  let activeRead=null, resumeTimer=0, lastResume=-Infinity;
  async function pollHistory(){
    if(document.hidden || Rep.on || activeRead)return;
    const read=activeRead=new AbortController();
    const timeout=setTimeout(()=>read.abort(),20000);
    try { await live(cells,read.signal); }
    catch(e){ if(!read.signal.aborted)console.warn('live',e.message); }
    finally { clearTimeout(timeout); if(activeRead===read)activeRead=null; }
  }
  function suspendFeed(){
    clearTimeout(resumeTimer);
    activeRead?.abort(); activeRead=null;
    es?.close(); es=null; watching='';
    lastResume=-Infinity;
  }
  function resumeFeed(){
    if(document.hidden){suspendFeed();return;}
    const now=performance.now();
    if(now-lastResume<400)return;
    suspendFeed(); lastResume=now;
    if(Rep.on)return;
    for(const c of cells)delete pushed[c.sym];
    stream();
    pollHistory();
    tickLoop();
    // The first response may precede the provider's final candle.
    resumeTimer=setTimeout(pollHistory,1500);
    for(const sym of new Set(cells.map(c=>c.sym)))queueRedraw(sym);
  }
  function stream(){
    const syms=document.hidden||Rep.on?'':[...new Set(cells.map(c=>c.sym).filter(s=>!MK[s].spreadOf))].sort().join(',');
    if(syms===watching&&es&&es.readyState!==2)return;
    es?.close();es=null;watching=syms;if(!syms)return;
    const connection=new EventSource('/api/live-stream?syms='+syms);es=connection;
    connection.onmessage=e=>{
      if(es!==connection||Rep.on||document.hidden)return;
      try{
        const q=JSON.parse(e.data);
        if(q.source==='OANDA'&&syms.split(',').includes(q.sym)&&networkQuote(q.sym,q.price,q.timestamp,'stream'))pushed[q.sym]=Date.now();
      }catch{}
    };
  }
  async function tickLoop(){
    if(tickBusy||document.hidden||Rep.on)return;tickBusy=true;pollN++;
    try{
      for(const sym of new Set(cells.map(c=>c.sym))){
        if(MK[sym].spreadOf||Date.now()-(pushed[sym]||0)<5000)continue;
        let got=false;
        if(sym===GOLD){
          const q=(await (await fetch('/api/live-quote?display=true').catch(()=>null))?.json().catch(()=>null))?.quote;
          if(q?.streaming && q.source?.toUpperCase().includes('OANDA') && q.price){
            got=networkQuote(sym,q.price,q.timestamp,'stream')||Math.abs(Date.now()/1000-q.timestamp)<5;
          }
        }
        if(!got && !Rep.on && pollN%4===0){
          // S5 row timestamps are bucket starts, the returned BA values are
          // closes. Apply the midpoint in the last instant of that bucket.
          const since=(lastQuote[sym]?.at??Date.now()/1000-60)-5;
          const r=await fetch(`ticks?sym=${sym}&since=${since}`);
          if(r.ok)for(const [t,bid,ask] of (await r.json()).rows.slice(-200))
            networkQuote(sym,HZFeed.mid(Number(bid),Number(ask)),Number(t)+4.999,'sample');
        }
      }
    }catch(e){console.warn('ticks',e.message);}finally{tickBusy=false;}
  }

  function setVp(v) { P.vp = v; saveP(); cells.forEach(c => c.chart.paint()); }

  /* ── Hazway Auto's own paper trades on the chart ── */
  const BOT = {}, BOOK = {}, BROKER_POS = {}, BOT_CHECKED = {}; let botBusy=false;
  let SHARED_PLAN=null, lastSharedPlan=0;
  let MARKERS = [], REPLAY_MARKERS = [], SCANNER_ZONES = [], ZONES_AS_OF = null, ZONES_CHECKED_AT = null, markerState = 'loading', markerBusy = false, lastMarkers = 0, lastMarkerHistory = 0, markerListRefresh = null;
  const markerLabel = {paper:'PAPER',signal:'SIGNAL',research:'RESEARCH',skipped:'SKIP',research_replay:'REPLAY',zone_watch:'WATCH',zone_entry:'LIVE TEST'};
  const markerShown = m => m.kind === 'paper' || m.kind === 'signal' ? P.bot !== false :
    m.kind === 'skipped' ? P.skippedMarks === true : (m.kind==='zone_watch'||m.kind==='zone_entry') ? P.liveZoneMarks !== false : m.kind==='research_replay' ? P.replayMarks !== false : P.algorithmResearchMarks === true;
  function markerPaint() { for (const c of cells) { botApply(c); c.chart.paint(); } }
  async function pollMarkers(force = false) {
    if (document.hidden || markerBusy || (!force && Date.now()-lastMarkers < 1900) || !cells.some(c => c.sym==='XAUUSD')) return;
    markerBusy = true;
    const previousState=markerState,previousRows=JSON.stringify([MARKERS,SCANNER_ZONES,ZONES_AS_OF,SHARED_PLAN]),previousFresh=ZONES_CHECKED_AT!=null&&Date.now()/1000-ZONES_CHECKED_AT<=30;
    try {
      const now=Date.now(), refreshHistory=now-lastMarkerHistory>60000;
      const since = markerState === 'ready' && !force ? now/1000 - (refreshHistory?7*86400:3600) : 0;
      const needShared=force||now-lastSharedPlan>=12000;
      const r = await fetch('/api/chart-markers?sym=XAUUSD&since='+since+(needShared?'&shared=true':''),{cache:'no-store'});
      if (r.status === 401) { MARKERS = []; REPLAY_MARKERS = []; SCANNER_ZONES=[]; ZONES_AS_OF=null; ZONES_CHECKED_AT=null; markerState = 'signedout';SHARED_PLAN=null;lastSharedPlan=0; }
      else if (r.ok) {
        const data = await r.json();
        if (!Array.isArray(data.markers)) throw Error('Bad marker data');
        MARKERS = [...MARKERS.filter(m => m.opened < since), ...data.markers];
        MARKERS.sort((a,b)=>b.opened-a.opened);
        SCANNER_ZONES=Array.isArray(data.scanner_zones)?data.scanner_zones:[]; ZONES_AS_OF=data.zones_as_of??null; ZONES_CHECKED_AT=data.zones_checked_at??null;
        markerState = 'ready';
        if(needShared){lastSharedPlan=now;const p=data.shared_plan;SHARED_PLAN=p&&p.state==='observed'&&Number.isFinite(p.as_of)&&p.as_of<=now/1000+5&&now/1000-p.as_of<=30?p:null;}
      } else throw Error('Markers unavailable');
      if(refreshHistory||force)lastMarkerHistory=now;
      if(previousState!==markerState||previousRows!==JSON.stringify([MARKERS,SCANNER_ZONES,ZONES_AS_OF,SHARED_PLAN])||previousFresh!==(ZONES_CHECKED_AT!=null&&Date.now()/1000-ZONES_CHECKED_AT<=30)||force){markerPaint();markerListRefresh?.();}
    } catch (_) { markerState = 'unavailable';SHARED_PLAN=null;markerPaint();markerListRefresh?.(); }
    finally { markerBusy = false; lastMarkers = Date.now(); }
  }
  function markerRows() { return [...MARKERS,...REPLAY_MARKERS].sort((a,b)=>b.opened-a.opened); }
  async function markersDlg() {
    const c = cell();
    if (c.sym !== 'XAUUSD') { toast('Gold call markers are available on XAUUSD'); return; }
    const d = panel('Gold call markers', '<p class="note">PAPER = recorded paper trade. SIGNAL = recorded gold call. WATCH = observed zone touch, not an entry. LIVE TEST = confirmed live zone paper research. RESEARCH = algorithm diagnostics, not a verified live zone reaction (hidden by default). REPLAY = imported historical simulation. None are real-money fills.</p><div class="row"><button id="markPaper"></button><button id="markZones"></button><button id="markExactZones"></button><button id="markResearch"></button><button id="markReplay"></button><button id="markSkip"></button></div><p class="note" id="markerStatus"></p><p class="note" id="exactZoneStatus"></p><div id="watchOutcomes" class="note"><b>Zone touches: what entering at the touch would have done</b><br><span>Loading…</span></div><div class="row"><label class="note">Import private historical replay <input type="file" id="markerImport" accept=".json,application/json"></label><button id="markClear">Clear replay</button></div><div id="markerRows"></div><button class="go" id="markMore">Load more entries</button>');
    (async () => {
      const box = d.querySelector('#watchOutcomes span'); if (!box) return;
      try {
        const r = await fetch('/api/zone-watch-outcomes', { cache: 'no-store', credentials: 'same-origin' });
        if (!r.ok) { box.textContent = r.status === 401 ? 'Sign in to see this.' : 'Not available right now.'; return; }
        const j = await r.json(), line = (n, b) => `${n}: ${b.touches} touches, ${b.finished} finished` + (b.finished ? `, ${Math.round(b.win_rate * 100)}% reached the target, average ${b.avg_r >= 0 ? '+' : ''}${b.avg_r}R` : '') + (b.touches ? `, typically ran ${b.avg_mfe_r}R for and ${b.avg_mae_r}R against` : '');
        box.innerHTML = j.all_touches.touches ? [line('All touches', j.all_touches), line('Later confirmed', j.later_confirmed), line('Never confirmed', j.never_confirmed)].map(esc).join('<br>') + '<br><small>' + esc(j.rule) + '. Records only; nothing is traded from this.</small>' : 'Collecting. Every new zone touch from now on is followed here, so this fills in over the next few weeks. Nothing is traded from this.';
      } catch { box.textContent = 'Not available right now.'; }
    })();
    let page = 100;
    const render = () => {
      if (!d.open || !d.querySelector('#markerRows')) return;
      const q = id => d.querySelector(id);
      q('#markPaper').textContent = 'Paper & signals: '+(P.bot===false?'Off':'On');
      q('#markExactZones').textContent='Exact scanner zones: '+(P.exactScannerZones===false?'Off':'On');
      q('#exactZoneStatus').textContent=ZONES_AS_OF===null?'No scanner zone snapshot available yet.':SCANNER_ZONES.length+' directional scanner levels · M5 orange / M15 blue / M10 weekly purple. Last scan '+new Date(ZONES_CHECKED_AT*1000).toLocaleTimeString('en-GB',{timeZone:'Europe/London'})+' UK. '+(Date.now()/1000-ZONES_CHECKED_AT>30?'Stale/paused snapshot. ':'')+'Your Pine chart may differ by timeframe/settings.'+(SHARED_PLAN?.snapshot_id?' Shared analysis '+SHARED_PLAN.snapshot_id+'.':'' );
      q('#markZones').textContent = 'Live zones: '+(P.liveZoneMarks===false?'Off':'On');
      q('#markResearch').textContent = 'Algorithm diagnostics: '+(P.algorithmResearchMarks===true?'On':'Off');
      q('#markReplay').textContent = 'Imported replay: '+(P.replayMarks===false?'Off':'On');
      q('#markSkip').textContent = 'Rejected: '+(P.skippedMarks===true?'On':'Off');
      q('#markerImport').disabled = markerState !== 'ready';
      const rows = markerRows(), visible = rows.filter(markerShown);
      q('#markerStatus').textContent = markerState==='signedout' ? 'Sign in to view private entry prices.' : markerState==='unavailable' ? 'Server markers unavailable; showing any last loaded records.' : markerState==='loading' ? 'Loading recorded entries…' : MARKERS.length+' recorded markers · '+REPLAY_MARKERS.length+' imported simulations. No unrecorded calls reconstructed. Import stays in this tab only.';
      q('#markerRows').replaceChildren();
      for (const m of visible.slice(0,page)) {
        const b = document.createElement('button'); b.className='irow trow'; b.type='button';
        const title = document.createElement('span'), time = document.createElement('small'), detail = document.createElement('small');
        title.textContent = markerLabel[m.kind]+' '+m.side+' · '+m.setup+(m.count>1?' ('+m.count+' variants)':'');
        time.textContent = new Date(m.opened*1000).toLocaleString('en-GB',{timeZone:'Europe/London'})+' · '+m.status;
        detail.textContent = (m.kind==='zone_watch'?'Observed touch ':'Entry ')+m.entry.toFixed(c.chart.dg)+(m.zone_color?' · '+m.zone_color+' zone':'')+(m.zone!=null?' · Zone '+Math.min(m.zone,m.zone_far).toFixed(c.chart.dg)+'–'+Math.max(m.zone,m.zone_far).toFixed(c.chart.dg):'')+(m.confirmation_at?' · Closed '+new Date(m.confirmation_at*1000).toLocaleTimeString('en-GB',{timeZone:'Europe/London'}):'')+(m.confirmation_price!=null?' at '+m.confirmation_price.toFixed(c.chart.dg):'')+(m.kind==='zone_entry'?' · '+(m.quote_at?'Quote '+new Date(m.quote_at*1000).toLocaleTimeString('en-GB',{timeZone:'Europe/London'}):'Older record: quote timestamp unavailable'):'')+(m.latency_s!=null?' · Detected '+m.latency_s+'s after close':'')+(m.stop!=null?' · Stop '+m.stop.toFixed(c.chart.dg):'')+(m.target!=null?' · Target '+m.target.toFixed(c.chart.dg):'')+(m.archived?' · Archived':'')+(m.reason?' · '+m.reason:'');
        b.append(title,time,detail); b.onclick=()=>{ d.close(); goTo(m.plot_at||m.opened).then(()=>{if(c.chart.d.t[0]>m.opened) toast('Recorded entry predates available chart candles');}).catch(e=>toast(e.message)); }; q('#markerRows').append(b);
      }
      q('#markMore').hidden = visible.length<=page;
    };
    markerListRefresh=render;
    d.querySelector('#markExactZones').onclick=()=>{P.exactScannerZones=suppressed(c.sym,"zones")||P.exactScannerZones===false;restoreLayer(c.sym,"zones");saveP();markerPaint();render();};
    d.querySelector('#markZones').onclick=()=>{P.liveZoneMarks=suppressed(c.sym,"research")||P.liveZoneMarks===false;restoreLayer(c.sym,"research");saveP();markerPaint();render();};
    d.querySelector('#markPaper').onclick=()=>{P.bot=suppressed(c.sym,"positions")||P.bot===false;restoreLayer(c.sym,"positions");saveP();markerPaint();render();};
    d.querySelector('#markResearch').onclick=()=>{P.algorithmResearchMarks=P.algorithmResearchMarks!==true;saveP();markerPaint();render();};
    d.querySelector('#markReplay').onclick=()=>{P.replayMarks=P.replayMarks===false;saveP();markerPaint();render();};
    d.querySelector('#markSkip').onclick=()=>{P.skippedMarks=P.skippedMarks!==true;saveP();markerPaint();render();};
    d.querySelector('#markMore').onclick=()=>{page+=100;render();};
    d.querySelector('#markClear').onclick=()=>{REPLAY_MARKERS=[];markerPaint();render();};
    d.querySelector('#markerImport').onchange=async e=>{
      try {
        const file=e.target.files[0]; if (!file || markerState!=='ready') return;
        if (file.size>5*1024*1024) throw Error('Replay file is too large');
        const data=JSON.parse(await file.text());
        if(data.schema!=='hazway-research-replay-v1'||data.symbol!=='XAUUSD'||!Array.isArray(data.trades)||data.trades.length>10000) throw Error('Not a Hazway gold replay file');
        const ids=new Set();
        const parsed=data.trades.map(m=>{
          if(typeof m.id!=='string'||ids.has(m.id)||m.sym!=='XAUUSD'||!['BUY','SELL'].includes(m.side)||!Number.isFinite(m.opened)||m.opened<=0||m.opened>Date.now()/1000||!Number.isFinite(m.entry)||m.entry<=0) throw Error('Invalid replay entry');
          ids.add(m.id);
          return {id:'replay:'+m.id,kind:'research_replay',side:m.side,opened:m.opened,entry:m.entry,stop:Number.isFinite(m.sl)?m.sl:null,target:Number.isFinite(m.tp1)?m.tp1:null,setup:String(m.setup||m.variant||'Historical simulation'),status:Number.isFinite(m.result_r)?m.result_r.toFixed(2)+'R simulated':'Simulated',count:1};
        });
        if(markerState!=='ready') return;
        REPLAY_MARKERS=parsed; P.replayMarks=true;saveP();markerPaint();render();
      } catch(err) { toast(err.message); } finally { e.target.value=''; }
    };
    render(); await pollMarkers(true); render();
  }
  const suppressed=(sym,kind)=>!!P.clearedOverlays?.[sym]?.[kind];
  function restoreLayer(sym,...kinds){
    if(!P.clearedOverlays?.[sym])return;
    for(const kind of kinds)delete P.clearedOverlays[sym][kind];
    saveP();
  }
  function botApply(c) {
    const rows=(BOT[c.sym]||[]).filter(t=>t.status==="OPEN"||P.bot!==false);
    c.chart.bot=suppressed(c.sym,'positions')?[]:[...rows,...(Date.now()-(BOT_CHECKED[c.sym]||0)<=20000?(BROKER_POS[c.sym]?.positions||[]):[])];
    if(suppressed(c.sym,'positions'))c.chart.pos=[];
    c.chart.callMarkers=c.sym==='XAUUSD'?markerRows().filter(m=>markerShown(m)&&!suppressed(c.sym,m.kind==='paper'||m.kind==='signal'?'positions':'research')):[];
    c.chart.scannerZones=c.sym==='XAUUSD'&&P.exactScannerZones!==false&&!suppressed(c.sym,'zones')?SCANNER_ZONES:[];
    c.chart.scannerZoneStale=ZONES_CHECKED_AT==null||Date.now()/1000-ZONES_CHECKED_AT>30;
    const p=SHARED_PLAN,z=p?.poi;
    c.chart.sharedPOI=c.sym==='XAUUSD'&&!c.chart.scannerZoneStale&&p&&Date.now()/1000-p.as_of<=30&&z&&c.chart.scannerZones.some(x=>x.color===z.color&&x.born===z.born&&x.top===z.top&&x.bottom===z.bottom&&x.side===(z.side==='demand'?1:-1))?z:null;
  }
  let lastBotPoll = 0;
  async function pollBot() {
    if (document.hidden||botBusy) return;
    botBusy=true;lastBotPoll=Date.now();pollMarkers();
    try{
      let changed=false;
      for(const sym of new Set(cells.map(c=>c.sym))){
        const r=await fetch('/api/chart-trades?sym='+encodeURIComponent(sym),{cache:'no-store'}).catch(()=>null);
        if(!r?.ok)continue;
        const got=await r.json(), rows=Array.isArray(got.trades)?got.trades:[];
        if(got.book)BOOK[sym]=got.book;
        const broker=got.broker||{state:'disconnected',positions:[]};
        if(JSON.stringify([rows,broker])!==JSON.stringify([BOT[sym]||[],BROKER_POS[sym]||{}]))changed=true;
        BOT[sym]=rows;BROKER_POS[sym]=broker;BOT_CHECKED[sym]=Date.now();
      }
      if(changed)for(const c of cells){botApply(c);c.chart.paint();}
    }finally{botBusy=false;}
  }
  const cash=(r,sym)=>{const v=r*(BOOK[sym]?.per||0);return `${v>0?'+':v<0?'−':''}£${Math.abs(v).toFixed(2)}`;};
  const tone=r=>r>0?'up':r<0?'dn':'';
  const openRows=sym=>[...(BOT[sym]||[]).filter(t=>t.status==='OPEN'),...(BROKER_POS[sym]?.positions||[])];
  const mode=t=>t.kind==='mt5'?t.source:'PAPER';
  const mt5GBP=t=>{const value=Number.isFinite(t.profit_gbp)&&(!t.gbp_estimated||Date.now()/1000<=t.gbp_expires_at)?t.profit_gbp:t.currency==='GBP'&&Number.isFinite(t.profit)?t.profit:null;return value==null?'GBP unavailable':`${t.gbp_estimated?'≈':''}${value>0?'+':value<0?'−':''}£${Math.abs(value).toFixed(2)}`;};
  const result=(t,sym)=>t.kind==='mt5'?mt5GBP(t):(Number.isFinite(t.live_r)?`${cash(t.live_r,sym)} · ${t.live_r>=0?'+':''}${t.live_r.toFixed(2)}R · ${Number.isFinite(t.mark_at)&&t.mark_at<=Date.now()/1000?(Date.now()/1000-t.mark_at>300?'stale mark':'recorded mark'):'mark time unknown'}`:'—');
  const nextTarget=t=>t.exit_plan?.mode==='partials'?t.exit_plan.partial?.targets?.find(q=>!q.filled)?.price:t.tp1;
  function botPl(){
    if(document.hidden)return;
    const c=cell();if(!c)return;let el=$('#botPl');const sym=c.sym,open=openRows(sym);
    if(suppressed(sym,"positions"))return void el?.remove();
    if(Date.now()-(BOT_CHECKED[sym]||0)>20000&&c.chart.bot.some(t=>t.kind==="mt5")){botApply(c);c.chart.paint();}
    // Paper positions and their ledger stay in History. Keep the separate
    // broker position warning on the chart whenever MT5 reports a position.
    const t=open.find(q=>q.kind==='mt5');
    if(!t)return void el?.remove();
    if(!el){el=document.createElement('button');el.id='botPl';el.type='button';el.onclick=botDlg;$('#cells').append(el);}
    const px=v=>Number.isFinite(v)?v.toFixed(c.chart.dg):'—', stale=Date.now()-(BOT_CHECKED[sym]||0)>20000;
    const h=`<span class="open-position"><b>${esc(mode(t))} ${t.side}</b> · ${stale?'Last update stale':'OPEN'}${open.length>1?' · '+open.length+' positions':''}</span><span class="open-result"><b class="${tone(t.kind==='mt5'?t.profit:t.live_r)}">${result(t,sym)}</b></span><span class="open-levels">${t.entry==null?'Sign in for prices':`Entry ${px(t.entry)} · SL ${px(t.trail_stop??t.sl)} · Next TP ${px(nextTarget(t))}`}</span><span class="log">View position ›</span>`;
    if(el._h!==h)el.innerHTML=el._h=h;
  }
  setInterval(botPl,500);
  const botShow=v=>{if(v)restoreLayer(cell().sym,"positions");P.bot=v;saveP();cells.forEach(c=>{botApply(c);c.chart.paint();});$('#botBtn')?.setAttribute('aria-pressed',v);};
  async function focusPosition(t){
    if(Rep.on){toast('End replay to view the current position.');return;}
    const c=cell();restoreLayer(c.sym,"positions");await drawCell(c);
    c.chart.off=6;c.chart.pz=1;c.chart.po=0;c.chart.positionFocus=t.id;c.chart.paint();
  }
  async function showBot(){
    botShow(true);await pollBot();
    const sym=cell().sym,open=openRows(sym),rows=BOT[sym]||[];
    if(open.length){await focusPosition(open.find(t=>t.kind==='mt5')||open[0]);return;}
    if(!rows.length)return toast('No recorded bot positions on '+MK[sym].name);
    await goTo(rows.reduce((a,r)=>r.opened>a.opened?r:a).opened).catch(e=>toast(e.message));
  }
  function fullScreen() {
    const d = document, e = d.documentElement;
    if (d.fullscreenElement) return void d.exitFullscreen();
    if (e.requestFullscreen) return void e.requestFullscreen().catch(() => toast('Full screen was blocked'));
    dlg('<h2>Make HazView its own app</h2><p class="note">On an iPhone: open this page in Safari, tap Share, then Add to Home Screen. It opens full screen with its own icon.</p><form><div class="row"><button class="go">OK</button></div></form>', () => { });
  }
  function goldReview(d, when) {
    const review = d.querySelector('#goldReview');
    if (!review) return;
    const output = review.querySelector('div');
    let pending = false;
    review.ontoggle = async () => {
      if (!review.open || pending) return;
      pending = true;
      output.textContent = 'Loading recorded decisions…';
      try {
        const r = await fetch('/api/scanner/gold-review', {cache:'no-store'});
        if (!r.ok) throw Error(r.status === 401 ? 'Sign in to see the scanner review.' : 'Scanner review unavailable.');
        const data = await r.json();
        if (!Array.isArray(data.observations) || !Array.isArray(data.entries)) throw Error('Scanner review unavailable.');
        const entries = data.entries.map(x => ({at:x.t, label:'Paper entry', detail:x.text}));
        const skips = data.observations.map(x => ({at:x.at, label:'Skipped · '+x.side+' · '+x.setup, detail:x.reason || 'No reason recorded'}));
        const records = entries.concat(skips).sort((a,b)=>b.at-a.at);
        output.replaceChildren();
        if (!records.length) output.textContent = 'No recorded gold decisions available.';
        for (const item of records) {
          const row = document.createElement('p'), time = document.createElement('small');
          time.textContent = when(item.at)+' · '+item.label;
          row.append(time, document.createElement('br'), document.createTextNode(item.detail));
          output.append(row);
        }
      } catch (e) {
        output.textContent = e.message === 'Sign in to see the scanner review.' ? e.message : 'Scanner review unavailable. Reopen to retry.';
      } finally { pending = false; }
    };
  }
  function botDlg(){
    const c=cell(),sym=c.sym,rows=BOT[sym]||[],open=openRows(sym),b=BOOK[sym],broker=BROKER_POS[sym];
    const when=t=>Number.isFinite(t)?new Date(t*1000).toLocaleString('en-GB',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',timeZone:'Europe/London'}):'Not reported';
    const px=v=>Number.isFinite(v)?v.toFixed(c.chart.dg):'—';
    const active=(t,i)=>`<button class="irow trow" data-open="${i}"><span>${esc(mode(t))} · ${t.side} · ${esc(t.setup||'Position')}</span><b class="${tone(t.kind==='mt5'?t.profit:t.live_r)}">${result(t,sym)}</b><small>Opened ${when(t.opened)}${t.kind==='mt5'?' · '+t.lots+' lots':''}</small><small>${t.entry==null?'Sign in to see prices':`Entry ${px(t.entry)} · SL ${px(t.trail_stop??t.sl)}${t.exit_plan?.mode==='partials'? ' · '+t.exit_plan.partial.targets.map((q,j)=>'TP'+(j+1)+' '+px(q.price)+(q.filled?' ✓':'')).join(' · '):' · TP '+px(t.tp1)}`}</small><small>Tap to fit this position on the current chart</small></button>`;
    const closed=t=>`<button class="irow trow" data-t="${t.opened}"><span>PAPER · ${t.side} · ${esc(t.setup)}</span><b class="${tone(t.auto_r)}">${Number.isFinite(t.auto_r)?cash(t.auto_r,sym):esc(t.status)}</b><small>${when(t.opened)} to ${when(t.closed_at)}</small><small>${t.entry==null?'Sign in to see prices':`Entry ${px(t.entry)} · Stop ${px(t.sl)} · Target ${px(t.tp1)}`}</small></button>`;
    const note=broker?.state==='connected'?'MT5 connector connected (read-only display).':broker?.state==='private'?'Sign in to see MT5 positions.':'MT5 positions unavailable: connector not reporting a current snapshot.';
    const d=panel('Positions & trade log',`<h3>Open positions</h3><p class="note">${note} Paper positions are simulated paper trades; MT5 positions are shown separately.</p>${open.length?open.map(active).join(''):'<p class="note">No reported open positions on this market.</p>'}<h3>Paper trade history</h3>${b?`<p class="note">${b.closed} closed, ${b.wins} won. Today <b class="${tone(b.today_r)}">${cash(b.today_r||0,sym)}</b> · Total <b class="${tone(b.total_r)}">${cash(b.total_r,sym)}</b></p>`:''}<div class="row"><button class="go" id="botTg">${P.bot===false?'Show closed history':'Hide closed history'}</button></div>${sym==='XAUUSD'?'<details id="goldReview"><summary class="sec" style="line-height:44px;cursor:pointer;margin:12px 0">Why the scanner entered or skipped</summary><small>Recent paper entry notes and rejected setups only. Times are London time.</small><div aria-live="polite"></div></details>':''}${rows.filter(t=>t.status!=='OPEN').slice(0,100).map(closed).join('')}`);
    goldReview(d,when);
    $('#botTg').onclick=()=>{d.close();botShow(P.bot===false);};
    d.querySelectorAll('[data-open]').forEach(x=>x.onclick=()=>{d.close();focusPosition(open[+x.dataset.open]).catch(e=>toast(e.message));});
    d.querySelectorAll('[data-t]').forEach(x=>x.onclick=()=>{d.close();botShow(true);goTo(+x.dataset.t).catch(e=>toast(e.message));});
  }

  /* ── spoken or typed commands: act straight away ── */
  const WORDS = { one: 1, two: 2, three: 3, four: 4, five: 5, ten: 10, fifteen: 15, thirty: 30, forty: 45 };
  const IND_ALIASES={rsi:'b-rsi',macd:'b-macd','bollinger':'b-bb','bollinger bands':'b-bb',ema:'b-emas',emas:'b-emas',supertrend:'b-st','super trend':'b-st',ichimoku:'b-ichi',atr:'b-atr',stochastic:'b-stoch',sdp:'b-sdp','sdp plus':'b-sdp','hazway sdp plus':'b-sdp','sdp+':'b-sdp','sdp levels':'b-sdp','hazway sdp levels':'b-sdp','key levels indicator':'b-sdp','online boss':'b-sdp','xau map':'b-map','support and resistance':'b-swing','fair value gaps':'b-fvg',sessions:'b-sess','pivot points':'b-pivots'};
  Object.assign(IND_ALIASES,{atr:'b-atr','average true range':'b-atr','relative strength index':'b-rsi','relative strength':'b-rsi','moving average convergence divergence':'b-macd',sma:'b-sma','simple moving average':'b-sma','exponential moving average':'b-ema',wma:'b-wma','weighted moving average':'b-wma',hma:'b-hma','hull moving average':'b-hma','keltner channel':'b-kc','keltner channels':'b-kc','donchian channel':'b-dc','donchian channels':'b-dc',sar:'b-sar','parabolic sar':'b-sar','daily pivot points':'b-pivots',pdh:'b-pdhl',pdl:'b-pdhl','previous day high and low':'b-pdhl',fvg:'b-fvg',cci:'b-cci','commodity channel index':'b-cci',adx:'b-adx',dmi:'b-adx','average directional index':'b-adx',roc:'b-roc','rate of change':'b-roc',momentum:'b-mom','williams r':'b-wpr','williams percent r':'b-wpr','williams %r':'b-wpr','trading sessions':'b-sess','sdp v7':'b-sdp7','xau map v4':'b-map'});
  function indicatorId(name){
    const key=String(name||'').trim().toLowerCase(),matches=INDICATORS.filter(i=>i.name.toLowerCase()===key||i.id===key);
    return IND_ALIASES[key]|| (matches.length===1?matches[0].id:null);
  }

  const clearChartIntent=q=>/^(?:(?:clear|wipe|clean|reset)(?: up)? (?:the |my |this )?chart(?: (?:of everything|completely|apart from (?:the )?candles|except (?:the )?candles))?|(?:remove|hide|delete|clear) everything(?: (?:from|on) (?:the )?chart)?(?: (?:apart from|except) (?:the )?candles)?|(?:just|only) (?:show )?(?:the )?candles|(?:leave|keep|show) (?:me )?(?:just|only) (?:the )?candles)$/i.test(q);
  const commandWords=t=>String(t).toLowerCase().replace(/^(?:right[, ]+|hey |ok |okay )?(?:quant|jarvis)[, ]*/,'').replace(/^right[, ]+|^okay[, ]+|^please\s+/,'').replace(/^(?:can|could|would|will) you(?: please)?\s+/,'').replace(/^show me\s+/,'show ').replace(/^(?:take|bring|move) me (?:back |over )?to\s+/,'go to ').replace(/^go back to\s+|^back to\s+/,'go to ').replace(/ please[.!?]*$/,'').replace(/[.!?]+$/,'').trim();
  function removeIndicatorIntent(q){
    const m=/^(?:remove|hide|delete|take off|get rid of|turn off|clear)\s+(.+?)(?:\s+(?:off|from|on) (?:the |my )?chart)?$/.exec(q);
    if(!m)return null;
    const name=m[1].replace(/^(?:the|my|this|that|all|both)\s+/,'').trim(), active=cell()?.scripts?.map(id=>S.scripts.find(s=>s.id===id)).filter(Boolean)||[];
    if(/^(?:indicator|indicators|all indicators|both indicators|study|studies)$/.test(name)){
      return {all:/\b(?:all|both|indicators|studies)\b/.test(m[1]),mine:/\bmy\b/.test(m[1]),name:null};
    }
    const named=name.replace(/\s+indicator$/,'').trim();
    if(name.endsWith(' indicator')||indicatorId(named)||active.some(s=>s.name.toLowerCase()===named||s.name.toLowerCase().includes(named)))return {all:false,name:named};
    return null;
  }
  async function removeIndicators(intent){
    const c=cell(),active=c.scripts.map(id=>S.scripts.find(s=>s.id===id)).filter(Boolean);
    let matched;
    if(intent.all)matched=active;
    else if(intent.name){
      const alias=indicatorId(intent.name), exact=active.filter(s=>s.name.toLowerCase()===intent.name||s.lib===alias);
      const broad=active.filter(s=>s.name.toLowerCase().includes(intent.name));
      matched=exact.length?exact:broad.length===1?broad:[];
      if(!matched.length)return 'No matching indicator is attached to this chart.';
    }else{
      const selected=active.find(s=>s.id===S.sel),hazway=active.find(s=>s.lib==='b-sdp'||/hazway|sdp/i.test(s.name));
      matched=[(intent.mine?hazway||selected:selected||hazway)||active.at(-1)].filter(Boolean);
    }
    if(!matched.length)return 'There are no indicators on this chart.';
    const ids=new Set(matched.map(s=>s.id));c.scripts=c.scripts.filter(id=>!ids.has(id));
    if(ids.has(S.sel))S.sel=c.scripts.at(-1)||null;
    c.chart.scripts=c.chart.scripts.filter(s=>!matched.some(x=>x.name===s.name));c.chart.paint();
    save('ui');await drawCell(c);tab();
    return 'Removed '+matched.map(s=>s.name).join(', ')+' from the chart. Saved scripts kept.';
  }
  async function clearChart(){
    snapChart('clear chart');
    const c=cell(),sym=c.sym;
    window.QuoteHeatmap?.set(false);window.Footprint?.set(false);
    c.scripts=[];if(S.sel&&!cells.some(x=>x.scripts.includes(S.sel)))S.sel=null;
    c.chart.scripts=[];c.chart.cmp=[];c.chart.notes=[];c.chart.positionFocus=null;c.chart.sel=null;
    c.chart.pz=1;c.chart.po=0;Draw.pick(null);Draw.clear(sym);S.draws=S.draws.filter(d=>(d.sym||GOLD)!==sym);syncDraws();
    Jarvis.stop(sym);P.clearedOverlays||={};P.clearedOverlays[sym]={positions:true,zones:true,research:true};
    P.types.main='candles';P.volume=false;P.vp='';P.patterns=false;O.sessions=false;O.prevDay=false;O.watermark=false;
    $('#ctype').value='candles';c.chart.type='candles';botApply(c);botPl();c.chart.paint();saveP();save('ui');await drawCell(c);tab();
    return 'Chart cleared. Only candles and price axes remain. Saved scripts and actual trades are unchanged.';
  }
  async function restoreOverlays(){
    const c=cell();restoreLayer(c.sym,'positions','zones','research');await drawCell(c);botPl();
    return 'Position and zone overlays restored. Add saved indicators from Indicators.';
  }
  const SETTING_TABS={candles:'symbol','symbol settings':'symbol','candle settings':'symbol','status line':'status',status:'status','scales and lines':'scales','scale settings':'scales',scales:'scales',canvas:'canvas','canvas settings':'canvas',looks:'looks',appearance:'looks'};
  const SETTING_SWITCHES={
    'market name':['status','stName'],'ohlc':['status','stOHLC'],'open high low close':['status','stOHLC'],'price change':['status','stChange'],'indicator names':['status','stTitles'],'volume bars':['status','volume'],
    'countdown':['scales','countdown'],'countdown to candle close':['scales','countdown'],'current price line':['scales','lastLine'],'last price line':['scales','lastLine'],'percentage scale':['scales','percent'],'log scale':['scales','log'],'logarithmic scale':['scales','log'],'invert scale':['scales','invert'],'upside down':['scales','invert'],'indexed to 100':['scales','indexed'],'session shading':['scales','sessions'],'previous day high and low':['scales','prevDay'],'zoom buttons':['scales','nav'],
    'gradient background':['canvas','gradient'],'vertical grid lines':['canvas','gridV'],'upright grid lines':['canvas','gridV'],'horizontal grid lines':['canvas','gridH'],'level grid lines':['canvas','gridH'],'grid lines':['canvas','gridV','gridH'],'grid':['canvas','gridV','gridH'],'watermark':['canvas','watermark']
  };
  function settingAction(q){
    const tab=q.replace(/^(?:open|show|go to|switch to|select|view) (?:the )?/,'');
    if(SETTING_TABS[tab]&&tab!=='candles')return()=>Pro.settings(SETTING_TABS[tab]);
    if(/^(?:save|apply|confirm) (?:the )?(?:chart )?settings$/.test(q))return()=>{const b=$('#setSave');if(!b)throw Error('Chart settings is not open.');b.click()};
    if(/^(?:cancel|discard|close) (?:the )?(?:chart )?settings$/.test(q))return()=>{const b=$('#tvx');if(b)b.click()};
    if(/^(?:reset|restore) (?:the )?(?:chart )?settings (?:to )?defaults?$/.test(q))return()=>{Pro.settings();$('#setReset')?.click();$('#setSave')?.click()};
    const change=/^(show|hide|enable|disable|turn on|turn off) (?:the )?(.+)$/.exec(q);
    if(change&&SETTING_SWITCHES[change[2]])return()=>{
      const [tab,...keys]=SETTING_SWITCHES[change[2]],open=!!$('#setSave'),want=/^(show|enable|turn on)$/.test(change[1]);Pro.settings(tab);
      for(const key of keys){const el=$('#dlg').querySelector('[data-o="'+key+'"]');if(el&&el.checked!==want){el.checked=want;el.dispatchEvent(new Event('change',{bubbles:true}))}}
      if(!open)$('#setSave')?.click();return (want?'Enabled ':'Disabled ')+change[2];
    };
    const choice=/^(?:set|change) (?:the )?(time ?zone|decimal places|text size|crosshair line|space on the right) to (.+)$/.exec(q);
    if(choice)return()=>{
      const map={'timezone':['symbol','tz'],'time zone':['symbol','tz'],'decimal places':['symbol','dg'],'text size':['scales','fs'],'crosshair line':['scales','crossStyle'],'space on the right':['canvas','right']};
      const [tab,key]=map[choice[1]],open=!!$('#setSave');Pro.settings(tab);const select=$('#dlg').querySelector('[data-s="'+key+'"]');
      const value=choice[2].toLowerCase(),option=Array.from(select.options).find(x=>x.textContent.toLowerCase()===value||x.value.toLowerCase()===value);
      if(!option){if(!open)$('#tvx')?.click();throw Error('That setting value is not available.')}
      select.value=option.value;select.dispatchEvent(new Event('change',{bubbles:true}));if(!open)$('#setSave')?.click();return 'Updated '+choice[1];
    };
    const NAMED={red:'#f23645',green:'#089981',blue:'#2962ff',white:'#ffffff',black:'#000000',orange:'#ff9800',purple:'#ab47bc',yellow:'#f1bf56',grey:'#787b86',gray:'#787b86',pink:'#ff66aa',teal:'#00bcd4',gold:'#d9b45b'};
    const cn=Object.keys(NAMED).join('|');
    const candle=new RegExp('^(?:set|change|make|turn|switch|colou?r|paint)(?: all)?(?: of)?(?: the| my)?(?: (bullish|bearish|rising|falling|up|down|'+cn+'))? candles?(?: colou?rs?)?(?: (?:to|into|as))? (#[0-9a-f]{6}|'+cn+')$').exec(q);
    if(candle)return()=>{
      const rgb=h=>{h=h.replace('#','');return[0,2,4].map(i=>parseInt(h.slice(i,i+2),16))},dist=(a,b)=>Math.hypot(...rgb(a).map((v,i)=>v-rgb(b)[i]));
      const to=NAMED[candle[2]]||candle[2],who=candle[1];let sides;
      if(!who)sides=['up','dn'];
      else if(/^(bullish|rising|up)$/.test(who))sides=['up'];
      else if(/^(bearish|falling|down)$/.test(who))sides=['dn'];
      else{ // named by how they look now, e.g. "the white candles"
        const here=NAMED[who],du=dist(K.up||'#000000',here),dd=dist(K.dn||'#000000',here);
        if(Math.min(du,dd)<140)sides=[du<=dd?'up':'dn'];
        else if(who==='white'||who==='green'||who==='blue')sides=['up'];
        else if(who==='black'||who==='red')sides=['dn'];
        else throw Error('No candles are '+who+' right now. Say bullish or bearish candles instead.');
      }
      for(const side of sides)(P.colors||={})[side]=to;saveP();applyColours();
      return (sides.length>1?'All candles':sides[0]==='up'?'Bullish candles':'Bearish candles')+' are now '+(candle[2])+'.';
    };
    const color=/^(?:set|change|make|turn|switch|paint) (?:the |my )?(?:chart )?(bullish candles?|rising candles?|bearish candles?|falling candles?|background|crosshair|vertical grid lines|horizontal grid lines)(?: colo[u]?r)? (?:to |into |as )?(#[0-9a-f]{6}|red|green|blue|white|black|orange|purple|yellow|grey|gray|pink)$/.exec(q);
    if(color)return()=>{
      const keys={'bullish candle':'up','bullish candles':'up','rising candle':'up','rising candles':'up','bearish candle':'dn','bearish candles':'dn','falling candle':'dn','falling candles':'dn',background:'bg',crosshair:'cross','vertical grid lines':'gridV','horizontal grid lines':'gridH'},palette={red:'#f23645',green:'#089981',blue:'#2962ff',white:'#ffffff',black:'#000000',orange:'#ff9800',purple:'#ab47bc',yellow:'#f1bf56',grey:'#787b86',gray:'#787b86',pink:'#ff66aa'};
      (P.colors||={})[keys[color[1]]]=palette[color[2]]||color[2];saveP();applyColours();return 'Chart colour changed.';
    };
    return null;
  }
  // A bounded registry of real workspace handlers. Names and paraphrases
  // resolve directly without a model round trip. No arbitrary selectors,
  // trading execution, account mutations, or synthetic "done" responses.
  let replayOpening=null;
  async function openReplay(){
    view('chart');
    if(replayOpening)await replayOpening;
    if(Rep.on)return;
    if(!replayOpening)replayOpening=Rep.start().finally(()=>{replayOpening=null});
    return replayOpening;
  }
  function openHazwayWorkspace(hash,tradeBook){
    // Only fixed navigational destinations, never an order or settings change.
    if(window.parent!==window&&new URLSearchParams(location.search).get('workspace')==='scanner'){
      window.parent.postMessage({type:'hazway-workspace-nav',target:hash,tradeBook},location.origin);
    }else{if(hash==='results'&&typeof tradeBook==='string'&&/^(?:gold-)?(?:all|open|closed|today|today-open|today-closed)$/.test(tradeBook))try{sessionStorage.setItem('hazwayJarvisTradeBook',tradeBook)}catch{}location.assign('/scanner#'+hash);}
  }
  function workspaceAction(q){
    const target=q.replace(/[’']/g,'').replace(/^(?:(?:open|show|view|go to|switch to|take me to|bring up|pull up) (?:the |my )?)/,'');
    if(/^(?:our |my |all |the )?(?:(?:paper|recent|previous|past|closed|todays?|open|gold|xauusd) ){0,4}(?:trades|trade history|trade book|trade log|positions)(?: (?:weve|we ve|we have|we) (?:made|taken|opened|closed)| today| so far)?$/.test(target)){
      const qualifiers=target.split(/\b(?:trades|trade history|trade book|trade log|positions)\b/)[0];
      const day=/\btoday/.test(target),closed=/\bclosed\b/.test(qualifiers),opened=/\bopen\b/.test(qualifiers)||/^open (?:paper )?(?:positions|trades)$/.test(q),gold=/\b(?:gold|xauusd)\b/.test(qualifiers);
      const scope=(gold?'gold-':'')+(day?(closed?'today-closed':opened?'today-open':'today'):closed?'closed':opened?'open':'all');
      return()=>openHazwayWorkspace('results',scope);
    }
    const views=[
      [/^(?:chart|main chart|candlestick chart)$/,()=>{view('chart');openTray(false)}],
      [/^(?:jarvis|jarvis chat|chat|conversation)$/,()=>quantChat(true)],
      [/^(?:tests|tester|backtests|test panel|strategy tester)$/,()=>{openTray(true);tab('results')}],
      [/^(?:order ?flow|bubbles|bookmap|absorption|heat ?map)$/,()=>{openTray(true);tab('flow')}],
      [/^(?:market replay|bar replay|replay)$/,openReplay],
      [/^(?:show |add |turn on )?(?:quote liquidity |liquidity |order flow )?heat ?map(?: on)?$/,()=>window.QuoteHeatmap.set(true)],
      [/^(?:(?:remove|hide|stop|turn off) (?:the )?(?:quote liquidity |liquidity |order flow )?heat ?map|heat ?map off)$/,()=>window.QuoteHeatmap.set(false)],
      [/^(?:footprint|footprint chart|show footprint|order flow footprint|footprints?(?: on)?)$/,()=>Footprint.set(true)],
      [/^(?:footprint off|hide footprint|stop footprint|turn off footprint|footprints? off)$/,()=>Footprint.set(false)],
      [/^(?:scalp|scalp mode|scalping|scalp assistant|scalping mode|start scalping)$/,()=>Playbook.set('scalp')],
      [/^(?:swing|swing mode|swing trade|swing assistant)$/,()=>Playbook.set('swing')],
      [/^(?:playbook off|scalp off|swing off|stop scalping|stop playbook|scalp mode off)$/,()=>Playbook.set('off')],
      [/^(?:simple|simple view|simple chart|clean chart|clean view|declutter|declutter chart|less clutter|tidy chart|make it simple)$/,()=>simpleView(true)],
      [/^(?:full view|full chart|show everything|all indicators back|normal view)$/,()=>simpleView(false)],
      [/^(?:results|backtest results)$/,()=>{openTray(true);tab('results')}],
      [/^(?:scripts|saved scripts|my scripts)$/,()=>{openTray(true);tab('scripts')}],
      [/^(?:reports|test reports)$/,()=>{openTray(true);tab('reports')}],
      [/^(?:watches|saved watches)$/,()=>{openTray(true);tab('watches')}],
      [/^(?:paper account|paper trading account)$/,()=>{openTray(true);tab('paper')}],
      [/^(?:chart settings|settings|preferences)$/,()=>Pro.settings()],
      [/^(?:chart type|chart styles|candle settings)$/,chartTypeDlg],
      [/^(?:layout|layouts|chart layouts)$/,layouts],
      [/^(?:object tree|object list|drawing list|objects)$/,()=>More.tree()],
      [/^(?:data window|candle details|price data window)$/,()=>{view('chart');More.dataWindow(true)}],
      [/^(?:indicator templates|study templates)$/,()=>More.templates()],
      [/^(?:drawing tools|all drawing tools|tool list|drawing toolbar)$/,()=>{view('chart');document.body.classList.add('drawing');More.allTools()}],
      [/^(?:compare|compare markets|market comparison|spread chart)$/,()=>More.compare()],
      [/^(?:gold call markers|gold signals|signal markers|research labels|research markers)$/,markersDlg],
      [/^(?:lot size calculator|lot calculator|lots calculator|position size calculator|risk calculator|position sizing)$/,()=>Coach.open('lots')],
      [/^(?:trading coach|trader coach|trade journal|trading journal|journal|blind practice|blind drill|trading practice|trading lessons|learn trading)$/,()=>Coach.open(/journal/.test(target)?'journal':/practice|drill/.test(target)?'practice':/lessons|learn/.test(target)?'lessons':'home')],
      [/^(?:position list|positions and trade log|trade log|bot history|open positions|current positions|live position|live positions|live trades|current live trade)$/,botDlg],
      [/^(?:history|older history|load older history|historical data)$/,historyMenu],
      [/^(?:go to date|date picker|calendar)$/,()=>More.goToDate()],
      [/^(?:testing settings|test settings)$/,()=>$('#setBtn').click()],
      [/^(?:market search|symbol search|markets)$/,()=>symbolSearch()],
      [/^(?:about hazview|about)$/,()=>$('#brand').click()],
      [/^(?:scanner|hazway auto|trading dashboard)$/,()=>openHazwayWorkspace('live')],
      [/^(?:trade room|gold trade room|hazway trade room)$/,()=>openHazwayWorkspace('trade-room')],
      [/^(?:workspace|all apps|hazway workspace)$/,()=>openHazwayWorkspace('workspace')],
      [/^(?:command centre|command center|core)$/,()=>openHazwayWorkspace('workspace-command')],
      [/^(?:strategy os|hazway os)$/,()=>openHazwayWorkspace('workspace-os')],
      [/^(?:hazway city|city)$/,()=>openHazwayWorkspace('workspace-city')],
      [/^(?:scanner desk|scanner home)$/,()=>openHazwayWorkspace('live')],
      [/^(?:scanner flow)$/,()=>openHazwayWorkspace('flow')],
      [/^(?:3d brain|scanner brain)$/,()=>openHazwayWorkspace('brain')],
      [/^(?:gold signal bot|published signal calls)$/,()=>openHazwayWorkspace('workspace-gold')],
      [/^(?:strategy league|strategy competition)$/,()=>openHazwayWorkspace('workspace-competition')],
      [/^(?:missed opportunities|missed setups|skipped trades)$/,()=>openHazwayWorkspace('workspace-skipped')],
      [/^(?:weekly review)$/,()=>openHazwayWorkspace('workspace-review')],
      [/^(?:external signal research|external research)$/,()=>openHazwayWorkspace('workspace-external')],
      [/^(?:hazview screener|market screener)$/,()=>openHazwayWorkspace('workspace-screener')],
      [/^(?:bots and agents|all agents)$/,()=>openHazwayWorkspace('bots')],
      [/^(?:risk settings)$/,()=>openHazwayWorkspace('settings')],
      [/^(?:training centre|training center)$/,()=>openHazwayWorkspace('workspace-training')],
      [/^(?:trading groups)$/,()=>openHazwayWorkspace('workspace-groups')],
    ];
    // Only explicit navigation phrases or unambiguous exact panel names.
    for(const [re,fn] of views)if(re.test(target)&&!/^show (?:the )?(?:research labels|research markers)$/.test(q))return fn;
    if(/^(?:reset (?:the )?(?:zoom|chart view)|fit (?:the )?chart|centre (?:the )?chart|center (?:the )?chart)$/.test(q))return()=>{view('chart');const ch=cell().chart;ch.off=6;ch.pz=1;ch.po=0;ch.paint()};
    if(/^(?:close|hide) (?:the )?(?:dialog|window|menu|panel)$/.test(q))return()=>{if($('#dlg')?.open)$('#dlg').close();$('#pop').hidden=true;};
    if(/^(?:hide|close) (?:the )?data window$/.test(q))return()=>More.dataWindow(false);
    if(/^(?:hide|close) (?:the )?(?:tests|tester|test panel|pine editor and tester)$/.test(q))return()=>openTray(false);
    if(/^(?:hide|close) (?:the )?(?:drawing tools|drawing toolbar)$/.test(q))return()=>{document.body.classList.remove('drawing');Draw.pick(null)};
    if(/^(?:exit|leave|close) full ?screen$/.test(q))return()=>document.fullscreenElement?document.exitFullscreen():true;
    if(/^(?:take|save|capture) (?:a )?(?:screenshot|picture)(?: of (?:the |my )?chart)?$/.test(q))return()=>Pro.snapshot();
    if(/^(?:download|export) (?:the )?(?:chart data|candles|price history)$/.test(q))return exportData;
    const layout=/^(?:show|use|switch to|change to|set) (?:the )?(one|two|four|six|eight|sixteen|1|2|4|6|8|16) charts?$/.exec(q);
    if(layout)return()=>{view('chart');setLayout(({one:1,two:2,four:4,six:6,eight:8,sixteen:16})[layout[1]]||+layout[1])};
    const date=/^(?:go to|jump to) (?:date )?(\d{4}-\d{2}-\d{2})$/.exec(q);
    if(date)return()=>{const d=new Date(date[1]+'T00:00:00Z');if(!Number.isFinite(+d)||d.toISOString().slice(0,10)!==date[1])throw Error('Invalid date');view('chart');return goTo(+d/1000)};
    const toggles=[
      [/^(?:show|enable|turn on) (?:the )?volume$/,()=>{P.volume=true;saveP();cells.forEach(c=>c.chart.paint())}],
      [/^(?:hide|disable|turn off) (?:the )?volume$/,()=>{P.volume=false;saveP();cells.forEach(c=>c.chart.paint())}],
      [/^(?:(?:show|enable|turn on) )?(?:daily|session|each day) volume profile$/,()=>setVp('session')],
      [/^(?:(?:show|enable|turn on) )?(?:visible range|visible) volume profile$/,()=>setVp('visible')],
      [/^(?:(?:show|enable|turn on) )?(?:time price opportunity|tpo)$/,()=>setVp('tpo')],
      [/^(?:hide|remove|turn off|disable) (?:the )?(?:volume profile|profile|tpo)$/,()=>setVp('')],
      [/^(?:hide|disable|turn off) (?:the )?(?:chart )?patterns$/,()=>{P.patterns=false;saveP();cells.forEach(c=>c.chart.paint())}],
      [/^(?:enable|turn on|show) (?:magnet|snap to candles)$/,()=>{if(!Draw.st.magnet)Draw.toggle('magnet')}],
      [/^(?:disable|turn off|hide) (?:magnet|snap to candles)$/,()=>{if(Draw.st.magnet)Draw.toggle('magnet')}],
      [/^(?:lock|lock all) (?:the )?drawings$/,()=>{if(!Draw.st.lock)Draw.toggle('lock')}],
      [/^(?:unlock|unlock all) (?:the )?drawings$/,()=>{if(Draw.st.lock)Draw.toggle('lock')}],
      [/^hide (?:all |the )?drawings$/,()=>{if(!Draw.st.hide)Draw.toggle('hide')}],
      [/^show (?:all |the )?drawings$/,()=>{if(Draw.st.hide)Draw.toggle('hide')}],
      [/^(show|hide) (?:the )?(?:exact scanner zones|scanner zones|live zone marks|live zones|algorithm diagnostics|rejected markers|rejected setups|replay markers|research labels|research markers)$/,()=>{const show=q.startsWith('show '),key=/scanner zones/.test(q)?'exactScannerZones':/live zone/.test(q)?'liveZoneMarks':/rejected/.test(q)?'skippedMarks':/replay/.test(q)?'replayMarks':'algorithmResearchMarks';P[key]=show;if(show)restoreLayer(cell().sym,key==='exactScannerZones'?'zones':'research');saveP();markerPaint()}],
    ];
    for(const [re,fn] of toggles)if(re.test(q))return fn;
    // All drawing-tool selections are available by their real label. Tools
    // needing anchors stay selected instead of inventing arbitrary points.
    const tool=/^(select|use|open|pick|draw) (?:a |an |the )?(.+?)(?: tool)?$/.exec(q);
    if(tool){const name=tool[2];const match=Object.entries(Draw.TOOLS).find(([id,v])=>id===name||v[0].toLowerCase().replace(/ \(.*\)$/,'')===name);if(match&&!(tool[1]==='draw'&&['trend','fib','long','short'].includes(match[0])))return()=>{view('chart');document.body.classList.add('drawing');Draw.pick(match[0]);return 'Selected '+match[1][0]+'. Tap the chart to place its points.'}}
    return null;
  }
  const basicPriority=text=>{const q=commandWords(text);return clearChartIntent(q)||!!removeIndicatorIntent(q)||!!settingAction(q)||!!workspaceAction(q)||!!(/^add (?:the )?(.+?)(?: indicator)?$/.test(q)&&indicatorId(q.replace(/^add (?:the )?/,'').replace(/ indicator$/,'')))||/ at (?:the )?(?:current|last displayed) price$/.test(q)||/^(?:remove|clear|delete) (?:all )?(?:the |my )?drawings$/.test(q)||/^(restore|show) (?:the )?(?:chart )?overlays$/.test(q);};
  function command(text, dry, waitForAction=false) {
    const q=commandWords(text);if(!q||q.length>180)return false;
    const go=f=>{if(dry)return true;if(waitForAction)return Promise.resolve().then(f).then(r=>r??true);try{Promise.resolve(f()).catch(e=>toast(e.message))}catch(e){toast(e.message)}return true;};let m;
    if(clearChartIntent(q))return go(clearChart);
    if(/^(restore|show) (?:the )?(?:chart )?overlays$/.test(q))return go(restoreOverlays);
    const removal=removeIndicatorIntent(q);if(removal)return go(()=>removeIndicators(removal));
    const setting=settingAction(q);if(setting)return go(setting);
    const workspace=workspaceAction(q);if(workspace)return go(workspace);
    if(/^(?:draw|mark|add) (?:a )?(?:horizontal )?(?:line|level) at (?:the )?(?:current|last displayed) price$/.test(q))return go(()=>{const c=cell(),d=c.chart.d,n=nOf(c.tf,d);if(!n)throw Error('No chart candles');view('chart');Draw.add(c.sym,'hline',[{t:d.t[n-1],p:d.c[n-1]}],{text:'Displayed price',by:'jv',tag:'manual'});return 'Displayed-price line drawn.';});
    if (/^(show |turn on |put (up |on )?|add )?(the |my )?(bot|hazway( auto)?) trades?( on( the)? chart)?$/.test(q)) return go(showBot);
    if (q === 'toggle bot trades') return go(() => P.bot === false || !Object.values(BOT).some(r => r.length) ? showBot() : botShow(false));
    if (/^(hide|remove|clear|turn off) (the |my )?(bot|hazway( auto)?) trades?$/.test(q)) return go(() => botShow(false));
    if (/^(open |show )?(the |my )?(pine |script )?(editor|scripts?)$/.test(q)) return go(() => Editor.open());
    if ((m = /^(?:new|create|make)(?: an?| a new)? (indicator|strategy)$/.exec(q))) return go(() => Editor.create(m[1]));
    if (/^(go )?full ?screen$/.test(q)) return go(fullScreen);
    if ((m = /^(?:add|show|put on|enable) (?:the )?(.+?)(?: indicator)?$/.exec(q))) { const id=indicatorId(m[1]);if(id)return go(()=>{view('chart');return addIndicator(INDICATORS.find(i=>i.id===id))});const name=m[1].replace(/ indicator$/,'').trim(),saved=S.scripts.filter(s=>String(s.name).toLowerCase()===name);if(saved.length===1)return go(()=>{view('chart');return attach(saved[0])});if(/^(?:my indicator|my study|my hazway indicator)$/.test(name)){const mine=S.scripts.find(s=>s.lib==='b-sdp'||/hazway|sdp/i.test(s.name));if(mine)return go(()=>{view('chart');return attach(mine)})}}

    if (/^(?:add|show|put on) my (?:indicator|study)$/.test(q)){const mine=S.scripts.find(s=>s.lib==='b-sdp'||/hazway|sdp/i.test(s.name));if(mine)return go(()=>attach(mine));}
    if (/^(?:undo|undo (?:that|it|last drawing|the last drawing))$/.test(q))return go(()=>undoChart().then(m=>m||Draw.undo()));
    if (/^redo(?: last drawing)?$/.test(q))return go(()=>Draw.redo());
    if (/^(remove|clear|delete) (all )?(the |my )?drawings$/.test(q)) return go(() => { const sym=cell().sym;Draw.clear(sym);S.draws=S.draws.filter(d=>(d.sym||GOLD)!==sym);syncDraws();Jarvis.stop(sym);toast('Drawings removed. Undo brings them back.'); });
    if (/^(open |show )?(the )?indicators$/.test(q)) return go(indicators);
    if (/^(open |show )?(the )?alerts?$/.test(q)) return go(alertsDlg);
    if (/^(open |show |run )?(the )?screener$/.test(q)) return go(screener);
    if ((m = /^(?:set (?:an )?alert|alert me) (?:at |on )?([\d.,]+)$/.exec(q))) return go(() => { const v = +m[1].replace(/,/g, ''), c = cell(); alerts.push({ id: uid(), sym: c.sym, conds: [{ kind: 'cross', value: v }], on: true, label: 'crossed ' + v }); saveA(); toast(`Alert set at ${v}`); });
    if ((m = /^(?:go to |switch to |change to |show )?(?:the )?(\d+|one|two|three|four|five|ten|fifteen|thirty|forty)[ -]?(tick|second|minute|min|hour|day)s?(?: chart)?$/.exec(q))) return go(() => { const n = WORDS[m[1]] || +m[1]; return pickTf(n + { tick: 'T', second: 's', minute: 'm', min: 'm', hour: 'h', day: 'D' }[m[2]]); });
    if ((m = /^(?:switch to |change to |go to |show )?(gold|silver|nasdaq|bitcoin|ethereum|dow|oil|dollar index|euro|pound)$/.exec(q))) return go(() => openMarket({ gold: 'XAUUSD', silver: 'XAGUSD', nasdaq: 'NAS100', bitcoin: 'BTCUSD', ethereum: 'ETHUSD', dow: 'US30', oil: 'USOIL', 'dollar index': 'DXY', euro: 'EURUSD', pound: 'GBPUSD' }[m[1]]));
    if ((m = /^(?:draw|use)(?: a| the)? (trend ?line|horizontal line|fib|fibonacci|rectangle|long position|short position)$/.exec(q))) return go(() => Draw.pick({ 'trend line': 'trend', trendline: 'trend', 'horizontal line': 'hline', fib: 'fib', fibonacci: 'fib', rectangle: 'rect', 'long position': 'long', 'short position': 'short' }[m[1]]));
    if (/^(light|white) (theme|mode|chart)$/.test(q)) return go(() => theme('light'));
    if (/^(dark|black) (theme|mode|chart)$/.test(q)) return go(() => theme('dark'));
    if (/^(show |turn on )?volume profile$/.test(q)) return go(() => setVp('visible'));
    if (/^(show |find )?(chart )?patterns$/.test(q)) return go(() => { P.patterns = true; saveP(); cells.forEach(c => c.chart.paint()); });
    if (/^(start )?(bar |market )?replay$/.test(q)) return go(openReplay);
    if (/^(stop|end) replay$/.test(q)) return go(() => { if (Rep.on) Rep.stop(); });
    if (/^(show |hide |toggle )?(the )?watch ?list$/.test(q)) return go(() => toggleWatch(q.startsWith('show ')?true:q.startsWith('hide ')?false:undefined));
    return false;
  }
  window.TVBasic=command;window.TVBasicPriority=basicPriority;
  window.TVVoiceCatalog=()=>({tools:Object.values(Draw.TOOLS).map(v=>v[0]),indicators:INDICATORS.map(i=>i.name),settings:[...Object.keys(SETTING_TABS),...Object.keys(SETTING_SWITCHES),'time zone','decimal places','text size','crosshair line','space on the right','candle colours']});
  window.TVCmd = (text, dry) => { if (!dry) snapChart('"' + String(text).slice(0, 40) + '"'); return Jarvis.handle(text, dry, command); };

  setTimeout(() => document.querySelector('#boot')?.remove(), 25000);
  /* links from the bot site, such as /quant#screener, open that panel straight away */
  function openFromLink() {
    const go = { markets, coach:()=>Coach.open(), lots:()=>Coach.open('lots'), journal:()=>Coach.open('journal'), practice:()=>Coach.open('practice'), screener, alerts: alertsDlg, bot: botDlg, markers: markersDlg, layouts, indicators, compare: () => More.compare(), settings: () => Pro.settings(), orderflow:()=>{openTray(true);tab('flow')}, replay:()=>openReplay().catch(e=>toast(e.message)), jarvis:()=>quantChat(true) }[location.hash.slice(1)];
    if (!go) return; history.replaceState(null, '', location.pathname + location.search); go();
    if (go === screener) $('#sm')?.click();
  }
  async function start() {
    pins().forEach(defineTf);
    P.custom.forEach(n => { try { defineTf(n); } catch { } });
    header(); toolbar(); theme(P.theme); document.body.classList.add('notray');
    if (P.simple === undefined) { P.simple = { volume: P.volume, vp: P.vp, patterns: P.patterns, research: P.algorithmResearchMarks, skipped: P.skippedMarks, replay: P.replayMarks, params: {} }; P.volume = false; P.vp = ''; P.patterns = false; P.algorithmResearchMarks = false; P.skippedMarks = false; P.replayMarks = false; saveP(); }
    if (innerWidth >= 861) { S.set.nochat = true; document.body.classList.add('nochat'); } else view('chart');
    const code = $('#tabs'); code?.addEventListener('click', () => openTray(true));
    setInterval(tickLoop, 500); stream(); setInterval(stream, 2000); document.addEventListener('visibilitychange',resumeFeed);
    window.addEventListener('pagehide',suspendFeed);
    window.addEventListener('pageshow',event=>{if(event.persisted)resumeFeed();});
    window.addEventListener('online',resumeFeed);
    Pro.init(); More.init(); applyColours(); document.querySelector('#boot')?.remove(); setTimeout(openFromLink, 800); addEventListener('hashchange', openFromLink); pollBot().catch(() => { }); setInterval(() => { if (document.hidden) return; if (Object.values(BOT).some(r => r.some(x => x.status === 'OPEN')) || Date.now() - lastBotPoll > 5000) pollBot().catch(() => { }); }, 2000); setInterval(()=>pollMarkers().catch(()=>{}),2000); setTimeout(() => pollBot().catch(() => { }), 2500);
    pollQuotes(); setInterval(() => pollQuotes().catch(() => { }), 15000);
    setInterval(pollHistory,5000);
  }
  async function refreshAnalysis(sym, tfs) {
    if (Rep.on || MK[sym].spreadOf) return;
    const now=Date.now()/1000;
    const due=tfs.filter(tf=>{
      if(special(tf))return false;
      const res=resOf(tf), d=RAW[sym+':'+res];
      if(!d?.t.length)return false;
      const i=d.complete.lastIndexOf(true);
      return i<0 || now>=d.t[i]+2*res*60;
    });
    if(due.length)await live(due.map(tf=>({sym,tf})));
  }
  /* Ctrl+Z undoes the last big thing: clear chart, clear drawings, or a Jarvis command. Ctrl+Shift+Z or Ctrl+Y redoes it.
     Drawing edits keep using the drawing tools' own undo, which takes over as soon as you draw something new. */
  const UNDO = [], REDO = [];
  const chartState = () => ({ P: JSON.stringify(P), O: JSON.stringify(O), scripts: cells.map(c => [...c.scripts]), sel: S.sel, draws: JSON.stringify(Draw.everything()), depth: Draw.depth() });
  const stateKey = s => s.P + s.O + JSON.stringify(s.scripts) + s.draws;
  function snapChart(label) { const s = chartState(); s.label = label; UNDO.push(s); if (UNDO.length > 40) UNDO.shift(); REDO.length = 0; }
  async function restoreChart(s) {
    for (const k of Object.keys(P)) delete P[k]; Object.assign(P, JSON.parse(s.P));
    for (const k of Object.keys(O)) delete O[k]; Object.assign(O, JSON.parse(s.O));
    cells.forEach((c, i) => { if (s.scripts[i]) c.scripts = [...s.scripts[i]]; });
    S.sel = s.sel;
    const all = Draw.everything(); for (const k of Object.keys(all)) delete all[k]; Object.assign(all, JSON.parse(s.draws)); Draw.save();
    syncDraws(); try { applyColours(); } catch {}
    for (const c of cells) { try { botApply(c); } catch {} await drawCell(c); }
    botPl(); saveP(); save('ui'); tab();
  }
  async function undoChart() {
    const now = chartState(), cur = stateKey(now); let s;
    while (UNDO.length) { s = UNDO.pop(); if (stateKey(s) !== cur) break; s = null; }   // skip steps that changed nothing
    if (!s) return '';
    now.label = s.label; REDO.push(now); await restoreChart(s);
    return 'Undid ' + s.label + '. Ctrl+Shift+Z puts it back.';
  }
  async function redoChart() {
    const now = chartState(), cur = stateKey(now); let s;
    while (REDO.length) { s = REDO.pop(); if (stateKey(s) !== cur) break; s = null; }
    if (!s) return '';
    now.label = s.label; UNDO.push(now); await restoreChart(s);
    return 'Put back ' + s.label + '.';
  }
  window.addEventListener('keydown', e => {   // on window, so this runs before the drawing tools' own Ctrl+Z
    if (!(e.ctrlKey || e.metaKey) || e.altKey || e.isComposing) return;
    const k = e.key.toLowerCase(); if (k !== 'z' && k !== 'y') return;
    if (/INPUT|TEXTAREA|SELECT/.test(e.target?.tagName || '') || e.target?.isContentEditable) return;
    const redo = k === 'y' || e.shiftKey, top = (redo ? REDO : UNDO).at(-1);
    if (!top || (!redo && Draw.depth() > top.depth)) return;   // nothing big to undo, or you have drawn since: let the drawing undo handle it
    e.preventDefault(); e.stopImmediatePropagation();
    (redo ? redoChart : undoChart)().then(m => { if (m) toast(m); else (redo ? Draw.redo() : Draw.undo()); }).catch(x => toast(x.message || String(x)));
  }, true);
  /* Tap the market name or timeframe in the chart's top-left legend to change them. */
  document.addEventListener('click', e => {
    const t = e.target.closest?.('#cells .leg .px b, #cells .leg .px .hvInterval'); if (!t) return;
    const c = cells.find(x => x.el.contains(t)); if (c) setActive(cells.indexOf(c));
    e.preventDefault(); e.stopPropagation();
    t.tagName === 'B' ? symbolSearch() : intervals();
  }, true);
  /* Single-key shortcuts. C clears the chart, Shift+C clears only drawings, R jumps back to the latest candle, ? lists them. */
  function clearDrawings(){snapChart('clear drawings');const sym=cell().sym;Draw.clear(sym);S.draws=S.draws.filter(d=>(d.sym||GOLD)!==sym);syncDraws();Jarvis.stop(sym);return 'Drawings removed. Ctrl+Z brings them back.'}
  function shortcutKey(e){
    if(e.ctrlKey||e.metaKey||e.altKey||e.isComposing||e.repeat)return;
    if(/INPUT|TEXTAREA|SELECT/.test(e.target?.tagName||'')||e.target?.isContentEditable||$('#dlg')?.open)return;
    const k=e.key.toLowerCase();let run;
    if(k==='c')run=e.shiftKey?async()=>clearDrawings():clearChart;
    else if(k==='r'&&!e.shiftKey)run=async()=>{const ch=cell().chart;Object.assign(ch,{off:6,pz:1,po:0,w:7});ch.paint();return 'Back at the latest candle.'};
    else if(e.key==='?')run=async()=>'C clear chart · Shift+C clear drawings · R latest candle · Ctrl+Z undo · / indicators';
    if(!run)return;
    e.preventDefault();e.stopImmediatePropagation();
    run().then(m=>toast(m)).catch(x=>toast(x.message||String(x)));
  }
  document.addEventListener('keydown',shortcutKey,{capture:true});
  return { refreshAnalysis, pins, ui: { goTf, P, saveP, apply: () => applyColours(), theme, typeOf, chartType, PRESETS, search: symbolSearch, ring, goTo, alerts: alertsDlg }, start, ensureBack, setRange, goTo, onTick, botApply, volume, command, clearChart, removeIndicators, theme, addIndicator, P, findPatterns, bins, openTray };
})();
window.TV = TV;

// On the website questions go to Jarvis, so the local model picker does not apply there.
if (!['127.0.0.1', 'localhost'].includes(location.hostname)) document.querySelector('#model').style.display = 'none';
