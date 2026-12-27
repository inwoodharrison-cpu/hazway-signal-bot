"""Every trade by day: the simulated years, the live paper trades, and the real MT5 account."""
import datetime as dt
import json
import math
import os
import re
from zoneinfo import ZoneInfo

import numpy as np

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
    w = now_data.get("writer") or {}
    if when and when <= t: return {"picks": now_data["picks"], "log": [], "writer": {"kept": w.get("kept", []) if (w.get("ran") or 0) <= t else []}}, "Strategies are the ones the Lab was running that day."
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


def just_closed(db, account, now, back=900):
    """Scanner positions MT5 closed in the last few minutes: what each made and whether its stop or target did it."""
    out = {}
    for d in B.rows(db, "SELECT pos,sym,entry,reason,t FROM scanner_deals WHERE account=? AND t>=? AND entry!=0 AND magic=20270202 ORDER BY t,ticket", (account or "", now - back)):
        net = B.rows(db, "SELECT SUM(net) n FROM scanner_deals WHERE account=? AND pos=?", (account, d["pos"]))[0]["n"]
        out[d["pos"]] = {"pos": d["pos"], "s": d["sym"], "net": round(net or 0, 2), "end": {4: "STOP", 5: "TARGET"}.get(d["reason"])}
    return list(out.values())[-10:]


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


_luck = {}


def luck(rs, runs=10000, block=10):
    """The same trades drawn again `runs` times, in runs of ten so bad spells stay together. Shows how much of the result was the order they came in."""
    n = len(rs)
    if n < 30: return None
    key = (n, round(sum(rs), 3))
    if key not in _luck:
        r, rng = np.asarray(rs, float), np.random.default_rng(7); at = rng.integers(0, n, (runs, -(-n // block))); ends, drops = [], []
        for k in range(0, runs, 1000):
            x = r[((at[k:k + 1000, :, None] + np.arange(block)) % n).reshape(-1, at.shape[1] * block)[:, :n]]; c = np.concatenate([np.zeros((len(x), 1)), np.cumsum(x, 1)], 1)
            ends.append(c[:, -1]); drops.append((np.maximum.accumulate(c, 1) - c).max(1))
        e, d = np.concatenate(ends), np.concatenate(drops); hist, edge = np.histogram(e, 24)
        _luck.clear(); _luck[key] = {"runs": runs, "n": n, "loss": round(float((e <= 0).mean()), 4), "low": round(float(np.percentile(e, 5)), 1), "mid": round(float(np.median(e)), 1), "high": round(float(np.percentile(e, 95)), 1),
                                     "drop": round(float(np.percentile(d, 95)), 1), "hist": hist.tolist(), "from": round(float(edge[0]), 1), "to": round(float(edge[-1]), 1)}
    return _luck[key]


def get(db, source):
    if source == "mt5": return mt5(db)
    per = B.PAPER_BALANCE * B.rules()["risk_pct"] / 100
    if source == "paper":
        tr = [[int(x["opened"]), int(x["closed"]), x["sym"], 1 if x["side"] == "BUY" else -1, x["setup"], x["entry"], x["exit"], round(x["r"], 3), x["status"]] for x in B.rows(db, "SELECT * FROM scanner_paper WHERE status!='OPEN' AND r IS NOT NULL AND closed IS NOT NULL AND opened>=? ORDER BY closed", (FRESH,))]
        return {"source": source, "unit": "R", "currency": "GBP", "per_r": per, "from": tr[0][1] if tr else None, "to": tr[-1][1] if tr else None, "luck": luck([t[7] for t in tr]), "note": "Every idea that passed the checks, traded on paper with live prices and spread. It is a test of all ideas at once, not one account. Counted from 25 December 2026.", "trades": tr}
    s = seed()
    return {"source": source, "unit": "R", "currency": "GBP", "per_r": per, "from": s["from"], "to": s["to"], "trades": s["trades"], "luck": luck([t[7] for t in s["trades"]]),
            "note": "Each quarter the strategies were picked from earlier prices only, then every trade the bot would have called on @N@ markets is counted, wins and losses, with real spreads and the live risk limits. Every signal was checked against the live code. Most strategies were still on trial, and the news filter isn't included. Most of the profit is from buying index dips, which lost money on 1999 to 2014, so treat this as a good spell, not proof.".replace("@N@", str(s.get("markets") or 47))}


# ── live against the backtest ─────────────────────────────────
EARLY = 10                              # fewer trades than this say nothing


def verdict(rs, exp, sd):
    """Are these results what the backtest promised? Two standard errors either way is the line."""
    n = len(rs)
    if n < EARLY: return "early"
    z = (sum(rs) / n - exp) / (sd / math.sqrt(n)); return "worse" if z < -2 else "better" if z > 2 else "in line"


def _line(rs, exp, sd): return {"n": len(rs), "avg": round(sum(rs) / len(rs), 3) if rs else None, "win": round(sum(r > 0 for r in rs) / len(rs), 3) if rs else None, "total": round(sum(rs), 2), "verdict": verdict(rs, exp, sd)}


def made(i, ds):
    """What an order really made, in multiples of its planned risk, from MT5's own prices. None until all of it has closed."""
    p, s = i["plan"], 1 if i["side"] == "BUY" else -1; risk = abs(p["entry"] - p["stop"]); o, c = [d for d in ds if d["entry"] == 0], [d for d in ds if d["entry"] != 0]; lots = sum(d["lots"] for d in o)
    if not risk or not o or not c or abs(sum(d["lots"] for d in c) - lots) >= 1e-6: return None
    return sum(s * d["price"] * d["lots"] for d in c) / lots / risk - sum(s * d["price"] * d["lots"] for d in o) / lots / risk


def real(db):
    """{idea id: R} for every scanner order MT5 has closed."""
    deals = {}
    for d in B.rows(db, "SELECT * FROM scanner_deals WHERE comment LIKE 'HZS%' AND t>=? ORDER BY t", (FRESH,)): deals.setdefault(d["comment"][3:], []).append(d)
    got = {i["id"]: made(i, deals.get(i["id"], [])) for i in B.ideas(db, "ticket IS NOT NULL AND ticket!='' AND created>=?", (FRESH,), limit=2000)}
    return {k: r for k, r in got.items() if r is not None}


def check(db, picks):
    """picks: the Lab's strategies as [(name, id, average R in the study)]. Paper and MT5 trades from Lab strategies, next to what the backtest said to expect."""
    past = [t[7] for t in seed()["trades"]]
    if len(past) < 30: return {"source": "check", "ready": False}
    exp = sum(past) / len(past); sd = math.sqrt(sum((r - exp) ** 2 for r in past) / (len(past) - 1)); by = {}
    paper = B.rows(db, "SELECT setup,r FROM scanner_paper WHERE origin='lab' AND status!='OPEN' AND r IS NOT NULL AND opened>=? ORDER BY closed,id", (FRESH,))
    for t in paper: by.setdefault(t["setup"], []).append(t["r"])
    group = {}                                                          # two strategies can share a name on different markets: their trades are shown together
    for name, i, avg in picks: g = group.setdefault(name, {"name": name, "on": [], "exp": []}); g["on"].append(i.split("|")[0].title()); g["exp"].append(avg)
    rows = [{"name": g["name"], "on": ", ".join(g["on"]), "exp": round(sum(g["exp"]) / len(g["exp"]), 3), "now": True, **_line(by.get(n, []), sum(g["exp"]) / len(g["exp"]), sd)} for n, g in group.items()]
    rows += [{"name": n, "on": "", "exp": round(exp, 3), "now": False, **_line(rs, exp, sd)} for n, rs in by.items() if n not in group]

    ideas = {i["id"]: i for i in B.ideas(db, "ticket IS NOT NULL AND ticket!='' AND created>=?", (FRESH,), limit=2000)}; deals, real, recent, slips = {}, [], [], []
    for d in B.rows(db, "SELECT * FROM scanner_deals WHERE comment LIKE 'HZS%' AND t>=? ORDER BY t", (FRESH,)): deals.setdefault(d["comment"][3:], []).append(d)
    for iid, i in sorted(ideas.items(), key=lambda x: x[1]["created"]):
        p, s = i["plan"], 1 if i["side"] == "BUY" else -1; risk = abs(p["entry"] - p["stop"]); px = (json.loads(i["fill"] or "{}") or {}).get("price")
        if not risk: continue
        ref = i.get("send_ask") if i["side"] == "BUY" else i.get("send_bid")
        if not isinstance(ref, (int, float)) or not ref: ref = p["entry"]                                     # MT5 quote at send, else the planned entry
        slip = s * (px - ref) / risk if px else None                                                           # above zero: a worse price than the send quote
        r = made(i, deals.get(iid, []))
        if slip is not None: slips.append(slip)
        if r is not None and i["origin"] == "lab": real.append(r)
        recent.append([int(i["created"]), i["sym"], s, i["setup"], p["entry"], px, None if slip is None else round(slip, 3), None if r is None else round(r, 2)])
    refused = {}
    for i in B.rows(db, "SELECT reason FROM scanner_ideas WHERE state='REJECTED' AND created>=?", (FRESH,)): refused[i["reason"] or "no reason given"] = refused.get(i["reason"] or "no reason given", 0) + 1
    cum, tot = [], 0.0
    for t in paper: tot += t["r"]; cum.append(round(tot, 2))
    return {"source": "check", "ready": True, "expected": {"avg": round(exp, 3), "sd": round(sd, 3), "win": round(sum(r > 0 for r in past) / len(past), 3), "n": len(past), "markets": seed().get("markets")},
            "paper": {**_line([t["r"] for t in paper], exp, sd), "cum": cum[-400:], "from_n": max(0, len(cum) - 400)}, "mt5": _line(real, exp, sd), "strategies": rows,
            "fills": {"n": len(slips), "avg": round(sum(slips) / len(slips), 3) if slips else None, "worst": round(max(slips), 3) if slips else None, "refused": sorted(refused.items(), key=lambda x: -x[1])[:6]}, "recent": recent[::-1][:25]}
