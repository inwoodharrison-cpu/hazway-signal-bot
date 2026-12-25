"""The Lab's FIRST way of picking (three years back), kept because it failed: see lab_longrun.py for the one in use.

Run the Strategy Lab over years of real hourly bid/ask data and print its record on unseen quarters.

    python tools/fetch_h1.py DATA && python tools/lab_study.py DATA
"""
import collections
import datetime as dt
import json
import os
import pickle
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import lab as L


def one(f):
    g, bid, ask = pickle.load(open(f, "rb")); A = {r[0]: r for r in ask}; rows, sp = [], []
    for b in bid:
        a = A.get(b[0])
        if not a or b[2] == b[3] == a[2] == a[3] or not 0 < b[4] <= a[4] * 1.0001: continue          # flat bars are closed hours
        o, h, l, c = ((b[k] + a[k]) / 2 for k in (1, 2, 3, 4)); rows.append((b[0], o, max(h, o, c), min(l, o, c), c)); sp.append(max(0, a[1] - b[1]))
    if len(rows) < 5000: return os.path.basename(f), g, None, len(rows)
    return os.path.basename(f), g, L.test_market(L.frames(rows, sp, g), g), len(rows)


if __name__ == "__main__":
    t0 = time.time(); D = sys.argv[1]; files = sorted(os.path.join(D, f) for f in os.listdir(D) if f.endswith(".pkl"))
    with Pool(2) as p: res = p.map(one, files, chunksize=1)
    for f, g, r, n in res:
        if r is None: print("too little data", f, n)
    ok = [r for r in res if r[2]]; pool = L.pool_up([r[2] for r in ok]); utc = lambda y, m=1: dt.datetime(y, m, 1, tzinfo=dt.timezone.utc).timestamp()
    print(len(ok), "markets,", len(pool), "strategies,", sum(len(v) for v in pool.values()), "simulated trades,", round(time.time() - t0), "s")
    last = max(float(v[-1, 0]) for v in pool.values() if len(v))
    out = {}
    for need in (3.0, 2.5, 3.5, 4.0):
        un, log = L.walk(pool, utc(2018), last, utc(2015), {**L.SHORT, "need_t": need}); r = L.record(un); yr = collections.defaultdict(lambda: [0.0, 0])
        for a, b, x, s in un: y = yr[dt.datetime.fromtimestamp(b, dt.timezone.utc).year]; y[0] += x; y[1] += 1
        print(f"\n{'THE RULE' if need == 3 else 'for comparison'}: t >= {need}\n ", r, "\n ", "  ".join(f"{y}: {v[0]:+.0f}R/{v[1]}" for y, v in sorted(yr.items())), "\n  strategies held per quarter:", [len(p) for _, p in log])
        if need == 3 and un:
            by = collections.defaultdict(list)
            for u in un: by[u[3][0]].append(u)
            for g, v in by.items(): print("   ", g, L.record(v))
            fam = collections.defaultdict(list)
            for u in un: fam[u[3][1]].append(u)
            for g, v in fam.items(): print("     ", g, L.record(v))
            out = {"proc": r, "years": [{"y": y, "r": round(v[0], 1), "n": v[1]} for y, v in sorted(yr.items())], "trials": len(pool), "markets": len(ok), "through": last,
                   "picks": [{"id": L.sid(s), "n": g["n"], "avg": round(g["avg"], 3), "t": round(g["t"], 2)} for s, g in L.pick(pool, last, last - 3 * L.YEAR, L.SHORT)]}
    print("\nPICKED NOW"); [print("  ", p) for p in out["picks"]]
    # What pure luck gives: the same procedure on the same trades with the direction of every result shuffled by month.
    import numpy as np
    rng = np.random.default_rng(1); fake = []
    for k in range(5):
        flip = {m: rng.choice((-1, 1)) for m in range(700)}; mean = {s: v[:, 2].mean() if len(v) else 0 for s, v in pool.items()}
        P = {s: np.c_[v[:, 0], v[:, 1], mean[s] + (v[:, 2] - mean[s]) * np.array([flip[int(b // (L.YEAR / 12))] for b in v[:, 1]])] if len(v) else v for s, v in pool.items()}
        fake.append(L.record(L.walk(P, utc(2018), last, utc(2015), L.SHORT)[0]).get("avg"))
    print("\nsame procedure with months randomly mirrored around each strategy's own average:", fake)
    if len(sys.argv) > 2: json.dump(out, open(sys.argv[2], "w"), indent=1)
    print(round(time.time() - t0), "s")
