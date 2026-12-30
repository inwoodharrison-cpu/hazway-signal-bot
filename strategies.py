"""
Strategy library for ALPHA's tournament. Every strategy takes 5-minute candles
(list of {time, open, high, low, close}, oldest first) and returns signals in one shape:
{time, side, entry, sl, tp1, tp2, risk_pips}. Exits are shared: TP1 = 2R, TP2 = 3R.
"""
import numpy as np, pandas as pd
import sdp

PIP = 0.10
MIN_PIPS, MAX_PIPS = 15, 400
from trade_quality import MAX_PIPS as PAPER_STOP_CAP
STOP_CAP = {tf: PAPER_STOP_CAP for tf in (1, 5, 15, 60)}  # raw detector ceiling; final structural policy runs at publication

# Strategies whose published rules need a wider stop than the general ceiling (position size scales down with it).
STOP_OVERRIDE = {"London breakout 15m (midpoint stop)": 400}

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
    if not c: return []
    d = frame(c).sort_index()
    # A duplicate or off-grid input must not disguise a missing five-minute bar.
    d = d[~d.index.duplicated(keep=False)]
    d = d[d["time"] % 300 == 0]
    if d.empty: return []
    g = d.resample(f"{tf}min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "time": ["last", "count"]}).dropna()
    g.columns = ["open", "high", "low", "close", "time", "n"]
    # Reject incomplete buckets anywhere in history, not just the latest one.
    g = g[g.n == tf // 5]
    # Cross-market values (cross_markets.enrich) ride along: volume adds up, silver and dollar take the last bar.
    # A bucket with any missing 5-minute value stays missing (NaN) so strategies that need it fail closed.
    extras = [k for k in ("vol", "xag", "dxy") if k in d.columns]
    if extras:
        r = d.resample(f"{tf}min", label="left", closed="left")
        for k in extras:
            if k == "vol":
                g[k] = r[k].apply(lambda s: s.sum() if s.notna().all() else float("nan")).reindex(g.index)
            else:
                g[k] = r[k].apply(lambda s: s.iloc[-1] if len(s) else float("nan")).reindex(g.index)
        return [{"time": int(r_.time), "open": r_.open, "high": r_.high, "low": r_.low, "close": r_.close,
                 **{k: getattr(r_, k) for k in extras}} for r_ in g.itertuples()]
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

# London breakout: freeze the complete Asian range in UK local time.
# Keep the legacy UTC strategy unchanged so its research record remains comparable.
def london_breakout(c, tf=5, mode="close", range_end=7, cutoff=10, atr_mult=2.0):
    """Chronological London range breakout; input contains only completed candles.
    Higher TF timestamps identify the final constituent five-minute candle.
    Retest mode waits for a later edge reaction, never backdates the entry.
    """
    if not c or tf not in (5,15,30) or mode not in ("close","retest"): return []
    d=frame(c).sort_index()
    d=d[~d.index.duplicated(keep=False)]
    offset=tf*60-300
    d=d[d["time"] % (tf*60) == offset]
    local=(d.index-pd.Timedelta(seconds=offset)).tz_convert("Europe/London")
    a5=atr(d); sig=[]
    for day in sorted(set(local.date)):
        g=d[local.date==day]
        idx=(g.index-pd.Timedelta(seconds=offset)).tz_convert("Europe/London")
        a=g[idx.hour<range_end]; t=g[(idx.hour>=range_end)&(idx.hour<cutoff)]
        if a.empty or t.empty: continue
        start=pd.Timestamp(day,tz="Europe/London")
        finish=pd.Timestamp(str(day)+f" {range_end:02d}:00",tz="Europe/London")
        first=int(finish.timestamp())+offset
        expected=list(range(int(start.timestamp())+offset,int(finish.timestamp()),tf*60))
        if a.time.tolist()!=expected: continue
        hi,lo=a.high.max(),a.low.min()
        broken=None
        for bar,r in t.iterrows():
            if int(r.time)!=first: break
            first+=tf*60
            vol=a5.loc[bar]
            if not np.isfinite(vol) or vol<=0: break
            if broken is None:
                side="BUY" if r.close>hi else "SELL" if r.close<lo else None
                if side is None: continue
                if mode=="retest":
                    broken=(side,int(r.time))
                    continue
                distance=atr_mult*vol
                x=make(r.time,side,r.close,r.close-distance if side=="BUY" else r.close+distance)
                if x: sig.append(x)
                break
            side,break_time=broken
            if int(r.time)-break_time>30*60: break
            # Invalidation on a close back inside the frozen range.
            edge=hi if side=="BUY" else lo
            if (r.close<=edge if side=="BUY" else r.close>=edge): break
            touched=r.low<=edge+0.1*vol if side=="BUY" else r.high>=edge-0.1*vol
            direction=r.close>r.open if side=="BUY" else r.close<r.open
            if not (touched and direction): continue
            sl=min(r.low-0.2*vol,r.close-atr_mult*vol) if side=="BUY" else max(r.high+0.2*vol,r.close+atr_mult*vol)
            x=make(r.time,side,r.close,sl)
            if x: sig.append(x)
            break
    return sig


def london_range_mid(c, tf=15, cutoff=10):
    """Published London breakout: 00:00-07:00 UK range; first strong-bodied 15m close outside it
    before 10:00 UK (body at least half the candle); stop at the middle of the range. Completed candles only.
    """
    if not c: return []
    d=frame(c).sort_index()
    d=d[~d.index.duplicated(keep=False)]
    offset=tf*60-300
    d=d[d["time"] % (tf*60) == offset]
    local=(d.index-pd.Timedelta(seconds=offset)).tz_convert("Europe/London")
    out=[]
    for day in sorted(set(local.date)):
        m=local.date==day; g=d[m]; l=local[m]
        asia=g[l.hour<7]; t=g[(l.hour>=7)&(l.hour<cutoff)]
        if asia.empty or t.empty: continue
        # Require the complete frozen UK wall-clock range. Use UTC instants
        # between local boundaries so an offset change cannot conceal a gap.
        start=pd.Timestamp(day,tz="Europe/London")
        finish=pd.Timestamp(str(day)+" 07:00",tz="Europe/London")
        step=tf*60
        expected=list(range(int(start.timestamp())+offset,int(finish.timestamp()),step))
        if asia.time.tolist()!=expected: continue
        hi,lo=float(asia.high.max()),float(asia.low.min())
        first=int(finish.timestamp())+offset
        for _,r in t.iterrows():
            # A missing/invalid earlier London candle means this cannot be
            # certified as the first strong close outside the frozen range.
            if int(r.time)!=first: break
            first+=step
            s=1 if r.close>hi else -1 if r.close<lo else 0
            if not s or s*(r.close-r.open)<.5*(r.high-r.low): continue
            x=make(r.time,"BUY" if s==1 else "SELL",r.close,(hi+lo)/2)
            if x: out.append(x)
            break
    return out

def london_orb(c, mode="close", cutoff=11, range_minutes=15, tf=15):
    """Frozen 08:00 UK opening range, confirmed 15m or 60m entries.
    Input times identify the last constituent 5m candle of each complete timeframe bar.
    First breakout only, no future bars used; missing range or intervening bar invalidates.
    """
    if not c or mode not in ("close","retest") or tf not in (15,60) or range_minutes not in (15,60) or range_minutes%tf: return []
    d=frame(c).sort_index()
    d=d[~d.index.duplicated(keep=False)]
    step=tf*60; offset=step-300
    d=d[d.time%step==offset]
    local=(d.index-pd.Timedelta(seconds=offset)).tz_convert("Europe/London")
    out=[]
    for day in sorted(set(local.date)):
        opening=pd.Timestamp(str(day)+" 08:00",tz="Europe/London")
        end=pd.Timestamp(str(day)+f" {cutoff:02d}:00",tz="Europe/London")
        start=int(opening.timestamp())+offset
        range_end=int(opening.timestamp())+range_minutes*60
        row=d[(d.time>=start)&(d.time<range_end)]
        if row.time.tolist()!=list(range(start,range_end,step)): continue
        hi=float(row.high.max()); lo=float(row.low.min())
        if not np.isfinite(hi-lo) or hi<=lo: continue
        expected=range_end+offset
        broken=None
        for r in d[(d.time>=expected)&(d.time+300<=int(end.timestamp()))].itertuples():
            if int(r.time)!=expected: break
            expected+=step
            if broken is None:
                side="BUY" if r.close>hi else "SELL" if r.close<lo else None
                if side is None: continue
                if mode=="retest":
                    broken=(side,int(r.time))
                    continue
                sl=lo-PIP if side=="BUY" else hi+PIP
                x=make(r.time,side,r.close,sl)
                if x: out.append(x)
                break
            side,break_time=broken
            if int(r.time)-break_time>max(1800,2*step): break
            edge=hi if side=="BUY" else lo
            if (r.close<=edge if side=="BUY" else r.close>=edge): break
            touched=r.low<=edge+PIP if side=="BUY" else r.high>=edge-PIP
            directional=r.close>r.open if side=="BUY" else r.close<r.open
            if not (touched and directional): continue
            sl=r.low-PIP if side=="BUY" else r.high+PIP
            x=make(r.time,side,r.close,sl)
            if x: out.append(x)
            break
    return out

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

# ── ZONE STRATEGIES (supply/demand, liquidity sweeps, key-level clusters) ─────────
def _bars_up(c, tf_from, tf_to):
    """Aggregate bars (tf_from minutes) to tf_to minutes. Each higher bar is stamped with the time of its LAST lower bar,
    so a zone is only 'known' once that bar has closed (no peeking)."""
    d = frame(c); n = max(1, tf_to // tf_from)
    g = d.resample(f"{tf_to}min", label="left", closed="left").agg({"open": "first", "high": "max", "low": "min", "close": "last", "time": ["last", "count"]}).dropna()
    g.columns = ["open", "high", "low", "close", "time", "n"]
    g = g[g.n >= n]
    return [{"time": int(r.time), "open": r.open, "high": r.high, "low": r.low, "close": r.close} for r in g.itertuples()]

def _sd_zones(b):
    """Supply/demand zones on bars b: a tight base (1-3 bars all < 0.6 ATR) then a move away >= 1.6 ATR within 2 bars.
    Returns zones with 'known' = time the move finished (zone tradable only after that)."""
    rng = [x["high"] - x["low"] for x in b]; out = []
    for i in range(15, len(b) - 2):
        a = sum(rng[i - 14:i]) / 14
        if a <= 0: continue
        for n in (1, 2, 3):
            base = b[i - n + 1:i + 1]
            if any(x["high"] - x["low"] > 0.6 * a for x in base): continue
            mv = b[i + 1:i + 3]; ref = base[-1]["close"]
            up = max(x["high"] for x in mv) - ref; dn = ref - min(x["low"] for x in mv)
            if max(up, dn) < 1.6 * a: continue
            if up > dn: out.append({"type": "D", "top": max(max(x["open"], x["close"]) for x in base), "bot": min(x["low"] for x in base), "known": b[i + 2]["time"], "a": a})
            else: out.append({"type": "S", "top": max(x["high"] for x in base), "bot": min(min(x["open"], x["close"]) for x in base), "known": b[i + 2]["time"], "a": a})
            break
    return out

def sd_zone(c, ztf=60, mode="touch", tf=15, diagnostic=None):
    """Trade the FIRST return to a fresh supply/demand zone from a higher timeframe.
    touch: limit entry at the zone edge, stop beyond the far side. rejection: wait for a candle to touch and close back out.
    Optional diagnostic records only event times/categories actually visited in this run."""
    higher = _bars_up(c, tf, ztf)
    zs = _sd_zones(higher); sig = []
    trace = [] if diagnostic is not None else None
    for z in zs:
        buf = 0.15 * z["a"]
        event_time=None; outcome="waiting"
        for x in c:
            if x["time"] <= z["known"]: continue
            if z["type"] == "D":
                if x["close"] < z["bot"]:
                    event_time=x["time"]; outcome="broken"; break
                if x["low"] <= z["top"]:
                    event_time=x["time"]; outcome="touch_no_rejection"
                    if mode == "touch":
                        sig.append(make(x["time"], "BUY", z["top"], z["bot"] - buf))
                    elif x["close"] > z["top"]:
                        result=make(x["time"], "BUY", x["close"], min(x["low"], z["bot"]) - buf)
                        sig.append(result); outcome="rejection_built" if result else "rejection_build_held"
                    break
            else:
                if x["close"] > z["top"]:
                    event_time=x["time"]; outcome="broken"; break
                if x["high"] >= z["bot"]:
                    event_time=x["time"]; outcome="touch_no_rejection"
                    if mode == "touch":
                        sig.append(make(x["time"], "SELL", z["bot"], z["top"] + buf))
                    elif x["close"] < z["bot"]:
                        result=make(x["time"], "SELL", x["close"], max(x["high"], z["top"]) + buf)
                        sig.append(result); outcome="rejection_built" if result else "rejection_build_held"
                    break
        if trace is not None:trace.append((z["known"],event_time,outcome))
    out=spaced([s for s in sig if s])
    if diagnostic is not None:
        diagnostic.update(higher_times=[x["time"] for x in higher],zone_events=trace,
                          spaced_times=[x["time"] for x in out])
    return out


def protective_zone_stop(side, wick, distal, atr_value, multiplier=.2):
    """The stop belongs beyond both the actual zone and rejection wick.
    Raw detector geometry is not a final risk approval; Trade Quality adds
    independent liquidity/ATR/spread checks and rejects excessive distance.
    """
    if side=="BUY":return min(wick,distal)-multiplier*atr_value
    if side=="SELL":return max(wick,distal)+multiplier*atr_value
    raise ValueError("invalid side")


def _matching_sweep_zones(zones, higher, side, at, extreme):
    """Only zones known before the rejection, not already closed through."""
    kind="D" if side=="BUY" else "S"
    matches=[]
    for z in zones:
        if z["type"]!=kind or z["known"]>=at:continue
        if side=="BUY":
            if not z["bot"]-.2*z["a"]<=extreme<=z["top"]:continue
            broken=any(z["known"]<r["time"]<=at and r["close"]<z["bot"] for r in higher)
        else:
            if not z["bot"]<=extreme<=z["top"]+.2*z["a"]:continue
            broken=any(z["known"]<r["time"]<=at and r["close"]>z["top"] for r in higher)
        if not broken:matches.append(z)
    return matches


def swing_sweep(c, look=40, zone_tf=None, tf=15):
    """Liquidity sweep: price runs a recent swing low/high (where stops sit) and closes back inside, then we trade the reversal.
    zone_tf: only take sweeps that happen inside a higher-timeframe supply/demand zone."""
    d = frame(c); a = atr(d).values; H, L, C, T = d.high.values, d.low.values, d.close.values, d.time.values
    higher = _bars_up(c, tf, zone_tf) if zone_tf else []
    zs = _sd_zones(higher) if zone_tf else None
    piv_h = [i for i in range(2, len(d) - 2) if H[i] >= H[i - 2:i + 3].max()]; piv_l = [i for i in range(2, len(d) - 2) if L[i] <= L[i - 2:i + 3].min()]
    sig = []; ph = {}; pl = {}
    for i in range(5, len(d)):
        for p in [p for p in piv_h if p + 2 == i - 1]: ph[p] = H[p]          # a pivot is known 2 bars after it
        for p in [p for p in piv_l if p + 2 == i - 1]: pl[p] = L[p]
        for p, lv in list(pl.items()):
            if i - p > look: pl.pop(p); continue
            if L[i] < lv:
                pl.pop(p)
                match=_matching_sweep_zones(zs,higher,"BUY",T[i],L[i]) if zs is not None else []
                if C[i] > lv and (zs is None or match):
                    distal=min((z["bot"] for z in match),default=L[i])
                    sig.append(make(T[i], "BUY", C[i], protective_zone_stop("BUY",L[i],distal,a[i])))
        for p, lv in list(ph.items()):
            if i - p > look: ph.pop(p); continue
            if H[i] > lv:
                ph.pop(p)
                match=_matching_sweep_zones(zs,higher,"SELL",T[i],H[i]) if zs is not None else []
                if C[i] < lv and (zs is None or match):
                    distal=max((z["top"] for z in match),default=H[i])
                    sig.append(make(T[i], "SELL", C[i], protective_zone_stop("SELL",H[i],distal,a[i])))
    return spaced([s for s in sig if s], gap=8 * 300)

def key_zone(c, tf=15):
    """Key zones: where 2+ levels cluster (previous day high/low, previous week high/low, $25 round numbers).
    Trade a rejection candle: it pokes into the zone and closes back on the side it came from."""
    d = frame(c); a = atr(d).values; day = d.index.normalize(); wk = d.index.tz_localize(None).to_period("W")
    dd = d.groupby(day).agg(h=("high", "max"), l=("low", "min")); ww = d.groupby(wk).agg(h=("high", "max"), l=("low", "min"))
    pdh = pd.Series(day, index=d.index).map(dd.h.shift()).values; pdl = pd.Series(day, index=d.index).map(dd.l.shift()).values
    pwh = pd.Series(wk, index=d.index).map(ww.h.shift()).values; pwl = pd.Series(wk, index=d.index).map(ww.l.shift()).values
    O, H, L, C, T = d.open.values, d.high.values, d.low.values, d.close.values, d.time.values
    sig, used = [], {}
    for i in range(20, len(d)):
        if np.isnan(pdh[i]) or np.isnan(a[i]): continue
        px = C[i]; rn = [round(px / 25) * 25 + k * 25 for k in (-1, 0, 1)]
        lv = sorted([v for v in (pdh[i], pdl[i], pwh[i], pwl[i], *rn) if not np.isnan(v)])
        tol = 0.35 * a[i]
        for j in range(len(lv)):
            grp = [v for v in lv if abs(v - lv[j]) <= tol]
            if len(grp) < 2: continue
            top, bot = max(grp) + 0.1 * a[i], min(grp) - 0.1 * a[i]; key = round(bot, 0)
            if used.get(key, 0) > T[i] - 6 * 3600: continue          # one trade per zone per 6 hours
            if O[i] > top and L[i] <= top and C[i] > top:
                sig.append(make(T[i], "BUY", C[i], min(L[i], bot) - 0.2 * a[i])); used[key] = T[i]; break
            if O[i] < bot and H[i] >= bot and C[i] < bot:
                sig.append(make(T[i], "SELL", C[i], max(H[i], top) + 0.2 * a[i])); used[key] = T[i]; break
    return spaced([s for s in sig if s])

# 10) Session VWAP pullback. Spot gold has no exchange volume, so the average is of typical price
#     since 00:00 UTC (every bar weighted equally): an estimate of VWAP, not a volume-true one.
def vwap_pullback(c, warmup=12, hold=6):
    d = frame(c); a = atr(d); day = d.index.floor("D")
    tp = (d.high + d.low + d.close) / 3
    vw = tp.groupby(day).cumsum() / (tp.groupby(day).cumcount() + 1)
    n = tp.groupby(day).cumcount()
    above = (d.close > vw).astype(int).shift().rolling(hold).sum()
    below = (d.close < vw).astype(int).shift().rolling(hold).sum()
    ready = n >= max(warmup, hold)
    sig = []
    for i in np.where(ready & (above == hold) & (d.low <= vw) & (d.close > vw) & (d.close > d.open))[0]:
        sig.append(make(d.time.iat[i], "BUY", d.close.iat[i], min(d.low.iat[i], vw.iat[i]) - 0.5 * a.iat[i]))
    for i in np.where(ready & (below == hold) & (d.high >= vw) & (d.close < vw) & (d.close < d.open))[0]:
        sig.append(make(d.time.iat[i], "SELL", d.close.iat[i], max(d.high.iat[i], vw.iat[i]) + 0.5 * a.iat[i]))
    return spaced(sorted([s for s in sig if s], key=lambda s: s["time"]))

# 12) Liquidity sweep with a strong rejection wick (15m, London and New York hours).
#     Price runs a swing high/low from the last `look` bars and closes back inside it with a wick of at least
#     `wick` x ATR. Tested on nine months of spot gold after spread: 15m, wick 0.6, 07:00-17:00 UTC.
def sweep_wick(c, look=40, wick=0.6, buf=0.2, hours=(7, 17)):
    d = frame(c); a = atr(d).values; H, L, C, O, T = d.high.values, d.low.values, d.close.values, d.open.values, d.time.values
    n = len(d); sig = []; ph = {}; pl = {}
    for i in range(5, n):
        p = i - 3                                        # a pivot is known two bars after it
        if p >= 2 and H[p] >= H[p - 2:p + 3].max(): ph[p] = H[p]
        if p >= 2 and L[p] <= L[p - 2:p + 3].min(): pl[p] = L[p]
        hr = int(T[i] + 300) // 3600 % 24                # hour (UTC) the bar closed in
        for k in [k for k in ph if i - k > look]: ph.pop(k)
        for k in [k for k in pl if i - k > look]: pl.pop(k)
        for k, lv in list(pl.items()):
            if L[i] < lv:
                pl.pop(k)
                if C[i] > lv and hours[0] <= hr < hours[1] and (min(O[i], C[i]) - L[i]) >= wick * a[i]:
                    sig.append(make(T[i], "BUY", C[i], L[i] - buf * a[i]))
        for k, lv in list(ph.items()):
            if H[i] > lv:
                ph.pop(k)
                if C[i] < lv and hours[0] <= hr < hours[1] and (H[i] - max(O[i], C[i])) >= wick * a[i]:
                    sig.append(make(T[i], "SELL", C[i], H[i] + buf * a[i]))
    return spaced([s for s in sig if s], gap=8 * 300)

# 11) Regular RSI divergence between two confirmed swings. A swing only counts once k later bars exist,
#     and the signal is stamped on that confirming bar, so there is no lookahead.
def rsi_divergence(c, k=3, look=40, n=14):
    d = frame(c); a = atr(d)
    ch = d.close.diff(); g = ch.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); l = (-ch.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    r = (100 - 100 / (1 + g / l.replace(0, np.nan))).values
    H, L, C, O, T = d.high.values, d.low.values, d.close.values, d.open.values, d.time.values
    sig, last_low, last_high = [], None, None
    for i in range(max(2 * k, n), len(d)):
        p = i - k; w = slice(p - k, i + 1)
        if L[p] == L[w].min():
            q = last_low
            if q is not None and 0 < p - q <= look and L[p] < L[q] and r[p] > r[q] + 3 and r[q] < 40 and C[i] > O[i]:
                sig.append(make(T[i], "BUY", C[i], L[p] - 0.2 * a.iat[i]))
            last_low = p
        if H[p] == H[w].max():
            q = last_high
            if q is not None and 0 < p - q <= look and H[p] > H[q] and r[p] < r[q] - 3 and r[q] > 60 and C[i] < O[i]:
                sig.append(make(T[i], "SELL", C[i], H[p] + 0.2 * a.iat[i]))
            last_high = p
    return spaced([s for s in sig if s])


# ── V7 INDICATOR STRATEGIES (Dec 2026) ──────────────────────────────────────────
# Python versions of what the owner's TradingView indicator (Hazway SDP V7) draws, so the
# tournament can test them on the same data as everything else. Every function only looks at
# bars that have already closed: a signal is stamped on the bar that confirms it.

def _hour_trend(c, tf):
    """1-hour close vs 1-hour 50 EMA, as the indicator reads it: from the last fully CLOSED hour.
    Returns +1 / -1 / 0 per bar of c (tf-minute bars, 'time' = start of the last 5-min candle)."""
    opens = [x["time"] + 300 - tf * 60 for x in c]
    hours, closes = [], []
    for x, o in zip(c, opens):
        h = o // 3600
        if hours and hours[-1] == h: closes[-1] = x["close"]
        else: hours.append(h); closes.append(x["close"])
    ema = pd.Series(closes).ewm(span=50, adjust=False).mean().values
    pos = {h: k for k, h in enumerate(hours)}
    out = []
    for o in opens:
        k = pos.get(o // 3600 - 1)          # the hour before the one this bar opens in
        out.append(0 if k is None or k < 50 else (1 if closes[k] > ema[k] else -1))
    return out

def _v4_checks(full, long, i, trend, C, O, e20, a, H, L, dxy1, de1, xag1, se1, volok):
    """The indicator's seven confirmations for the bar at i. See sdp_v4_retest."""
    if long:
        c = (trend[i] == 1, C[i] > e20[i], C[i] - O[i] > 0.4 * a[i])
        if not full: return all(c)
        cross = (dxy1[i] < de1[i], xag1[i] > se1[i])
        score = sum(c) + sum(cross) + bool(volok[i]) + (C[i] > H[i - 1])
    else:
        c = (trend[i] == -1, C[i] < e20[i], O[i] - C[i] > 0.4 * a[i])
        if not full: return all(c)
        cross = (dxy1[i] > de1[i], xag1[i] < se1[i])
        score = sum(c) + sum(cross) + bool(volok[i]) + (C[i] < L[i - 1])
    return bool(c[0]) and any(cross) and score >= 5

def sdp_v4_retest(c, p=5, tf=15, max_pips=100, expiry=60):
    """Hazway SDP V4/V7 entry rules. A strong close through the last swing high (low) freezes the impulse;
    the entry level is the Fibonacci retracement (50-88.2%) that sits inside a same-side supply/demand zone,
    preferring levels that also sit in a fair value gap. After price touches that level, enter on the first
    close back beyond the level and the previous candle, within 5 bars, with the 1H trend. The indicator's own
    60-pip stop limit leaves almost no setups at today's gold prices, so the bot uses its 100-pip ceiling.
    With cross-market data on the candles (cross_markets.enrich: dxy, xag, vol) it scores the same 7 checks as the
    indicator (1H trend, dollar falling/rising, silver rising/falling, volume above its 20-bar average, 20 EMA side,
    close beyond the previous candle, body > 0.4 ATR), needs 5 of 7 and the dollar or silver to agree. A missing
    value fails that check, so a feed gap means no signal. Candles with no such keys (old tests) use the four
    price-only checks and need all four."""
    d = frame(c); a = atr(d).values; e20 = d.close.ewm(span=20, adjust=False).mean().values
    full = "dxy" in d.columns and "xag" in d.columns and "vol" in d.columns
    if full:
        dxy1 = d.dxy.shift(1).values; de1 = d.dxy.ewm(span=20, adjust=False).mean().shift(1).values
        xag1 = d.xag.shift(1).values; se1 = d.xag.ewm(span=20, adjust=False).mean().shift(1).values
        volok = (d.vol > d.vol.rolling(20).mean()).values
    O, H, L, C, T = d.open.values, d.high.values, d.low.values, d.close.values, d.time.values
    trend = _hour_trend(c, tf); n = len(d)
    ratios = (0.5, 0.618, 0.66, 0.71, 0.786, 0.882)
    zones, gaps = [], []                     # zones: [top, bot, demand]; gaps: [top, bot, up]
    hi = lo = None; sig = []; last = -10 ** 9
    armed = touched = False; bull = False; aHi = aLo = sel = zstop = react = None; setup = touch_i = 0
    for i in range(2 * p + 2, n):
        if np.isnan(a[i]): continue
        hi_prev, lo_prev = hi, lo
        c0 = i - p                                                   # pivot candidate, confirmed now
        if H[c0] == H[c0 - p:i + 1].max() and H[c0] > H[c0 - p:c0].max():
            hi = H[c0]
            if hi - C[i] > 1.5 * a[i]: zones = _v7_zone(zones, hi, max(O[c0], C[c0]), False)
        if L[c0] == L[c0 - p:i + 1].min() and L[c0] < L[c0 - p:c0].min():
            lo = L[c0]
            if C[i] - lo > 1.5 * a[i]: zones = _v7_zone(zones, min(O[c0], C[c0]), lo, True)
        zones = [z for z in zones if not (C[i] < z[1] if z[2] else C[i] > z[0])][-5:]
        if L[i] > H[i - 2]: gaps.append([L[i], H[i - 2], True])
        elif H[i] < L[i - 2]: gaps.append([L[i - 2], H[i], False])
        gaps = [g for g in gaps if not (L[i] <= g[1] if g[2] else H[i] >= g[0])][-5:]
        # setup expiry, then a new structure break
        if armed and (i - setup > expiry or (L[i] <= aLo if bull else H[i] >= aHi)): armed = False
        up = hi_prev is not None and lo_prev is not None and C[i] > hi_prev and C[i - 1] <= hi_prev and C[i] - O[i] > 0.6 * a[i] and C[i] - lo_prev > 2 * a[i]
        dn = hi_prev is not None and lo_prev is not None and C[i] < lo_prev and C[i - 1] >= lo_prev and O[i] - C[i] > 0.6 * a[i] and hi_prev - C[i] > 2 * a[i]
        if up or dn:
            bull = up; aHi, aLo = (H[i], lo_prev) if bull else (hi_prev, L[i])
            setup = i; sel = zstop = None; touched = False; best = -1.0
            for r in ratios:
                f = aHi - (aHi - aLo) * r if bull else aLo + (aHi - aLo) * r
                for z in zones:
                    if z[2] == bull and z[1] - 0.15 * a[i] <= f <= z[0] + 0.15 * a[i]:
                        sc = 3.0 - abs(f - (z[0] + z[1]) / 2) / a[i]
                        sc += sum(1 for g in gaps if g[2] == bull and g[1] - 0.2 * a[i] <= f <= g[0] + 0.2 * a[i])
                        if sc > best: best, sel, zstop = sc, f, (z[1] if bull else z[0])
            armed = sel is not None
        if armed and i > setup and not touched and (L[i] <= sel if bull else H[i] >= sel):
            touched, touch_i, react = True, i, (L[i] if bull else H[i])
        if armed and touched:
            react = min(react, L[i]) if bull else max(react, H[i])
            if i - touch_i > 5 or (C[i] < zstop if bull else C[i] > zstop): armed = False
        if not (armed and touched and i > touch_i and i - last > 10): continue
        if bull and C[i] > sel and C[i] > H[i - 1] and _v4_checks(full, True, i, trend, C, O, e20, a, H, L, *( (dxy1, de1, xag1, se1, volok) if full else (None,) * 5)):
            sl = min(zstop, react) - 0.15 * a[i]
            if (C[i] - sl) / PIP <= max_pips:
                sig.append(make(T[i], "BUY", C[i], sl)); last = i; armed = False
        elif not bull and C[i] < sel and C[i] < L[i - 1] and _v4_checks(full, False, i, trend, C, O, e20, a, H, L, *( (dxy1, de1, xag1, se1, volok) if full else (None,) * 5)):
            sl = max(zstop, react) + 0.15 * a[i]
            if (sl - C[i]) / PIP <= max_pips:
                sig.append(make(T[i], "SELL", C[i], sl)); last = i; armed = False
    return [s for s in sig if s]

def _v7_zone(zones, top, bot, dem):
    """Add a zone, merging any overlapping zone of the same side (as the indicator does)."""
    keep = []
    for z in zones:
        if z[2] == dem and top >= z[1] and bot <= z[0]: top, bot = max(top, z[0]), min(bot, z[1])
        else: keep.append(z)
    return keep + [[top, bot, dem]]

def reaction_zone(c, tf=15, ztf=60, touches=0):
    """The indicator's KEY REACTION ZONES: on the zone timeframe, a candle closes beyond the last 10 bars with a
    body over 1.2 ATR; the last opposite-colour candle before it (within 6 bars, range under 3 ATR) is the zone.
    It dies when a zone-timeframe candle closes through it, after its second visit, or when 3 newer zones of the
    same side exist. Trade: a bar enters the zone from outside and closes back out the right way (a reaction
    candle), stop beyond both that candle and the distal zone edge (60 to 100 pips; reject wider unsafe zones). touches=0 trades only the first visit (fresh); touches=1 also trades the second."""
    b = _bars_up(c, tf, ztf) if ztf > tf else c
    if len(b) < 30: return []
    hb = frame(b); ha = atr(hb).values
    BO, BH, BL, BC, BT = hb.open.values, hb.high.values, hb.low.values, hb.close.values, hb.time.values
    zs = []
    for i in range(11, len(b)):
        if np.isnan(ha[i]): continue
        for dem in (True, False):
            brk = BC[i] > BH[i - 10:i].max() and BC[i] - BO[i] > 1.2 * ha[i] if dem else BC[i] < BL[i - 10:i].min() and BO[i] - BC[i] > 1.2 * ha[i]
            if not brk: continue
            for k in range(1, 7):
                j = i - k
                if (BC[j] < BO[j]) if dem else (BC[j] > BO[j]):
                    if BH[j] - BL[j] <= 3 * ha[i]: zs.append({"dem": dem, "top": BH[j], "bot": BL[j], "known": BT[i], "i": i})
                    break
    for side in (True, False):                                       # replaced by the 3rd newer zone of its side
        same = [z for z in zs if z["dem"] == side]
        for k, z in enumerate(same): z["until"] = same[k + 3]["known"] if k + 3 < len(same) else 10 ** 12
    for z in zs:                                                     # killed by a zone-timeframe close through it
        z["dead"] = next((BT[j] for j in range(z["i"] + 1, len(b)) if (BC[j] < z["bot"] if z["dem"] else BC[j] > z["top"])), 10 ** 12)
    d = frame(c); a = atr(d).values; O, H, L, C, T = d.open.values, d.high.values, d.low.values, d.close.values, d.time.values
    import bisect
    sig = []
    for z in zs:
        end = min(z["until"], z["dead"]); visits = 0
        for i in range(max(1, bisect.bisect_right(T, z["known"])), len(d)):
            if T[i] > end: break
            if z["dem"] and L[i] <= z["top"] and L[i - 1] > z["top"]:
                if visits <= touches and C[i] > z["bot"] and C[i] > O[i] and not np.isnan(a[i]):
                    sl = min(C[i] - 60 * PIP, protective_zone_stop("BUY",L[i],z["bot"],a[i]))
                    if (C[i] - sl) / PIP <= 100: sig.append(make(T[i], "BUY", C[i], sl))
                visits += 1
            elif not z["dem"] and H[i] >= z["bot"] and H[i - 1] < z["bot"]:
                if visits <= touches and C[i] < z["top"] and C[i] < O[i] and not np.isnan(a[i]):
                    sl = max(C[i] + 60 * PIP, protective_zone_stop("SELL",H[i],z["top"],a[i]))
                    if (sl - C[i]) / PIP <= 100: sig.append(make(T[i], "SELL", C[i], sl))
                visits += 1
            if visits >= 2: break
    return spaced([s for s in sig if s])

def strong_level(c, piv=12, gap=2.0):
    """The indicator's STRONG LEVELS: swing highs/lows (12 bars each side) that were followed by a move of 3+ ATR.
    Levels within $2 merge and count as another touch; a level is strong at 2+ touches or one 6+ ATR reaction.
    Trade: price comes up to a strong level from one side, pokes it and closes back (a rejection), with the stop
    just beyond the candle. One trade per level per 6 hours."""
    d = frame(c); a = atr(d).values; O, H, L, C, T = d.open.values, d.high.values, d.low.values, d.close.values, d.time.values
    lv_p, lv_n, lv_r = [], [], []                                    # price, touches, best reaction (in ATR)
    used = {}; sig = []
    for i in range(2 * piv + 1, len(d)):
        if np.isnan(a[i]): continue
        p0 = i - piv
        if H[p0] == H[p0 - piv:i + 1].max():
            mv = (H[p0] - L[i - 11:i + 1].min()) / a[i]
            if mv >= 3: _v7_level(lv_p, lv_n, lv_r, H[p0], mv)
        if L[p0] == L[p0 - piv:i + 1].min():
            mv = (H[i - 11:i + 1].max() - L[p0]) / a[i]
            if mv >= 3: _v7_level(lv_p, lv_n, lv_r, L[p0], mv)
        if not lv_p: continue
        P = np.array(lv_p); strong = (np.array(lv_n) >= 2) | (np.array(lv_r) >= 6)
        res = strong & (H[i] >= P) & (C[i] < P) & (C[i - 1] < P) & (O[i] < P)
        sup = strong & (L[i] <= P) & (C[i] > P) & (C[i - 1] > P) & (O[i] > P)
        for k in np.where(res | sup)[0]:
            key = round(P[k], 1)
            if T[i] - used.get(key, -10 ** 12) < 6 * 3600: continue
            used[key] = T[i]
            s = make(T[i], "SELL", C[i], H[i] + 0.2 * a[i]) if res[k] else make(T[i], "BUY", C[i], L[i] - 0.2 * a[i])
            if s: sig.append(s)
            break
    return spaced(sig)

def _v7_level(lp, ln, lr, price, mv, tol=2.0):
    for k, p in enumerate(lp):
        if abs(p - price) <= tol:
            ln[k] += 1; lr[k] = max(lr[k], mv); return
    lp.append(price); ln.append(1); lr.append(mv)
    if len(lp) > 250: lp.pop(0); ln.pop(0); lr.pop(0)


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
for tf in (5, 15):
    LINEUP[f"VWAP pullback {TF[tf]}"] = (vwap_pullback, {}, tf)
    LINEUP[f"RSI divergence {TF[tf]}"] = (rsi_divergence, {}, tf)
LINEUP["London breakout 5m (Asia range)"] = (london_breakout, {}, 5)
LINEUP["London breakout 5m (retest)"] = (london_breakout, {"mode":"retest","atr_mult":1.5}, 5)
LINEUP["London breakout 15m (close)"] = (london_breakout, {"tf":15,"atr_mult":1.5}, 15)
LINEUP["London breakout 5m (08:00 range)"] = (london_breakout, {"range_end":8,"cutoff":11,"atr_mult":1.5}, 5)
LINEUP["London breakout 15m (midpoint stop)"] = (london_range_mid, {}, 15)
LINEUP["Liquidity sweep 15m (wick 0.6)"] = (sweep_wick, {}, 15)
LINEUP["London ORB 15m (close)"] = (london_orb, {}, 15)
LINEUP["London ORB 15m (retest)"] = (london_orb, {"mode":"retest"}, 15)
LINEUP["London ORB 1h range (15m close)"] = (london_orb, {"range_minutes":60,"cutoff":12}, 15)
LINEUP["London ORB 1h range (15m retest)"] = (london_orb, {"range_minutes":60,"mode":"retest","cutoff":12}, 15)
LINEUP["London ORB 1h range (1h close)"] = (london_orb, {"range_minutes":60,"tf":60,"cutoff":12}, 60)
for st_ in ("mid", "range"):
    LINEUP[f"Asia breakout 5m ({'tight' if st_ == 'mid' else 'wide'} stop)"] = (asia_breakout, {"stop": st_}, 5)
for st_ in ("candle", "wide"):
    LINEUP[f"NY opening range 5m ({st_} stop)"] = (ny_orb, {"stop": st_}, 5)

# zone strategies (multi-timeframe): kept OUT of the live line-up until the walk-forward shows they add something
ZONE_LINEUP = {}
for etf, ztf in ((5, 60), (15, 60), (15, 240)):
    zl = "1h" if ztf == 60 else "4h"
    ZONE_LINEUP[f"S/D zone rejection {TF[etf]} ({zl} zones)"] = (sd_zone, {"ztf": ztf, "mode": "rejection", "tf": etf}, etf)
for etf in (5, 15, 60):
    ZONE_LINEUP[f"Liquidity sweep {TF[etf]}"] = (swing_sweep, {"tf": etf}, etf)
for etf, ztf in ((5, 60), (15, 60), (15, 240)):
    ZONE_LINEUP[f"Sweep into S/D zone {TF[etf]} ({'1h' if ztf == 60 else '4h'} zones)"] = (swing_sweep, {"tf": etf, "zone_tf": ztf}, etf)
for etf in (5, 15):
    ZONE_LINEUP[f"Key zone bounce {TF[etf]}"] = (key_zone, {"tf": etf}, etf)

# live since 13 Dec 2026: walk-forward over 26 weeks with the strict council, +51.5R vs +45R, worst drawdown 5.3% vs 8.7%
LINEUP.update(ZONE_LINEUP)

# V7 indicator strategies (18 Dec 2026): in the line-up so the BACKTESTER and VAULT test them like everything else.
# Paper scanning stays limited to paper_lineup.FOCUS, so nothing here posts a signal on its own.
V7_LINEUP = {}
for tf in (5, 15, 60):
    V7_LINEUP[f"SDP V4 retest {TF[tf]}"] = (sdp_v4_retest, {"tf": tf}, tf)
for etf, ztf in ((5, 60), (15, 60), (15, 240)):
    V7_LINEUP[f"Reaction zone {TF[etf]} ({'1h' if ztf == 60 else '4h'} zones, fresh)"] = (reaction_zone, {"tf": etf, "ztf": ztf}, etf)
V7_LINEUP["Reaction zone 15m (1h zones, 2 visits)"] = (reaction_zone, {"tf": 15, "ztf": 60, "touches": 1}, 15)
for tf in (5, 15):
    V7_LINEUP[f"Strong level bounce {TF[tf]}"] = (strong_level, {}, tf)
LINEUP.update(V7_LINEUP)
# ── Strategies from the 18 Dec 2026 research round (public gold write-ups, each tested here on three years) ──
def _closes_day(T):
    """UTC day number and hour a bar closed in (bar time is the start of its last 5-minute candle)."""
    t = np.asarray(T, dtype=np.int64) + 300
    return t // 86400, (t // 3600) % 24

def time_range_break(c, start=3, end=6, until=17, stop="mid"):
    """Time-range breakout: the high/low between `start` and `end` UTC freezes; the first 15m close beyond it before
    `until` UTC is the entry (one buy and one sell a day at most). Stop at the middle of the range ("mid") or the far
    side ("far"). Public write-ups of this idea hold up in out-of-sample gold tests."""
    d = frame(c); H, L, C, T = d.high.values, d.low.values, d.close.values, d.time.values
    day, hr = _closes_day(T); out = []
    for dd in np.unique(day):
        idx = np.where(day == dd)[0]
        rng = [i for i in idx if start <= hr[i] < end]; trade = [i for i in idx if end <= hr[i] < until]
        if len(rng) < max(2, (end - start) * 2) or not trade: continue
        hi, lo = max(H[i] for i in rng), min(L[i] for i in rng); done = set()
        for i in trade:
            side = "BUY" if C[i] > hi else "SELL" if C[i] < lo else None
            if side and side not in done:
                done.add(side)
                sl = (hi + lo) / 2 if stop == "mid" else (lo if side == "BUY" else hi)
                x = make(T[i], side, C[i], sl)
                if x: out.append(x)
    return sorted(out, key=lambda x: x["time"])

def prev_day_break(c, buf=0.3, until=20):
    """Yesterday's high/low break: the first 15m close beyond the previous UTC day's high (low) is taken in that
    direction, stop just inside the level (below the break candle's low) with a 0.3 ATR buffer."""
    d = frame(c); a = atr(d).values; O, H, L, C, T = d.open.values, d.high.values, d.low.values, d.close.values, d.time.values
    day, hr = _closes_day(T); out = []; days = np.unique(day); prev = {}
    for k, dd in enumerate(days[1:], 1):
        pi = np.where(day == days[k - 1])[0]
        if len(pi) < 40: continue
        prev[dd] = (max(H[i] for i in pi), min(L[i] for i in pi))
    for dd, (ph, pl) in prev.items():
        done = set()
        for i in np.where(day == dd)[0]:
            if hr[i] >= until or np.isnan(a[i]): continue
            if C[i] > ph and "BUY" not in done:
                done.add("BUY"); x = make(T[i], "BUY", C[i], min(L[i], ph) - buf * a[i])
                if x: out.append(x)
            elif C[i] < pl and "SELL" not in done:
                done.add("SELL"); x = make(T[i], "SELL", C[i], max(H[i], pl) + buf * a[i])
                if x: out.append(x)
    return sorted(out, key=lambda x: x["time"])

def fvg_retest(c, disp=1.0, wait=12, trend=50):
    """Fair value gap retest: three candles leave a gap (candle 1's high below candle 3's low for a buy) with a
    displacement middle candle of at least `disp` ATR and price on the right side of its `trend` EMA. Price must come
    back into the gap within `wait` bars and close back out of it (bullish for a buy); stop beyond the gap's far edge
    with a 0.2 ATR buffer. Each gap is used once and dies when a close goes through it."""
    d = frame(c); a = atr(d).values; e = d.close.ewm(span=trend, adjust=False).mean().values
    O, H, L, C, T = d.open.values, d.high.values, d.low.values, d.close.values, d.time.values
    out = []; gaps = []                                              # [top, bot, up, born, dead]
    for i in range(trend, len(d)):
        if np.isnan(a[i]): continue
        if i >= 2:
            body = abs(C[i - 1] - O[i - 1])
            if L[i] > H[i - 2] and C[i - 1] > O[i - 1] and body >= disp * a[i] and C[i] > e[i]: gaps.append([L[i], H[i - 2], True, i])
            elif H[i] < L[i - 2] and C[i - 1] < O[i - 1] and body >= disp * a[i] and C[i] < e[i]: gaps.append([L[i - 2], H[i], False, i])
        keep = []
        for g in gaps:
            top, bot, up, born = g
            if i == born or i - born > wait: 
                if i - born <= wait: keep.append(g)
                continue
            if (C[i] < bot) if up else (C[i] > top): continue         # closed through: dead
            entered = (L[i] <= top) if up else (H[i] >= bot)
            if entered:
                if up and C[i] > top and C[i] > O[i]:
                    x = make(T[i], "BUY", C[i], protective_zone_stop("BUY",L[i],bot,a[i]))
                    if x: out.append(x)
                    continue
                if (not up) and C[i] < bot and C[i] < O[i]:
                    x = make(T[i], "SELL", C[i], protective_zone_stop("SELL",H[i],top,a[i]))
                    if x: out.append(x)
                    continue
            keep.append(g)
        gaps = keep[-6:]
    return spaced(out, gap=4 * 900)

def asia_sweep_bos(c, hours=(7, 10), look=6):
    """Judas-swing model: the 00:00-07:00 UTC range is swept at the London open (price pokes beyond its high or low),
    then a 5m candle closes through the lowest low (highest high) of the last `look` bars: the structure break the other
    way. Stop beyond the sweep extreme with a 0.2 ATR buffer. One trade a day per side."""
    d = frame(c); a = atr(d).values; H, L, C, T = d.high.values, d.low.values, d.close.values, d.time.values
    day, hr = _closes_day(T); out = []
    for dd in np.unique(day):
        idx = np.where(day == dd)[0]; asia = [i for i in idx if hr[i] < 7]
        if len(asia) < 40: continue
        hi, lo = max(H[i] for i in asia), min(L[i] for i in asia); swept_hi = swept_lo = None; done = set()
        for i in idx:
            if not (hours[0] <= hr[i] < hours[1]) or i < look or np.isnan(a[i]): continue
            if H[i] > hi: swept_hi = max(swept_hi or 0, H[i])
            if L[i] < lo: swept_lo = min(swept_lo or 1e12, L[i])
            if swept_hi and "SELL" not in done and C[i] < L[i - look:i].min() and C[i] < hi:
                done.add("SELL"); x = make(T[i], "SELL", C[i], swept_hi + 0.2 * a[i])
                if x: out.append(x)
            if swept_lo and "BUY" not in done and C[i] > H[i - look:i].max() and C[i] > lo:
                done.add("BUY"); x = make(T[i], "BUY", C[i], swept_lo - 0.2 * a[i])
                if x: out.append(x)
    return sorted(out, key=lambda x: x["time"])

def camarilla_bounce(c, level=3):
    """Camarilla pivots from the previous UTC day (R/S levels at close +- 1.1 x range / 12, /6, /4, /2 for 1-4):
    a 15m bar pokes beyond the level (R3/S3 by default) and closes back inside it: a reversal off the level.
    Stop beyond the bar's extreme with a 0.3 ATR buffer."""
    d = frame(c); a = atr(d).values; O, H, L, C, T = d.open.values, d.high.values, d.low.values, d.close.values, d.time.values
    day, hr = _closes_day(T); out = []; days = np.unique(day); frac = {1: 12, 2: 6, 3: 4, 4: 2}[level]
    for k in range(1, len(days)):
        pi = np.where(day == days[k - 1])[0]
        if len(pi) < 40: continue
        ph, pl, pc = max(H[i] for i in pi), min(L[i] for i in pi), C[pi[-1]]
        r3, s3 = pc + 1.1 * (ph - pl) / frac, pc - 1.1 * (ph - pl) / frac
        for i in np.where(day == days[k])[0]:
            if np.isnan(a[i]): continue
            if L[i] < s3 and C[i] > s3 and C[i] > O[i]:
                x = make(T[i], "BUY", C[i], L[i] - 0.3 * a[i])
                if x: out.append(x)
            elif H[i] > r3 and C[i] < r3 and C[i] < O[i]:
                x = make(T[i], "SELL", C[i], H[i] + 0.3 * a[i])
                if x: out.append(x)
    return spaced(sorted(out, key=lambda x: x["time"]), gap=4 * 900)

RESEARCH_LINEUP = {}
for _a, _b in ((1, 4), (3, 6), (0, 3), (5, 8)):
    RESEARCH_LINEUP[f"Time-range break 15m ({_a:02d}-{_b:02d} UTC, mid stop)"] = (time_range_break, {"start": _a, "end": _b}, 15)
RESEARCH_LINEUP["Time-range break 15m (03-06 UTC, far stop)"] = (time_range_break, {"start": 3, "end": 6, "stop": "far"}, 15)
RESEARCH_LINEUP["Prev-day break 15m"] = (prev_day_break, {}, 15)
RESEARCH_LINEUP["FVG retest 15m"] = (fvg_retest, {}, 15)
RESEARCH_LINEUP["FVG retest 5m"] = (fvg_retest, {}, 5)
RESEARCH_LINEUP["FVG retest 1h"] = (fvg_retest, {}, 60)
RESEARCH_LINEUP["Asia sweep + structure break 5m"] = (asia_sweep_bos, {}, 5)
RESEARCH_LINEUP["Camarilla R3/S3 bounce 15m"] = (camarilla_bounce, {}, 15)
RESEARCH_LINEUP["Camarilla R4/S4 bounce 15m"] = (camarilla_bounce, {"level": 4}, 15)
LINEUP.update(RESEARCH_LINEUP)

# The focus sweep trades 07:00-17:00 UTC. The same rule over 17:00-21:00 UTC (late New York) is tested on its own, so it
# adds signals without repeating the focus ones.
LINEUP["Liquidity sweep 15m (wick 0.6, 17-21 UTC)"] = (sweep_wick, {"hours": (17, 21)}, 15)
# ── Hazway x Dappa Command Core (19 Dec 2026): Dappa XAU Prime v14 setups A and D (see dappa.py) ──
# In the line-up so the BACKTESTER and VAULT test them like everything else. Paper scanning stays limited to
# paper_lineup.FOCUS, so nothing here posts a signal until the owner adds it after the backtest gate.
import dappa as _dappa
DAPPA_LINEUP = {
    "Dappzway Prime 5m (all six setups, Dappa exits)": (_dappa.dappa_prime, {"tf": 5, "setups": "ABCDEF", "exits": "own"}, 5),
    "Dappzway Prime 15m (all six setups, Dappa exits)": (_dappa.dappa_prime, {"tf": 15, "setups": "ABCDEF", "exits": "own"}, 15),
    "Dappzway Prime 1h (all six setups, Dappa exits)": (_dappa.dappa_prime, {"tf": 60, "setups": "ABCDEF", "exits": "own"}, 60),
}
for _k, _nm in _dappa.SETUP_NAMES.items():
    DAPPA_LINEUP[f"Dappzway Prime 15m setup {_k} ({_nm}, Dappa exits)"] = (_dappa.dappa_prime, {"tf": 15, "setups": _k, "exits": "own"}, 15)
LINEUP.update(DAPPA_LINEUP)

class _All(dict):
    """Every strategy the tests can use, always current (the Optimizer adds ⚡ strategies to LINEUP while running)."""
    def __getitem__(self, k): return LINEUP[k] if k in LINEUP else ZONE_LINEUP[k]
    def __contains__(self, k): return k in LINEUP or k in ZONE_LINEUP
    def get(self, k, d=None): return self[k] if k in self else d
ALL = _All()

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
                # Same-bar ambiguity is conservatively a loss, but its fill
                # cannot be published or attributed to the previous candle.
                n = make(x["time"], s["side"], lvl, sl)
                if n:
                    if stopped: n["stopped_on_fill"] = True
                    out.append(n)
                break
            if (x["low"] <= sl) if buy else (x["high"] >= sl): break   # stopped before filling: no trade
    return out

def tf_of(name):
    if name in ZONE_LINEUP: return ZONE_LINEUP[name][2]
    return LINEUP[name][2]

def signals(name, c, entry="market", c1=None, diagnostic=None):
    """c = 5-min candles; c1 = 1-min candles (needed only for 1m strategies)."""
    f, kw, tf = ALL[name]
    base = c1 if tf == 1 else c
    if not base: return []
    cap = STOP_OVERRIDE.get(name, STOP_CAP[tf])
    args=kw
    if diagnostic is not None and name=="S/D zone rejection 5m (1h zones)" and f is sd_zone and tf==5 and kw=={"ztf":60,"mode":"rejection","tf":5} and entry=="market":
        args={**kw,"diagnostic":diagnostic}
    sig = [x for x in f(base if tf == 1 else resample(base, tf), **args) if x and x["risk_pips"] <= cap]
    if diagnostic is not None and "zone_events" in diagnostic:
        diagnostic["risk_cap_times"]=[x["time"] for x in sig]
    if ENTRIES.get(entry):
        sig = [x for x in fib_entry(sig, base, 5 if tf == 1 else tf, ENTRIES[entry]) if x["risk_pips"] <= cap]
    import paper_lineup as PL
    if name in PL.FOCUS:
        sig = [{**x, "tp2": round(x["entry"] + (1 if x["side"] == "BUY" else -1) * PL.TP2_R * abs(x["entry"] - x["sl"]), 2)} for x in sig]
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
    "VWAP pullback": "Price has been holding one side of the day's average price, dipped back to it and closed away again.",
    "RSI divergence": "Price made a new swing low/high but RSI didn't: the move is running out of steam, trading the turn.",
    "Asia breakout": "Break of the Asian session range at the London open.",
    "London ORB": "Frozen opening range from 08:00 UK (15 or 60 minutes); confirmed breakout or retest within London, 2R/3R targets.",
    "London breakout": "First confirmed 5m close beyond the complete 00:00–07:00 UK Asian range, from 07:00–10:00 UK.",
    "NY opening range": "Direction set by the first New York candle (08:20 ET) and traded with it.",
    "S/D zone touch": "First return to a fresh supply/demand zone (where price left in a hurry): limit entry at the zone edge, stop beyond it.",
    "S/D zone rejection": "Price came back into a fresh supply/demand zone and was rejected out of it: trading the reaction.",
    "Liquidity sweep": "Price ran a recent swing high/low (where stops sit) and snapped back inside: the trapped side fuels the reversal.",
    "Sweep into S/D zone": "A liquidity sweep that happened inside a higher-timeframe supply/demand zone: two reasons for the same reversal.",
    "SDP V4 retest": "Strong break of structure, then a pull-back into the Fibonacci level that sits in a supply/demand zone, and a close back out with the 1H trend.",
    "Time-range break": "A fixed morning range (UTC hours in the name) freezes; the first 15m close beyond it is the entry, stop at the middle of the range.",
    "Prev-day break": "First 15m close beyond yesterday's high or low, taken in that direction, stop just inside the level.",
    "FVG retest": "A displacement candle leaves a fair value gap with the trend; price returns into the gap and closes back out of it.",
    "Asia sweep": "London sweeps the Asian range high or low, then breaks structure the other way: trapped traders fuel the reversal.",
    "Camarilla": "Price pokes beyond a Camarilla level from yesterday's range and closes back inside: a bounce off the level.",
    "Dappzway Prime": "Dappa's 12h break + retest: close beyond the 12h high/low, a retest that holds, a confirmation candle, 9-10 of 10 checks incl. the daily trend (1H also takes Donchian breakouts).",
    "Reaction zone": "Last opposite candle before a strong breakout on the higher timeframe; price came back into it and was rejected straight out.",
    "Strong level bounce": "A level price has turned at twice or with a big move; price poked it and closed back: the level held again.",
    "Key zone bounce": "Several key levels stack in one zone (yesterday's/last week's high or low, round numbers) and price rejected it.",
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
