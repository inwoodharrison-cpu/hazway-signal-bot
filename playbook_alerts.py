"""Swing alerts: watches 1h gold candles with the Playbook rules and sends one short notification when a solid setup fires.
Only alert-grade setups (Swing, trend agrees, a candle has triggered) notify. 'Looking' states never do.
Every alert is logged with its levels, and later bars mark it as hit TP1, stopped, or still open, so the real hit rate can be measured."""
import asyncio, logging, time
import playbook

SYMBOL, RES, EVERY = "XAUUSD", 60, 120
COOLDOWN = 12 * 3600          # one alert per side per 12 hours at most
FRESH = 3 * 3600              # candles older than this mean the market is shut or the feed is down: stay quiet
MAX_AGE = 4 * 3600            # a trigger candle older than this is history, not news


def init(db):
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS playbook_alerts(
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, mode TEXT, side TEXT, entry REAL, sl REAL, tp1 REAL, tp2 REAL,
            bar_t INTEGER, trigger TEXT, outcome TEXT, outcome_ts REAL, UNIQUE(mode, side, bar_t))""")


def to_candles(rows):
    ts = sorted(rows)
    return {"t": ts, "o": [rows[t][0] for t in ts], "h": [rows[t][1] for t in ts], "l": [rows[t][2] for t in ts], "c": [rows[t][3] for t in ts]}


def fmt(x):
    return f"{x:,.2f}"


def message(side, plan):
    return (f"{side} NOW XAUUSD", f"Entry {fmt(plan['entry'])} | SL {fmt(plan['stop'])} | TP1 {fmt(plan['tp1'])} | TP2 {fmt(plan['tp2'])}")


def decide(db, rows, now):
    """Returns (side, plan, bar_t, trigger) if a new alert should go out, else None. Logs it first so it can never double-send."""
    if not rows or len(rows) < 80:
        return None
    d = to_candles(rows)
    if now - d["t"][-1] > FRESH:
        return None
    a = playbook.analyse(d, RES, "swing", now=now)
    if not a.get("alert"):
        return None
    bar_t = d["t"][-2]                       # the closed candle that triggered it
    if now - bar_t > MAX_AGE:
        return None
    with db() as con:
        last = con.execute("SELECT ts FROM playbook_alerts WHERE mode='swing' AND side=? ORDER BY ts DESC LIMIT 1", (a["side"],)).fetchone()
        if last and now - last["ts"] < COOLDOWN:
            return None
        p = a["plan"]
        try:
            con.execute("INSERT INTO playbook_alerts(ts,mode,side,entry,sl,tp1,tp2,bar_t,trigger) VALUES(?,?,?,?,?,?,?,?,?)",
                        (now, "swing", a["side"], p["entry"], p["stop"], p["tp1"], p["tp2"], bar_t, a["trigger"]))
        except Exception:
            return None                      # same candle already alerted
    return a["side"], p, bar_t, a["trigger"]


def settle(db, rows, now):
    """Marks open alerts: TP1 first, stop first (a bar touching both counts as the stop), from the bars after the alert."""
    with db() as con:
        open_ = con.execute("SELECT id,side,ts,sl,tp1 FROM playbook_alerts WHERE outcome IS NULL").fetchall()
        for r in open_:
            for t in sorted(rows):
                if t + RES * 60 <= r["ts"]:
                    continue
                _, h, l, _, _, _ = rows[t]
                buy = r["side"] == "BUY"
                stop = l <= r["sl"] if buy else h >= r["sl"]
                tp = h >= r["tp1"] if buy else l <= r["tp1"]
                if stop or tp:
                    con.execute("UPDATE playbook_alerts SET outcome=?, outcome_ts=? WHERE id=?", ("stopped" if stop else "tp1", float(t), r["id"]))
                    break
            else:
                if now - r["ts"] > 7 * 86400:
                    con.execute("UPDATE playbook_alerts SET outcome='expired', outcome_ts=? WHERE id=?", (now, r["id"]))


async def loop(db, get_rows, send):
    """get_rows() -> {time: (o,h,l,c,v,complete)}; send(title, body, event) delivers it."""
    init(db)
    while True:
        try:
            rows = await asyncio.to_thread(get_rows)
            now = time.time()
            settle(db, rows, now)
            got = decide(db, rows, now)
            if got:
                side, plan, bar_t, _ = got
                title, body = message(side, plan)
                await send(title, body, f"playbook:swing:{side}:{bar_t}")
        except Exception as e:
            logging.warning("playbook alerts: %s", type(e).__name__)
        await asyncio.sleep(EVERY)
