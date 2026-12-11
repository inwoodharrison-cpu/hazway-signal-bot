"""
VAULT's long-run test: every strategy in ALPHA's lineup, on 10 years of 5-minute gold (2015 to March 2025).
Prices are rebased month by month to today's gold level so the pip-based stop limits mean the same
thing in 2015 (gold ~$1,200) as now. Writes vault.json: per strategy, R per year and a pass / veto verdict.
Usage: python tools/vault_build.py /path/to/xau_5m.jsonl
"""
import sys, json, datetime as dt
from multiprocessing import Pool
import pandas as pd, numpy as np
sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
import strategies as SG
from agents import sim

LEVEL = 3700.0

def load(path):
    d = pd.read_json(path, lines=True)
    t = pd.to_datetime(d.Date, format="%Y.%m.%d %H:%M") - pd.Timedelta(hours=7)      # MT server time -> New York
    t = t.dt.tz_localize("America/New_York", ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
    d = d.assign(t=t).dropna(subset=["t"]).set_index("t").sort_index()
    d = d[(d.index >= "2015-01-01") & (d.index < "2025-03-01")]
    k = LEVEL / d.Close.groupby(d.index.to_period("M")).transform("mean")
    for col in ("Open", "High", "Low", "Close"): d[col] = d[col] * k
    return d

def candles(d):
    return [{"time": int(ts.timestamp()), "open": o, "high": h, "low": l, "close": c}
            for ts, o, h, l, c in zip(d.index, d.Open, d.High, d.Low, d.Close)]

def run_year(args):
    year, c, start = args
    out = {}
    for name in SG.LINEUP:
        try:
            rt = [(r, t) for r, t in sim(c, SG.signals(name, c)) if t >= start]
        except Exception as e:
            rt = []
        ses = {}
        for r, t in rt:
            k = SG.session_of(t); a = ses.setdefault(k, [0, 0.0]); a[0] += 1; a[1] += r
        out[name] = (len(rt), float(sum(r for r, _ in rt)), ses)
    return year, out

if __name__ == "__main__":
    d = load(sys.argv[1])
    jobs = []
    for y in range(2015, 2026):
        part = d[(d.index >= f"{y-1}-12-01") & (d.index < f"{y+1}-01-01")]   # one month warm-up
        if len(part) < 5000: continue
        jobs.append((y, candles(part), int(pd.Timestamp(f"{y}-01-01", tz="UTC").timestamp())))
    with Pool(2) as p:
        res = dict(p.map(run_year, jobs))
    vault = {}
    for name in SG.LINEUP:
        yrs = {y: {"trades": res[y][name][0], "R": round(res[y][name][1], 1)} for y in sorted(res)}
        tot = sum(v["R"] for v in yrs.values()); n = sum(v["trades"] for v in yrs.values())
        act = [v for v in yrs.values() if v["trades"] >= 5]
        up = sum(v["R"] > 0 for v in act)
        ok = n >= 50 and tot > 0 and len(act) > 0 and up >= len(act) / 2
        ses = {}
        for y in res:
            for k, (n_, r_) in res[y][name][2].items():
                a = ses.setdefault(k, {"trades": 0, "R": 0.0}); a["trades"] += n_; a["R"] += r_
        ses = {k: {"trades": v["trades"], "R": round(v["R"], 1), "pass": bool(v["trades"] >= 20 and v["R"] > 0)} for k, v in ses.items()}
        vault[name] = {"sessions": ses, "years": yrs, "trades": n, "total_R": round(tot, 1), "avg_R": round(tot / n, 3) if n else None,
                       "years_up": int(up), "years_active": len(act), "pass": bool(ok)}
        print(f"{name:40s} {n:6d} trades {tot:+8.1f}R  up {up}/{len(act)} yrs  {'PASS' if ok else 'VETO'}  " +
              " ".join(f"{k}:{v['R']:+.0f}R/{v['trades']}" for k, v in ses.items()), flush=True)
    meta = {"built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "data": "XAUUSD 5-min, Jan 2015 - Feb 2025, rebased monthly to $3,700",
            "rule": "pass = at least 50 trades, profitable over 10 years, and up in at least half the active years"}
    json.dump({"meta": meta, "strategies": vault}, open(__file__.rsplit("/tools/", 1)[0] + "/vault.json", "w"), indent=1)
