"""
Agent training: every setup the line-up produced over the last year of 5-minute gold, played out on real
candles, with each voting agent's opinion taken on the candles available at that moment (no peeking).
Grades every agent overall and per market regime, then picks the Head Trader's TAKE thresholds that worked
best on the first 8 months and checks them on the last 4 (unseen). Writes training.json.
Usage: python tools/train.py /path/to/xau_5m.jsonl
"""
import sys, json, datetime as dt
from multiprocessing import Pool
sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
import pandas as pd
import strategies as SG, smc as SM, council as CO, intel as IN
from vault_build import load, candles
import agents as AG

R_OF = {"TP2": 2.5, "BE": 1.0, "SL": -1.0}

def outcome(c, i, s):
    buy = s["side"] == "BUY"; stop = s["sl"]; half = False
    for x in c[i + 1:i + 600]:
        if (x["low"] <= stop) if buy else (x["high"] >= stop): return "BE" if half else "SL"
        if not half and ((x["high"] >= s["tp1"]) if buy else (x["low"] <= s["tp1"])): half = True; stop = s["entry"]
        if half and ((x["high"] >= s["tp2"]) if buy else (x["low"] <= s["tp2"])): return "TP2"
    return None

def work(args):
    c, start = args
    idx = {x["time"]: i for i, x in enumerate(c)}; out = []; seen = set()
    for name, (fn, kw, tf) in SG.LINEUP.items():
        if tf == 1: continue
        try: sigs = SG.signals(name, c)
        except Exception: continue
        for s in sigs:
            if s["time"] < start or (s["time"], s["side"]) in seen: continue
            i = idx.get(s["time"])
            if i is None: continue
            cap = 80 * (2.5 if tf == 60 else 1)
            if s["risk_pips"] > cap or dt.datetime.fromtimestamp(s["time"], dt.timezone.utc).hour in (21, 22): continue
            res = outcome(c, i, s)
            if not res: continue
            seen.add((s["time"], s["side"]))
            past = c[max(0, i - 1500):i + 1]
            try: intel = {"structure": SM.structure(past), "liquidity": SM.liquidity(past), "smc": SM.smc(past)}
            except Exception: intel = {}
            sig = {**s, "tf": str(tf)}
            sc, parts = AG.quant_score(sig, past, None, intel)
            reg = CO.regime(past)
            votes = CO.collect(sig, {"intel": intel, "news": {}, "row": None, "vault_ok": False, "copy_same": None,
                                     "risk_block": None, "score": sc, "parts": parts, "reg": reg})
            out.append({"t": s["time"], "side": s["side"], "res": res, "reg": (reg or {}).get("regime"),
                        "votes": [{k: v[k] for k in ("agent", "dir", "conf", "veto")} for v in votes]})
    return out

def tally(rows):
    """Fair grade: how often an agent backed the winners AND how often it opposed the losers, averaged.
    Always saying "no" (or always "yes") scores 50%, a coin flip. Stored as n / right so the Head Trader's 0.5x-1.5x weight works."""
    raw = {}
    for r in rows:
        win = R_OF[r["res"]] > 0
        for v in r["votes"]:
            if v["dir"] == "NEUTRAL" or v.get("veto") or not v["conf"]: continue
            for key in (v["agent"], f"{v['agent']}@{r['reg']}"):
                a = raw.setdefault(key, [0, 0, 0, 0]); with_ = v["dir"] == r["side"]
                if win: a[0] += 1; a[1] += with_
                else: a[2] += 1; a[3] += not with_
    acc = {}
    for k, (w, wr, l, lr) in raw.items():
        if w < 5 or l < 5: continue
        bal = (wr / w + lr / l) / 2; n = w + l
        acc[k] = {"n": n, "right": round(bal * n), "fair": round(bal, 3)}
    return acc

def score(rows, acc, th):
    R = n = 0
    for r in rows:
        d = CO.decide({"side": r["side"]}, [{**v, "reason": ""} for v in r["votes"]], {"regime": r["reg"]}, acc, th)
        if d["verdict"] == "TAKE": n += 1; R += R_OF[r["res"]] * (d["risk_pct"] or 1)
    return round(R, 1), n

if __name__ == "__main__":
    d = load(sys.argv[1]); end = d.index.max().normalize(); start = end - pd.DateOffset(months=12)
    jobs = []
    for m in range(12):
        a = start + pd.DateOffset(months=m); b = a + pd.DateOffset(months=1)
        part = d[(d.index >= a - pd.DateOffset(days=20)) & (d.index < b)]
        if len(part) > 2000: jobs.append((candles(part), int(a.timestamp())))
    import os, pickle
    if os.path.exists("/tmp/train_rows.pkl"): rows = pickle.load(open("/tmp/train_rows.pkl", "rb"))
    else:
        with Pool(2) as p: rows = sorted(sum(p.map(work, jobs), []), key=lambda r: r["t"])
        pickle.dump(rows, open("/tmp/train_rows.pkl", "wb"))
    cut = int(len(rows) * 2 / 3); train, test = rows[:cut], rows[cut:]
    acc_tr = tally(train)
    base = score(test, {}, None)
    best = None
    for hi in (62, 66, 70, 74): 
        for lo in (52, 55, 58, 62):
            if lo >= hi: continue
            th = {"full": hi, "half": lo}; r = score(train, acc_tr, th)
            if r[1] >= len(train) * 0.08 and (not best or r[0] > best[1][0]): best = (th, r)
    th = best[0]; test_r = score(test, acc_tr, th)
    keep = test_r[0] >= base[0]
    acc = tally(rows)
    json.dump({"built": dt.date.today().isoformat(), "setups": len(rows), "from": str(start.date()), "to": str(end.date()),
               "accuracy": acc, "thresholds": th if keep else None,
               "check": {"unseen_setups": len(test), "untrained_R": base[0], "untrained_calls": base[1], "trained_R": test_r[0], "trained_calls": test_r[1], "kept": keep}},
              open(sys.argv[2] if len(sys.argv) > 2 else "training.json", "w"), indent=1)
    print(len(rows), "setups · thresholds", th, "· unseen 4 months: untrained", base, "trained", test_r, "kept" if keep else "NOT kept")
    for k in sorted(a for a in acc if "@" not in a): print(f"  {k:11s} n={acc[k]['n']} fair={acc[k]['fair']:.0%}", {r: acc[f'{k}@{r}']['fair'] for r in ('TRENDING','RANGING','VOLATILE','QUIET') if f'{k}@{r}' in acc})
