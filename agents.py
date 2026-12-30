"""
The Hazway crew, working 24/7 on the server:

  SNIPER  checks gold every minute and calls ALPHA's top 3 strategies
  ALPHA   backtests 28 setups (5m / 15m / 1h) on the last 60 days, nonstop, and ranks them
  VAULT   vetoes any setup that lost money over 10 years of gold (vault.json)
  HERALD  reads Forex Factory + gold headlines every 5 minutes: bullish / bearish / stand aside
  HEDGE   blocks risky calls: stop too wide, thin hours, big news, stacked trades, daily cap, losing streaks
  QUANT   scores each setup 0-10 (trend, daily trend, session, stop size, volatility, news)
  LEDGER  follows every call to TP1 / TP2 / SL / breakeven, keeps the track record, calibrates QUANT
  TICKER  posts approved calls to Telegram
  COACH   posts the weekly results to the group every Sunday 18:00 UK

Prices: Twelve Data (TWELVEDATA_API_KEY) if set, real time; otherwise Yahoo Finance gold futures (free, ~10 min behind).
"""
from pathlib import Path
import asyncio, datetime as dt, json, time, os, sqlite3
import numpy as np, pandas as pd
import sdp

import math, re
LDN = dt.timezone.utc
PIP = 0.10
DEFAULTS = {"piv": 5, "sweep_lookback": 30, "min_score": 8, "max_per_day": 10, "strategy": None, "active": [], "by_session": {}, "entry_mode": {}, "dropped": {}, "leaderboard": None}

# ── market data ─────────────────────────────────────────────
def _yf(period, interval, start=None, end=None):
    """Gold candles as a table. (The name is historic: the prices are OANDA's.)"""
    import oanda_data as OD
    minutes = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "1d": 1440}[interval]
    if start:
        return OD.frame("XAU_USD", minutes, start=dt.datetime.fromisoformat(start).replace(tzinfo=dt.timezone.utc),
                        end=dt.datetime.fromisoformat(end).replace(tzinfo=dt.timezone.utc))
    days = {"1d": 2, "2d": 3, "5d": 7, "1mo": 31, "60d": 60, "6mo": 183, "1y": 366, "2y": 731, "3y": 1096}[period]
    return OD.frame("XAU_USD", minutes, days=days)

def to_candles(d):
    return [{"time": int(t.timestamp()), "open": float(r.Open), "high": float(r.High),
             "low": float(r.Low), "close": float(r.Close)} for t, r in d.iterrows()]

def yf_1m_month():
    """~29 days of 1-minute gold (fetched in 7-day pieces)."""
    end = dt.datetime.now(dt.timezone.utc); parts = []
    for k in range(4):
        a = end - dt.timedelta(days=7 * (k + 1) - 0.01); b = end - dt.timedelta(days=7 * k)
        try: parts.append(_yf(None, "1m", a.strftime("%Y-%m-%d"), (b + dt.timedelta(days=1)).strftime("%Y-%m-%d")))
        except Exception: pass
    d = pd.concat(parts).sort_index(); d = d[~d.index.duplicated()]
    return to_candles(d)

def agg5(c1):
    """1-min candles -> complete 5-min candles."""
    out, cur = [], None
    for x in c1:
        b = x["time"] - x["time"] % 300
        if cur and cur["time"] == b:
            cur["high"] = max(cur["high"], x["high"]); cur["low"] = min(cur["low"], x["low"]); cur["close"] = x["close"]; cur["n"] += 1
        else:
            cur = {**x, "time": b, "n": 1}; out.append(cur)
    if out and out[-1]["n"] < 5: out.pop()
    return [{k: v for k, v in x.items() if k != "n"} for x in out]

LAST = {"at": 0, "c": None, "c1": None, "err": None, "provider": None}
TD_DAILY = {"at": 0, "c": None}   # Twelve Data daily candles, cached an hour (was refetched every 5 min)   # latest Twelve Data candles, shared with the chart to save API credits

TD_SCAN_ATTEMPT=float('-inf')

def remember_scanner(S):
    try:
        import city_scanner_chart
        city_scanner_chart.remember(S,LAST)
    except Exception as exc:
        print("HAZWAY_CHART_CACHE_ERROR",type(exc).__name__,flush=True)

async def _refresh_intermarket():
    """Silver, platinum, dollar, euro and yen for the intermarket read: live quotes every 10s and closed bars every minute,
    both in a background thread, so a scan never waits for them."""
    try:
        import intermarket as IM
        IM.kick(time.time())
        INTEL["intermarket"] = IM.board(market_open=market_status()[0])
    except Exception:
        pass

async def _with_cross_markets(c):
    """Add DXY, silver and volume to the 5m candles. Never slows or breaks the scan: a slow or failed fetch
    leaves those fields NaN (so any check that needs them fails closed)."""
    await _refresh_intermarket()
    try:
        import cross_markets as CM
        await asyncio.wait_for(asyncio.to_thread(CM.refresh, time.time()), timeout=8)
        return CM.enrich(c)
    except Exception:
        return c

async def live_candles(S):
    global TD_SCAN_ATTEMPT
    # A live scan never waits for a research/futures download.
    feed = getattr(S,"FEED",None)
    if feed is not None:
        try:
            snap=feed.select(time.time())
        except Exception as exc:
            snap=None
            S.mark("listener","failed",f"feed selection error: {type(exc).__name__}",feed=False)
        if snap:
            snap["fives"]=await _with_cross_markets(snap["fives"])
            LAST.update(at=time.time(),c=snap["fives"],c1=snap["minutes"],err=None,source="spot",
                        provider=snap["provider"],provider_label=snap["source"],
                        daily=snap["daily"],c5_long=snap["fives_long"])
            remember_scanner(S)
            return snap["fives"]
    LAST.update(err="waiting for verified OANDA prices",source="unavailable",provider=None)
    return []

async def wait_for_next_scan(S,cycle_start,provider,closed_minute):
    # Wake on a newly completed free-provider minute; otherwise retry at a
    # bounded cadence. Twelve Data REST remains rate-limited independently.
    deadline=cycle_start+15
    while time.monotonic()<deadline:
        if not market_status()[0]: return
        obj=getattr(S,"BROKER",None)
        if obj is not None and getattr(obj,"environment",None):
            q=getattr(obj,"quote",None)
            if q and -3<=time.time()-q.get("timestamp",0)<=15:
                recent=(getattr(obj,"history",{}).get(1) or [])[-3:]
                newest=next((x["time"]+60 for x in reversed(recent) if x.get("complete") is True),0)
                if newest>closed_minute and 0<=time.time()-newest<=75:
                    return
        await asyncio.sleep(min(1,max(0,deadline-time.monotonic())))

# ── settings (kept in the database so LEDGER / ALPHA changes survive restarts) ──
# ── LAB files: the real numbers behind the HAZWAY_OS page (kept beside the database so they survive restarts) ──
def lab_path(S, name):
    return os.path.join(os.path.dirname(os.path.abspath(S.DB_PATH)), name)

def lab_read(S, name, default=None):
    try: return json.load(open(lab_path(S, name)))
    except Exception: return default

def lab_write(S, name, v):
    p = lab_path(S, name); tmp = p + ".tmp"
    with open(tmp, "w") as f: json.dump(v, f, separators=(",", ":"))
    os.replace(tmp, p)

def lab_bump(S, **kw):
    lab = lab_read(S, "lab.json", {}) or {}
    for k, v in kw.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool) and k in ("combos", "backtests", "sweeps", "strategy_tests"): lab[k] = lab.get(k, 0) + v
        else: lab[k] = v
    lab_write(S, "lab.json", lab)

def get_settings(S):
    with S.db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        rows = dict(con.execute("SELECT k, v FROM settings").fetchall())
    out = dict(DEFAULTS)
    out.update({k: json.loads(v) for k, v in rows.items()})
    # The Head Trader weights votes by each agent's graded record (see review_trades).
    if os.getenv("HAZWAY_AGENT_LEARNING", "1") == "1":
        out["agent_accuracy"] = {**(out.get("agent_accuracy") or {}), **(out.get("research_agent_accuracy") or {})}
    # Provisional strong-only floor; promotion needs separate held-out research.
    try: out["min_score"] = max(8, min(10, int(out["min_score"])))
    except (ValueError, TypeError, OverflowError): out["min_score"] = 8
    if getattr(S,"SIGNAL_MODE",None)=="paper":
        # Paper only: no arbitrary daily count cap; independent safety remains.
        out["max_per_day"]=None
        import strategies as SG
        from paper_lineup import expand
        out=expand(out,SG.LINEUP,"paper",_vault_gate_ok if VAULT_MODE=="veto" else None)
        from paper_lineup import focus
        out=focus(out,SG,"paper")
    return out

def set_setting(S, k, v):
    with S.db() as con:
        con.execute("INSERT OR REPLACE INTO settings(k, v) VALUES(?, ?)", (k, json.dumps(v)))

# ── QUANT: rule score 0-10 ─────────────────────────────────
def quant_score(sig, c, daily_above_200, intel_override=None, news_override=None):
    SRC = INTEL if intel_override is None else intel_override   # replays pass their own point-in-time intel
    NEWS_ = news_override if news_override is not None else NEWS if intel_override is None else {}
    closes = pd.Series([x["close"] for x in c], index=pd.to_datetime([x["time"] for x in c], unit="s", utc=True))
    up = sig["side"] == "BUY"
    parts = {}
    h1 = closes.resample("1h").last().dropna()
    e50 = h1.ewm(span=50, adjust=False).mean()
    parts["1H trend"] = 2 if ((h1.iloc[-1] > e50.iloc[-1]) == up) else 0
    parts["Daily trend"] = 0 if daily_above_200 is None else (2 if daily_above_200 == up else 0)
    from zoneinfo import ZoneInfo
    ny_hour = dt.datetime.fromtimestamp(sig["time"], ZoneInfo("America/New_York")).hour
    parts["Session"] = 2 if (ny_hour >= 18 or ny_hour < 3) else 1 if ny_hour < 8 else 0   # Asia best in 10-yr test
    parts["Stop size"] = 2 if 30 <= sig["risk_pips"] <= 70 else 1 if sig["risk_pips"] <= 80 else 0
    rng = pd.Series([x["high"] - x["low"] for x in c[-1200:]])
    atr_now = rng.iloc[-14:].mean(); lo, hi = rng.rolling(14).mean().quantile([0.25, 0.85])
    parts["Volatility"] = 2 if lo <= atr_now <= hi else 0
    import intel
    mb = (SRC.get("macro") or {}).get("bias", "NEUTRAL")
    if mb != "NEUTRAL":   # MACRO: inverse markets (dollar, yields, USD/JPY, USD/CHF)
        parts["Macro"] = 1 if (mb == "BULLISH") == (sig["side"] == "BUY") else -1
    import smc as SM
    if "entry" in sig and "sl" in sig:
        v = SM.structure_score(sig, SRC.get("structure"))
        if v: parts["Structure"] = v
        v = SM.liquidity_score(sig, SRC.get("liquidity"))
        if v: parts["Liquidity"] = v
        v, _ = SM.smc_score(sig, SRC.get("smc"))
        if v: parts["SMC zone"] = v
    eb = (SRC.get("etf") or {}).get("bias", "NEUTRAL")
    if eb != "NEUTRAL":   # ETF flows: big gold ETFs being bought or sold
        parts["ETF flows"] = 1 if (eb == "BULLISH") == (sig["side"] == "BUY") else -1
    if "entry" in sig and "sl" in sig:
        a_sc, a_why = intel.atlas_score(sig, SRC.get("atlas"))
        if a_sc: parts["Levels"] = a_sc
        t_sc = intel.tide_score(sig, SRC.get("tide"))
        if t_sc: parts["Positioning"] = t_sc
    nb = (NEWS_.get("bias") or "NEUTRAL")
    if nb != "NEUTRAL":   # HERALD's read: +1 with the news, -1 against it
        parts["News"] = 1 if (nb == "BULLISH") == (sig["side"] == "BUY") else -1
    return max(0, min(10, sum(parts.values()))), parts

# ── HEDGE ───────────────────────────────────────────────────
def hedge(S, sig, st):
    now = dt.datetime.now(dt.timezone.utc)
    from trade_quality import MAX_PIPS, boundary
    cap = MAX_PIPS if getattr(S,"SIGNAL_MODE","paper")=="paper" else S.MAX_SL_PIPS * (2.5 if str(sig.get("tf")) == "60" else 1)
    if sig.get("quality_policy",{}).get("state")=="passed":
        reason=boundary(sig)
        if reason: return reason
    from paper_lineup import as_tested
    if as_tested(sig, getattr(S,"SIGNAL_MODE",None)):
        from strategies import STOP_OVERRIDE
        cap = STOP_OVERRIDE.get(sig["strat"], cap)
    if sig["risk_pips"] > cap:
        return f"stop {sig['risk_pips']:.0f}p over the {cap:g}p cap"
    if now.weekday() >= 5:
        return "market closed (weekend)"
    if now.hour in (21, 22):
        return "thin hour around the daily close"
    if NEWS.get("blackout"):
        return "news: " + (NEWS.get("blackout_why") or "high-impact release")
    with S.db() as con:
        open_same = con.execute("SELECT COUNT(*) FROM signals WHERE status IN ('OPEN','TP1') AND side=? AND setup=?",
                                (sig["side"], sig.get("setup", ""))).fetchone()[0]
        today = con.execute("SELECT COUNT(*) FROM signals WHERE received >= ?", (now.strftime("%Y-%m-%d"),)).fetchone()[0]
        has_close = any(r[1] == "upd_bar" for r in con.execute("PRAGMA table_info(signals)"))
        closed_at = "COALESCE(upd_bar + 60, CAST(strftime('%s', received) AS INTEGER))" if has_close else "CAST(strftime('%s', received) AS INTEGER)"
        last = [r[0] for r in con.execute(f"SELECT status FROM signals WHERE status IN ('SL','TP1','TP2','BE','BE0') ORDER BY {closed_at} DESC, id DESC LIMIT 3")]
        last_time = con.execute(f"SELECT {closed_at} FROM signals WHERE status='SL' ORDER BY 1 DESC LIMIT 1").fetchone()
    if open_same:
        return f"this strategy is already in a {sig['side']} trade"
    if getattr(S,"SIGNAL_MODE",None)!="paper" and today >= st["max_per_day"]:
        return f"daily cap of {st['max_per_day']} calls reached"
    if len(last) == 3 and all(s == "SL" for s in last) and last_time:
        since = now.timestamp() - last_time[0]
        if since < 2 * 3600:
            return "3 stops in a row: pausing 2 hours"
    return None

# ── LEDGER: outcomes -> calibrate QUANT ─────────────────────
R_OF = {"TP2": 2.5, "BE": 1.0, "BE0": 0.0, "SL": -1.0}     # half at TP1 (2R), stop to entry, rest at TP2 (3R)

def score_policy_label(S, st):
    """Describe the configured council reference without implying direct gating."""
    from strategy_direct import enabled
    level=st["min_score"]
    if enabled(getattr(S,"SIGNAL_MODE",None)):
        return f"council benchmark {level}/10 (advisory only)"
    return f"score floor {level}/10"

def market_score_note(S, st, buy_score, sell_score):
    return f"diagnostic market score: BUY {buy_score}/10 · SELL {sell_score}/10 · {score_policy_label(S,st)}"

def ledger_calibrate(S, st):
    with S.db() as con:
        rows = con.execute("SELECT score, status FROM signals WHERE status IN ('TP2','BE','BE0','SL') AND score IS NOT NULL").fetchall()
    if len(rows) < 20:
        return f"{len(rows)} closed calls · {score_policy_label(S,st)} · collecting research evidence"
    df = pd.DataFrame(rows, columns=["score", "status"]); df["R"] = df.status.map(R_OF)
    # Live closed trades are a selected sample, not an independent threshold test.
    # Never loosen publication rules from a handful of previously approved trades.
    win = (df.R > 0).mean()
    return f"{len(df)} closed · {win:.0%} win · avg {df.R.mean():+.2f}R · {score_policy_label(S,st)}"

def base_strategy(setup):
    return (setup or "").replace("SNIPER · ", "").replace("STRATEGY DIRECT · ", "").split(" · ")[0]

def ledger_drop(S):
    """Bench any strategy that keeps losing on REAL calls: 5+ closed calls and -3R or worse -> benched 14 days."""
    with S.db() as con:
        rows = con.execute("SELECT setup, status, received FROM signals WHERE status IN ('TP2','BE','BE0','SL')").fetchall()
    st = get_settings(S); now = dt.datetime.now(dt.timezone.utc)
    dropped = dict(st.get("dropped") or {}); since = dict(st.get("bench_since") or {})
    for k, v in dropped.items():   # a served bench wipes the slate: only calls after it can bench again
        if dt.datetime.fromisoformat(v) <= now: since[k] = v
    def utc(x):
        t = dt.datetime.fromisoformat(x)
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    by = {}
    for setup, st_, received in rows:
        k = base_strategy(setup)
        if k in since and utc(received) < utc(since[k]): continue
        b = by.setdefault(k, [0, 0.0]); import paper_lineup as PL; b[0] += 1; b[1] += PL.r_of(st_, setup)
    dropped = {k: v for k, v in dropped.items() if dt.datetime.fromisoformat(v) > now}
    set_setting(S, "bench_since", since)
    new = []
    for k, (n, r) in by.items():
        if n >= 5 and r <= -3 and k not in dropped:
            dropped[k] = (now + dt.timedelta(days=14)).isoformat(timespec="seconds"); new.append(f"{k} ({n} calls, {r:+.1f}R)")
    set_setting(S, "dropped", dropped)
    for x in new:
        S.mark("archive", "failed", f"benched for 14 days after losing live: {x}")
    return dropped

# ── ALPHA: nightly strategy tournament ─────────────────────
BE50 = (5.0, 0.10)   # exit rule under test: at +50 pips take 10% off and move the stop to entry

def sim(c, sigs, be50=False):
    """Trade Manager rules: TP1 -> half off, stop to entry -> TP2 / stop. be50=True adds the +50-pip rule
    (10% off and stop to entry the first time price is 50 pips in profit). Spread 2.5 pips per trade."""
    idx = {x["time"]: i for i, x in enumerate(c)}; Rs = []
    for s in sigs:
        if s["time"] not in idx: continue
        if "own_R" in s or s.get("exit_plan")=="dappa":
            # No generic-exit fallback or legacy R credit for an own-exit
            # candidate. Return timestamp remains the ENTRY cohort key.
            from dappa import OWN_EXIT_VERSION
            r=s.get("own_R"); close_bar=s.get("own_exit_bar")
            if (s.get("own_exit_version")==OWN_EXIT_VERSION and s.get("own_exit_status") in ("stop","target","time")
                    and isinstance(r,(float,int)) and not isinstance(r,bool) and math.isfinite(r)
                    and isinstance(close_bar,int) and close_bar in idx and close_bar>s["time"]
                    and s.get("own_exit_at")==close_bar+300 and idx[close_bar]>idx[s["time"]]):
                path=c[idx[s["time"]]:idx[close_bar]+1]
                def closed_bar(x):
                    try:
                        o,h,l,v=(float(x[k]) for k in ("open","high","low","close"))
                        return x.get("complete") is not False and all(math.isfinite(z) for z in (o,h,l,v)) and 0<l<=min(o,v)<=max(o,v)<=h
                    except (ValueError,TypeError,KeyError,OverflowError):
                        return False
                if all(closed_bar(x) for x in path) and all(y["time"]-x["time"]==300 for x,y in zip(path,path[1:])):
                    Rs.append((r,s["time"]))
            continue
        i0 = idx[s["time"]]; buy = s["side"] == "BUY"; e, sl = s["entry"], s["sl"]; risk = abs(e - sl)
        # A legacy Fib limit touching its stop in the fill candle is
        # economically the same conservative full loss, at the true fill bar.
        if s.get("stopped_on_fill"):
            if risk > 0 and math.isfinite(risk):
                Rs.append(((-risk - 0.25) / risk, s["time"]))
            continue
        stop, half, pnl, done, size, be = sl, False, 0.0, False, 1.0, False
        trig = e + BE50[0] if buy else e - BE50[0]
        for x in c[i0 + 1:i0 + 289]:
            if (x["low"] <= stop) if buy else (x["high"] >= stop):
                pnl += size * ((stop - e) if buy else (e - stop)); done = True; break
            if be50 and not be and ((x["high"] >= trig) if buy else (x["low"] <= trig)):
                be = True; pnl += BE50[1] * BE50[0]; size -= BE50[1]; stop = e
            if not half and ((x["high"] >= s["tp1"]) if buy else (x["low"] <= s["tp1"])):
                pnl += 0.5 * size * abs(s["tp1"] - e); size *= 0.5; half = True; stop = e
            if half and ((x["high"] >= s["tp2"]) if buy else (x["low"] <= s["tp2"])):
                pnl += size * abs(s["tp2"] - e); done = True; break
        if not done:
            last = c[min(i0 + 288, len(c) - 1)]["close"]
            pnl += size * ((last - e) if buy else (e - last))
        Rs.append(((pnl - 0.25) / risk, s["time"]))
    return Rs

def _stats(rs, cut):
    tune = [r for r, t in rs if t < cut]; chk = [r for r, t in rs if t >= cut]; allr = [r for r, _ in rs]
    avg = lambda x: float(np.mean(x)) if x else None
    q = len(allr) >= 8 and len(chk) >= 2 and float(np.sum(allr)) > 0 and avg(chk) >= 0
    return {"trades": len(allr), "win_rate": round(float(np.mean([r > 0 for r in allr])), 3) if allr else None,
            "avg_R": round(avg(allr), 3) if allr else None, "total_R": round(float(np.sum(allr)), 1) if allr else 0.0,
            "first40_avg_R": round(avg(tune), 3) if tune else None, "last20_avg_R": round(avg(chk), 3) if chk else None,
            "qualified": q}

def _own_exit_coverage(sigs,results):
    from dappa import OWN_EXIT_VERSION
    from collections import Counter
    own=[s for s in sigs if s.get("exit_plan")=="dappa" or "own_R" in s]
    states=Counter(s.get("own_exit_status","legacy_unverified") if s.get("own_exit_version")==OWN_EXIT_VERSION else "legacy_unverified" for s in own)
    return {"version":OWN_EXIT_VERSION,"observed":len(own),"resolved":len(results),"unresolved":len(own)-len(results),
            "statuses":dict(states),"scope":"Own-exit market-entry research, resolved contiguous paths only; entry cohort, not a continuous portfolio."}

def test_variant(name, c, cut, c1=None, cut1=None):
    """Backtest one strategy with a market entry and with Fibonacci pull-back entries (0.236 to 0.786).
    A Fib entry is only adopted if it beats the market entry (more total R, still qualifies, 8+ trades)."""
    import strategies as SG
    runs = {}
    one = SG.tf_of(name) == 1
    base, k = (c1, cut1) if one else (c, cut)
    own_coverage=None
    # Shadow-only exit audit; never read by the legacy mode choice or score.
    from generic_exit_shadow import safe_tape, safe_report
    tape = safe_tape(base or [], 60 if one else 300, time.time())
    shadows = {}
    for mode in SG.ENTRIES:
        signals = SG.signals(name,c,mode,c1) if base else []
        rs = sim(base,signals) if base else []
        runs[mode] = (rs, _stats(rs, k))
        if name not in SG.DAPPA_LINEUP: shadows[mode] = safe_report(tape,signals)
        if mode=="market" and name in SG.DAPPA_LINEUP:own_coverage=_own_exit_coverage(signals,rs)
    best = "market"
    for mode in [m for m in SG.ENTRIES if m != "market"]:
        st_ = runs[mode][1]
        if st_["trades"] >= 8 and st_["total_R"] > runs[best][1]["total_R"] and (st_["qualified"] or not runs[best][1]["qualified"]):
            best = mode
    rs, out = runs[best]
    # Researcher also tries the "+50 pips: 10% off, stop to entry" exit on the same signals (reported, not yet used live)
    try:
        rb = sim(base, SG.signals(name, c, best, c1), be50=True) if base else []
        sb = _stats(rb, k)
        be50 = {"total_R": sb["total_R"], "win_rate": sb["win_rate"], "qualified": sb["qualified"],
                "last20_avg_R": sb["last20_avg_R"], "better": sb["total_R"] > out["total_R"]}
    except Exception:
        be50 = None
    import smc as SM
    mc = SM.monte_carlo([r for r, _ in rs]) or {}
    return {"strategy": name, **out, **({"own_exit_coverage":own_coverage} if own_coverage is not None else {}),
            **({"exit_chronology_shadow":shadows} if shadows else {}), "rs": [round(r, 2) for r, _ in rs][-300:], "mc_dd95_R": mc.get("dd95_R"), "mc_streak95": mc.get("streak95"), "mc_evidence": {k:mc[k] for k in ("version","scope","sample_n","runs","seed")} if mc else None, "entry": best, "entry_label": SG.ENTRY_LABEL[best],
            "market_R": runs["market"][1]["total_R"],
            "fib_R": {SG.ENTRY_LABEL[m].replace(" entry", ""): runs[m][1]["total_R"] for m in SG.ENTRIES if m != "market"},
            "tested": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "sessions": _by_session(rs), "be50": be50}

def _by_session(rs):
    import strategies as SG
    out = {}
    for r, t in rs:
        a = out.setdefault(SG.session_of(t), {"trades": 0, "R": 0.0}); a["trades"] += 1; a["R"] += r
    return {k: {"trades": v["trades"], "R": round(v["R"], 1)} for k, v in out.items()}

async def alpha_loop(S):
    """ALPHA researches candidates; production lineup remains frozen pending independent validation."""
    import strategies as SG
    await asyncio.sleep(20)
    c, cut, data_at, i = None, None, 0, 0
    c1, cut1 = None, None
    try: SG.register_tuned([(f, p, tf) for f, p, tf in (get_settings(S).get("tuned") or [])])
    except Exception: pass
    names = list(SG.LINEUP); catch = None
    while True:
        is_open, why = market_status()
        if catch is None:
            cv = lab_read(S, "curves.json", {}) or {}
            catch = lab_read(S, "sweep_cloud.json") is None or any(n not in cv for n in names if "⚡" not in n)
        if not is_open and catch and c is not None and i >= len(names): catch = False
        if not is_open and not catch:   # gold closed: no new prices, so nothing new to test
            S.mark("researcher", "idle", why + " · results kept, resumes at the open", feed=False)
            await market_aware_sleep(300); continue
        try:
            if c is None or time.time() - data_at > 3600:
                S.mark("researcher", "running", "refreshing 60 days of 5-minute spot gold (OANDA)")
                import feeds
                c = await asyncio.to_thread(feeds.spot_candles, 5, 60)
                if not c:
                    S.mark("researcher","failed","Spot research unavailable; no futures substitution or live strategy changes")
                    await asyncio.sleep(300)
                    continue
                cut = c[int(len(c) * 2 / 3)]["time"]; data_at = time.time()
                # OPTIMIZER: vectorbt scouts thousands of combos, best ones join the Backtester's line-up
                try:
                    import sweep
                    S.mark("optimizer", "running", "vectorbt: sweeping thousands of parameter combos…")
                    S.record_transfer("researcher", "optimizer", f"Spot research dataset supplied to parameter sweep: {len(c)} bars", "research_input")
                    best, tried, sec = await asyncio.to_thread(sweep.run, c)
                    lab_write(S, "sweep_cloud.json", {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "tried": tried, "sec": sec,
                                                      "kept": len(best), "points": sweep.LAST})
                    lab_bump(S, combos=tried, sweeps=1, last_sweep={"tried": tried, "sec": sec, "kept": len(best), "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
                    tuned = [(f, list(p), tf) for f, p, tf, *_ in best]
                    # Retain every previously registered variant so existing armed strategies survive a restart.
                    prior=get_settings(S).get("tuned") or []
                    merged={json.dumps(x,separators=(",",":")):x for x in prior+tuned}
                    set_setting(S,"tuned",list(merged.values()))
                    new_names = SG.register_tuned(tuned)
                    names = list(dict.fromkeys(new_names + [n for n in SG.LINEUP if "⚡" not in n]))
                    S.record_transfer("optimizer", "researcher", f"{tried:,} parameter combinations tested; {len(new_names)} variants registered for research only", "research_result")
                    i = 0
                    S.mark("optimizer", "ok", f"tested {tried:,} combos in {sec}s · handed {len(new_names)} to the Backtester: " + ", ".join(new_names[:3]))
                except Exception as e:
                    S.mark("optimizer", "failed", f"optimizer error: {str(e)[:100]}")
                try:
                    import feeds
                    c1 = await asyncio.to_thread(feeds.spot_candles, 1, 21)
                    cut1 = c1[int(len(c1) * 2 / 3)]["time"] if c1 else None
                except Exception:
                    c1, cut1 = None, None
            done_ = {r["strategy"] for r in ((get_settings(S).get("research_leaderboard") or {}).get("rows") or []) if "be50" in r}   # untested, or not yet tried with the +50-pip exit, go first
            fresh_ = [n for n in names if n not in done_]          # never-tested strategies jump the queue
            if fresh_: name = fresh_[0]
            else: name = names[i % len(names)]; i += 1
            S.mark("researcher", "running", f"backtesting {name} ({i % len(names) or len(names)}/{len(names)})", feed=False)
            row = await asyncio.to_thread(test_variant, name, c, cut, c1, cut1)
            row["source"]="OANDA spot"
            row["validation_scope"]="exploratory selection; no independent holdout"
            curves = lab_read(S, "curves.json", {}) or {}; curves[name] = row.pop("rs", []); lab_write(S, "curves.json", curves)
            lab_bump(S, backtests=len(SG.ENTRIES), strategy_tests=1, last_test={"name": name, "at": row["tested"]})
            st = get_settings(S)
            board = {r["strategy"]: r for r in ((st.get("research_leaderboard") or {}).get("rows") or [])}
            board[name] = row
            rows = sorted(board.values(), key=lambda b: (b.get("qualified", False), b.get("total_R") or -1e9), reverse=True)
            rows = [r for r in rows if r["strategy"] in SG.LINEUP]          # drop retired names
            benched = set((st.get("dropped") or {}).keys())
            for b in rows: b["vault"] = vault_ok(b["strategy"]); b["benched"] = b["strategy"] in benched
            # a separate line-up for each session: Asia, London, the overlap and New York
            by_session = {}
            for ses in SG.SESSIONS:
                sR = lambda b: ((b.get("sessions") or {}).get(ses) or {}).get("R", 0)
                # ALPHA decides: best 60-day results in this session. VAULT only vetoes when VAULT_MODE=veto
                ok = (lambda b: _vault_gate_ok(b["strategy"], ses)) if VAULT_MODE == "veto" else (lambda b: True)
                pick = sorted([b for b in rows if b.get("qualified") and ok(b) and sR(b) > 0 and not b["benched"] and
                               ((b.get("sessions") or {}).get(ses) or {}).get("trades", 0) >= 2], key=lambda b: -sR(b))
                lst = [b["strategy"] for b in pick[:3]]
                # No forced fallback. An empty research shortlist is a valid result.
                by_session[ses] = lst
            top = by_session[SG.session_of(time.time())]
            prev_top = (st.get("research_leaderboard") or {}).get("by_session",{}).get(SG.session_of(time.time()),[])
            set_setting(S,"research_leaderboard",{"at":dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),"days":60,"rows":rows,
                "by_session":by_session,"entry_mode":{b["strategy"]:b.get("entry","market") for b in rows},
                "scope":"exploratory spot research only; no automatic live promotion"})
            verdict = (f"{name} ({row['entry_label']}): {row['trades']} trades, {row['total_R']:+.1f}R" +
                       (f" · Fib beat market ({row['market_R']:+.1f}R)" if row["entry"] != "market" else "") +
                       (" ✓ qualifies" if row["qualified"] else " ✗ fails the 40/20-day test"))
            if top != prev_top:
                S.mark("researcher","ok","Research shortlist only: "+(", ".join(top) if top else "none qualifies")+" · live lineup unchanged")
            S.mark("researcher", "ok", verdict, feed=row["qualified"])
        except Exception as e:
            S.mark("researcher", "failed", f"ALPHA error: {str(e)[:120]}")
        await asyncio.sleep(40)

# ── VAULT: 1-year check on ALPHA's picks ────────────────────
def _vault():
    for p in (os.path.join(os.path.dirname(os.path.abspath(os.getenv("DB_PATH", "signals.db"))), "vault_live.json"), str(Path(__file__).with_name("vault.json"))):
        try: return json.load(open(p))
        except Exception: pass
    return {"strategies": {}}

def validate_year(progress=None, only=None, as_of=None):
    """Annual historical screen at actual OANDA prices; not independent holdout proof."""
    import feeds, strategies as SG
    import oanda_history as OH
    as_of=as_of or dt.datetime.now(dt.timezone.utc)
    # A calendar year plus warm-up, and enough slack for leap years/holidays.
    # The two OANDA price bases must never be stitched into one dataset.
    try:
        start,end,windows=OH.annual_windows(OH.gold_5m(400),as_of)
        basis="mid"
    except Exception as mid_error:
        try:
            start,end,windows=OH.annual_windows(feeds.spot_candles(5,400),as_of)
            basis="bid"
        except Exception as bid_error:
            raise RuntimeError(f"annual OANDA coverage unavailable: mid {mid_error}; bid {bid_error}") from bid_error
    names=[n for n in SG.LINEUP if only is None or n in only]
    res={}
    coverage={}
    from generic_exit_shadow import safe_tape, safe_report
    for lab,a,b,cc,covered in windows:
        res[lab]={}; coverage[lab]=covered
        tape=safe_tape(cc,300,as_of.timestamp())
        # The existing simulator can hold up to 288 subsequent 5m bars.
        # Do not turn a truncated quarter-end path into a realised result.
        allowed={x["time"] for x in cc[:-288] if a<=x["time"]<b}
        for i,name in enumerate(names):
            if progress: progress(f"Annual spot screen: {lab}, {name} ({i+1}/{len(names)})")
            try:
                if SG.tf_of(name)==1: raise ValueError("minute strategy requires M1 history")
                # Signals are generated using only this quarter and its lookback.
                sigs=[x for x in SG.signals(name,cc) if a<=x["time"]<b]
                eligible=[x for x in sigs if x["time"] in allowed]
                rt=sim(cc,eligible)
                if any(not math.isfinite(r) or t not in allowed for r,t in rt):
                    raise ValueError("invalid annual simulation result")
                ses={}
                for r,t in rt:
                    name_s=SG.session_of(t); x=ses.setdefault(name_s,[0,0.0]); x[0]+=1; x[1]+=r
                own_coverage=_own_exit_coverage(eligible,rt) if name in SG.DAPPA_LINEUP else None
                res[lab][name]={"status":"ok","trades":len(rt),"R":float(sum(r for r,_ in rt)),"sessions":ses,"tail_excluded":len(sigs)-len(eligible)}
                if own_coverage is not None:res[lab][name]["own_exit_coverage"]=own_coverage
                else:
                    # Exactly the legacy eligible cohort; existing tail_excluded
                    # remains distinct. No shadow statistic enters pass/veto.
                    res[lab][name]["exit_chronology_shadow"]=safe_report(tape,eligible)
            except Exception as exc:
                res[lab][name]={"status":"error","trades":None,"R":None,"sessions":{},"tail_excluded":None,"error":type(exc).__name__}
    vault={}
    for name in names:
        quarters=[res[y][name] for y in res]
        valid=[v for v in quarters if v["status"]=="ok"]
        complete=len(valid)==4 and all(not (v.get("own_exit_coverage") or {}).get("unresolved") for v in valid)
        yrs={y:{**{k:v for k,v in res[y][name].items() if k!="sessions"},"R":round(res[y][name]["R"],1) if res[y][name]["R"] is not None else None} for y in res}
        tot=sum(v["R"] for v in valid); n=sum(v["trades"] for v in valid)
        act=[v for v in valid if v["trades"]>=5]; up=sum(v["R"]>0 for v in act)
        ses={}
        for v in valid:
            for s_,(n_,r_) in v["sessions"].items():
                x=ses.setdefault(s_,{"trades":0,"R":0.0}); x["trades"]+=n_; x["R"]+=r_
        ses={s_:{"trades":v["trades"],"R":round(v["R"],1),"pass":bool(complete and v["trades"]>=6 and v["R"]>0)} for s_,v in ses.items()}
        vault[name]={"integrity_version":OH.ANNUAL_INTEGRITY,"window_start":start,"window_end":end,"price_basis":basis,
            "status":"complete" if complete else "incomplete","sessions":ses,"years":yrs,"trades":n,"total_R":round(tot,1),
            "avg_R":round(tot/n,3) if n else None,"years_up":int(up),"years_active":len(act),
            "pass":bool(complete and n>=15 and tot>0 and act and up>=len(act)/2)}
    meta={"built":dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
          "integrity_version":OH.ANNUAL_INTEGRITY,"window_start":start,"window_end":end,"price_basis":basis,
          "data":f"OANDA XAU/USD {basis} 5-minute, 12-month window at actual historical prices",
          "coverage":coverage,"scope":"Historical screening, not independent holdout or proof of profitability; 85% quarterly and 75% monthly coarse weekday coverage minimum; no current-price normalization or incomplete quarter-tail exits.",
          "rule":"pass = four evaluated quarters, at least 15 trades, positive total R and up in at least half of active quarters"}
    return {"meta":meta,"strategies":vault}

VAULT = _vault()
VAULT_MODE = os.getenv("VAULT_MODE", "warn")   # warn = label only (ALPHA decides) · veto = block 10-year losers

def _vault_gate_ok(name,session=None):
    """Preserve the separately configured legacy veto until a corrected screen exists."""
    v=VAULT["strategies"].get(name)
    if not (v and v.get("pass")): return False
    if session is None:return True
    return bool((v.get("sessions") or {}).get(session,{}).get("pass"))

def vault_ok(name,session=None):
    """Advisory evidence must never call an old rebased result verified."""
    from oanda_history import ANNUAL_INTEGRITY
    v=VAULT["strategies"].get(name) or {}
    return bool(v.get("integrity_version")==ANNUAL_INTEGRITY and v.get("status")=="complete" and _vault_gate_ok(name,session))

def _save_annual_vault(S, previous, updated):
    """Retain pre-correction evidence once and atomically replace the current report."""
    from oanda_history import ANNUAL_INTEGRITY
    base=os.path.dirname(os.path.abspath(S.DB_PATH))
    path=os.path.join(base,"vault_live.json")
    legacy=os.path.join(base,"vault_legacy_pre_integrity.json")
    if previous.get("strategies") and (previous.get("meta") or {}).get("integrity_version")!=ANNUAL_INTEGRITY and not os.path.exists(legacy):
        with open(legacy+".tmp","w") as f: json.dump(previous,f,allow_nan=False)
        os.replace(legacy+".tmp",legacy)
    with open(path+".tmp","w") as f: json.dump(updated,f,allow_nan=False)
    os.replace(path+".tmp",path)


async def vault_loop(S):
    global VAULT
    import strategies as SG
    from oanda_history import ANNUAL_INTEGRITY
    await asyncio.sleep(30)
    while True:
        built = (VAULT.get("meta") or {}).get("built") or "2000-01-01"
        fresh = "OANDA" in ((VAULT.get("meta") or {}).get("data") or "") and (VAULT.get("meta") or {}).get("integrity_version")==ANNUAL_INTEGRITY
        try: age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(built)).days
        except Exception: age = 99
        missing = [n for n in SG.LINEUP if n not in (VAULT.get("strategies") or {})] if fresh and age < 7 else []
        if missing and len(missing) <= 20:      # new line-up strategies: test only those now, keep the rest of the year's results
            try:
                S.mark("vault", "running", f"1-year test for {len(missing)} new strategies…")
                v = await asyncio.to_thread(validate_year, lambda m: S.mark("vault", "running", m, feed=False), set(missing))
                updated={"meta": VAULT.get("meta"), "strategies": {**VAULT["strategies"], **v["strategies"]}}
                _save_annual_vault(S,VAULT,updated); VAULT=updated
                S.mark("vault","ok",f"Annual historical screen added for {len(missing)} new strategies; per-strategy window recorded")
            except Exception as e:
                S.mark("vault", "failed", f"new-strategy test failed: {str(e)[:100]}"); await asyncio.sleep(3600)
        if not fresh or age >= 7:      # weekly: re-run the 1-year test on real spot data
            try:
                S.mark("vault", "running", "rebuilding the 1-year test on real spot gold…")
                v = await asyncio.to_thread(validate_year, lambda m: S.mark("vault", "running", m, feed=False))
                _save_annual_vault(S,VAULT,v); VAULT=v
                passed=sum(x["pass"] for x in v["strategies"].values())
                S.mark("vault","ok",f"Annual historical screen rebuilt: {passed}/{len(v['strategies'])} passed; not independent holdout proof")
            except Exception as e:
                S.mark("vault","failed",f"Annual rebuild blocked; prior evidence retained, not newly validated: {str(e)[:100]}")
                await asyncio.sleep(3600)
                continue
        if not market_status()[0]:
            S.mark("vault", "idle", market_status()[1], feed=False); await market_aware_sleep(300); continue
        try:
            st = get_settings(S)
            rows = ((st.get("leaderboard") or {}).get("rows") or [])
            q = [r["strategy"] for r in rows if r.get("qualified")]
            vetoed = [n for n in q if not vault_ok(n)]
            passed = len(VAULT["strategies"]) and sum(v["pass"] for v in VAULT["strategies"].values())
            calling = [n for lst in (st.get("by_session") or {}).values() for n in lst]
            unproven = sorted({n for n in calling if not (_vault_gate_ok(n) if VAULT_MODE=="veto" else vault_ok(n))})
            note = (f"{passed}/{len(VAULT['strategies'])} setups passed the annual historical screen (not independent proof) · "
                    + (("vetoing " if VAULT_MODE == "veto" else "warning: ") + f"{len(unproven)} BACKTESTER picks lack a passing screen ({', '.join(unproven[:2])})"
                       if unproven else "all BACKTESTER picks have a passing historical screen"))
            S.mark("vault", "ok", note, feed=False)
        except Exception as e:
            S.mark("vault", "failed", f"vault error: {str(e)[:120]}")
        await asyncio.sleep(120)

# ── LEDGER track record ─────────────────────────────────────
def track_record(S):
    with S.db() as con:
        rows = con.execute("SELECT status, setup, received, entry, sl FROM signals").fetchall()
        # Additional read-only, versioned current cohort. Preserve the legacy
        # standing account and historical display rather than rewriting it.
        from signal_tracking import summary as tracking_summary
        try:
            tracking=tracking_summary(con);audit=tracking["modeled_result_audit"];tp1=tracking["tp1_audit"]
        except (sqlite3.Error,KeyError,TypeError,ValueError): audit=None;tp1=None
    closed = [r for r in rows if r[0] in R_OF]
    def net(r):
        dist = abs((r[3] or 0) - (r[4] or 0))
        import paper_lineup as PL
        return PL.r_of(r[0], r[1]) - (SPREAD_PER_OZ / dist if dist else 0)
    by = {}
    for r in closed:
        k = (r[1] or "").replace("SNIPER · ", "") or "TradingView"
        b = by.setdefault(k, {"calls": 0, "R": 0.0, "wins": 0}); b["calls"] += 1; b["R"] += net(r); b["wins"] += net(r) > 0
    wins = sum(net(r) > 0 for r in closed); tot = sum(net(r) for r in closed)
    return {"calls": len(rows), "open": sum(r[0] in ("OPEN", "TP1") for r in rows), "closed": len(closed),
            "tp2": sum(r[0] == "TP2" for r in closed), "be": sum(r[0] == "BE" for r in closed), "sl": sum(r[0] == "SL" for r in closed),
            "win_rate": round(wins / len(closed), 3) if closed else None, "total_R": round(tot, 1),
            "since": min((r[2] for r in rows), default=None),
            "modeled_result_audit":audit,"tp1_audit":tp1,
            "scope":"Legacy status-based account/report; see separate current stored-plan outcome audit",
            "by_strategy": sorted(({"strategy": k, **{**v, "R": round(v["R"], 1)}} for k, v in by.items()), key=lambda x: -x["R"])}

# ── PAPER ACCOUNT: £10,000 taking every group call at 1% risk ─────
PAPER_START, PAPER_RISK = 10000.0, 0.01
SPREAD_PER_OZ = 0.25          # $ cost per oz, round trip

def paper_account(S, fx=1.27):
    """Every call, in order: risk 1% of the current balance; half off at TP1 (2R), stop to entry, rest at TP2 (3R).
    TP2 = +2.5R, breakeven after TP1 = +1R, stop = -1R, minus the spread. Balances compound."""
    with S.db() as con:
        rows = con.execute("SELECT id, received, entry, sl, status, raw, setup FROM signals ORDER BY id").fetchall()
    bal = PAPER_START; peak = bal; dd = 0.0; trades = []; now = dt.datetime.now(dt.timezone.utc)
    for sid, rec, e, sl, st_, raw, setup in rows:
        import paper_lineup as PL
        r = PL.r_of(st_, setup) if st_ in R_OF else None
        try: rp = float(json.loads(raw or "{}").get("risk_pct") or 1) / 100
        except Exception: rp = PAPER_RISK
        dist = abs((e or 0) - (sl or 0))
        if r is None or not dist: continue
        risk = bal * rp
        lots = max(0.01, round(risk * fx / (dist * 100), 2))
        cost = SPREAD_PER_OZ * 100 * lots / fx
        gbp = round(risk * r - cost, 2); bal += gbp; peak = max(peak, bal); dd = max(dd, (peak - bal) / peak)
        trades.append({"id": sid, "time": rec, "gbp": gbp, "balance": round(bal, 2), "lots": lots})
    def _ts(x):
        t = dt.datetime.fromisoformat(str(x).replace(" ", "T"))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    since = lambda d: round(sum(t["gbp"] for t in trades if _ts(t["time"]) >= now - dt.timedelta(days=d)), 2)
    return {"start": PAPER_START, "balance": round(bal, 2), "pnl": round(bal - PAPER_START, 2), "pct": round((bal / PAPER_START - 1) * 100, 2),
            "today": since(1), "week": since(7), "max_dd_pct": round(dd * 100, 2), "trades": trades[-200:],
            "by_id": {t["id"]: t["gbp"] for t in trades}}

# ── COACH: weekly report to the group, Sundays 18:00 UK ─────
def week_report(S):
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)).isoformat()
    with S.db() as con:
        rows = con.execute("SELECT status, setup, side FROM signals WHERE received >= ?", (since,)).fetchall()
    closed = [r for r in rows if r[0] in R_OF]; tot = sum(__import__("paper_lineup").r_of(r[0], r[1]) for r in closed)
    lines = ["📊 <b>Here's how the week went</b>", ""]
    if not rows:
        lines += ["No calls this week. Nothing lined up well enough, and I'd rather sit out than force a trade."]
    else:
        lines += [f"Calls: <b>{len(rows)}</b>  ·  closed: {len(closed)}  ·  still open: {len(rows) - len(closed)}",
                  f"🎯 Full target (TP2): {sum(r[0] == 'TP2' for r in closed)}",
                  f"➖ Breakeven after TP1: {sum(r[0] == 'BE' for r in closed)}",
                  f"🛑 Stopped out: {sum(r[0] == 'SL' for r in closed)}",
                  "", f"Result: <b>{tot:+.1f}R</b>  (R = what each trade risked)"]
    try:
        pa = paper_account(S, S.gbpusd())
        lines += ["", f"💷 Paper account: £{pa['balance'] - pa['week']:,.0f} → £{pa['balance']:,.0f} ({pa['week']:+,.0f} this week · {pa['pct']:+.1f}% all time)"]
    except Exception:
        pass
    rec = track_record(S)
    if rec["closed"]:
        lines += ["", f"All-time: {rec['closed']} closed calls · {rec['win_rate'] * 100:.0f}% winners · {rec['total_R']:+.1f}R"]
    return "\n".join(lines)

async def coach_loop(S):
    from zoneinfo import ZoneInfo
    await asyncio.sleep(40)
    while True:
        try:
            uk = dt.datetime.now(ZoneInfo("Europe/London")); st = get_settings(S)
            due = uk.weekday() == 6 and uk.hour >= 18 and st.get("coach_last") != uk.date().isoformat()
            if due:
                st_set = uk.date().isoformat(); set_setting(S, "coach_last", st_set)
                if S.TG_TOKEN and S.TG_GROUP:
                    await S.tg_send(S.TG_GROUP, week_report(S))
                    S.mark("coach", "ok", "posted the weekly results to the group")
                else:
                    S.mark("coach", "failed", "weekly report ready but Telegram isn't set up")
            else:
                days = (6 - uk.weekday()) % 7
                S.mark("coach", "idle", f"next weekly report: Sunday 18:00 UK" + (" (today)" if days == 0 and uk.hour < 18 else ""), feed=False)
        except Exception as e:
            S.mark("coach", "failed", f"coach error: {str(e)[:120]}")
        await asyncio.sleep(300)

# ── MACRO / ATLAS / TIDE: market intelligence ──────────────
INTEL = {}
EVIDENCE_STAMPS = {}

from spot_evidence import closed_five_snapshot, fresh_five_snapshot

def stamp_evidence(key, source, bar_close=None):
    EVIDENCE_STAMPS[key] = {"at":time.time(),"source":source,"bar_close":bar_close}

def blend(key, r):
    """Fold the official data into the agents' own reads: real yields into Inverse Watch, GLD tonnes into ETF Flows."""
    if key == "macro" and INTEL.get("real_yields"):
        ry = INTEL["real_yields"]; push = 1 if ry["bias"] == "BULLISH" else -1 if ry["bias"] == "BEARISH" else 0
        r["score"] = r.get("score", 0) + push; r["real_yields"] = ry
        r["bias"] = "BULLISH" if r["score"] >= 1 else "BEARISH" if r["score"] <= -1 else "NEUTRAL"
        r["why"] = ry["why"] + " · " + r.get("why", "")
    if key == "etf" and INTEL.get("gld"):
        g = INTEL["gld"]; r["gld"] = g
        if g["bias"] != "NEUTRAL": r["bias"] = g["bias"]
        r["why"] = g["why"] + " · " + r.get("why", "")
    return r

async def outside_feeds(S, last):
    """Official daily data (FRED, SPDR) hourly; retail crowd every 30 min. Status of each feed is shown on the desk."""
    import feeds
    if time.time() - last.get("feeds", 0) >= 3600:
        last["feeds"] = time.time()
        for key, fn in (("real_yields", feeds.real_yields), ("gold_vol", feeds.gold_vol), ("gld", feeds.gld_holdings)):
            r = await asyncio.to_thread(fn)
            if r: INTEL[key] = r; stamp_evidence(key,"official source refreshed"); set_setting(S, key, r)
        gv = INTEL.get("gold_vol")
        if gv: S.mark("regime", S.AGENTS["regime"]["status"] if S.AGENTS["regime"]["status"] != "failed" else "ok", f"gold volatility: {gv['why']}", feed=gv["state"] == "SPIKE")
    if time.time() - last.get("crowd", 0) >= 1800:
        last["crowd"] = time.time()
        r = await asyncio.to_thread(feeds.crowd)
        if r: INTEL["crowd"] = r; stamp_evidence("crowd","Myfxbook"); set_setting(S, "crowd", r); S.mark("crowd", "ok", r["why"], feed=r["crowd"] != "BALANCED")
        else: S.mark("crowd", "idle", feeds.STATUS.get("crowd", {}).get("note", "no data"), feed=False)
    INTEL["feeds"] = dict(feeds.STATUS)

async def intel_loop(S):
    import intel
    await asyncio.sleep(15)
    last = {"macro": 0, "atlas": 0, "tide": 0, "etf": 0}
    while True:
        open_, why = market_status(); every = 300
        try: await outside_feeds(S, last)          # official daily data + crowd, open or closed
        except Exception as e: S.mark("macro", "failed", f"outside data error: {str(e)[:100]}")
        if not open_ and INTEL.get("macro") :   # closed: one reading is enough until the open
            for k in ("macro", "etf", "tide"):
                S.mark(k, "idle", why + " · last reading kept", feed=False)
            await market_aware_sleep(300); continue
        for key, fn, agent, gap in (("macro", intel.macro_scan, "macro", every), ("tide", intel.tide_scan, "tide", 6 * 3600),
                                    ("etf", intel.etf_scan, "etf", 3600)):
            if time.time() - last[key] < gap: continue
            try:
                S.mark(agent, "running", "scanning…", feed=False)
                r = await asyncio.to_thread(fn); r = blend(key, r); INTEL[key] = r; stamp_evidence(key,"external context"); last[key] = time.time(); set_setting(S, key, r)
                if key in ("macro", "etf"):
                    S.mark(agent, "ok", f"{r['bias']} for gold · {r['why']}", feed=r["bias"] != "NEUTRAL")
                else:
                    S.mark(agent, "ok", f"{r['crowd']} · {r['why']} (report {r['report_date']})", feed=False)
            except Exception as e:
                S.mark(agent, "failed", f"{key} scan error: {str(e)[:100]}")
        await asyncio.sleep(60)

async def technical_loop(S):
    import intel
    await asyncio.sleep(15)
    last = {"atlas": 0}
    while True:
        open_, why = market_status(); every = 300
        if not open_:
            for k in ("atlas", "structure", "liquidity", "smc"):
                S.mark(k, "idle", why + " · last reading kept", feed=False)
            await market_aware_sleep(60); continue
        current = LAST.get("c") or []
        candle_key = (LAST.get("provider"), current[-1]["time"] if current else None)
        if candle_key != last.get("pa_key") or time.time() - last.get("pa", 0) >= 300:
            try:
                import smc as SM
                c = LAST.get("c") or []
                source = "spot" if LAST.get("source")=="spot" and not LAST.get("err") and fresh_five_snapshot(c,time.time()) else "unverified chart"
                long5 = closed_five_snapshot(LAST.get("c5_long") or [], time.time())
                if source=="spot" and LAST.get("provider") in ("oanda",) and len(long5)>len(c) and long5 and c and long5[-1]["time"]>=c[-1]["time"]-300:
                    # Same provider's longer five-minute history; append its newest complete bars.
                    c = [x for x in long5 if x["time"] < c[0]["time"]] + c
                if S.TD_KEY and len(c) < 2000 and LAST.get("provider") in (None,"twelve_data") and (getattr(S,"FEED",None) is None or S.FEED.td_allowed()):
                    try:
                        fetched = await S.fetch_candles("5min",5000)
                        verified = closed_five_snapshot(fetched,time.time())
                        if fresh_five_snapshot(verified,time.time()):
                            c,source = verified,"spot"
                    except Exception: pass
                if source!="spot":
                    raise RuntimeError("no fresh completed spot candles for technical specialists")
                stc = await asyncio.to_thread(SM.structure, c); INTEL["structure"] = stc
                lq = await asyncio.to_thread(SM.liquidity, c); INTEL["liquidity"] = lq
                sm = await asyncio.to_thread(SM.smc, c); INTEL["smc"] = sm
                last["pa"] = time.time()
                last["pa_key"] = candle_key
                for key in ("structure","liquidity","smc"):
                    stamp_evidence(key,source,bar_close=c[-1]["time"]+300)
                S.mark("structure", "ok", f"{stc['bias']} ({stc['aligned']}/4 aligned) · {stc['why']}", feed=False)
                S.mark("liquidity", "ok", lq["why"], feed=bool(lq["sweeps"]))
                S.mark("smc", "ok", sm["why"], feed=bool(sm["inside"]))
            except Exception as e:
                for key in ("structure", "liquidity", "smc"):
                    S.mark(key, "failed", f"technical analysis error: {type(e).__name__}")
        if candle_key != last.get("atlas_key") or time.time() - last["atlas"] >= every:
            try:
                c = LAST.get("c") or []
                source = "spot" if LAST.get("source")=="spot" and not LAST.get("err") and fresh_five_snapshot(c,time.time()) else "unverified chart"
                dc = None
                if LAST.get("provider") in ("oanda",) and source=="spot":
                    dc = [x for x in (LAST.get("daily") or []) if x["time"]+86400 <= time.time()] or None
                elif S.TD_KEY and (getattr(S,"FEED",None) is None or S.FEED.td_allowed()):
                    if time.time()-TD_DAILY["at"] > 3600 or not TD_DAILY["c"]:
                        try: TD_DAILY.update(c=await S.fetch_candles("1day",400), at=time.time())
                        except Exception: TD_DAILY.update(c=None)
                    dc = TD_DAILY["c"]
                if S.TD_KEY and LAST.get("provider") in (None,"twelve_data") and (getattr(S,"FEED",None) is None or S.FEED.td_allowed()):
                    if source!="spot":
                        try:
                            verified=closed_five_snapshot(await S.fetch_candles("5min",500),time.time())
                            if fresh_five_snapshot(verified,time.time()):
                                c,source=verified,"spot"
                        except Exception: pass
                if source!="spot" or not dc or len(dc)<3:
                    raise RuntimeError("fresh spot intraday and daily levels unavailable")
                r = await asyncio.to_thread(intel.atlas_scan, c, dc); INTEL["atlas"] = r; stamp_evidence("atlas",source,bar_close=c[-1]["time"]+300); last["atlas"] = time.time(); last["atlas_key"] = candle_key; set_setting(S, "atlas", r)
                sup, res = r.get("support"), r.get("resistance")
                S.mark("atlas", "ok", f"gold {r['price']} · 4h {r['trend_4h']} · daily {r['trend_daily']} · support "
                       f"{sup['name'] + ' ' + str(sup['price']) if sup else '—'} · resistance {res['name'] + ' ' + str(res['price']) if res else '—'}", feed=False)
            except Exception as e:
                S.mark("atlas", "failed", f"levels error: {str(e)[:100]}")
        await asyncio.sleep(10)

# ── HERALD: news desk, every 5 minutes ─────────────────────
NEWS = {}

def _uk(t):
    from zoneinfo import ZoneInfo
    return dt.datetime.fromisoformat(t).astimezone(ZoneInfo("Europe/London"))

async def herald_alerts(S, n):
    """Red-folder heads-up 30 min before each high-impact USD release, and a 07:00 UK list of today's red folders."""
    if not (S.TG_TOKEN and S.TG_GROUP): return
    from zoneinfo import ZoneInfo
    st = get_settings(S); sent = set(st.get("herald_sent") or []); now = dt.datetime.now(dt.timezone.utc)
    head = ""
    for e in n.get("red_folder") or []:
        if e["country"] != "USD": continue
        mins = (dt.datetime.fromisoformat(e["time"]) - now).total_seconds() / 60
        key = "pre:" + e["time"] + e["title"]
        if 0 < mins <= 30 and key not in sent:
            await S.tg_send(S.TG_GROUP, head + f"⚠️ Heads up, big news in {round(mins)} min\n\n"
                f"🇺🇸 <b>{e['title']}</b> · {_uk(e['time']):%H:%M} UK\nForecast <code>{e['forecast'] or '—'}</code> · previous <code>{e['previous'] or '—'}</code>\n"
                f"📈 {e['expect'][0].upper() + e['expect'][1:]}.\n\nI'm sitting out until 15 min after it's out. Protect any open trades.")
            sent.add(key); S.mark("news", "ok", f"posted red-folder warning: {e['title']}")
    uk = dt.datetime.now(ZoneInfo("Europe/London")); dkey = "day:" + uk.date().isoformat()
    today = [e for e in (n.get("red_folder") or []) if _uk(e["time"]).date() == uk.date()]
    if uk.hour >= 7 and dkey not in sent and uk.weekday() < 5:
        if today:
            lines = [f"{_uk(e['time']):%H:%M}  {e['country']}  <b>{e['title']}</b>  (f {e['forecast'] or '—'} / p {e['previous'] or '—'})" for e in today]
            await S.tg_send(S.TG_GROUP, head + "📅 Big news today (UK time):\n\n" + "\n".join(lines) +
                            "\n\nGold can whip around these times, so be careful.")
            S.mark("news", "ok", f"posted today's {len(today)} red-folder events")
        sent.add(dkey)
    set_setting(S, "herald_sent", sorted(sent)[-200:])

async def herald_loop(S):
    import news
    await asyncio.sleep(10)
    last_bias = None
    while True:
        try:
            S.mark("news", "running", "scanning Forex Factory + gold headlines", feed=False)
            n = await news.scan(S)
            from official_calendar import attach as attach_official_calendar
            n = attach_official_calendar(n)
            NEWS.clear(); NEWS.update(n); set_setting(S, "news", n)
            nxt = f" · next: {n['next_high']['title']} in {n['mins_to_next']} min" if n.get("next_high") else ""
            note = f"{n['bias']} for gold ({n['score']:+}) · {n['why']}{nxt}"
            if n["blackout"]: note = f"STAND ASIDE: {n['blackout_why']} · " + note
            S.mark("news", "failed" if n["blackout"] else "ok", note, feed=(n["bias"] != last_bias or n["blackout"]))
            if not n["sources"]:
                S.mark("news", "failed", "no news source reachable right now")
            await herald_alerts(S, n)
            last_bias = n["bias"]
        except Exception as e:
            S.mark("news", "failed", f"news scan error: {str(e)[:120]}")
        await market_aware_sleep(300 if market_status()[0] else 1800)   # every 5 min open, 30 min when closed

# ── market hours (OANDA XAU/USD regular 18:05 New York reopening) ──
def trading_bar(ts):
    """True for a bar starting in the regular OANDA gold session, excluding daily/weekend breaks."""
    from agent_market_data import scheduled_closed
    return not scheduled_closed(ts,"oanda")


def gold_holiday(d):
    """Days gold doesn't trade: Christmas Day, New Year's Day and Good Friday."""
    if (d.month, d.day) in ((12, 25), (1, 1)): return True
    y = d.year; g = y % 19; c = y // 100; h = (c - c // 4 - (8 * c + 13) // 25 + 19 * g + 15) % 30
    i = h - h // 28 * (1 - 29 // (h + 1) * ((21 - g) // 11)); j = (y + y // 4 + i + 2 - c + c // 4) % 7; k = i - j       # Easter Sunday
    m = 3 + (k + 40) // 44; easter = dt.date(y, m, k + 28 - 31 * (m // 4)); return d == easter - dt.timedelta(days=2)

def _gold_open(ny):
    from agent_market_data import scheduled_closed,OANDA_GOLD_OPEN
    h,day=ny.hour,ny.date()
    if scheduled_closed(ny.timestamp(),"oanda"): return False
    return not (gold_holiday(day) and h < OANDA_GOLD_OPEN.hour) and not (gold_holiday(day + dt.timedelta(days=1)) and h >= 17)

def market_status(now=None):
    from zoneinfo import ZoneInfo
    ny = (now or dt.datetime.now(dt.timezone.utc)).astimezone(ZoneInfo("America/New_York"))
    if _gold_open(ny): return True, ""
    from agent_market_data import OANDA_GOLD_OPEN
    nxt=ny.replace(hour=OANDA_GOLD_OPEN.hour,minute=OANDA_GOLD_OPEN.minute,second=0,microsecond=0)
    while nxt <= ny or not _gold_open(nxt): nxt += dt.timedelta(days=1)
    left = nxt - ny; hrs = int(left.total_seconds() // 3600); mins = int(left.total_seconds() % 3600 // 60)
    uk = nxt.astimezone(ZoneInfo("Europe/London"))
    return False, f"market closed · reopens {uk:%a %H:%M} UK (in {hrs}h {mins}m)"

async def market_aware_sleep(seconds):
    """Preserve normal cadence, but wake within five seconds of reopening."""
    was_open = market_status()[0]
    deadline = time.monotonic() + seconds
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        await asyncio.sleep(min(5, remaining) if not was_open else remaining)
        if not was_open and market_status()[0]:
            return

# ── TRADE MANAGER: looks after every open call ─────────────
async def manager_loop(S):
    """Every minute while gold trades, for each open call:
       · in profit 1.5R before TP1 -> 'move stop to breakeven'
       · red-folder USD news within 30 min -> 'protect the trade'
       · dollar & yields turn against it -> caution
       · Scanner finds the opposite setup -> 'consider closing'
       · open 8h without reaching TP1 -> 'trade has stalled'
    Each warning is posted once, as a reply to the original call."""
    import sqlite3
    await asyncio.sleep(45)
    while True:
        try:
            if not market_status()[0]:
                S.mark("manager", "idle", market_status()[1], feed=False); await market_aware_sleep(300); continue
            c = LAST.get("c")
            with S.db() as con:
                con.row_factory = sqlite3.Row
                open_ = [dict(r) for r in con.execute("SELECT * FROM signals WHERE status IN ('OPEN','TP1') ORDER BY id")]
            if not open_ or not c:
                S.mark("manager", "idle", "no open calls to manage" if not open_ else "waiting for prices", feed=False)
                await asyncio.sleep(60); continue
            q=S.shared_quote()
            if q.get("status")!="STREAMING" or not q.get("streaming"):
                S.mark("manager","idle","waiting for fresh live spot quote",feed=False)
                await asyncio.sleep(60); continue
            st = get_settings(S); sent = set(st.get("mgr_sent") or []); px = q["price"]; now = dt.datetime.now(dt.timezone.utc)
            notes = []
            for t in open_:
                buy = t["side"] == "BUY"; risk = abs(t["entry"] - t["sl"]) or 1
                r_now = ((px - t["entry"]) if buy else (t["entry"] - px)) / risk
                msgs = []
                # Original management rule: stop to entry only after TP1 is recorded.
                nh = NEWS.get("next_high"); m2 = NEWS.get("mins_to_next")
                if nh and m2 is not None and 0 <= m2 <= 30:
                    msgs.append(("news" + nh["time"], f"⚠️ {nh['title']} is out in {m2} min and it could spike. Worth taking some profit or moving the stop to entry."))
                mb = (INTEL.get("macro") or {}).get("bias")
                if mb and ((mb == "BEARISH") == buy) and mb != "NEUTRAL":
                    msgs.append(("macro", f"The dollar and yields have turned against this one ({(INTEL['macro'].get('why') or '')[:70]}). I'd tighten the stop."))
                opp = [x for x in (st.get("recent_setups") or []) if x["side"] != t["side"] and x["time"] > int(dt.datetime.fromisoformat(t["received"]).timestamp())]
                if opp:
                    msgs.append(("opp", "A setup's just shown up the other way. I'd lock in some profit or think about closing."))
                age_h = (now - dt.datetime.fromisoformat(t["received"])).total_seconds() / 3600
                if t["status"] == "OPEN" and age_h >= 8:
                    msgs.append(("stall", f"This one's stalled ({age_h:.0f}h and no TP1, sitting at {r_now:+.1f}R). Fine to close it at market if you want out."))
                for key, text in msgs:
                    k = f"{t['id']}:{key}"
                    if k in sent: continue
                    sent.add(k); notes.append(f"#{t['id']} {text.split('</b>')[0].split('<b>')[-1]}")
                    # Context warnings stay on the dashboard; no untested stop/exit changes in Telegram.
            set_setting(S, "mgr_sent", sorted(sent)[-400:])
            for n in notes: S.mark("manager", "ok", n)
            if not notes:
                S.mark("manager", "ok", f"managing {len(open_)} open call(s) · gold {px:.2f}", feed=False)
        except Exception as e:
            S.mark("manager", "failed", f"manager error: {str(e)[:100]}")
        await asyncio.sleep(60)

# ── COPY SCOUT: proven traders' calls, checked by the crew ─
async def copy_loop(S):
    import copyscout as CS
    await asyncio.sleep(60)
    chans, chans_at = [], 0
    while True:
        try:
            if time.time() - chans_at > 6 * 3600:
                chans = await asyncio.to_thread(CS.discover); chans_at = time.time()
            st = get_settings(S); calls = dict(st.get("copy_calls") or {})
            c = LAST.get("c1") or LAST.get("c") or []
            if not c:   # market closed / no live candles yet: fetch some real prices to verify past calls
                try: c = to_candles(await asyncio.to_thread(_yf, "5d", "1m"))
                except Exception: c = []
            new = 0
            for ch in chans:
                try: posts = await asyncio.to_thread(CS.read_channel, ch)
                except Exception: continue
                for p in posts:
                    sg = CS.parse(p["text"])
                    if not sg: continue
                    k = CS.key(ch, sg)
                    if k in calls: continue
                    calls[k] = {"ch": ch, "post": p["post"], "time": p["time"], **sg, "status": None, "R": None}; new += 1
                await asyncio.sleep(2)
            # verify outcomes against real prices
            for k, x in calls.items():
                if x["status"] is None and c and x["time"] >= c[0]["time"]:
                    o, r = CS.outcome(x, c)
                    if o: x["status"], x["R"] = o, r
            # leaderboard: proven = 10+ verified calls and profit factor >= 1.1
            board = {}
            for x in calls.values():
                b = board.setdefault(x["ch"], {"channel": x["ch"], "calls": 0, "closed": 0, "wins": 0, "won_R": 0.0, "lost_R": 0.0})
                b["calls"] += 1
                if x["status"]:
                    b["closed"] += 1
                    if x["R"] > 0: b["wins"] += 1; b["won_R"] += x["R"]
                    else: b["lost_R"] += -x["R"]
            for b in board.values():
                b["pf"] = round(b["won_R"] / b["lost_R"], 2) if b["lost_R"] else (99.0 if b["won_R"] else None)
                b["win_rate"] = round(b["wins"] / b["closed"], 2) if b["closed"] else None
                b["total_R"] = round(b["won_R"] - b["lost_R"], 1)
                b["proven"] = b["closed"] >= 10 and (b["pf"] or 0) >= 1.1
            rows = sorted(board.values(), key=lambda b: (b["proven"], b["total_R"]), reverse=True)
            calls = dict(sorted(calls.items(), key=lambda kv: kv[1]["time"])[-1500:])
            set_setting(S, "copy_calls", calls); set_setting(S, "copy_board", rows)
            # fresh calls from proven channels -> crew check -> post if they agree
            proven = {b["channel"]: b for b in rows if b["proven"]}
            # External calls remain research/context only; the main scanner owns publication.
            if False:
                sent = set(st.get("copy_sent") or [])
                for k, x in calls.items():
                    if k in sent or x["ch"] not in proven or time.time() - x["time"] > 15 * 60: continue
                    sent.add(k); px = c[-1]["close"]; b = proven[x["ch"]]
                    if abs(px - x["entry"]) > abs(x["entry"] - x["sl"]):
                        S.mark("copy", "ok", f"{x['ch']} {x['side']} @ {x['entry']} skipped: price already moved too far"); continue
                    risk_p = abs(x["entry"] - x["sl"]) / PIP
                    sig = {"symbol": "XAUUSD", "tf": "5", "side": x["side"], "entry": x["entry"], "sl": x["sl"], "tp1": x["tp1"],
                           "tp2": round(x["entry"] + (3 if x["side"] == "BUY" else -3) * abs(x["entry"] - x["sl"]), 2),
                           "risk_pips": round(risk_p, 1), "setup": f"SNIPER · Copy: {x['ch']}", "time": x["time"]}
                    why = hedge(S, sig, st)
                    if why: S.mark("copy", "failed", f"{x['ch']} {x['side']}: Risk Guard said no ({why})"); continue
                    sc, parts = quant_score(sig, c, None)
                    if sc < st["min_score"]:
                        S.mark("copy", "failed", f"{x['ch']} {x['side']}: crew disagrees (score {sc}/10)"); continue
                    double = any(r["side"] == x["side"] and abs(r["time"] - x["time"]) < 1800 for r in (st.get("recent_setups") or []))
                    sig["why"] = build_why("Copy: " + x["ch"], sig, parts, st)
                    sig["why"]["how"] = (("⭐ DOUBLE CONFIRMATION: our Scanner called this too. " if double else "") +
                                         f"✅ Proven trader + Hazway crew agree. {x['ch']}: {b['closed']} verified calls, "
                                         f"{(b['win_rate'] or 0) * 100:.0f}% to TP1, profit factor {b['pf']}, {b['total_R']:+.1f}R (checked on real prices).")
                    S.mark("copy", "ok", f"CONFIRMED {x['ch']} {x['side']} @ {x['entry']} · crew score {sc}/10" + (" · DOUBLE" if double else ""))
                    await S.process(sig, json.dumps(sig), quant=(sc, parts))
                set_setting(S, "copy_sent", sorted(sent)[-500:])
            S.mark("copy", "ok", f"following {len(chans)} channels · {len(calls)} calls checked · proven: "
                   + (", ".join(list(proven)[:3]) or "none yet (need 10 verified calls, PF ≥ 1.1)") + (f" · {new} new" if new else ""), feed=bool(new))
        except Exception as e:
            S.mark("copy", "failed", f"copy scout error: {str(e)[:100]}")
        await market_aware_sleep(180 if market_status()[0] else 1800)

# ── HEALTH: alerts you if anything stops, and backs up the database nightly ──
async def health_loop(S):
    from zoneinfo import ZoneInfo
    import sqlite3, os
    await asyncio.sleep(120)
    sent = {}
    async def alert(key, text, every=3600):
        if time.time() - sent.get(key, 0) < every: return
        sent[key] = time.time()
        S.mark("health", "failed", text)
        if S.TG_TOKEN and S.TG_CHAT:
            try: await S.tg_send(S.TG_CHAT, "⚠️ Bot health: " + text)
            except Exception: pass
    while True:
        try:
            open_, _ = market_status(); now = dt.datetime.now(dt.timezone.utc); problems = []
            def age(k):
                t = (S.AGENTS.get(k) or {}).get("last")
                return (now - dt.datetime.fromisoformat(t)).total_seconds() / 60 if t else None
            if open_:
                a = age("listener")
                if a is not None:
                    S.record_transfer("listener", "health", f"Scanner heartbeat inspected: {a:.1f} min old; quote {S.shared_quote().get('status', 'unknown')}", "health_probe")
                if S.TD_KEY and LAST.get("provider") == "twelve_data":
                    stream = S.STREAM.shadow_report()
                    valid = stream.get("last_valid_at")
                    if stream.get("stream_status") != "STREAMING" and (valid is None or time.time()-valid > 90):
                        sent["stream_stale_checks"] = sent.get("stream_stale_checks", 0) + 1
                    else:
                        sent["stream_stale_checks"] = 0
                    if sent["stream_stale_checks"] >= 2:
                        problems.append(("stream", f"Spot WebSocket stale across consecutive health checks; quote source {S.shared_quote().get('status', 'unknown')}; reconnects {stream.get('reconnects', 0)}"))
                if a is None: problems.append(("scanner", "Scanner heartbeat missing"))
                elif a > 10: problems.append(("scanner", f"the Scanner hasn't checked gold for {a:.0f} min"))
                quote = S.shared_quote()
                fresh = quote.get("status") in ("STREAMING", "POLLED SPOT") and quote.get("price") is not None and quote.get("age_s") is not None and quote["age_s"] <= 120
                sent["quote_fault_checks"] = 0 if fresh else sent.get("quote_fault_checks", 0) + 1
                if sent["quote_fault_checks"] >= 2:
                    problems.append(("prices", f"Active spot quote unavailable or stale: {quote.get('status', 'unknown')}"))
            for k, a in S.AGENTS.items():
                if k == "health": continue  # do not recursively report our own previous fault
                if a.get("status") == "failed" and "error" in (a.get("note") or ""): problems.append((k, f"{k}: {a['note'][:100]}"))
            try:
                import shutil
                du = shutil.disk_usage(os.path.dirname(os.path.abspath(S.DB_PATH)))
                if du.free < 100 * 2**20: problems.append(("disk", f"Disk almost full: {du.free // 2**20} MB free of {du.total // 2**20} MB. Calls cannot be saved when it is full"))
            except Exception: pass
            if not S.TG_TOKEN: problems.append(("tg", "Telegram isn't connected, so calls can't be posted"))
            if not open_:
                sent["stream_stale_checks"] = 0
                sent["quote_fault_checks"] = 0
            for k, txt in problems: await alert(k, txt)
            if problems: S.mark("health", "failed", f"{len(problems)} problem(s): " + problems[0][1][:110], feed=False)
            if not problems: S.mark("health", "ok", "health checks clear" + ("" if S.TG_CHAT else " · add TELEGRAM_CHAT_ID to get alerts on your phone"), feed=False)
            # nightly backup at 03:00 UK, keep the last 7
            uk = dt.datetime.now(ZoneInfo("Europe/London")); bdir = os.path.join(os.path.dirname(os.path.abspath(S.DB_PATH)), "backups")
            fn = os.path.join(bdir, f"hazway-{uk:%Y%m%d}.db")
            if uk.hour >= 3 and not os.path.exists(fn):
                os.makedirs(bdir, exist_ok=True)
                # A backup must never fill the volume the live database writes to: make room first (keep the
                # newest 2), and only copy if the free space is at least twice the database size.
                for old in sorted(f for f in os.listdir(bdir) if f.startswith("hazway-"))[:-2]: os.remove(os.path.join(bdir, old))
                import shutil
                if shutil.disk_usage(bdir).free >= 2 * os.path.getsize(S.DB_PATH):
                    src = sqlite3.connect(S.DB_PATH); dst = sqlite3.connect(fn); src.backup(dst); dst.close(); src.close()
                else:
                    problems.append(("disk", "Disk nearly full: skipped tonight's backup so the live database keeps room to write"))
                if not problems:
                    S.mark("health", "ok", f"database backed up ({uk:%d %b}); health checks clear")
        except Exception as e:
            S.mark("health", "failed", f"health check error: {str(e)[:100]}")
        await asyncio.sleep(120)

# ── TELEGRAM: /lot, /stats and welcomes ─────────────────────
def _lots(bal_gbp, sig, fx):
    dist = abs(sig["entry"] - sig["sl"]); rp = float(sig.get("risk_pct") or 1)
    # Round DOWN so the stated risk is never exceeded. 0 means even 0.01 lots would risk too much.
    return math.floor(bal_gbp * rp / 100 * fx / (dist * 100) * 100 + 1e-9) / 100, rp

def _balance(txt):
    nums = re.findall(r"[\d,.]+", txt.replace("£", ""))
    try: bal = float(nums[0].replace(",", ""))
    except (IndexError, ValueError): return None
    return bal if math.isfinite(bal) and bal > 0 else None

async def telegram_loop(S):
    import httpx, sqlite3
    await asyncio.sleep(20)
    offset = None
    while True:
        if not S.TG_TOKEN:
            await asyncio.sleep(60); continue
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(45, connect=15)) as cl:
                response = await cl.get(f"{S.TG_API}/bot{S.TG_TOKEN}/getUpdates", params={"timeout": 25, **({"offset": offset} if offset else {}),
                     "allowed_updates": json.dumps(["message", "callback_query"])})
                response.raise_for_status()
                r = response.json()
                if r.get("ok") is not True or not isinstance(r.get("result"), list):
                    raise ValueError("Telegram getUpdates returned an invalid response")
            # Successful authenticated polling proves API connectivity, not delivery.
            S.TG_HEALTH.update(down_since=None, last_ok=S.now(), fails=0)
            S.mark("notifier", "ok", "Telegram polling healthy; delivery separately verified", feed=False)
            for u in r.get("result", []):
                offset = u["update_id"] + 1
                if u.get("callback_query"):          # Yes / Skip buttons on scanner ideas; a fault here must not stop other messages
                    try:
                        if getattr(S, "SCANNER", None): await S.SCANNER.on_callback(u["callback_query"])
                    except Exception as e: S.mark("notifier", "failed", f"scanner button error: {type(e).__name__}", feed=False)
                    continue
                m = u.get("message") or {}; chat = m.get("chat", {}).get("id"); mid = m.get("message_id")
                if not chat: continue
                if m.get("new_chat_members"):
                    names = ", ".join(x.get("first_name", "") for x in m["new_chat_members"] if not x.get("is_bot"))
                    if names:
                        await S.tg_send(chat, f"Welcome {names} 👋\n\nQuick guide: every call has an entry zone, a stop and two targets. "
                                        "Take half off at TP1 and move your stop to entry, then let the rest run to TP2. "
                                        "The reasons for each trade come as a reply underneath.\n\n"
                                        "Send /lot and your account size in £ (like /lot 5000) and I'll tell you your exact lot size. /stats shows how we're doing.")
                    continue
                txt = (m.get("text") or "").strip()
                cmd = txt.split()[0].split("@")[0].lower() if txt.startswith("/") else ""
                if cmd == "/lot":
                    bal = _balance(txt)
                    with S.db() as con:
                        con.row_factory = sqlite3.Row
                        row = con.execute("SELECT * FROM signals WHERE status='OPEN' ORDER BY id DESC LIMIT 1").fetchone()
                    if bal is None:
                        await S.tg_send(chat, "Send your account size in £ after it, like /lot 5000", reply_to=mid); continue
                    if not row:
                        await S.tg_send(chat, f"No trade open for entry right now. For £{bal:,.0f} at 1% risk you'd risk £{bal * .01:,.0f}. Send /lot {bal:,.0f} again when the next call comes in and I'll give you the exact size.", reply_to=mid); continue
                    sig = dict(row)
                    try: sig["risk_pct"] = json.loads(sig.get("raw") or "{}").get("risk_pct") or 1
                    except Exception: sig["risk_pct"] = 1
                    lots, rp = _lots(bal, sig, S.gbpusd())
                    if not lots:
                        await S.tg_send(chat, f"For £{bal:,.0f}, even the smallest size (0.01 lots) would risk more than {rp:g}% on this stop. I'd sit this one out.", reply_to=mid); continue
                    await S.tg_send(chat, f"For £{bal:,.0f} on the {sig['side'].lower()} at {sig['entry']}: <b>{lots} lots</b> ({rp:g}% risk, about £{bal * rp / 100:,.0f} if it stops out).", reply_to=mid)
                elif cmd == "/stats":
                    pa = paper_account(S, S.gbpusd()); rec = track_record(S)
                    if not rec["closed"]:
                        await S.tg_send(chat, f"No closed calls yet. {rec['open']} open right now. The £10,000 paper account is still at £{pa['balance']:,.0f}.", reply_to=mid)
                    else:
                        await S.tg_send(chat, f"So far: {rec['closed']} closed calls, {rec['win_rate'] * 100:.0f}% winners, {rec['total_R']:+.1f}R.\n"
                                        f"The £10,000 paper account is at £{pa['balance']:,.0f} ({pa['pct']:+.1f}%), {pa['week']:+,.0f} this week.", reply_to=mid)
                elif cmd in ("/kill", "/halt", "/stopbot", "/resume", "/gostatus", "/status") and S.TG_CHAT and str(chat) == str(S.TG_CHAT):
                    import go_live
                    reply = go_live.telegram_cmd(S, cmd)
                    await go_live.flush(S)
                    if reply:
                        await S.tg_send(chat, reply)
                elif cmd == "/start" and m.get("chat", {}).get("type") == "private" and getattr(S, "SCANNER", None) and \
                        await S.SCANNER.link_chat((txt.split() + [""])[1], chat, (m.get("from") or {}).get("id")):
                    pass                                     # linked: the scanner has just said so in this chat
                elif cmd == "/start" and m.get("chat", {}).get("type") == "private" and S.TG_CHAT and str(chat) == str(S.TG_CHAT):
                    if getattr(S, "SCANNER", None): S.SCANNER.tg_next = 0
                    await S.tg_send(chat, "You're connected. Alerts and the 9pm summary will arrive here.")
                elif cmd in ("/start", "/help") and m.get("chat", {}).get("type") == "private":
                    await S.tg_send(chat, f"Hi 👋 Your chat ID is <code>{chat}</code>. Add it in Railway as TELEGRAM_CHAT_ID and I'll message you here if anything on the bot stops working, plus the full details of every call.")
                elif cmd in ("/start", "/help"):
                    await S.tg_send(chat, "Send /lot and your account size in £ (like /lot 5000) for your lot size on the current trade, or /stats to see how we're doing.", reply_to=mid)
        except httpx.TimeoutException:
            S.mark("notifier", "failed", "telegram updates error: polling timeout", feed=False)
            await asyncio.sleep(5)
        except Exception as e:
            S.mark("notifier", "failed", f"telegram updates error: {type(e).__name__}", feed=False)
            await asyncio.sleep(10)

# ── THE COUNCIL: votes, Head Trader, Regime Detector, trade reviews ──
WAITING = {}

def copy_same_side(st, side, t):
    proven = {b["channel"] for b in (st.get("copy_board") or []) if b.get("proven")}
    for x in (st.get("copy_calls") or {}).values():
        if x["ch"] in proven and x["side"] == side and abs(x["time"] - t) < 1800: return x["ch"]
    return None

from collections import deque as _dq
COUNCILS = _dq(maxlen=10)   # the last council meetings, for the desk's council table

def record_desk_case(S, sig, strat, score, parts, decision, votes):
    """Capture actual evaluated candidates, including rejects, outside trade/P&L ledger."""
    from strong_policy import confirmed_at
    t = confirmed_at(sig)
    case_id = json.dumps([strat,t,sig["side"]],separators=(",",":"))
    from desk_forward import VERSION
    evidence = {"forward_version":VERSION,"strategy":strat,"confirmed_at":t,"reviewed_at":sig.get("research_reviewed_at",time.time()),
                "score":score,"score_parts":parts,"votes":votes,"decision":decision["verdict"],
                "support":decision["support"],"signal":sig,
                "scope":"council-reviewed candidate; not a published trade"}
    with S.db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS desk_cases(
            case_id TEXT PRIMARY KEY, confirmed_at INTEGER NOT NULL, evidence TEXT NOT NULL,
            selection TEXT NOT NULL DEFAULT 'not selected')""")
        con.execute("CREATE INDEX IF NOT EXISTS desk_cases_time ON desk_cases(confirmed_at)")
        con.execute("INSERT OR IGNORE INTO desk_cases(case_id,confirmed_at,evidence) VALUES(?,?,?)",
                    (case_id,t,json.dumps(evidence,allow_nan=False)))
        con.execute("DELETE FROM desk_cases WHERE confirmed_at < ?",(int(time.time())-180*86400,))
    return case_id

def choose_desk_case(cases):
    """Rank genuinely approved candidates; never prefer a strategy by name/order.
    This deterministic ranking is provisional, not a calibrated return prediction.
    """
    if not cases or len({x["sig"]["side"] for x in cases})!=1:
        return None
    return max(cases,key=lambda x:(-len(x["sig"]["execution_review"]["flags"]),
                                  x["score"], x["sig"]["council"]["support"],
                                  x["sig"]["time"]))

async def council_round(S, sig, strat, c, daily_above, st, announce=True, assess_only=False, research_snapshot=None):
    import council as CO
    from strong_policy import timing_block, strong_review
    from desk_accountability import usable_intel, calendar_block
    reviewed_at=research_snapshot["at"] if research_snapshot is not None else time.time()
    if research_snapshot is not None: sig["research_reviewed_at"]=reviewed_at
    current=usable_intel(INTEL,EVIDENCE_STAMPS,reviewed_at)
    reg=current.get("regime") or {}
    minutes=research_snapshot["minutes"] if research_snapshot is not None else LAST.get("c1") or []
    quote=research_snapshot["quote"] if research_snapshot is not None else S.shared_quote()
    if research_snapshot is not None:
        rb=research_snapshot["risk"]
    else:
        rb = hedge(S, sig, st) or calendar_block(NEWS,reviewed_at)
        if not rb:
            rb = timing_block(sig, minutes, time.time(), quote, S.ZONE_PCT)
    sc, parts = quant_score(sig, c, daily_above,current,NEWS if not calendar_block(NEWS,reviewed_at) else {})
    S.record_transfer("analyst", "head", f"Candidate quant score {sc}/10 from point-in-time evidence", "candidate_score")
    row = next((r for r in ((st.get("leaderboard") or {}).get("rows") or []) if r["strategy"] == strat), None)
    votes = CO.collect(sig, {"intel": current, "news": NEWS if not calendar_block(NEWS,reviewed_at) else {}, "row": row, "vault_ok": vault_ok(strat), "copy_same": None,
                             "risk_block": rb, "score": sc, "parts": parts, "reg": reg})
    for v in votes:   # every agent says its piece on the floor
        if announce or v["veto"]:
            S.mark(v["agent"], "failed" if v["veto"] else "ok", f"{sig['side']} @ {sig['entry']}: {'VETO · ' if v['veto'] else ''}{v['dir']} {v['conf']}% · {v['reason']}"[:160],feed=False, chat=True, recipient="head")
    if getattr(S, "SIGNAL_MODE", None) == "paper":
        # Additive only: a fully aligned setup gets one more supporting vote and +2 on the score.
        import confluence
        cv = confluence.vote(sig, c, LAST.get("c5_long"))
        if cv:
            votes.append(cv); sc = min(10, sc + 2); parts["Confirmation"] = 2
            S.mark("analyst", "ok", f"{sig['side']} @ {sig['entry']}: extra confirmation · {cv['reason']}"[:160], feed=False, chat=True, recipient="head")
    # Intermarket read (silver, platinum, dollar, euro, yen). Always recorded on the signal so the live results can be graded.
    # Study on 1,761 past trades: agreement did NOT improve results, so by default it never changes the vote or the score.
    # INTERMARKET_MODE=confirm turns on the same additive-only rule as confluence (one extra vote, +1 score, paper mode only).
    try:
        import intermarket as IM
        ima = IM.assess(sig["side"], c)
        if ima:
            sig["intermarket"] = {k: ima[k] for k in ("grade", "support", "oppose", "total", "status", "lines", "divergence", "at")}
            sig["intermarket"]["basis"] = {k: (r or {}).get("basis") for k, r in (ima.get("reads") or {}).items()}
            if getattr(S, "SIGNAL_MODE", None) == "paper" and os.environ.get("INTERMARKET_MODE", "record") == "confirm" and ima["grade"] == "CONFIRMED":
                iv = IM.vote(sig, c)
                if iv:
                    votes.append(iv); sc = min(10, sc + 1); parts["Intermarket"] = 1
                    S.mark("macro", "ok", f"{sig['side']} @ {sig['entry']}: intermarket confirmed · {iv['reason']}"[:160], feed=False, chat=True, recipient="head")
    except Exception:
        pass
    # Dappa's eight context checks, recorded on every signal so live results can be graded.
    # DAPPA_MODE=confirm adds one extra vote (paper mode only, additive like confluence). Default is record only.
    try:
        import dappa as _DP
        dpa = _DP.assess(sig, c, LAST.get("c5_long"))
        if dpa:
            sig["dappa"] = dpa["record"]
            if getattr(S, "SIGNAL_MODE", None) == "paper" and os.environ.get("DAPPA_MODE", "record") == "confirm" and dpa["vote"]:
                votes.append(dpa["vote"]); sc = min(10, sc + 1); parts["Dappa"] = 1
                S.mark("dappa", "ok", f"{sig['side']} @ {sig['entry']}: {dpa['vote']['reason']}"[:160], feed=False, chat=True, recipient="head")
    except Exception:
        pass
    d = CO.decide(sig, votes, reg, st.get("agent_accuracy") or {})
    review = strong_review(sig, votes, d, sc, st["min_score"])
    sig["strong_review"] = review
    # Point-in-time advisory expiry evidence, persisted with the existing desk case.
    from strong_policy import timing_study
    sig["timing_study"] = timing_study(sig, minutes, reviewed_at, quote, S.ZONE_PCT)

    sig["evidence_sources"]={k:dict(EVIDENCE_STAMPS[k]) for k in current}
    INTEL["strong_review"] = review
    if not review["approved"]:
        d = {**d, "verdict":"SKIP","risk_pct":0,"headline":"NO TRADE · "+"; ".join(review["reasons"])}
    # Original TradingView indicator is an additional read-only specialist input.
    # Keep it visible for audit; it does not change the approved vote weights.
    from sdp_bridge import assessment as sdp_assessment
    snapshots=S.sdp_snapshots()
    sig["sdp_v4_review"] = sdp_assessment(snapshots, sig["side"], sig["tf"])
    # Execution specialist: original geometry is preserved; alternative levels are
    # recorded as research evidence, not silently substituted into a tested setup.
    from execution_plan import review as execution_review
    from trade_quality import MAX_PIPS as PAPER_CAP
    execution_cap=PAPER_CAP if getattr(S,"SIGNAL_MODE",None)=="paper" else S.MAX_SL_PIPS*(2.5 if str(sig["tf"])=="60" else 1)
    plan=execution_review(sig,minutes,quote,snapshots.get(str(sig["tf"])),execution_cap,S.PIP)
    sig["execution_review"]=plan
    INTEL["execution_review"]=plan
    if plan.get("state")!="reviewed":
        review["approved"]=False
        review["reasons"].append("execution evidence missing or invalid")
        d={**d,"verdict":"SKIP","risk_pct":0,"headline":"NO TRADE · execution evidence missing or invalid"}
    if plan.get("state")=="reviewed":
        note="Execution review · "+("; ".join(plan["flags"]) or "no immediate structural concern identified")
        S.mark("risk","ok" if not plan["flags"] else "running",note,feed=False,chat=True,recipient="head")
    # Challenger evaluates the real candidate before its outcome; never changes the baseline verdict.
    try:
        from head_challenge import challenge
        sig["head_challenge"]=challenge(sig,plan,d,votes,sc,st,reg,reviewed_at,quote,minutes,S.ZONE_PCT,row)
        INTEL["head_challenge"]=sig["head_challenge"]
        S.record_transfer("risk","head","Advisory quality challenge: "+sig["head_challenge"]["verdict"]+" · "+", ".join(sig["head_challenge"]["failed"]),"quality_challenge")
    except Exception as e:
        sig["head_challenge"]={"state":"unavailable","reason":type(e).__name__}
    try:
        from decision_audit import compare
        sig["decision_audit"]=compare(sig,votes,reg,st.get("agent_accuracy") or {},CO.TH,sc,st["min_score"],plan,d["verdict"])
    except Exception as e:
        sig["decision_audit"]={"state":"unavailable","reason":type(e).__name__}
    try:
        from threshold_study import compare as threshold_compare
        sig["threshold_study"]=threshold_compare(sig,votes,reg,st.get("agent_accuracy") or {},sc,plan,st["min_score"])
    except Exception as e:
        sig["threshold_study"]={"state":"unavailable","reason":type(e).__name__}
    COUNCILS.appendleft({"t": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "side": sig["side"], "entry": sig["entry"],
                         "strat": strat, "tf": str(sig.get("tf") or ""), "regime": reg.get("regime"),
                         "votes": [{k: v.get(k) for k in ("agent", "dir", "conf", "reason", "veto")} for v in votes],
                         "verdict": d["verdict"], "support": d["support"], "risk_pct": d["risk_pct"], "headline": d["headline"], "sdp_v4_review": sig["sdp_v4_review"], "strong_review": review, "execution_review": plan, "head_challenge":sig["head_challenge"]})
    S.record_city_event("council_finished",sig,review_id=sig.get("city_review_id"),
                        verdict=d["verdict"],score=sc,support=d["support"],
                        reasons=list(review.get("reasons") or []),votes=[{k:v.get(k) for k in ("agent","dir","conf","reason","veto")} for v in votes],
                        state="council assessment only; final publication gate separate",advisory=research_snapshot is not None)
    S.mark("head", "ok" if d["verdict"] == "TAKE" else "running" if d["verdict"] == "WAIT" else "failed",
           f"{sig['side']} @ {sig['entry']} · {d['headline']}")
    if d["verdict"] != "TAKE":
        record_desk_case(S,sig,strat,sc,parts,d,votes)
        return None if assess_only else d["verdict"]
    sig["risk_pct"] = d["risk_pct"]
    sig["council"] = {"votes": votes, "support": d["support"], "verdict": d["verdict"], "risk_pct": d["risk_pct"], "regime": reg.get("regime"),
                      "for": [f"{v['agent']}: {v['reason']}" for v in d["for"]], "against": [f"{v['agent']}: {v['reason']}" for v in d["against"]]}
    sig["why"] = build_why(strat, sig, parts, st)
    case_id=record_desk_case(S,sig,strat,sc,parts,d,votes)
    if assess_only:
        return {"sig":sig,"score":sc,"parts":parts,"case_id":case_id}
    published=await S.process(sig, json.dumps(sig), quant=(sc, parts))
    return "TAKE" if published else "SKIP"

def review_trades(S):
    """After a call closes, grade every agent's vote fairly (backed the winners AND opposed the losers),
    overall and per market regime. The Head Trader uses these records as weights."""
    st = get_settings(S); done = set(st.get("reviewed") or []); raw = dict(st.get("agent_votes_raw") or {}); new = []
    with S.db() as con:
        rows = con.execute("SELECT id, side, status, raw FROM signals WHERE status IN ('TP2','BE','SL')").fetchall()
    for sid, side, status, rj in rows:
        if sid in done: continue
        done.add(sid)
        try: cj = json.loads(rj or "{}").get("council") or {}
        except Exception: cj = {}
        votes = cj.get("votes") or []; reg = (cj.get("regime") or {}).get("regime") if isinstance(cj.get("regime"), dict) else cj.get("regime")
        win = R_OF[status] > 0
        for v in votes:
            if v.get("dir") == "NEUTRAL" or v.get("veto") or not v.get("conf"): continue
            for key in ([v["agent"]] + ([f'{v["agent"]}@{reg}'] if reg else [])):
                a = raw.setdefault(key, [0, 0, 0, 0]); with_ = v["dir"] == side
                if win: a[0] += 1; a[1] += with_
                else: a[2] += 1; a[3] += not with_
        if votes: new.append(sid)
    if new:
        acc = {}
        for k, (w, wr, l, lr) in raw.items():
            if w >= 3 and l >= 3:
                n = w + l; acc[k] = {"n": n, "right": round((wr / w + lr / l) / 2 * n)}
        set_setting(S, "agent_votes_raw", raw); set_setting(S, "research_agent_accuracy", acc)
        S.mark("archive", "ok", f"reviewed {len(new)} closed call(s): every agent's vote graded")
    set_setting(S, "reviewed", sorted(done)[-2000:])

# ── WHY: plain-English reasons for every call ──────────────
NICE = {"Trend": "1h trend", "Daily trend": "daily trend", "Session": "session", "Stop size": "stop size", "Volatility": "volatility",
        "News": "News Watch", "Macro": "dollar & yields", "Levels": "key level", "Positioning": "fund positioning", "ETF flows": "ETF flows"}

def build_why(name, sig, parts, st):
    import strategies as SG
    buy = sig["side"] == "BUY"; out = {"strategy": name, "how": SG.describe(name), "for": [], "against": []}
    row = next((r for r in ((st.get("leaderboard") or {}).get("rows") or []) if r["strategy"] == name), None)
    if row:
        out["stats"] = (f"Backtest, last 60 days: {row['trades']} trades, {row['win_rate'] * 100:.0f}% winners, {row['total_R']:+.1f}R"
                        + (f" · {row['entry_label']}" if row.get("entry", "market") != "market" else "")
                        + (" · ✅ also profitable over the last year" if vault_ok(name) else ""))
    mc = INTEL.get("macro") or {}; at = INTEL.get("atlas") or {}; ef = INTEL.get("etf") or {}; tdd = INTEL.get("tide") or {}
    good = lambda b: (b == "BULLISH") == buy
    if parts.get("Trend") == 2: out["for"].append(f"1h trend is {'up' if buy else 'down'}, with the trade")
    if parts.get("Daily trend") == 2: out["for"].append("daily trend agrees (200-day average)")
    if parts.get("Macro"):
        (out["for"] if parts["Macro"] > 0 else out["against"]).append(f"dollar/yields: {mc.get('why', '')}")
    if parts.get("Levels"):
        import intel
        _, w = intel.atlas_score(sig, at)
        if w: (out["for"] if parts["Levels"] > 0 else out["against"]).append(w)
    if parts.get("News"):
        (out["for"] if parts["News"] > 0 else out["against"]).append(f"news flow {NEWS.get('bias', '').lower()} for gold")
    if parts.get("ETF flows"):
        (out["for"] if parts["ETF flows"] > 0 else out["against"]).append(f"gold ETFs are {'being bought' if ef.get('bias') == 'BULLISH' else 'being sold'}")
    if parts.get("Positioning"): out["against"].append(f"funds are {tdd.get('crowd', '').lower()}")
    if parts.get("Session") == 2: out["for"].append("best session for this setup")
    import smc as SM
    stc = INTEL.get("structure") or {}; lq = INTEL.get("liquidity") or {}
    if parts.get("Structure"):
        (out["for"] if parts["Structure"] > 0 else out["against"]).append(
            f"H4 & H1 structure {'agree' if parts['Structure'] > 0 else 'disagree'} ({stc.get('why', '')[:60]})")
    if parts.get("Liquidity"):
        (out["for"] if parts["Liquidity"] > 0 else out["against"]).append(lq.get("why", "")[:90])
    if parts.get("SMC zone"):
        _, w = SM.smc_score(sig, INTEL.get("smc"))
        if w: (out["for"] if parts["SMC zone"] > 0 else out["against"]).append(w)
    if row and (row.get("mc_evidence") or {}).get("version")==SM.MC_VERSION and row.get("mc_dd95_R") is not None:
        out["mc"] = f"Historical outcome shuffle (not a forecast): 95th percentile of simulated peak drawdown {row['mc_dd95_R']}R, loss streak {row['mc_streak95']}."
    if parts.get("Stop size") == 2: out["for"].append("stop size in the sweet spot (30-70 pips)")
    if at.get("support") and buy: out["level"] = f"support {at['support']['name']} {at['support']['price']}"
    if at.get("resistance") and not buy: out["level"] = f"resistance {at['resistance']['name']} {at['resistance']['price']}"
    return out

# ── the crew loop ───────────────────────────────────────────
SCAN_TIMING = {"mode":"confirmed candles; free feed event wake", "interval_s":15, "rest_interval_s":110, "last":None}

def scan_candidates(c, c1, bys, dropped, entry_mode, seen, scan_now, diagnostics=None):
    import strategies as SG
    from strong_policy import confirmed_at, MAX_SIGNAL_AGE
    fresh=[]
    for n in sorted({m for lst in bys.values() for m in lst if m in SG.LINEUP}):
        counts={"raw":0,"duplicate":0,"expired":0,"future":0,"session_excluded":0,"eligible":0,"expiry_180_candidates":0,"expiry_300_candidates":0,"recent_expired":[] }
        if diagnostics is not None: diagnostics[n]=counts
        if n in dropped or entry_mode.get(n,"market")!="market":
            counts["excluded"]="benched" if n in dropped else "entry_mode"
            continue
        tf=str(SG.LINEUP[n][2])
        # Only the approved currently armed overlap detector gets a trace;
        # no second detector run and no trace can enter publication logic.
        trace=None
        if diagnostics is not None and n=="S/D zone rejection 5m (1h zones)" and SG.session_of(scan_now)=="OVERLAP" and n in (bys.get("OVERLAP") or []):
            trace={}
        outputs=SG.signals(n,c,"market",c1) if trace is None else SG.signals(n,c,"market",c1,diagnostic=trace)
        if trace is not None:
            try:
                from scanner import detector_coverage as dc
                coverage=dc.overlap_input(c,scan_now,trace)
                if coverage is not None:counts["overlap_input"]=coverage
            except Exception as exc:
                print("OVERLAP_INPUT_COVERAGE_ERROR",type(exc).__name__,flush=True)
        for x in outputs:
            counts["raw"]+=1
            sig0={**x,"strat":n,"tf":tf}
            age=scan_now-confirmed_at(sig0)
            if (n,x["time"]) in seen: counts["duplicate"]+=1
            elif age<0: counts["future"]+=1
            elif age>MAX_SIGNAL_AGE:
                counts["expired"]+=1
                if age<=300 and n in (bys.get(SG.session_of(x["time"])) or []):
                    counts["expiry_300_candidates"]+=1
                    if age<=180: counts["expiry_180_candidates"]+=1
                    if len(counts["recent_expired"])<10:
                        counts["recent_expired"].append({"side":x["side"],"tf":tf,"confirmed_at":confirmed_at(sig0),"age_s":round(age,2),"entry":x.get("entry"),"sl":x.get("sl"),"tp1":x.get("tp1"),"tp2":x.get("tp2")})
            elif n not in (bys.get(SG.session_of(x["time"])) or []): counts["session_excluded"]+=1
            else:
                counts["eligible"]+=1
                fresh.append(sig0)
    return sorted(fresh,key=lambda x:(-confirmed_at(x),x["strat"]))

STREAM_SCAN={"mode":"shadow only","scans":0,"last":None,"confirmed_rest_matches":0,"rest_mismatches":0,"rest_only_candidates":0,"comparable_rest_candidates":0}
STREAM_MINUTES={}
STREAM_CANDIDATES={}
def candidate_key(x):
    return (x["strat"],int(x["time"]),x["side"])

def publication_receipt(value):
    """The existing direct API returns an int ledger ID, True for pending,
    False for a hold/error. bool is an int subclass: never bind True as ID 1."""
    if type(value) is int and value>0:return {"state":"published","signal_id":value}
    if value is True:return {"state":"pending","signal_id":None}
    return {"state":"held_or_error","signal_id":None}

def attach_advisory_to_signal(con,candidate,receipt,evidence):
    """Read/write only the exact published case, not an unrelated ledger row.
    Advisory evidence cannot create, approve or change a trade's execution."""
    import strategy_direct as SD
    if receipt.get("state")!="published" or type(receipt.get("signal_id")) is not int or receipt["signal_id"]<=0 or not evidence:return False
    sid=receipt["signal_id"];key=SD.case_key(candidate)
    case=con.execute("SELECT signal_id FROM strategy_direct_cases WHERE case_id=?",(key,)).fetchone()
    if not case or case[0]!=sid:return False
    old=con.execute("SELECT raw FROM signals WHERE id=?",(sid,)).fetchone()
    if not old:return False
    try:
        raw=json.loads(old[0])
        if not isinstance(raw.get("strategy_direct"),dict) or SD.case_key(raw)!=key:return False
        raw["council"]={**(evidence.get("signal",{}).get("council") or {}),"votes":evidence.get("votes",[]),"verdict":evidence.get("decision"),"support":evidence.get("support")}
        raw["research_score"]=evidence.get("score")
        raw["strategy_direct"]["optional"]=evidence.get("score_parts",{})
        return con.execute("UPDATE signals SET raw=? WHERE id=? AND raw=?",(json.dumps(raw),sid,old[0])).rowcount==1
    except (KeyError,TypeError,ValueError,AttributeError):return False


async def stream_scan_loop(S):
    """Run strategy detection once per newly observed minute without additional REST calls.
    No Telegram, trade ledger, council approval or live policy changes originate here.
    """
    from strong_policy import complete_fives, confirmed_at
    last_minute=None
    while True:
        await asyncio.sleep(1)
        if not market_status()[0] or not S.STREAM.snapshot()["fresh"]:
            continue
        try:
            base=LAST.get("c1") or []
            if LAST.get("source")!="spot" or not base or time.time()-LAST.get("at",0)>180:
                continue
            end=base[-1]["time"]
            extra=sorted((x for x in S.STREAM.shadow_minutes if x["time"]>end),key=lambda x:x["time"])
            if not extra or extra[-1]["time"]==last_minute:
                continue
            last_minute=extra[-1]["time"]
            if not all(x["complete"] for x in extra) or [x["time"] for x in extra]!=list(range(end+60,last_minute+60,60)):
                STREAM_SCAN["last"]={"at":time.time(),"state":"incomplete stream coverage; no shadow candidate","minute":last_minute}
                continue
            c1=(base+[{k:x[k] for k in ("time","open","high","low","close")} for x in extra])[-5000:]
            c=complete_fives(c1)
            if not c:
                continue
            st=get_settings(S)
            started=time.monotonic()
            fresh=await asyncio.to_thread(scan_candidates,c,c1,st.get("by_session") or {},st.get("dropped") or {},st.get("entry_mode") or {},set(),time.time())
            observed=time.time()
            fresh=[x for x in fresh if confirmed_at(x)>end+60]
            # Only compare REST detections with minutes actually evaluated in shadow mode.
            for minute in extra:
                STREAM_MINUTES[minute["time"]+60]=observed
            for t in list(STREAM_MINUTES):
                if observed-t>900: STREAM_MINUTES.pop(t,None)
            for x in fresh:
                k=candidate_key(x)
                if k not in STREAM_CANDIDATES:
                    STREAM_CANDIDATES[k]={"first_seen":observed,"signal":{k:x[k] for k in ("entry","sl","tp1","tp2")},"confirmed_at":confirmed_at(x)}
            for k,v in list(STREAM_CANDIDATES.items()):
                if observed-v["first_seen"]>900:
                    STREAM_CANDIDATES.pop(k,None)
            STREAM_SCAN["scans"]+=1
            STREAM_SCAN["last"]={"at":observed,"state":"shadow scan complete","minute":last_minute,
                "close_delay_s":round(observed-last_minute-60,3),"compute_ms":round((time.monotonic()-started)*1000,1),
                "candidates":len(fresh),"setups":[{"strategy":x["strat"],"side":x["side"],"tf":x["tf"],"confirmation_age_s":round(observed-confirmed_at(x),2)} for x in fresh[:8]]}
        except Exception as e:
            STREAM_SCAN["last"]={"at":time.time(),"state":"shadow scan error","detail":str(e)[:120]}

async def run(S):
    seen = set()   # (strategy, signal time) already handled
    precision_waits={}  # bounded to original confirmation window; never deferred old calls
    daily_above, daily_at, daily_task = None, 0, None
    import strategy_direct as SD
    S.mark("listener", "running", "STRATEGY DIRECT · PAPER · confirmed strategy rules + mandatory structure + independent safety" if SD.enabled(S.SIGNAL_MODE) else "STRONG ONLY · wait for confirmed price action")
    while True:
        is_open, why = market_status()
        if not is_open:   # nothing to trade: stand down, check again in 5 minutes
            for k in ("listener", "analyst", "risk", "head"):
                S.mark(k, "idle", why, feed=False)
            await market_aware_sleep(15); continue
        cycle_start=time.monotonic()
        SCAN_TIMING["started_at"]=time.time()
        try:
            st = get_settings(S)
            fetch_start=time.monotonic()
            c = await live_candles(S)
            fetch_ms=round((time.monotonic()-fetch_start)*1000,1)
            if LAST.get("source") != "spot":
                WAITING.clear()
                S.mark("listener","failed","Spot candles unavailable · no new calls")
                S.mark("head","idle","NO TRADE · waiting for authoritative spot candles",feed=False)
                await S.check_trades(c)
                await asyncio.sleep(3)   # quick recovery; REST is independently rate limited
                continue
            if daily_task is not None and daily_task.done():
                try:
                    dd=daily_task.result()
                    daily_above=bool(dd.Close.iloc[-1]>dd.Close.rolling(200).mean().iloc[-1])
                except Exception:
                    daily_above=None
                daily_task=None
            if time.time()-daily_at>3600 and daily_task is None:
                daily_at=time.time()
                daily_task=asyncio.create_task(asyncio.to_thread(_yf,"2y","1d"))
            # LEDGER: follow open calls, then calibrate
            dropped = ledger_drop(S)
            S.mark("archive", "ok", ledger_calibrate(S, st) + (f" · benched: {len(dropped)}" if dropped else ""), feed=False)
            S.record_transfer("archive", "listener", f"Live scanner received ledger exclusion list: {len(dropped)} benched strategies", "ledger_filter")
            # SNIPER trades only ALPHA's current winner
            import strategies as SG
            last_price = c[-1]["close"]
            import council as CO
            INTEL["regime"] = {**CO.regime(c), "gvz": (INTEL.get("gold_vol") or {}).get("state")}
            stamp_evidence("regime","spot",bar_close=c[-1]["time"]+300)
            from precision_engine import regime as precision_regime
            cutoff=LAST["c1"][-1]["time"]+60
            prior=INTEL.get("precision_regime") or {}
            if prior.get("checkpoint")!=cutoff//300*300:
                INTEL["precision_regime"]={**precision_regime(LAST["c1"],cutoff),"checkpoint":cutoff//300*300}
            S.record_transfer("listener", "regime", f"Spot candle snapshot consumed: {len(c)} five-minute bars", "market_data")
            S.mark("regime", "ok", f"{INTEL['regime']['regime']} · {INTEL['regime']['why']}", feed=False)
            try:   # DAPPA: read-only look at Dappa's eight context checks (no trades, no votes)
                import dappa as _DP
                _r = _DP.read(c, 15, LAST.get("c5_long"))
                if _r:
                    INTEL["dappa"] = {**_r, "buy_n": sum(_r["buy"]), "sell_n": sum(_r["sell"]),
                                      "lean": "BUY" if sum(_r["buy"]) >= 7 else "SELL" if sum(_r["sell"]) >= 7 else "MIXED"}
                    S.mark("dappa", "ok", f"Dappzway read: {INTEL['dappa']['lean']} · buy {INTEL['dappa']['buy_n']}/8 · sell {INTEL['dappa']['sell_n']}/8 · ADX {_r['adx']:.0f}", feed=False)
            except Exception as e: S.mark("dappa", "failed", f"read error: {str(e)[:80]}", feed=False)
            try: review_trades(S)
            except Exception as e: S.mark("archive", "failed", f"review error: {str(e)[:80]}")
            bys = st.get("by_session") or {}
            now_ses = SG.session_of(time.time())
            from paper_lineup import effective_armed
            effective_config = effective_armed({**st,"dropped":dropped},SG.LINEUP)
            active = effective_config.get(now_ses,[])
            from scanner.config_epoch import stamp as config_epoch_stamp
            config_epoch = config_epoch_stamp(S,st,SG,effective_config)
            from strong_policy import confirmed_at, MAX_SIGNAL_AGE, timing_block
            WAITING.clear()  # no deferred or stale approval queue
            scan_now = time.time()
            scan_provider=LAST.get("provider")
            seen = {(n,t) for n,t in seen if scan_now-t<3600}
            compute_start=time.monotonic()
            detection_diagnostics={}
            fresh=await asyncio.to_thread(scan_candidates,c,LAST.get("c1"),bys,dropped,st.get("entry_mode") or {},set(seen),scan_now,detection_diagnostics)
            print("HAZWAY_STRATEGY_DETECTION", {"session":now_ses,"strategies":detection_diagnostics}, flush=True)
            strategy_ms=round((time.monotonic()-compute_start)*1000,1)
            # Compare only shadow candidates still inside the live detector's evaluation window.
            by_key={candidate_key(x):x for x in fresh}
            for x in fresh:
                if confirmed_at(x) in STREAM_MINUTES and STREAM_MINUTES[confirmed_at(x)]<=scan_now:
                    STREAM_SCAN["comparable_rest_candidates"]+=1
                    if candidate_key(x) not in STREAM_CANDIDATES:
                        STREAM_SCAN["rest_only_candidates"]+=1
            for key, prior in list(STREAM_CANDIDATES.items()):
                if prior["confirmed_at"]>LAST["c1"][-1]["time"]+60 or time.time()-prior["confirmed_at"]>MAX_SIGNAL_AGE or (key[0],key[1]) in seen:
                    continue
                match=by_key.get(key)
                same=bool(match and all(abs(float(match[k])-float(v))<=.01 for k,v in prior["signal"].items()))
                STREAM_SCAN["confirmed_rest_matches" if same else "rest_mismatches"]+=1
                STREAM_SCAN["last_comparison"]={"strategy":key[0],"side":key[2],"match":same,
                    "shadow_lead_s":round(time.time()-prior["first_seen"],2)}
                STREAM_CANDIDATES.pop(key,None)
            SCAN_TIMING["last"]={"at":time.time(),"fetch_ms":fetch_ms,"strategy_ms":strategy_ms,
                "newest_confirmed_minute_age_s":round(time.time()-(LAST["c1"][-1]["time"]+60),2),
                "fresh_candidates":len(fresh),"candidate_ages_s":[round(time.time()-confirmed_at(x),2) for x in fresh]}
            if S.SIGNAL_MODE=="paper":
                from strong_policy import chase_limit
                for x in fresh: x["chase_limit"]=chase_limit(x)
                try:
                    import skipped
                    with S.db() as con: skipped.detected(con,fresh,observed_at=time.time(),provider=scan_provider)
                except Exception as exc:
                    print("HAZWAY_SKIPPED_ERROR",type(exc).__name__,flush=True)
            # Report-only configuration stamp from the same selected scan inputs.
            # Neither an absent stamp nor a changed one can affect publication.
            if config_epoch is not None and SD.enabled(S.SIGNAL_MODE):
                for x in fresh: x["_scan_config_epoch"] = config_epoch
            # Collect actual candidate timings; persist only after live decisions.
            audit={"session":now_ses,"config_epoch":config_epoch,"armed":active,"paper_lineup":st.get("paper_lineup"),"scan":dict(SCAN_TIMING["last"]),
                   "detected":[{k:x.get(k) for k in ("strat","tf","time","side","entry","sl","tp1","tp2")} for x in fresh],
                   "rejected":[],"conflict":False}
            audit["shadow_detector"]=dict(STREAM_SCAN)
            audit["quote_at_detection"]={k:v for k,v in S.shared_quote().items() if k in ("status","timestamp","age_s","price")}
            # Do not choose a side just because it appeared first.
            viable=[]
            from precision_engine import retest
            precision_waits={k:v for k,v in precision_waits.items() if scan_now<=v}
            for x in fresh:
                reason=timing_block(x,LAST.get("c1") or [],time.time(),S.shared_quote(),S.ZONE_PCT)
                # Reassess only transient feed failures while the original candidate is still fresh.
                # No retry of council vetoes, expiry, invalidation or chased entries.
                transient=reason in ("live spot quote unavailable","live spot quote stale or predates confirmation","confirmed spot history unavailable","post-confirmation candle data incomplete")
                key=(x["strat"],x["time"])
                if SD.enabled(S.SIGNAL_MODE) and (reason=="price outside original entry zone" or key in precision_waits):
                    stage=retest(x,LAST.get("c1") or [],time.time(),S.shared_quote(),S.ZONE_PCT,key in precision_waits)
                    if stage["state"]=="watch":
                        precision_waits[key]=stage["expires_at"]
                        reason=stage["reason"]; transient=True
                    elif stage["state"]=="retest confirmed":
                        x["precision_entry"]=stage; reason=None; transient=False
                        precision_waits.pop(key,None)
                    elif not transient:
                        precision_waits.pop(key,None)
                        reason=stage["reason"]
                if not transient: seen.add(key)
                if not reason: viable.append(x)
                else:
                    audit["rejected"].append({"strategy":x["strat"],"time":x["time"],"tf":x["tf"],"side":x["side"],"entry":x["entry"],"reason":reason})
                    if S.SIGNAL_MODE=="paper":
                        try:
                            import skipped
                            with S.db() as con: skipped.reason(con,x,reason)
                        except Exception: pass
                    S.mark("listener","ok","NO TRADE · "+reason,feed=False)
                    if SD.enabled(S.SIGNAL_MODE): SD.record(S,x,"rejected",reason)
            timing_eligible=len(viable)
            if len({x["side"] for x in viable})>1:
                audit["conflict"]=True
                S.mark("head","ok","NO TRADE · conflicting fresh BUY and SELL setups")
                if SD.enabled(S.SIGNAL_MODE):
                    for x in viable: SD.record(S,x,"rejected","conflicting fresh BUY and SELL setups")
                viable=[]
            fresh=viable
            audit["funnel"]={"version":"scan-funnel-v1","mode":"strategy_direct" if SD.enabled(S.SIGNAL_MODE) else "council",
                "armed":len(active),"detected":len(audit["detected"]),"timing_held":len(audit["rejected"]),
                "timing_eligible":timing_eligible,"conflict_held":timing_eligible if audit["conflict"] else 0}
            if SD.enabled(S.SIGNAL_MODE):
                # Freeze baseline risk/entry evidence before any new ledger entries.
                # All direct publication precedes council analysis.
                from desk_accountability import calendar_block
                direct_reviews=[]
                if len(fresh)>1:
                    try:
                        with S.db() as con:
                            fresh=SD.prioritize(con,fresh,time.time(),regime=(INTEL.get("precision_regime") or {}).get("state"))
                    except Exception as exc:
                        print("HAZWAY_STRATEGY_ORDER_ERROR",type(exc).__name__,flush=True)
                for candidate in fresh:
                    stamp=time.time()
                    minutes=list(LAST.get("c1") or [])
                    quote=dict(S.shared_quote())
                    sig={**candidate,"symbol":"XAUUSD","setup":f"SNIPER · {candidate['strat']}"}
                    rb=hedge(S,sig,st) or calendar_block(NEWS,stamp) or timing_block(sig,minutes,stamp,quote,S.ZONE_PCT)
                    direct_reviews.append((candidate,sig,{"at":stamp,"risk":rb,"minutes":minutes,"quote":quote}))
                published=[]
                for candidate,sig,snapshot in direct_reviews:
                    result=await S.publish_strategy_candidate(candidate,{**st,"dropped":dropped})
                    published.append((candidate,sig,snapshot,publication_receipt(result)))
                audit["funnel"].update(attempted=len(published),published=sum(x[3]["state"]=="published" for x in published),
                    pending=sum(x[3]["state"]=="pending" for x in published),held_or_error=sum(x[3]["state"]=="held_or_error" for x in published))
            if fresh:
                # Technical votes must use the same completed spot snapshot as the scanner.
                import smc as SM
                INTEL.update(structure=SM.structure(c),liquidity=SM.liquidity(c),smc=SM.smc(c))
                for key in ("structure","liquidity","smc"): stamp_evidence(key,"spot",bar_close=c[-1]["time"]+300)
            if fresh:
                rs_ = (st.get("recent_setups") or []) + [{"side": x["side"], "time": x["time"], "strat": x["strat"]} for x in fresh]
                set_setting(S, "recent_setups", rs_[-30:])
            S.mark("listener", "ok", f"gold {last_price:.2f} · {now_ses} session · calling: {', '.join(active) if active else 'nothing (no strategy qualified)'}", feed=False)
            probe = {"side": "BUY", "risk_pips": 50.0, "time": c[-1]["time"]}
            gate = hedge(S, {**probe}, st)
            S.record_transfer("listener", "risk", f"Market-state risk probe evaluated: {gate or 'clear'}", "risk_check")
            S.mark("risk", "ok", f"right now: {'holding, ' + gate if gate else 'clear to trade'}", feed=False)   # a hold is the job working, not a fault
            sb, buy_parts = quant_score(probe, c, daily_above); ss, sell_parts = quant_score({**probe, "side": "SELL"}, c, daily_above)
            S.record_transfer("listener", "analyst", f"Spot data consumed for diagnostic BUY {sb}/10 and SELL {ss}/10; not trade calls", "market_data")
            for name, component in (("macro","Macro"),("etf","ETF flows"),("news","News")):
                if component in buy_parts or component in sell_parts:
                    S.record_transfer(name, "analyst", f"{component} used in diagnostic market score; not a signal approval", "score_input")
            S.mark("analyst", "ok", market_score_note(S,st,sb,ss), feed=False)
            if SD.enabled(S.SIGNAL_MODE):
                # Council remains active as research. It cannot modify the publication verdict.
                approved=[]
                for candidate,sig,snapshot,receipt in published:
                    sig["city_review_id"]=S.record_city_event("council_started",sig,state="Strategy Direct advisory review",advisory=True)
                    try:
                        case=await council_round(S,sig,candidate["strat"],c,daily_above,st,assess_only=True,research_snapshot=snapshot)
                        if case is not None: approved.append(case)
                        with S.db() as con:
                            row=con.execute("SELECT evidence FROM desk_cases WHERE case_id=?",(SD.case_key(candidate),)).fetchone()
                            evidence=json.loads(row[0]) if row else {}
                            attach_advisory_to_signal(con,candidate,receipt,evidence)
                        SD.record(S,candidate,None,council=evidence.get("decision","unavailable"),score=evidence.get("score"),
                                  optional=evidence.get("score_parts",{}),council_reasons=(evidence.get("signal",{}).get("strong_review") or {}).get("reasons",[]))
                    except Exception as exc:
                        SD.record(S,candidate,None,council="error",council_error=type(exc).__name__)
                        S.record_city_event("council_error",sig,review_id=sig.get("city_review_id"),reason=type(exc).__name__)
                selected=choose_desk_case(approved)
                for candidate,sig,snapshot,receipt in published:
                    SD.record(S,candidate,None,baseline_selected=bool(selected and selected["case_id"]==SD.case_key(candidate)))
                if published:
                    S.mark("head","ok",f"STRATEGY DIRECT · {audit['funnel']['published']} published / {audit['funnel']['pending']} waiting for pullback / {audit['funnel']['held_or_error']} held or unavailable; council advisory",feed=False)
                elif not audit["conflict"]:
                    S.mark("head","idle",f"NO TRADE · {len(audit['detected'])} detected, {len(fresh)} timing-eligible; monitoring",feed=False)
            else:
                approved=[]
                for s in fresh:
                    sig = {"symbol":"XAUUSD","tf":s["tf"],"side":s["side"],"entry":s["entry"],"sl":s["sl"],
                           "tp1":s["tp1"],"tp2":s["tp2"],"risk_pips":s["risk_pips"],"setup":f"SNIPER · {s['strat']}","time":s["time"]}
                    S.mark("listener","running",f"strong-call review: {sig['side']} @ {sig['entry']}")
                    S.record_transfer("listener", "head", f"Confirmed {sig['tf']}m {sig['side']} candidate submitted for review", "candidate")
                    sig["city_review_id"]=S.record_city_event("council_started",sig)
                    try:
                        case=await council_round(S,sig,s["strat"],c,daily_above,st,assess_only=True)
                    except Exception as exc:
                        S.record_city_event("council_error",sig,review_id=sig.get("city_review_id"),state="review interrupted",reason=type(exc).__name__)
                        raise
                    if case is not None: approved.append(case)
                selected=choose_desk_case(approved)
                if selected:
                    # Keep a comparison of all eligible opportunities, not just the winner.
                    comparison=[{"case_id":x["case_id"],"score":x["score"],
                        "support":x["sig"]["council"]["support"],"flags":x["sig"]["execution_review"]["flags"],
                        "selected":x is selected} for x in approved]
                    INTEL["head_comparison"]={"at":time.time(),"candidates":comparison,
                        "ranking":"fewest structural flags, score, council support, recency; uncalibrated"}
                    with S.db() as con:
                        for x in approved:
                            con.execute("UPDATE desk_cases SET selection=? WHERE case_id=?",
                                ("selected for final gate" if x is selected else "approved runner-up",x["case_id"]))
                    sig=selected["sig"]
                    S.mark("head","running",f"Selected strongest of {len(approved)} approved setups · {selected['score']}/10")
                    published=await S.process(sig,json.dumps(sig),quant=(selected["score"],selected["parts"]))
                    with S.db() as con:
                        con.execute("UPDATE desk_cases SET selection=? WHERE case_id=?",
                                    ("ledger accepted; delivery tracked separately" if published else "final publication gate held",selected["case_id"]))
                    S.mark("head","ok",f"{'Ledger accepted' if published else 'NO TRADE · final gate held'} · {sig['side']} @ {sig['entry']}")
                elif approved:
                    S.mark("head","ok","NO TRADE · unresolved opposing approved setups")
                elif not audit["conflict"]:
                    S.mark("head","idle",f"NO TRADE · {len(audit['detected'])} detected, {len(fresh)} timing-eligible, none approved",feed=False)
            # Attach observed scan-level stages; never count a pending receipt
            # as a publication nor substitute counterfactual outcomes.
            SCAN_TIMING["last"]["funnel"]=dict(audit["funnel"])
            SCAN_TIMING["last"]["signal_session"]=now_ses
            SCAN_TIMING["last"]["signal_strategies"]=list(active)
            # Publication has priority over trade-update messages and advisory context.
            await S.check_trades(c)
            if SD.enabled(S.SIGNAL_MODE):
                try:
                    import timeframe_review as MTF
                    cutoff=LAST["c1"][-1]["time"]+60
                    cutoff-=cutoff%300
                    old=INTEL.get("timeframe_review") or {}
                    if old.get("cutoff")!=cutoff or old.get("provider")!=LAST.get("provider"):
                        history={tf:list(S.BROKER.history.get(tf) or []) for tf in (60,240)} if LAST.get("provider")=="oanda" else {}
                        ctx=await asyncio.to_thread(MTF.context,list(LAST["c1"]),history,cutoff)
                        ctx["provider"]=LAST.get("provider"); INTEL["timeframe_review"]=ctx
                        # Report actual shared scanner evidence to the relevant specialist roles.
                        ctx["role_stages"]={r:list(stages) for r,stages in MTF.ROLE_STAGES.items()}
                        for role in ("atlas","structure","liquidity","smc","risk","head"):
                            parts=MTF.role_evidence(ctx,role)
                            S.record_transfer("listener",role,"MTF advisory: "+", ".join(k+" "+v["direction"] for k,v in parts.items()),"timeframe_context")
                        print("HAZWAY_MTF_CONTEXT",json.dumps(ctx),flush=True)
                except Exception as exc:
                    print("HAZWAY_MTF_CONTEXT_ERROR",type(exc).__name__,flush=True)
            try:
                from training_center import record_scan
                # Report only counts/identities, never prices. Raw and expired
                # outputs can be historical and repeated; they are not missed trades.
                from scanner import detector_coverage as dc
                audit["detector_counts_version"]=dc.COUNT_VERSION
                if now_ses=="LONDON" and dc.LONDON in active:
                    try:
                        coverage=dc.london_input(c,scan_now)
                        if coverage is not None:audit["london_midpoint_input"]=coverage
                    except Exception as exc:
                        print("LONDON_INPUT_COVERAGE_ERROR",type(exc).__name__,flush=True)
                if now_ses=="OVERLAP" and dc.OVERLAP in active:
                    coverage=(detection_diagnostics.get(dc.OVERLAP) or {}).get("overlap_input")
                    if coverage is not None:audit["overlap_sd_input"]=coverage
                audit["detector_counts"]=[{"strategy":name, **{k:counts[k] for k in ("raw","expired","eligible","duplicate","future","session_excluded","expiry_180_candidates","expiry_300_candidates") if k in counts},
                    "excluded":counts.get("excluded"),
                    "recent_expired":[{k:r[k] for k in ("side","tf","confirmed_at","age_s")} for r in counts.get("recent_expired",[])[:10]]}
                    for name,counts in detection_diagnostics.items()]
                await asyncio.to_thread(record_scan,S,scan_now,audit)
                S.record_transfer("listener", "archive", f"Scan audit recorded: {len(audit['detected'])} detected, {len(audit['rejected'])} timing rejects, {len(active)} armed strategies; not a trade call", "scan_audit")
                from desk_accountability import calendar_block
                q=S.shared_quote()
                roster=S.desk_roster()
                cal=calendar_block(NEWS,time.time())
                print("DESK_READINESS",json.dumps({"spot":q.get("status"),"quote_age_s":q.get("age_s"),
                    "calendar":cal or "clear","telegram_connection":(roster["roles"]["notifier"].get("evidence") or {}).get("state"),
                    "min_score":st["min_score"],"strategy_direct":SD.enabled(S.SIGNAL_MODE),"max_per_day":st["max_per_day"],"armed":active,"armed_count":len(active),"scanner_ms":strategy_ms,
                    "detected":len(audit["detected"]),"timing_rejects":len(audit["rejected"]),
                    "shadow":S.STREAM.shadow_report(),"shadow_scan":STREAM_SCAN},default=str),flush=True)
            except Exception as e:
                print("TRAINING_AUDIT_ERROR",str(e)[:100],flush=True)
            # Research never blocks an otherwise valid live alert.
            try:
                from desk_forward import advance
                with S.db() as con:
                    advance(con,LAST.get("c1") or [],time.time())
                    if SD.enabled(S.SIGNAL_MODE):
                        SD.advance(con,LAST.get("c1") or [],time.time())
                        from precision_engine import advance as precision_advance
                        precision_advance(con,LAST.get("c1") or [],time.time())
            except Exception as e:
                S.mark("researcher","failed","forward study: "+str(e)[:100],feed=False)
        except Exception as e:
            S.mark("listener", "failed", f"crew loop error: {str(e)[:120]}")
        SCAN_TIMING["cycle_ms"]=round((time.monotonic()-cycle_start)*1000,1)
        # Start-to-start cadence rather than adding compute time to every poll.
        # Keep the existing minimum REST interval; never burst requests after a slow cycle.
        await wait_for_next_scan(S,cycle_start,LAST.get("provider"),(LAST.get("c1") or [{"time":0}])[-1]["time"]+60)
        await asyncio.sleep(.1)
