"""Run chosen strategies through the proven rule on any data span. Usage: scan_names.py gold silver dxy out.json name [name...]"""
import sys, json
from multiprocessing import Pool
sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
import strategies as SG, proven_scan as P
if __name__ == "__main__":
    out_path = P.research_path(sys.argv[4])
    c = P.load(*sys.argv[1:4]); t0, t1 = c[0]["time"], c[-1]["time"]; names = sys.argv[5:]
    SG.register_tuned([("donchian", (50,), 15)])
    with Pool(2, initializer=P._init, initargs=(c,)) as p: res = dict(p.map(P.run, names, chunksize=1))
    out = {}
    for n in names:
        if isinstance(res[n], str): print(n, res[n]); continue
        st = P.summarise(res[n], t0, t1); ok, why = P.verdict(st); st["screen_pass"] = ok; st["proven"] = False; st["why_not"] = why; out[n] = st
        print(("PASS   " if ok else "FAILED "), f"{n:46s} {st['total_R']:7.1f}R {st['trades']:4d} tr avg {st['avg_R']:+.3f} q{st['quarters']} {why}")
    P.write_report(out_path, out)
