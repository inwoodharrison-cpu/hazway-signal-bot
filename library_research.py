"""Research only: no approval, order or notification side effects."""
import json
from desk_forward import paper_result, metrics
from strong_policy import confirmed_at, MAX_SIGNAL_AGE

def detect(c, c1, now, by_session, dropped, entry_mode):
    import strategies as sg
    rows, errors = [], {}
    for name in sorted(sg.LINEUP):
        try:
            for raw in sg.signals(name, c, "market", c1):
                sig = {**raw, "strat": name, "tf": str(sg.LINEUP[name][2])}
                age = now - confirmed_at(sig)
                if not 0 <= age <= MAX_SIGNAL_AGE:
                    continue
                reason = ("benched" if name in dropped else
                          "entry_mode" if entry_mode.get(name, "market") != "market" else
                          "not_armed" if name not in (by_session.get(sg.session_of(sig["time"])) or []) else
                          "armed")
                rows.append((sig, reason))
        except Exception as exc:
            errors[name] = str(exc)[:200]
    return rows, errors

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS library_opportunities (
        strategy TEXT NOT NULL, signal_time INTEGER NOT NULL, side TEXT NOT NULL,
        observed_at REAL NOT NULL, regime TEXT, eligibility TEXT NOT NULL,
        signal TEXT NOT NULL, outcome TEXT,
        PRIMARY KEY(strategy, signal_time, side))""")

def record(con, rows, now, regime):
    schema(con)
    for sig, reason in rows:
        con.execute("""INSERT OR IGNORE INTO library_opportunities
            (strategy,signal_time,side,observed_at,regime,eligibility,signal)
            VALUES(?,?,?,?,?,?,?)""",
            (sig["strat"],int(sig["time"]),sig["side"],now,regime,reason,json.dumps(sig)))

def advance(con, minutes, now):
    schema(con)
    if not minutes:
        return
    for name, ts, side, observed, raw in con.execute(
        "SELECT strategy,signal_time,side,observed_at,signal FROM library_opportunities WHERE outcome IS NULL").fetchall():
        sig = json.loads(raw)
        result = paper_result(sig, sig, minutes, observed, now)
        if result is not None:
            con.execute("UPDATE library_opportunities SET outcome=? WHERE strategy=? AND signal_time=? AND side=?",
                        (json.dumps(result),name,ts,side))

def report(con):
    schema(con)
    groups = {}
    for name, regime, eligibility, outcome in con.execute(
        "SELECT strategy,regime,eligibility,outcome FROM library_opportunities"):
        key = (name, regime, eligibility)
        group = groups.setdefault(key, {"observed":0,"results":[]})
        group["observed"] += 1
        if outcome:
            group["results"].append(json.loads(outcome))
    return [{"strategy":k[0],"regime":k[1],"eligibility":k[2],
             "observed":v["observed"],"pending":v["observed"]-len(v["results"]),
             **metrics(v["results"])} for k,v in groups.items()]
