"""New kinds of strategy, tested the strict way.

    python tools/new_ideas.py daily.pkl DATA

Every idea is published and every variant below was written down before any result was seen. The variant is chosen on the first
part of the data only, then that one is scored once on the rest. To be added, an idea needs a t-score of 2 or more on the part it was not chosen on.
Costs per side and overnight financing are charged throughout. Returns are per unit of risk: each holding is sized to 1% daily volatility.

  Trend         Moskowitz, Ooi and Pedersen (2012), time-series momentum: hold each market in the direction of its past return, change monthly
  Leaders       Jegadeesh and Titman (1993), Menkhoff et al (2012): buy the strongest third of a group, sell the weakest third, monthly
  Average       Faber (2007): own a market only while it is over its long average, checked monthly. Must beat simply owning it.
  Month end     Lakonishok and Smidt (1988): own indices over the turn of the month
  Pairs         Gatev, Goetzmann and Rouwenhorst (2006): when two related markets drift apart, trade the gap closing
And the strategy already in use, buying sharp index dips, on 1999 to 2014: years it has never been tested on, with two crashes.
"""
import collections
import datetime as dt
import math
import os
import pickle
import sys

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.dirname(HERE), HERE]
import numpy as np
import lab_history as LH
import trend_study as TS
from scanner import lab as L

ts = lambda y, m=1: dt.datetime(y, m, 1, tzinfo=dt.timezone.utc).timestamp()
DAY = 86400
PAIRS = [("NAS100", "SPX500"), ("SPX500", "US30"), ("NAS100", "US30"), ("GER40", "FRA40"), ("GER40", "EU50"), ("FRA40", "EU50"), ("UK100", "EU50"), ("AUDUSD", "NZDUSD"), ("EURUSD", "GBPUSD"),
         ("XAUUSD", "XAGUSD"), ("XAUUSD", "XPTUSD"), ("UKOIL", "USOIL"), ("BTCUSD", "ETHUSD"), ("BTCUSD", "LTCUSD")]


def score(days, a, b):
    """days: {day number: return in units of risk}. Judged by calendar month."""
    m = collections.defaultdict(float)
    for d, r in days.items():
        if a <= d * DAY < b: m[dt.datetime.fromtimestamp(d * DAY, dt.timezone.utc).strftime("%Y-%m")] += r
    x = np.array(list(m.values()))
    if len(x) < 24 or x.std() == 0: return {"t": 0.0, "sharpe": 0.0, "n": len(x)}
    c = np.r_[0, np.cumsum(x)]
    return {"t": round(float(x.mean() / x.std(ddof=1) * len(x) ** .5), 2), "sharpe": round(float(x.mean() / x.std(ddof=1) * 12 ** .5), 2), "up_years": f"{sum(v > 0 for v in by_year(m).values())}/{len(by_year(m))}", "n": len(x)}


def by_year(m):
    y = collections.defaultdict(float)
    for k, v in m.items(): y[k[:4]] += v
    return y


def grid(D, groups):
    """Close-to-close on one calendar, with volatility known the day before."""
    M = {}
    for s, (g, rows) in D.items():
        if g not in groups: continue
        t = np.array([r[0] // DAY for r in rows]); c = np.array([r[4] for r in rows], float); r = np.r_[0, np.diff(np.log(c))]; r = np.clip(r, -.25, .25)
        v = np.full(len(c), np.nan); e = np.nan
        for i in range(1, len(c)): e = r[i] ** 2 if np.isnan(e) else .97 * e + .03 * r[i] ** 2; v[i] = math.sqrt(e)
        M[s] = (g, t, c, r, v)
    return M


def hold(M, want):
    """want(s, i): -1, 0 or 1 decided on the close of the last day of each month, traded at the next close. {day: average risk-scaled return}"""
    tot, cnt = collections.defaultdict(float), collections.defaultdict(int)
    for s, (g, t, c, r, v) in M.items():
        pos = 0.0; nxt = None
        for i in range(300, len(c)):
            pnl = pos * r[i] - abs(pos) * TS.FINANCE[g] * (t[i] - t[i - 1]) / 365
            if nxt is not None: pnl -= abs(nxt - pos) * TS.COST[g]; pos = nxt; nxt = None
            if i + 1 < len(t) and (t[i] * DAY) // 1 and dt.date.fromordinal(719163 + int(t[i])).month != dt.date.fromordinal(719163 + int(t[i + 1])).month:
                w = want(s, i); nxt = w * min(5.0, .01 / max(v[i], 1e-4)) if w is not None else 0.0
            tot[int(t[i])] += pnl; cnt[int(t[i])] += 1
    return {d: tot[d] / cnt[d] * 100 for d in tot}


def study(name, variants, split, end):
    got = [(k, score(d, 0, split), score(d, split, end)) for k, d in variants]; best = max(got, key=lambda x: x[1]["t"])
    print(f"\n{name}\n  chosen on the first part: {best[0]}  first {best[1]}\n  ON THE PART IT NEVER SAW: {best[2]}   {'PASS' if best[2]['t'] >= 2 and best[1]['t'] > 1 else 'FAIL'}")
    for k, a, b in got: print("     ", k, "first t", a["t"], "| later t", b["t"])
    return best


if __name__ == "__main__":
    D = pickle.load(open(sys.argv[1], "rb")); split, end = ts(2015), ts(2030); ALL = ("FX MAJORS", "FX CROSSES", "METALS", "INDICES", "CRYPTO")
    M = grid(D, ALL); NF = {s: m for s, m in M.items() if not m[0].startswith("FX")}
    def trend(M, n, long): return hold(M, lambda s, i: (lambda x: x if x > 0 or not long else 0)(int(np.sign(M[s][2][i - 5] / M[s][2][i - n] - 1))) if i >= n else None)
    study("TREND, monthly", [((w, n, "long only" if lo else "both ways"), trend(m, n, lo)) for w, m in (("all markets", M), ("no currencies", NF)) for n in (126, 252) for lo in (False, True)], split, end)
    def leaders(gs, n):
        G = {s: m for s, m in M.items() if m[0] in gs}; at = {s: {int(d): i for i, d in enumerate(m[1])} for s, m in G.items()}; memo = {}
        def want(s, i):
            d = int(G[s][1][i])
            if d not in memo:
                x = []
                for q, m in G.items():
                    j = at[q].get(d)
                    if j is not None and j >= n: x.append(((m[2][j - 5] / m[2][j - n] - 1) / (m[4][j] * n ** .5), q))
                x.sort(); k = len(x) // 3; memo[d] = ({q for _, q in x[-k:]}, {q for _, q in x[:k]}) if k else (set(), set())
            return 1 if s in memo[d][0] else -1 if s in memo[d][1] else 0
        return hold(G, want)
    study("LEADERS AND LAGGARDS, monthly", [((w, n), leaders(gs, n)) for w, gs in (("currencies", ("FX MAJORS", "FX CROSSES")), ("indices", ("INDICES",)), ("everything", ALL)) for n in (126, 252)], split, end)
    IX = {s: m for s, m in M.items() if m[0] == "INDICES"}; own = hold(NF, lambda s, i: 1)
    def average(n): a = hold(NF, lambda s, i: int(NF[s][2][i] > NF[s][2][i - n:i].mean()) if i >= n else None); return {d: a[d] - own.get(d, 0) * .6 for d in a}       # it is in the market about 60% of the time
    study("LONG AVERAGE, against simply owning the same markets", [((n,), average(n)) for n in (150, 200)], split, end)
    def month_end(before, after):
        out, cnt = collections.defaultdict(float), collections.Counter()
        for s, (g, t, c, r, v) in IX.items():
            mo = np.array([dt.date.fromordinal(719163 + int(x)).month for x in t]); n = len(t); left = np.zeros(n, int); into = np.zeros(n, int); drift = 0.0
            for i in range(n - 2, -1, -1): left[i] = 0 if mo[i] != mo[i + 1] else left[i + 1] + 1
            for i in range(1, n): into[i] = 1 if mo[i] != mo[i - 1] else into[i - 1] + 1
            for i in range(300, n):
                on = left[i] < before or (0 < into[i] <= after); size = min(5.0, .01 / max(v[i - 1], 1e-4)); d = int(t[i])
                out[d] += size * ((1 if on else 0) - (before + after) / 21) * r[i] - (size * (2 * TS.COST[g] / (before + after) + TS.FINANCE[g] * (t[i] - t[i - 1]) / 365) if on else 0); cnt[d] += 1
        return {d: out[d] / cnt[d] * 100 for d in out}
    study("MONTH END ON INDICES, against owning them the same share of the time", [((b, a), month_end(b, a)) for b in (1, 4) for a in (3,)], split, end)

    # pairs, on hourly data so both sides are priced at the same moment
    H = {}
    for s in {x for p in PAIRS for x in p}:
        f = os.path.join(sys.argv[2], s + ".pkl")
        if os.path.exists(f): rows, sp, g = LH.load(f); H[s] = (g, {r[0]: (r[4], max(x, L.FLOOR[g] * r[4])) for r, x in zip(rows, sp)})
    def pairs(n, z_in, which):
        out = collections.defaultdict(float); used = 0; trades = 0
        for a, b in PAIRS:
            if a not in H or b not in H or not which(H[a][0]): continue
            A, B = H[a][1], H[b][1]; hours = [t for t in sorted(set(A) & set(B)) if t % DAY == 15 * 3600]; used += 1                        # 15:00 UTC, when all of these are open
            x, y = np.log([A[t][0] for t in hours]), np.log([B[t][0] for t in hours]); pos = 0; beta = 1.0; age = 0; size = 0.0; next_ = None
            for i in range(120, len(hours)):
                if pos:
                    out[int(hours[i] // DAY)] += size * pos * ((x[i] - x[i - 1]) - beta * (y[i] - y[i - 1])) - size * (L.FINANCE[H[a][0]] * 2) * (hours[i] - hours[i - 1]) / 31557600; age += 1
                bw = np.polyfit(y[i - 120:i], x[i - 120:i], 1)[0] if not pos else beta; w = x[i - n:i] - bw * y[i - n:i]; sd = w.std(); z = (x[i] - bw * y[i] - w.mean()) / sd if sd > 0 else 0.0
                cost = (A[hours[i]][1] / A[hours[i]][0] + abs(bw) * B[hours[i]][1] / B[hours[i]][0]) * (.5 + L.SLIP)
                if pos and (z * pos >= 0 or abs(z) > 4 + z_in or age >= 20): out[int(hours[i] // DAY)] -= size * cost; pos = 0
                elif not pos and z_in < abs(z) < z_in + 2 and .2 < bw < 5:
                    dv = np.std(np.diff(x[i - 60:i]) - bw * np.diff(y[i - 60:i])); pos = -int(np.sign(z)); beta = bw; age = 0; size = min(10.0, .01 / max(dv, 1e-5)); trades += 1; out[int(hours[i] // DAY)] -= size * cost
        return {d: v / max(1, used) * 100 for d, v in out.items()}
    cr = lambda g: g == "CRYPTO"; study("PAIRS", [((w, n, z), pairs(n, z, f)) for w, f in (("all", lambda g: True), ("no crypto", lambda g: not cr(g))) for n in (20, 60) for z in (2.0, 2.5)], ts(2021), end)

    print("\nINDEX DIPS (in use now), on years it was never tested on")
    for x in ("quick", "timed"):
        rows = []
        for s, (g, r) in D.items():
            if g != "INDICES": continue
            X = np.asarray([q[:5] for q in r], float); b = dict(zip("tohlc", (X[:, 0].astype(np.int64), *(X[:, k].copy() for k in range(1, 5))))); b["atr"] = L.atr(b["h"], b["l"], b["c"]); b["sp"] = L.FLOOR[g] * b["c"]
            k, tr, hd = L.EXITS[x]; v = L._sim(*(b[q] for q in ("t", "o", "h", "l", "c", "atr", "sp")), L.signals(b, "Stretch fade", 2.5, 1440), k, tr, hd, True, L.FINANCE[g]); rows += [(*q, s) for q in v]
        for w, a, z in (("1999-2014 (never seen)", ts(1999), ts(2015)), ("2015-2026", ts(2015), end)):
            q = [q for q in rows if a <= q[0] < z]; y = collections.defaultdict(float)
            for c in q: y[dt.datetime.fromtimestamp(c[1], dt.timezone.utc).year] += c[2]
            print("  ", x, w, L.record(q), {k: round(v) for k, v in sorted(y.items())})
