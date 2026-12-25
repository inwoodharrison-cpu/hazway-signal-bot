"""Run the strategy writer over the full hourly history once and save what happened to every idea.

    python tools/fetch_h1.py DATA && python tools/writer_study.py DATA scanner/writer_seed.json [OLD_DAILY.pkl]

OLD_DAILY.pkl ({market: (group, [(t,o,h,l,c)...])}, from tools/new_ideas.py) adds a last exam for daily strategies: the years before 2015.
"""
import json
import os
import pickle
import sys
import time
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
import numpy as np
from scanner import lab as L, labrun, writer as W

COUNT, SEED = 6000, 1
NOW = 1798182000
BATCH = W.ideas(SEED, COUNT)


def one(f):
    g, bid, ask = pickle.load(open(f, "rb")); A = {r[0]: r for r in ask}; rows, sp = [], []
    for b in bid:
        a = A.get(b[0])
        if not a or b[2] == b[3] == a[2] == a[3] or not 0 < b[4] <= a[4] * 1.0001: continue
        o, h, l, c = ((b[k] + a[k]) / 2 for k in (1, 2, 3, 4)); rows.append((b[0], o, max(h, o, c), min(l, o, c), c)); sp.append(max(0, a[1] - b[1]))
    return W.test_market(L.frames(rows, sp, g), g, BATCH, labrun.START, NOW) if len(rows) >= 5000 else None


def before(old, s):
    out = []
    for g, r in old.values():
        if g != s[0]: continue
        x = np.asarray([q[:5] for q in r], float)
        if len(x) < 400: continue
        b = dict(zip("tohlc", (x[:, 0].astype(np.int64), *(x[:, k].copy() for k in range(1, 5))))); b["atr"] = L.atr(b["h"], b["l"], b["c"]); b["sp"] = L.FLOOR[g] * b["c"]
        v = L._sim(*(b[q] for q in ("t", "o", "h", "l", "c", "atr", "sp")), W.signals(b, s[1], s[2]), *L.EXITS[s[4]], s[5] == "long", L.FINANCE[g]); out += [(*q, 0) for q in v if q[0] < labrun.START]
    z = L.record(out); return {"n": z["n"], "avg": z["avg"], "t": z["t"]}


if __name__ == "__main__":
    t0 = time.time(); D = sys.argv[1]; total, markets = {}, 0
    with Pool(2) as p:
        for r in p.imap_unordered(one, sorted(os.path.join(D, f) for f in os.listdir(D) if f.endswith(".pkl")), chunksize=1):
            if r: W.add(total, r); markets += 1
    v = W.verdicts(total, labrun.START); print(len(BATCH), "ideas,", len(v), "tested on", markets, "markets,", round(time.time() - t0), "s")
    old = pickle.load(open(sys.argv[3], "rb")) if len(sys.argv) > 3 else {}
    for q in v:
        if q["step"] == 5 and "|1440|" in q["id"]: q["old"] = before(old, labrun.Lab.spec(q["id"]))
        if q["step"] >= 4: print(W.STEPS[q["step"]], q)
    print({W.STEPS[k]: sum(q["step"] == k for q in v) for k in range(6)})
    json.dump({"ran": NOW, "written": len(BATCH), "tested": len(v), "markets": markets, "verdicts": v}, open(sys.argv[2], "w"), separators=(",", ":"))
