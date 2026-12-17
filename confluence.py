"""Extra confirmation for paper trades. It can only ever add support: it never votes against, vetoes or blocks.

A setup is confirmed when four things all point the same way as the trade: the 15m trend, the 1h trend,
ADX above 25, and price on the right side of the day's average price (VWAP estimate).
"""
import numpy as np, pandas as pd

MIN_BARS = 600

def _ema(s, n): return s.ewm(span=n, adjust=False).mean()

def features(c):
    d = pd.DataFrame(c); d.index = pd.to_datetime(d["time"], unit="s", utc=True)
    o, h, l, cl = d.open, d.high, d.low, d.close
    f = {}
    tr = pd.concat([h - l, (h - cl.shift()).abs(), (l - cl.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/14, adjust=False).mean()
    def closed(rule):
        r = d.resample(rule).close.last().dropna()
        fast, slow = _ema(r, 20), _ema(r, 50)
        t = np.sign(fast - slow).where((np.sign(r - fast) == np.sign(fast - slow)), 0)
        t.index = t.index + pd.Timedelta(rule)
        return t.reindex(d.index + pd.Timedelta("5min"), method="ffill").fillna(0).values
    f["15m trend"] = closed("15min"); f["1h trend"] = closed("1h")
    up, dn = h.diff(), -l.diff()
    p = pd.Series(np.where((up > dn) & (up > 0), up, 0), d.index).ewm(alpha=1/14, adjust=False).mean() / atr
    m = pd.Series(np.where((dn > up) & (dn > 0), dn, 0), d.index).ewm(alpha=1/14, adjust=False).mean() / atr
    adx = (100 * (p - m).abs() / (p + m).replace(0, np.nan)).ewm(alpha=1/14, adjust=False).mean()
    f["ADX"] = np.where(adx > 25, np.sign(p - m), 0)
    day = d.index.floor("D"); tp = (h + l + cl) / 3
    vw = tp.groupby(day).cumsum() / (tp.groupby(day).cumcount() + 1)
    f["VWAP side"] = np.sign(cl - vw).values
    return {k: float(np.asarray(v)[-1]) for k, v in f.items()}

def vote(sig, candles, long_history=None):
    """A council vote for the trade's own side when everything lines up, otherwise None."""
    try:
        bars = list(candles or [])
        if bars:
            bars = [x for x in (long_history or []) if x["time"] < bars[0]["time"]] + bars
        bars = [x for x in bars if x["time"] <= int(sig["time"])][-3000:]
        if len(bars) < MIN_BARS or int(sig["time"]) - bars[-1]["time"] > 900: return None
        want = 1 if sig["side"] == "BUY" else -1
        if not all(v == want for v in features(bars).values()): return None
        return {"agent": "confluence", "dir": sig["side"], "conf": 70, "veto": False, "until": "",
                "reason": "15m trend, 1h trend, ADX and VWAP all line up"}
    except Exception:
        return None
