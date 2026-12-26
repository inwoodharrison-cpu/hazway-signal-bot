"""US shares on paper: buy a sharp dip in a strong, heavily traded company, sell the bounce. Paper only: nothing here can reach MT5.

Rules, fixed on 26 Dec 2026 before the first trade (tools/shares, SCANNER.md). Changing any of them restarts the record.
  * S&P 500 members, the 100 with the most money traded over 50 days.
  * Among the strongest fifth of the whole index over 12 months, leaving out the last month.
  * RSI(2) under 10 at the close, and the S&P 500 above its 200-day average.
  * US only: not if the company reported results in the last three sessions (SEC filings). Those dips are news, and bounced less.
  * Buy at the next open, deepest dip first, up to 20 at once, a twentieth of the account each.
  * Sell at the open after a close above the 5-day average, or after 10 days. Emergency stop 6 ATR below the entry.
Picks are written down before the market opens. If the server missed a night, that night's picks are skipped, never filled in later.
"""
import asyncio
import datetime as dt
import json
import os
from zoneinfo import ZoneInfo

import httpx
import numpy as np

from . import book as B

NY = ZoneInfo("America/New_York")
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range=2y&interval=1d&events=div,split"
SLOTS, TOP, STRONG, DIP, HOLD, STOP = 20, 100, .8, 10, 10, 6
COST, SLIP, FIN = .0015, .0003, .065                     # round trip when Vantage's spread isn't known; extra on top when it is; financing a year
NEED, RETRY, GOOD = 100, 1800, .9
TEST = {"a": {"years": "2000 to 2015", "year": .067, "drop": .12, "n": 3203, "win": .68}, "b": {"years": "2016 to 2026", "year": .070, "drop": .26, "n": 2876, "win": .66}, "avg": .0060, "week": 5.0}
LIST = [tuple(x) for x in json.load(open(os.path.join(os.path.dirname(__file__), "sp500.json"), encoding="utf-8"))]
NAMES = {s: (n, g) for s, n, g in LIST}
CIK = json.load(open(os.path.join(os.path.dirname(__file__), "sp500_cik.json")))
SEC, FRESH = "https://data.sec.gov/submissions/CIK{:010d}.json", 3
WORLD = json.load(open(os.path.join(os.path.dirname(__file__), "shares_world.json"), encoding="utf-8"))
# The same rules abroad. Smaller lists, so no busiest-100 step, and ten places at a tenth each. The UK was tested too and left out: it lost money on 2016 to 2026.
REGIONS = {"US": {"name": "United States", "tz": "America/New_York", "open": (9, 30), "ready": (16, 20), "index": "SPY", "cur": "$", "slots": SLOTS, "good": GOOD, "least": 100, "test": TEST},
           "DE": {"name": "Germany", "tz": "Europe/Berlin", "open": (9, 0), "ready": (18, 10), "cur": "€"},
           "EU": {"name": "Rest of Europe", "tz": "Europe/Paris", "open": (9, 0), "ready": (18, 10), "cur": "€", "good": .7}, "JP": {"name": "Japan", "tz": "Asia/Tokyo", "open": (9, 0), "ready": (16, 10), "cur": "¥"}}
for k, r in REGIONS.items():
    if k != "US": r.update(index=WORLD[k]["index"], slots=10, least=25, test=WORLD[k].get("test")); r.setdefault("good", .85)
iso = lambda d: dt.date.fromordinal(719163 + int(d)).isoformat()


def opens(d, r="US"): return dt.datetime.combine(dt.date.fromordinal(719163 + int(d)), dt.time(*REGIONS[r]["open"]), ZoneInfo(REGIONS[r]["tz"])).timestamp()
def last_done(now, r="US"):
    """The newest day whose session is over there (with some minutes after the close, for the prices to settle)."""
    x = dt.datetime.fromtimestamp(now, ZoneInfo(REGIONS[r]["tz"])); d = x.date().toordinal() - 719163
    if x.time() < dt.time(*REGIONS[r]["ready"]): d -= 1
    while (d + 3) % 7 > 4: d -= 1
    return d


def parse(j):
    """Yahoo's chart reply -> rows of day, open, high, low, close (dividends added back), money traded."""
    r = j["chart"]["result"][0]; q = r["indicators"]["quote"][0]; a = r["indicators"]["adjclose"][0]["adjclose"]; off = r["meta"].get("gmtoffset", -18000)
    x = np.column_stack([(np.array(r["timestamp"], float) + off) // 86400] + [np.array([np.nan if v is None else v for v in c], float) for c in (q["open"], q["high"], q["low"], q["close"], q["volume"], a)])
    x = x[~np.isnan(x[:, [1, 2, 3, 4, 6]]).any(1)]; x = x[(x[:, 1:5] > 0).all(1) & (x[:, 6] > 0)]; f = x[:, 6] / x[:, 4]
    out = np.column_stack([x[:, 0], x[:, 1] * f, x[:, 2] * f, x[:, 3] * f, x[:, 6], np.nan_to_num(x[:, 5]) * x[:, 4], x[:, 4]])
    return out[np.unique(out[:, 0], return_index=True)[1]] if len(out) else out


def reacts(filings):
    """Days on which the market could first react to a company's results: 8-K filings with item 2.02."""
    out = []
    for form, items, at in zip(filings["form"], filings["items"], filings["acceptanceDateTime"]):
        if form == "8-K" and "2.02" in items: x = dt.datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(NY); out.append(x.date().toordinal() - 719163 + (x.hour >= 16))
    return out


def rsi2(c):
    u = v = 0.0
    for a, b in zip(c[:-1], c[1:]): d = b - a; u = .5 * u + .5 * max(d, 0); v = .5 * v + .5 * max(-d, 0)
    return 100 * u / (u + v + 1e-12)
def atr14(x):
    p = x[-15:-1, 4]; h, l = x[-14:, 2], x[-14:, 3]; return float(np.maximum(h - l, np.maximum(abs(h - p), abs(l - p))).mean())


def picks(data, spy, day, top=TOP, least=100):
    """Tonight's list for the next open, deepest dip first. Uses nothing after `day`."""
    s = spy[spy[:, 0] <= day]
    if len(s) < 200 or s[-1, 0] != day: return None
    up = bool(s[-1, 4] > s[-200:, 4].mean()); rows = []
    for k, x in data.items():
        x = x[x[:, 0] <= day]
        if len(x) < 253 or x[-1, 0] != day: continue
        rows.append((k, x[-22, 4] / x[-253, 4] - 1, x[-50:, 5].mean(), x))
    n = len(rows)
    if n < least: return None
    strong = {r[0]: (i + 1) / n for i, r in enumerate(sorted(rows, key=lambda r: r[1]))}; busy = {r[0] for r in sorted(rows, key=lambda r: -r[2])[:top or n]}; out = []
    for k, m, _, x in rows:
        if k not in busy or strong[k] <= STRONG: continue
        v = rsi2(x[:, 4])
        if v < DIP: out.append({"s": k, "rsi": round(v, 2), "year": round(m, 4), "atr": atr14(x) / float(x[-1, 4]), "close": float(x[-1, 6])})
    return {"day": int(day), "market_up": up, "seen": n, "busy": sorted(busy), "list": sorted(out, key=lambda p: p["rsi"]) if up else [], "dips": len(out)}


def leave(x, day, age):
    """Time to sell at the next open?"""
    c = x[x[:, 0] <= day, 4]; return bool(age >= HOLD or c[-1] > c[-5:].mean())


class Shares:
    def __init__(self, db, region="US"):
        self.region, self.r, self.key = region, REGIONS[region], "scanner_shares" + ("" if region == "US" else "_" + region)
        self.names = {k: v[0] for k, v in NAMES.items()} if region == "US" else dict(WORLD[region]["list"])
        self.db, self.data, self.spy, self.tried, self.busy, self.error = db, {}, None, 0, False, None
        with db() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS scanner_shares(id INTEGER PRIMARY KEY AUTOINCREMENT, sym TEXT, made REAL, signal INTEGER, day INTEGER, entry REAL, stop REAL, cost REAL,
                rsi REAL, year REAL, age INTEGER DEFAULT 0, selling INTEGER DEFAULT 0, live REAL DEFAULT 0, status TEXT DEFAULT 'OPEN', closed INTEGER, how TEXT, ret REAL)""")
            if "region" not in [q[1] for q in con.execute("PRAGMA table_info(scanner_shares)")]: con.execute("ALTER TABLE scanner_shares ADD COLUMN region TEXT NOT NULL DEFAULT 'US'")
            con.execute("CREATE UNIQUE INDEX IF NOT EXISTS scanner_shares_one ON scanner_shares(sym) WHERE status='OPEN'")
            con.execute("CREATE TABLE IF NOT EXISTS scanner_share_costs(sym TEXT PRIMARY KEY, spread REAL, n INTEGER, t REAL)")
        s = self.load(); self.done, self.next = s.get("done"), s.get("next")

    def load(self):
        with self.db() as con: r = con.execute("SELECT v FROM settings WHERE k=?", (self.key,)).fetchone()
        try: return json.loads(r[0]) if r else {}
        except (ValueError, TypeError): return {}

    # ── Vantage's real spreads, read through the bridge ──
    def watch(self):
        """Shares the bridge should quote: anything open or picked, then the busiest."""
        own = [r["sym"] for r in B.rows(self.db, "SELECT sym FROM scanner_shares WHERE status='OPEN' AND region='US'")]
        return list(dict.fromkeys(own + [p["s"] for p in (self.next or {}).get("list", [])] + (self.next or {}).get("top", [])))[:40]

    def quotes(self, syms, now):
        """Smoothed spread for each share. Only while the US market is open, when it is the real one."""
        x = dt.datetime.fromtimestamp(now, NY)
        if x.weekday() > 4 or not dt.time(9, 45) <= x.time() <= dt.time(15, 55): return
        near = lambda k, p: k not in self.data or abs(p / self.data[k][-1, 6] - 1) < .3                    # the same company, not a look-alike symbol
        got = [(k, (v["ask"] - v["bid"]) / v["ask"]) for k, v in syms.items() if k in self.names and v["ask"] > 0 and near(k, v["ask"])]
        if not got: return
        with self.db() as con:
            for k, s in got:
                if s < .05: con.execute("INSERT INTO scanner_share_costs VALUES(?,?,1,?) ON CONFLICT(sym) DO UPDATE SET spread=spread+(excluded.spread-spread)/MIN(n+1,500), n=n+1, t=excluded.t", (k, s, now))
    def costs(self): return {r["sym"]: r["spread"] for r in B.rows(self.db, "SELECT sym,spread FROM scanner_share_costs WHERE n>=20")}

    def fresh_results(self, s, day):
        """True if the company reported in the last three sessions, False if not, None if the filings couldn't be read."""
        d = None
        for _ in range(2):
            try: r = httpx.get(SEC.format(CIK[s]), headers={"User-Agent": "Hazway paper research (hazway-signal-bot-production.up.railway.app)"}, timeout=20); r.raise_for_status(); d = reacts(r.json()["filings"]["recent"]); break
            except Exception: pass
        if d is None: return None
        days = self.spy[self.spy[:, 0] <= day, 0][-FRESH - 1:]; return any(days[0] < x <= day for x in d)

    # ── once a night ──
    def due(self, now):
        d = last_done(now, self.region); return not self.busy and now - self.tried >= RETRY and (self.done is None or self.done < d or not self.data)

    async def refresh(self, client, now):
        self.busy, self.tried = True, now
        try:
            gate = asyncio.Semaphore(4); new = {}
            async def one(s):
                async with gate:
                    for k in range(2):
                        try:
                            r = await client.get(URL.format(s.replace(".", "-") if self.region == "US" else s.replace("^", "%5E")), headers={"User-Agent": "Mozilla/5.0"}); r.raise_for_status()
                            new[s] = await asyncio.to_thread(parse, r.json()); break
                        except Exception:
                            await asyncio.sleep(2 + 3 * k)
                    await asyncio.sleep(.15)
            ix = self.r["index"]; await one(ix)
            if ix not in new or not len(new[ix]): raise RuntimeError("no prices from Yahoo")
            if self.data and self.done is not None and int(new[ix][new[ix][:, 0] <= last_done(now, self.region), 0][-1]) <= self.done: self.error = None; return      # a holiday: nothing new
            await asyncio.gather(*(one(s) for s in self.names)); spy = new.pop(ix); lim = last_done(now, self.region)
            self.spy = spy[spy[:, 0] <= lim]; end = self.spy[-1, 0]                       # some exchanges open on days the index has no price for
            self.data = {k: v[v[:, 0] <= end] for k, v in new.items() if len(v) and v[0, 0] <= end}
            await asyncio.to_thread(self.step, now); self.error = None; print("HAZWAY_SHARES_OK", self.region, iso(self.done), len(self.data), "shares,", len(self.next["list"]), "picks", flush=True)
        except asyncio.CancelledError: raise
        except Exception as exc: self.error = str(exc)[:100] or type(exc).__name__; print("HAZWAY_SHARES_ERROR", self.region, type(exc).__name__, self.error, flush=True)
        finally: self.busy = False

    def step(self, now):
        """Bring the paper book up to the last finished session, then write down the next picks."""
        day = int(self.spy[-1, 0]); ready = sum(1 for x in self.data.values() if x[-1, 0] == day)
        if ready < (GOOD if self.region == "US" else self.r["good"]) * len(self.names): raise RuntimeError(f"only {ready} of {len(self.names)} shares have the latest prices")
        if self.done is not None and self.done >= day: return
        costs = self.costs(); days = [int(d) for d in self.spy[:, 0] if self.done is not None and d > self.done]
        p = picks(self.data, self.spy, day, TOP if self.region == "US" else None, self.r["least"])
        if p is None: raise RuntimeError("not enough history to pick from")
        top = sorted(p.pop("busy"), key=lambda s: -self.data[s][-50:, 5].mean())[:30]
        if self.region == "US":
            seen = {q["s"]: self.fresh_results(q["s"], day) for q in p["list"]}; p["left"] = [q["s"] for q in p["list"] if seen[q["s"]]]; p["list"] = [{**q, "checked": seen[q["s"]] is not None} for q in p["list"] if not seen[q["s"]]]
        p.update(made=now, top=top)
        with self.db() as con:
            for d in days: self._session(con, d, costs)
            con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (self.key, json.dumps({"done": day, "next": p}),))
        self.done, self.next = day, p

    def _session(self, con, d, costs):
        q = con.execute("SELECT id,sym,signal,day,entry,stop,cost,age,selling FROM scanner_shares WHERE status='OPEN' AND region=?", (self.region,)).fetchall()
        def close(i, px, base, cost, first, how):
            r = px / base - 1 - cost - FIN * (d - first) / 365; con.execute("UPDATE scanner_shares SET status='CLOSED',closed=?,how=?,ret=?,live=? WHERE id=?", (d, how, r, r, i))
        def mark(i, x, k, base, cost, first, stop, age, fresh):
            o, l, c = x[k, 1], x[k, 3], x[k, 4]; s = base * stop
            if l <= s: return close(i, s if fresh else min(o, s), base, cost, first, "emergency stop")
            con.execute("UPDATE scanner_shares SET age=?,live=?,selling=? WHERE id=?", (age + 1, c / base - 1 - cost - FIN * (d - first) / 365, int(leave(x, d, age + 1)), i))
        held, kept = 0, set()
        for i, s, sig, first, entry, stop, cost, age, selling in q:
            x = self.data.get(s); at = np.flatnonzero(x[:, 0] == d) if x is not None else []; b = np.flatnonzero(x[:, 0] == first) if x is not None else []
            if not len(b) or not len(at):
                if x is None or not len(x) or d - x[-1, 0] > 10:                    # delisted or bought: settle at the last price seen
                    live = con.execute("SELECT live FROM scanner_shares WHERE id=?", (i,)).fetchone()[0]; con.execute("UPDATE scanner_shares SET status='CLOSED',closed=?,how='no more prices',ret=? WHERE id=?", (d, live, i))
                else: held += 1
                continue
            k, base = int(at[0]), float(x[b[0], 1])                                 # the entry in today's adjusted prices, so splits and dividends are right
            if selling: close(i, x[k, 1], base, cost, first, "bounce" if x[k - 1, 4] > x[max(0, k - 5):k, 4].mean() else "10 days"); continue
            mark(i, x, k, base, cost, first, stop, age, False); held += 1; kept.add(s)            # one that hits its stop today keeps its place until tomorrow
        n = self.next
        prev = self.spy[self.spy[:, 0] < d, 0]
        if not n or not len(prev) or n["day"] != int(prev[-1]) or n["made"] >= opens(d, self.region): return
        have = kept | {r[0] for r in con.execute("SELECT sym FROM scanner_shares WHERE status='OPEN' AND region=?", (self.region,))}
        for p in n["list"]:
            if held >= self.r["slots"]: break
            x = self.data.get(p["s"]); at = np.flatnonzero(x[:, 0] == d) if x is not None else []
            if p["s"] in have or not len(at): continue
            k = int(at[0]); base = float(x[k, 1]); y = np.flatnonzero(x[:, 0] == n["day"]); c0 = float(x[y[0], 4]) if len(y) else base; stop = 1 - STOP * p["atr"] * c0 / base; cost = costs[p["s"]] + SLIP if p["s"] in costs else COST
            cur = con.execute("INSERT OR IGNORE INTO scanner_shares(sym,made,signal,day,entry,stop,cost,rsi,year,region) VALUES(?,?,?,?,?,?,?,?,?,?)", (p["s"], n["made"], n["day"], d, base * float(x[k, 6] / x[k, 4]), stop, cost, p["rsi"], p["year"], self.region))
            if cur.rowcount: held += 1; mark(cur.lastrowid, x, k, base, cost, d, stop, 0, True)

    # ── for the page ──
    def short(self):
        r = B.rows(self.db, "SELECT status,ret,live FROM scanner_shares WHERE region=?", (self.region,)); c = [q["ret"] for q in r if q["status"] == "CLOSED"]; o = [q["live"] for q in r if q["status"] == "OPEN"]
        return {"id": self.region, "name": self.r["name"], "open": len(o), "done": len(c), "picks": len((self.next or {}).get("list", [])), "account": round((sum(c) + sum(o)) / self.r["slots"], 5)}

    def view(self):
        R = B.rows(self.db, "SELECT * FROM scanner_shares WHERE region=? ORDER BY id", (self.region,)); C = [r for r in R if r["status"] == "CLOSED"]; O = [r for r in R if r["status"] == "OPEN"]; co = self.costs() if self.region == "US" else {}; n = self.next or {}
        name = lambda s: self.names.get(s, s); rs = [r["ret"] for r in C]; wk = {}
        for r in C: wk[(r["closed"] + 3) // 7] = wk.get((r["closed"] + 3) // 7, 0) + r["ret"]
        t = None
        if len(wk) >= 10: v = np.array([wk.get(k, 0) for k in range(min(wk), max(wk) + 1)]); t = float(v.mean() / (v.std(ddof=1) or 1e9) * len(v) ** .5)
        say = "early" if len(C) < NEED or t is None else "holding" if t >= 2 else "wrong" if t <= -1 else "unclear"
        row = lambda r: {"s": r["sym"], "n": name(r["sym"]), "day": iso(r["day"]), "entry": round(r["entry"], 2), "stop": round(r["entry"] * r["stop"], 2), "age": r["age"], "now": round(r["live"], 4), "selling": bool(r["selling"]), "rsi": r["rsi"], "year": r["year"],
                         **({"closed": iso(r["closed"]), "how": r["how"], "ret": round(r["ret"], 4)} if r["status"] == "CLOSED" else {})}
        return {"region": self.region, "name": self.r["name"], "cur": self.r["cur"], "ready": bool(n), "error": self.error, "busy": self.busy, "day": iso(self.done) if self.done else None, "up": n.get("market_up"), "seen": n.get("seen"), "dips": n.get("dips"), "left": [{"s": s, "n": name(s)} for s in n.get("left", [])], "made": n.get("made"), "slots": self.r["slots"], "need": NEED, "say": say, "test": self.r["test"],
                "picks": [{"s": p["s"], "n": name(p["s"]), "rsi": p["rsi"], "year": p["year"], "close": round(p["close"], 2), "cost": co.get(p["s"]), "checked": p.get("checked", True)} for p in n.get("list", [])], "open": [row(r) for r in O], "closed": [row(r) for r in C[::-1][:40]],
                "stats": {"n": len(C), "avg": round(sum(rs) / len(rs), 5) if rs else None, "win": round(sum(v > 0 for v in rs) / len(rs), 3) if rs else None, "account": round((sum(rs) + sum(r["live"] for r in O)) / self.r["slots"], 5)},
                "costs": {"n": len(co), "mid": round(sorted(co.values())[len(co) // 2], 5) if co else None, "used": COST}}

    def chart(self, s):
        """Daily candles in the shape chart.build gives, or None."""
        x = self.data.get(s)
        if x is None or len(x) < 30: return None
        dg = 2; r = lambda v: round(float(v), 3); o = [q for q in self.view()["open"] if q["s"] == s]; k = x[-1, 6] / x[-1, 4]; y = x[-300:]
        lv = [{"name": "20-day high", "price": r(x[-20:, 2].max() * k)}, {"name": "20-day low", "price": r(x[-20:, 3].min() * k)}, {"name": "1-year high", "price": r(x[-252:, 2].max() * k)}]
        return {"sym": s, "name": self.names.get(s, s), "group": "SHARES", "tf": 1440, "digits": dg, "bars": [[int(b[0]) * 86400, *(r(v * k) for v in b[1:5])] for b in y], "price": r(x[-1, 6]), "price_at": None, "live": False, "zones": [], "levels": lv, "vwap": [], "share": True,
                "trades": [{"kind": "paper", "side": "BUY", "setup": "Share dip", "entry": q["entry"], "stop": q["stop"], "target": None, "opened": None, "r": None} for q in o], "plan": None}
