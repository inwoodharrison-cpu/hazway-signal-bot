"""The fair exam for the gold strategies: run them, unchanged, on years nobody used to choose them.

    python tools/unseen_gold.py gold.json silver.json dxy.json     (5-minute Dukascopy rows, any dates before 19 Dec 2023)

proven.json was built by trying 73 strategies on Dec 2023 to Dec 2026 and keeping what made money there. Trying 73 things
always turns up some winners by luck, so those years can't prove anything. This uses the same signals, simulator and spread
on earlier years only. Error bars come from calendar months, because trades close together move together.
"""
import collections
import datetime as dt
import json
import math
import os
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
import numpy as np
import proven_scan as P
import strategies as SG
import paper_lineup as PL
from agents import sim

CUTOFF = int(dt.datetime(2023, 12, 19, tzinfo=dt.timezone.utc).timestamp())


def run(name):
    """[(R, R with double the spread, time)]"""
    try:
        sigs = SG.signals(name, P._C); risk = {s["time"]: abs(s["entry"] - s["sl"]) for s in sigs if "entry" in s}
        return name, [(float(r), float(r) - .25 / risk[t] if risk.get(t) else float(r), int(t)) for r, t in sim(P._C, sigs)]
    except Exception as exc:
        return name, "ERR " + type(exc).__name__


def stat(rt, k=0):
    r = np.array([x[k] for x in rt]); by = collections.defaultdict(float)
    for x in rt: by[dt.datetime.fromtimestamp(x[2], dt.timezone.utc).strftime("%Y-%m")] += x[k]
    m = np.array(list(by.values())); se = m.std(ddof=1) * math.sqrt(len(m)) / len(r) if len(m) > 2 else float("nan")
    return len(r), (r > 0).mean(), r.mean(), se, r.sum()


if __name__ == "__main__":
    c = [x for x in P.load(*sys.argv[1:4]) if x["time"] < CUTOFF]
    day = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).date()
    print(len(c), "candles,", day(c[0]["time"]), "to", day(c[-1]["time"]))
    old = json.load(open(os.path.join(os.path.dirname(HERE), "proven.json")))["strategies"]
    names = [n for n in SG.LINEUP if SG.tf_of(n) != 1 and n in old]
    names.sort(key=lambda n: (n not in PL.CORE, not old[n].get("proven")))          # the live four first, then the other picked ones
    res = {}
    with Pool(2, initializer=P._init, initargs=(c,)) as p:
        for n, rt in p.imap_unordered(run, names):
            res[n] = rt; s = None if isinstance(rt, str) or len(rt) < 5 else stat(rt)
            print("done", n, rt if isinstance(rt, str) else f"{s[0]} trades avg {s[2]:+.3f} ± {s[3]:.3f}" if s else "few trades", flush=True)
    print("\nTHE FOUR LIVE STRATEGIES, in their live sessions, on unseen years")
    allr = []
    for n, ses in PL.CORE.items():
        rt = [x for x in res[n] if SG.session_of(x[2]) in ses] if not isinstance(res.get(n), str) else []
        if len(rt) < 5: print("  ", n, res.get(n) if isinstance(res.get(n), str) else "too few trades"); continue
        allr += rt; k, w, a, se, tot = stat(rt); yr = collections.defaultdict(float)
        for x in rt: yr[day(x[2]).year] += x[0]
        print(f"  {n:44} {k:5} trades  win {w*100:3.0f}%  avg {a:+.3f}R ± {se:.3f}  total {tot:+6.0f}R | double spread {stat(rt,1)[2]:+.3f}R | was {old[n]['avg_R']:+.3f}R\n      " + "  ".join(f"{y}: {v:+.0f}" for y, v in sorted(yr.items())))
    k, w, a, se, tot = stat(allr); print(f"  {'ALL FOUR':44} {k:5} trades  win {w*100:3.0f}%  avg {a:+.3f}R ± {se:.3f}  total {tot:+6.0f}R | double spread {stat(allr,1)[2]:+.3f}R")
    ok = {n: stat(rt) for n, rt in res.items() if not isinstance(rt, str) and len(rt) >= 40}
    good, bad = [n for n in ok if old[n].get("proven")], [n for n in ok if not old[n].get("proven")]
    print(f"\nDID THE PICKING WORK? positive on unseen years: {sum(ok[n][2]>0 for n in good)} of {len(good)} picked, {sum(ok[n][2]>0 for n in bad)} of {len(bad)} not picked")
    print("\nBEST ON UNSEEN YEARS that were also positive later (avg over its error)")
    for n, s in sorted(ok.items(), key=lambda kv: -kv[1][2] / (kv[1][3] or 9))[:12]:
        print(f"  {n:52} {s[0]:5}  avg {s[2]:+.3f} ± {s[3]:.3f} (t {s[2]/s[3]:+.1f})  later {old[n]['avg_R']:+.3f}R in {old[n]['trades']}")
    json.dump({n: rt for n, rt in res.items()}, open(sys.argv[4], "w")) if len(sys.argv) > 4 else None
