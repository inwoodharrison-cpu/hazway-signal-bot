"""Follows every setup the scanner found, taken or not, so skipped trades can be judged. Paper research only."""
import json
import time
from strong_policy import confirmed_at, closed_minutes

SPREAD = 0.25
HORIZON = 24 * 3600

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS skipped_setups(
        key TEXT PRIMARY KEY, confirmed_at INTEGER NOT NULL, strat TEXT NOT NULL, tf TEXT NOT NULL, side TEXT NOT NULL,
        entry REAL NOT NULL, sl REAL NOT NULL, tp1 REAL NOT NULL, tp2 REAL NOT NULL,
        reason TEXT, status TEXT NOT NULL DEFAULT 'watching', r REAL)""")

def key(sig):
    return json.dumps([sig.get("strat"), int(sig["time"]), sig["side"]], separators=(",", ":"))

def detected(con, signals):
    schema(con)
    for s in signals:
        con.execute("""INSERT OR IGNORE INTO skipped_setups(key,confirmed_at,strat,tf,side,entry,sl,tp1,tp2) VALUES(?,?,?,?,?,?,?,?,?)""",
                    (key(s), confirmed_at(s), s["strat"], str(s["tf"]), s["side"], s["entry"], s["sl"], s["tp1"], s["tp2"]))

def reason(con, sig, why):
    if not sig.get("strat") or sig.get("time") is None: return
    schema(con)
    con.execute("UPDATE skipped_setups SET reason=? WHERE key=?", (str(why)[:240], key(sig)))

def outcome(row, minutes, now):
    """(status, R after spread) or None while unresolved. Stop is assumed first when a minute hits both."""
    start = row["confirmed_at"]
    buy = row["side"] == "BUY"; s = 1 if buy else -1
    e, sl, t1, t2 = row["entry"], row["sl"], row["tp1"], row["tp2"]
    risk = s * (e - sl)
    if risk <= 0: return ("unknown", None)
    cost = SPREAD / risk
    bars = [b for b in closed_minutes(minutes, now) if start <= b["time"] < start + HORIZON]
    if not bars or bars[0]["time"] > start:
        return ("unknown", None) if now - start > HORIZON else None
    half = False; stop = sl; r1 = s * (t1 - e) / risk; r2 = s * (t2 - e) / risk
    for b in bars:
        worst, best = (b["low"], b["high"]) if buy else (b["high"], b["low"])
        if s * (worst - stop) <= 0:
            return ("BE", round(.5 * r1 - cost, 2)) if half else ("SL", round(-1 - cost, 2))
        if s * (best - t2) >= 0: return ("TP2", round(.5 * r1 + .5 * r2 - cost, 2))
        if not half and s * (best - t1) >= 0: half = True; stop = e
    return ("expired", None) if now - start > HORIZON else None

def advance(con, minutes, now):
    schema(con)
    cur = con.execute("SELECT key,confirmed_at,side,entry,sl,tp1,tp2 FROM skipped_setups WHERE status='watching'")
    cols = [x[0] for x in cur.description]
    for raw in cur.fetchall():
        row = dict(zip(cols, raw))
        out = outcome(row, minutes, now)
        if out: con.execute("UPDATE skipped_setups SET status=?, r=? WHERE key=?", (out[0], out[1], row["key"]))

def report(con, now=None):
    schema(con)
    now = now or time.time()
    taken = set()
    for (raw,) in con.execute("SELECT raw FROM signals"):
        try:
            d = json.loads(raw or "{}")
            strat = d.get("strat") or (d.get("strategy_direct") or {}).get("strategy")
            if strat: taken.add(key({**d, "strat": strat}))
        except (ValueError, TypeError, KeyError): pass
    council = {}
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone():
        for cid, ev in con.execute("SELECT case_id, evidence FROM desk_cases WHERE confirmed_at>?", (int(now) - 45 * 86400,)):
            try:
                d = json.loads(ev)
                if d.get("decision") != "TAKE":
                    why = ((d.get("signal") or {}).get("strong_review") or {}).get("reasons") or []
                    council[cid] = "; ".join(why) or "the team voted no"
            except (ValueError, TypeError): pass
    rows = []
    for k, t, strat, tf, side, entry, why, status, r in con.execute(
            "SELECT key,confirmed_at,strat,tf,side,entry,reason,status,r FROM skipped_setups ORDER BY confirmed_at DESC LIMIT 500"):
        was = k in taken
        cid = json.dumps([strat, t, side], separators=(",", ":"))
        rows.append(dict(time=t, strategy=strat, tf=tf, side=side, entry=entry, taken=was, status=status, r=r,
                         reason=None if was else why or council.get(cid) or "held at the final checks"))
    def total(xs):
        done = [x["r"] for x in xs if x["r"] is not None]
        return dict(setups=len(xs), finished=len(done), won=sum(v > 0 for v in done), lost=sum(v <= 0 for v in done), r=round(sum(done), 1))
    return dict(taken=total([x for x in rows if x["taken"]]), skipped=total([x for x in rows if not x["taken"]]), rows=rows[:100],
                note="Paper estimate from spot candles, after a $0.25 spread. Entry is assumed at the setup price.")
