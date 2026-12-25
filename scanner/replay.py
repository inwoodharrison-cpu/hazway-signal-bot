"""Replay any past day through the real engine, minute by minute knowledge only.

The same Scanner class, gates, Lab signals and paper book run on a throwaway database. At each step the engine is handed only the
candles that had closed by then. Trades opened that day are then followed on later prices until they close or the data ends.
The auto trader is played by a pretend demo account of 10,000 with the live limits.
Honest gaps: the news calendar isn't kept for old days, so the news filter is off, and prices move in 15-minute steps.
"""
import asyncio
import datetime as dt
import gzip
import json
import math
import os
import re
import sqlite3
import tempfile
import time
import types

import httpx

from . import book as B
from . import history as H
from . import universe as U
from .sources import _iso, resample

STEP, FRAME = 900, 1800


def at(m, t):
    """The market exactly as it looked at time t."""
    x = U.Market(m.sym, m.group, m.source, m.code, m.name, m.currencies, m.badge, m.digits)
    for tf, rows in m.bars.items():
        k = len(rows)
        while k and rows[k - 1][0] + tf * 60 > t: k -= 1
        x.bars[tf] = rows[max(0, k - 400):k]
    if x.bars.get(15):
        b = x.bars[15][-1]; h = m.spreads.get(b[0], b[4] * .0002) / 2
        x.quote = {"bid": b[4] - h, "ask": b[4] + h, "mid": b[4], "ts": t, "tradeable": t - (b[0] + 900) < 1800}
    return x


def run(day, markets, lab=None, progress=lambda p: None, note=""):
    """day: 'YYYY-MM-DD' (UTC). markets: {sym: Market with full bars and .spreads {15m start: ask-bid}}. Returns what the page plays."""
    from . import service as V
    start = int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()); end = start + 86400
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False).name
    def db():
        c = sqlite3.connect(f); c.row_factory = sqlite3.Row; return c
    try:
        with db() as con:
            con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
            con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,received TEXT,symbol TEXT,side TEXT,entry REAL,sl REAL,tp1 REAL,tp2 REAL,score REAL,setup TEXT,status TEXT,upd_bar INTEGER,r_out REAL)")
        sc = V.Scanner(types.SimpleNamespace(db=db, agents=types.SimpleNamespace(NEWS={}), TG_TOKEN="", TG_CHAT=""))
        if lab: sc.lab.data = lab
        sc.auto, sc.src.mode, sc.src.status, frames, held, banked = True, "oanda", {"oanda": "replay"}, [], {}, 0.0
        risk = B.rules()["risk_pct"] / 100 * B.PAPER_BALANCE

        def settle(closed):
            nonlocal banked
            for t in closed:
                if (t["sym"], t["side"], t["setup"]) in held: held.pop((t["sym"], t["side"], t["setup"])); banked += t["r"]

        def account(t):
            live = {(x["sym"], x["side"], x["setup"]): x["live_r"] or 0 for x in B.rows(db, "SELECT * FROM scanner_paper WHERE status='OPEN'")}
            pos = [{"ticket": i, "sym": k[0], "side": k[1], "magic": 20270202, "comment": "HZS" + i, "lots": 0, "open": 0, "sl": 0, "tp": 0, "profit": round(live.get(k, 0) * risk, 2)} for k, i in held.items()]
            sc.bridge = {"at": t, "demo": True, "algo": True, "hedging": True, "stop_latched": False, "currency": "GBP", "server": "Replay", "login_tail": "demo", "login_hash": "replay", "balance": B.PAPER_BALANCE + banked * risk,
                         "equity": B.PAPER_BALANCE + banked * risk + sum(p["profit"] for p in pos), "day_start": B.PAPER_BALANCE, "positions": pos, "symbols": {}, "bots": {}}
        t = start + 60
        while t < end:
            sc.src.markets = {s: at(m, t) for s, m in markets.items()}
            sc.src.markets = {s: m for s, m in sc.src.markets.items() if m.quote}
            account(t); _, closed = sc.compute(t, {"calendar_valid": True, "calendar_at": dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()}); settle(closed)
            for i in B.ideas(db, "state='WAITING'"):
                held[(i["sym"], i["side"], i["setup"])] = i["id"]
                with db() as con: con.execute("UPDATE scanner_ideas SET state='FILLED',sent=?,decided_by='auto' WHERE id=?", (t, i["id"]))
                B.note(db, "order", f"{i['sym']} {i['side']} sent to the demo account: {i['setup']}", t)
            account(t); B.settle_filled(db, sc.bridge, t)
            if (t - start - 60) % FRAME == 0 or t + STEP >= end: frames.append({"t": t, "data": sc.view(True, t)})
            progress((t - start) / 86400 * .95); t += STEP
        auto = {(i["sym"], i["side"], i["setup"]) for i in B.ideas(db, "decided_by='auto'", limit=500)}
        last = max(m.bars[15][-1][0] + 900 for m in markets.values() if m.bars.get(15)); after = t
        while after < last and B.rows(db, "SELECT 1 FROM scanner_paper WHERE status='OPEN' LIMIT 1"):          # nothing new is opened, only followed
            after = min(last, after + 3600); need = {x["sym"] for x in B.rows(db, "SELECT sym FROM scanner_paper WHERE status='OPEN'")}
            B.track_paper(db, {s: at(markets[s], after) for s in need}, after)
        rows = [[int(x["opened"]), int(x["closed"]) if x["closed"] else None, x["sym"], 1 if x["side"] == "BUY" else -1, x["setup"], float(f"{x['entry']:.6g}"), float(f"{x['exit']:.6g}") if x["exit"] else None,
                 round(x["r"] if x["r"] is not None else x["live_r"] or 0, 2), x["status"], int((x["sym"], x["side"], x["setup"]) in auto)] for x in B.rows(db, "SELECT * FROM scanner_paper ORDER BY opened,id")]
        total = lambda a: round(sum(x[7] for x in rows if x[9] == a and x[1]), 2)
        return {"date": day, "label": dt.date.fromisoformat(day).strftime("%A %-d %B %Y"), "note": note, "markets": len(markets), "frames": frames, "trades": rows, "total_r": total(1), "paper_r": total(0), "open_at_end": sum(not x[1] for x in rows), "after": after}
    finally:
        try: os.unlink(f)
        except OSError: pass


def day_of(v):
    """A checked date, or None."""
    try:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", str(v or "")): return None
        d = dt.date.fromisoformat(str(v))
        return str(d) if dt.date(2019, 1, 1) <= d < dt.datetime.now(dt.timezone.utc).date() else None
    except ValueError: return None


def candles(payload):
    """OANDA bid/ask candles -> (mid rows with volume, {start: closing spread})."""
    rows, sp = [], {}
    for x in (payload or {}).get("candles", []):
        try:
            if x.get("complete") is not True: continue
            b, a = ([float(x[s][k]) for k in "ohlc"] for s in ("bid", "ask")); o, h, l, c = ((p + q) / 2 for p, q in zip(b, a)); t = int(_iso(x["time"]))
            if c > 0 and all(map(math.isfinite, (o, h, l, c))): rows.append((t, o, max(h, o, c), min(l, o, c), c, float(x.get("volume") or 0))); sp[t] = max(0.0, a[3] - b[3])
        except (KeyError, TypeError, ValueError): continue
    return rows, sp


class Desk:
    """One replay at a time, in the background. The last ten finished ones are kept."""
    def __init__(self, sc): self.sc, self.job = sc, None

    def saved(self, day):
        got = B.rows(self.sc.S.db, "SELECT data FROM scanner_replays WHERE date=?", (day,)); return gzip.decompress(got[0]["data"]) if got else None

    def status(self, day):
        if not day: return json.dumps({"state": "failed", "progress": 0, "message": "Pick a day from 1 January 2019 up to yesterday."}).encode()
        done, j = self.saved(day), self.job
        if done: return b'{"state":"ready","progress":1,"message":"","data":' + done + b"}"
        if j and j["day"] == day: return json.dumps({k: j[k] for k in ("state", "progress", "message")}).encode()
        return b'{"state":"none","progress":0,"message":""}'

    def start(self, day):
        if not day: return False, "Pick a day from 1 January 2019 up to yesterday."
        if self.saved(day): return True, "Ready."
        if self.job and self.job["state"] == "running": return self.job["day"] == day, "Already building " + self.job["day"] + "."
        cfg = self.sc.src.oanda_cfg() if self.sc.src.mode == "oanda" else None
        if not cfg: return False, "Replays need the OANDA price feed, and it isn't connected."
        self.job = {"day": day, "state": "running", "progress": 0, "message": "Downloading that day's prices"}
        self.job["task"] = asyncio.get_running_loop().create_task(self.build(self.job, cfg, [m for m in self.sc.src.markets.values() if m.source == "oanda"]))
        return True, "Started. It takes a few minutes."

    async def build(self, job, cfg, live):
        try:
            t0 = dt.datetime.fromisoformat(job["day"]).replace(tzinfo=dt.timezone.utc).timestamp(); ms = {}
            async with httpx.AsyncClient(timeout=30) as client:
                async def get(m, gran, a, b):
                    rows, sp, step, t = [], {}, 900 if gran == "M15" else 3600, a
                    while t < b:
                        r = await client.get(f"{cfg[0]}/instruments/{m.code}/candles", headers={"Authorization": "Bearer " + cfg[1]}, params={"price": "BA", "granularity": gran, "from": str(int(t)), "to": str(int(min(b, t + 4900 * step)))})
                        r.raise_for_status(); x, y = candles(r.json()); rows += x; sp.update(y); t += 4900 * step; await asyncio.sleep(.05)
                    return rows, sp
                for k, m in enumerate(live):
                    job["progress"] = round(.5 * k / len(live), 3); end = min(time.time() - 60, t0 + 9 * 86400)
                    try: (h1, _), (m15, sp) = await get(m, "H1", t0 - 560 * 86400, end), await get(m, "M15", t0 - 9 * 86400, end)
                    except httpx.HTTPError: continue
                    if len(h1) < 3000 or len(m15) < 100: continue
                    x = U.Market(m.sym, m.group, m.source, m.code, m.name, m.currencies, m.badge, m.digits); x.spreads = sp
                    x.bars = {15: m15, 60: h1, 240: resample(h1, 240, 2e9), 1440: resample(h1, 1440, 2e9)}; ms[m.sym] = x
            if len(ms) < 10: raise RuntimeError("too few markets had prices for that day")
            job["message"] = "Replaying the day"
            def tick(p): job["progress"] = round(.5 + p / 2, 3)
            lab, why = H.picks_on(t0, self.sc.lab.data)
            note = f"Real OANDA bid and ask prices on {len(ms)} markets. {why} The news filter is off because old news calendars aren't kept. Coins from Kraken are left out because Kraken doesn't keep old candles."
            data = await asyncio.to_thread(lambda: json.dumps(run(job["day"], ms, lab, tick, note), separators=(",", ":")).encode())
            with self.sc.S.db() as con:
                con.execute("INSERT OR REPLACE INTO scanner_replays VALUES(?,?,?)", (job["day"], time.time(), gzip.compress(data, 6)))
                con.execute("DELETE FROM scanner_replays WHERE date NOT IN (SELECT date FROM scanner_replays ORDER BY made DESC LIMIT 10)")
            job.update(state="ready", progress=1)
        except Exception as exc:
            job.update(state="failed", message="That day couldn't be replayed: " + (str(exc)[:100] if isinstance(exc, RuntimeError) else type(exc).__name__))
