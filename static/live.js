/* Live trade desk: formatting, progress track, balance tone, and the cards on /scanner.
   Pure helpers are shared with Node tests. The page talks only to its own /api/scanner/live. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.HazwayLive = api;
})(typeof self !== "undefined" ? self : this, function () {
  const GBP=typeof module==="object"&&module.exports?require("./gbp.js"):window.HazwayGBP;
  const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function pipSize(sym, digits, price) {
    const s = String(sym || "").toUpperCase();
    if (s.includes("JPY")) return 0.01;
    if (s.startsWith("XAU") || s.startsWith("XAG")) return 0.1;
    if (digits != null && digits <= 2) return 1;
    if (digits === 3) return 0.01;
    if (price != null && price >= 50) return price < 500 ? 0.01 : 1;
    return 0.0001;
  }

  function rMultiple(side, entry, stop, price) {
    const e = +entry, sl = +stop, px = +price, risk = Math.abs(e - sl);
    if (![e, sl, px].every(Number.isFinite) || risk <= 0) return null;
    return ((side === "BUY" ? px - e : e - px) / risk);
  }

  function mood(r, band) {
    band = band == null ? 0.08 : band;
    if (r == null || !Number.isFinite(+r)) return "flat";
    if (r > band) return "up";
    if (r < -band) return "dn";
    return "flat";
  }

  function balanceTone(pnl, eps) {
    eps = eps == null ? 0.005 : eps;
    if (pnl == null || !Number.isFinite(+pnl)) return "flat";
    if (pnl > eps) return "up";
    if (pnl < -eps) return "dn";
    return "flat";
  }

  function tickDir(prev, now, eps) {
    eps = eps == null ? 1e-9 : eps;
    if (prev == null || now == null || !Number.isFinite(+prev) || !Number.isFinite(+now)) return "";
    if (now > prev + eps) return "up";
    if (now < prev - eps) return "dn";
    return "";
  }

  function fmtDuration(seconds) {
    const s = Math.max(0, Math.floor(+seconds || 0));
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    if (h) return String(h).padStart(2, "0") + ":" + String(m).padStart(2, "0") + ":" + String(sec).padStart(2, "0");
    return String(m).padStart(2, "0") + "m " + String(sec).padStart(2, "0") + "s";
  }

  function fmtR(r) {
    if (r == null || !Number.isFinite(+r)) return "–";
    return (r >= 0 ? "+" : "") + Number(r).toFixed(2) + "R";
  }

  function fmtPx(v, d) {
    if (v == null || !Number.isFinite(+v)) return "–";
    return Number(v).toFixed(d == null ? 5 : d);
  }

  function progress(side, entry, stop, target, price, be, tp2) {
    const e = +entry, sl = +stop;
    if (entry==null||stop==null||![e, sl].every(Number.isFinite)) return null;
    let tp = target == null || target === "" || +target === 0 ? null : +target;
    let far = tp2 == null || tp2 === "" || +tp2 === 0 ? tp : +tp2;
    const px = price == null || !Number.isFinite(+price) ? e : +price;
    const buy = side === "BUY";
    const aimed = far != null && Number.isFinite(far);
    if (!aimed) far = buy ? e + Math.abs(e - sl) * 2 : e - Math.abs(e - sl) * 2;
    let lo = Math.min(sl, far, e, px), hi = Math.max(sl, far, e, px);
    const b = be == null || be === "" || +be === 0 ? null : +be;
    if (b != null && Number.isFinite(b)) { lo = Math.min(lo, b); hi = Math.max(hi, b); }
    const pad = (hi - lo) * 0.04 || Math.abs(e) * 0.0004 || 0.0001;
    lo -= pad; hi += pad;
    const span = hi - lo || 1;
    const pct = (v) => clamp((+v - lo) / span * 100, 0, 100);
    const marks = { sl: pct(sl), entry: pct(e) }; if(price!=null&&Number.isFinite(+price))marks.now=pct(px);
    if (tp != null && Number.isFinite(tp)) marks.tp = pct(tp);
    if (aimed && (tp == null || Math.abs(far - tp) > 1e-12)) marks.tp2 = pct(far);
    if (b != null) marks.be = pct(b);
    const a = pct(e), c = pct(px);
    return { lo, hi, marks, fill: [Math.min(a, c), Math.max(a, c)], mood: mood(rMultiple(side, e, sl, px)) };
  }

  function pips(sym, delta, digits, price) {
    if (delta == null || !Number.isFinite(+delta)) return null;
    const step = pipSize(sym, digits, price);
    return delta / step;
  }

  function sparkPoints(path, w, h) {
    const a = (path || []).map(Number).filter(Number.isFinite);
    if (a.length < 2) return "";
    const hi = Math.max(...a), lo = Math.min(...a), span = hi - lo || 1;
    return a.map((v, i) => (i / (a.length - 1) * w).toFixed(1) + "," + (h - 2 - (v - lo) / span * (h - 4)).toFixed(1)).join(" ");
  }

  function money(v, c) {
    return GBP.format(v,c);
  }

  function signedMoney(v, c) {
    if (v == null || !Number.isFinite(+v)) return "–";
    return GBP.format(v,c,2,true);
  }

  function fromState(D) {
    if (!D) return { account: null, trades: [], n: 0 };
    if (D.live && D.live.trades) return D.live;
    const paper = D.paper || {}, per = paper.per_r || 0, trades = [];
    const m = D.private && D.mt5 && D.mt5.live ? D.mt5 : null;
    const held = new Set();
    if (m) (m.positions || []).forEach((p) => {
      const side = p.side === "BUY" ? "BUY" : "SELL";
      const r = p.sl ? rMultiple(side, p.open, p.sl, p.now) : null;
      trades.push({
        k: "m" + p.ticket, kind: "mt5", src: p.magic === 20270202 ? "AUTO" : (m.demo ? "MT5 DEMO" : "MT5"),
        sym: p.sym, side, setup: p.setup || p.bot, tf: "", entry: p.open, sl: p.sl, tp: p.tp, now: p.now,
        r: r, cash: p.profit, c: m.currency, lots: p.lots, risk: D.rules && D.rules.risk_pct, opened: p.opened,
        digits: 5, path: [], bot: p.bot,
      });
      held.add(p.sym + "|" + side);
    });
    (D.paper_open || []).forEach((t) => {
      if (m && held.has(t.s + "|" + t.side)) return;
      const px = t.px || [];
      trades.push({
        k: "p" + t.s + t.opened, kind: "paper", src: "PAPER", sym: t.s, side: t.side, setup: t.setup, tf: "M15",
        entry: +px[0], sl: +px[1], tp: +px[2], now: t.now, r: t.r, cash: Number.isFinite(t.r)?t.r*per:null, c: "GBP",
        lots: null, risk: D.rules && D.rules.risk_pct, opened: t.opened, digits: 5, path: t.path || [], bot: "Paper", mark_status:t.mark_status, mark_at:t.mark_at, exit_plan: t.exit_plan,
      });
    });
    let account;
    if (m) {
      const day = (m.equity || 0) - (m.day_start || m.balance || 0);
      account = { c: m.currency, bal: m.equity, balance: m.balance, equity: m.equity, day, open: (m.positions || []).reduce((a, p) => a + (+p.profit || 0), 0), tag: m.demo ? "MT5 demo" : "MT5 real", tone: balanceTone(day), src: "mt5" };
    } else {
      const openR = (D.paper_open || []).reduce((a, t) => a + (+t.r || 0), 0);
      const day = (D.today_r || 0) * per + openR * per;
      account = { c: "GBP", bal: paper.equity, balance: paper.balance, equity: paper.equity, day, open: openR * per, tag: "paper", tone: balanceTone(day), src: "paper" };
    }
    return { ts: D.ts, account, trades, n: trades.length, prices_private: !D.private };
  }

  function exitText(t) {
    const p = t.exit_plan;
    if(t.kind !== "paper" || !p) return "";
    const plan = p.mode === "partials" ? (p.partial?.targets||[]).map(x=>Math.round(x.fraction*100)+"% at +"+x.r+"R ("+fmtPx(x.price,t.digits)+(x.filled?", filled":"")+")").join(" · ")+" · "+(p.partial?.be_after_tp1?"BE floor after TP1 + trailing stop":"original trailing stop retained")+" · "+Math.round((p.partial?.remaining??1)*100)+"% remaining · "+(p.partial?.realized_r??0).toFixed(2)+"R realized" : p.mode === "trailing" ? "No fixed TP · trailing stop" + (p.trail_distance ? " " + fmtPx(p.trail_distance, t.digits) + " price units behind best" : "") :
      p.mode === "time_or_rule" ? "No fixed TP · stop or rule exit" : "Fixed TP " + fmtPx(t.tp, t.digits);
    return (p.manual ? "Owner override · " : "") + plan + " · Current stop " + fmtPx(t.sl, t.digits) + (p.close_by ? " · Exit deadline " + new Date(p.close_by*1000).toLocaleString("en-GB",{timeZone:"Europe/London", day:"numeric", month:"short",hour:"2-digit",minute:"2-digit"}) + " UK" : "");
  }
  function markText(t, now=Date.now()/1000) {
    if(t.kind!=="paper")return "";
    if(!Number.isFinite(t.r))return "Mark unavailable";
    if(!Number.isFinite(t.mark_at)||t.mark_at>now)return "Recorded mark · time unknown";
    return "Recorded mark"+(now-t.mark_at>300?" · stale":"")+" · "+fmtDuration(now-t.mark_at)+" ago";
  }
  function cardHtml(t, now) {
    const buy = t.side === "BUY";
    const px = Number.isFinite(t.now) ? t.now : null;
    const r = Number.isFinite(t.r) ? t.r : null;
    const md = mood(r);
    const track = progress(t.side, t.entry, t.sl, t.tp, px, t.be, t.tp2) || { marks: {}, fill: [0, 0] };
    const dlt = px != null && t.entry != null ? (buy ? px - t.entry : t.entry - px) : null;
    const pip = pips(t.sym, dlt, t.digits, t.entry);
    const unit = pipSize(t.sym, t.digits, t.entry) >= 1 ? "pts" : "pips";
    const age = t.opened ? fmtDuration((now || Date.now() / 1000) - t.opened) : "–";
    const spark = sparkPoints(t.path, 160, 36);
    const entryY = (() => {
      const a = (t.path || []).map(Number).filter(Number.isFinite);
      if (a.length < 2 || t.entry == null) return 18;
      const hi = Math.max(...a, t.entry), lo = Math.min(...a, t.entry), span = hi - lo || 1;
      return 36 - 2 - (t.entry - lo) / span * 32;
    })();
    const mk = (k, lab, cls) => track.marks[k] == null ? "" : `<i class="ltM ${cls}" data-mk="${k}" style="left:${track.marks[k].toFixed(2)}%">${k === "now" ? "<u></u>" : ""}<b>${lab}</b><em>${fmtPx(k === "now" ? px : k === "sl" ? t.sl : k === "tp" ? t.tp : k === "tp2" ? t.tp2 : k === "be" ? t.be : t.entry, t.digits)}</em>${k === "now" ? "" : "<u></u>"}</i>`;
    return `<article class="ltC mood-${md}" data-k="${esc(t.k)}" data-sym="${esc(t.sym)}" data-mood="${md}">
      <header class="ltH">
        <span class="ltLive"><i></i>OPEN</span>
        <b class="ltSym">${esc(t.sym)}</b>
        <span class="ltSide ${buy ? "up" : "dn"}">${buy ? "LONG" : "SHORT"}</span>
        <span class="ltSrc">${esc(t.src)}</span>
        ${t.tf ? `<span class="ltTf">${esc(t.tf)}</span>` : ""}
        <time class="ltDur" data-opened="${t.opened || ""}">${age}</time>
      </header>
      <div class="ltMain">
        <div class="ltPnl">
          <strong class="ltCash ${md === "up" ? "up" : md === "dn" ? "dn" : ""}" data-cash>${signedMoney(t.cash, t.c)}</strong>
          <small data-mark>${esc(markText(t,now))}</small><span class="ltR" data-r>${fmtR(r)}</span>
          <small data-dlt>${dlt == null ? "" : (dlt >= 0 ? "+" : "") + fmtPx(dlt, t.digits) + (pip == null ? "" : " · " + (pip >= 0 ? "+" : "") + pip.toFixed(1) + " " + unit)}</small>
        </div>
        <svg class="ltSpark" viewBox="0 0 160 36" preserveAspectRatio="none" aria-hidden="true">${spark ? `<line class="ltEnt" x1="0" x2="160" y1="${entryY.toFixed(1)}" y2="${entryY.toFixed(1)}"/><polyline points="${spark}" fill="none"/><circle class="ltDot" cx="158" cy="${(spark.split(" ").pop() || "0,18").split(",")[1]}" r="2.4"/>` : ""}</svg>
      </div>
      <div class="ltTrack" role="img" aria-label="Stop, entry, live price and target">
        <div class="ltRail"></div>
        <div class="ltFill" data-fill style="left:${track.fill[0].toFixed(2)}%;width:${Math.max(0.6, track.fill[1] - track.fill[0]).toFixed(2)}%"></div>
        ${mk("sl", "SL", "sl")}${mk("entry", "IN", "in")}${mk("be", "BE", "be")}${mk("tp", "TP", "tp")}${mk("tp2", "TP2", "tp")}${mk("now", "NOW", "now")}
      </div>
      <p data-exit-plan class="note">${esc(exitText(t))}</p>
      <footer class="ltF">
        <span>${esc(t.setup || t.bot || "")}</span>
        <span>${t.risk != null ? t.risk + "% risk" : ""}${t.lots ? " · " + t.lots + " lots" : ""}</span>
        ${t.kind==="paper" && t.sym==="XAUUSD" && /^p\d+$/.test(t.k) && t.exit_plan ? `${t.exit_plan.mode!=="partials" ? `<button type="button" class="btn" data-paper-action="target">Set paper TP</button>${t.setup==="Gold H4 pullback"&&t.side==="SELL"&&t.exit_plan.mode==="trailing"?'<button type="button" class="btn" data-paper-action="partials">Enable 40/40/20 paper exits</button><button type="button" class="btn" data-paper-action="partials_be">40/40/20 + BE after TP1</button>':""}`:""}<button type="button" class="btn" data-paper-action="close">Close paper trade</button>` : ""}
        <button type="button" class="btn" data-livechart="${esc(t.sym)}">Open chart</button>
      </footer>
    </article>`;
  }

  function stageHtml(snap, open, now) {
    const n = (snap.trades || []).length;
    if (!n) return "";
    if (snap.prices_private) return `<div class="ltBar"><div><b>Live trades</b><span>${n} open</span></div></div><p class="empty">Trade prices are available to the signed-in owner.</p>`;
    return `<div class="ltBar"><div><b>Live trades</b><span>${n} open</span></div><button type="button" class="btn" data-ltog aria-expanded="${open ? "true" : "false"}">${open ? "Collapse" : "Expand"}</button></div>
      <div class="ltStack"${open ? "" : " hidden"}>${snap.trades.map((t) => cardHtml(t, now)).join("")}</div>`;
  }

  // A 10-second scanner refresh and 1-second live desk refresh share the
  // same timestamped snapshot. Reject old replies so the account and positions
  // cannot rewind; a redaction must always take precedence over recency.
  function acceptSnapshot(previous, next, highWater, owner, replay) {
    if (!next || !Array.isArray(next.trades)) return false;
    if (replay) return true;
    if (next.prices_private === false && owner === false) return false;
    if (next.prices_private === true && previous?.prices_private === false) return true;
    const t=next.ts;
    if (typeof t === "number" && Number.isFinite(t) && t>0) return t>=highWater;
    return highWater===0;
  }

  function mount(host, opts) {
    opts = opts || {};
    let snap = { trades: [], account: null }, expanded = true, lastBal = null, lastCash = {}, tickT = 0, pollT = 0, clockT = 0, pulling=false, highWater=0, replayMode=!!opts.snap;
    const calm = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
    try { expanded = localStorage.hazwayLiveDesk !== "shut"; } catch {}

    function paintBal(account) {
      const el = document.getElementById("hBal");
      if (!el) return;
      if(!account){el.hidden=true;lastBal=null;el.removeAttribute("aria-label");for(const child of el.children)child.textContent="";return;}
      el.hidden = false;
      const tone = account.tone || balanceTone(account.day);
      const dir = tickDir(lastBal, account.bal);
      lastBal = account.bal;
      el.classList.remove("up", "dn", "flat", "tick-up", "tick-dn");
      el.classList.add(tone);
      if (dir && !calm) { el.classList.add(dir === "up" ? "tick-up" : "tick-dn"); clearTimeout(tickT); tickT = setTimeout(() => el.classList.remove("tick-up", "tick-dn"), 420); }
      const m0 = (v) => money(v, account.c).replace(/\.00$/, "");
      el.children[0].textContent = m0(account.bal);
      const day = account.day || 0;
      el.children[1].innerHTML = `${esc(account.tag)}, <span class="${Math.abs(day) < 0.005 ? "" : day >= 0 ? "up" : "dn"}">${Math.abs(day) < 0.005 ? m0(0) : GBP.format(day,account.c,2,true)}</span> today`;
      el.setAttribute("aria-label", `Equity ${m0(account.bal)}, ${account.tag}`);
    }

    function flashCards() {
      if (calm) return;
      (snap.trades || []).forEach((t) => {
        const prev = lastCash[t.k], dir = tickDir(prev, t.cash != null ? t.cash : t.r);
        lastCash[t.k] = t.cash != null ? t.cash : t.r;
        if (!dir) return;
        document.querySelectorAll(`.ltC[data-k="${CSS.escape(t.k)}"] .ltCash`).forEach((n) => {
          n.classList.remove("tick-up", "tick-dn");
          n.classList.add(dir === "up" ? "tick-up" : "tick-dn");
          setTimeout(() => n.classList.remove("tick-up", "tick-dn"), 420);
        });
      });
    }

    function keysOf() {
      return (snap.prices_private ? "private|" : "owner|") + (snap.trades || []).map((t) => t.k).join("|") + "|" + (snap.trades||[]).map(t=>(t.exit_plan?.mode||"")+":"+(Number.isFinite(t.now)?"quote":"noquote")).join("|") + "|" + (expanded ? "1" : "0");
    }

    function patchCard(el, t, now) {
      const buy = t.side === "BUY";
      const px = Number.isFinite(t.now) ? t.now : null;
      const r = Number.isFinite(t.r) ? t.r : null;
      const md = mood(r);
      const track = progress(t.side, t.entry, t.sl, t.tp, px, t.be, t.tp2) || { marks: {}, fill: [0, 0] };
      const dlt = px != null && t.entry != null ? (buy ? px - t.entry : t.entry - px) : null;
      const pip = pips(t.sym, dlt, t.digits, t.entry);
      const unit = pipSize(t.sym, t.digits, t.entry) >= 1 ? "pts" : "pips";
      el.className = "ltC mood-" + md;
      el.dataset.mood = md;
      const cash = el.querySelector("[data-cash]"), rr = el.querySelector("[data-r]"), dltEl = el.querySelector("[data-dlt]");
      if (cash) { cash.className = "ltCash " + (md === "up" ? "up" : md === "dn" ? "dn" : ""); cash.textContent = signedMoney(t.cash, t.c); }
      if (rr) rr.textContent = fmtR(r);
      const mark=el.querySelector("[data-mark]");if(mark)mark.textContent=markText(t,now);
      if (dltEl) dltEl.textContent = dlt == null ? "" : (dlt >= 0 ? "+" : "") + fmtPx(dlt, t.digits) + (pip == null ? "" : " · " + (pip >= 0 ? "+" : "") + pip.toFixed(1) + " " + unit);
      const exit = el.querySelector("[data-exit-plan]"); if(exit) exit.textContent=exitText(t);
      const fill = el.querySelector("[data-fill]");
      if (fill) { fill.style.left = track.fill[0].toFixed(2) + "%"; fill.style.width = Math.max(0.6, track.fill[1] - track.fill[0]).toFixed(2) + "%"; }
      Object.entries(track.marks).forEach(([k, v]) => {
        const m = el.querySelector('[data-mk="' + k + '"]');
        if (!m) return;
        m.style.left = v.toFixed(2) + "%";
        const em = m.querySelector("em");
        if (em) em.textContent = fmtPx(k === "now" ? px : k === "sl" ? t.sl : k === "tp" ? t.tp : k === "tp2" ? t.tp2 : k === "be" ? t.be : t.entry, t.digits);
      });
      const spark = sparkPoints(t.path, 160, 36), svg = el.querySelector(".ltSpark");
      if (svg && spark && svg.dataset.p !== spark) {
        svg.dataset.p = spark;
        const a = (t.path || []).map(Number).filter(Number.isFinite);
        const hi = Math.max(...a, t.entry || 0), lo = Math.min(...a, t.entry || 0), span = hi - lo || 1;
        const entryY = t.entry == null ? 18 : 36 - 2 - (t.entry - lo) / span * 32;
        const last = (spark.split(" ").pop() || "0,18").split(",")[1];
        svg.innerHTML = `<line class="ltEnt" x1="0" x2="160" y1="${entryY.toFixed(1)}" y2="${entryY.toFixed(1)}"/><polyline points="${spark}" fill="none"/><circle class="ltDot" cx="158" cy="${last}" r="2.4"/>`;
      }
    }

    function paintHost(el, emptyHtml) {
      if (!el) return;
      const now = Date.now() / 1000;
      const html = stageHtml(snap, expanded, now) || emptyHtml || "";
      if (el.dataset.k !== keysOf() || !el.querySelector(".ltBar") && html) {
        el.dataset.k = keysOf();
        el.innerHTML = html;
      } else if (html) {
        const n = el.querySelector(".ltBar span");
        if (n) n.textContent = (snap.trades || []).length + " open";
        (snap.trades || []).forEach((t) => {
          const card = el.querySelector('.ltC[data-k="' + CSS.escape(t.k) + '"]');
          if (card) patchCard(card, t, now);
        });
      } else if (el.innerHTML !== html) {
        el.dataset.k = "";
        el.innerHTML = html;
      }
    }

    function paint() {
      const desk = document.getElementById("liveDesk");
      const auto = document.getElementById("liveDeskAuto");
      const html = stageHtml(snap, expanded, Date.now() / 1000);
      const liveTab = !document.getElementById("live") || !document.getElementById("live").hidden;
      if (desk) { desk.hidden = !html || !liveTab; paintHost(desk); }
      if (auto) { auto.hidden = false; paintHost(auto, `<div class="ltBar"><div><b>Live trades</b><span>None open</span></div></div><p class="empty">No paper, Auto or MT5 trades are open.</p>`); }
      paintBal(snap.account);
      flashCards();
      tickDur();
    }

    function tickDur() {
      const now = Date.now() / 1000;
      document.querySelectorAll(".ltDur[data-opened]").forEach((el) => {
        const t = +el.dataset.opened; if (t) el.textContent = fmtDuration(now - t);
      });
    }

    async function pull() {
      if (pulling || opts.snap || opts.replay && opts.replay()) return;
      pulling=true;
      const control=new AbortController(),timeout=setTimeout(()=>control.abort(),8000);
      try {
        const r = await fetch("/api/scanner/live", { cache: "no-store", signal:control.signal });
        if (!r.ok) return;
        const next=await r.json();
        if (opts.snap || opts.replay && opts.replay()) return;
        apply(next);
      } catch {} finally {clearTimeout(timeout);pulling=false;}
    }

    function apply(next) {
      next = next && next.trades ? next : fromState(next);
      const replay=!!opts.snap||!!opts.replay?.();
      if (replay!==replayMode){highWater=0;replayMode=replay}
      if(!acceptSnapshot(snap,next,highWater,opts.owner?.(),replay))return;
      snap=next;
      if(!replay&&typeof next.ts==="number"&&Number.isFinite(next.ts))highWater=Math.max(highWater,next.ts);
      if(Object.hasOwn(snap,"gbp_fx"))GBP.update(snap.gbp_fx);paint();
    }

    document.addEventListener("click", (e) => {
      const t = e.target.closest("[data-ltog],[data-livechart],[data-paper-action],.ltC");
      if (!t) return;
      if (t.dataset.paperAction) {
        const trade = (snap.trades||[]).find(x=>x.k===t.closest(".ltC")?.dataset.k);
        if(!trade||trade.kind!=="paper"||!/^p\d+$/.test(trade.k)||trade.sym!=="XAUUSD") return;
        const action=t.dataset.paperAction, data={trade_id:Number(trade.k.slice(1)),action,confirm:true};
        if(action==="target") {
          const value=prompt("Enter the fixed take-profit price for this PAPER trade. Existing trailing stop remains active.");
          if(value===null)return;
          data.target=Number(value); if(!Number.isFinite(data.target)||data.target<=0){alert("Enter a valid target price.");return;}
          if(!confirm("Set PAPER take profit to "+data.target+"? No real orders will be changed."))return;
        } else if(action==="partials"||action==="partials_be") { if(!confirm("Enable PAPER ONLY: 40% at +1R, 40% at +2R and 20% at +3R, with "+(action==="partials_be"?"break-even protection after TP1 plus the existing trailing stop":"existing trailing stop") +"? Only future executable quotes count."))return;
        } else if(!confirm("Close this PAPER position at the current OANDA exit quote? No real order will be sent."))return;
        t.disabled=true;
        fetch("/api/scanner/paper-action",{method:"POST",headers:{"Content-Type":"application/json","X-Hazway-Request":"1"},body:JSON.stringify(data)})
          .then(async r=>{const j=await r.json();if(!r.ok)throw Error(j.detail||"Paper action refused");alert(action==="target"?"Paper target saved":(action==="partials"||action==="partials_be")?"Paper partial exits enabled":"Paper trade closed");await pull();})
          .catch(err=>alert(err.message)).finally(()=>{t.disabled=false;});
        return;
      }
      if (t.dataset.ltog !== undefined) {
        expanded = !expanded;
        try { localStorage.hazwayLiveDesk = expanded ? "open" : "shut"; } catch {}
        const desk = document.getElementById("liveDesk"), auto = document.getElementById("liveDeskAuto");
        if (desk) desk.dataset.k = ""; if (auto) auto.dataset.k = "";
        paint();
        return;
      }
      const chart = t.dataset.livechart || (t.classList.contains("ltC") && !e.target.closest("button") ? t.dataset.sym : "");
      if (chart && opts.openChart) opts.openChart(chart);
    });

    clockT = setInterval(tickDur, 1000);
    if (!opts.snap) { pull(); pollT = setInterval(() => { if (!document.hidden) pull(); }, 1000); }
    document.addEventListener("visibilitychange", () => { if (!document.hidden) pull(); });

    return { apply, pull, paint, snapshot: () => snap, stop: () => { clearInterval(pollT); clearInterval(clockT); } };
  }

  return { pipSize, rMultiple, mood, balanceTone, tickDir, fmtDuration, fmtR, fmtPx, progress, pips, sparkPoints, money, signedMoney, fromState, cardHtml, stageHtml, acceptSnapshot, mount };
});
