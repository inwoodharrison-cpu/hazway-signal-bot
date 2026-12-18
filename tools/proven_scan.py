"""Which strategies have actually made money? Tests every strategy in the line-up on a year of 5-minute gold.

Usage:  python tools/proven_scan.py gold.json silver.json dxy.json [out.json]
  each input is a list of [unix_time, open, high, low, close, volume] rows, 5-minute bars (Dukascopy).

Every strategy is run on the whole year with the bot's own simulator (half off at TP1, stop to entry, rest to TP2,
2.5 pips of spread taken off every trade). Gold, silver, the dollar index and volume are attached to the candles
exactly as they are live (cross_markets.enrich), so strategies that read them see what the live bot sees.

A strategy is PROVEN when all of these hold:
  * at least MIN_TRADES trades in the year,
  * positive total R in the first 8 months AND in the last 4 months (picked on one, confirmed on the other),
  * positive R in at least 3 of the 4 quarters,
  * average R of at least MIN_AVG per trade.
A session is armed for it only where it made at least MIN_SESSION_TRADES trades and finished positive.
Writes proven.json, which paper_lineup reads. Past results are not a promise: the file records the dates it covers."""
import sys, json, datetime as dt
from multiprocessing import Pool
sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
import numpy as np
import strategies as SG
import cross_markets as CM
from agents import sim

MIN_TRADES, MIN_AVG, MIN_SESSION_TRADES = 40, 0.03, 12
LEVEL = 3700.0
_C = None


def load(gold, silver, dxy):
    g = json.load(open(gold))
    bars = {"vol": {r[0]: (r[4], r[5]) for r in g},
            "xag": {r[0]: (r[4], r[5]) for r in json.load(open(silver))},
            "dxy": {r[0]: (r[4], r[5]) for r in json.load(open(dxy))}}
    # Gold is rebased month by month to LEVEL so a pip is the same size in every month (as tools/vault_build.py does).
    import collections
    month = collections.defaultdict(list)
    for r in g: month[r[0] // (30 * 86400)].append(r[4])
    k = {m: LEVEL / (sum(v) / len(v)) for m, v in month.items()}
    c = [{"time": r[0], "open": r[1] * k[r[0] // (30 * 86400)], "high": r[2] * k[r[0] // (30 * 86400)],
          "low": r[3] * k[r[0] // (30 * 86400)], "close": r[4] * k[r[0] // (30 * 86400)]} for r in g]
    return CM.enrich(c, bars)


def _init(c):
    global _C
    _C = c


def run(name):
    try:
        sigs = SG.signals(name, _C)
        rt = sim(_C, sigs)
        return name, [(float(r), int(t)) for r, t in rt]
    except Exception as exc:                       # a broken strategy must not stop the scan
        return name, "ERR " + type(exc).__name__ + ": " + str(exc)[:80]


def summarise(rt, t0, t1):
    span = t1 - t0
    q = [0.0] * 4; n_q = [0] * 4; ses = {}
    for r, t in rt:
        k = min(3, int((t - t0) / (span / 4))); q[k] += r; n_q[k] += 1
        s = ses.setdefault(SG.session_of(t), [0, 0.0]); s[0] += 1; s[1] += r
    cut = t0 + span * 8 / 12
    tune = sum(r for r, t in rt if t < cut); check = sum(r for r, t in rt if t >= cut)
    n = len(rt); tot = float(sum(r for r, _ in rt))
    wins = sum(1 for r, _ in rt if r > 0)
    return {"trades": n, "total_R": round(tot, 1), "avg_R": round(tot / n, 3) if n else 0.0,
            "win_rate": round(wins / n, 3) if n else None,
            "quarters": [round(x, 1) for x in q], "quarter_trades": n_q,
            "first8m_R": round(tune, 1), "last4m_R": round(check, 1),
            "sessions": {k: {"trades": v[0], "R": round(v[1], 1)} for k, v in ses.items()}}


def verdict(st):
    why = []
    if st["trades"] < MIN_TRADES: why.append(f"only {st['trades']} trades")
    if st["avg_R"] < MIN_AVG: why.append(f"average {st['avg_R']}R")
    if st["first8m_R"] <= 0: why.append("lost in the first 8 months")
    if st["last4m_R"] <= 0: why.append("lost in the last 4 months")
    if sum(1 for x in st["quarters"] if x > 0) < 3: why.append("positive in under 3 quarters")
    return not why, why


if __name__ == "__main__":
    c = load(*sys.argv[1:4]); out_path = sys.argv[4] if len(sys.argv) > 4 else "proven.json"
    t0, t1 = c[0]["time"], c[-1]["time"]
    names = [n for n in SG.LINEUP if SG.tf_of(n) != 1]          # 1-minute strategies need 1-minute data
    with Pool(2, initializer=_init, initargs=(c,)) as p:
        res = dict(p.map(run, names, chunksize=1))
    out, errors = {}, {}
    for n in names:
        if isinstance(res[n], str): errors[n] = res[n]; continue
        st = summarise(res[n], t0, t1); ok, why = verdict(st)
        st["proven"] = ok; st["why_not"] = why
        st["armed_sessions"] = sorted(k for k, v in st["sessions"].items()
                                      if v["trades"] >= MIN_SESSION_TRADES and v["R"] > 0) if ok else []
        out[n] = st
    meta = {"built": dt.datetime.utcnow().strftime("%Y-%m-%d"), "from": dt.datetime.utcfromtimestamp(t0).strftime("%Y-%m-%d"),
            "to": dt.datetime.utcfromtimestamp(t1).strftime("%Y-%m-%d"), "data": "Dukascopy XAU/USD 5m bid, with XAG/USD and DOLLAR.IDX",
            "costs": "2.5 pips spread per trade; half off at TP1 (2R), stop to entry, rest to TP2 (3R)",
            "rule": f">= {MIN_TRADES} trades, avg >= {MIN_AVG}R, positive first 8 months and last 4 months, >= 3 of 4 quarters up",
            "tested": len(out), "proven": sum(v["proven"] for v in out.values()), "errors": errors}
    json.dump({"meta": meta, "strategies": out}, open(out_path, "w"), indent=1)
    print(json.dumps(meta, indent=1))
    for n, v in sorted(out.items(), key=lambda kv: -kv[1]["total_R"]):
        print(f"{'PROVEN' if v['proven'] else '      '} {v['total_R']:7.1f}R {v['trades']:5d} trades avg {v['avg_R']:+.3f}  q{v['quarters']}  {n}")
