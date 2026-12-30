"""Read-only trading summary for the 3D city: risk mood, next release, council decisions, agent records."""
import datetime as dt
import json
import math
import os
from zoneinfo import ZoneInfo

UK = ZoneInfo("Europe/London")
CLOSED = ("TP2", "BE", "BE0", "SL", "EOD")
import paper_lineup as PL


def _settled(r):
    # Auto carries the actual recorded settlement, including manual/time
    # exits. An unresolved terminal row must not become a zero-R outcome.
    # Keep the separate legacy Signal ledger's original status contract.
    if r.get("auto_name"):
        at, result = r.get("closed_at"), r.get("auto_r")
        return (r.get("status") != "OPEN" and type(at) in (int,float) and math.isfinite(at)
                and type(result) in (int,float) and math.isfinite(result))
    return r.get("status") in CLOSED


def _r(r):
    if r.get("auto_name"): return r.get("auto_r") or 0.0          # a Hazway Auto trade carries its own result
    return PL.r_of(r["status"], r.get("setup"), r.get("r_out"))


def _utc(value):
    t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def day_limit():
    try:
        v = float(os.environ.get("HAZWAY_CITY_DAY_LIMIT_R", "3"))
        return v if 0 < v < 100 else 3.0
    except ValueError:
        return 3.0


def open_cap():
    try:
        return int(os.environ.get("HAZWAY_MAX_OPEN", "3"))
    except ValueError:
        return 3


def week_limit():
    try:
        v = float(os.environ.get("HAZWAY_CITY_WEEK_LIMIT_R", "6"))
        return v if 0 < v < 1000 else 6.0
    except ValueError:
        return 6.0


def risk(rows, now):
    closed = []
    for r in rows:
        if r["status"] not in CLOSED:
            continue
        try:
            at = (dt.datetime.fromtimestamp(r["upd_bar"] + 60, dt.timezone.utc) if r["upd_bar"] else _utc(r["received"]))
        except (ValueError, TypeError, OverflowError, OSError):
            continue
        closed.append((at, r["id"], r["status"], _r(r)))
    closed.sort(reverse=True)
    today = now.astimezone(UK).date()
    today_r = sum(v for at, _, s, v in closed if at.astimezone(UK).date() == today)
    pause_until = None
    if len(closed) >= 3 and all(s == "SL" for _, _, s, _ in closed[:3]):
        until = closed[0][0] + dt.timedelta(hours=2)
        if until > now:
            pause_until = until.isoformat(timespec="seconds")
    limit = day_limit()
    wk = today - dt.timedelta(days=today.weekday())
    week_r = sum(v for at, _, s, v in closed if at.astimezone(UK).date() >= wk)
    wlimit = week_limit()
    state = ("locked" if pause_until or today_r <= -limit or week_r <= -wlimit
             else "warning" if today_r <= -limit * .6 or week_r <= -wlimit * .6 else "calm")
    return {"state": state, "today_r": round(today_r, 2), "limit_r": limit, "pause_until": pause_until,
            "week_r": round(week_r, 2), "week_limit_r": wlimit}


def next_release(news, now):
    best = None
    for e in (news or {}).get("risk_calendar") or []:
        if e.get("impact") != "High" or e.get("country") != "USD":
            continue
        try:
            at = _utc(e["time"])
        except (KeyError, ValueError, TypeError):
            continue
        if at < now - dt.timedelta(minutes=15):
            continue
        if best is None or at < best[0]:
            best = (at, str(e.get("title") or "High-impact release")[:90])
    return {"time": best[0].isoformat(timespec="seconds"), "title": best[1]} if best else None


def leaderboard(rows):
    board = {}
    for r in rows:
        if r["status"] not in CLOSED:
            continue
        try:
            votes = (json.loads(r["raw"] or "{}").get("council") or {}).get("votes") or []
        except (ValueError, AttributeError):
            continue
        seen = set()
        for v in votes:
            name = v.get("agent")
            if not name or name in seen or v.get("veto") or v.get("dir") != r["side"] or not v.get("conf"):
                continue
            seen.add(name)
            a = board.setdefault(name, {"agent": name, "trades": 0, "wins": 0, "r": 0.0})
            a["trades"] += 1
            a["wins"] += _r(r) > 0
            a["r"] += _r(r)
    out = [{**a, "r": round(a["r"], 2), "win_rate": round(a["wins"] / a["trades"], 3)} for a in board.values()]
    return sorted(out, key=lambda a: (-a["r"], -a["trades"], a["agent"]))


def decisions(con, limit=40):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone():
        return []
    out = []
    for at, raw in con.execute("SELECT confirmed_at, evidence FROM desk_cases ORDER BY confirmed_at DESC LIMIT ?", (limit,)):
        try:
            e = json.loads(raw)
            sig = e.get("signal") or {}
            votes = [{"agent": v.get("agent"), "dir": v.get("dir"), "conf": v.get("conf"),
                      "reason": str(v.get("reason") or "")[:240], "veto": bool(v.get("veto"))} for v in e.get("votes") or []]
            out.append({"time": int(at), "strategy": e.get("strategy"), "side": sig.get("side"), "entry": sig.get("entry"),
                        "verdict": e.get("decision"), "score": e.get("score"),
                        "reasons": [str(x)[:240] for x in (sig.get("strong_review") or {}).get("reasons") or []],
                        "votes": votes})
        except (ValueError, TypeError, AttributeError):
            continue
    return out


def _week(r):
    try:
        at = _closed_at(r) if r.get("auto_name") else _utc(r["received"])
        return at.astimezone(UK).date().isocalendar()[:2] if at else None
    except (KeyError, ValueError, TypeError):
        return None


SHORT = {"Donchian breakout 15m (50)": "Donchian", "London breakout 15m (midpoint stop)": "London breakout", "Hazway SDP 5m (swing 7)": "Hazway SDP",
         "VWAP pullback 15m": "VWAP pullback", "London ORB 15m (retest)": "London ORB",
         "Liquidity sweep 15m (wick 0.6)": "Liquidity sweep"}


def _short(setup):
    for k, v in SHORT.items():
        if k in (setup or ""):
            return v
    return None


def _closed_at(r):
    try:
        return dt.datetime.fromtimestamp(r["closed_at"], dt.timezone.utc) if r.get("auto_name") and r.get("closed_at") is not None else dt.datetime.fromtimestamp(r["upd_bar"] + 60, dt.timezone.utc) if r.get("upd_bar") else _utc(r["received"])
    except (ValueError, TypeError, OverflowError, OSError, KeyError):
        return None


def session(now):
    """Gold's trading day by UTC hour: the sky and the panel follow it."""
    h = now.astimezone(dt.timezone.utc).hour
    if h >= 23 or h < 7: return {"id": "asia", "name": "Asia", "until": 7}
    if h < 13: return {"id": "london", "name": "London", "until": 13}
    if h < 16: return {"id": "overlap", "name": "London + New York", "until": 16}
    if h < 21: return {"id": "newyork", "name": "New York", "until": 21}
    return {"id": "quiet", "name": "Quiet hours", "until": 23}


EXPECTED_AVG = {"Donchian": 0.42, "London breakout": 0.20, "Hazway SDP": 0.17, "VWAP pullback": 0.36, "London ORB": 0.72, "Liquidity sweep": 0.44}


def ghost(rows, now):
    """This month's real results against what the backtest says the same trades should have made (both after spread)."""
    from competition import SPREAD
    m = now.astimezone(UK); key = (m.year, m.month)
    actual = expected = 0.0; n = 0
    for r in rows:
        if not _settled(r):
            continue
        at = _closed_at(r); name = _short(r.get("setup"))
        if not at or not name or (at.astimezone(UK).year, at.astimezone(UK).month) != key:
            continue
        dist = abs((r.get("entry") or 0) - (r.get("sl") or 0))
        actual += _r(r) - (SPREAD / dist if dist else 0); expected += EXPECTED_AVG.get(name, 0.0); n += 1
    return {"n": n, "actual": round(actual, 2), "expected": round(expected, 2)}


def stood_down(rows, limit):
    """True if some day hit the loss limit and no new trade was opened after it did."""
    days = {}
    for r in rows:
        if _settled(r):
            at = _closed_at(r)
            if at: days.setdefault(at.astimezone(UK).date(), []).append((at, _r(r)))
    for d, items in days.items():
        items.sort(); tot = 0.0; cross = None
        for at, v in items:
            tot += v
            if tot <= -limit: cross = at; break
        if cross is None:
            continue
        late = False
        for r in rows:
            try: opened = _utc(r["received"])
            except (KeyError, ValueError, TypeError): continue
            if opened > cross and opened.astimezone(UK).date() == d: late = True; break
        if not late: return True
    return False


def goals(rows, now, limit, wlimit):
    """Discipline goals, worked out from closed trades only. Nothing here rewards taking more risk."""
    uk = now.astimezone(UK); today = uk.date(); wk = today - dt.timedelta(days=today.weekday())
    items = []
    for r in rows:
        if _settled(r):
            at = _closed_at(r)
            if at: items.append((at.astimezone(UK).date(), at, _r(r)))
    items.sort(key=lambda x: x[1])
    day = sum(v for d, _, v in items if d == today); n_day = sum(1 for d, _, _ in items if d == today)
    wr = sum(v for d, _, v in items if d >= wk); n_wk = sum(1 for d, _, _ in items if d >= wk)
    last2 = [v for d, _, v in items if d == today][-2:]
    per_day = {}
    for d, _, v in items:
        if d >= wk: per_day[d] = per_day.get(d, 0) + v
    daily = [
        {"id": "limit", "label": "Stay inside the daily loss limit", "done": day > -limit},
        {"id": "trade", "label": "Close at least one trade", "done": n_day >= 1},
        {"id": "twostops", "label": "No two stops in a row", "done": not (len(last2) == 2 and all(v < 0 for v in last2))},
    ]
    weekly = [
        {"id": "wlimit", "label": "Stay inside the weekly loss limit", "done": wr > -wlimit},
        {"id": "nolock", "label": "No day hits the loss limit", "done": all(v > -limit for v in per_day.values())},
        {"id": "green", "label": "Finish the week in profit", "done": wr > 0, "progress": round(wr, 1)},
        {"id": "five", "label": "Close 5 trades", "done": n_wk >= 5, "progress": n_wk, "of": 5},
    ]
    # Badges, earned once and kept.
    total = sum(v for _, _, v in items); n = len(items)
    best = run = 0
    for _, _, v in items:
        run = run + 1 if v > 0 else 0; best = max(best, run)
    mon = (uk.year, uk.month); mr = sum(v for d, _, v in items if (d.year, d.month) == mon)
    days = {}
    for d, _, v in items: days[d] = days.get(d, 0) + v
    clean = 0; cur = 0
    for d in sorted(days):
        cur = cur + 1 if days[d] > -limit else 0; clean = max(clean, cur)
    badges = [
        {"id": "first", "label": "First win", "done": best >= 1},
        {"id": "run3", "label": "3 wins in a row", "done": best >= 3},
        {"id": "run5", "label": "5 wins in a row", "done": best >= 5},
        {"id": "t10", "label": "10 trades closed", "done": n >= 10},
        {"id": "t50", "label": "50 trades closed", "done": n >= 50},
        {"id": "r10", "label": "+10R all time", "done": total >= 10},
        {"id": "month", "label": "Green month", "done": mr > 0 and n >= 5},
        {"id": "iron", "label": "5 clean days in a row", "done": clean >= 5},
        {"id": "stood", "label": "Stood down after hitting the limit", "done": stood_down(rows, limit)},
    ]
    return {"daily": daily, "weekly": weekly, "badges": badges}


def game(rows, now=None):
    """Career totals plus the latest calls, for the city's game layer."""
    closed = [r for r in rows if _settled(r)]
    live = [r for r in rows if r["status"] in ("OPEN", "TP1")]
    recent = {r["id"]: r for r in live[:10] + closed[:10]}
    form = [r["status"] if r["status"] != "EOD" else ("TP2" if _r(r) > 0 else "SL" if _r(r) < 0 else "BE0") for r in closed[:12]]
    streak = 0
    for r in closed[:12]:
        v = _r(r)
        if streak and (v > 0) != (streak > 0) or v == 0:
            break
        streak += 1 if v > 0 else -1
    now = now or dt.datetime.now(dt.timezone.utc)
    wk = now.astimezone(UK).date().isocalendar()[:2]
    week = [r for r in closed if _week(r) == wk]
    wr = [_r(r) for r in week]
    local = now.astimezone(UK)
    month = (local.year, local.month)
    by = {}
    for r in closed:
        try:
            m = (_closed_at(r) if r.get("auto_name") else _utc(r["received"])).astimezone(UK)
        except (KeyError, ValueError, TypeError):
            continue
        name = r.get("auto_name") or _short(r.get("setup"))
        if name and (m.year, m.month) == month:
            b = by.setdefault(name, {"name": name, "n": 0, "r": 0.0}); b["n"] += 1; b["r"] += _r(r)
    out = {"goals": goals(rows, now, day_limit(), week_limit()), "session": session(now), "ghost": ghost(rows, now)}
    out.update({"month": sorted(({**b, "r": round(b["r"], 2)} for b in by.values()), key=lambda b: -b["r"]), "week": {"n": len(week), "r": round(sum(wr), 2), "best": round(max(wr), 2) if wr else 0, "worst": round(min(wr), 2) if wr else 0},
            "form": form, "streak": streak, "closed": len(closed), "wins": sum(_r(r) > 0 for r in closed),
            "r": round(sum(_r(r) for r in closed), 2),
            "trades": [{"id": r["id"], "side": r["side"], "status": r["status"], "entry": r["entry"], "sl": r["sl"],
                        "tp1": r["tp1"], "tp2": r["tp2"], "risk_free": r.get("be80_bar") is not None,
                        "r": round(_r(r), 2) if _settled(r) else None}
                       for _, r in sorted(recent.items(), reverse=True)]})
    return out


def summary(S, news, now=None, health=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    with S.db() as con:
        cur = con.execute("SELECT * FROM signals ORDER BY id DESC LIMIT 2000")
        names = [c[0] for c in cur.description]
        rows = [dict(zip(names, r)) for r in cur.fetchall()]
        cases = decisions(con)
    today = now.astimezone(UK).date()
    trades = []
    for r in rows:
        try:
            opened = _utc(r["received"])
        except ValueError:
            continue
        if opened.astimezone(UK).date() == today:
            trades.append({"side": r["side"], "status": r["status"], "entry": r["entry"], "sl": r["sl"], "tp1": r["tp1"], "tp2": r["tp2"],
                           "opened": int(opened.timestamp()),
                           "closed": r["upd_bar"] + 60 if r["upd_bar"] and r["status"] in CLOSED else None})
    return {"risk": risk(rows, now), "release": next_release(news, now), "decisions": cases,
            "agents": leaderboard(rows), "game": game(rows, now), "health": health, "trades": sorted(trades, key=lambda t: t["opened"])}
