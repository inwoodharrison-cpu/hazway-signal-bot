"""
OPTIMIZER (vectorbt): scouts thousands of parameter combinations in one vectorised run, then hands the best
few to the Backtester, which re-tests them with the exact rules (real stops, TP1/TP2, Fib entries, costs,
first-40-days / last-20-days check, Monte Carlo). vectorbt finds candidates; the Backtester is the judge.

Scoring here is deliberately simple and robust: each combo is scored on the FIRST 40 days only and kept
only if it is also positive on the LAST 20 days, so the sweep can't hand over a lucky curve-fit.
"""
import itertools, time
import numpy as np, pandas as pd

def _frame(c, tf):
    d = pd.DataFrame(c); d.index = pd.to_datetime(d.time, unit="s", utc=True)
    d = d[["open", "high", "low", "close"]]
    if tf != 5:
        d = d.resample(f"{tf}min", label="left", closed="left").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    return d

def _pf(close, le, se, sl, tp):
    import vectorbt as vbt
    return vbt.Portfolio.from_signals(close, entries=le, short_entries=se, sl_stop=sl, tp_stop=tp,
                                      fees=0.00007, freq="5min", init_cash=10000)

def _score(close, le, se, sl, tp, cut):
    """Total return on the tune slice and on the check slice, per column."""
    a = _pf(close[close.index < cut], le[le.index < cut], se[se.index < cut], sl, tp)
    b = _pf(close[close.index >= cut], le[le.index >= cut], se[se.index >= cut], sl, tp)
    return a.total_return(), b.total_return(), a.trades.count()

LAST = []   # every combo from the latest sweep: [family, tf, tune %, check %, trades, params, stop/target ATR]

def run(c, max_new=6):
    """Returns [(family, params, tf, tune_ret, check_ret, trades)] best candidates, plus how many combos were tried."""
    t0 = time.time(); found = []; tried = 0; LAST.clear()
    for tf in (5, 15, 60):
        d = _frame(c, tf)
        if len(d) < 300: continue
        close = d.close; cut = d.index[int(len(d) * 2 / 3)]
        atr_pct = float(((d.high - d.low).rolling(14).mean() / close).median())
        sl, tp = 1.5 * atr_pct, 3.0 * atr_pct                      # stops scale with the timeframe's volatility
        cols = {}
        # EMA pullback-style cross in trend
        for f, s_ in itertools.product((5, 8, 10, 13, 17, 21, 26, 34), (30, 40, 50, 55, 70, 89, 120, 144, 200)):
            if f >= s_: continue
            ef, es = close.ewm(span=f).mean(), close.ewm(span=s_).mean()
            cols[("ema", (f, s_))] = ((ef > es) & (close > ef) & (close.shift() <= ef.shift()), (ef < es) & (close < ef) & (close.shift() >= ef.shift()))
        # Donchian breakout with 200 EMA
        e200 = close.ewm(span=200).mean()
        for n in range(10, 125, 5):
            hi, lo = d.high.rolling(n).max().shift(), d.low.rolling(n).min().shift()
            cols[("donchian", (n,))] = ((close > hi) & (close > e200), (close < lo) & (close < e200))
        # RSI(2) reversion
        ch = close.diff(); g = ch.clip(lower=0).ewm(alpha=.5).mean(); l = (-ch.clip(upper=0)).ewm(alpha=.5).mean(); r = 100 - 100 / (1 + g / l.replace(0, np.nan))
        for lo_, hi_ in ((2, 98), (3, 97), (5, 95), (8, 92), (10, 90), (12, 88), (15, 85), (20, 80), (25, 75)):
            cols[("rsi2", (lo_, hi_))] = ((r < lo_) & (close > e200), (r > hi_) & (close < e200))
        # MACD trend
        for f, s_ in ((5, 13), (8, 21), (8, 26), (12, 26), (5, 35), (19, 39), (10, 30), (16, 40)):
            m = close.ewm(span=f).mean() - close.ewm(span=s_).mean(); sg = m.ewm(span=9).mean()
            cols[("macd", (f, s_))] = ((m > sg) & (m.shift() <= sg.shift()) & (m < 0) & (close > e200), (m < sg) & (m.shift() >= sg.shift()) & (m > 0) & (close < e200))
        # Bollinger squeeze breakout
        for n in (10, 14, 20, 26, 30, 40):
            mid = close.rolling(n).mean(); sd = close.rolling(n).std(); w = 4 * sd / mid
            sq = w.shift() <= w.rolling(100).min().shift() * 1.1
            cols[("bb", (n,))] = (sq & (close > mid + 2 * sd), sq & (close < mid - 2 * sd))
        keys = list(cols)
        le = pd.concat([cols[k][0].fillna(False) for k in keys], axis=1, keys=range(len(keys)))
        se = pd.concat([cols[k][1].fillna(False) for k in keys], axis=1, keys=range(len(keys)))
        for slm, tpm in ((1, 2), (1, 3), (1.5, 3), (2, 4), (1, 1.5), (1.5, 4.5)):   # stop / target grid on top
            tune, check, n = _score(close, le, se, slm * atr_pct, tpm * atr_pct, cut)
            tried += len(keys)
            for i, k in enumerate(keys):
                LAST.append([k[0], tf, round(float(tune.iloc[i]) * 100, 2), round(float(check.iloc[i]) * 100, 2), int(n.iloc[i]), "/".join(map(str, k[1])), f"{slm}/{tpm}"])
                if n.iloc[i] >= 10 and tune.iloc[i] > 0 and check.iloc[i] > 0:
                    found.append((k[0], k[1], tf, float(tune.iloc[i]), float(check.iloc[i]), int(n.iloc[i])))
    # one entry per (family, params, tf): keep its best stop/target result; rank by the weaker of the two slices
    best = {}
    for f in found:
        k = (f[0], f[1], f[2])
        if k not in best or min(f[3], f[4]) > min(best[k][3], best[k][4]): best[k] = f
    out = sorted(best.values(), key=lambda x: min(x[3], x[4]), reverse=True)
    return out[:max_new], tried, round(time.time() - t0, 1)
