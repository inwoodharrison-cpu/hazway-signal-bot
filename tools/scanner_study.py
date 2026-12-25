"""Does the scanner's rule set make money? Replays the live rules hour by hour over real candles (Yahoo, about 60 days of M15).

    python tools/scanner_study.py candles.pkl        # downloads once, then reuses the file

Same code as the live scan: E.score, E.rank, E.plan and B.paper_step. Honest limits: spreads are ASSUMED (history has no
bid/ask), metals/indices/energy are futures or cash proxies for the broker's CFDs, crypto is left out, news is not filtered,
and 60 days is one market mood. Trades overlap, so the error bars are, if anything, too narrow.
"""
import asyncio
import bisect
import os
import pickle
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import book as B, engine as E, service as V, sources as SRC, universe as U
from tools.scanner_replay import SPREAD_ATR


async def download():
    import httpx
    out, gate = {}, asyncio.Semaphore(3)
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "Mozilla/5.0"}) as c:
        async def get(code, iv, rng):
            for k in range(4):
                r = await c.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{code}", params={"interval": iv, "range": rng})
                if r.status_code == 429: await asyncio.sleep(5 * (k + 1)); continue
                r.raise_for_status(); x = r.json()["chart"]["result"][0]; q = x["indicators"]["quote"][0]
                return [(t, *v, w or 0) for t, *v, w in zip(x["timestamp"], q["open"], q["high"], q["low"], q["close"], q["volume"]) if None not in v]
            raise RuntimeError("rate limited")
        async def one(m):
            async with gate:
                try:
                    now = time.time()
                    a, b, d = await get(m.code, "15m", "60d"), await get(m.code, "60m", "1y"), await get(m.code, "1d", "3y")
                    h1 = SRC.resample(SRC.clean(b), 60, now)
                    out[m.sym] = (m.group, {15: SRC.clean(x for x in a if x[0] % 900 == 0), 60: h1, 240: SRC.resample(h1, 240, now), 1440: SRC.clean((x[0] // 86400 * 86400, *x[1:]) for x in d)})
                except Exception as exc: print("skipped", m.sym, type(exc).__name__)
        await asyncio.gather(*(one(m) for m in U.from_yahoo()))
    return out


def run(data, max_corr=.85, min_score=70):
    starts = {s: {tf: [b[0] for b in rows] for tf, rows in bars.items()} for s, (_, bars) in data.items()}
    t0 = min(b[15][0][0] for _, b in data.values() if b[15]) + 3 * 86400
    t1 = max(b[15][-1][0] for _, b in data.values() if b[15])
    trades, open_until = [], {}
    t = t0 // 3600 * 3600
    while t < t1:
        t += 3600
        if not V.session(t)["open"]: continue
        sc, bars_at, scored, rets, path = {}, {}, {}, {}, {}
        for s, (g, bars) in data.items():
            cut = {tf: rows[max(0, k - 260):k] for tf, rows in bars.items() for k in [bisect.bisect_right(starts[s][tf], t - tf * 60)]}
            if not cut[15] or t - cut[15][-1][0] > 3600: continue
            x = E.score(cut)
            if x: sc[s], bars_at[s], path[s] = x, cut, E.path(cut)[-1]; rets[s] = E.returns(cut[60])
        avg = {}
        for s in sc: avg.setdefault(data[s][0], []).append(path[s])
        for s in sc:
            v = avg[data[s][0]]
            scored[s] = {"raw": sc[s]["raw"], "group": data[s][0], "spread_atr": SPREAD_ATR[data[s][0]], "edge": path[s] - sum(v) / len(v) if len(v) > 2 else None}
        R = E.rank(scored, rets=rets, max_corr=max_corr)
        for side, syms in (("BUY", R["longs"]), ("SELL", R["shorts"])):
            for s in syms:
                st = sc[s]["raw"] if side == "BUY" else 100 - sc[s]["raw"]
                if st < min_score or open_until.get((s, side), 0) > t: continue
                px, a = bars_at[s][15][-1][4], E.atr(bars_at[s][60]); h = a * SPREAD_ATR[data[s][0]] / 2
                p = E.plan(bars_at[s], side, px - h, px + h)
                if not p["ready"] or p["problem"]: continue
                k = bisect.bisect_left(starts[s][15], t)
                tr = {"side": side, "entry": p["entry"], "stop": p["stop"], "target": p["target"], "spread": 2 * h, "opened": t, "last_bar": t, "live_r": 0}
                fut = data[s][1][15][k:k + 480]
                res = B.paper_step(tr, fut, None, t)
                if res[0] == "OPEN":
                    if len(fut) < 480: open_until[(s, side)] = t1 + 1; continue        # unfinished at the end of the data: not counted
                    sgn = 1 if side == "BUY" else -1
                    res = ("TIME", None, sgn * (fut[-1][4] - sgn * h - p["entry"]) / abs(p["entry"] - p["stop"]), fut[-1][0])
                open_until[(s, side)] = res[3] + 4 * 3600
                trades.append({"t": t, "s": s, "g": data[s][0], "side": side, "tag": p["tag"], "score": st, "r": res[2], "how": res[0]})
    return trades


def table(name, trades, key):
    print("\n" + name)
    by = {}
    for x in trades: by.setdefault(key(x), []).append(x["r"])
    for k, v in sorted(by.items(), key=lambda kv: str(kv[0])):
        st = B.stats(v); se = (st["avg"] - st["low"]) / 2 if st["low"] is not None else 0
        print(f"  {str(k):22} {st['n']:5} trades  win {st['win']*100:4.0f}%  avg {st['avg']:+.3f}R ± {se:.3f}")


if __name__ == "__main__":
    f = sys.argv[1]
    if not os.path.exists(f): pickle.dump(asyncio.run(download()), open(f, "wb"))
    data = pickle.load(open(f, "rb")); tr = run(data)
    print(len(data), "markets", len(tr), "trades")
    table("ALL", tr, lambda x: "all"); table("SETUP", tr, lambda x: x["tag"]); table("GROUP", tr, lambda x: x["g"])
    mid = sorted(x["t"] for x in tr)[len(tr) // 2]
    table("HALVES", tr, lambda x: "first half" if x["t"] < mid else "second half"); table("SCORE", tr, lambda x: int(x["score"] // 5 * 5)); table("GOLD", [x for x in tr if x["s"] == "XAUUSD"], lambda x: "XAUUSD")
