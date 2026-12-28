"""Offline XAUUSD screen only. No live imports, orders, parameter promotion or holdout.

Use python -m scanner.gold_training INPUT.csv with owner-side OANDA completed M5
bars (Unix start seconds, bid/ask OHLC, tick count). news_clear must be 0 or 1
from a verified calendar at bar open including the 30m before/15m after embargo.
slippage = adverse per-side USD/oz. fees = total round-trip commission and
currency conversion cost USD/oz. Trades are flat by 16:00 London, no rollover.
Report all hypotheses, including empty ones. Never store input in Git.
"""
import csv
import datetime as dt
import json
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

UK = ZoneInfo("Europe/London")
START, END = 1609459200, 1704067200
FIELDS = [side + k for side in ("bid_", "ask_") for k in "ohlc"]


def validate(d):
    if d.empty or not d.source.eq("OANDA").all() or not d.symbol.eq("XAU_USD").all():
        raise ValueError("OANDA XAU_USD required")
    if not d.time.between(START, END-300).all():
        raise ValueError("training only: 2021-23 UTC")
    if not d.time.mod(300).eq(0).all() or not d.time.diff().dropna().gt(0).all():
        raise ValueError("unordered or misaligned M5")
    if not d.complete.eq(1).all() or not d.news_clear.isin([0, 1]).all():
        raise ValueError("unverified news or incomplete bar")
    metrics = FIELDS + ["ticks", "slippage", "fees"]
    if not np.isfinite(d[metrics]).all().all() or (d[metrics] < 0).any().any():
        raise ValueError("invalid price, tick count or cost")
    if (d.ticks <= 0).any() or (d.ticks % 1 != 0).any() or (d.slippage <= 0).any():
        raise ValueError("require tick volume and adverse slippage")
    for side in ("bid_", "ask_"):
        o, h, l, c = (d[side+k] for k in "ohlc")
        if not ((l > 0) & (l <= o) & (l <= c) & (h >= o) & (h >= c)).all():
            raise ValueError("invalid OHLC")
    if any((d["bid_"+k] > d["ask_"+k]).any() for k in "ohlc"):
        raise ValueError("crossed market")


def setups(d):
    """Signals at bar close. Confirmation is a directional close beyond the prior bar."""
    validate(d)
    clock = pd.to_datetime(d.time, unit="s", utc=True).dt.tz_convert(UK)
    date = clock.dt.date
    minute = clock.dt.hour*60 + clock.dt.minute
    o, h, l, c = ((d["bid_"+k]+d["ask_"+k])/2 for k in "ohlc")
    prev = c.shift()
    tr = pd.concat([h-l, (h-prev).abs(), (l-prev).abs()], axis=1).max(axis=1)
    atr = tr.rolling(14).mean()
    weight = d.ticks.groupby(date).cumsum()
    vwap = (((h+l+c)/3)*d.ticks).groupby(date).cumsum()/weight
    delta = c.diff()
    rsi = 100*delta.clip(lower=0).rolling(14).sum()/delta.abs().rolling(14).sum().replace(0,np.nan)
    ema = c.ewm(span=50, adjust=False).mean()
    ready = (d.time.diff(50)==50*300) & (date==date.shift(50)) & ((c-o).abs()<=1.25*atr)
    signals = {}
    for sign in (1,-1):
        close, high, low = (c,h,l) if sign==1 else (-c,-l,-h)
        line = sign*vwap
        ceiling = high.shift(2).rolling(12).max()
        floor = low.shift(1).rolling(12).min()
        confirm = ready & (close>high.shift()) & (close>sign*o)
        sweep = (low<floor) & (close>floor)
        # A reversal confirmation may arrive one bar after the sweep.
        gap = low.shift(1)>high.shift(3)
        breakout = (close.shift()>ceiling) & (low<=ceiling) & (close>ceiling)
        opening = high.where(minute.between(480,490)).groupby(date).cummax().groupby(date).ffill()
        variants = {
            "sweep": sweep | sweep.shift(1,fill_value=False),
            "break_retest": breakout,
            "trend_retest": breakout & (close>sign*ema) & (sign*ema.diff(6)>0),
            "london_orb": (minute>=500) & (close.shift()>opening) & (low<=opening) & (close>opening),
            "gap_rejection": gap & (low<=low.shift()) & (low>high.shift(3)) & (close>low.shift()),
            "vwap_reclaim": (low<=line) & (close>line) & (line>line.shift(3)),
            "vwap_divergence": (low<low.shift(6)) & ((low-line)>(low-line).shift(6)) & (low<line),
            "rsi_divergence": (low<low.shift(6)) & (sign*rsi.diff(6)>5),
            "base_retest": ((high-low).shift(2)<.6*atr.shift(2)) &
                           (close.shift()>high.shift(2)+atr.shift()) &
                           (low<=high.shift(2)) & (low>low.shift(2)),
        }
        # XAUUSD and a time-aligned OANDA USDJPY close as an inverse-market hypothesis.
        if "usd_jpy_close" in d:
            other = d.usd_jpy_close
            if not np.isfinite(other).all() or (other<=0).any():
                raise ValueError("invalid USDJPY reference")
            variants["inverse_break"] = breakout & (sign*other.diff(6)<0)
        for name, mask in variants.items():
            signals[name] = signals.get(name,0) + sign*(mask & confirm).astype(int)
    # Stop anchor and signal become usable only at the following open.
    return pd.DataFrame(signals).shift(1,fill_value=0), l.rolling(4).min().shift(), h.rolling(4).max().shift(), atr.shift(), minute


def exit_fill(row, side, stop, target):
    """Use the executable quote, adverse gap fills and stop first on ambiguous bars."""
    o,h,l = (row.bid_o,row.bid_h,row.bid_l) if side==1 else (row.ask_o,row.ask_h,row.ask_l)
    if (l<=stop if side==1 else h>=stop):
        return (min(o,stop) if side==1 else max(o,stop))-side*row.slippage
    if (h>=target if side==1 else l<=target):
        return target-side*row.slippage
    return None


def simulate(rows, entries, lo, hi, atr, minutes, multiple, session, lock=False):
    trades, until, daily, weekly = [], -1, {}, {}
    for i in np.flatnonzero(entries):
        r = rows[i]
        if i<=until or not r.news_clear or not session[0]<=minutes[i]<session[1]:
            continue
        if i==0 or r.time-rows[i-1].time!=300:
            continue
        when = dt.datetime.fromtimestamp(r.time, UK)
        day, week = when.date(), when.isocalendar()[:2]
        if when.weekday()>=5 or daily.get(day,0)<=-2 or weekly.get(week,0)<=-5:
            continue
        side = int(entries[i])
        spread = r.ask_o-r.bid_o
        if not 0<spread<=.12*atr[i]:
            continue
        entry = (r.ask_o if side==1 else r.bid_o)+side*r.slippage
        stop = (lo[i] if side==1 else hi[i])-side*max(spread,.15*atr[i])
        width = side*(entry-stop)
        if not np.isfinite(width) or width<=spread+r.slippage or width>2*atr[i]:
            continue
        risk = width+r.slippage+r.fees
        target = entry+side*multiple*width
        for j in range(i,i+min(12,(960-minutes[i])//5)):
            if j>=len(rows) or rows[j].time!=r.time+(j-i)*300:
                raise ValueError("missing execution bars, cannot score")
            mark = rows[j]
            fill = exit_fill(mark,side,stop,target)
            if fill is not None:
                break
            # A close at +1 width can adjust the stop only for subsequent bars.
            if lock and side*((mark.bid_c if side==1 else mark.ask_c)-entry)>=width:
                stop = entry
        else:
            fill = (mark.bid_c if side==1 else mark.ask_c)-side*mark.slippage
        result = (side*(fill-entry)-r.fees)/risk
        trades.append((when.year,result))
        daily[day] = daily.get(day,0)+result
        weekly[week] = weekly.get(week,0)+result
        until = j
    return trades


def summary(trades):
    values = np.array([r for _,r in trades],dtype=float)
    curve = np.r_[0,values.cumsum()]
    return dict(trades=len(values), win_pct=float(100*(values>0).mean()) if len(values) else None,
                total_R=float(curve[-1]), closed_drawdown_R=float((np.maximum.accumulate(curve)-curve).max()))


def screen(d):
    signals,lo,hi,atr,minutes = setups(d.reset_index(drop=True))
    rows = list(d.itertuples(index=False))
    results = []
    for name in signals:
        for session in [(480,720),(720,945)]:
            for multiple, lock in ((1.5,False),(2.5,False),(2.5,True)):
                label = dict(method=name, london_minutes=session, target_widths=multiple,lock_at_one=lock)
                try:
                    trades = simulate(rows,signals[name].to_numpy(),lo,hi,atr,minutes,multiple,session,lock)
                except ValueError as error:
                    results.append(dict(**label,error=str(error)))
                    continue
                years = {y:summary([t for t in trades if t[0]==y]) for y in range(2021,2024)}
                results.append(dict(**label,**summary(trades),years=years))
    return results


if __name__ == "__main__":
    with open(sys.argv[1],newline="") as f:
        for row in csv.DictReader(f):
            if not START <= int(row["time"]) < END:
                sys.exit("Refusing file outside training dates")
    data = pd.read_csv(sys.argv[1])
    months = pd.to_datetime(data.time, unit="s", utc=True).dt.strftime("%Y-%m")
    if months.nunique()!=36:
        sys.exit("Training coverage incomplete: require all 36 months")
    print(json.dumps(dict(scope="training only, closed-trade R", bars=len(data),
                          missing_methods=[] if "usd_jpy_close" in data else ["inverse_break"],
                          results=screen(data)),allow_nan=False,indent=2))
