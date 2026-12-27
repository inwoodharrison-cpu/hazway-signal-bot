"""The arithmetic: four checks on four timeframes become one 0-100 score, then a setup tag and a trade plan.

Pure functions of closed candles plus one live price, so a backtest and the live scan run the same code.
0 = every check says sellers, 100 = every check says buyers, 50 = no lean. "Strength" is the score on the
market's own side, so a 9/100 market shows as BEARISH 91.
This is a rule-based ranking, not a prediction and not a win probability.
"""
import math
import os

import numpy as np

TFS = {15: 0.15, 60: 0.30, 240: 0.30, 1440: 0.25}
CHECKS = {"trend": 35, "momentum": 30, "structure": 20, "participation": 15}
MIN_BARS = 210
PATH_BARS = 96            # one day of 15-minute closes
MAX_STOP_ATR = 2.5
MIN_STOP_ATR = 0.6
MIN_RR, MAX_RR = 2.0, 4.0


def arrays(rows):
    a = np.asarray(rows, dtype=float)
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]


def flip(rows):
    """Mirror the candles so a short can use the long rules unchanged."""
    return [(t, -o, -l, -h, -c, v) for t, o, h, l, c, v in rows]


def atr(rows, n=14):
    _, _, h, l, c, _ = arrays(rows[-(n + 1):])
    tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
    return float(tr.mean()) if len(tr) else 0.0


def ema(x, n):
    k, e, out = 2 / (n + 1), float(x[0]), []
    for v in x:
        e += k * (float(v) - e); out.append(e)
    return np.array(out)


def pivots(h, l, k=3):
    """Confirmed swing highs and lows as (index, price); the newest k bars cannot be a pivot yet."""
    hi, lo = [], []
    for i in range(k, len(h) - k):
        if h[i] >= h[i - k:i + k + 1].max() and h[i] > h[i - 1]: hi.append((i, float(h[i])))
        if l[i] <= l[i - k:i + k + 1].min() and l[i] < l[i - 1]: lo.append((i, float(l[i])))
    return hi, lo


def checks(rows):
    """The four checks on one timeframe, each -1 (sellers) .. +1 (buyers). Participation is None without volume."""
    _, o, h, l, c, v = arrays(rows[-MIN_BARS:])
    a = atr(rows)
    if a <= 0: return None
    s50, s200, px = c[-50:].mean(), c[-200:].mean(), c[-1]
    trend = .40 * math.tanh((px - s50) / (1.5 * a)) + .35 * math.tanh((px - s200) / (3 * a)) + .25 * math.tanh((s50 - s200) / (1.5 * a))
    mom = .7 * math.tanh((px - c[-11]) / (2.0 * a)) + .3 * math.tanh((px - c[-4]) / (1.2 * a))
    hi, lo = pivots(h[-80:], l[-80:])
    st = 0.0
    if len(hi) >= 2 and len(lo) >= 2:
        st = .5 * np.sign(hi[-1][1] - hi[-2][1]) + .5 * np.sign(lo[-1][1] - lo[-2][1])
        if px > hi[-1][1]: st = min(1.0, st + .5)
        if px < lo[-1][1]: st = max(-1.0, st - .5)
    vv = v[-20:]
    part = None
    if (vv > 0).sum() >= 15:
        part = math.tanh(2.5 * float((vv * np.sign(c[-20:] - o[-20:])).sum() / vv.sum()))
    return {"trend": trend, "momentum": mom, "structure": float(st), "participation": part}


def score(bars):
    """bars: {minutes: closed rows}. None when any timeframe is short of history: no score is better than a guessed one."""
    per = {}
    for tf in TFS:
        rows = bars.get(tf) or []
        if len(rows) < MIN_BARS: return None
        per[tf] = checks(rows)
        if per[tf] is None: return None
    parts = {k: sum(w * (per[tf][k] or 0.0) for tf, w in TFS.items()) for k in CHECKS}
    raw = 50 + sum(CHECKS[k] * parts[k] for k in CHECKS) / 2
    return {"raw": float(raw), "parts": {k: round(float(v), 3) for k, v in parts.items()},
            "tf": {str(tf): round(50 + sum(CHECKS[k] * (per[tf][k] or 0) for k in CHECKS) / 2, 1) for tf in TFS},
            "no_volume": all(per[tf]["participation"] is None for tf in TFS)}


def verify(bars, claimed):
    """Gate 2's second opinion: trend and volatility worked out again in plain Python, without numpy or the code above."""
    for tf in TFS:
        rows = bars.get(tf) or []
        if len(rows) < MIN_BARS: return "history incomplete"
        last = None
        for t, o, h, l, c, v in rows[-MIN_BARS:]:
            if not all(math.isfinite(x) for x in (o, h, l, c)) or not l <= min(o, c) <= max(o, c) <= h: return "bad candle"
            if last is not None and t <= last: return "candles out of order"
            last = t
    trend = 0.0
    for tf, w in TFS.items():
        cl = [r[4] for r in bars[tf]]
        s50, s200 = sum(cl[-50:]) / 50, sum(cl[-200:]) / 200
        tr = [max(r[2] - r[3], abs(r[2] - p[4]), abs(r[3] - p[4])) for p, r in zip(bars[tf][-15:-1], bars[tf][-14:])]
        a = sum(tr) / 14
        trend += w * (.40 * math.tanh((cl[-1] - s50) / (1.5 * a)) + .35 * math.tanh((cl[-1] - s200) / (3 * a)) + .25 * math.tanh((s50 - s200) / (1.5 * a)))
    if abs(trend - claimed["parts"]["trend"]) > .002: return "score does not recompute"
    p = claimed["parts"]
    if abs(50 + sum(CHECKS[k] * p[k] for k in CHECKS) / 2 - claimed["raw"]) > .2: return "score does not add up"
    return None


def path(bars, live=None, n=PATH_BARS):
    """The last day as a move from one shared start, in ATR units, so gold and EURUSD compare fairly."""
    rows = bars[15][-(n + 1):]
    a = atr(bars[60])
    if a <= 0: return []
    base = rows[0][4]
    out = [round((r[4] - base) / a, 3) for r in rows]
    if live: out.append(round((live - base) / a, 3))
    return out


def setup(h1, h4, live, *, strict=True):
    """Long rules (pass flipped candles for a short). Returns the tag, whether the entry is ready and the level it rests on."""
    _, o, h, l, c, _ = arrays(h1[-120:])
    a, n = atr(h1), len(c)
    for j in range(n - 1, n - 25, -1):                      # newest close through the prior 20-bar high, last 24 bars
        level = h[j - 20:j].max()
        if not (c[j] > level and c[j - 1] <= level): continue
        if j < n - 1 and c[j + 1:].min() < level - .5 * a: break      # the breakout failed
        base = level - l[j - 20:j].min()
        # Only the latest completed hour may confirm a retest.
        retest = j < n - 1 and l[-1] <= level + .25 * a and c[-1] > o[-1]
        if not strict:
            retest = any(l[k] <= level + .25 * a and c[k] >= level for k in range(j + 1, n))
        near = live - level <= (.5 if strict else 1.) * a
        tight = base < 4 * a
        if retest and c[-1] > level and live > level:
            return {"tag": "BREAKOUT + RETEST", "ready": bool(near), "level": float(level), "held": True, "range": float(base),
                    "swing": float(l[j + 1:].min()), "wait": None if near else "ran away from the level, no chase"}
        return {"tag": "RANGE BREAK" if tight else "BREAKOUT", "ready": False, "level": float(level), "held": False,
                "range": float(base), "swing": float(l[j:].min()), "wait": "wait for retest"}
    e = ema(c, 20)
    up = checks(h4)["trend"] > .2
    touched = any(l[k] <= e[k] + .1 * a for k in (n - 3, n - 2, n - 1))
    if up and touched and c[-1] > e[-1] and c[-1] > o[-1] and live > e[-1]:
        near = live - e[-1] <= (.5 if strict else 1.) * a
        return {"tag": "PULLBACK", "ready": bool(near), "level": float(e[-1]), "held": True, "range": 0.0,
                "swing": float(l[-5:].min()), "wait": None if near else "ran away from the level, no chase"}
    return {"tag": "TREND", "ready": False, "level": float(e[-1]), "held": bool(c[-1] > e[-1]), "range": 0.0,
            "swing": float(l[-5:].min()), "wait": "no clean entry yet"}


SHORT_TAG = {"BREAKOUT + RETEST": "BREAKDOWN + RETEST", "BREAKOUT": "BREAKDOWN", "RANGE BREAK": "RANGE BREAK DOWN",
             "PULLBACK": "LOWER HIGH", "TREND": "TREND DOWN"}


def plan(bars, side, bid, ask):
    """Setup, entry, stop and target for one side. Entry pays the spread: ask for a buy, bid for a sell."""
    long = side == "BUY"
    h1, h4 = (bars[60], bars[240]) if long else (flip(bars[60]), flip(bars[240]))
    s = 1 if long else -1
    entry = s * (ask if long else bid)
    a = atr(h1)
    # A spread alone must not put the quote back above the level.
    # Keep the existing live profile unchanged while paper testing the tighter filters.
    strict = os.getenv("SCANNER_LIVE", "0") != "1"
    st = setup(h1[-140:], h4, entry, strict=strict)
    if strict and st["ready"] and s * (bid if long else ask) <= st["level"]:
        st.update(ready=False, wait="spread straddles the level")
    stop = min(st["swing"], st["level"]) - .25 * a
    dist = entry - stop
    problem = None
    if dist < MIN_STOP_ATR * a: dist = MIN_STOP_ATR * a; stop = entry - dist
    if dist > MAX_STOP_ATR * a: problem = "stop too wide"
    _, _, hh, ll, _, _ = arrays(h4[-120:])
    tops = sorted(p for _, p in pivots(hh, ll)[0] if p > entry + (0 if strict else dist))
    if tops: target, why = tops[0], "next swing level"
    elif st["range"]: target, why = max(st["level"] + st["range"], entry + MIN_RR * dist), "measured move"
    else: target, why = entry + 3 * dist, "no level ahead: 3R"
    if target > entry + MAX_RR * dist: target, why = entry + MAX_RR * dist, "capped"
    rr = (target - entry) / dist
    if rr < MIN_RR - 1e-9 and not problem: problem = "reward too small"
    tag = st["tag"] if long else SHORT_TAG[st["tag"]]
    if tag == "TREND": tag = "TREND UP"
    return {"side": side, "tag": tag, "ready": st["ready"], "wait": st["wait"], "held": st["held"], "level": s * st["level"],
            "entry": s * entry, "stop": s * stop, "target": s * target, "rr": round(rr, 2), "atr": a,
            "target_why": why, "problem": problem}


def returns(rows, n=120):
    """{bar time: log return} for the correlation filter."""
    r = [x for x in rows[-(n + 1):] if x[4] > 0]
    return {b[0]: math.log(b[4] / a[4]) for a, b in zip(r, r[1:])}


def correlation(ra, rb, need=60):
    ks = ra.keys() & rb.keys()
    if len(ks) < need: return None
    x, y = np.array([ra[k] for k in ks]), np.array([rb[k] for k in ks])
    if x.std() == 0 or y.std() == 0: return None
    return float(np.corrcoef(x, y)[0, 1])


def rank(scored, per_side=18, floor=60.0, max_corr=0.85, max_spread_atr=0.12, rets=None, held=None):
    """Sort every market, then keep the clearest on each side.

    scored: {sym: {"raw", "group", "spread_atr" (None = unknown), "edge" (path against its group average)}}
    held:   {sym: reason} markets the session, news or closed filter is holding back.
    Returns order (strongest buyer first), longs, shorts and the reason each candidate was dropped.
    """
    order = sorted(scored, key=lambda s: (-scored[s]["raw"], s))
    strength = lambda s: max(scored[s]["raw"], 100 - scored[s]["raw"])
    kept, dropped = {"BUY": [], "SELL": []}, {}
    for s in sorted(order, key=lambda s: (-strength(s), s)):
        x = scored[s]
        side = "BUY" if x["raw"] >= 50 else "SELL"
        if strength(s) < floor or len(kept[side]) >= per_side: continue
        if held and s in held: dropped[s] = held[s]; continue
        sign = 1 if side == "BUY" else -1
        if x.get("edge") is not None and x["edge"] * sign < -0.5: dropped[s] = "trails its group"; continue
        if x["spread_atr"] is not None and x["spread_atr"] > max_spread_atr: dropped[s] = "spread too wide"; continue
        twin = None
        if rets:
            for other in kept["BUY"] + kept["SELL"]:
                r = correlation(rets[s], rets[other])
                same = 1 if other in kept[side] else -1
                if r is not None and r * same >= max_corr: twin = other; break
        if twin: dropped[s] = f"same bet as {twin}"; continue
        kept[side].append(s)
    return {"order": order, "longs": kept["BUY"], "shorts": kept["SELL"], "dropped": dropped}
