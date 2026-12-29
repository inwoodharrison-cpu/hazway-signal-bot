"""Offline candidate screen on historical 5-minute gold, not independent validation.

Usage:  python tools/proven_scan.py gold.json silver.json dxy.json [out.json]
  each input is a list of [unix_time, open, high, low, close, volume] rows, 5-minute bars (OANDA).

Every strategy is run on the whole year with the bot's own simulator (half off at TP1, stop to entry, rest to TP2,
2.5 pips of spread taken off every trade). Gold, silver, the dollar index and volume are attached to the candles
exactly as they are live (cross_markets.enrich), so strategies that read them see what the live bot sees.

A strategy passes this preliminary screen when all of these hold:
  * at least MIN_TRADES trades in the year,
  * positive total R in the first 8 months AND in the last 4 months (picked on one, confirmed on the other),
  * positive R in at least 3 of the 4 quarters,
  * average R of at least MIN_AVG per trade.
Sessions with sufficient positive evidence are candidates only. Writes a research-only report;
never overwrites proven.json or arms strategies. The time split is a screen, not independent validation."""
import sys, json, datetime as dt, math, os, tempfile
from pathlib import Path
from multiprocessing import Pool
sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
import strategies as SG
import cross_markets as CM
from agents import sim

MIN_TRADES, MIN_AVG, MIN_SESSION_TRADES = 40, 0.03, 12
_C = None


def _rows(path):
    with open(path) as f:
        rows = json.load(f)
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected non-empty candle rows")
    last = -1
    for r in rows:
        if not isinstance(r, list) or len(r) != 6 or any(
                type(v) not in (int, float) or not math.isfinite(v) for v in r):
            raise ValueError("invalid candle row")
        t, o, h, l, c, v = r
        if t != int(t) or t % 300 or t <= last:
            raise ValueError("candles must be unique, ordered 5-minute timestamps")
        if not 0 < l <= min(o, c) <= max(o, c) <= h or v < 0:
            raise ValueError("invalid OHLC or volume")
        last = t
    return rows


def load(gold, silver, dxy):
    g = _rows(gold)
    bars = {"vol": {r[0]: (r[4], r[5]) for r in g},
            "xag": {r[0]: (r[4], r[5]) for r in _rows(silver)},
            "dxy": {r[0]: (r[4], r[5]) for r in _rows(dxy)}}
    # Keep actual historical prices. Full-month rescaling leaks later closes
    # into earlier decisions and changes the economic meaning of pip distances.
    c = [dict(zip(("time", "open", "high", "low", "close"), r[:5])) for r in g]
    return CM.enrich(c, bars)


def research_path(path):
    p = Path(path).resolve()
    approved = Path(__file__).resolve().parent.parent / "proven.json"
    if p.name == "proven.json" or p == approved.resolve():
        raise ValueError("research cannot overwrite the approved lineup")
    return p


def write_report(path, report):
    p = research_path(path)
    # Atomic replacement also avoids modifying an approved file via a hardlink.
    with tempfile.NamedTemporaryFile("w", dir=p.parent, delete=False) as f:
        tmp = f.name
        try:
            json.dump(report, f, indent=1, allow_nan=False)
            f.close()
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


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
    if span <= 0 or any(not math.isfinite(r) or not t0 <= t <= t1 for r, t in rt):
        raise ValueError("invalid replay span or outcomes")
    q = [0.0] * 4; n_q = [0] * 4; ses = {}
    for r, t in rt:
        k = min(3, int((t - t0) / (span / 4))); q[k] += r; n_q[k] += 1
        s = ses.setdefault(SG.session_of(t), [0, 0.0]); s[0] += 1; s[1] += r
    cut = t0 + span * 8 / 12
    tune = sum(r for r, t in rt if t < cut); check = sum(r for r, t in rt if t >= cut)
    n_tune = sum(t < cut for _, t in rt)
    n = len(rt); tot = float(sum(r for r, _ in rt))
    wins = sum(1 for r, _ in rt if r > 0)
    return {"trades": n, "total_R": round(tot, 1), "avg_R": round(tot / n, 3) if n else 0.0,
            "win_rate": round(wins / n, 3) if n else None,
            "quarters": [round(x, 1) for x in q], "quarter_trades": n_q,
            "first8m_R": round(tune, 1), "last4m_R": round(check, 1),
            "first8m_trades": n_tune, "last4m_trades": n - n_tune,
            "sessions": {k: {"trades": v[0], "R": round(v[1], 1)} for k, v in ses.items()}}


def verdict(st):
    why = []
    if st["trades"] < MIN_TRADES: why.append(f"only {st['trades']} trades")
    if st["avg_R"] < MIN_AVG: why.append(f"average {st['avg_R']}R")
    if st["first8m_trades"] < 12 or st["last4m_trades"] < 12: why.append("fewer than 12 trades in a time split")
    if st["first8m_R"] <= 0: why.append("lost in the first 8 months")
    if st["last4m_R"] <= 0: why.append("lost in the last 4 months")
    if sum(1 for x in st["quarters"] if x > 0) < 3: why.append("positive in under 3 quarters")
    return not why, why


def screen_result(rt, t0, t1):
    st = summarise(rt, t0, t1)
    ok, why = verdict(st)
    st.update(screen_pass=ok, why_not=why, proven=False, armed_sessions=[])
    st["candidate_sessions"] = sorted(k for k, v in st["sessions"].items()
                                      if v["trades"] >= MIN_SESSION_TRADES and v["R"] > 0) if ok else []
    return st


if __name__ == "__main__":
    out_path = research_path(sys.argv[4] if len(sys.argv) > 4 else "research_candidates.json")
    c = load(*sys.argv[1:4])
    t0, t1 = c[0]["time"], c[-1]["time"]
    names = [n for n in SG.LINEUP if SG.tf_of(n) != 1]          # 1-minute strategies need 1-minute data
    with Pool(2, initializer=_init, initargs=(c,)) as p:
        res = dict(p.map(run, names, chunksize=1))
    out, errors = {}, {}
    for n in names:
        if isinstance(res[n], str): errors[n] = res[n]; continue
        try:
            st = screen_result(res[n], t0, t1)
        except ValueError as exc:
            errors[n] = str(exc); continue
        out[n] = st
    meta = {"built": dt.datetime.utcnow().strftime("%Y-%m-%d"), "from": dt.datetime.utcfromtimestamp(t0).strftime("%Y-%m-%d"),
            "to": dt.datetime.utcfromtimestamp(t1).strftime("%Y-%m-%d"), "data": "user-supplied XAU/USD, XAG/USD and dollar index 5m rows; source unverified",
            "validation_state": "research_only", "price_basis": "unscaled historical OHLC",
            "costs": "Legacy simulator: 2.5 pips spread; half off at strategy TP1, stop to entry, rest to TP2; strategy-specific replay may differ",
            "rule": f">= {MIN_TRADES} trades, avg >= {MIN_AVG}R, positive first 8/12 and final 4/12 of span (>=12 trades each), >= 3 of 4 quarters up",
            "tested": len(out), "screen_pass": sum(v["screen_pass"] for v in out.values()), "proven": 0, "errors": errors}
    write_report(out_path, {"meta": meta, "strategies": out})
    print(json.dumps(meta, indent=1))
    for n, v in sorted(out.items(), key=lambda kv: -kv[1]["total_R"]):
        print(f"{'SCREEN PASS' if v['screen_pass'] else '           '} {v['total_R']:7.1f}R {v['trades']:5d} trades avg {v['avg_R']:+.3f}  q{v['quarters']}  {n}")
