"""Past-year / past-6-month scan: every line-up strategy on the last year of 5m gold (+silver, DXY, volume).
Usage: recent_scan.py gold.json silver.json dxy.json out.json
A strategy is a screening candidate when it made money (avg >= 0.03R) over the whole year AND over the last 6 months,
with >= 30 trades in the year and >= 12 in the last 6 months. Candidate sessions are identified where they had >= 12 trades and finished positive."""
import sys, json
from multiprocessing import Pool
sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
import strategies as SG, proven_scan as P
if __name__ == "__main__":
    out_path = P.research_path(sys.argv[4])
    c = P.load(*sys.argv[1:4]); t0, t1 = c[0]["time"], c[-1]["time"]; half = t1 - 183 * 86400
    names = [n for n in SG.LINEUP if SG.tf_of(n) != 1]
    SG.register_tuned([("donchian", (50,), 15)])
    with Pool(2, initializer=P._init, initargs=(c,)) as p: res = dict(p.map(P.run, names, chunksize=1))
    out = {}
    for n in names:
        if isinstance(res[n], str): print("ERR", n, res[n]); continue
        rt = res[n]; y = [r for r, t in rt]; h = [r for r, t in rt if t >= half]
        ses = {}
        for r, t in rt:
            s = ses.setdefault(SG.session_of(t), [0, 0.0]); s[0] += 1; s[1] += r
        ok = len(y) >= 30 and len(h) >= 12 and sum(y) / len(y) >= .03 and sum(h) / len(h) >= .03
        out[n] = {"year_R": round(sum(y), 1), "year_trades": len(y), "half_R": round(sum(h), 1), "half_trades": len(h),
                  "screen_pass": ok, "proven": False, "armed_sessions": [], "candidate_sessions": sorted(k for k, v in ses.items() if v[0] >= 12 and v[1] > 0) if ok else [],
                  "sessions": {k: {"trades": v[0], "R": round(v[1], 1)} for k, v in ses.items()}}
        print(("PASS " if ok else "     "), f"{n:50s} year {sum(y):7.1f}R/{len(y):4d}  6m {sum(h):7.1f}R/{len(h):4d}")
    P.write_report(out_path, out)
