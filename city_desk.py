"""Read-only trading summary for the 3D city: risk mood, next release, council decisions, agent records."""
import datetime as dt
import json
import os
from zoneinfo import ZoneInfo

UK = ZoneInfo("Europe/London")
R_OF = {"TP2": 2.5, "BE": 1.0, "BE0": 0.0, "SL": -1.0}
import paper_lineup as PL


def _utc(value):
    t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def day_limit():
    try:
        v = float(os.environ.get("HAZWAY_CITY_DAY_LIMIT_R", "3"))
        return v if 0 < v < 100 else 3.0
    except ValueError:
        return 3.0


def risk(rows, now):
    closed = []
    for r in rows:
        if r["status"] not in R_OF:
            continue
        try:
            at = (dt.datetime.fromtimestamp(r["upd_bar"] + 60, dt.timezone.utc) if r["upd_bar"] else _utc(r["received"]))
        except (ValueError, TypeError, OverflowError, OSError):
            continue
        closed.append((at, r["id"], r["status"], r.get("setup")))
    closed.sort(reverse=True)
    today = now.astimezone(UK).date()
    today_r = sum(PL.r_of(s, u) for at, _, s, u in closed if at.astimezone(UK).date() == today)
    pause_until = None
    if len(closed) >= 3 and all(s == "SL" for _, _, s, _ in closed[:3]):
        until = closed[0][0] + dt.timedelta(hours=2)
        if until > now:
            pause_until = until.isoformat(timespec="seconds")
    limit = day_limit()
    state = "locked" if pause_until or today_r <= -limit else "warning" if today_r <= -limit * .6 else "calm"
    return {"state": state, "today_r": round(today_r, 2), "limit_r": limit, "pause_until": pause_until}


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
        if r["status"] not in R_OF:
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
            a["wins"] += R_OF[r["status"]] > 0
            a["r"] += PL.r_of(r["status"], r.get("setup"))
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
        return _utc(r["received"]).astimezone(UK).date().isocalendar()[:2]
    except (KeyError, ValueError, TypeError):
        return None


def game(rows, now=None):
    """Career totals plus the latest calls, for the city's game layer."""
    closed = [r for r in rows if r["status"] in R_OF]
    live = [r for r in rows if r["status"] in ("OPEN", "TP1")]
    recent = {r["id"]: r for r in live[:10] + closed[:10]}
    form = [r["status"] for r in closed[:12]]
    streak = 0
    for st in form:
        if streak and (R_OF[st] > 0) != (streak > 0) or R_OF[st] == 0:
            break
        streak += 1 if R_OF[st] > 0 else -1
    now = now or dt.datetime.now(dt.timezone.utc)
    wk = now.astimezone(UK).date().isocalendar()[:2]
    week = [r for r in closed if _week(r) == wk]
    wr = [PL.r_of(r["status"], r.get("setup")) for r in week]
    return {"week": {"n": len(week), "r": round(sum(wr), 2), "best": round(max(wr), 2) if wr else 0, "worst": round(min(wr), 2) if wr else 0},
            "form": form, "streak": streak, "closed": len(closed), "wins": sum(R_OF[r["status"]] > 0 for r in closed),
            "r": round(sum(PL.r_of(r["status"], r.get("setup")) for r in closed), 2),
            "trades": [{"id": r["id"], "side": r["side"], "status": r["status"], "entry": r["entry"], "sl": r["sl"],
                        "tp1": r["tp1"], "tp2": r["tp2"], "risk_free": r.get("be80_bar") is not None}
                       for _, r in sorted(recent.items(), reverse=True)]}


def summary(S, news, now=None):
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
                           "closed": r["upd_bar"] + 60 if r["upd_bar"] and r["status"] in R_OF else None})
    return {"risk": risk(rows, now), "release": next_release(news, now), "decisions": cases,
            "agents": leaderboard(rows), "game": game(rows, now), "trades": sorted(trades, key=lambda t: t["opened"])}
