"""
Strategy library for ALPHA's tournament. Every strategy takes 5-minute candles
(list of {time, open, high, low, close}, oldest first) and returns signals in one shape:
{time, side, entry, sl, tp1, tp2, risk_pips}. Exits are shared: TP1 = 2R, TP2 = 3R.
"""
import numpy as np, pandas as pd
import sdp

PIP = 0.10
MIN_PIPS, MAX_PIPS = 15, 80

def frame(c):
    d = pd.DataFrame(c); d.index = pd.to_datetime(d["time"], unit="s", utc=True)
    return d

def atr(d, n=14):
    tr = pd.concat([d.high - d.low, (d.high - d.close.shift()).abs(), (d.low - d.close.shift()).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()

def make(t, side, entry, sl):
    risk = abs(entry - sl)
    rp = risk / PIP
    if not (MIN_PIPS <= rp <= MAX_PIPS) or risk <= 0:
        return None
    k = 1 if side == "BUY" else -1
    return {"time": int(t), "side": side, "entry": round(entry, 2), "sl": round(sl, 2),
            "tp1": round(entry + k * 2 * risk, 2), "tp2": round(entry + k * 3 * risk, 2), "risk_pips": round(rp, 1)}

def spaced(sigs, gap=6 * 300):
    out, last = [], {}
    for s in sorted(sigs, key=lambda x: x["time"]):
        if s and s["time"] - last.get(s["side"], -1e12) >= gap:
            out.append(s); last[s["side"]] = s["time"]
    return out

def to15(d):
    g = d.resample("15min", label="left", closed="left").agg({"open": "first", "high": "max", "low": "min", "close": "last", "time": "last"}).dropna()
    return g   # 'time' = start of the last 5-min candle in the bar, so live freshness works

# 1) Hazway SDP: trendline sweep + structure flip
def sdp_sweep(c, piv=5, sweep=30):
    return sdp.compute(c, piv=piv, sweep_lookback=sweep, max_sl=MAX_PIPS)["signals"]

# 2) EMA pullback in trend (5m)
def ema_pullback(c, fast=21, slow=55):
    d = frame(c); ef, es, a = d.close.ewm(span=fast, adjust=False).mean(), d.close.ewm(span=slow, adjust=False).mean(), atr(d)
    up = (ef > es) & (d.close > es); dn = (ef < es) & (d.close < es)
    xu = (d.close > ef) & (d.close.shift() <= ef.shift()) & (d.low.rolling(4).min() <= ef)
    xd = (d.close < ef) & (d.close.shift() >= ef.shift()) & (d.high.rolling(4).max() >= ef)
    sig = []
    for i in np.where(up & xu)[0]:
        sig.append(make(d.time.iat[i], "BUY", d.close.iat[i], d.low.iloc[max(0, i - 6):i + 1].min() - 0.2 * a.iat[i]))
    for i in np.where(dn & xd)[0]:
        sig.append(make(d.time.iat[i], "SELL", d.close.iat[i], d.high.iloc[max(0, i - 6):i + 1].max() + 0.2 * a.iat[i]))
    return spaced([s for s in sig if s])

# 3) Donchian breakout with 200-EMA filter (15m)
def donchian(c, n=20):
    d = to15(frame(c)); a = atr(d); e200 = d.close.ewm(span=200, adjust=False).mean()
    hi, lo = d.high.rolling(n).max().shift(), d.low.rolling(n).min().shift()
    sig = []
    for i in np.where((d.close > hi) & (d.close > e200))[0]:
        sig.append(make(d.time.iat[i], "BUY", d.close.iat[i], d.close.iat[i] - 1.0 * a.iat[i]))
    for i in np.where((d.close < lo) & (d.close < e200))[0]:
        sig.append(make(d.time.iat[i], "SELL", d.close.iat[i], d.close.iat[i] + 1.0 * a.iat[i]))
    return spaced([s for s in sig if s], gap=4 * 900)

# 4) Asia-range breakout at London open (UTC 00:00-07:00 range, trade 07:00-10:00)
def asia_breakout(c, stop="mid"):
    d = frame(c); a5 = atr(d); sig = []
    for day, g in d.groupby(d.index.date):
        a = g[g.index.hour < 7]; t = g[(g.index.hour >= 7) & (g.index.hour < 10)]
        if len(a) < 40 or t.empty: continue
        hi, lo = a.high.max(), a.low.min(); mid = (hi + lo) / 2
        up = t[t.close > hi]; dn = t[t.close < lo]
        first = min([x.index[0] for x in (up, dn) if not x.empty], default=None)
        if first is None: continue
        if not up.empty and up.index[0] == first:
            k = 2 if stop == "mid" else 4   # stop: 2 or 4 x 5-min ATR back inside the Asia range
            sig.append(make(up.time.iat[0], "BUY", up.close.iat[0], up.close.iat[0] - k * a5.loc[up.index[0]]))
        else:
            k = 2 if stop == "mid" else 4
            sig.append(make(dn.time.iat[0], "SELL", dn.close.iat[0], dn.close.iat[0] + k * a5.loc[dn.index[0]]))
    return [s for s in sig if s]

# 5) RSI(2) mean reversion with 200-EMA filter (15m)
def rsi2(c, lo=10, hi=90):
    d = to15(frame(c)); a = atr(d); e200 = d.close.ewm(span=200, adjust=False).mean()
    ch = d.close.diff(); g = ch.clip(lower=0).ewm(alpha=0.5, adjust=False).mean(); l = (-ch.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
    r = 100 - 100 / (1 + g / l.replace(0, np.nan))
    sig = []
    for i in np.where((r < lo) & (d.close > e200))[0]:
        sig.append(make(d.time.iat[i], "BUY", d.close.iat[i], d.close.iat[i] - 1.0 * a.iat[i]))
    for i in np.where((r > hi) & (d.close < e200))[0]:
        sig.append(make(d.time.iat[i], "SELL", d.close.iat[i], d.close.iat[i] + 1.0 * a.iat[i]))
    return spaced([s for s in sig if s], gap=4 * 900)

# 6) New York opening-range breakout (08:20-08:25 ET candle sets direction)
def ny_orb(c, stop="candle"):
    d = frame(c); ny = d.index.tz_convert("America/New_York"); sig = []
    for day in sorted(set(ny.date)):
        m = (ny.date == day) & (ny.hour == 8) & (ny.minute == 20)
        if not m.any(): continue
        i = int(np.where(m)[0][0])
        if i + 1 >= len(d): continue
        o = d.iloc[i]
        if o.close == o.open: continue
        buy = o.close > o.open
        sl = (o.low if buy else o.high) if stop == "candle" else (o.close - (o.high - o.low) * 1.5 if buy else o.close + (o.high - o.low) * 1.5)
        sig.append(make(o.time, "BUY" if buy else "SELL", o.close, sl))
    return [s for s in sig if s]

LINEUP = {}
for p_ in (3, 5, 7):
    for sw in (20, 30, 45):
        LINEUP[f"Hazway SDP (swing {p_}, sweep {sw})"] = (sdp_sweep, {"piv": p_, "sweep": sw})
for f_, s_ in ((9, 21), (21, 55), (34, 89)):
    LINEUP[f"EMA pullback {f_}/{s_}"] = (ema_pullback, {"fast": f_, "slow": s_})
for n in (20, 40, 80):
    LINEUP[f"Donchian 15m ({n})"] = (donchian, {"n": n})
for st_ in ("mid", "range"):
    LINEUP[f"Asia breakout ({'tight' if st_=='mid' else 'wide'} stop)"] = (asia_breakout, {"stop": st_})
for lo_, hi_ in ((5, 95), (10, 90), (20, 80)):
    LINEUP[f"RSI(2) reversion {lo_}/{hi_}"] = (rsi2, {"lo": lo_, "hi": hi_})
for st_ in ("candle", "wide"):
    LINEUP[f"NY opening range ({st_})"] = (ny_orb, {"stop": st_})

def signals(name, c):
    f, kw = LINEUP[name]
    return f(c, **kw)
