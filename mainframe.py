"""Hazway Auto is the main record. The City, Command, the weekly review and Took vs Skipped all read its trades from here.

Nothing is copied or changed: this only reshapes what the scanner already stores. The gold signal bot keeps its own ledger for
its own checks (gold loss limit, Telegram updates, /gold), and none of it is counted here. Starts from the scanner's fresh start."""
import datetime as dt
import math
import time

import city_desk
from scanner import book as B
from scanner import history as H
from scanner.paper_display import projection

UTC, UK = dt.timezone.utc, city_desk.UK
STATUS = {"OPEN": "OPEN", "TARGET": "TP2", "STOP": "SL", "TIME": "EOD", "MANUAL": "MANUAL"}
SENT = ("SENT", "CHECK", "FILLED", "CLOSED")          # an order that really went to MT5
iso = lambda t: dt.datetime.fromtimestamp(t, UTC).isoformat(timespec="seconds")
name = lambda s: str(s or "Setup").capitalize() if str(s or "").isupper() else str(s or "Setup")


def trades(S, private=False, limit=2000, now=None):
    """All active Auto positions plus bounded fresh-start closed history.

    Older archived closed trades stay outside this cohort; a position settling
    after the fresh boundary remains in history even if it opened earlier. Active positions
    still in the ledger cannot disappear behind the date or history limit.
    """
    return _project_trades(S, private, B.rows(S.db, """
        SELECT * FROM scanner_paper WHERE status='OPEN' OR id IN (
            SELECT id FROM scanner_paper WHERE status!='OPEN' AND (opened>=? OR closed>=?)
            ORDER BY COALESCE(closed,opened) DESC,id DESC LIMIT ?
        ) ORDER BY COALESCE(closed,opened) DESC,id DESC
    """, (H.FRESH, H.FRESH, max(0,min(2000,int(limit))))), now=now)


def chart_trades(S, private=False, *, symbol, history_limit=200):
    """Current Auto positions plus recent history for one chart market.

    The fresh-start date (entry or settlement) and history page size constrain closed history, never
    live positions still present in the active ledger. Archived tables are not
    queried. Select in one SQLite statement, so a concurrent close cannot
    cause a trade to vanish between the open and closed queries.
    """
    rows = B.rows(S.db, """
        SELECT * FROM scanner_paper WHERE sym=? AND (
            status='OPEN' OR id IN (
                SELECT id FROM scanner_paper
                WHERE sym=? AND status!='OPEN' AND (opened>=? OR closed>=?)
                ORDER BY COALESCE(closed,opened) DESC,id DESC LIMIT ?
            )
        ) ORDER BY (status!='OPEN'), COALESCE(closed,opened) DESC,id DESC
    """, (symbol, symbol, H.FRESH, H.FRESH, max(0, min(200, int(history_limit)))))
    return _project_trades(S, private, rows)


def _project_trades(S, private, rows, now=None):
    now = time.time() if now is None else now
    sc, out = getattr(S, "SCANNER", None), []
    for t in rows:
        live = t["status"] == "OPEN"; show = private or not live; m = sc.src.markets.get(t["sym"]) if sc else None
        out.append({"id": t["id"], "symbol": t["sym"], "side": t["side"], "status": STATUS.get(t["status"], t["status"]), "setup": name(t["setup"]), "auto_name": name(t["setup"]), "origin": t["origin"], "score": t["score"],
                    "entry": t["entry"] if show else None, "sl": t["stop"] if show else None, "tp1": B.target_now(t) if show and not B.open_ended(t) else None, "tp2": B.target_now(t) if show and not B.open_ended(t) else None, "exit_plan": B.exit_plan(t) if private else None, "trail_stop": B.stop_now(t) if show else None, "received": iso(t["opened"]), "opened": int(t["opened"]),
                    "closed_at": int(t["closed"]) if t["closed"] else None, "upd_bar": int(t["closed"]) - 60 if t["closed"] else None, "auto_r": t["r"] if not live else None, "r_out": t["r"], "raw": None,
                    "live_r": round(t["live_r"], 2) if live and t.get("live_r") is not None else None,
                    "open_realized_r": t.get("partial_realized") or 0 if live else None,
                    **(projection(t,m,now,private) if live else dict.fromkeys(("now","mark_at","mark_age_s","mark_status","mark_source","quote_at","quote_source","quote_basis","quote_status")))})
    return out


def split(S):
    """Took: an order that reached MT5, with the account's own result where it has one. Skipped: ideas good enough to follow on paper that
    were not sent, with what would have happened. Ideas that failed the price checks were never followed, so they have no result."""
    ideas = B.rows(S.db, "SELECT id,created,sym,side,setup,state,reason,origin FROM scanner_ideas WHERE created>=? ORDER BY created", (H.FRESH,))
    real, orders = H.real(S.db), {}
    for i in ideas: orders.setdefault((i["sym"], i["side"], i["setup"]), []).append(i)
    why = {(x["day"], x["sym"], x["side"], x["setup"]): x["why"] for x in B.rows(S.db, "SELECT day,sym,side,setup,why FROM scanner_rejects")}
    rows, used = [], set()
    for t in B.rows(S.db, "SELECT * FROM scanner_paper WHERE opened>=? ORDER BY opened DESC LIMIT 2000", (H.FRESH,)):
        near = [i for i in orders.get((t["sym"], t["side"], t["setup"]), []) if -60 <= i["created"] - t["opened"] <= 4 * 3600 and i["id"] not in used]
        i = next((x for x in near if x["state"] in SENT), near[0] if near else None); took = bool(i and i["state"] in SENT)
        if i: used.add(i["id"])
        r = real.get(i["id"]) if took else None; paper = t["r"] if t["status"] != "OPEN" else None
        day = dt.datetime.fromtimestamp(t["opened"], UK).date().isoformat()
        said = (i["reason"] if i and i["state"] not in ("WAITING", "APPROVED") else "waiting for your yes" if i else None) or why.get((day, t["sym"], t["side"], t["setup"])) or "followed on paper only"
        rows.append({"time": int(t["opened"]), "market": t["sym"], "strategy": name(t["setup"]), "side": t["side"], "taken": took, "status": "watching" if (r if took and r is not None else paper) is None else t["status"],
                     "r": round(r if r is not None else paper, 2) if (r is not None or paper is not None) else None, "from": "MT5" if r is not None else "paper", "reason": None if took else said})
    for i in ideas:                                                          # the gold signal bot's calls go through the same gates but are papered in its own book
        if i["id"] in used or i["state"] not in SENT: continue
        r = real.get(i["id"]); rows.append({"time": int(i["created"]), "market": i["sym"], "strategy": name(i["setup"]), "side": i["side"], "taken": True, "status": "watching" if r is None else "closed", "r": None if r is None else round(r, 2), "from": "MT5", "reason": None})
    rows.sort(key=lambda x: -x["time"])
    def total(xs):
        d = [x["r"] for x in xs if x["r"] is not None]; return {"setups": len(xs), "finished": len(d), "won": sum(v > 0 for v in d), "lost": sum(v <= 0 for v in d), "r": round(sum(d), 1)}
    c = B.checks(S.db, dt.datetime.now(UK).date().isoformat())
    return {"taken": total([x for x in rows if x["taken"]]), "skipped": total([x for x in rows if not x["taken"]]), "rows": rows[:150], "since": H.FRESH, "stopped": {"n": c["n"], "why": [{"why": w, "n": n} for g, w, n in c["why"][:6]]}}


def risk(S, rows, now):
    """Read-only risk display: actual stop/paused state, not a prediction."""
    import go_live
    sc, R = getattr(S, "SCANNER", None), B.rules()
    limit = round(R["daily_stop_pct"] / R["risk_pct"], 1)
    weekly_limit = R.get("weekly_stop_pct", 5)
    today = now.astimezone(UK).date()
    monday = today - dt.timedelta(days=today.weekday())
    at = lambda r: dt.datetime.fromtimestamp(r["closed_at"], UK).date()
    done = [r for r in rows if r["closed_at"] and r["closed_at"] <= now.timestamp()]
    day, week = (round(sum(r["auto_r"] or 0 for r in done if at(r) >= d), 2) for d in (today, monday))
    b = sc.live_bridge(now.timestamp()) if sc else None
    base = (b or {}).get("day_start") or (b or {}).get("balance") or 0
    week_base = (b or {}).get("week_start") or 0
    flags=[]
    if go_live.blocked(S): flags.append("Kill switch on")
    if getattr(sc,"paused",False): flags.append("Scanner paused")
    weekly_latched=go_live.weekly_blocked(S,now.timestamp())
    if weekly_latched: flags.append("Weekly stop latched")
    if b:
        equity=b.get("equity")
        if b.get("stop_latched") or (equity is not None and base>0 and (equity-base)/base*100<=-R["daily_stop_pct"]):
            flags.append("Bridge daily stop")
        elif base<=0 or equity is None:
            flags.append("Bridge risk information unavailable")
        if b.get("week_stop_latched") or (equity is not None and week_base>0 and (equity-week_base)/week_base*100<=-weekly_limit):
            flags.append("Bridge weekly stop")
    # Show existing stops; don't create a new gate from a hypothetical paper
    # loss or missing bridge. Paper and live-account protection differ.
    state="locked" if flags else "warning" if day<=-.6*limit else "calm"
    until=None
    if weekly_latched:
        raw=go_live.load(S.db).get("weekly_until")
        if raw: until=iso(raw)
    return {"state":state,"today_r":day,"limit_r":limit,"pause_until":until,
            "week_r":week,"week_limit_r":None,
            "weekly_stop_pct":weekly_limit,"weekly_latched":weekly_latched,
            "bridge_connected":bool(b),"risk_flags":flags,
            "risk_note":"Existing scanner/bridge stop state. Paper R is illustrative; no account or fill guarantee."}


def board(rows):
    out = {}
    for r in rows:
        if r["auto_r"] is None: continue
        a = out.setdefault(r["auto_name"], {"agent": r["auto_name"], "trades": 0, "wins": 0, "r": 0.}); a["trades"] += 1; a["wins"] += r["auto_r"] > 0; a["r"] += r["auto_r"]
    return sorted(({**a, "r": round(a["r"], 2), "win_rate": round(a["wins"] / a["trades"], 3)} for a in out.values()), key=lambda a: (-a["r"], a["agent"]))


def league(S):
    """Every Hazway Auto strategy ranked on its own paper trades."""
    rows = trades(S); out = []
    names = list(dict.fromkeys([name(n) for n, _, _ in (S.SCANNER.expected() if getattr(S, "SCANNER", None) else [])] + [r["auto_name"] for r in rows]))
    for n in names:
        mine = [r for r in rows if r["auto_name"] == n]; done = [r for r in mine if city_desk._settled(r)]; top = max(done, key=lambda r: r["auto_r"], default=None)
        out.append({"name": n, "wins": sum(r["auto_r"] > 0 for r in done), "losses": sum(r["auto_r"] <= 0 for r in done), "open": sum(r["status"]=="OPEN" for r in mine), "unresolved_closed": sum(r["status"]!="OPEN" and not city_desk._settled(r) for r in mine), "R": round(sum(r["auto_r"] for r in done), 2),
                    "best": {"side": f"{top['symbol']} {top['side']}", "entry": round(top["entry"], 5), "R": top["auto_r"]} if top and top["auto_r"] > 0 else None})
    out.sort(key=lambda b: (-b["R"], -b["wins"], b["losses"], b["name"])); key = lambda b: (b["R"], b["wins"], b["losses"])
    for b in out: b["rank"] = 1 + sum(key(x) != key(b) and out.index(x) < out.index(b) for x in out); b["joint"] = sum(key(x) == key(b) for x in out) > 1
    return out


def desk(S, news, private=False, now=None, health=None):
    """/api/city/desk, from Hazway Auto."""
    now = now or dt.datetime.now(UTC)
    rows = [r for r in trades(S, private, now=now.timestamp()) if r["opened"] <= now.timestamp() and
            (r["closed_at"] is None or r["closed_at"] <= now.timestamp())]
    g = city_desk.game(rows, now); by = {r["id"]: r for r in rows}
    settled = [r for r in rows if city_desk._settled(r)]
    g["unresolved_closed"] = sum(r["status"]!="OPEN" and not city_desk._settled(r) for r in rows)
    for t in g["trades"]:
        r = by[t["id"]]
        t.update({k: r[k] for k in ("symbol", "live_r", "now", "setup", "opened", "trail_stop", "exit_plan", "open_realized_r", "mark_at", "mark_age_s", "mark_status", "mark_source", "quote_at", "quote_source", "quote_basis", "quote_status")})
    g["goals"]["weekly"] = [x for x in g["goals"]["weekly"] if x["id"] != "wlimit"]                      # Hazway Auto has no weekly limit
    lab = [r for r in settled if r["origin"] == "lab" and dt.datetime.fromtimestamp(r["closed_at"], UK).strftime("%Y%m") == now.astimezone(UK).strftime("%Y%m")]
    past = [t[7] for t in H.seed()["trades"]]; g["ghost"] = {"n": len(lab), "actual": round(sum(r["auto_r"] for r in lab), 2), "expected": round(len(lab) * sum(past) / len(past), 2) if past else 0}
    why = [{"time": x["time"], "strategy": x["strategy"], "side": x["side"], "entry": x["market"], "symbol": x["market"], "verdict": "TAKE" if x["taken"] else "SKIP", "score": None, "votes": [], "reasons": [] if x["taken"] else [x["reason"] if private else "Detailed evidence private · sign in"]} for x in split(S)["rows"][:40]]
    today = now.astimezone(UK).date()
    gold = [{**{k: r[k] for k in ("id", "symbol", "side", "status", "entry", "sl", "tp1", "tp2", "opened", "trail_stop", "exit_plan", "live_r", "open_realized_r", "mark_at", "mark_age_s", "mark_status", "mark_source", "quote_at", "quote_source", "quote_basis", "quote_status")}, "closed": r["closed_at"]}
            for r in rows if r["symbol"] == "XAUUSD" and (r["status"] == "OPEN" or dt.datetime.fromtimestamp(r["opened"], UK).date() == today or (r["closed_at"] is not None and dt.datetime.fromtimestamp(r["closed_at"], UK).date() == today))]
    return {"source": "Hazway Auto", "risk": risk(S, rows, now), "release": city_desk.next_release(news, now), "decisions": why, "agents": board(settled), "game": g, "health": health, "trades": gold[::-1]}


def state(S, private=False, now=None):
    """The trade parts of /api/state: calls, record, paper account and what Hazway Auto has been doing."""
    now = now or time.time()
    # The dashboard keeps all active positions and a fresh-start closed cohort.
    # Earlier archived closed history stays excluded. Do not count future settlements or invent valuations for missing marks.
    rows = [r for r in trades(S, private, now=now) if r["opened"] <= now and (r["closed_at"] is None or r["closed_at"] <= now)]
    numeric = lambda x: type(x) in (float, int) and math.isfinite(x)
    done = sorted((r for r in rows if r["status"] != "OPEN" and r["closed_at"] is not None and numeric(r["auto_r"])), key=lambda r: (r["closed_at"], r["id"]))
    per = B.PAPER_BALANCE * B.rules()["risk_pct"] / 100
    bal = peak = B.PAPER_BALANCE; dd = 0.; ledger = []
    for r in done: g = r["auto_r"] * per; bal += g; peak = max(peak, bal); dd = max(dd, (peak - bal) / peak); ledger.append({"id": r["id"], "time": iso(r["closed_at"]), "gbp": round(g, 2), "balance": round(bal, 2), "lots": None})
    midnight = dt.datetime.fromtimestamp(now, UK).replace(hour=0, minute=0, second=0, microsecond=0).timestamp(); made = lambda t: round(sum(r["auto_r"] for r in done if r["closed_at"] >= t) * per, 2)
    # The open position's realized part is already banked (same semantics
    # as scanner.book.paper_account), but the closed trade ledger is unchanged.
    # Its historical daily/weekly chronology cannot be reconstructed from the
    # current aggregate alone. Do not credit it twice when the row settles.
    opened = [r for r in rows if r["status"] == "OPEN"]
    shown = opened + [r for r in rows if r["status"] != "OPEN"][:max(0,30-len(opened))]
    banked = sum(r["open_realized_r"] for r in opened if numeric(r["open_realized_r"]))
    closed_balance = bal
    bal += banked * per
    b = board(done); wins = sum(r["auto_r"] > 0 for r in done); start = B.PAPER_BALANCE; n = lambda s: sum(r["status"] == s for r in rows)
    log = [{"id": f"auto-{x['id']}", "t": iso(x["t"]), "agent": "head", "status": "ok", "note": "Auto: " + x["text"]} for x in B.rows(S.db, "SELECT id,t,kind,text FROM scanner_log ORDER BY id DESC LIMIT 25")] if private else []
    return {"signals": [{**r, "verdict": "HAZWAY AUTO", "outcome": None, "raw_council": None} for r in shown],
            "record": {"calls": len(rows), "open": n("OPEN"), "closed": len(done), "unresolved_closed": len(rows)-len(opened)-len(done), "tp2": sum(r["status"]=="TP2" for r in done), "be": 0, "sl": sum(r["status"]=="SL" for r in done), "win_rate": round(wins / len(done), 3) if done else None, "total_R": round(sum(r["auto_r"] for r in done), 1), "since": iso(H.FRESH),
                       "by_strategy": [{"strategy": a["agent"], "calls": a["trades"], "R": round(a["r"], 1), "wins": a["wins"]} for a in b]},
            "paper": {"start": start, "balance": round(bal, 2), "pnl": round(bal - start, 2), "pct": round((bal / start - 1) * 100, 2), "today": made(midnight), "week": made(now - 7 * 86400), "max_dd_pct": round(dd * 100, 2),
                      "closed_balance": round(closed_balance, 2), "open_realized_gbp": round(banked * per, 2),
                      "scope": "All active Auto positions plus up to 2,000 closed rows opened or settled since fresh start, modeled fixed GBP per R; balance includes banked open partials. Daily/weekly and drawdown track closed trades only; not live broker equity.",
                      "trades": ledger[-200:], "by_id": {x["id"]: x["gbp"] for x in ledger}},
            "leaderboard": {"rows": [{"strategy": a["agent"], "total_R": a["r"], "trades": a["trades"], "win_rate": a["win_rate"]} for a in b]}, "stats": {"total": len(shown), "buys": sum(r["side"] == "BUY" for r in shown), "sells": sum(r["side"] == "SELL" for r in shown), "avg_score": None}, "auto_log": log}


def review(S, now=None):
    """This week, strategy by strategy, against the Lab's own test of each."""
    now = now or dt.datetime.now(UTC); local = now.astimezone(UK); monday = (local - dt.timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0); rows = [r for r in trades(S) if city_desk._settled(r)]; sc = getattr(S, "SCANNER", None)
    try: expect = {x["name"]: x for x in H.check(S.db, sc.expected())["strategies"]} if sc else {}
    except Exception: expect = {}
    names = [n for n, x in expect.items() if x["now"]] + [n for n in dict.fromkeys(r["setup"] for r in rows)]; out = []
    for n in dict.fromkeys(name(x) for x in names):
        mine = [r for r in rows if r["auto_name"] == n]; wk = [r for r in mine if r["closed_at"] >= monday.timestamp()]; R = sum(r["auto_r"] for r in mine); x = expect.get(n); k = len(mine)
        test = f" The test made {x['exp']:+.2f}R." if x else " It has no test result to compare with."
        v = ("wait", f"{k} of {H.EARLY} trades needed before judging it.") if k < H.EARLY else ("flag" if R < 0 or (x and x["verdict"] == "worse") else "ok", f"Averaging {R / k:+.2f}R a trade.{test}")
        out.append({"name": n, "week_trades": len(wk), "week_R": round(sum(r["auto_r"] for r in wk), 1), "trades": k, "R": round(R, 1), "state": v[0], "verdict": v[1]})
    lost = [{"name": f"{r['symbol']} {r['auto_name']}", "side": r["side"], "at": iso(r["closed_at"]), "rating": None, "minutes": round((r["closed_at"] - r["opened"]) / 60)} for r in rows if r["auto_r"] < 0 and r["closed_at"] >= monday.timestamp()]
    return {"week_from": monday.date().isoformat(), "rows": out, "losses": lost}
