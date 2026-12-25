"""What the software would have traded, day by day, for the Results screen.

    python tools/lab_history.py DATA scanner/history_seed.json

Every quarter the Lab picks its strategies from earlier data only (passed ones first, then demo-trial ones) and trades the next
quarter with them. Then the live portfolio rules are applied in time order: 0.5% a trade, a limit on open trades, one trade per
market, no two trades that are the same bet, no trade whose spread is over 12% of its stop, and no new trades after losing 2% in a day.
It starts in 2019 because the rule needs four years of history and the prices start in 2015.
Not included, because history doesn't have it: the news filter. The strategy ideas themselves are
famous today, and that is a kind of hindsight no backtest can remove.
"""
import collections
import datetime as dt
import json
import os
import pickle
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
import numpy as np
import lab_study as ST
from scanner import engine as E, lab as L

ts = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp()


def load(f):
    g, bid, ask = pickle.load(open(f, "rb")); A = {r[0]: r for r in ask}; rows, sp = [], []
    for b in bid:
        a = A.get(b[0])
        if not a or b[2] == b[3] == a[2] == a[3] or not 0 < b[4] <= a[4] * 1.0001: continue
        o, h, l, c = ((b[k] + a[k]) / 2 for k in (1, 2, 3, 4)); rows.append((b[0], o, max(h, o, c), min(l, o, c), c)); sp.append(max(0, a[1] - b[1]))
    return rows, sp, g


def details(a):
    f, want = a; rows, sp, g = load(f); mine = [s for s in want if s[0] == g]
    if not mine: return None
    fr = L.frames(rows, sp, g)
    return os.path.basename(f)[:-4], {s: L.calls(fr, s) for s in mine}, (fr[60]["t"], fr[60]["c"])


def book(cands, closes, max_open, daily=4.0):
    """Apply the live rules to every candidate trade in time order."""
    def ret(s, t):
        T, C = closes[s]; k = np.searchsorted(T, t); return {int(a): float(b) for a, b in zip(T[max(0, k - 120):k], np.diff(np.log(C[max(0, k - 121):k])))}
    done, opened, skipped = [], [], collections.Counter(); day = collections.defaultdict(float)
    for c in sorted(cands, key=lambda c: (c["o"], not c["passed"], -c["t"])):
        if c["sp"] > .12: skipped["spread too wide"] += 1; continue
        for x in [x for x in opened if x["free"] <= c["o"]]: opened.remove(x); day[int(x["c"] // 86400)] += x["r"]
        if any(x["s"] == c["s"] for x in opened): skipped["already in that market"] += 1; continue
        if len(opened) >= max_open: skipped["too many open"] += 1; continue
        if day[int(c["o"] // 86400)] <= -daily: skipped["daily stop"] += 1; continue
        if opened:
            r0 = ret(c["s"], c["o"])
            if any((E.correlation(r0, ret(x["s"], c["o"])) or 0) * c["d"] * x["d"] >= .85 for x in opened): skipped["same bet"] += 1; continue
        opened.append(c); done.append(c)
    return done, skipped


if __name__ == "__main__":
    D = sys.argv[1]; files = [os.path.join(D, f) for f in sorted(os.listdir(D))]
    with Pool(2) as p: res = [r for r in p.map(ST.one, files, chunksize=1) if r[2]]
    pool = L.pool_up([r[2] for r in res]); start, last = ts(2015, 1, 1), max(float(v[-1, 0]) for v in pool.values() if len(v)); plan, t = [], ts(2019, 1, 1); step = L.YEAR / 4
    while t < last: plan.append((t, L.pick(pool, t, start, trial=True))); t += step
    del pool, res
    want = sorted({s for _, c in plan for s, _ in c}); print(len(want), "strategies held at some point; per quarter", [len(c) for _, c in plan])
    with Pool(2) as p: got = [g for g in p.map(details, [(f, want) for f in files], chunksize=1) if g]
    closes = {s: c for s, _, c in got}; cands = []
    for t, chosen in plan:
        for s, g in chosen:
            for sym, d, _ in got:
                if s not in d: continue
                x = d[s]
                for r in x[(x[:, 0] >= t) & (x[:, 0] < t + step)]: cands.append({"o": r[0], "c": r[1], "r": float(r[2]), "d": int(r[3]), "e": r[4], "x": r[5], "how": int(r[6]), "sp": r[7], "free": r[1] + (s[3] * 60 if r[6] else 0), "s": sym, "n": L.name(s), "passed": g["passed"], "t": g["score"], "g": s[0]})
    def say(name, tr):
        z = L.record([(c["o"], c["c"], c["r"], None) for c in tr]); y = collections.defaultdict(float)
        for c in tr: y[dt.datetime.fromtimestamp(c["c"], dt.timezone.utc).year] += c["r"]
        print(f"{name:34}", z, {k: round(v) for k, v in sorted(y.items())})
    say("every signal", cands); say("passed only", [c for c in cands if c["passed"]])
    for m in (4, 6, 8, 12): b, sk = book(cands, closes, m); say(f"with live rules, {m} open", b); print("   ", dict(sk))
    if len(sys.argv) > 2:
        tr, _ = book(cands, closes, int(sys.argv[3]) if len(sys.argv) > 3 else 4); f = lambda v: float(f"{v:.6g}")
        json.dump({"from": ts(2019, 1, 1), "to": last, "plan": [[int(t), [{"id": L.sid(s), "n": g["n"], "avg": round(g["avg"], 3), "t": round(g["t"], 2), "score": round(g["score"], 2), "passed": bool(g["passed"])} for s, g in ch]] for t, ch in plan], "trades": [[int(c["o"]), int(c["c"]), c["s"], c["d"], c["n"], f(c["e"]), f(c["x"]), round(c["r"], 3), {1: "TARGET", -1: "STOP", 0: "TIME"}[c["how"]]] for c in sorted(tr, key=lambda c: c["c"])]}, open(sys.argv[2], "w"), separators=(",", ":"))
