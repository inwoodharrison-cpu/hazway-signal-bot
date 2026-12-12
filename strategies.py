"""
Strategy library for ALPHA's tournament. Every strategy takes 5-minute candles
(list of {time, open, high, low, close}, oldest first) and returns signals in one shape:
{time, side, entry, sl, tp1, tp2, risk_pips}. Exits are shared: TP1 = 2R, TP2 = 3R.
"""
import numpy as np, pandas as pd
import sdp

PIP = 0.10
MIN_PIPS, MAX_PIPS = 15, 400
STOP_CAP = {1: 80, 5: 80, 15: 80, 60: 200}   # max stop in pips per timeframe (1h bars need room)

SESSIONS = ["ASIA", "LONDON", "OVERLAP", "NEW YORK"]

def session_of(ts):
    """Trading session for a unix time, by UK clock: Asia 21-07, London 07-12, LDN/NY overlap 12-16, New York 16-21."""
    import datetime as _dt
    from zoneinfo import ZoneInfo
    h = _dt.datetime.fromtimestamp(ts, ZoneInfo("Europe/London")).hour
    return "LONDON" if 7 <= h < 12 else "OVERLAP" if 12 <= h < 16 else "NEW YORK" if 16 <= h < 21 else "ASIA"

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

def resample(c, tf):
    """5-min candles -> tf-min candles. 'time' = start of the last 5-min candle in the bar,
    so entries line up with the 5-min data used for testing and live tracking."""
    if tf == 5: return c
    d = frame(c)
    g = d.resample(f"{tf}min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "time": ["last", "count"]}).dropna()
    g.columns = ["open", "high", "low", "close", "time", "n"]
    if len(g) and g.n.iat[-1] < tf // 5: g = g.iloc[:-1]
    return [{"time": int(r.time), "open": r.open, "high": r.high, "low": r.low, "close": r.close} for r in g.itertuples()]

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
    d = frame(c); a = atr(d); e200 = d.close.ewm(span=200, adjust=False).mean()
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
    d = frame(c); a = atr(d); e200 = d.close.ewm(span=200, adjust=False).mean()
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

# 7) Bollinger squeeze breakout: bands at their tightest in 100 bars, then a close outside them
def bb_squeeze(c, n=20):
    d = frame(c); a = atr(d); m = d.close.rolling(n).mean(); sd = d.close.rolling(n).std()
    up, lo = m + 2 * sd, m - 2 * sd; width = (up - lo) / m
    sq = width.shift() <= width.rolling(100).min().shift() * 1.1
    sig = []
    for i in np.where(sq & (d.close > up))[0]:
        sig.append(make(d.time.iat[i], "BUY", d.close.iat[i], m.iat[i] - 0.2 * a.iat[i]))
    for i in np.where(sq & (d.close < lo))[0]:
        sig.append(make(d.time.iat[i], "SELL", d.close.iat[i], m.iat[i] + 0.2 * a.iat[i]))
    return spaced([s for s in sig if s])

# 8) Previous-day high / low sweep and reclaim (liquidity grab)
def pdh_sweep(c, buf=0.3):
    d = frame(c); a = atr(d); day = d.index.normalize()
    dd = d.groupby(day).agg(h=("high", "max"), l=("low", "min"))
    ph = pd.Series(day, index=d.index).map(dd.h.shift()); pl = pd.Series(day, index=d.index).map(dd.l.shift())
    sig = []
    sell = (d.high > ph) & (d.close < ph) ; buy = (d.low < pl) & (d.close > pl)
    for i in np.where(sell)[0]:
        sig.append(make(d.time.iat[i], "SELL", d.close.iat[i], d.high.iat[i] + buf * a.iat[i]))
    for i in np.where(buy)[0]:
        sig.append(make(d.time.iat[i], "BUY", d.close.iat[i], d.low.iat[i] - buf * a.iat[i]))
    return spaced([s for s in sig if s], gap=12 * 300)

# 9) MACD cross in the direction of the 200 EMA
def macd_trend(c, fast=12, slow=26):
    d = frame(c); a = atr(d); e200 = d.close.ewm(span=200, adjust=False).mean()
    macd = d.close.ewm(span=fast, adjust=False).mean() - d.close.ewm(span=slow, adjust=False).mean(); sg = macd.ewm(span=9, adjust=False).mean()
    xu = (macd > sg) & (macd.shift() <= sg.shift()) & (macd < 0) & (d.close > e200)
    xd = (macd < sg) & (macd.shift() >= sg.shift()) & (macd > 0) & (d.close < e200)
    sig = []
    for i in np.where(xu)[0]:
        sig.append(make(d.time.iat[i], "BUY", d.close.iat[i], d.low.iloc[max(0, i - 10):i + 1].min() - 0.2 * a.iat[i]))
    for i in np.where(xd)[0]:
        sig.append(make(d.time.iat[i], "SELL", d.close.iat[i], d.high.iloc[max(0, i - 10):i + 1].max() + 0.2 * a.iat[i]))
    return spaced([s for s in sig if s])

TF = {1: "1m", 5: "5m", 15: "15m", 60: "1h"}
LINEUP = {}   # name -> (function, params, timeframe in minutes)
for tf, lab in TF.items():
    for p_, sw in ((5, 30), (7, 45)):
        LINEUP[f"Hazway SDP {lab} (swing {p_})"] = (sdp_sweep, {"piv": p_, "sweep": sw}, tf)
    for f_, s_ in ((21, 55), (34, 89)):
        LINEUP[f"EMA pullback {lab} ({f_}/{s_})"] = (ema_pullback, {"fast": f_, "slow": s_}, tf)
    for n in (20, 40):
        LINEUP[f"Donchian breakout {lab} ({n})"] = (donchian, {"n": n}, tf)
    for lo_, hi_ in ((5, 95), (10, 90)):
        LINEUP[f"RSI(2) reversion {lab} ({lo_}/{hi_})"] = (rsi2, {"lo": lo_, "hi": hi_}, tf)
    LINEUP[f"Bollinger squeeze {lab}"] = (bb_squeeze, {"n": 20}, tf)
    LINEUP[f"Prev-day high/low sweep {lab}"] = (pdh_sweep, {"buf": 0.3}, tf)
    LINEUP[f"MACD trend {lab}"] = (macd_trend, {}, tf)
for st_ in ("mid", "range"):
    LINEUP[f"Asia breakout 5m ({'tight' if st_ == 'mid' else 'wide'} stop)"] = (asia_breakout, {"stop": st_}, 5)
for st_ in ("candle", "wide"):
    LINEUP[f"NY opening range 5m ({st_} stop)"] = (ny_orb, {"stop": st_}, 5)

FIB_LEVELS = (0.236, 0.382, 0.5, 0.618, 0.705, 0.786)
ENTRIES = {"market": None, **{f"fib{str(f)[2:]}": f for f in FIB_LEVELS}}
ENTRY_LABEL = {"market": "market entry", **{f"fib{str(f)[2:]}": f"Fib {f} entry" for f in FIB_LEVELS}}

def fib_entry(sigs, c, tf, f):
    """Turn market signals into Fibonacci pull-back entries.
    Swing = signal's stop to the furthest price of the move (last 20 bars of its timeframe).
    Entry = that swing's f retracement; filled only if price pulls back within 3 bars of the
    signal's timeframe (at least an hour on 5m). Stop unchanged, so risk shrinks and TPs stay 2R / 3R."""
    idx = {x["time"]: i for i, x in enumerate(c)}
    look = max(20, 20 * tf // 5); wait = max(12, 3 * tf // 5); out = []
    for s in sigs:
        i = idx.get(s["time"])
        if i is None: continue
        buy = s["side"] == "BUY"; sl = s["sl"]
        ext = max(x["high"] for x in c[max(0, i - look):i + 1]) if buy else min(x["low"] for x in c[max(0, i - look):i + 1])
        lvl = ext - f * (ext - sl) if buy else ext + f * (sl - ext)
        lvl = min(lvl, s["entry"]) if buy else max(lvl, s["entry"])
        for j in range(i + 1, min(i + 1 + wait, len(c))):
            x = c[j]
            if (x["low"] <= lvl) if buy else (x["high"] >= lvl):
                stopped = (x["low"] <= sl) if buy else (x["high"] >= sl)
                t = c[j - 1]["time"] if stopped else x["time"]      # stop in the fill bar counts as a loss
                n = make(t, s["side"], lvl, sl)
                if n: out.append(n)
                break
            if (x["low"] <= sl) if buy else (x["high"] >= sl): break   # stopped before filling: no trade
    return out

def tf_of(name):
    return LINEUP[name][2]

def signals(name, c, entry="market", c1=None):
    """c = 5-min candles; c1 = 1-min candles (needed only for 1m strategies)."""
    f, kw, tf = LINEUP[name]
    base = c1 if tf == 1 else c
    if not base: return []
    sig = [x for x in f(base if tf == 1 else resample(base, tf), **kw) if x and x["risk_pips"] <= STOP_CAP[tf]]
    if ENTRIES.get(entry):
        sig = [x for x in fib_entry(sig, base, 5 if tf == 1 else tf, ENTRIES[entry]) if x["risk_pips"] <= STOP_CAP[tf]]
    return sig


# plain-English description of each strategy family, used in the Telegram call
DESC = {
    "Hazway SDP": "Liquidity sweep of a trendline, then a break of structure the other way: trapped traders fuel the move.",
    "EMA pullback": "Trend is up/down on the moving averages and price has pulled back to the fast average and turned again.",
    "Donchian breakout": "Price closed beyond its recent range high/low in the direction of the 200 EMA: momentum breakout.",
    "RSI(2) reversion": "Short-term overstretched move against the main trend (RSI-2 extreme): buying the dip / selling the rip.",
    "Bollinger squeeze": "Volatility compressed to its tightest in 100 bars, then a close outside the bands: expansion breakout.",
    "Prev-day high/low sweep": "Price ran yesterday's high/low (stops taken) and closed back inside: liquidity grab reversal.",
    "MACD trend": "MACD turned back in the direction of the 200 EMA trend after a pullback: trend continuation.",
    "Asia breakout": "Break of the Asian session range at the London open.",
    "NY opening range": "Direction set by the first New York candle (08:20 ET) and traded with it.",
}

def describe(name):
    for k, v in DESC.items():
        if name.startswith(k): return v
    return ""


# ── tuned variants found by the OPTIMIZER (vectorbt) and handed to the Backtester ──
FAMILY = {"ema": (ema_pullback, lambda p: {"fast": p[0], "slow": p[1]}, "EMA pullback"),
          "donchian": (donchian, lambda p: {"n": p[0]}, "Donchian breakout"),
          "rsi2": (rsi2, lambda p: {"lo": p[0], "hi": p[1]}, "RSI(2) reversion"),
          "macd": (macd_trend, lambda p: {"fast": p[0], "slow": p[1]}, "MACD trend"),
          "bb": (bb_squeeze, lambda p: {"n": p[0]}, "Bollinger squeeze")}

def register_tuned(items):
    """items: [(family, params, tf)] -> adds '<Family> <tf> (<params>) ⚡' to LINEUP; returns the names."""
    names = []
    for fam, params, tf in items:
        if fam not in FAMILY: continue
        fn, kw, label = FAMILY[fam]
        name = f"{label} {TF[tf]} ({'/'.join(str(x) for x in params)}) ⚡"
        LINEUP[name] = (fn, kw(list(params)), tf); names.append(name)
    return names
