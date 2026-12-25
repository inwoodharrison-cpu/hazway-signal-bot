"""Daily trend following across many markets, tested the strict way.

    python tools/trend_study.py daily.pkl

1. The rule family and the eight variants below were written down before any result was seen.
2. The variant is chosen on data up to the end of 2014 only (best average R per trade divided by its error).
3. That one variant is then scored once on 2015 onwards.

Costs: assumed spread and slippage per side plus a yearly financing charge while a trade is held. Energy, bonds and crops are left
out because Yahoo's joined-up futures have price jumps between contracts that would fake profits. Entries are at the next day's
open, stops fill at the worse of the stop and the open, and one market holds one trade at a time.
"""
import asyncio
import datetime as dt
import math
import os
import pickle
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import sources as SRC, universe as U

GROUPS = ("FX MAJORS", "FX CROSSES", "METALS", "INDICES", "CRYPTO")
COST = {"FX MAJORS": .00015, "FX CROSSES": .0004, "METALS": .0004, "INDICES": .0003, "CRYPTO": .0015}       # per side, share of price
FINANCE = {"FX MAJORS": .02, "FX CROSSES": .03, "METALS": .06, "INDICES": .06, "CRYPTO": .15}               # per year, charged both ways
PEGGED = {"USDHKD", "USDDKK", "EURDKK", "HKDJPY", "EURHKD", "GBPHKD", "AUDHKD", "USDCNH", "USDTRY", "EURTRY"}
CRYPTO = {"BTC-USD": "BTCUSD", "ETH-USD": "ETHUSD", "LTC-USD": "LTCUSD", "XRP-USD": "XRPUSD", "SOL-USD": "SOLUSD", "ADA-USD": "ADAUSD", "DOGE-USD": "DOGEUSD", "LINK-USD": "LINKUSD"}
SPLIT = dt.datetime(2015, 1, 1, tzinfo=dt.timezone.utc).timestamp()
VARIANTS = [(n, trail, filt) for n in (50, 100) for trail in (3, 5) for filt in (False, True)]               # breakout days, trailing stop in ATRs, 200-day filter


async def download():
    import httpx
    out, gate = {}, asyncio.Semaphore(3)
    jobs = [(m.code, m.sym, m.group) for m in U.from_yahoo() if m.group in GROUPS and m.sym not in PEGGED] + [(c, s, "CRYPTO") for c, s in CRYPTO.items()]
    alt = {"NQ=F": "^NDX", "ES=F": "^GSPC", "YM=F": "^DJI", "RTY=F": "^RUT", "NKD=F": "^N225"}                                # cash indices: no contract jumps
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "Mozilla/5.0"}) as c:
        async def one(code, sym, group):
            async with gate:
                try:
                    for k in range(5):
                        r = await c.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{alt.get(code, code)}", params={"interval": "1d", "period1": 915148800, "period2": 1798156800})
                        if r.status_code != 429: break
                        await asyncio.sleep(4 * (k + 1))
                    r.raise_for_status(); x = r.json()["chart"]["result"][0]; q = x["indicators"]["quote"][0]
                    rows = SRC.clean((t, *v, 0) for t, *v in zip(x["timestamp"], q["open"], q["high"], q["low"], q["close"]) if None not in v)
                    good = []
                    for b in rows:                                       # drop obvious bad ticks: a day over eight times the recent range
                        rng = np.mean([y[2] - y[3] for y in good[-20:]]) if len(good) >= 20 else None
                        if rng and max(b[2], good[-1][4]) - min(b[3], good[-1][4]) > 8 * rng and abs(b[4] / good[-1][4] - 1) < .02:
                            b = (b[0], b[1], max(b[1], b[4]), min(b[1], b[4]), b[4], 0)
                        good.append(b)
                    if len(good) > 600: out[sym] = (group, good)
                except Exception as e: print("skipped", sym, type(e).__name__)
        await asyncio.gather(*(one(*j) for j in jobs))
    return out


def trades(rows, group, n, trail, filt):
    t, o, h, l, c = (np.array([r[i] for r in rows], float) for i in range(5))
    tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1]))); tr = np.r_[tr[0], tr]
    atr = np.convolve(tr, np.ones(20) / 20)[:len(tr)]
    cs = np.r_[0, np.cumsum(c)]
    out, i = [], 220
    while i < len(c) - 1:
        s200 = (cs[i + 1] - cs[i - 199]) / 200
        side = 1 if c[i] > h[i - n:i].max() else -1 if c[i] < l[i - n:i].min() else 0
        if not side or atr[i] <= 0 or (filt and side * (c[i] - s200) <= 0): i += 1; continue
        e = o[i + 1] * (1 + side * COST[group]); risk = trail * atr[i]; stop = e - side * risk; best = e; j = i + 1; x = None
        while j < len(c):
            worst = l[j] if side > 0 else h[j]
            if side * (worst - stop) <= 0:
                x = o[j] if side * (o[j] - stop) < 0 and j > i + 1 else stop; break
            best = max(best, h[j]) if side > 0 else min(best, l[j])
            stop = max(stop, best - trail * atr[j]) if side > 0 else min(stop, best + trail * atr[j])
            j += 1
        if x is None: break                                              # still open at the end: not counted
        x *= 1 - side * COST[group]
        fin = FINANCE[group] * (t[j] - t[i + 1]) / 31557600 * e
        out.append((t[i + 1], t[j], side, (side * (x - e) - fin) / risk, group)); i = j + 1
    return out


def summary(tr):
    r = np.array([x[3] for x in tr])
    if len(r) < 5: return None
    by = {}                                                              # trades that overlap move together, so error bars come from calendar quarters
    for x in tr: k = int(x[1] // 7889400); by.setdefault(k, []).append(x[3])
    q = np.array([sum(v) for v in by.values()]); se = q.std(ddof=1) * math.sqrt(len(q)) / len(r)
    cum = np.cumsum([x[3] for x in sorted(tr, key=lambda x: x[1])]); dd = (np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]).max()
    return dict(n=len(r), win=(r > 0).mean(), avg=r.mean(), se=se, t=r.mean() / se, total=r.sum(), dd=dd)


def show(name, tr):
    s = summary(tr)
    print(f"  {name:26}" + (" too few" if not s else f"{s['n']:6} trades  win {s['win']*100:3.0f}%  avg {s['avg']:+.3f}R ± {s['se']:.3f}  (t {s['t']:+.1f})  total {s['total']:+7.0f}R  worst drop {s['dd']:.0f}R"))


if __name__ == "__main__":
    f = sys.argv[1]
    if not os.path.exists(f): pickle.dump(asyncio.run(download()), open(f, "wb"))
    data = pickle.load(open(f, "rb"))
    print(len(data), "markets from", dt.datetime.fromtimestamp(min(r[0][0] for _, r in data.values()), dt.timezone.utc).date())
    res = {v: [x for g, rows in data.values() for x in trades(rows, g, *v)] for v in VARIANTS}
    print("\nCHOOSING (entries before 2015 that also closed before 2015)")
    ins = {v: [x for x in tr if x[1] < SPLIT] for v, tr in res.items()}
    for v in VARIANTS: show(str(v), ins[v])
    pick = max(VARIANTS, key=lambda v: summary(ins[v])["t"]); oos = [x for x in res[pick] if x[0] >= SPLIT]
    print("\nCHOSEN", pick, "\n\nUNSEEN YEARS (2015 on)"); show("chosen rule", oos)
    for g in GROUPS: show(g, [x for x in oos if x[4] == g])
    show("longs", [x for x in oos if x[2] > 0]); show("shorts", [x for x in oos if x[2] < 0]); show("without crypto", [x for x in oos if x[4] != "CRYPTO"])
    print("\nBY YEAR closed"); yr = {}
    for x in oos: yr.setdefault(dt.datetime.fromtimestamp(x[1], dt.timezone.utc).year, []).append(x[3])
    print("  " + "  ".join(f"{y}: {sum(v):+.0f}R" for y, v in sorted(yr.items())))
    print("\nFOR INTEREST, every other variant on the unseen years (not used to choose)")
    for v in VARIANTS: show(str(v), [x for x in res[v] if x[0] >= SPLIT])
