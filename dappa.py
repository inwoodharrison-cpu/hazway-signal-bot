"""Dappa XAU Prime v14 (Pine v6, MPL 2.0, by Dappa) ported to the bot's strategy shape.

Credit: the rules below are Dappa's "Dappa XAU Prime v14" indicator, re-implemented here as Hazway x Dappa
Command Core. Original: https://mozilla.org/MPL/2.0/ licence; this file stays MPL 2.0 and keeps that credit.

What is ported (the indicator's engine, setups A and D):
  A  12h break + retest: a close beyond the previous 12h high / low, a retest of that level that holds, and a
     confirmation candle (engulfing, strong close or rejection wick).
  D  Donchian breakout: the first strong close beyond the 20-candle channel (1H and above in the auto preset).
Each signal is scored out of 10: the two must-haves plus eight context checks (daily trend, side of the 12h VWAP,
12h VWAP slope, side of the 12h open, last BOS in the window, EMA 50/200, SuperTrend, 12h range not stretched).
Grade A = 9-10. Filters as in the indicator's auto preset: daily trend hard filter (neutral allows both sides),
ADX >= 20 gate (off on 1H and above), London only on 15m and above (all sessions on 5m), volatility band,
ATR spike block, first-Friday NFP window, max stop ($15 5m, $20 15m, $25 1H) and a 3-candle cooldown.

What differs from the indicator: exits. The bot shares one exit rule (TP1 2R, TP2 3R), so the signal carries
that; the indicator's own level-based targets and 30/20/50 split are not used. Volume is the candles' own
volume when present (cross_markets.enrich), else 1.0, exactly as the indicator does when volume is missing.
Everything is causal: a signal never changes when later bars are added.
"""
import numpy as np, pandas as pd
import strategies as SG

SW = 3                      # swing strength for BOS
DC = 20                     # Donchian length
RETEST_LOOK, RETEST_TOL = 12, 0.3
STRETCH = 1.2
MIN_SCORE = 9               # grade A
ADX_MIN = 20.0
SL_BUF, SL_MIN = 0.3, 0.5   # x ATR
COOLDOWN = 3
VOL_MIN, VOL_MAX, SPIKE = 0.6, 2.5, 2.0


def _rma(x, n):
    return pd.Series(x).ewm(alpha=1.0 / n, adjust=False).mean().values


def _atr_rma(H, L, C, n):
    pc = np.r_[C[0], C[:-1]]
    tr = np.maximum(H - L, np.maximum(np.abs(H - pc), np.abs(L - pc)))
    return _rma(tr, n)


def _supertrend(H, L, C, factor=3.0, n=10):
    """Pine ta.supertrend: returns direction array, -1 = up (bullish), +1 = down."""
    a = _atr_rma(H, L, C, n); hl2 = (H + L) / 2
    up, lo = hl2 + factor * a, hl2 - factor * a
    d = np.ones(len(C), dtype=int); pu, pl = up[0], lo[0]; st_prev = up[0]
    for i in range(1, len(C)):
        lo_i = lo[i] if (lo[i] > pl or C[i - 1] < pl) else pl
        up_i = up[i] if (up[i] < pu or C[i - 1] > pu) else pu
        d[i] = (-1 if C[i] > up_i else 1) if st_prev == pu else (1 if C[i] < lo_i else -1)
        st_prev = lo_i if d[i] == -1 else up_i
        pu, pl = up_i, lo_i
    return d


def _dmi(H, L, C, n=14):
    up = np.r_[0.0, H[1:] - H[:-1]]; dn = np.r_[0.0, L[:-1] - L[1:]]
    plus = np.where((up > dn) & (up > 0), up, 0.0); minus = np.where((dn > up) & (dn > 0), dn, 0.0)
    pc = np.r_[C[0], C[:-1]]
    tr = _rma(np.maximum(H - L, np.maximum(np.abs(H - pc), np.abs(L - pc))), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        dip = 100 * _rma(plus, n) / tr; dim = 100 * _rma(minus, n) / tr
        dx = np.abs(dip - dim) / (dip + dim) * 100
    return np.nan_to_num(dip), np.nan_to_num(dim), _rma(np.nan_to_num(dx), n)


def _bias_score(O, H, L, C):
    """Timeframe bias: six votes (price vs EMA 200, EMA 50 vs 200, SuperTrend, RSI, MACD, ADX/DMI), -6..+6."""
    s = pd.Series(C)
    e50, e200 = s.ewm(span=50, adjust=False).mean().values, s.ewm(span=200, adjust=False).mean().values
    stdir = _supertrend(H, L, C)
    dl = s.diff().fillna(0.0).to_numpy(copy=True)
    rsi = 100 - 100 / (1 + _rma(np.maximum(dl, 0), 14) / np.maximum(_rma(np.maximum(-dl, 0), 14), 1e-12))
    macd = s.ewm(span=12, adjust=False).mean() - s.ewm(span=26, adjust=False).mean()
    sig = macd.ewm(span=9, adjust=False).mean()
    dp, dm, adx = _dmi(H, L, C)
    v = ((C > e200) * 2 - 1) + ((e50 > e200) * 2 - 1) + (np.where(stdir < 0, 1, -1)) \
        + np.where(rsi > 50, 1, np.where(rsi < 50, -1, 0)) + np.where(macd.values > sig.values, 1, -1) \
        + np.where(adx > 20, np.where(dp > dm, 1, -1), 0)
    return v


def _day_dir(T, tf, O, H, L, C):
    """Daily trend per bar from the last CLOSED UTC day: +1 up, -1 down, 0 neutral (needs 3 of 6 votes)."""
    opens = np.asarray(T, dtype=np.int64) + 300 - tf * 60
    day = opens // 86400
    df = pd.DataFrame({"day": day, "o": O, "h": H, "l": L, "c": C})
    g = df.groupby("day", sort=True).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"))
    sc = _bias_score(g.o.values, g.h.values, g.l.values, g.c.values)
    dd = np.where(sc >= 3, 1, np.where(sc <= -3, -1, 0))
    days = g.index.values
    pos = np.searchsorted(days, day, side="left") - 1      # last day strictly before this bar's day
    return np.where(pos >= 0, dd[np.clip(pos, 0, len(dd) - 1)], 0)


def _confirm(O, H, L, C, i, strong=0.7, wick=1.5):
    rng = H[i] - L[i]
    if rng <= 0: return False, False, False, False
    body = abs(C[i] - O[i])
    engB = C[i] > O[i] and C[i - 1] < O[i - 1] and C[i] >= O[i - 1] and O[i] <= C[i - 1]
    engS = C[i] < O[i] and C[i - 1] > O[i - 1] and C[i] <= O[i - 1] and O[i] >= C[i - 1]
    strB = C[i] > O[i] and (C[i] - L[i]) / rng >= strong
    strS = C[i] < O[i] and (H[i] - C[i]) / rng >= strong
    lw = min(O[i], C[i]) - L[i]; uw = H[i] - max(O[i], C[i])
    wkB = lw >= wick * body and lw >= 0.5 * rng
    wkS = uw >= wick * body and uw >= 0.5 * rng
    halfB = C[i] > O[i] and (C[i] - L[i]) / rng >= 0.5
    halfS = C[i] < O[i] and (H[i] - C[i]) / rng >= 0.5
    return (engB or strB or wkB), (engS or strS or wkS), halfB, halfS


def _max_stop(tf):
    s = tf * 60
    return 15.0 if s <= 300 else 20.0 if s <= 1800 else 25.0 if s <= 3600 else 40.0 if s <= 14400 else 60.0


def dappa_prime(c, tf=15, use_a=True, use_d=False, london=None, adx_gate=None, min_score=MIN_SCORE):
    """c = tf-minute candles (bot shape). london / adx_gate = None follows the indicator's auto preset."""
    n = len(c)
    if n < 400: return []
    secs = tf * 60
    london = (secs > 300) if london is None else london
    adx_gate = (secs < 3600) if adx_gate is None else adx_gate
    d = SG.frame(c)
    O, H, L, C = (d[k].values.astype(float) for k in ("open", "high", "low", "close"))
    T = d["time"].values
    vol = d["vol"].values.astype(float) if "vol" in d.columns else np.ones(n)
    vol = np.where(np.isnan(vol) | (vol <= 0), 1.0, vol)
    atr = _atr_rma(H, L, C, 14); atr_avg = pd.Series(atr).rolling(100).mean().values
    s = pd.Series(C); e50 = s.ewm(span=50, adjust=False).mean().values; e200 = s.ewm(span=200, adjust=False).mean().values
    stdir = _supertrend(H, L, C); _, _, adx = _dmi(H, L, C)
    dday = _day_dir(T, secs // 60, O, H, L, C)
    W = max(4, min(1440, int(round(12 * 3600.0 / secs))))
    wHi = pd.Series(H).rolling(W).max().values; wLo = pd.Series(L).rolling(W).min().values
    sv = pd.Series(vol).rolling(W).sum().values; spv = pd.Series(vol * (H + L + C) / 3).rolling(W).sum().values
    vwap = spv / sv
    wrange = wHi - wLo; typ = pd.Series(wrange).rolling(min(W * 5, 4000), min_periods=1).mean().values
    opens = np.asarray(T, dtype=np.int64) + 300 - secs
    hour = (opens // 3600) % 24; mins = (opens // 60) % 60
    dow = ((opens // 86400) + 4) % 7                       # 0 = Sunday (1 Jan 1970 was a Thursday)
    dom = pd.to_datetime(opens, unit="s", utc=True).day.values
    lon = (hour >= 7) & (hour < 16); ny = (hour >= 13) & (hour < 22)
    sess_ok = lon if london else (lon | ny)
    hm = hour * 60 + mins
    nfp = (dow == 5) & (dom <= 7) & (hm >= 12 * 60 + 15) & (hm <= 14 * 60 + 45)
    dc_hi = pd.Series(H).rolling(DC).max().shift(1).values; dc_lo = pd.Series(L).rolling(DC).min().shift(1).values
    max_stop = _max_stop(tf)

    # structure: last swing break inside the 12h window
    lastSH = lastSL = np.nan; shBar = slBar = -1; shBroken = slBroken = True; structDir = 0; lastBrk = -1
    # setup A state
    upL = dnL = np.nan; upB = dnB = -10 ** 9; upU = dnU = True
    sig, last = [], -10 ** 9; usedA = {}
    for i in range(1, n):
        ph = H[i - SW] if i >= 2 * SW and H[i - SW] > H[i - 2 * SW:i - SW].max() and H[i - SW] >= H[i - SW + 1:i + 1].max() else np.nan
        pl = L[i - SW] if i >= 2 * SW and L[i - SW] < L[i - 2 * SW:i - SW].min() and L[i - SW] <= L[i - SW + 1:i + 1].min() else np.nan
        if not np.isnan(ph): lastSH, shBar, shBroken = ph, i - SW, False
        if not np.isnan(pl): lastSL, slBar, slBroken = pl, i - SW, False
        wStart = i - W + 1
        if not shBroken and not np.isnan(lastSH) and C[i] > lastSH:
            shBroken = True
            if shBar >= wStart: structDir, lastBrk = 1, i
        if not slBroken and not np.isnan(lastSL) and C[i] < lastSL:
            slBroken = True
            if slBar >= wStart: structDir, lastBrk = -1, i
        a = atr[i]
        if i < 201 or i < W + 1 or np.isnan(a) or np.isnan(atr_avg[i]) or np.isnan(vwap[i]): continue
        tol = RETEST_TOL * a
        # setup A: break of the previous candle's 12h range, retest that holds
        pHi, pLo = wHi[i - 1], wLo[i - 1]
        if C[i] > pHi and (upU or i - upB > RETEST_LOOK): upL, upB, upU = pHi, i, False
        if C[i] < pLo and (dnU or i - dnB > RETEST_LOOK): dnL, dnB, dnU = pLo, i, False
        if not upU and C[i] < upL - tol: upU = True
        if not dnU and C[i] > dnL + tol: dnU = True
        upLive = not upU and i - upB <= RETEST_LOOK; dnLive = not dnU and i - dnB <= RETEST_LOOK
        aB = use_a and upLive and i > upB and L[i] <= upL + tol and C[i] > upL
        aS = use_a and dnLive and i > dnB and H[i] >= dnL - tol and C[i] < dnL
        dB = use_d and not np.isnan(dc_hi[i]) and C[i] > dc_hi[i] and C[i - 1] <= dc_hi[i - 1]
        dS = use_d and not np.isnan(dc_lo[i]) and C[i] < dc_lo[i] and C[i - 1] >= dc_lo[i - 1]
        if not (aB or aS or dB or dS): continue
        # filters
        ratio = a / atr_avg[i] if atr_avg[i] > 0 else np.nan
        if not sess_ok[i] or nfp[i] or (not np.isnan(ratio) and (ratio < VOL_MIN or ratio > VOL_MAX or ratio > SPIKE)): continue
        if adx_gate and adx[i] < ADX_MIN: continue
        if i - last <= COOLDOWN: continue
        cfB, cfS, hfB, hfS = _confirm(O, H, L, C, i)
        # context checks
        slope = vwap[i] - vwap[i - 6] if i >= 6 else np.nan
        vwDir = 0 if np.isnan(slope) else 1 if slope > 0.15 * a else -1 if slope < -0.15 * a else 0
        ms = structDir if lastBrk >= wStart else 0
        ru = wrange[i] / typ[i] if typ[i] > 0 else np.nan
        okR = np.isnan(ru) or ru <= STRETCH
        wOpen = O[i - W + 1]
        ctxB = sum(map(int, (dday[i] == 1, C[i] > vwap[i], vwDir == 1, C[i] > wOpen, ms == 1, e50[i] > e200[i], stdir[i] < 0, okR)))
        ctxS = sum(map(int, (dday[i] == -1, C[i] < vwap[i], vwDir == -1, C[i] < wOpen, ms == -1, e50[i] < e200[i], stdir[i] > 0, okR)))
        dOkB = dday[i] != -1; dOkS = dday[i] != 1            # hard filter, neutral allows both sides
        l3, h3 = L[max(0, i - 2):i + 1].min(), H[max(0, i - 2):i + 1].max()
        cand = []
        if aB and cfB and dOkB and upB != usedA.get("B"): cand.append((2 + ctxB, 1, "A", min(l3, upL), upB))
        if dB and hfB and dOkB: cand.append((2 + ctxB, 1, "D", min(L[i], L[i - 1]), i))
        if aS and cfS and dOkS and dnB != usedA.get("S"): cand.append((2 + ctxS, -1, "A", max(h3, dnL), dnB))
        if dS and hfS and dOkS: cand.append((2 + ctxS, -1, "D", max(H[i], H[i - 1]), i))
        cand = [x for x in cand if x[0] >= min_score]
        if not cand: continue
        bs = max((x[0] for x in cand if x[1] == 1), default=0); ss = max((x[0] for x in cand if x[1] == -1), default=0)
        if bs == ss: continue
        best = max((x for x in cand if x[1] == (1 if bs > ss else -1)), key=lambda x: (x[0], x[2] == "A"))
        _, side, kind, anc, evid = best
        if kind == "A": usedA["B" if side == 1 else "S"] = evid
        e = C[i]; sl = anc - side * SL_BUF * a
        if (e - sl) * side < SL_MIN * a: sl = e - side * SL_MIN * a
        if (e - sl) * side > max_stop: continue
        m = SG.make(T[i], "BUY" if side == 1 else "SELL", e, sl)
        if m: sig.append(m); last = i
    return sig


# ── Live read for the council (the Dappa agent) ─────────────────────────────────────────────
CHECK_NAMES_B = ("daily trend up", "above the 12h VWAP", "12h VWAP rising", "above the 12h open",
                 "last BOS up", "EMA 50 over 200", "SuperTrend up", "12h range not stretched")
CHECK_NAMES_S = ("daily trend down", "below the 12h VWAP", "12h VWAP falling", "below the 12h open",
                 "last BOS down", "EMA 50 under 200", "SuperTrend down", "12h range not stretched")


def read(c5, tf=15, long_history=None):
    """Dappa's eight context checks for BOTH sides on the last CLOSED tf bar, plus ADX, session and the
    'chasing' / 'against the bigger trend' mistake flags from the Trade Trainer. None when data is too short."""
    bars = list(c5 or [])
    if long_history:
        bars = [x for x in long_history if not bars or x["time"] < bars[0]["time"]] + bars
    c = SG.resample(bars[-60000:], tf)
    if len(c) < 400: return None
    d = SG.frame(c); secs = tf * 60
    O, H, L, C = (d[k].values.astype(float) for k in ("open", "high", "low", "close")); T = d["time"].values
    n = len(C); i = n - 1
    vol = d["vol"].values.astype(float) if "vol" in d.columns else np.ones(n)
    vol = np.where(np.isnan(vol) | (vol <= 0), 1.0, vol)
    atr = _atr_rma(H, L, C, 14)
    s = pd.Series(C); e50 = s.ewm(span=50, adjust=False).mean().values; e200 = s.ewm(span=200, adjust=False).mean().values
    stdir = _supertrend(H, L, C); _, _, adx = _dmi(H, L, C)
    W = max(4, min(1440, int(round(12 * 3600.0 / secs))))
    wHi = pd.Series(H).rolling(W).max().values; wLo = pd.Series(L).rolling(W).min().values
    sv = pd.Series(vol).rolling(W).sum().values; spv = pd.Series(vol * (H + L + C) / 3).rolling(W).sum().values
    vwap = spv / sv
    wr = wHi - wLo; typ = pd.Series(wr).rolling(min(W * 5, 4000), min_periods=1).mean().values
    days = len(np.unique((np.asarray(T, dtype=np.int64) + 300 - secs) // 86400))
    dday = int(_day_dir(T, tf, O, H, L, C)[i]) if days >= 60 else 0
    # last BOS inside the window (same swing logic as the indicator)
    lastSH = lastSL = np.nan; shBar = slBar = -1; shB = slB = True; sd = 0; lastBrk = -1
    for j in range(2 * SW, n):
        if H[j - SW] > H[j - 2 * SW:j - SW].max() and H[j - SW] >= H[j - SW + 1:j + 1].max(): lastSH, shBar, shB = H[j - SW], j - SW, False
        if L[j - SW] < L[j - 2 * SW:j - SW].min() and L[j - SW] <= L[j - SW + 1:j + 1].min(): lastSL, slBar, slB = L[j - SW], j - SW, False
        if not shB and C[j] > lastSH:
            shB = True
            if shBar >= j - W + 1: sd, lastBrk = 1, j
        if not slB and C[j] < lastSL:
            slB = True
            if slBar >= j - W + 1: sd, lastBrk = -1, j
    ms = sd if lastBrk >= i - W + 1 else 0
    slope = vwap[i] - vwap[i - 6]; a = atr[i]
    vwDir = 1 if slope > 0.15 * a else -1 if slope < -0.15 * a else 0
    ru = wr[i] / typ[i] if typ[i] > 0 else np.nan
    okR = bool(np.isnan(ru) or ru <= STRETCH)
    wOpen = O[i - W + 1]
    B = [dday == 1, C[i] > vwap[i], vwDir == 1, C[i] > wOpen, ms == 1, e50[i] > e200[i], stdir[i] < 0, okR]
    S_ = [dday == -1, C[i] < vwap[i], vwDir == -1, C[i] < wOpen, ms == -1, e50[i] < e200[i], stdir[i] > 0, okR]
    opens = int(T[i]) + 300 - secs; hour = (opens // 3600) % 24
    stretch = (C[i] - vwap[i]) / a if a > 0 else 0.0
    return {"time": int(T[i]), "buy": [bool(x) for x in B], "sell": [bool(x) for x in S_], "day": dday, "days_of_data": int(days),
            "adx": round(float(adx[i]), 1), "london": bool(7 <= hour < 16), "stretch_atr": round(float(stretch), 2), "atr": round(float(a), 2),
            "vwap": round(float(vwap[i]), 2), "hi12": round(float(wHi[i]), 2), "lo12": round(float(wLo[i]), 2)}


def assess(sig, c5, long_history=None):
    """For the council: {"record": {...}, "vote": vote-or-None}. The vote is additive only (like confluence):
    it exists when at least 7 of the 8 context checks agree with the trade's side."""
    r = read(c5, 15, long_history)
    if not r: return None
    side = sig["side"]; d = 1 if side == "BUY" else -1
    mine, other = (r["buy"], r["sell"]) if d == 1 else (r["sell"], r["buy"])
    names = CHECK_NAMES_B if d == 1 else CHECK_NAMES_S
    n, m = sum(mine), sum(other)
    flags = []
    if r["stretch_atr"] * d > 2.0: flags.append(f"chasing: {r['stretch_atr'] * d:.1f} ATR from the 12h VWAP")
    if r["day"] == -d: flags.append("against the daily trend")
    if r["adx"] < ADX_MIN: flags.append(f"ADX {r['adx']:.0f} (sideways)")
    if not r["london"]: flags.append("outside London")
    why = f"{n}/8 checks agree" + (": " + ", ".join(x for x, ok in zip(names, mine) if ok)[:70] if n >= 6 else "")
    rec = {"checks": n, "against": m, "day": r["day"], "adx": r["adx"], "london": r["london"], "stretch_atr": r["stretch_atr"],
           "flags": flags, "hi12": r["hi12"], "lo12": r["lo12"], "vwap": r["vwap"], "note": why}
    vote = None
    if n >= 7 and not flags[:1] == ["against the daily trend"]:
        vote = {"agent": "dappa", "dir": side, "conf": 55 + 5 * (n - 7) + (5 if r["adx"] >= ADX_MIN else 0), "veto": False, "until": "",
                "reason": ("Dappzway: " + why + (" (watch: " + flags[0] + ")" if flags else ""))[:160]}
    return {"record": rec, "vote": vote}
