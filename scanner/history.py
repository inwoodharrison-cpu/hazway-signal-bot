"""Every trade by day: the simulated years, the live paper trades, and the real MT5 account."""
import datetime as dt
import json
import math
import os
import re
from zoneinfo import ZoneInfo

from . import book as B

SEED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "history_seed.json")
NY = ZoneInfo("America/New_York")
_seed = None
FRESH = 1798204620                    # 25 Dec 2026, 13:17 UTC: the owner asked for the live record to start clean from here. Older trades stay in MT5.


def seed():
    global _seed
    if _seed is None:
        try: _seed = json.load(open(SEED))
        except (OSError, ValueError): _seed = {"from": None, "to": None, "trades": [], "plan": []}
    return _seed


def picks_on(t, now_data):
    """The Lab's strategies as they stood at time t, so a replay never uses a choice made later."""
    when = now_data.get("updated") or now_data.get("ran")
    if when and when <= t: return {"picks": now_data["picks"], "log": []}, "Strategies are the ones the Lab was running that day."
    got = [p for q, p in seed()["plan"] if q <= t]
    return {"picks": got[-1] if got else [], "log": []}, "Strategies were picked using only prices from before that quarter."


def gmt(t, clock, now):
    """MT5 stamps trades in server time. Most brokers run New York + 7 hours, so the gap to GMT changes with New York's clocks."""
    clock = round(clock / 1800) * 1800; dst = lambda x: 3600 if dt.datetime.fromtimestamp(x, NY).dst() else 0
    if clock == 7200 + dst(now): clock = 7200 + dst(t - 7200)
    return t - clock


def store_deals(db, bridge, deals, clock, now):
    if not isinstance(deals, list) or not bridge.get("login_hash"): return
    num = lambda v: float(v) if isinstance(v, (int, float)) and math.isfinite(v) and abs(v) < 1e12 else 0.0
    txt = lambda v, n=24: re.sub(r"[^\w.&+#/-]", "", str(v or ""))[:n]; acc, out = bridge["login_hash"], []
    for d in deals[:200]:
        if isinstance(d, dict) and txt(d.get("t")) and 1e9 < num(d.get("at")) < now + 2 * 86400:
            out.append((acc, txt(d["t"]), txt(d.get("p")), int(num(d.get("e"))), gmt(num(d["at"]), clock, now), txt(d.get("s"), 20), "BUY" if d.get("b") is True else "SELL", num(d.get("v")), num(d.get("x")), num(d.get("n")), int(num(d.get("m"))), int(num(d.get("r"))), txt(d.get("c"), 31)))
    with db() as con:
        con.executemany("INSERT OR REPLACE INTO scanner_deals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", out)
        con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('scanner_mt5_account',?)", (json.dumps({"id": acc, "currency": bridge.get("currency"), "demo": bridge.get("demo"), "tail": bridge.get("login_tail")}),))


def mt5(db):
    got = B.rows(db, "SELECT v FROM settings WHERE k='scanner_mt5_account'"); a = json.loads(got[0]["v"]) if got else None
    if not a: return {"source": "mt5", "unit": "money", "currency": None, "per_r": None, "from": None, "to": None, "note": "MT5 hasn't connected yet. Your account's own trades appear here once it does.", "trades": []}
    by, setups, out = {}, {i["id"]: i["setup"] for i in B.rows(db, "SELECT id,setup FROM scanner_ideas WHERE ticket IS NOT NULL")}, []
    for d in B.rows(db, "SELECT * FROM scanner_deals WHERE account=? ORDER BY t,ticket", (a["id"],)): by.setdefault(d["pos"], []).append(d)
    for ds in by.values():
        o, c = [d for d in ds if d["entry"] == 0], [d for d in ds if d["entry"] != 0]
        if not c or ds[0]["t"] < FRESH: continue                                  # still open, or from before the fresh start
        f, z = o[0] if o else None, c[-1]; side = (f["side"] == "BUY") if f else z["side"] == "SELL"; magic = f["magic"] if f else z["magic"]
        idea = next((d["comment"][3:] for d in ds if d["comment"].startswith("HZS")), None)
        out.append([int(f["t"]) if f else None, int(z["t"]), z["sym"], 1 if side else -1, setups.get(idea) or B.MAGIC.get(magic, "Manual / other"), f["price"] if f else None, z["price"], round(sum(d["net"] for d in ds), 2), {4: "STOP", 5: "TARGET"}.get(z["reason"], "")])
    out.sort(key=lambda x: x[1])
    return {"source": "mt5", "unit": "money", "currency": a.get("currency"), "per_r": None, "from": out[0][1] if out else None, "to": out[-1][1] if out else None,
            "note": f"Closed trades on your {'demo' if a.get('demo') else 'real'} account ending {a.get('tail')}, after spread, swap and commission. Counted from 25 December 2026.", "trades": out}


def get(db, source):
    if source == "mt5": return mt5(db)
    per = B.PAPER_BALANCE * B.rules()["risk_pct"] / 100
    if source == "paper":
        tr = [[int(x["opened"]), int(x["closed"]), x["sym"], 1 if x["side"] == "BUY" else -1, x["setup"], x["entry"], x["exit"], round(x["r"], 3), x["status"]] for x in B.rows(db, "SELECT * FROM scanner_paper WHERE status!='OPEN' AND r IS NOT NULL AND closed IS NOT NULL AND opened>=? ORDER BY closed", (FRESH,))]
        return {"source": source, "unit": "R", "currency": "GBP", "per_r": per, "from": tr[0][1] if tr else None, "to": tr[-1][1] if tr else None, "note": "Every idea that passed the checks, traded on paper with live prices and spread. It is a test of all ideas at once, not one account. Counted from 25 December 2026.", "trades": tr}
    s = seed()
    return {"source": source, "unit": "R", "currency": "GBP", "per_r": per, "from": s["from"], "to": s["to"], "trades": s["trades"],
            "note": "Each quarter the strategies were picked from earlier prices only, then every trade the bot would have called on 47 markets is counted, wins and losses, with real spreads and the live risk limits. Every signal was checked against the live code. Most strategies were still on trial, and the news filter isn't included. Most of the profit is from buying index dips, which lost money on 1999 to 2014, so treat this as a good spell, not proof."}
