"""Marks each index dip as lined up or not, and keeps the two apart on paper. A record only: it never changes what is traded or how big.

Lined up = the index is above its 200-day average, and both the dollar and US 10-year real yields are lower than 60 trading days ago.
Found on old data on 25 Dec 2026 (see SCANNER.md), so only trades opened after that can prove it. The settings are fixed: changing them restarts the test.
"""
import datetime as dt
import json
import math

from . import book as B

URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
BACK, LONG, EVERY, STALE = 60, 200, 6 * 3600, 8                                  # trading days, days in the average, seconds between looks, days before a yield is too old
WEIGHTS = {"EURUSD": -.576, "USDJPY": .136, "GBPUSD": -.119, "USDCAD": .091, "USDSEK": .042, "USDCHF": .036}      # the US dollar index
PAST = [{"years": "2015 to 2026", "yes": [81, .370], "no": [586, .185]}, {"years": "2004 to 2014", "yes": [65, .311], "no": [355, -.192]}]
NEED = 30
day = lambda t: int(t // 86400)
weekday = lambda d: (d + 3) % 7 < 5
iso = lambda d: dt.date.fromordinal(719163 + d).isoformat()


def parse(text):
    """FRED's file -> [(day number, yield)]. Holidays are blank."""
    out = []
    for line in str(text).splitlines()[1:]:
        try: a, b = line.split(",")[:2]; v = float(b); d = dt.date.fromisoformat(a).toordinal() - 719163
        except ValueError: continue
        if -10 < v < 20: out.append((d, v))
    return sorted(out)


def dollar(markets, today):
    """[(day, index)] from closed daily bars before today."""
    cols = {}
    for s in WEIGHTS:
        m = markets.get(s); c = {day(b[0]): b[4] for b in (m.bars.get(1440) or [])} if m else {}
        if len(c) < BACK + 5: return []
        cols[s] = c
    days = sorted({d for c in cols.values() for d in c if d < today and weekday(d)}); last, out = {}, []
    for d in days:
        for s, c in cols.items(): last[s] = c.get(d, last.get(s))
        if len(last) == len(WEIGHTS) and all(last.values()): out.append((d, 50.14348112 * math.exp(sum(math.log(last[s]) * w for s, w in WEIGHTS.items()))))
    return out


def change(series, upto):
    """(last value, value BACK trading days before it, day of the last one), using nothing dated after `upto`."""
    x = [q for q in series if q[0] <= upto]; return (x[-1][1], x[-1 - BACK][1], x[-1][0]) if len(x) > BACK else None


class Drivers:
    def __init__(self, db):
        self.db, self.tried, self.now = db, 0, None
        with db() as con: r = con.execute("SELECT v FROM settings WHERE k='scanner_yields'").fetchone()
        try: self.yields = [tuple(q) for q in json.loads(r[0])] if r else []
        except (ValueError, TypeError): self.yields = []

    async def refresh(self, client, now):
        if now - self.tried < EVERY: return
        self.tried = now
        try: r = await client.get(URL, params={"id": "DFII10", "cosd": iso(day(now) - 200)}, timeout=20, follow_redirects=True)
        except Exception as e: print("HAZWAY_YIELDS", type(e).__name__, flush=True); self.tried = now - EVERY + 1800; return
        got = parse(r.text) if r.status_code == 200 else []
        if len(got) <= BACK: print("HAZWAY_YIELDS", r.status_code, len(got), flush=True); self.tried = now - EVERY + 1800; return
        self.yields = got
        with self.db() as con: con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('scanner_yields',?)", (json.dumps(got),))

    def update(self, markets, now):
        """Yields are published a day late, so the newest one used is from two days back, exactly as in the test."""
        t = day(now); a, b = change(dollar(markets, t), t - 1), change(self.yields, t - 2)
        if a and t - a[2] > STALE: a = None
        if b and t - b[2] > STALE: b = None
        one = lambda x, n: x and {"now": round(x[0], n), "was": round(x[1], n), "falling": x[0] < x[1], "day": iso(x[2])}
        self.now = {"dollar": one(a, 1), "yields": one(b, 2)}; return self.now

    def tag(self, spec, m):
        """1 lined up, 0 not, None for other strategies or when something is missing."""
        if spec[0] != "INDICES" or spec[1] != "Stretch fade" or not self.now or not self.now["dollar"] or not self.now["yields"]: return None
        c = [b[4] for b in (m.bars.get(1440) or [])][-LONG:]
        if len(c) < LONG: return None
        return int(c[-1] > sum(c) / LONG and self.now["dollar"]["falling"] and self.now["yields"]["falling"])

    def view(self):
        """The paper record, kept in two halves. Says nothing until each has enough trades."""
        got = {1: [], 0: []}; op = {1: 0, 0: 0}
        for x in B.rows(self.db, "SELECT lined,r,status FROM scanner_paper WHERE lined IS NOT NULL"):
            if x["status"] == "OPEN": op[x["lined"]] += 1
            elif x["r"] is not None: got[x["lined"]].append(x["r"])
        def half(k): r = got[k]; return {"n": len(r), "open": op[k], "avg": round(sum(r) / len(r), 3) if r else None, "win": round(sum(v > 0 for v in r) / len(r), 3) if r else None}
        a, b = got[1], got[0]; say = "early"
        if len(a) >= NEED and len(b) >= NEED:
            va, vb = (sum((v - sum(r) / len(r)) ** 2 for v in r) / (len(r) - 1) / len(r) for r in (a, b)); z = (sum(a) / len(a) - sum(b) / len(b)) / math.sqrt(va + vb) if va + vb > 0 else 0
            say = "holding" if z >= 2 else "wrong" if z <= -1 else "unclear"
        n = self.now or {}; return {"dollar": n.get("dollar"), "yields": n.get("yields"), "yes": half(1), "no": half(0), "need": NEED, "say": say, "past": PAST}
