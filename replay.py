"""
REPLAY: exploratory current-configuration five-minute what-if, not recorded live decisions.

For every 5-minute candle of the chosen day, using ONLY candles up to that moment:
  · Scanner: signals from the strategies armed for that session (Backtester's current picks, with their entry type)
  · Risk Guard: stop cap, thin hour, daily cap, one open trade per strategy + side, 3-stop pause
  · Structure / Liquidity / SMC: recomputed on the candles available at that moment
  · Scorer: same scoring as live (macro / news / ETF / funds treated as neutral: no free history)
  · Trade Manager + Tracker: TP1 -> stop to entry -> TP2 or breakeven / SL, stop checked first in a candle
Returns a script the dashboard plays back on the chart.
"""
import datetime as dt
import math
from zoneinfo import ZoneInfo
import strategies as SG
import smc as SM

UK = ZoneInfo("Europe/London")
R_OF = {"TP2": 2.5, "BE": 1.0, "SL": -1.0}

WHAT_IF_NOTE = ("Current-configuration what-if, not independently validated historical performance. "
                "Today's strategy selection, leaderboard, Vault advisory and agent weights may contain hindsight. "
                "Five-minute closed BID candles and coarse simulated fills; no historical news, macro, executable quotes or positioning. "
                "See Training Centre for recorded-configuration chronological one-minute replay.")

def closed_bars(rows, period, cutoff, start=None):
    """Canonical completed OHLC from the source window; conflicting bars remain gaps."""
    seen, conflicts = {}, set()
    for x in rows or []:
        try:
            if not isinstance(x,dict) or ("complete" in x and x["complete"] is not True) or isinstance(x["time"],bool): continue
            raw=float(x["time"])
            if not math.isfinite(raw) or raw%period or raw+period>cutoff or (start is not None and raw<start): continue
            t=int(raw)
            o,h,l,c=(float(x[k]) for k in ("open","high","low","close"))
            if not all(math.isfinite(v) and v>0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h: continue
            row=dict(time=t,open=o,high=h,low=l,close=c)
            if t in seen and seen[t]!=row: conflicts.add(t)
            seen[t]=row
        except (KeyError,TypeError,ValueError,OverflowError):
            continue
    return [seen[t] for t in sorted(seen) if t not in conflicts]

def available_days(c):
    days = sorted({dt.datetime.fromtimestamp(x["time"], UK).date().isoformat() for x in c})
    return [d for d in days if sum(1 for x in c if dt.datetime.fromtimestamp(x["time"], UK).date().isoformat() == d) >= 60][-12:]

def _with_trend(c, i, side):
    """True if the trade agrees with BOTH the 1-hour and 4-hour trend (close vs its 50-bar average, average rising/falling)."""
    import smc as SM
    for tf in (60, 240):
        b = SM.bars(c[max(0, i - 50 * tf // 5 - 200):i + 1], tf)
        if len(b) < 52: return False
        cl = [x["close"] for x in b]; k = 2 / 51; e = cl[0]; es = []
        for v in cl: e = v * k + e * (1 - k); es.append(e)
        up = cl[-1] > es[-1] and es[-1] > es[-4]; dn = cl[-1] < es[-1] and es[-1] < es[-4]
        if (side == "BUY" and not up) or (side == "SELL" and not dn): return False
    return True

def run(c, day, by_session, entry_mode, quant_score, min_score=3, max_sl=80, daily_above=None, rows=None, vault=None, accuracy=None, zones=True,
        tp=None, th=None, trend_lock=False):
    """tp=(1, 2): targets at 1R/2R instead of 2R/3R. th: Head Trader thresholds. trend_lock: only trade with the 1h and 4h trend."""
    R_OF = dict(globals()["R_OF"])
    if tp: R_OF = {"TP2": round(0.5 * tp[0] + 0.5 * tp[1], 2), "BE": round(0.5 * tp[0], 2), "SL": -1.0}
    day_idx = [i for i, x in enumerate(c) if dt.datetime.fromtimestamp(x["time"], UK).date().isoformat() == day]
    if not day_idx: return {"ok": False, "error": "no data for that day"}
    i0, i1 = day_idx[0], day_idx[-1]
    names = sorted({n for lst in by_session.values() for n in lst if n in SG.ALL and SG.ALL[n][2] != 1})
    # No fallback strategy: an empty armed roster is a valid replay.
    events, calls, rejected, councils = [], [], [], []
    # Evaluate each completed five-minute candle using its prefix. No retrospective labels.
    sigs=[]; seen=set()
    evaluation_attempts = evaluation_failures = 0
    unsupported = sorted({n for lst in by_session.values() for n in lst if n not in names or entry_mode.get(n,"market") != "market"})
    for i in day_idx:
        for n in by_session.get(SG.session_of(c[i]["time"]),[]):
            if n not in names or entry_mode.get(n,"market")!="market": continue
            evaluation_attempts += 1
            try:
                for signal in SG.signals(n,c[max(0,i-999):i+1],"market"):
                    if signal["time"]!=c[i]["time"] or (n,signal["time"],signal["side"]) in seen: continue
                    seen.add((n,signal["time"],signal["side"])); sigs.append({**signal,"strat":n})
            except Exception:
                evaluation_failures += 1
                continue
    sigs.sort(key=lambda s:s["time"])
    idx = {x["time"]: i for i, x in enumerate(c)}
    events.append({"t": c[i0]["time"], "agent": "listener", "note": f"replay start · {day} · armed: {', '.join(names[:4])}"})
    open_ = []; stops = []; today = 0
    for s in sigs:
        i = idx.get(s["time"])
        if i is None: continue
        t = s["time"]+300; ses = SG.session_of(s["time"]); name = s["strat"]
        armed = by_session.get(ses) or []
        if by_session and name not in armed:
            continue
        if tp:
            rk = abs(s["entry"] - s["sl"]); sg = 1 if s["side"] == "BUY" else -1
            s = {**s, "tp1": round(s["entry"] + sg * tp[0] * rk, 2), "tp2": round(s["entry"] + sg * tp[1] * rk, 2)}
        if trend_lock and not _with_trend(c, i, s["side"]):
            continue
        sig = {"side": s["side"], "entry": s["entry"], "sl": s["sl"], "tp1": s["tp1"], "tp2": s["tp2"],
               "risk_pips": s["risk_pips"], "tf": str(SG.ALL[name][2]), "time": s["time"], "setup": f"SNIPER · {name}"}
        events.append({"t": t, "agent": "listener", "note": f"setup: {s['side']} @ {s['entry']} · {name}"})
        # Future outcomes may be shown by the viewer later, never consumed now.
        open_=[o for o in open_ if o["close_time"] is None or o["close_time"]>t]
        resolved=sorted((o for o in calls if o["close_time"] is not None and o["close_time"]<=t and o.get("R") is not None),key=lambda o:o["close_time"])
        h = dt.datetime.fromtimestamp(t, dt.timezone.utc).hour
        cap = max_sl * (2.5 if sig["tf"] == "60" else 1)
        why = None
        if s["risk_pips"] > cap: why = f"stop {s['risk_pips']:.0f}p over {cap:g}p cap"
        elif h in (21, 22): why = "thin hour around the daily close"
        elif today >= 10: why = "daily cap reached"
        elif any(o["strat"] == name and o["side"] == s["side"] for o in open_): why = "this strategy is already in that trade"
        elif len(resolved)>=3 and all(o["result"]=="SL" for o in resolved[-3:]) and t-resolved[-1]["close_time"]<7200: why="3 stops in a row: pausing"
        if why:
            events.append({"t": t, "agent": "risk", "note": f"blocked {s['side']}: {why}", "status": "failed"})
            rejected.append({"time": t, "side": s["side"], "entry": s["entry"], "reason": f"Risk Guard: {why}", "strat": name}); continue
        events.append({"t": t, "agent": "risk", "note": f"{s['side']} passed risk checks ({s['risk_pips']:.0f}p stop)"})
        # price-action agents on candles available NOW
        past = c[max(0, i - 3000):i + 1]
        intel = {}
        try:
            intel = {"structure": SM.structure(past), "liquidity": SM.liquidity(past), "smc": SM.smc(past)}
        except Exception:
            pass
        sc, parts = quant_score(sig, past, daily_above, intel)
        # the council votes on candles available NOW (macro / news / ETFs / funds have no free history: neutral)
        import council as CO
        reg = CO.regime(past)
        votes = CO.collect(sig, {"intel": intel, "news": {}, "row": (rows or {}).get(name), "vault_ok": (vault or (lambda n: False))(name),
                                 "copy_same": None, "risk_block": None, "score": sc, "parts": parts, "reg": reg})
        for v in votes:
            if v["dir"] != "NEUTRAL" and v["conf"]:
                events.append({"t": t, "agent": v["agent"], "note": f"{v['dir']} {v['conf']}% · {v['reason']}"[:150]})
        d = CO.decide(sig, votes, reg, accuracy or {}, th)
        from strong_policy import strong_review
        strict=strong_review(sig,votes,d,sc,max(8,min_score))
        if not strict["approved"]: d={**d,"verdict":"SKIP","risk_pct":0,"headline":"NO TRADE · "+"; ".join(strict["reasons"])}
        councils.append({"t": t, "side": s["side"], "entry": s["entry"], "strat": name, "tf": sig["tf"], "regime": reg.get("regime"), "votes": votes, "verdict": d["verdict"], "support": d["support"], "risk_pct": d["risk_pct"], "headline": d["headline"]})
        events.append({"t": t, "agent": "head", "note": f"{s['side']} @ {s['entry']} · {d['headline']}", "status": "ok" if d["verdict"] == "TAKE" else "failed"})
        if d["verdict"] != "TAKE":
            rejected.append({"time": t, "side": s["side"], "entry": s["entry"], "reason": f"Head Trader: {d['verdict']} ({d['support']}% support)", "strat": name}); continue
        # the trade plays out
        buy = s["side"] == "BUY"; stop = s["sl"]; half = False; result = None; tp1_t = None; close_t = None
        filled=False
        # Closed-bar display replay has coarser fills than the 1m Training Centre.
        expected=t
        for x in c[i+1:i1+1]:
            if x["time"]!=expected:
                # An unseen bar may have filled, stopped or invalidated the
                # trade; a later target cannot resolve that missing path.
                result="DATA_GAP"; break
            expected+=300
            if not filled:
                if x["time"]>t: result="UNFILLED"; close_t=x["time"]+300; break
                if not x["low"]<=s["entry"]<=x["high"]: continue
                filled=True
                if (x["low"]<=stop if buy else x["high"]>=stop): result="SL"; close_t=x["time"]+300; break
                continue
            if (x["low"] <= stop) if buy else (x["high"] >= stop):
                result = "BE" if half else "SL"; close_t = x["time"]+300; break
            if not half and ((x["high"] >= s["tp1"]) if buy else (x["low"] <= s["tp1"])):
                half = True; stop = s["entry"]; tp1_t = x["time"]+300
            if half and ((x["high"] >= s["tp2"]) if buy else (x["low"] <= s["tp2"])):
                result = "TP2"; close_t = x["time"]+300; break
        call = {"time": t, "side": s["side"], "entry": s["entry"], "sl": s["sl"], "tp1": s["tp1"], "tp2": s["tp2"], "strat": name,
                "score": sc, "support": d["support"], "risk_pct": d["risk_pct"], "tp1_time": tp1_t, "result": result or "OPEN", "close_time": close_t, "R": R_OF.get(result),
                "risk_pips": round(abs(s["entry"] - s["sl"]) * 10, 1), "pips": round(R_OF[result] * abs(s["entry"] - s["sl"]) * 10) if result in R_OF else None}
        calls.append(call); open_.append(call); today += 1
        events.append({"t": t, "agent": "notifier", "note": f"CALLED {s['side']} XAUUSD @ {s['entry']} · SL {s['sl']} · TP1 {s['tp1']} · {d['support']}% support · {d['risk_pct']:g}% risk"})
        if tp1_t: events.append({"t": tp1_t, "agent": "manager", "note": f"TP1 hit on {s['side']} @ {s['entry']} · stop to entry"})
        if close_t and result in R_OF:
            events.append({"t": close_t, "agent": "archive", "note": f"{s['side']} @ {s['entry']} closed {result} {R_OF[result]:+.1f}R",
                           "status": "ok" if R_OF[result] > 0 else "failed"})
            stops.append(result)
        open_ = [o for o in open_ if not o["close_time"] or o["close_time"] > t]
    events.sort(key=lambda e: e["t"])
    closed = [x for x in calls if x["R"] is not None]
    summary = {"calls": len(calls), "closed": len(closed), "rejected": len(rejected),
               "wins": sum(x["R"] > 0 for x in closed), "R": round(sum(x["R"] for x in closed), 1),
               "best": max((x["R"] for x in closed), default=None), "worst": min((x["R"] for x in closed), default=None)}
    # supply/demand zones as they stood each hour of the day (only from candles before that moment)
    zsnap = []
    if zones:
        try:
            import smc as SM
            last_h = None
            for k in range(i0, i1 + 1):
                h = c[k]["time"] // 3600
                if h != last_h:
                    last_h = h; zsnap.append({"t": c[k]["time"], "zones": SM.supply_demand(c[max(0, k - 1700):k + 1])})
        except Exception:
            zsnap = []
    from smc import TECHNICAL_VERSION
    return {"ok": True, "day": day, "technical_evidence_version":TECHNICAL_VERSION, "zones": zsnap, "candles": c[max(0, i0 - 120):i1 + 1], "start": c[i0]["time"], "end": c[i1]["time"],
            "events": events, "calls": calls, "rejected": rejected, "councils": councils, "summary": summary, "strategies": names,
            "evaluation_coverage": {"attempted": evaluation_attempts, "failed": evaluation_failures, "unsupported_strategies": unsupported},
            "note": "Exploratory five-minute visual replay uses current strategy selection and weights; not independent validation. Missing historical news, macro, executable quotes and positioning. See Training Centre for chronological one-minute technical replay."}
