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


def _htf_dir(T, tf, O, H, L, C, period=86400):
    """Trend per bar from the last CLOSED higher-timeframe candle (a UTC day by default, 3600 = the 1H candle):
    +1 up, -1 down, 0 neutral (needs 3 of 6 votes)."""
    opens = np.asarray(T, dtype=np.int64) + 300 - tf * 60
    day = opens // period
    df = pd.DataFrame({"day": day, "o": O, "h": H, "l": L, "c": C})
    g = df.groupby("day", sort=True).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"))
    sc = _bias_score(g.o.values, g.h.values, g.l.values, g.c.values)
    dd = np.where(sc >= 3, 1, np.where(sc <= -3, -1, 0))
    days = g.index.values
    pos = np.searchsorted(days, day, side="left") - 1      # last candle strictly before this bar's
    return np.where(pos >= 0, dd[np.clip(pos, 0, len(dd) - 1)], 0)


def _day_dir(T, tf, O, H, L, C):
    return _htf_dir(T, tf, O, H, L, C, 86400)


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


SWEEP_LOOK, F_LOOK, OB_LOOK, DISP = 3, 12, 20, 1.0
# Dappa's own trade management (indicator defaults): TP1 nearest level >= 0.5R, TP2 next level >= 0.5R beyond,
# 30% / 20% / 50% runner, stop to entry -0.1R after TP1, then behind each new swing (-0.1 ATR); cost $0.30 + $0.10.
TP1_R, TP2_GAP, P1, P2, BE_BUF, TRAIL_ATR, COST_PX, RN_STEP, MAX_HOLD = 0.5, 0.5, 0.30, 0.20, 0.1, 0.1, 0.40, 25.0, 500
OWN_EXIT_VERSION="dappa-own-exit-contiguous-v2"
LON_MIN_PCT, LON_MAX_PCT = 0.30, 1.60
ALL_SETUPS = "ABCDEF"
SETUP_NAMES = {"A": "12h break + retest", "B": "Donchian break + retest", "C": "London breakout of the Asian range",
               "D": "Donchian breakout", "E": "Sweep + reclaim", "F": "BOS pullback into the OB"}


def _targets(d, e, risk, lv):
    """TP1 = nearest level at least TP1_R away, else TP1_R; TP2 = nearest level at least TP2_GAP R beyond TP1, else max(2R, r1 + 1R)."""
    t1 = None
    for x in lv:
        if x is None or np.isnan(x): continue
        r = (x - e) * d / risk
        if r >= TP1_R and (t1 is None or abs(x - e) < abs(t1 - e)): t1 = x
    if t1 is None: t1 = e + d * TP1_R * risk
    r1 = (t1 - e) * d / risk; t2 = None
    for x in lv:
        if x is None or np.isnan(x): continue
        r = (x - e) * d / risk
        if r >= r1 + TP2_GAP and (t2 is None or abs(x - e) < abs(t2 - e)): t2 = x
    if t2 is None: t2 = e + d * max(2.0, r1 + 1.0) * risk
    return t1, t2


def _manage(d, e, sl, t1, t2, i, O, H, L, C, atr, PH, PL, T, secs, complete=None):
    """Own-exit research only. Return (net R or None, exit/cursor index, status).
    Only a complete contiguous path can realise an outcome; a data end is
    not the model's MAX_HOLD exit. Entry is the preceding confirmed close.
    """
    risk = (e - sl) * d; cur = sl; hit1 = hit2 = False; real = 0.0
    n = len(C); end = min(n - 1, i + MAX_HOLD)
    def valid(j):
        return (np.isfinite(T[j]) and T[j]%secs==secs-300 and (complete is None or complete[j])
                and np.isfinite([O[j],H[j],L[j],C[j]]).all()
                and 0<L[j]<=min(O[j],C[j])<=max(O[j],C[j])<=H[j])
    if (d not in (-1,1) or not np.isfinite([e,sl,t1,t2]).all() or not 0<risk
            or not 0<d*(t1-e)<d*(t2-e) or not valid(i)):
        return None,end,"invalid"
    for j in range(i + 1, end + 1):
        if T[j]-T[j-1]!=secs or not valid(j):
            return None,end,"data_gap"
        stop_hit = L[j] <= cur if d == 1 else H[j] >= cur
        rem = 1.0 - (P1 if hit1 else 0.0) - (P2 if hit2 else 0.0)
        if stop_hit:
            # A gap through the stop has an adverse observed opening price.
            px=min(O[j],cur) if d==1 else max(O[j],cur)
            real += rem * (px - e) * d / risk
            return real - COST_PX / risk, j, "stop"
        if not hit1 and (H[j] >= t1 if d == 1 else L[j] <= t1):
            hit1 = True; real += P1 * (t1 - e) * d / risk
            be = e - d * BE_BUF * risk
            if (be - cur) * d > 0: cur = be
        if hit1 and not hit2 and (H[j] >= t2 if d == 1 else L[j] <= t2):
            hit2 = True; real += P2 * (t2 - e) * d / risk
        if hit1 and 1.0 - P1 - (P2 if hit2 else 0.0) > 1e-4:           # runner: stop follows each new swing
            if d == 1 and not np.isnan(PL[j]) and PL[j] - TRAIL_ATR * atr[j] > cur and PL[j] < C[j]: cur = PL[j] - TRAIL_ATR * atr[j]
            if d == -1 and not np.isnan(PH[j]) and PH[j] + TRAIL_ATR * atr[j] < cur and PH[j] > C[j]: cur = PH[j] + TRAIL_ATR * atr[j]
        elif hit1 and hit2 and 1.0 - P1 - P2 <= 1e-4:
            return real - COST_PX / risk, j, "target"
    if end-i<MAX_HOLD:
        return None,end,"data_end"
    rem = 1.0 - (P1 if hit1 else 0.0) - (P2 if hit2 else 0.0)
    real += rem * (C[end] - e) * d / risk
    return real - COST_PX / risk, end, "time"


def dappa_prime(c, tf=15, setups="A", london=None, adx_gate=None, min_score=MIN_SCORE, use_a=None, use_d=None, exits="bot"):
    """c = tf-minute candles (bot shape). setups = letters of Dappa's six setups to trade (A-F).
    london / adx_gate = None follows the indicator's auto preset."""
    if use_a is not None or use_d is not None:      # older call style
        setups = ("A" if use_a is not False else "") + ("D" if use_d else "")
    on = set(setups.upper())
    n = len(c)
    if n < 400: return []
    secs = tf * 60
    london = (secs > 300) if london is None else london
    adx_gate = (secs < 3600) if adx_gate is None else adx_gate
    d = SG.frame(c)
    O, H, L, C = (d[k].values.astype(float) for k in ("open", "high", "low", "close"))
    T = d["time"].values
    complete = np.array([r.get("complete",True) is not False for r in c])
    vol = d["vol"].values.astype(float) if "vol" in d.columns else np.ones(n)
    vol = np.where(np.isnan(vol) | (vol <= 0), 1.0, vol)
    atr = _atr_rma(H, L, C, 14); atr_avg = pd.Series(atr).rolling(100).mean().values
    s = pd.Series(C); e50 = s.ewm(span=50, adjust=False).mean().values; e200 = s.ewm(span=200, adjust=False).mean().values
    stdir = _supertrend(H, L, C); _, _, adx = _dmi(H, L, C)
    dday = _day_dir(T, tf, O, H, L, C)
    h1dir = _htf_dir(T, tf, O, H, L, C, 3600) if secs < 3600 else _htf_dir(T, tf, O, H, L, C, secs)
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
    own = exits == "own"
    sv2 = pd.Series(vol * ((H + L + C) / 3) ** 2).rolling(W).sum().values
    sd12 = np.sqrt(np.maximum(sv2 / sv - vwap ** 2, 0.0))
    dayk = opens // 86400
    dd = pd.DataFrame({"k": dayk, "h": H, "l": L}).groupby("k").agg(h=("h", "max"), l=("l", "min"))
    pk = np.searchsorted(dd.index.values, dayk, side="left") - 1
    pdh = np.where(pk >= 0, dd.h.values[np.clip(pk, 0, len(dd) - 1)], np.nan); pdl = np.where(pk >= 0, dd.l.values[np.clip(pk, 0, len(dd) - 1)], np.nan)
    PH = np.full(n, np.nan); PL = np.full(n, np.nan)
    for j in range(2 * SW, n):
        if H[j - SW] > H[j - 2 * SW:j - SW].max() and H[j - SW] >= H[j - SW + 1:j + 1].max(): PH[j] = H[j - SW]
        if L[j - SW] < L[j - 2 * SW:j - SW].min() and L[j - SW] <= L[j - SW + 1:j + 1].min(): PL[j] = L[j - SW]
    busy_until = -1
    inAR = hour < 7; inLW = (hour >= 7) & (hour < 10)       # Asian range 00-07 UTC, breakout window 07-10 UTC

    lastSH = lastSL = np.nan; shBar = slBar = -1; shBroken = slBroken = True; structDir = 0; lastBrk = -1
    NEG = -10 ** 9
    brk = {k: dict(upL=np.nan, upB=NEG, upU=True, dnL=np.nan, dnB=NEG, dnU=True) for k in "AB"}
    arHiC = arLoC = arHi = arLo = np.nan; arId = -2
    swLoLvl = swLoWick = swHiLvl = swHiWick = np.nan; swLoBar = swHiBar = NEG; swLoId = swHiId = -2
    fUpTop = fUpBot = fDnTop = fDnBot = np.nan; fUpBar = fDnBar = None
    sig, last = [], NEG; used = {}

    def step_brk(st, hiL, loL, ready, i, tol):
        if ready and C[i] > hiL and (st["upU"] or i - st["upB"] > RETEST_LOOK): st["upL"], st["upB"], st["upU"] = hiL, i, False
        if ready and C[i] < loL and (st["dnU"] or i - st["dnB"] > RETEST_LOOK): st["dnL"], st["dnB"], st["dnU"] = loL, i, False
        if not st["upU"] and C[i] < st["upL"] - tol: st["upU"] = True
        if not st["dnU"] and C[i] > st["dnL"] + tol: st["dnU"] = True
        upLive = not st["upU"] and i - st["upB"] <= RETEST_LOOK; dnLive = not st["dnU"] and i - st["dnB"] <= RETEST_LOOK
        return (upLive and i > st["upB"] and L[i] <= st["upL"] + tol and C[i] > st["upL"],
                dnLive and i > st["dnB"] and H[i] >= st["dnL"] - tol and C[i] < st["dnL"])

    for i in range(1, n):
        ph = H[i - SW] if i >= 2 * SW and H[i - SW] > H[i - 2 * SW:i - SW].max() and H[i - SW] >= H[i - SW + 1:i + 1].max() else np.nan
        pl = L[i - SW] if i >= 2 * SW and L[i - SW] < L[i - 2 * SW:i - SW].min() and L[i - SW] <= L[i - SW + 1:i + 1].min() else np.nan
        if not np.isnan(ph): lastSH, shBar, shBroken = ph, i - SW, False
        if not np.isnan(pl): lastSL, slBar, slBroken = pl, i - SW, False
        wStart = i - W + 1
        a = atr[i]
        if not shBroken and not np.isnan(lastSH) and C[i] > lastSH:
            shBroken = True
            if shBar >= wStart:
                structDir, lastBrk = 1, i; fDnBar = None
                if C[i] > O[i] and C[i] - O[i] >= DISP * a:           # strong break: remember the order block it left
                    for k in range(1, OB_LOOK + 1):
                        if i - k >= 0 and C[i - k] < O[i - k]: fUpTop, fUpBot, fUpBar = H[i - k], L[i - k], i; break
        if not slBroken and not np.isnan(lastSL) and C[i] < lastSL:
            slBroken = True
            if slBar >= wStart:
                structDir, lastBrk = -1, i; fUpBar = None
                if C[i] < O[i] and O[i] - C[i] >= DISP * a:
                    for k in range(1, OB_LOOK + 1):
                        if i - k >= 0 and C[i - k] > O[i - k]: fDnTop, fDnBot, fDnBar = H[i - k], L[i - k], i; break
        # Asian range bookkeeping (C)
        if inAR[i]:
            if i == 0 or not inAR[i - 1]: arHiC, arLoC, arHi, arLo = H[i], L[i], np.nan, np.nan
            else: arHiC, arLoC = max(arHiC, H[i]), min(arLoC, L[i])
        elif inAR[i - 1]: arHi, arLo, arId = arHiC, arLoC, i
        # sweeps (E)
        wready = i >= W + 1 and not np.isnan(wHi[i - 1])
        if wready and L[i] < wLo[i - 1]:
            if i - swLoBar > SWEEP_LOOK: swLoLvl, swLoWick, swLoId = wLo[i - 1], L[i], i
            else: swLoWick = min(swLoWick, L[i])
            swLoBar = i
        if wready and H[i] > wHi[i - 1]:
            if i - swHiBar > SWEEP_LOOK: swHiLvl, swHiWick, swHiId = wHi[i - 1], H[i], i
            else: swHiWick = max(swHiWick, H[i])
            swHiBar = i
        if fUpBar is not None and C[i] < fUpBot and i > fUpBar: pass            # (cleared after the trigger test below)
        if i < 201 or i < W + 1 or np.isnan(a) or np.isnan(atr_avg[i]) or np.isnan(vwap[i]): continue
        tol = RETEST_TOL * a
        aB = aS = bB = bS = False
        if "A" in on or "A" not in on:       # state must advance every bar even when only read by another setup
            aB, aS = step_brk(brk["A"], wHi[i - 1], wLo[i - 1], True, i, tol)
        if "B" in on and not np.isnan(dc_hi[i]):
            bB, bS = step_brk(brk["B"], dc_hi[i], dc_lo[i], i > DC + 1, i, tol)
        aB, aS = aB and "A" in on, aS and "A" in on
        dB = "D" in on and not np.isnan(dc_hi[i]) and C[i] > dc_hi[i] and C[i - 1] <= dc_hi[i - 1]
        dS = "D" in on and not np.isnan(dc_lo[i]) and C[i] < dc_lo[i] and C[i - 1] >= dc_lo[i - 1]
        arPct = (arHi - arLo) / C[i] * 100.0 if not np.isnan(arHi) else np.nan
        arOK = not np.isnan(arPct) and LON_MIN_PCT <= arPct <= LON_MAX_PCT
        cB = "C" in on and inLW[i] and arOK and C[i] > arHi
        cS = "C" in on and inLW[i] and arOK and C[i] < arLo
        eB = "E" in on and i - swLoBar <= SWEEP_LOOK and C[i] > swLoLvl and h1dir[i] == 1
        eS = "E" in on and i - swHiBar <= SWEEP_LOOK and C[i] < swHiLvl and h1dir[i] == -1
        fB = fS = False
        if "F" in on:
            fB = fUpBar is not None and i > fUpBar and i - fUpBar <= F_LOOK and L[i] <= fUpTop and C[i] > fUpBot
            fS = fDnBar is not None and i > fDnBar and i - fDnBar <= F_LOOK and H[i] >= fDnBot and C[i] < fDnTop
        if fUpBar is not None and i - fUpBar <= F_LOOK and C[i] < fUpBot: fUpBar = None if not fB else fUpBar
        if fDnBar is not None and i - fDnBar <= F_LOOK and C[i] > fDnTop: fDnBar = None if not fS else fDnBar
        if not (aB or aS or bB or bS or cB or cS or dB or dS or eB or eS or fB or fS): continue
        ratio = a / atr_avg[i] if atr_avg[i] > 0 else np.nan
        if not sess_ok[i] or nfp[i] or (not np.isnan(ratio) and (ratio < VOL_MIN or ratio > VOL_MAX or ratio > SPIKE)): continue
        if adx_gate and adx[i] < ADX_MIN: continue
        if i - last <= COOLDOWN or (own and i <= busy_until + COOLDOWN): continue
        cfB, cfS, hfB, hfS = _confirm(O, H, L, C, i)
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
        def add(trig, conf, ok, kind, side, anc, evid, ctx):
            if trig and conf and ok and used.get((kind, side)) != evid: cand.append((2 + ctx, side, kind, anc, evid))
        st = brk["A"]; sb = brk["B"]
        add(aB, cfB, dOkB, "A", 1, min(l3, st["upL"]), st["upB"], ctxB); add(aS, cfS, dOkS, "A", -1, max(h3, st["dnL"]), st["dnB"], ctxS)
        add(bB, cfB, dOkB, "B", 1, min(l3, sb["upL"]), sb["upB"], ctxB); add(bS, cfS, dOkS, "B", -1, max(h3, sb["dnL"]), sb["dnB"], ctxS)
        if cB or cS:
            mid = (arHi + arLo) / 2.0
            ancCB = mid if C[i] - arLo > max_stop else arLo; ancCS = mid if arHi - C[i] > max_stop else arHi
            add(cB, hfB, dOkB, "C", 1, ancCB, arId, ctxB); add(cS, hfS, dOkS, "C", -1, ancCS, arId, ctxS)
        add(dB, hfB, dOkB, "D", 1, min(L[i], L[i - 1]), i, ctxB); add(dS, hfS, dOkS, "D", -1, max(H[i], H[i - 1]), i, ctxS)
        add(eB, cfB, dOkB, "E", 1, swLoWick, swLoId, ctxB); add(eS, cfS, dOkS, "E", -1, swHiWick, swHiId, ctxS)
        add(fB, cfB, dOkB, "F", 1, fUpBot, fUpBar, ctxB); add(fS, cfS, dOkS, "F", -1, fDnTop, fDnBar, ctxS)
        cand = [x for x in cand if x[0] >= min_score]
        if not cand: continue
        bs = max((x[0] for x in cand if x[1] == 1), default=0); ss = max((x[0] for x in cand if x[1] == -1), default=0)
        if bs == ss: continue
        best = max((x for x in cand if x[1] == (1 if bs > ss else -1)), key=lambda x: (x[0], x[2] in "AB"))
        _, side, kind, anc, evid = best
        used[(kind, side)] = evid
        e = C[i]; sl = anc - side * SL_BUF * a
        if (e - sl) * side < SL_MIN * a: sl = e - side * SL_MIN * a
        if (e - sl) * side > max_stop: continue
        m = SG.make(T[i], "BUY" if side == 1 else "SELL", e, sl)
        if m:
            m["dappa_setup"] = kind
            if own:
                rup = np.ceil(e / RN_STEP) * RN_STEP; rup = rup + RN_STEP if rup <= e else rup
                rdn = np.floor(e / RN_STEP) * RN_STEP; rdn = rdn - RN_STEP if rdn >= e else rdn
                lv = [vwap[i], (wHi[i] + wLo[i]) / 2, wHi[i], wLo[i], vwap[i] + sd12[i], vwap[i] - sd12[i], vwap[i] + 2 * sd12[i], vwap[i] - 2 * sd12[i], pdh[i], pdl[i], rup, rdn]
                risk = (e - sl) * side; t1, t2 = _targets(side, e, risk, lv)
                net, xb, status = _manage(side, e, sl, t1, t2, i, O, H, L, C, atr, PH, PL, T, secs, complete)
                m.update(tp1=round(float(t1),2),tp2=round(float(t2),2),own_R=round(float(net),3) if net is not None else None,
                         exit_plan="dappa",own_exit_version=OWN_EXIT_VERSION,own_exit_status=status,
                         own_exit_bar=int(T[xb]) if net is not None else None,
                         own_exit_at=int(T[xb])+300 if net is not None else None)
                # Unknown trade path reserves its slot for the maximum
                # modelled hold; no additional trades are awarded by gaps.
                busy_until = xb
            sig.append(m); last = i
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
