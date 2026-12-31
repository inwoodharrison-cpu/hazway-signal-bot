"""Five gates between an idea and an order, the paper record that proves a setup, and the approval queue.

1 AI RANKS     strong enough score, not trailing its group
2 CODE CHECKS  score recomputes, price is live, spread is known and small, retest held, stop and target make sense
3 RISK CAPS    fixed risk per trade, daily stop, open-trade and duplicate-exposure limits, across all bots
4 PAPER FIRST  real money needs paper proof, after spread, with enough trades (a strategy that passed the Lab may go first at half size). Live money also needs a net profit over the last five years; missing years are a no. Demo may trade a setup that already passed gates 1-3.
5 YOUR YES     Auto sends a demo idea that cleared the checks. With Auto off it waits for the owner. A real account still needs its own switches.
"""
import datetime as dt
import json
import math
import os
import secrets
import time
from zoneinfo import ZoneInfo

from .sources import QUOTE_FUTURE, quote_live

UK = ZoneInfo("Europe/London")
GATES = ["AI RANKS", "CODE CHECKS", "RISK CAPS", "PAPER FIRST", "YOUR YES"]
IDEA_TTL = 30 * 60
PAPER_MAX_AGE = 5 * 86400
ACK_WAIT = 120
MAX_DRIFT_R = 0.25
BRIDGE_FRESH = 30
PAPER_BALANCE = 10000.0
HALF = .5                             # size for a strategy that passed the Lab but has no live proof yet
MAGIC = {20270101: "Hazway Gold", 20261221: "Stop & Reverse", 20261220: "Straddle", 20270202: "Scanner"}
# Kraken coins trade through the weekend. Everything else (FX, metals, indices, energy, bonds) gaps on Monday.
CRYPTO = frozenset({
    "BTCUSD", "ETHUSD", "SOLUSD", "XRPUSD", "ADAUSD", "DOGEUSD", "LTCUSD", "LINKUSD", "AVAXUSD", "DOTUSD",
    "BCHUSD", "UNIUSD", "ATOMUSD", "XLMUSD", "AAVEUSD", "TRXUSD", "SUIUSD", "NEARUSD", "HBARUSD", "ETCUSD",
    "FILUSD", "ALGOUSD", "ICPUSD", "APTUSD", "ARBUSD", "OPUSD", "INJUSD", "TIAUSD", "FETUSD", "GRTUSD",
    "CRVUSD", "LDOUSD", "COMPUSD", "SNXUSD", "SANDUSD", "MANAUSD", "IMXUSD", "PEPEUSD", "SHIBUSD",
})
FRIDAY_ENTRY_HOUR = 12                 # no new non-crypto entries from Friday 12:00 Europe/London
FRIDAY_FLAT_HOUR, FRIDAY_FLAT_MIN = 20, 30     # flatten / cap close_by at Friday 20:30 Europe/London


def _num(name, default, lo, hi):
    try: v = float(os.getenv(name, str(default)))
    except ValueError: return default
    return min(hi, max(lo, v)) if math.isfinite(v) else default


def rules():
    """Hard limits. The ceilings are in code, so a mistyped setting can tighten risk but never loosen it past them."""
    return {"risk_pct": _num("SCANNER_RISK_PCT", 1, .05, 1), "daily_stop_pct": _num("SCANNER_DAILY_STOP_PCT", 2, .5, 2),
            "weekly_stop_pct": _num("WEEKLY_LOSS_LIMIT_PCT", 5, .5, 5),
            "max_open": int(_num("SCANNER_MAX_OPEN", 2, 1, 2)), "min_score": _num("SCANNER_MIN_SCORE", 70, 60, 95),
            "proof_trades": int(_num("SCANNER_PROOF_TRADES", 30, 30, 500)),
            "live": os.getenv("SCANNER_LIVE", "0") == "1", "auto_live": os.getenv("SCANNER_AUTO_LIVE", "0") == "1", "demo_before_proof": os.getenv("SCANNER_DEMO_BEFORE_PROOF", "1") == "1"}


def always_open_sym(sym, always_open=None):
    """True for Kraken crypto (always_open). FX, gold, indices and the rest shut for the weekend."""
    if always_open is True: return True
    if always_open is False: return False
    return str(sym or "").upper().replace("/", "") in CRYPTO


def london(now):
    return dt.datetime.fromtimestamp(now, UK)


def week_start(now):
    """Monday 00:00 Europe/London of the week that contains `now`."""
    t = london(now)
    return (t - dt.timedelta(days=t.weekday())).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def next_monday(now):
    """The coming Monday 00:00 Europe/London. A weekly latch set during the week expires then."""
    return (london(week_start(now)) + dt.timedelta(days=7)).timestamp()


def friday_flatten_at(now):
    """Upcoming Friday 20:30 Europe/London. If that moment has already passed, the Friday after."""
    t = london(now)
    days = (4 - t.weekday()) % 7
    flat = (t + dt.timedelta(days=days)).replace(hour=FRIDAY_FLAT_HOUR, minute=FRIDAY_FLAT_MIN, second=0, microsecond=0)
    if flat.timestamp() <= now:
        flat = flat + dt.timedelta(days=7)
    return flat.timestamp()


def cap_close_by(close_by, now, always_open=False, sym=None):
    """Non-crypto time limits never run past Friday 20:30 UK, so a trade cannot sit through the weekend gap."""
    if always_open_sym(sym, always_open):
        return close_by
    cap = friday_flatten_at(now)
    if close_by is None:
        return cap
    return min(float(close_by), cap)


def cap_hold(hold, now, always_open=False, group=None, sym=None):
    """Seconds a Lab (or other) trade may stay open. Crypto keeps its tested hold; others stop at Friday flatten."""
    if hold is None:
        hold = PAPER_MAX_AGE
    deadline = cap_close_by(now + float(hold), now, always_open or group == "CRYPTO", sym)
    return max(0.0, deadline - now)


def weekend_entry_block(now, always_open=False, sym=None):
    """Block new non-crypto entries from Friday 12:00 UK through the weekend. Crypto stays 24/7."""
    if always_open_sym(sym, always_open):
        return None
    t = london(now)
    if t.weekday() > 4 or (t.weekday() == 4 and (t.hour, t.minute) >= (FRIDAY_ENTRY_HOUR, 0)):
        return "no new non-crypto trades after Friday 12:00 UK"
    return None


def lab_trial_paused(edge):
    """A Lab trial with 10+ closed paper/demo trades and rolling expectancy at or below zero stays off demo Auto."""
    if not edge or not edge.get("ready"):
        return None
    avg = edge.get("avg")
    if avg is None or avg <= 0:
        return "Lab trial paused: rolling paper expectancy is not positive after 10 trades"
    return None


def init(db):
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS scanner_paper(id INTEGER PRIMARY KEY AUTOINCREMENT, opened REAL, sym TEXT, side TEXT, setup TEXT,
            score REAL, entry REAL, stop REAL, target REAL, rr REAL, level REAL, spread REAL, source TEXT, origin TEXT, close_by REAL, status TEXT DEFAULT 'OPEN',
            closed REAL, exit REAL, r REAL, last_bar INTEGER, live_r REAL)""")
        if "lined" not in [r[1] for r in con.execute("PRAGMA table_info(scanner_paper)")]: con.execute("ALTER TABLE scanner_paper ADD COLUMN lined INTEGER")
        if "entry_ref" not in [r[1] for r in con.execute("PRAGMA table_info(scanner_paper)")]: con.execute("ALTER TABLE scanner_paper ADD COLUMN entry_ref TEXT")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS gold_paper_entry_ref ON scanner_paper(entry_ref) WHERE origin='gold' AND entry_ref IS NOT NULL")
        for col in ("trail", "best", "lock", "manual_target", "manual_at", "partial_at", "partial_tiers", "partial_realized", "partial_be", "mark_at", "valuation_at"):                                    # trailing stop: distance, and the best price seen
            if col not in [r[1] for r in con.execute("PRAGMA table_info(scanner_paper)")]: con.execute(f"ALTER TABLE scanner_paper ADD COLUMN {col} REAL")
        if "partial_profile" not in [r[1] for r in con.execute("PRAGMA table_info(scanner_paper)")]: con.execute("ALTER TABLE scanner_paper ADD COLUMN partial_profile TEXT")
        con.execute("CREATE TABLE IF NOT EXISTS scanner_paper_manual(id INTEGER PRIMARY KEY, trade_id INTEGER, at REAL, action TEXT, target REAL, price REAL, r REAL)")
        con.execute("CREATE TABLE IF NOT EXISTS scanner_paper_partial(trade_id INTEGER,tier INTEGER,at REAL,price REAL,quote REAL,fraction REAL,r REAL,PRIMARY KEY(trade_id,tier))")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS scanner_paper_one ON scanner_paper(sym,side,setup) WHERE status='OPEN'")
        con.execute("""CREATE TABLE IF NOT EXISTS scanner_ideas(id TEXT PRIMARY KEY, created REAL, expires REAL, origin TEXT, sym TEXT, side TEXT,
            setup TEXT, score REAL, plan TEXT, kind TEXT, state TEXT, reason TEXT, decided REAL, decided_by TEXT, sent REAL, ticket TEXT, fill TEXT, ref TEXT, account TEXT)""")
        idea_cols = [r[1] for r in con.execute("PRAGMA table_info(scanner_ideas)")]
        if "send_bid" not in idea_cols: con.execute("ALTER TABLE scanner_ideas ADD COLUMN send_bid REAL")
        if "send_ask" not in idea_cols: con.execute("ALTER TABLE scanner_ideas ADD COLUMN send_ask REAL")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS scanner_ideas_ref ON scanner_ideas(ref)")
        con.execute("CREATE TABLE IF NOT EXISTS scanner_log(id INTEGER PRIMARY KEY AUTOINCREMENT, t REAL, kind TEXT, text TEXT)")
        con.execute("""CREATE TABLE IF NOT EXISTS scanner_deals(account TEXT, ticket TEXT, pos TEXT, entry INTEGER, t REAL, sym TEXT, side TEXT, lots REAL, price REAL,
            net REAL, magic INTEGER, reason INTEGER, comment TEXT, PRIMARY KEY(account,ticket))""")
        con.execute("""CREATE TABLE IF NOT EXISTS scanner_rejects(day TEXT, origin TEXT, sym TEXT, side TEXT, setup TEXT, gate INTEGER, why TEXT, t REAL, seen INTEGER,
            PRIMARY KEY(day,origin,sym,side,setup))""")
        con.execute("CREATE TABLE IF NOT EXISTS scanner_replays(date TEXT PRIMARY KEY, made REAL, data BLOB)")
        con.execute("CREATE TABLE IF NOT EXISTS scanner_scans(ts INTEGER PRIMARY KEY, bull INTEGER, bear INTEGER, n INTEGER, ms REAL, top TEXT)")


def rows(db, sql, args=()):
    with db() as con:
        cur = con.execute(sql, args)
        names = [c[0] for c in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]


def log_checks(db, day, verdicts, now):
    """One line a day for each market and direction: the furthest check it reached and why it stopped there. Gate 6 means it cleared all five."""
    out = [(day, v["origin"], v["sym"], v["side"], v.get("setup") or "", 6 if v["verdict"]["pass"] else v["verdict"]["gate"], str(v["verdict"]["why"])[:120], now) for v in verdicts]
    with db() as con:
        con.executemany("""INSERT INTO scanner_rejects VALUES(?,?,?,?,?,?,?,?,1) ON CONFLICT(day,origin,sym,side,setup) DO UPDATE SET seen=seen+1,
            why=CASE WHEN excluded.gate>gate THEN excluded.why ELSE why END, t=CASE WHEN excluded.gate>gate THEN excluded.t ELSE t END, gate=MAX(gate,excluded.gate)""", out)
        con.execute("DELETE FROM scanner_rejects WHERE t<?", (now - 30 * 86400,))


def checks(db, day):
    """How many ideas got past each check today, what stopped the most, and the ones that came closest."""
    got = rows(db, "SELECT * FROM scanner_rejects WHERE day=? ORDER BY gate DESC,t DESC", (day,)); why = {}
    for x in got:
        if x["gate"] < 6: k = (x["gate"], ("same bet as a stronger market" if x["gate"] == 1 else "same bet as an open trade") if x["why"].startswith("same bet") else x["why"]); why[k] = why.get(k, 0) + 1
    return {"day": day, "n": len(got), "past": [sum(x["gate"] > g for x in got) for g in range(1, 6)], "why": [[g, w, n] for (g, w), n in sorted(why.items(), key=lambda x: -x[1])[:8]],
            "close": [{"s": x["sym"], "side": x["side"], "gate": x["gate"], "why": x["why"], "t": x["t"], "setup": x["setup"]} for x in got if x["gate"] > 1][:25]}


def note(db, kind, text, now=None):
    """The activity feed: what the software did, in plain words."""
    with db() as con:
        con.execute("INSERT INTO scanner_log(t,kind,text) VALUES(?,?,?)", (now or time.time(), kind, str(text)[:220]))
        con.execute("DELETE FROM scanner_log WHERE id<(SELECT MAX(id) FROM scanner_log)-400")


# ── paper trades ──────────────────────────────────────────────
def paper_entry_block(con, sym, now):
    """Shared paper-entry guard; caller holds the SQLite write lock when committing a fill."""
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('settings','scanner_paper','signals')")}
    if "settings" in tables:
        settings = dict(con.execute("SELECT k,v FROM settings WHERE k IN ('go_live','scanner_paused','scanner_gold_mode')").fetchall())
        try:
            state = json.loads(settings.get("go_live", "{}"))
            if not isinstance(state, dict): return "risk state unavailable"
            if state.get("killed"): return "kill switch is on"
            if float(state.get("weekly_until") or 0) > now: return "weekly stop reached"
        except (TypeError, ValueError): return "risk state unavailable"
        if settings.get("scanner_paused") == "1": return "scanner is paused"
        if settings.get("scanner_gold_mode") == "1" and sym != "XAUUSD": return "Gold mode is on"
    R = rules()
    if "scanner_paper" in tables:
        per = PAPER_BALANCE * R["risk_pct"] / 100
        closed_r, open_r = con.execute("SELECT COALESCE(SUM(CASE WHEN status!='OPEN' THEN r END),0), COALESCE(SUM(CASE WHEN status='OPEN' THEN live_r END),0) FROM scanner_paper").fetchone()
        equity = PAPER_BALANCE + (closed_r + open_r) * per
        day = london(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        for cut, limit, label in ((day, R["daily_stop_pct"], "daily"), (week_start(now), R["weekly_stop_pct"], "weekly")):
            prior = con.execute("SELECT COALESCE(SUM(r),0) FROM scanner_paper WHERE status!='OPEN' AND closed<?", (cut,)).fetchone()[0]
            base = PAPER_BALANCE + prior * per
            if not math.isfinite(equity) or not math.isfinite(base) or base <= 0: return "paper risk state unavailable"
            if (equity - base) / base * 100 <= -limit: return f"paper {label} stop reached"
    # Count both books under the same write lock, including partial runners.
    total = 0
    if "scanner_paper" in tables:
        total += con.execute("SELECT COUNT(*) FROM scanner_paper WHERE status='OPEN'").fetchone()[0]
        if con.execute("SELECT 1 FROM scanner_paper WHERE status='OPEN' AND sym=? LIMIT 1", (sym,)).fetchone():
            return "a gold trade is already open" if sym == "XAUUSD" else "market already open"
    if "signals" in tables:
        total += con.execute("SELECT COUNT(*) FROM signals WHERE status IN ('OPEN','TP1')").fetchone()[0]
    if total >= R["max_open"]: return "too many open trades"
    if sym == "XAUUSD":
        count = 0
        if "scanner_paper" in tables:
            count += con.execute("SELECT COUNT(*) FROM scanner_paper WHERE status='OPEN' AND sym='XAUUSD'").fetchone()[0]
        if "signals" in tables:
            count += con.execute("SELECT COUNT(*) FROM signals WHERE status IN ('OPEN','TP1') AND UPPER(REPLACE(symbol,'/','')) IN ('XAUUSD','GOLD')").fetchone()[0]
        if count >= GOLD_MAX_OPEN: return "a gold trade is already open"
    return None


def open_paper(db, card, now, *, return_record=False):
    """Record a checked OANDA paper entry, only while the shared risk and exposure gates are clear."""
    if card.get("source") != "oanda": return False
    p = card.get("plan") or {}
    try:
        entry, stop = float(p["entry"]), float(p["stop"])
    except (KeyError, ValueError, TypeError, OverflowError):
        return False
    if not (math.isfinite(entry) and math.isfinite(stop) and min(entry, stop) > 0): return False
    if not ((card.get("side") == "BUY" and stop < entry) or
            (card.get("side") == "SELL" and stop > entry)): return False
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if paper_entry_block(con, card["sym"], now): return False
        if con.execute("SELECT 1 FROM scanner_paper WHERE sym=? AND side=? AND setup=? AND (status='OPEN' OR closed>?)", (card["sym"], card["side"], p["tag"], now - 4 * 3600)).fetchone():
            return False
        close_by = cap_close_by(p.get("close_by") or (now + PAPER_MAX_AGE), now, card.get("always_open"), card["sym"])
        cur = con.execute("INSERT OR IGNORE INTO scanner_paper(opened,sym,side,setup,score,entry,stop,target,rr,level,spread,source,origin,close_by,last_bar,lined,entry_ref,live_r) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)",
                          (now, card["sym"], card["side"], p["tag"], card["strength"], p["entry"], p["stop"], p["target"], p["rr"], p["level"], card["spread"], card["source"], card["origin"], close_by, int(now), card.get("lined"), card.get("ref") if card["origin"]=="gold" else None))
        if cur.rowcount == 1 and p.get("trail"): con.execute("UPDATE scanner_paper SET trail=?,best=? WHERE id=?", (p["trail"], p["entry"], cur.lastrowid))
        if cur.rowcount == 1 and p.get("lock"): con.execute("UPDATE scanner_paper SET lock=?,best=? WHERE id=?", (p["lock"], p["entry"], cur.lastrowid))
        if cur.rowcount == 1 and card["sym"]=="XAUUSD" and card["origin"]=="gold":
            con.execute("UPDATE scanner_paper SET partial_at=?,partial_tiers=0,partial_realized=0,partial_be=1,partial_profile=?,manual_at=? WHERE id=?",(now,GOLD_PARTIAL_PROFILE,now,cur.lastrowid))
            con.execute("INSERT INTO scanner_paper_manual(trade_id,at,action,price) VALUES(?,?,?,?)",(cur.lastrowid,now,"gold_default_partials_be",entry))
        if cur.rowcount == 1 and return_record:
            stored = con.execute("SELECT * FROM scanner_paper WHERE id=?", (cur.lastrowid,))
            return dict(zip([d[0] for d in stored.description], stored.fetchone()))
        return cur.rowcount == 1


# The owner's gold exits (28 Dec 2026). A gold pip is $0.10.
GOLD_MAX_OPEN = 1          # gold trades open at once (the owner said one, at most two)
GOLD_CAP = 35.0            # the target is never further than 350 pips
GOLD_LOCK = 8.0            # once a trade is 80 pips up...
GOLD_BEHIND = 3.0          # ...the stop follows 30 pips behind the best price
# Tested on five years of gold the cap and lock made +3R over 712 trades, against +98R for each rule's own exits (one trade at a time),
# so they stay off until the owner says to switch them on.
GOLD_OWNER_EXITS = False


def cap_gold(p, side):
    """Put the owner's target cap and profit lock on a gold plan."""
    if not GOLD_OWNER_EXITS or p.get("lock"): return p
    s = 1 if side == "BUY" else -1; risk = abs(p["entry"] - p["stop"])
    if not risk: return p
    far = min(abs(p["target"] - p["entry"]), GOLD_CAP)
    p.update(target=p["entry"] + s * far, rr=far / risk, lock=GOLD_BEHIND, target_why="capped at 350 pips; stop follows 30 pips behind after 80")
    return p


def open_ended(t):
    """True when a trade has no real profit target: it leaves on a trailing stop, a time or a trend change. The far price
    such a trade carries (10 or 20 times the risk) is only there because an MT5 order wants one, so it is never shown."""
    if t.get("partial_at") is not None: return True
    if t.get("manual_target") is not None: return False
    if t.get("lock"): return False                              # capped, so the target is real
    return bool(t.get("trail")) or float(t.get("rr") or 0) >= 10


PARTIAL_FRACTIONS_OLD=(.4,.4,.2)          # trades already running on the first plan keep it
PARTIAL_FRACTIONS=(.25,.25,.25,.25)       # the gold ladder: TP1 to TP4 at 1R, 2R, 3R, 4R, a quarter each, stop to entry after TP1, closed at TP4
GOLD_PARTIAL_PROFILE_OLD="gold-40-40-20-be-v1"
GOLD_PARTIAL_PROFILE="gold-25x4-be-v1"
GOLD_RUN_PROFILE="gold-40-run-trail-v1"   # TP1 taken (40%), the other 60% has no target and runs on its trailing stop
def fractions(t):
    pr=t.get("partial_profile")
    return PARTIAL_FRACTIONS if pr==GOLD_PARTIAL_PROFILE else (.4,.6) if pr==GOLD_RUN_PROFILE else PARTIAL_FRACTIONS_OLD
def n_tiers(t):
    """How many tiers have a price. A run-on-trail trade has only TP1; the rest is closed by its stop."""
    return 1 if t.get("partial_profile")==GOLD_RUN_PROFILE else len(fractions(t))
GOLD_CURRENT_PAPER_ID=6
GOLD_CURRENT_PAPER_OPENED=1798421465.1483557

def partial_info(t):
    count=int(t.get("partial_tiers") or 0)
    s=1 if t["side"]=="BUY" else -1
    risk=abs(t["entry"]-t["stop"])
    fr=fractions(t)
    return {"tiers":count,"remaining":round(1-sum(fr[:count]),8),
            "realized_r":t.get("partial_realized") or 0,
            "targets":[{"r":i+1,"fraction":f,"price":t["entry"]+s*risk*(i+1),"filled":i<count} for i,f in enumerate(fr) if i<n_tiers(t)]}

def weighted_r(t, raw):
    info=partial_info(t)
    return info["realized_r"] + info["remaining"]*raw

def target_now(t):
    return t["manual_target"] if t.get("manual_target") is not None else t["target"]


def exit_plan(t):
    """Describe the stored paper exit settings without changing their behavior."""
    trail = t.get("trail") or 0
    mode = "partials" if t.get("partial_at") is not None else "fixed" if not open_ended(t) else ("trailing" if trail else "time_or_rule")
    return {"mode": mode, "trail_distance": trail or None,
            "close_by": t.get("close_by") or t["opened"] + PAPER_MAX_AGE,
            "profit_lock": t.get("lock") or None, "manual": t.get("manual_at") is not None,
            "partial": {**partial_info(t),"be_after_tp1":bool(t.get("partial_be")),"profile":t.get("partial_profile") or "owner-override"} if t.get("partial_at") is not None else None}


def paper_entry_alert(t, digits):
    """Describe the exit contract that was actually committed, not the candidate."""
    plan = exit_plan(t)
    fmt = lambda x: f"{x:.{digits}f}"
    partial = plan["partial"]
    if partial:
        targets = [f"TP{i} {fmt(q['price'])} ({q['fraction']:.0%})" for i, q in enumerate(partial["targets"], 1)]
        if partial["be_after_tp1"]: targets.append("BE after TP1")
        if plan["trail_distance"]: targets.append(f"Trail {fmt(plan['trail_distance'])}")
        target = " | ".join(targets)
    elif plan["mode"]=="fixed":
        target = f"TP {fmt(target_now(t))}"
    elif plan["mode"]=="trailing":
        target = f"No fixed TP; trailing exit {fmt(plan['trail_distance'])}"
    else:
        target = "No fixed TP; time or rule exit"
    return f"{t['setup']} | Entry {fmt(t['entry'])} | SL {fmt(t['stop'])} | {target}"


TRAIL100_KEY = "gold_open_trail_100pips_20261229"
TRAIL100_V2_KEY = "gold_open_trail_100pips_partials_20261229"


def trail_open_gold_once(db, pips=100.0):
    """The owner (29 Dec 2026): the open gold paper trade has no final target, so leave it running and let its stop follow 100 pips
    (10.00 on gold) behind the best price until it is stopped out. Runs once; touches only open gold H4 pullback trades without a partial plan."""
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        if con.execute("SELECT 1 FROM settings WHERE k=?", (TRAIL100_KEY,)).fetchone(): return 0
        con.execute("INSERT INTO settings(k,v) VALUES(?,?)", (TRAIL100_KEY, json.dumps(time.time())))
        n = con.execute("UPDATE scanner_paper SET trail=? WHERE status='OPEN' AND sym='XAUUSD' AND setup='Gold H4 pullback' AND partial_at IS NULL AND manual_target IS NULL AND (trail IS NULL OR trail>?)", (pips * 0.10, pips * 0.10)).rowcount
    print("GOLD_OPEN_TRAIL_100PIPS trades", n, flush=True)
    return n


def trail_open_gold_partials_once(db, pips=100.0):
    """The first run of the 100-pip trail skipped the open gold trade because it already had the first partial plan, so its stop and
    targets never changed. Here it is: an open gold H4 pullback trade that is on an earlier partial plan keeps the tier it has already
    taken, loses the far targets (TP2 and up are multiples of a stop that is 440 pips wide) and trails 100 pips behind. Runs once."""
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        if con.execute("SELECT 1 FROM settings WHERE k=?", (TRAIL100_V2_KEY,)).fetchone(): return 0
        con.execute("INSERT INTO settings(k,v) VALUES(?,?)", (TRAIL100_V2_KEY, json.dumps(time.time())))
        n = con.execute("UPDATE scanner_paper SET trail=?,partial_profile=? WHERE status='OPEN' AND sym='XAUUSD' AND setup='Gold H4 pullback' AND partial_at IS NOT NULL AND COALESCE(partial_tiers,0)>=1 AND COALESCE(partial_profile,'')!=?", (pips * 0.10, GOLD_RUN_PROFILE, GOLD_PARTIAL_PROFILE)).rowcount
    print("GOLD_OPEN_TRAIL_100PIPS_PARTIALS trades", n, flush=True)
    return n


PAPER_RESET_KEY = "paper_reset_20261228"


def reset_paper_once(db):
    """The owner asked for the paper account to start again at £10,000 under the new gold rules: no open trades, no results,
    an empty log. It runs once. The old rows are set aside in *_before_20261228 tables, where nothing reads them."""
    with db() as con:
        if con.execute("SELECT 1 FROM settings WHERE k=?", (PAPER_RESET_KEY,)).fetchone(): return False
        for table in ("scanner_paper", "scanner_log"):
            con.execute(f"CREATE TABLE IF NOT EXISTS {table}_before_20261228 AS SELECT * FROM {table}")
            con.execute(f"DELETE FROM {table}")
        con.execute("INSERT INTO settings(k,v) VALUES(?,?)", (PAPER_RESET_KEY, json.dumps(time.time())))
    print("PAPER_RESET done, start", PAPER_BALANCE, flush=True)
    return True


def stop_now(t):
    """Where a paper trade's stop sits now: the planned stop, or closer once a trailing stop has followed price."""
    s = 1 if t["side"] == "BUY" else -1; stop = t["stop"]; tighter = max if s > 0 else min
    if t.get("partial_be") and (t.get("partial_tiers") or 0)>=1: stop=tighter(stop,t["entry"])
    if t.get("best") is None: return stop
    if t.get("trail"): stop = tighter(stop, t["best"] - s * t["trail"])
    if t.get("lock") and s * (t["best"] - t["entry"]) >= GOLD_LOCK: stop = tighter(stop, t["best"] - s * t["lock"])
    return stop


def paper_quote(t, q, now, rest_age=300, future=QUOTE_FUTURE):
    """Two-sided executable paper mark, no earlier than recorded evidence.

    mark_at is the chronology watermark separate from last_bar: after a
    tranche last_bar may skip a mixed-time candle, but an intervening fresh
    quote can still exit the runner. valuation_at is separate and only
    advances when a quote actually revalues live_r; never infer a historical
    valuation time from a completed candle or manual action.
    """
    try:
        bid, ask, at = q["bid"], q["ask"], q["ts"]
        if not all(isinstance(v, (float, int)) and not isinstance(v, bool) and math.isfinite(v) for v in (bid, ask, at)):
            return False
        return (0 < bid <= ask and -future <= now-at <= rest_age
                and at >= max(t["opened"], t.get("mark_at") or t["opened"])
                and quote_live(q, now, rest_age))
    except (TypeError, KeyError, ValueError, OverflowError):
        return False


def _gold_gap(expected, upto, span):
    """First absent bucket containing any scheduled trading minute.

    A native M15 bucket can straddle opening or closing; require evidence if
    even one constituent minute was open. Stop at the first unknown bucket.
    """
    from agent_market_data import scheduled_closed
    for at in range(expected, upto, span):
        if any(not scheduled_closed(m, "oanda") for m in range(at, at+span, 60)):
            return at
    return None


def paper_step(t, bars15, quote, now, *, bar_seconds=900, executable_bars=False, require_contiguous=False):
    """Advance one open paper trade. Returns (status, exit, r, last_bar, live_r).

    Candles are mid prices, so half the entry spread is charged on the way out. If one candle touches both the stop and the
    target, the stop is counted. A gap through the stop is filled at the worse open. The candle a trade opened in is not used,
    because part of it happened before the entry; the live price covers that stretch on the paper mark loop.
    """
    s = 1 if t["side"] == "BUY" else -1
    risk, half = abs(t["entry"] - t["stop"]), 0 if executable_bars else (t["spread"] or 0) / 2
    r_at = lambda px: s * (px - t["entry"]) / risk
    deadline = t.get("close_by") or t["opened"] + PAPER_MAX_AGE
    last = t["last_bar"] or int(t["opened"])
    stop = stop_now(t)
    expected = int(math.ceil(max(last, t["opened"]) / bar_seconds) * bar_seconds)
    t.pop("paper_gap_at", None)

    def hold(at):
        t["paper_gap_at"] = at
        # Keep the last confirmed cursor, mark and trailing state. A later
        # quote cannot prove which stop or target the missing candle hit first.
        return "OPEN", None, None, last, t["live_r"]

    def follow(price):                                             # moves t["best"]; track_paper saves it
        nonlocal stop
        if not t.get("trail") and not t.get("lock"): return
        t["best"] = price if t.get("best") is None else (max(t["best"], price) if s > 0 else min(t["best"], price))
        stop = stop_now(t)

    for b in bars15:
        target = target_now(t) if t.get("manual_at") is None or b[0] >= t["manual_at"] else t["target"]
        if t.get("partial_at") is not None and b[0]>=t["partial_at"]: target=s*math.inf
        if b[0] < last or b[0] < t["opened"] or b[0]+bar_seconds>now: continue
        if require_contiguous:
            gap = _gold_gap(expected, int(b[0]), bar_seconds)
            if gap is not None: return hold(gap)
        t["mark_at"] = max(t.get("mark_at") or t["opened"], b[0] + bar_seconds)
        o, worst, best = b[1] - s * half, (b[3] if s > 0 else b[2]) - s * half, (b[2] if s > 0 else b[3]) - s * half
        if b[0] >= deadline:
            # After a missed deadline only the first executable open is known.
            if s * (o - stop) <= 0:
                return "STOP", o, r_at(o), b[0], r_at(o)
            if s * (o - target) >= 0:
                return "TARGET", target, r_at(target), b[0], r_at(target)
            return "TIME", o, r_at(o), b[0], r_at(o)
        if s * (worst - stop) <= 0:
            px = o if s * (o - stop) < 0 else stop
            return "STOP", px, r_at(px), b[0] + bar_seconds, r_at(px)
        if s * (best - target) >= 0: return "TARGET", target, r_at(target), b[0] + bar_seconds, r_at(target)
        follow(best); last = b[0] + bar_seconds
        expected = int(last)
    if require_contiguous:
        # REST refresh can legitimately lag a close by SETTLE seconds.
        from .sources import SETTLE
        gap = _gold_gap(expected, int((now-SETTLE)//bar_seconds)*bar_seconds, bar_seconds)
        if gap is not None: return hold(gap)
    live = t["live_r"]
    if paper_quote(t, quote, now):
        t["mark_at"] = quote["ts"]
        t["valuation_at"] = quote["ts"]
        target = s*math.inf if t.get("partial_at") is not None else target_now(t)
        px = quote["bid"] if s > 0 else quote["ask"]; live = r_at(px)
        if s * (px - stop) <= 0: return "STOP", px, live, last, live
        if s * (px - target) >= 0: return "TARGET", target, r_at(target), last, r_at(target)
        if now >= deadline and quote["ts"] >= deadline: return "TIME", px, live, last, live
        follow(px)
    return "OPEN", None, None, last, live


def paper_market_step(t,m,quote,now):
    sides=getattr(m,"replay_bars",None)
    if sides is not None:
        return paper_step(t,sides.get(t["side"],[]),quote,now,bar_seconds=m.replay_step,executable_bars=True)
    return paper_step(t,m.bars.get(15) or [],quote,now,
                      require_contiguous=t.get("sym")=="XAUUSD" and m.source=="oanda")


def track_paper(db, markets, now):
    closed = []
    for t in rows(db, "SELECT * FROM scanner_paper WHERE status='OPEN'"):
        m = markets.get(t["sym"])
        if not m or m.source != t["source"]: continue          # never settle a trade on another provider's prices
        if t.get("partial_at") is not None:
            done=track_partial(db,t["id"],m,now)
            if done: closed.append(done)
            continue
        st, px, r, last, live = paper_market_step(t,m,m.quote,now)
        with db() as con:
            if st == "OPEN": con.execute("UPDATE scanner_paper SET last_bar=?,live_r=?,best=?,mark_at=?,valuation_at=? WHERE id=? AND status='OPEN'", (last, live, t.get("best"), t.get("mark_at"), t.get("valuation_at"), t["id"]))
            else:
                con.execute("UPDATE scanner_paper SET status=?,exit=?,r=?,closed=?,last_bar=?,live_r=?,mark_at=? WHERE id=? AND status='OPEN'", (st, px, r, now, last, r, t.get("mark_at"), t["id"]))
                closed.append({**t, "status": st, "r": r})
        if st=="OPEN" and t.get("paper_gap_at") is None and is_current_gold_paper(t):
            # User explicitly authorized this exact current paper trade. Retry
            # on a fresh mark if the feed is unavailable; never backfill tiers.
            try: manual_paper(db, markets, now, t["id"], "partials_be_migration")
            except ValueError: pass
    return closed


def track_partial(db, trade_id, market, now):
    """Trade-specific, committed tranches; only fresh executable quotes fill TP.
    Completed bars may still close the existing stop/time rule first. A gap
    through a tier fills at the tier limit, never the better quote.
    """
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        cur=con.execute("SELECT * FROM scanner_paper WHERE id=? AND status='OPEN' AND partial_at IS NOT NULL",(trade_id,))
        row=cur.fetchone()
        if not row: return None
        t=dict(zip([d[0] for d in cur.description],row))
        if market.source!=t["source"]: return None
        q=market.quote
        info=partial_info(t); fr=fractions(t)
        realized, count, remaining=info["realized_r"],info["tiers"],info["remaining"]
        raw=(t["live_r"]-realized)/remaining if t["live_r"] is not None and remaining else 0
        # paper_step tracks best in its input; use a single mutable trial.
        trial={**t,"live_r":raw}
        qok=paper_quote(t,q,now,15,2) and q["ts"]>t["partial_at"]
        st,px,r,last,live=paper_market_step(trial,market,q if qok else None,now)
        if st!="OPEN":
            total=realized+remaining*r
            con.execute("UPDATE scanner_paper SET status=?,exit=?,closed=?,r=?,live_r=?,last_bar=?,mark_at=? WHERE id=? AND status='OPEN'",(st,px,now,total,total,last,trial.get("mark_at"),trade_id))
            return {**t,"status":st,"r":total}
        s=1 if t["side"]=="BUY" else -1
        risk=abs(t["entry"]-t["stop"])
        if qok and trial.get("paper_gap_at") is None and paper_quote(trial,q,now,15,2) and risk>0:
            price=q["bid"] if s>0 else q["ask"]
            while count<n_tiers(t) and s*(price-t["entry"])/risk>=count+1:
                tier=count+1
                part=fr[count]
                fill=t["entry"]+s*risk*tier
                realized+=part*tier
                con.execute("INSERT INTO scanner_paper_partial(trade_id,tier,at,price,quote,fraction,r) VALUES(?,?,?,?,?,?,?)",(trade_id,tier,now,fill,price,part,part*tier))
                count+=1
                # Do not replay the mixed-time candle after a real-time tranche.
                step=getattr(market,"replay_step",900)
                last=max(last,math.ceil(now/step)*step)
            if count==len(fr):
                con.execute("UPDATE scanner_paper SET partial_tiers=?,partial_realized=?,status='TARGET',exit=?,closed=?,r=?,live_r=?,last_bar=?,mark_at=? WHERE id=? AND status='OPEN'",(count,realized,t["entry"]+s*count*risk,now,realized,realized,last,trial.get("mark_at"),trade_id))
                return {**t,"status":"TARGET","r":realized}
        weighted=realized+round(1-sum(fr[:count]),8)*live
        con.execute("UPDATE scanner_paper SET partial_tiers=?,partial_realized=?,last_bar=?,live_r=?,best=?,mark_at=?,valuation_at=? WHERE id=? AND status='OPEN'",(count,realized,last,weighted,trial.get("best"),trial.get("mark_at"),trial.get("valuation_at"),trade_id))
        return None


def is_current_gold_paper(t):
    return (t.get("id")==GOLD_CURRENT_PAPER_ID and t.get("sym")=="XAUUSD"
            and t.get("source")=="oanda" and t.get("origin")=="gold"
            and t.get("side")=="SELL" and t.get("setup")=="Gold H4 pullback"
            and t.get("status")=="OPEN" and abs((t.get("opened") or 0)-GOLD_CURRENT_PAPER_OPENED)<.001
            and t.get("manual_target") is None and t.get("partial_at") is None)


def manual_paper(db, markets, now, trade_id, action, target=None):
    """Owner-only endpoint calls under paper_lock; never invokes a broker."""
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        cur=con.execute("SELECT * FROM scanner_paper WHERE id=? AND status='OPEN' AND sym='XAUUSD' AND source='oanda'",(trade_id,))
        row=cur.fetchone()
        if not row: raise ValueError("Open gold paper trade not found")
        t=dict(zip([d[0] for d in cur.description],row))
        m=markets.get(t["sym"])
        q=m.quote if m and m.source==t["source"] else None
        if not paper_quote(t, q, now, 15, 2): raise ValueError("Fresh OANDA quote required")
        s=1 if t["side"]=="BUY" else -1
        px=float(q["bid"] if s>0 else q["ask"])
        risk=abs(t["entry"]-t["stop"])
        if not math.isfinite(px) or px<=0 or risk<=0: raise ValueError("Invalid quote or risk")
        if action in ("partials","partials_be","partials_be_migration"):
            if action=="partials_be_migration" and not is_current_gold_paper(t): raise ValueError("Current paper trade identity changed")
            if t.get("setup")!="Gold H4 pullback" or t["side"]!="SELL" or not t.get("trail"): raise ValueError("This plan is for the open H4 pullback paper SELL only")
            if t.get("manual_target") is not None or t.get("partial_at") is not None: raise ValueError("An exit override is already set")
            if s*(px-stop_now(t))<=0 or now >= (t.get("close_by") or t["opened"]+PAPER_MAX_AGE): raise ValueError("Trade exit already due")
            con.execute("UPDATE scanner_paper SET partial_at=?,partial_tiers=0,partial_realized=0,partial_be=?,partial_profile=?,manual_at=?,last_bar=? WHERE id=? AND status='OPEN'",(now,int(action in ("partials_be","partials_be_migration")),GOLD_PARTIAL_PROFILE if action=="partials_be_migration" else "owner-override",now,max(t.get("last_bar") or 0,math.ceil(now/900)*900),trade_id))
            r=None
        elif action=="target":
            if t.get("partial_at") is not None: raise ValueError("Partial plan already active")
            if t.get("manual_target") is not None: raise ValueError("A manual target was already set for this trade")
            if target is None or not math.isfinite(target) or target<=0 or s*(target-px)<=0 or s*(target-t["entry"])<=0:
                raise ValueError("Target must be beyond the live exit quote and entry on the profit side")
            con.execute("UPDATE scanner_paper SET manual_target=?,manual_at=? WHERE id=? AND status='OPEN'",(target,now,trade_id))
            r=None
        elif action=="close":
            r=weighted_r(t,s*(px-t["entry"])/risk)
            con.execute("UPDATE scanner_paper SET manual_at=COALESCE(manual_at,?),status='MANUAL',exit=?,closed=?,r=?,live_r=? WHERE id=? AND status='OPEN'",(now,px,now,r,r,trade_id))
        else: raise ValueError("Unknown paper action")
        con.execute("UPDATE scanner_paper SET mark_at=? WHERE id=?", (q["ts"],trade_id))
        con.execute("INSERT INTO scanner_paper_manual(trade_id,at,action,target,price,r) VALUES(?,?,?,?,?,?)",(trade_id,now,action,target,px,r))
        return {"id":trade_id,"action":action,"target":target,"price":px,"r":r}


def stats(rs):
    n = len(rs)
    if not n: return {"n": 0, "win": None, "avg": None, "low": None, "total": 0.0}
    avg = sum(rs) / n
    se = math.sqrt(sum((x - avg) ** 2 for x in rs) / (n - 1) / n) if n > 1 else None
    return {"n": n, "win": round(sum(x > 0 for x in rs) / n, 3), "avg": round(avg, 3), "low": round(avg - 2 * se, 3) if se is not None else None, "total": round(sum(rs), 2)}


def judge(trades, need):
    """trades: [(closed at, r)], oldest first. Proven = at least `need` trades and an average still above zero with 2.5 standard errors off.

    Two traps are closed here. Trades that finish on the same day tend to win or lose together, so the error is measured across
    days, not trades. And looking after every single trade would sooner or later catch any strategy on a lucky streak, so the
    exam is only marked at every 30th trade.
    """
    rs = [r for _, r in trades]; out = {**stats(rs), "need": need, "proven": False}
    k = len(rs) // 30 * 30
    if k >= need:
        days = {}
        for t, r in trades[:k]: days.setdefault(int((t or 0) // 86400), []).append(r)
        avg = sum(rs[:k]) / k
        if len(days) >= 10:
            se = math.sqrt(sum(sum(r - avg for r in v) ** 2 for v in days.values()) * len(days) / (len(days) - 1)) / k
            out["low"] = round(avg - 2.5 * se, 3); out["proven"] = avg - 2.5 * se > 0
    return out


def proof(db, need):
    by = {}
    for t in rows(db, "SELECT setup,closed,r FROM scanner_paper WHERE status!='OPEN' AND manual_at IS NULL AND r IS NOT NULL ORDER BY closed,id"): by.setdefault(t["setup"], []).append((t["closed"], t["r"]))
    results = {k: judge(v, need) for k, v in by.items()}
    # Open gains cannot earn clearance. Open losses can veto the last completed exam.
    for row in rows(db, "SELECT setup, SUM(MIN(live_r,0)) AS losses, COUNT(*)-COUNT(live_r) AS missing FROM scanner_paper WHERE status='OPEN' GROUP BY setup"):
        result = results.get(row["setup"])
        if result and result["proven"]:
            k = result["n"] // 30 * 30
            if row["missing"] or result["low"] * k + row["losses"] <= 0:
                result["proven"] = False
    return results


def proof_pairs(db, need):
    """Paper proof for each (strategy, market) pair. Keys are 'setup|SYM'."""
    by = {}
    for t in rows(db, "SELECT setup,sym,closed,r FROM scanner_paper WHERE status!='OPEN' AND manual_at IS NULL AND r IS NOT NULL ORDER BY closed,id"):
        by.setdefault(f"{t['setup']}|{t['sym']}", []).append((t["closed"], t["r"]))
    return {k: judge(v, need) for k, v in by.items()}


EDGE_NEED = 10
EDGE_WINDOW = 30


def rolling_edge(db, setup, now=None, window=EDGE_WINDOW):
    """Average R of the last `window` closed paper trades for this setup. None until EDGE_NEED trades."""
    if not setup: return {"n": 0, "avg": None, "ready": False, "positive": False}
    args, sql = [setup], "SELECT r FROM scanner_paper WHERE status!='OPEN' AND manual_at IS NULL AND r IS NOT NULL AND setup=?"
    if now is not None:
        sql += " AND closed<=?"; args.append(now)
    sql += " ORDER BY closed"
    rs = [t["r"] for t in rows(db, sql, args)][-window:]
    n = len(rs)
    avg = round(sum(rs) / n, 3) if n else None
    ready = n >= EDGE_NEED
    return {"n": n, "avg": avg, "ready": ready, "positive": bool(ready and avg is not None and avg > 0)}


def rolling_edges(db, now=None):
    setups = {t["setup"] for t in rows(db, "SELECT DISTINCT setup FROM scanner_paper WHERE status!='OPEN' AND setup IS NOT NULL")}
    return {s: rolling_edge(db, s, now) for s in setups}


def pair_dropped(tag, sym, pairs, need=20):
    """Mute a (strategy, market) pair once it has enough samples and is clearly losing."""
    p = (pairs or {}).get(f"{tag}|{sym}")
    return bool(p and p["n"] >= need and p.get("avg") is not None and p["avg"] < 0 and (p.get("low") is None or 2 * p["avg"] - p["low"] < 0))


def signal_proof(S, need):
    """The signal bot's own strategies are judged on its own ledger, by the same bar, with 2.5 pips of spread taken off each trade."""
    import paper_lineup as PL
    by = {}
    try:
        for t in rows(S.db, "SELECT id,received,entry,sl,setup,status,r_out FROM signals WHERE status IN ('TP2','BE','BE0','SL','EOD') ORDER BY id"):
            risk = abs(float(t["entry"]) - float(t["sl"]))
            if risk > 0: by.setdefault(t["setup"], []).append((dt.datetime.fromisoformat(t["received"]).timestamp(), PL.r_of(t["status"], t["setup"], t["r_out"]) - .25 / risk))
    except Exception:
        return {}
    return {k: judge(v, need) for k, v in by.items()}


def gold_partial_results(db):
    """Versioned paper results, never reused as old strategy proof."""
    rs=rows(db,"SELECT id,opened,status,r,live_r,partial_realized,partial_tiers FROM scanner_paper WHERE partial_profile=?",(GOLD_PARTIAL_PROFILE,))
    return {"profile":GOLD_PARTIAL_PROFILE, **stats([t["r"] for t in rs if t["status"]!="OPEN" and t["r"] is not None]), "open":sum(t["status"]=="OPEN" for t in rs), "open_r":round(sum(t["live_r"] or 0 for t in rs if t["status"]=="OPEN"),3), "open_tiers":sum(t["partial_tiers"] or 0 for t in rs if t["status"]=="OPEN"), "migrated_open":any(t["id"]==GOLD_CURRENT_PAPER_ID and abs(t["opened"]-GOLD_CURRENT_PAPER_OPENED)<.001 and t["status"]=="OPEN" for t in rs)}


def paper_account(db, risk_pct):
    rs = rows(db, "SELECT closed,r FROM scanner_paper WHERE status!='OPEN' AND r IS NOT NULL ORDER BY closed")
    per = PAPER_BALANCE * risk_pct / 100
    cum, curve = 0.0, [0.0]
    for t in rs: cum += t["r"]; curve.append(round(cum, 2))
    marks = rows(db, "SELECT live_r,partial_realized FROM scanner_paper WHERE status='OPEN'")
    realized_open=sum(t["partial_realized"] or 0 for t in marks)
    floating = sum(t["live_r"] or 0 for t in marks)
    if marks: curve.append(round(cum + floating, 2))
    peak = dd = 0.0
    for x in curve: peak = max(peak, x); dd = max(dd, peak - x)
    current = peak - (curve[-1] if curve else 0.0)
    return {**stats([t["r"] for t in rs]), "open_r": round(floating, 3), "equity": round(PAPER_BALANCE + (cum + floating) * per, 2), "start": PAPER_BALANCE, "balance": round(PAPER_BALANCE + (cum+realized_open) * per, 2), "open_realized_r": round(realized_open,3), "remaining_float_r": round(floating-realized_open,3), "per_r": per, "max_dd_r": round(dd, 2), "current_dd_r": round(current, 2), "curve": curve[-120:]}


# ── gates ─────────────────────────────────────────────────────
def risk_block(card, ctx, *, gold_observation=False):
    """Gate 3. ctx carries what every bot is doing right now."""
    R, b = ctx["rules"], ctx.get("bridge")
    active = ctx.get("active", [])
    if b: active = [i for i in active if not i.get("account") or i["account"] == account_of(b)]        # a trade left on another account must not block this one
    if ctx.get("killed"): return "kill switch is on"
    if ctx.get("paused"): return "scanner is paused"
    if ctx.get("gold_mode") and card["sym"] != "XAUUSD": return "Gold mode is on"
    now = ctx.get("now")
    if now is not None:
        blocked = weekend_entry_block(now, card.get("always_open"), card.get("sym"))
        if blocked and not (gold_observation and card["sym"] == "XAUUSD" and not R["live"]
                            and london(now).weekday() == 6): return blocked
    if ctx.get("weekly_latched"): return "weekly stop reached"
    if b:
        base = b.get("day_start") or b.get("balance") or 0
        if b.get("stop_latched") or base <= 0 or (b["equity"] - base) / base * 100 <= -R["daily_stop_pct"]: return "daily stop reached"
        week = b.get("week_start") or 0
        weekly = R.get("weekly_stop_pct", 5)
        if b.get("week_stop_latched") or (week > 0 and (b["equity"] - week) / week * 100 <= -weekly): return "weekly stop reached"
        mine = [p for p in b.get("positions", []) if p.get("magic") == 20270202]
        ids = {p["comment"] for p in mine if p.get("comment")}                  # a two-part trade counts once; a blank comment counts by itself
        flying = sum(i["state"] in ("APPROVED", "SENT", "CHECK") and "HZS" + i["id"] not in ids for i in active)
        if len(ids) + sum(not p.get("comment") for p in mine) + flying >= R["max_open"]: return "too many open trades"
        for p in b.get("positions", []):
            if p["sym"] == card["sym"]: return f"{MAGIC.get(p.get('magic'), 'another trade')} already holds {card['sym']}"
            r = ctx["corr"](p["sym"], card["sym"])
            if r is not None and r * (1 if p["side"] == card["side"] else -1) >= .85: return f"same bet as open {p['sym']}"
    elif ctx.get("in_flight", 0) >= R["max_open"]: return "too many open trades"
    for i in active:
        if i["sym"] == card["sym"]: return "already waiting or sent"
        if i["state"] != "WAITING":
            r = ctx["corr"](i["sym"], card["sym"])
            if r is not None and r * (1 if i["side"] == card["side"] else -1) >= .85: return f"same bet as {i['sym']}, already sent"
    if card["sym"] == "XAUUSD" and card["origin"] == "scanner" and ctx.get("gold_open"): return "signal bot already in gold"
    if card["sym"] == "XAUUSD" and ctx.get("gold_limit"): return ctx["gold_limit"]
    from . import execution
    why = execution.heat(card, ctx)
    if why: return why
    return None


def mt5_offers(bridge, sym):
    """When MT5 is connected, only markets the broker matched may take an order slot.

    The bridge reports `offered` (our names that FindBroker resolved). Older EAs only send quoted `symbols`.
    An empty offered list means the connector has not matched anything yet, so this scan does not guess a miss.
    No bridge means MT5 is away: paper can still follow the setup.
    """
    if not bridge: return True
    offered = bridge.get("offered")
    if isinstance(offered, (list, tuple, set)):
        return (not offered) or (sym in offered)
    quoted = bridge.get("symbols") or {}
    return (not quoted) or (sym in quoted)


def five_year_cleared(card, ctx):
    """Live money needs a last-five-year profit on this strategy. Missing proof is a no, not a pass."""
    fy = card.get("five_year")
    if not isinstance(fy, dict) or "ok" not in fy:
        rec = ((ctx.get("signal_proof") if card.get("origin") == "signal-bot" else ctx.get("proof")) or {}).get((card.get("plan") or {}).get("tag")) or {}
        fy = rec.get("five_year") if isinstance(rec, dict) else None
    if isinstance(fy, dict) and fy.get("ok"): return None
    return (fy.get("why") if isinstance(fy, dict) else None) or "not profitable over the last five years"


def run_gates(card, ctx):
    """Returns the first gate that stops the card (1-5) and why. Gate 5 with state WAIT means it is ready for the owner."""
    R, p = ctx["rules"], card["plan"]
    stop = lambda g, why: {"gate": g, "pass": False, "why": why}
    if card["origin"] == "gold":
        pass                                                       # its test is the long history, not the scanner score
    elif card["origin"] == "lab":
        if card.get("strategy_ok") is False: return stop(1, "strategy dropped by the Lab")
        if pair_dropped(p.get("tag"), card.get("sym"), ctx.get("pairs")): return stop(1, "strategy muted on this market")
    elif card["strength"] < R["min_score"]: return stop(1, "score too low")
    if card.get("held"): return stop(2, card["held"])
    if card.get("verify"): return stop(2, card["verify"])
    if not card.get("live"): return stop(2, "price is not live")
    if card.get("spread_atr") is None: return stop(2, "spread unknown")
    if card["spread_atr"] > .12: return stop(2, "spread too wide")
    if card.get("thin"): return stop(2, card["thin"])
    if card.get("adverse"): return stop(2, card["adverse"])
    if card.get("flow_block"): return stop(2, card["flow_block"])
    if not p.get("ready"): return stop(2, p.get("wait") or "no entry yet")
    if p.get("problem"): return stop(2, p["problem"])
    card["checked"] = True                                         # good enough to be tested on paper
    mine = next((i for i in ctx.get("active", []) if i["sym"] == card["sym"] and i["side"] == card["side"]), None)
    if mine and mine["state"] == "WAITING": return {"gate": 5, "pass": True, "kind": mine.get("kind", "demo"), "why": "sending to MT5" if ctx.get("auto") else "waiting for your yes"}
    if card.get("paper_only"): return stop(4, "paper only: MT5 cannot follow this exit yet")
    why = risk_block(card, ctx)
    if why: return stop(3, why)
    if card["origin"] == "gold" and ctx.get("bridge") and not ctx["bridge"].get("trail"):
        return stop(3, "update the MT5 connector to v1.27 first")
    if ctx.get("bridge") and not mt5_offers(ctx["bridge"], card["sym"]):
        return stop(3, "not on MT5 broker")
    proven = (ctx["signal_proof"] if card["origin"] == "signal-bot" else ctx["proof"]).get(p["tag"], {}).get("proven")
    ready = "sending to MT5" if ctx.get("auto") else "waiting for your yes"
    live_bar = five_year_cleared(card, ctx) if R["live"] and card["origin"] in ("lab", "scanner", "gold") else None
    if proven:
        if live_bar: return stop(4, live_bar)
        return {"gate": 5, "pass": True, "kind": "live" if R["live"] else "demo", "why": ready}
    demo = not ctx.get("bridge") or ctx["bridge"].get("demo")
    if card["origin"] in ("lab", "gold") and card.get("passed"):               # it passed on years of history, so it may trade real money at half size while its live record builds
        if R["live"]:
            if live_bar: return stop(4, live_bar)
            p["size"] = HALF
            return {"gate": 5, "pass": True, "kind": "live", "why": ready + ", half size until proven live"}
        if not demo: return stop(4, "real trading is switched off")
    edge = (ctx.get("edge") or {}).get(p.get("tag")) or card.get("edge") or {}
    if card["origin"] == "gold" and not demo: return stop(4, "paper and demo only for this rule" if R["live"] else "real trading is switched off")
    if card["origin"] in ("lab", "gold") and demo:
        paused = lab_trial_paused(edge)
        if paused: return stop(4, paused)
        return {"gate": 5, "pass": True, "kind": "demo", "why": ready + ", demo until proven"}
    # Demo Auto only takes Lab trial/proven strategies, proven setups, or a setup whose own rolling paper expectancy is positive.
    # Unproven scanner setups stay on paper (or wait for a tap when Auto is off). Real-money locks stay in place.
    if ctx.get("auto") and demo:
        if edge.get("positive"):
            return {"gate": 5, "pass": True, "kind": "demo", "why": ready + ", demo: rolling paper expectancy is positive"}
        return stop(4, "demo Auto needs a Lab strategy or positive paper expectancy")
    if R["demo_before_proof"] and demo:
        return {"gate": 5, "pass": True, "kind": "demo", "why": "waiting for your yes, demo only: not proven on paper yet"}
    return stop(4, "not proven on paper")


# ── approval queue ────────────────────────────────────────────
def queue(db, card, verdict, now):
    ref = card.get("ref") or f"{card['sym']}:{card['side']}:{card['plan']['tag']}:{int(now // (4 * 3600))}"
    iid = secrets.token_hex(5)
    plan = dict(card["plan"])
    if not plan.get("close_by"): plan["close_by"] = now + PAPER_MAX_AGE
    plan["close_by"] = cap_close_by(plan["close_by"], now, card.get("always_open"), card.get("sym"))
    with db() as con:
        cur = con.execute("INSERT OR IGNORE INTO scanner_ideas(id,created,expires,origin,sym,side,setup,score,plan,kind,state,reason,ref) VALUES(?,?,?,?,?,?,?,?,?,?,'WAITING',?,?)",
                          (iid, now, now + IDEA_TTL, card["origin"], card["sym"], card["side"], plan["tag"], card["strength"], json.dumps(plan), verdict["kind"], verdict["why"], ref))
        return iid if cur.rowcount == 1 else None


def ideas(db, where="1=1", args=(), limit=40):
    out = rows(db, f"SELECT * FROM scanner_ideas WHERE {where} ORDER BY created DESC LIMIT {int(limit)}", args)
    for x in out: x["plan"] = json.loads(x["plan"])
    return out


ACTIVE = "state IN ('WAITING','APPROVED','SENT','FILLED','CHECK')"


def drift(plan, side, quote):
    """How far price has moved from the planned entry, in multiples of the trade's risk (+ = away in the trade's favour)."""
    px = quote["ask"] if side == "BUY" else quote["bid"]
    return (px - plan["entry"]) * (1 if side == "BUY" else -1) / abs(plan["entry"] - plan["stop"])


def expire(db, markets, now):
    """Old or run-away ideas leave the queue; an order the PC never confirmed is flagged for a human, never sent twice."""
    for i in ideas(db, "state='WAITING'"):
        m, why = markets.get(i["sym"]), None
        if now > i["expires"]: why = "timed out"
        elif m and m.quote and m.quote.get("bid"):
            d = drift(i["plan"], i["side"], m.quote)
            if abs(d) > MAX_DRIFT_R: why = "price moved on"
        if why:
            with db() as con: con.execute("UPDATE scanner_ideas SET state='EXPIRED',reason=? WHERE id=? AND state='WAITING'", (why, i["id"]))
    with db() as con:
        con.execute("UPDATE scanner_ideas SET state='EXPIRED',reason='MT5 did not collect it in time' WHERE state='APPROVED' AND decided<?", (now - 60,))
        con.execute("UPDATE scanner_ideas SET state='CHECK',reason='MT5 never confirmed this order: check the terminal' WHERE state='SENT' AND sent<?", (now - ACK_WAIT,))


def decide(db, iid, yes, who, ctx, quote, now):
    """The owner's answer. Everything that could have changed since the idea was queued is checked again here."""
    got = ideas(db, "id=?", (iid,))
    if not got: return False, "That idea no longer exists."
    i = got[0]
    if i["state"] != "WAITING": return False, f"Already {i['state'].lower()}."
    def move(state, reason):
        with db() as con:
            return con.execute("UPDATE scanner_ideas SET state=?,reason=?,decided=?,decided_by=? WHERE id=? AND state='WAITING'", (state, reason, now, who, iid)).rowcount == 1
    if not yes: return move("DECLINED", "you said no"), "Skipped."
    if now > i["expires"]:
        move("EXPIRED", "timed out"); return False, "Too late: that idea timed out."
    if not quote_live(quote, now): return False, "No live price right now, so it can't be approved."
    if abs(drift(i["plan"], i["side"], quote)) > MAX_DRIFT_R:
        move("EXPIRED", "price moved on"); return False, "Price has moved too far from the entry. No chasing."
    ctx = {**ctx, "active": [a for a in ctx.get("active", []) if a["id"] != iid]}
    why = risk_block({"sym": i["sym"], "side": i["side"], "origin": i["origin"],
                      "size": {"size": (i.get("plan") or {}).get("size") or 1}}, ctx)
    if why: return False, "Blocked by a risk cap: " + why + "."
    b = ctx.get("bridge")
    if not b:
        return move("LOGGED", "approved, MT5 not connected: place it by hand"), "Approved and logged. MT5 isn't connected, so nothing was sent."
    if not b.get("demo") and (i["kind"] != "live" or not ctx["rules"]["live"]):
        return False, "MT5 is on a real account and this idea is only cleared for demo."
    if not b.get("algo"): return False, "Algo Trading is switched off in MT5."
    ok = move("APPROVED", "sending to MT5")
    if ok:
        with db() as con: con.execute("UPDATE scanner_ideas SET account=? WHERE id=?", (account_of(b), iid))
    return ok, "Approved. Sending to MT5."


def account_of(b): return f"{b.get('login_hash') or b.get('login_tail')}:{'demo' if b.get('demo') else 'real'}"


def take_orders(db, now, ctx, recheck=lambda idea: None):
    """Hand approved ideas to the PC exactly once. Marked SENT before they leave, so a lost reply can never double an order.

    Everything is checked one last time against the report that just arrived: same account as when it was approved, the live
    switches, news and session (recheck), and every risk cap."""
    out, b, R = [], ctx["bridge"], ctx["rules"]
    for i in ideas(db, "state='APPROVED' AND decided>=?", (now - 60,)):
        others = [a for a in ctx["active"] if a["id"] != i["id"]]
        why = None
        if i["account"] != account_of(b): why = "MT5 account changed since approval"
        elif i["plan"].get("lock"): why = "MT5 cannot run the 30 pip trail yet"
        elif i["plan"].get("exit") and not b.get("trail"): why = "update the MT5 connector to v1.27 first"
        elif not b.get("hedging", True): why = "this MT5 account nets trades together, a hedging account is needed"
        elif not b.get("demo") and (i["kind"] != "live" or not R["live"] or (i["decided_by"] == "auto" and not R["auto_live"])): why = "real account is not cleared for this"
        else: why = recheck(i) or risk_block({"sym": i["sym"], "side": i["side"], "origin": i["origin"],
                                               "size": {"size": (i.get("plan") or {}).get("size") or 1}}, {**ctx, "active": others})
        if why:
            with db() as con: con.execute("UPDATE scanner_ideas SET state='EXPIRED',reason=? WHERE id=? AND state='APPROVED'", (why, i["id"]))
            continue
        bq = (b.get("symbols") or {}).get(i["sym"]) or {}
        send_bid = bq.get("bid") if isinstance(bq.get("bid"), (int, float)) else None
        send_ask = bq.get("ask") if isinstance(bq.get("ask"), (int, float)) else None
        with db() as con:
            if con.execute("UPDATE scanner_ideas SET state='SENT',sent=?,send_bid=?,send_ask=? WHERE id=? AND state='APPROVED'", (now, send_bid, send_ask, i["id"])).rowcount != 1: continue
        p = i["plan"]
        close_by = cap_close_by(p.get("close_by") or ((i.get("created") or now) + PAPER_MAX_AGE), now, None, i.get("sym"))
        out.append("ORDER|" + "|".join([i["id"], i["sym"], i["side"]] + [f"{p[k]:.8g}" for k in ("entry", "stop", "target")]
                                       + [f"{p.get('tp1') or 0:.8g}", f"{R['risk_pct'] * min(1, p.get('size') or 1):.3g}", "0" if i["kind"] == "live" and not b.get("demo") else "1", str(int(now + 45)), str(int(close_by))]
                                       + ([f"{p['trail']:.8g}" if p.get("trail") else "-1"] if p.get("exit") else [])))
        ctx["active"] = [{**a, "state": "SENT"} if a["id"] == i["id"] else a for a in ctx["active"]]
    return out


def order_result(db, r, bridge):
    ok = r.get("ok") is True
    with db() as con:
        return con.execute("UPDATE scanner_ideas SET state=?,ticket=?,fill=?,reason=? WHERE id=? AND account=? AND state IN ('SENT','CHECK')",
                    ("FILLED" if ok else "REJECTED", str(r.get("ticket") or "")[:30], json.dumps({"price": r.get("price"), "lots": r.get("lots")}), str(r.get("msg") or "")[:160], str(r.get("id"))[:20], account_of(bridge))).rowcount == 1


def settle_filled(db, bridge, now):
    """A filled idea stays active while its position is open on the PC, then closes. An order whose reply was lost is settled
    from what the PC shows: found means filled; not there after ten minutes of good reports means it never opened."""
    live = {p.get("comment") for p in bridge.get("positions", [])}
    for i in ideas(db, "account=? AND state IN ('SENT','CHECK')", (account_of(bridge),)):
        if "HZS" + i["id"] in live: st, why = "FILLED", "confirmed from open trades"
        elif i["state"] == "CHECK" and now - (i["sent"] or 0) > 600: st, why = "UNCONFIRMED", "no reply and no open trade: treated as not placed"
        else: continue
        with db() as con: con.execute("UPDATE scanner_ideas SET state=?,reason=? WHERE id=? AND state IN ('SENT','CHECK')", (st, why, i["id"]))
    for i in ideas(db, "account=? AND state='FILLED' AND sent<?", (account_of(bridge), now - 20)):
        if "HZS" + i["id"] not in live:
            with db() as con: con.execute("UPDATE scanner_ideas SET state='CLOSED',reason='position closed in MT5' WHERE id=? AND state='FILLED'", (i["id"],))


# ── ideas from the existing gold signal bot ───────────────────
def signal_cards(S, now, quote):
    """The signal bot's own fresh gold calls, scored 7 or more by its council, take the same last gates. Calls it published
    without a council score are left out: there is nothing to judge them by."""
    out = []
    try: got = rows(S.db, "SELECT * FROM signals WHERE status='OPEN' ORDER BY id DESC LIMIT 5")
    except Exception: return out
    for x in got:
        try:
            at = dt.datetime.fromisoformat(x["received"]).timestamp()
            if not 0 <= now - at <= IDEA_TTL: continue
            if x["score"] is None: continue
            e, sl, t1, t2 = (float(x[k]) for k in ("entry", "sl", "tp1", "tp2"))
            if e == sl: continue
            p = {"side": x["side"], "tag": x["setup"], "ready": True, "wait": None, "held": True, "level": e, "entry": e, "stop": sl, "tp1": t1, "target": t2,
                 "rr": round(abs(t2 - e) / abs(e - sl), 2), "problem": None}
            if quote and quote.get("bid") and abs(drift(p, x["side"], quote)) > MAX_DRIFT_R: continue
            out.append({"sym": "XAUUSD", "side": x["side"], "strength": min(100, float(x["score"]) * 10), "plan": p, "origin": "signal-bot", "ref": f"signal:{x['id']}"})
        except (TypeError, ValueError, KeyError): continue
    return out

