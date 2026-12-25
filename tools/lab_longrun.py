"""The Lab's picking rule, marked on quarters it never saw: every year of history before each quarter, not just three.

    python tools/fetch_h1.py DATA && python tools/lab_longrun.py DATA scanner/lab_seed.json

The rule (scanner.lab.LONG) was written down before this was run, as the second and last attempt after the three-year version
failed. Writes the picks and the record the live software starts from.
"""
import collections
import datetime as dt
import json
import os
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
import lab_study as ST
from scanner import lab as L

if __name__ == "__main__":
    D = sys.argv[1]
    with Pool(2) as p: res = [r for r in p.map(ST.one, sorted(os.path.join(D, f) for f in os.listdir(D)), chunksize=1) if r[2]]
    pool = L.pool_up([r[2] for r in res]); utc = lambda y: dt.datetime(y, 1, 1, tzinfo=dt.timezone.utc).timestamp()
    start, last = utc(2015), max(float(v[-1, 0]) for v in pool.values() if len(v)); un, log = L.walk(pool, utc(2019), last, start); rec = L.record(un)
    year = lambda rows: [{"y": y, "r": round(sum(v), 1), "n": len(v)} for y, v in sorted(rows.items())]
    def years(tr):
        by = collections.defaultdict(list)
        for x in tr: by[dt.datetime.fromtimestamp(x[1], dt.timezone.utc).year].append(x[2])
        return year(by)
    print("UNSEEN QUARTERS", rec, years(un), "held", [len(p) for _, p in log]); out = []
    for s, g in L.pick(pool, last, start, trial=True):
        mine = [u for u in un if u[3][:2] == s[:2]]; z = L.record(mine)
        out.append({"id": L.sid(s), "n": g["n"], "avg": round(g["avg"], 3), "t": round(g["t"], 2), "passed": g["passed"], "unseen": {"n": z["n"], "avg": z["avg"]} if z["n"] else None, "years": years(pool[s]), "win": round(float((pool[s][:, 2] > 0).mean()), 3)})
        print("PASSED" if g["passed"] else "trial ", L.sid(s), g["n"], round(g["avg"], 3), "t", round(g["t"], 2))
    if len(sys.argv) > 2: json.dump({"proc": rec, "years": years(un), "trials": len(pool), "simulated": int(sum(len(v) for v in pool.values())), "markets": len(res), "through": last, "picks": out, "log": [{"t": last, "text": f"First full study: {len(pool):,} versions of {len(L.FAMILIES)} known strategies on {len(res)} markets since 2015. {sum(o['passed'] for o in out)} passed, {sum(not o['passed'] for o in out)} on trial."}]}, open(sys.argv[2], "w"), indent=1)
