"""Can the way the Lab picks and sizes trades be improved honestly?

    python tools/lab_improve.py DATA

Every combination below is judged on 2019-2022 only. The winner is then looked at ONCE on 2023-2026. The table also shows whether doing
well in the first half said anything about the second half at all: if it did not, the winner is just luck.
"""
import collections
import datetime as dt
import itertools
import os
import pickle
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.dirname(HERE), HERE]
import numpy as np
import lab_history as LH
import lab_study as ST
from scanner import lab as L

ts = LH.ts; STEP = L.YEAR / 4


def grades(pool, t, start):
    g = {s: L.grade(L.months(tr, t, start)) for s, tr in pool.items()}; g = {s: v for s, v in g.items() if v}
    near = collections.defaultdict(list)
    for s, v in g.items(): near[(s[0], s[1], s[3], s[5])].append(v["t"])             # the same idea with other settings and exits
    for s, v in g.items(): v["plateau"] = .5 * v["t"] + .5 * float(np.mean(near[(s[0], s[1], s[3], s[5])]))
    return {s: v for s, v in g.items() if v["avg"] > 0 and max(v["t"], v["plateau"]) >= 1.25}


def choose(g, how, need, tfs):
    best = {}
    for s, v in g.items():
        x = v[how]
        if s[3] in tfs and x >= need and x > best.get(s[:2], (0,))[0]: best[s[:2]] = (x, s)
    return sorted(best.values(), key=lambda v: -v[0])[:L.MAX_PICKS]


def score(tr, a, b):
    M = round((b - a) / (L.YEAR / 12)); m = np.zeros(M)
    for c in tr:
        if a <= c["c"] < b: m[min(M - 1, int((c["c"] - a) // (L.YEAR / 12)))] += c["r"] * c["z"]
    cum = np.r_[0, np.cumsum(m)]; n = sum(a <= c["c"] < b for c in tr); sd = m.std(ddof=1)
    return {"n": n, "R": round(float(m.sum()), 1), "t": round(float(m.mean() / sd * M ** .5), 2) if sd > 0 else 0.0, "dd": round(float((np.maximum.accumulate(cum) - cum).max()), 1)}


if __name__ == "__main__":
    D = sys.argv[1]; files = [os.path.join(D, f) for f in sorted(os.listdir(D))]
    with Pool(2) as p: res = [r for r in p.map(ST.one, files, chunksize=1) if r[2]]
    pool = L.pool_up([r[2] for r in res]); start, last = ts(2015, 1, 1), max(float(v[-1, 0]) for v in pool.values() if len(v)); qs = []; t = ts(2019, 1, 1)
    while t < last: qs.append(t); t += STEP
    G = [grades(pool, t, start) for t in qs]; del pool, res
    SETS = list(itertools.product(("t", "plateau"), (1.5, 2.0, 2.5, 3.0), ((60, 240, 1440), (240, 1440), (1440,)))); picks = {k: [choose(g, *k) for g in G] for k in SETS}
    want = sorted({s for v in picks.values() for q in v for _, s in q}); print(len(want), "strategies involved")
    with Pool(2) as p: got = [g for g in p.map(LH.details, [(f, want) for f in files], chunksize=1) if g]
    closes = {s: c for s, _, c in got}; rows = []; mid = ts(2023, 1, 1)
    for k, plan in picks.items():
        cands = []
        for t, ch in zip(qs, plan):
            for x, s in ch:
                for sym, d, _ in got:
                    if s not in d: continue
                    y = d[s]
                    for r in y[(y[:, 0] >= t) & (y[:, 0] < t + STEP)]: cands.append({"o": r[0], "c": r[1], "r": float(r[2]), "d": int(r[3]), "s": sym, "sp": r[7], "free": r[1] + (s[3] * 60 if r[6] else 0), "passed": False, "t": x, "z": 1.0})
        for m in (4, 8):
            b, _ = LH.book(cands, closes, m)
            for size in ("flat", "evidence"):
                for c in b: c["z"] = 1.0 if size == "flat" else min(1.0, max(.25, (c["t"] - 1) / 2.5))       # t 1.5 -> quarter size, 3.5 and up -> full size
                rows.append((k, m, size, score(b, qs[0], mid), score(b, mid, last)))
    base = next(r for r in rows if r[0] == ("t", 1.5, (60, 240, 1440)) and r[1:3] == (4, "flat"))
    f = lambda r: f"{r[0][0]:8} t>={r[0][1]} tf={'/'.join(L.TFS[x] for x in r[0][2]):9} open={r[1]} {r[2]:9} 2019-22 {r[3]}   2023-26 {r[4]}"
    print("NOW ", f(base)); rows.sort(key=lambda r: -r[3]["t"]); print("WINNER ON 2019-22 ", f(rows[0])); print("next nine"); [print("  ", f(r)) for r in rows[1:10]]
    x, y = np.array([r[3]["t"] for r in rows]), np.array([r[4]["t"] for r in rows]); print("combinations", len(rows), "| link between halves", round(float(np.corrcoef(x, y)[0, 1]), 2), "| second half better than now:", sum(r[4]["R"] > base[4]["R"] for r in rows))
    for i, vals in ((0, ("t", "plateau")), (1, (1.5, 2.0, 2.5, 3.0)), (2, ((60, 240, 1440), (240, 1440), (1440,)))):
        for v in vals: z = [r for r in rows if r[0][i] == v]; print("   average", v, "first", round(np.mean([r[3]["R"] for r in z]), 1), "second", round(np.mean([r[4]["R"] for r in z]), 1))
