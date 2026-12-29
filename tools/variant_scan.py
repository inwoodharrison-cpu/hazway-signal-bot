"""Try parameter variants of the reversal strategy (liquidity sweep with a rejection wick) under the same
'proven' rule as proven_scan. Usage: python tools/variant_scan.py gold.json silver.json dxy.json out.json"""
import sys, json, itertools
from multiprocessing import Pool
sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
import strategies as SG
import proven_scan as P
from agents import sim
GRID = [dict(wick=w, look=l, hours=h) for w, l, h in itertools.product(
    (0.4, 0.5, 0.6, 0.8, 1.0), (20, 40, 60), ((7, 17), (0, 24), (7, 21), (13, 20)))]

def one(kw):
    c = P._C
    try:
        sigs = [x for x in SG.sweep_wick(SG.resample(c, 15), **kw) if x and x["risk_pips"] <= SG.PAPER_STOP_CAP]
        return kw, [(float(r), int(t)) for r, t in sim(c, sigs)]
    except Exception as e:
        return kw, "ERR " + str(e)[:60]

if __name__ == "__main__":
    out_path = P.research_path(sys.argv[4])
    c = P.load(*sys.argv[1:4]); t0, t1 = c[0]["time"], c[-1]["time"]
    with Pool(2, initializer=P._init, initargs=(c,)) as p: res = p.map(one, GRID, chunksize=1)
    rows = []
    for kw, rt in res:
        if isinstance(rt, str): continue
        st = P.summarise(rt, t0, t1); ok, why = P.verdict(st); rows.append({"params": kw, "screen_pass": ok, "proven": False, **st})
    rows.sort(key=lambda r: -r["total_R"])
    P.write_report(out_path, rows)
    for r in rows[:14]: print(("PASS   " if r["screen_pass"] else "       "), r["params"], r["total_R"], "R", r["trades"], "tr avg", r["avg_R"], r["quarters"])
