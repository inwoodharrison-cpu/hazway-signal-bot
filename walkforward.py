"""
WALK-FORWARD RESEARCH: exploratory chronological legacy council simulation.

For every past week:
  1. Pick strategies the way the Backtester does live, using ONLY the 60 days before that week
     (same rules: qualified, profitable in the session, best 3 per session, best Fib/market entry).
  2. Trade that week candle by candle with the full council and Head Trader (replay.run).
Training selection precedes the replay week. The strategy library and replay code are current, not historically frozen, and the daily simulation does not model a continuous portfolio. Older strategies the Optimizer
found later (⚡) and the 1-year Validator are left out because they were built with today's data.
News, macro, ETF and crowd agents count as neutral (no point-in-time history for them).
"""
import datetime as dt

SESSION_PICKS = 3

def picks_from(c_train, min_win=None, top_n=SESSION_PICKS, check_days=None, zones=False, coverage=None):
    """Rows + per-session picks from a training window, exactly like the live Backtester (no vault fallback)."""
    import agents, strategies as SG
    cut = (c_train[-1]["time"] - check_days * 86400) if check_days else c_train[int(len(c_train) * 2 / 3)]["time"]
    rows = []
    attempted = failed = 0
    for name in ({**SG.LINEUP, **SG.ZONE_LINEUP} if zones else SG.LINEUP):
        if SG.tf_of(name) == 1 or "⚡" in name: continue
        attempted += 1
        try:
            r = agents.test_variant(name, c_train, cut); r.pop("rs", None); rows.append(r)
        except Exception:
            failed += 1
    if coverage is not None:
        coverage.update(attempted=attempted, failed=failed, completed=len(rows))
    by_session = {}
    for ses in SG.SESSIONS:
        sR = lambda b: ((b.get("sessions") or {}).get(ses) or {}).get("R", 0)
        pick = sorted([b for b in rows if b.get("qualified") and sR(b) > 0 and (min_win is None or (b.get("win_rate") or 0) >= min_win) and ((b.get("sessions") or {}).get(ses) or {}).get("trades", 0) >= 2],
                      key=lambda b: -sR(b))
        by_session[ses] = [b["strategy"] for b in pick[:top_n]]
    return rows, by_session, {b["strategy"]: b.get("entry", "market") for b in rows}

VARIANTS = {
    "baseline":   {"label": "Old council (58%+)", "desc": "TP1 2R / TP2 3R, council 58%+ (before 13 Dec)", "th": {"full": 70, "half": 58}},
    "zones":      {"label": "Strict council + zone strategies", "desc": "adds supply/demand, liquidity-sweep and key-zone strategies to the pool (60-day picks)", "zones": True, "th": {"full": 80, "half": 75}},
    "zones_year": {"label": "Year memory + zone strategies", "desc": "zone strategies added, picks from the 12 months before each month", "zones": True, "train": 365, "repick": "month"},
    "close_tp":   {"label": "Closer targets", "desc": "TP1 at 1R, TP2 at 2R", "tp": (1, 2)},
    "strict":     {"label": "Stricter council", "desc": "only trades with 75%+ council support", "th": {"full": 80, "half": 75}},
    "high_win":   {"label": "High-win strategies", "desc": "only strategies that won 45%+ of trades in the 60 days before", "min_win": 0.45},
    "trend_lock": {"label": "Trend lock", "desc": "only trades in the direction of the 1h AND 4h trend", "trend_lock": True},
    "year":        {"label": "Year memory", "desc": "picks from the 12 months before each month (still profitable over the last 60 days)", "train": 365, "repick": "month"},
    "year_strict": {"label": "Year memory + strict council", "desc": "year memory, and only 75%+ council support", "train": 365, "repick": "month", "th": {"full": 80, "half": 75}},
    "zones_sdp":  {"label": "Strict + zones + SDP always-on", "desc": "live setup, plus Hazway SDP 5m (swing 7) called on every signal at 0.5% risk", "zones": True, "th": {"full": 80, "half": 75}, "sdp_extra": 7},
    "year_best1":  {"label": "Best single strategy", "desc": "only the one best strategy per session over the 12 months before, 75%+ council", "train": 365, "repick": "month", "top_n": 1, "th": {"full": 80, "half": 75}},
}

def run(c, weeks, quant_score, min_score=3, max_sl=80, progress=None, variant="baseline"):
    V = VARIANTS.get(variant, {})
    """c: real 5-min spot candles covering the test weeks plus 60+ days before the first one.
    weeks: list of Monday dates (dt.date). Returns per-week results and a full trade log."""
    import replay as RP
    out, trades = [], []; cache = {}
    training_coverage = {}
    train_days = V.get("train", 60)
    for k, monday in enumerate(weeks):
        w0 = int(dt.datetime.combine(monday, dt.time(), dt.timezone.utc).timestamp())
        key = (monday.year, monday.month) if V.get("repick") == "month" else monday
        if key in cache:
            rows, by_session, entry_mode = cache[key]; train = None
        else:
            t_end = int(dt.datetime(monday.year, monday.month, 1, tzinfo=dt.timezone.utc).timestamp()) if V.get("repick") == "month" else w0
            train = [x for x in c if t_end - train_days * 86400 <= x["time"] < t_end]
        if train is not None and len(train) < 5000 * train_days / 60 * 0.6:
            out.append({"week": monday.isoformat(), "ok": False, "error": "not enough history", "days_completed": 0, "days_failed": 5}); continue
        if train is not None:
            if progress: progress(f"walk-forward: week of {monday:%d %b} ({k + 1}/{len(weeks)}) · picking strategies from the {train_days} days before it")
            training_coverage[key] = {}
            rows, by_session, entry_mode = picks_from(train, V.get("min_win"), V.get("top_n", SESSION_PICKS), 60 if train_days > 60 else None, V.get("zones", False), coverage=training_coverage[key])
            cache[key] = (rows, by_session, entry_mode)
        rowmap = {r["strategy"]: r for r in rows}
        wk = {"week": monday.isoformat(), "ok": True, "picks": by_session, "calls": 0, "closed": 0, "wins": 0, "R": 0.0, "days_completed": 0, "days_failed": 0, "day_errors": [], "days_partial": 0, "replay_evaluation_failures": 0, "training": dict(training_coverage.get(key, {}))}
        for d in range(5):
            day = monday + dt.timedelta(days=d)
            if progress: progress(f"walk-forward: trading {day:%a %d %b} with those picks ({k + 1}/{len(weeks)})")
            d_end = int(dt.datetime.combine(day, dt.time(), dt.timezone.utc).timestamp()) + 3 * 86400
            cc = [x for x in c if w0 - 30 * 86400 <= x["time"] < d_end]
            try:
                r = RP.run(cc, day.isoformat(), by_session, entry_mode, quant_score, min_score, max_sl, None, rowmap,
                           lambda n: False, {}, zones=False, tp=V.get("tp"), th=V.get("th"), trend_lock=V.get("trend_lock", False))
            except Exception as e:
                r = {"ok": False, "error": str(e)}
            if not r.get("ok"):
                wk["days_failed"] += 1
                wk["day_errors"].append({"date": day.isoformat(), "reason": "replay failed or data unavailable"})
                continue
            wk["days_completed"] += 1
            ev = r.get("evaluation_coverage") or {}
            if not ev or ev.get("failed") or ev.get("unsupported_strategies"):
                wk["days_partial"] += 1
                wk["replay_evaluation_failures"] += ev.get("failed", 0)
            s = r.get("summary") or {}
            wk["calls"] += s.get("calls", 0); wk["closed"] += s.get("closed", 0); wk["wins"] += s.get("wins", 0); wk["R"] += s.get("R") or 0
            for t in r.get("calls") or []: trades.append({**t, "day": day.isoformat(), "week": monday.isoformat()})
        wk["ok"] = wk["days_completed"] > 0
        wk["complete"] = wk["days_completed"] == 5 and not wk["days_partial"] and not wk["training"].get("failed", 0)
        wk["R"] = round(wk["R"], 1); out.append(wk)
    if V.get("sdp_extra"): _add_sdp(c, weeks, out, trades, V["sdp_extra"], max_sl)
    bal, peak, dd = 10000.0, 10000.0, 0.0
    for t in sorted(trades, key=lambda t: t["time"]):
        if t.get("R") is None: t["gbp"] = None; t["balance"] = round(bal, 2); continue
        g = bal * (t.get("risk_pct") or 1) / 100 * t["R"]; bal += g; peak = max(peak, bal); dd = max(dd, (peak - bal) / peak)
        t["gbp"] = round(g, 2); t["balance"] = round(bal, 2)
    ok = [w for w in out if w["ok"]]; closed = sum(w["closed"] for w in ok); wins = sum(w["wins"] for w in ok)
    total = {"weeks": len(ok), "calls": sum(w["calls"] for w in ok), "closed": closed, "wins": wins,
             "win_rate": round(wins / closed, 3) if closed else None, "R": round(sum(w["R"] for w in ok), 1),
             "weeks_up": sum(w["R"] > 0 for w in ok), "paper_gbp": round(bal, 2), "max_dd_pct": round(dd * 100, 1)}
    total.update(
        evidence_version="chronological-coverage-v2",
        weeks_requested=len(weeks),
        weeks_complete=sum(bool(w.get("complete")) for w in out),
        days_requested=5 * len(weeks),
        days_completed=sum(w.get("days_completed", 0) for w in out),
        training_failures=sum(t.get("failed", 0) for t in training_coverage.values()),
        days_partial=sum(w.get("days_partial", 0) for w in out),
        replay_evaluation_failures=sum(w.get("replay_evaluation_failures", 0) for w in out),
        independent_validation=False,
        portfolio_simulated=False,
    )
    total["scheduled_replays_complete"] = total["weeks_complete"] == len(weeks) and bool(weeks)
    total["unresolved_calls"] = max(0, total["calls"] - total["closed"])
    total["scope"] = "Chronological legacy council what-if, current strategy library, daily resets; R and illustrative compounding are not continuous portfolio or live returns."
    return {"weeks": out, "trades": sorted(trades, key=lambda t: t["time"]), "total": total}


def _add_sdp(c, weeks, out, trades, piv, max_sl):
    """Always-on Hazway SDP: every signal in the test weeks, 0.5% risk, same exits as the replay
    (TP1 -> stop to entry -> TP2 / BE / SL, stop checked first). Skips a signal the council already called."""
    import bisect, sdp
    from replay import R_OF
    t0 = int(dt.datetime.combine(weeks[0], dt.time(), dt.timezone.utc).timestamp())
    t1 = int(dt.datetime.combine(weeks[-1], dt.time(), dt.timezone.utc).timestamp()) + 5 * 86400
    cc = [x for x in c if t0 - 10 * 86400 <= x["time"] < t1 + 3 * 86400]
    ts = [x["time"] for x in cc]
    byweek = {w["week"]: w for w in out if w.get("ok")}
    from zoneinfo import ZoneInfo
    UK = ZoneInfo("Europe/London")
    for s in sdp.compute(cc, piv=piv, max_sl=max_sl)["signals"]:
        if not (t0 <= s["time"] < t1): continue
        if any(t["side"] == s["side"] and abs(t["time"] - (s["time"] + 300)) <= 900 for t in trades): continue
        day = dt.datetime.fromtimestamp(s["time"], UK).date()
        wk = (day - dt.timedelta(days=day.weekday())).isoformat()
        if wk not in byweek or any(e.get("date") == day.isoformat() for e in byweek[wk].get("day_errors", [])): continue
        buy = s["side"].upper() == "BUY"; sl = s["sl"]; half = False; result = None; close_t = None
        filled = False
        expected = s["time"] + 300
        entry_day = day
        for x in cc[bisect.bisect_right(ts, s["time"]):]:
            if dt.datetime.fromtimestamp(x["time"], UK).date() != entry_day:
                break
            if x["time"] != expected:
                result = "DATA_GAP"; break
            expected += 300
            if not filled:
                if "complete" in x and not x["complete"]:
                    result = "DATA_GAP"; break
                if x["low"] <= s["entry"] <= x["high"]:
                    filled = True
                    if (x["low"] <= sl if buy else x["high"] >= sl):
                        result = "SL"; close_t = x["time"] + 300; break
                else:
                    # Next candle missed the reference price; no later chase.
                    result = "UNFILLED"; close_t = x["time"] + 300; break
                continue
            if "complete" in x and not x["complete"]:
                result = "DATA_GAP"; break
            if (x["low"] <= sl if buy else x["high"] >= sl):
                result = "BE" if half else "SL"; close_t = x["time"] + 300; break
            if not half and ((x["high"] >= s["tp1"]) if buy else (x["low"] <= s["tp1"])):
                half = True; sl = s["entry"]
            if half and ((x["high"] >= s["tp2"]) if buy else (x["low"] <= s["tp2"])):
                result = "TP2"; close_t = x["time"] + 300; break
        R = R_OF.get(result)
        trades.append({**s, "time": s["time"] + 300, "strat": f"Hazway SDP 5m (swing {piv}) always-on", "risk_pct": 0.5, "result": result or "OPEN",
                       "close_time": close_t, "R": R, "day": day.isoformat(), "week": wk})
        w = byweek[wk]; w["calls"] += 1
        if R is not None:
            w["closed"] += 1; w["wins"] += R > 0; w["R"] = round(w["R"] + R, 1)
