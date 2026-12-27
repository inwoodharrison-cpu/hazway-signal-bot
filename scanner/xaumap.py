"""XAU Smart Map v4, the owner's own TradingView indicator (indicators/XAU_Map_V4.pine), worked out here so Hazway Auto can draw it.

Same rules and default settings, bar by bar, on closed candles only. For looking at: nothing in the auto trader reads it.
Prices are OANDA's, his TradingView chart uses Vantage's, so levels can differ by a few cents to a dollar and now and then a signal will too.
"""
import asyncio
import datetime as dt
import math
import time
from bisect import bisect_right
from zoneinfo import ZoneInfo

import httpx

LONDON, NEW_YORK, UTC = ZoneInfo("Europe/London"), ZoneInfo("America/New_York"), dt.timezone.utc
TFS = (5, 15, 60, 240)
SHOW = 320
TICK = .01
COST = .40                         # spread 0.25 + slippage 0.15, dollars an ounce
WEIGHTS = {"EURUSD": -.576, "USDJPY": .136, "GBPUSD": -.119, "USDCAD": .091, "USDSEK": .042, "USDCHF": .036}
SETUPS = ("Fib pullback", "FVG reclaim", "Liquidity sweep", "Opening range", "Swing pullback")


# ── the pieces TradingView supplies ───────────────────────────
def ema(x, n):
    k, out, e = 2 / (n + 1), [], None
    for v in x: e = v if e is None else e + k * (v - e); out.append(e)
    return out


def rma(x, n):
    out, s, e = [], [], None
    for v in x:
        if v is None: out.append(None); continue
        if e is None:
            s.append(v)
            if len(s) == n: e = sum(s) / n
        else: e = (e * (n - 1) + v) / n
        out.append(e)
    return out


def true_range(b):
    return [r[2] - r[3] if i == 0 else max(r[2], b[i - 1][4]) - min(r[3], b[i - 1][4]) for i, r in enumerate(b)]


def atr(b, n=14): return rma(true_range(b), n)


def adx(b, n=14):
    up = [None] + [b[i][2] - b[i - 1][2] for i in range(1, len(b))]; dn = [None] + [b[i - 1][3] - b[i][3] for i in range(1, len(b))]
    pdm = rma([None if u is None else u if u > d and u > 0 else 0. for u, d in zip(up, dn)], n)
    mdm = rma([None if u is None else d if d > u and d > 0 else 0. for u, d in zip(up, dn)], n)
    tr = rma([None] + true_range(b)[1:], n); dx = []
    for p, m, t in zip(pdm, mdm, tr):
        dx.append(None if p is None or not t else 100 * abs(p - m) / (p + m) if p + m else 0.)
    return rma(dx, n)


def trade_day(t):
    """Gold's day runs 17:00 to 17:00 New York; Sunday evening belongs to Monday."""
    return (dt.datetime.fromtimestamp(t, NEW_YORK) + dt.timedelta(hours=7)).date()


def in_hours(t, zone, start, end):
    x = dt.datetime.fromtimestamp(t, zone); m = x.hour * 60 + x.minute
    return x.weekday() < 5 and start <= m < end


def dollar_index(fx):
    """The US dollar index from its six pairs, on whatever candles are given. Empty if a pair is missing."""
    if set(fx) != set(WEIGHTS) or not all(fx.values()): return []
    maps = {s: {r[0]: r[4] for r in b} for s, b in fx.items()}; last, out = {}, []
    for t in sorted(set().union(*maps.values())):
        for s in maps: last[s] = maps[s].get(t, last.get(s))
        if all(last.values()) and len(last) == 6: c = 50.14348112 * math.exp(sum(math.log(last[s]) * w for s, w in WEIGHTS.items())); out.append((t, c, c, c, c, 0))
    return out


def above_ema(b, times, n=50):
    """For each time, was that market above its own average on the same candle?"""
    if not b: return [None] * len(times)
    e = ema([r[4] for r in b], n); ts = [r[0] for r in b]; out = []
    for t in times: i = bisect_right(ts, t) - 1; out.append(None if i < 0 else b[i][4] > e[i])
    return out


def _done(b, minutes, times, fn):
    """Value from the last higher-timeframe candle that had finished when each bar opened."""
    v = fn(b); ends = [r[0] + minutes * 60 for r in b]; out = []
    for t in times: i = bisect_right(ends, t) - 1; out.append(v[i] if i >= 0 else None)
    return out


def _side(b, n):
    e = ema([r[4] for r in b], n); return [1 if r[4] > x else -1 if r[4] < x else 0 for r, x in zip(b, e)]


def _groups(daily, key):
    out = {}
    for r in daily:
        k = key(trade_day(r[0])); g = out.get(k); out[k] = [max(g[0], r[2]), min(g[1], r[3]), r[4]] if g else [r[2], r[3], r[4]]
    return out, sorted(out)


# ── the indicator ─────────────────────────────────────────────
def compute(bars, tf, h1, h4, daily, silver=(), plat=(), dollar=(), y10=(), now=None):
    n = len(bars)
    if n < 60 or len(daily) < 60: return None
    T, O, H, L, C, V = ([r[k] for r in bars] for k in range(6))
    swing = tf > 30; mode = "Swing" if swing else "Intraday"; ok_tf = tf in TFS; ranges = tf <= 15
    A = atr(bars); e2, e3, e4 = ema(C, 21), ema(C, 50), ema(C, 200); X = adx(bars); days = [trade_day(t) for t in T]
    weeks = [d.isocalendar()[:2] for d in days]
    def vwap(keys):
        out, pv, v, last = [], 0., 0., None
        for i in range(n):
            if keys[i] != last: pv = v = 0.; last = keys[i]
            q = V[i] or 0; pv += (H[i] + L[i] + C[i]) / 3 * q; v += q; out.append(pv / v if v else C[i])
        return out
    vw, wvw = vwap(days), vwap(weeks)
    bias = _done(h4 if swing else h1, 240 if swing else 60, T, lambda b: _side(b, 50)); bias = [x or 0 for x in bias]
    four = [x == 1 for x in _done(h4, 240, T, lambda b: _side(b, 50))]
    ddays = [trade_day(r[0]) for r in daily]; dside = _side(daily, 20); prev = [bisect_right(ddays, d - dt.timedelta(days=1)) - 1 for d in days]
    dup = [p >= 0 and dside[p] == 1 for p in prev]
    W, wk = _groups(daily, lambda d: d.isocalendar()[:2]); M, mk = _groups(daily, lambda d: (d.year, d.month)); none = (None, None, None)
    before = lambda G, ks, k: (lambda i: G[ks[i]] if i >= 0 else none)(bisect_right(ks, k) - 1 - (k in G))
    sil, pla, dol = above_ema(list(silver), T), above_ema(list(plat), T), above_ema(list(dollar), T)
    cl = [int(bool(a)) + int(bool(b)) + int(c is False) for a, b, c in zip(sil, pla, dol)]
    cs = [int(a is False) + int(b is False) + int(bool(c)) for a, b, c in zip(sil, pla, dol)]
    lon = [in_hours(t, LONDON, 420, 720) for t in T]; ny = [in_hours(t, NEW_YORK, 480, 720) for t in T]; asia = [in_hours(t, LONDON, 0, 420) for t in T]
    lon_or = [ranges and in_hours(t, LONDON, 480, 495) for t in T]; ny_or = [ranges and in_hours(t, NEW_YORK, 570, 585) for t in T]
    lday = [dt.datetime.fromtimestamp(t, LONDON).date() for t in T]
    zones = {"4H": _zone_feed(h4, 240, T), "Daily": _zone_feed(daily, 1440, T)}; live = {"4H": [], "Daily": []}

    sh = sl = shx = slx = None; sh_b = sl_b = True; trend = 0; flips = {1: -999, -1: -999}
    obs, gaps, eq, ms = [], [], [], []; levels = {}
    fib = {"d": 0}; sw = {"d": 0}; orb = {"d": 0, "key": 0}; R = {"asia": [None, None, False], "lon": [None, None, False], "ny": [None, None, False]}
    trade, trades, last_call = None, [], -10000; closed = []; note = ""
    for i in range(n):
        a = A[i]; c, o, h, l = C[i], O[i], H[i], L[i]
        p = prev[i]; pdh, pdl, pdc = (daily[p][2], daily[p][3], daily[p][4]) if p >= 0 else none
        pw, pm = before(W, wk, weeks[i]), before(M, mk, (days[i].year, days[i].month))
        for name, px, high in (("PDH", pdh, 1), ("PDL", pdl, 0), ("PWH", pw[0], 1), ("PWL", pw[1], 0), ("PMH", pm[0], 1), ("PML", pm[1], 0)):
            if px is None: continue
            x = levels.get(name)
            if not x or x["price"] != px: x = levels[name] = {"name": name, "price": px, "taken": False, "from": T[i]}
            if (high and h > px) or (not high and l < px): x["taken"] = True
        if a is None or i < 21: continue
        pad = max(.2 * a, COST + TICK); up = c > o and c - o >= .4 * a; dn = c < o and o - c >= .4 * a
        hours = swing or lon[i] or ny[i]; base = ok_tf and hours; b = bias[i]; sig = None
        # structure
        j = i - 5; ph = H[j] if H[j] >= max(H[j - 5:j]) and H[j] > max(H[j + 1:i + 1]) else None; pl = L[j] if L[j] <= min(L[j - 5:j]) and L[j] < min(L[j + 1:i + 1]) else None
        psh, pshx, psl, pslx, was = sh, shx, sl, slx, trend
        if ph is not None:
            if psh is not None and abs(ph - psh) <= .15 * a: eq.append({"kind": "EQH", "t1": T[pshx], "p1": psh, "t2": T[j], "p2": ph})
            sh, shx, sh_b = ph, j, False
        if pl is not None:
            if psl is not None and abs(pl - psl) <= .15 * a: eq.append({"kind": "EQL", "t1": T[pslx], "p1": psl, "t2": T[j], "p2": pl})
            sl, slx, sl_b = pl, j, False
        eq = eq[-4:]
        if sh is not None and not sh_b and c > sh + TICK: sh_b = True; ms.append({"t1": T[shx], "t2": T[i], "price": sh, "up": True, "name": "CHoCH" if trend == -1 else "BOS"}); trend = 1
        if sl is not None and not sl_b and c < sl - TICK: sl_b = True; ms.append({"t1": T[slx], "t2": T[i], "price": sl, "up": False, "name": "CHoCH" if trend == 1 else "BOS"}); trend = -1
        ms = ms[-8:]
        if trend != was: flips[trend] = i
        # order blocks
        body = abs(c - o) / max(h - l, TICK); busy = V[i] >= 1.1 * sum(V[i - 19:i + 1]) / 20
        for d in (1, -1):
            if not (body >= .6 and h - l >= 1.2 * a and busy and (c > o and c > max(H[i - 10:i]) if d == 1 else c < o and c < min(L[i - 10:i]))): continue
            k = next((k for k in range(1, 7) if (C[i - k] < O[i - k] if d == 1 else C[i - k] > O[i - k])), 0)
            if k: obs.append({"top": H[i - k], "bottom": L[i - k], "d": d, "t": T[i - k], "held": 0, "in": False})
        if len(obs) > 4: obs.pop(0)
        for x in obs[::-1]:
            if (c < x["bottom"]) if x["d"] == 1 else (c > x["top"]): obs.remove(x); continue
            if (l <= x["top"] if x["d"] == 1 else h >= x["bottom"]): x["in"] = True
            if x["in"] and (c > x["top"] if x["d"] == 1 else c < x["bottom"]): x["held"] += 1; x["in"] = False
        # fair value gaps
        pb = abs(C[i - 1] - O[i - 1]) / max(H[i - 1] - L[i - 1], TICK)
        if l > H[i - 2] and l - H[i - 2] >= .5 * a and C[i - 1] > O[i - 1] and pb >= .6: gaps.append({"top": l, "bottom": H[i - 2], "d": 1, "i": i, "t": T[i - 2], "a": a, "used": False, "tb": 0})
        if h < L[i - 2] and L[i - 2] - h >= .5 * a and C[i - 1] < O[i - 1] and pb >= .6: gaps.append({"top": L[i - 2], "bottom": h, "d": -1, "i": i, "t": T[i - 2], "a": a, "used": False, "tb": 0})
        if len(gaps) > 4: gaps.pop(0)
        for f in gaps[::-1]:
            u = f["d"] == 1
            if (c < f["bottom"]) if u else (c > f["top"]): gaps.remove(f); continue
            stop = min(f["bottom"], sl if sl is not None else f["bottom"]) - pad if u else max(f["top"], sh if sh is not None else f["top"]) + pad
            bad = l <= f["bottom"] - pad if u else h >= f["top"] + pad; touch = l <= f["top"] - .05 * f["a"] if u else h >= f["bottom"] + .05 * f["a"]
            if bad or i > f["i"] + 40: f["used"] = True; f["tb"] = 0
            elif not f["used"] and not f["tb"] and i >= f["i"] + 2 and touch: f["tb"] = i
            if f["tb"] and i > f["tb"] + 6: f["used"] = True; f["tb"] = 0
            if f["tb"] and not f["used"] and base and not sig and (up and c > f["top"] if u else dn and c < f["bottom"]) and b == f["d"] and (cl if u else cs)[i - 1] >= 1:
                sig = [f["d"], stop, "FVG reclaim", 1]; f["used"] = True; f["tb"] = 0
        # fib pullback
        if ph is not None and trend and psl is not None and ph - psl >= 2 * a and c > e4[i] and pslx < j: g = ph - psl; fib = {"d": 1, "a": ph - .618 * g, "b": ph - .75 * g, "o": psl, "s": psl - pad, "i": i}
        if pl is not None and trend and psh is not None and psh - pl >= 2 * a and c < e4[i] and pshx < j: g = psh - pl; fib = {"d": -1, "a": pl + .618 * g, "b": pl + .75 * g, "o": psh, "s": psh + pad, "i": i}
        if fib["d"]:
            u = fib["d"] == 1
            if (l <= fib["o"] if u else h >= fib["o"]) or i - fib["i"] > 30: fib = {"d": 0}
            else:
                ta, tb = ((l <= fib[k] - .1 * a) if u else (h >= fib[k] + .1 * a) for k in "ab"); lv = fib["b"] if tb else fib["a"]
                if i > fib["i"] and (ta or tb) and (up and c > lv if u else dn and c < lv) and (cl if u else cs)[i - 1] >= 2 and base and b == fib["d"] and not sig:
                    sig = [fib["d"], fib["s"], "Fib 0.75" if tb else "Fib 0.618", 0]; fib = {"d": 0}
        # session ranges
        if ranges:
            if i and lday[i] != lday[i - 1]: R = {k: [None, None, False] for k in R}
            for k, on in (("asia", asia), ("lon", lon_or), ("ny", ny_or)):
                r = R[k]
                if on[i]: r[0] = max(h, r[0] or h); r[1] = min(l, r[1] or l)
                if i and on[i - 1] and not on[i] and r[0] is not None: r[2] = True
        ah, al, ar = R["asia"]
        # sweep, close back inside, then a break of the last few candles
        under = lambda x: x is not None and l < x - TICK and c > x
        over = lambda x: x is not None and h > x + TICK and c < x
        lo = under(pdl) or under(pw[1]) or (ar and under(al)) or (pl is None and under(sl)); hi = over(pdh) or over(pw[0]) or (ar and over(ah)) or (ph is None and over(sh))
        if lo and not hi: sw = {"d": 1, "i": i, "w": l, "b": max(H[i - 3:i])}
        elif hi and not lo: sw = {"d": -1, "i": i, "w": h, "b": min(L[i - 3:i])}
        if sw["d"] and (i - sw["i"] > 10 or (l < sw["w"] if sw["d"] == 1 else h > sw["w"])): sw = {"d": 0}
        if base and not sig and sw["d"] and i > sw["i"] and (up and c > sw["b"] if sw["d"] == 1 else dn and c < sw["b"]): sig = [sw["d"], sw["w"] - pad * sw["d"], "Liquidity sweep + MSS", 2]; sw = {"d": 0}
        # opening range break, then retest
        if not swing and ranges:
            key = 2 if ny[i] and R["ny"][2] else 1 if lon[i] and R["lon"][2] else 0
            if key != orb["key"] or (i and lday[i] != lday[i - 1]): orb = {"d": 0, "key": key}
            if key:
                rh, rl, _ = R["ny" if key == 2 else "lon"]
                if not orb["d"] and up and c > rh + .1 * a and C[i - 1] <= rh and b == 1: orb.update(d=1, i=i, lv=rh)
                elif not orb["d"] and dn and c < rl - .1 * a and C[i - 1] >= rl and b == -1: orb.update(d=-1, i=i, lv=rl)
                if orb["d"] and (i - orb["i"] > 10 or (c < orb["lv"] - .3 * a if orb["d"] == 1 else c > orb["lv"] + .3 * a)): orb["d"] = 0
                if orb["d"] and base and not sig and i > orb["i"] and b == orb["d"]:
                    u, lv = orb["d"] == 1, orb["lv"]
                    if (l <= lv + .15 * a and up and c > lv) if u else (h >= lv - .15 * a and dn and c < lv):
                        sig = [orb["d"], min(l, lv) - pad if u else max(h, lv) + pad, ("London" if key == 1 else "NY") + " ORB retest", 3]; orb["d"] = 0
        piv = (pdh + pdl + pdc) / 3 if pdh else None; wpiv = sum(pw) / 3 if pw[0] else None
        if swing and base and not sig and (X[i] or 0) >= 18 and piv and wpiv:
            near = lambda x: [q for q in (wvw[i], wpiv, piv) if abs(x - q) <= .6 * a]
            if b == 1 and dup[i] and c > wvw[i] and c > e3[i] and any(c > q for q in near(l)) and up and c > H[i - 1]: sig = [1, min(l, sl if sl is not None else l) - pad, "Swing trend pullback", 4]
            elif b == -1 and not dup[i] and c < wvw[i] and c < e3[i] and any(c < q for q in near(h)) and dn and c < L[i - 1]: sig = [-1, max(h, sh if sh is not None else h) + pad, "Swing trend pullback", 4]
        # trend rule, stop size, room to the next level
        high_tf = dup[i] + four[i]; note = "Outside trading session" if not hours else "Waiting for confirmed setup"
        if sig:
            d, liq = sig[0], sig[3] == 2
            tap = any(x["d"] == d and x["held"] >= 2 and (x["bottom"] <= h <= x["top"] + .5 * a if d == -1 else x["bottom"] - .5 * a <= l <= x["top"]) for x in obs)
            fine = tap or i - flips[d] <= 12; against = high_tf == 0 if d == 1 else high_tf == 2
            aligned = not swing or (dup[i] and b == 1 if d == 1 else not dup[i] and b == -1) or (liq and fine and b == d)
            if (against and not fine and not liq) or not aligned or (sig[1] >= c if d == 1 else sig[1] <= c): sig = None
        if sig:
            d = sig[0]; lo_r, hi_r = (.5 * a, 4 * a) if swing else (6., 10.); s = min(sig[1], c - lo_r) if d == 1 else max(sig[1], c + lo_r)
            s = math.floor(s / TICK + 1e-9) * TICK if d == 1 else math.ceil(s / TICK - 1e-9) * TICK; risk = abs(c - s)
            room = min((abs(x - c) for x in (pdh, pdl, pw[0], pw[1], pm[0], pm[1], sh, sl) if x is not None and (x > c if d == 1 else x < c)), default=1e10)
            note = "Structural stop too wide" if risk > hi_r else "Costs too high vs risk" if COST / risk > .2 else "Opposing liquidity too close" if room < risk else "Setup confirmed"
            sig = [d, s, sig[2], sig[3], risk] if note == "Setup confirmed" else None
        # the model trade it is following
        if trade and i > trade["i"]:
            d, e, t1, t2 = trade["d"], trade["entry"], trade["tp1"], trade["tp2"]; hit = lambda x: h >= x if d == 1 else l <= x; back = lambda x: l <= x if d == 1 else h >= x; res = None
            if back(e if trade["half"] else trade["stop"]): res = "TP1 + BE" if trade["half"] else "SL"
            else:
                new = hit(t1) and not trade["half"]
                if new: trade["half"] = True
                if new and back(e): res = "TP1 + BE"
                elif hit(t2) and trade["half"]: res = "TP2"
                elif T[i] - T[trade["i"]] > (14 * 86400 if swing else 12 * 3600): res = "Timeout"
            if res:
                rk = abs(e - trade["stop"]); mark = (c - e) * d / rk
                gross = {"SL": -1., "TP2": 1.5, "TP1 + BE": .5}.get(res, .5 + .5 * mark if trade["half"] else mark)
                trade.update(res=res, r=round(gross - COST / rk, 2), end=T[i]); closed.append(trade); trade = None
        opened = False
        if sig and not trade and i - last_call >= 5:
            d, s, tag, kind, rk = sig; opened = True; last_call = i
            trade = {"i": i, "t": T[i], "d": d, "entry": c, "stop": s, "tp1": c + d * rk, "tp2": c + 2 * d * rk, "tag": tag, "kind": kind, "half": False, "res": None, "r": None, "end": None}; trades.append(trade)
        # bigger supply and demand
        for name, feed in zones.items():
            Z = live[name]
            for z in feed.get(i, ()):
                if not any(q["d"] == z["d"] and z["top"] >= q["bottom"] and z["bottom"] <= q["top"] for q in Z): Z.append({**z, "t": T[i], "i": i, "tested": False, "tf": name})
            for z in Z[::-1]:
                if c < z["bottom"] if z["d"] == 1 else c > z["top"]: Z.remove(z)
                elif i > z["i"] + 1 and (l <= z["top"] if z["d"] == 1 else h >= z["bottom"]): z["tested"] = True
            del Z[:-6]
        if opened:
            d = trade["d"]; vb = c < C[i - 10] and vw[i] > vw[i - 10]; vs = c > C[i - 10] and vw[i] < vw[i - 10]
            score = (b == d) + (high_tf == (2 if d == 1 else 0)) + any(z["d"] == d and z["bottom"] - a <= c <= z["top"] + a for Z in live.values() for z in Z) + ((c > vw[i] or vb) if d == 1 else (c < vw[i] or vs)) + (COST / abs(c - trade["stop"]) <= .1)
            trade["grade"] = "A" if score >= 4 else "B" if score >= 3 else "C"

    c, a = C[-1], A[-1]; reach = max(12 * a, c * (.03 if swing else .012)); near = lambda x: x is not None and abs(x - c) <= reach; mid = lambda z: (z["top"] + z["bottom"]) / 2
    lines = [{**x, "kind": x["name"][1]} for x in levels.values() if near(x["price"])]
    add = lambda name, px, kind: near(px) and lines.append({"name": name, "price": px, "taken": False, "kind": kind, "from": T[max(0, n - 60)]})
    if piv and not swing: add("Daily P", piv, "P"); add("Daily R1", 2 * piv - pdl, "R"); add("Daily S1", 2 * piv - pdh, "S")
    if wpiv:
        add("Weekly P", wpiv, "P")
        if swing: add("Weekly R1", 2 * wpiv - pw[1], "R"); add("Weekly S1", 2 * wpiv - pw[0], "S")
    if ranges:
        for k, name in (("asia", "Asia"), ("lon", "London OR"), ("ny", "NY OR")):
            if R[k][2] and (k != "lon" or lon[-1] or not R["ny"][2]): add(name + " H", R[k][0], "O"); add(name + " L", R[k][1], "O")
    step = math.floor(c / 50) * 50; lines += [{"name": "Round", "price": float(x), "taken": False, "kind": "N", "from": T[max(0, n - 150)]} for x in (step, step + 50)]
    y = above_ema(list(y10), T); at = T[max(0, n - SHOW)]; r2 = lambda v: None if v is None else round(v, 2)
    today = c > next(O[i] for i in range(n) if days[i] == days[-1]); votes = dup[-1] + four[-1] + today; X1 = X[-1] or 0
    win, loss = sum(max(t["r"], 0) for t in closed), sum(max(-t["r"], 0) for t in closed); run = peak = drop = 0.
    for t in closed: run += t["r"]; peak = max(peak, run); drop = max(drop, peak - run)
    watch = "Sweep watch " + ("BUY" if sw["d"] == 1 else "SELL") + ", wait for the break" if sw["d"] else "Opening range: waiting for a retest" if orb["d"] else "Fib pullback watch" if fib["d"] else "Scanning gaps, liquidity and structure"
    keep = lambda t: {k: (r2(t[k]) if isinstance(t[k], float) else t[k]) for k in ("t", "d", "entry", "stop", "tp1", "tp2", "tag", "half", "res", "r", "end", "grade")}
    seen = set(); once = lambda z: (z["top"], z["bottom"], z["d"]) not in seen and not seen.add((z["top"], z["bottom"], z["d"]))          # one candle can start two blocks
    box = lambda z, label, strong=False, faint=False: {"t": max(z["t"], at), "top": r2(z["top"]), "bottom": r2(z["bottom"]), "d": z["d"], "label": label, "strong": strong, "faint": faint}
    by = [{"name": SETUPS[k], "n": len(g), "tp1": sum(t["half"] for t in g), "r": round(sum(t["r"] for t in g), 2)} for k in range(5) for g in [[t for t in closed if t["kind"] == k]] if g]
    return {
        "tf": tf, "digits": 2, "bars": [[int(r[0]), *(round(x, 2) for x in r[1:5])] for r in bars[-SHOW:]], "from": T[0],
        "ema21": [[T[i], r2(e2[i])] for i in range(max(20, n - SHOW), n)], "ema50": [[T[i], r2(e3[i])] for i in range(max(49, n - SHOW), n)] if swing else [], "ema200": [[T[i], r2(e4[i])] for i in range(max(199, n - SHOW), n)],
        "vwap": [[T[i], r2((wvw if swing else vw)[i])] for i in range(max(0, n - SHOW), n)],
        "boxes": [box(x, ("Strong order block" if x["held"] >= 2 else "Order block") + (f", held {x['held']}x" if x["held"] else ""), x["held"] >= 2) for x in obs[::-1] if near(mid(x)) and once(x)]
                 + [box(f, "Gap, tested" if f["used"] or f["tb"] else "Gap", faint=bool(f["used"] or f["tb"])) for f in gaps if near(mid(f))]
                 + [box(z, f"{z['tf']} {'demand' if z['d'] == 1 else 'supply'}{', tested' if z['tested'] else ''}", z["tf"] == "Daily" and not z["tested"], z["tested"]) for Z in live.values() for z in Z if near(mid(z))],
        "lines": [{**x, "price": r2(x["price"])} for x in lines], "marks": [x for x in ms if x["t2"] >= at], "equal": [x for x in eq if x["t2"] >= at], "trades": [keep(t) for t in trades[-6:]],
        "hours": [T[i] for i in range(max(0, n - SHOW), n) if not swing and (lon[i] or ny[i])],
        "panel": {"mode": mode, "regime": "Trending" if X1 >= 25 else "Ranging" if X1 < 18 else "In between", "trend": bias[-1], "daily": bool(dup[-1]), "four": bool(four[-1]), "today": bool(today), "votes": votes, "dollar": dol[-1], "y10": y[-1], "silver": sil[-1], "plat": pla[-1],
                  "vwap": "above" if c > (wvw if swing else vw)[-1] else "below", "now": None if trade else note if note != "Waiting for confirmed setup" else watch, "open": keep(trade) if trade else None},
        "stats": {"n": len(closed), "avg": round(run / len(closed), 2) if closed else None, "pf": round(win / loss, 2) if loss else None, "win": round(sum(t["r"] > 0 for t in closed) / len(closed), 3) if closed else None, "drop": round(drop, 2), "by": by},
        "swing": daily_watch(daily, ddays, days[0]), "at": T[-1] + tf * 60}


def _zone_feed(b, minutes, times):
    """4-hour and daily gaps and order blocks, given out on the first bar after the candle that made them had closed."""
    A, ends, out = atr(b), [r[0] + minutes * 60 for r in b], {}
    for k in range(3, len(b)):
        a = A[k]; i = bisect_right(times, ends[k] - 1)
        if a is None or i == 0 or i >= len(times): continue
        _, o1, h1, l1, c1 = b[k][:5]; _, o2, h2, l2, c2 = b[k - 1][:5]; h3, l3 = b[k - 2][2:4]; cap = .75 * a; got = []
        if l1 > h3 and l1 - h3 >= .25 * a: got.append((1, l1, max(h3, l1 - cap)))
        if h1 < l3 and l3 - h1 >= .25 * a: got.append((-1, min(l3, h1 + cap), h1))
        if c2 < o2 and c1 > o1 and c1 > h2 and c1 > h3 and c1 - o1 >= .9 * a: got.append((1, o2, max(c2, o2 - cap)))
        if c2 > o2 and c1 < o1 and c1 < l2 and c1 < l3 and o1 - c1 >= .9 * a: got.append((-1, min(c2, o2 + cap), o2))
        if got: out.setdefault(i, []).extend({"d": d, "top": t, "bottom": m} for d, t, m in got)
    return out


def daily_watch(d, ddays, start):
    """The 40-day breakout system, followed from the first bar on the chart as the indicator does."""
    if len(d) < 60: return None
    A, E, pos, stop = atr(d), ema([r[4] for r in d], 200), 0, None
    hi = lambda k, m: max(r[2] for r in d[k - m:k]); lo = lambda k, m: min(r[3] for r in d[k - m:k])
    for k in range(41, len(d)):
        if ddays[k] < start: continue
        c = d[k][4]
        if pos != 1 and c > hi(k, 40) and c > E[k]: pos, stop = 1, c - 3 * A[k]
        elif pos != -1 and c < lo(k, 40) and c < E[k]: pos, stop = -1, c + 3 * A[k]
        elif (pos == 1 and (c < lo(k, 20) or c < stop)) or (pos == -1 and (c > hi(k, 20) or c > stop)): pos, stop = 0, None
        elif pos == 1: stop = max(stop, c - 3 * A[k])
        elif pos == -1: stop = min(stop, c + 3 * A[k])
    m = len(d); return {"pos": pos, "stop": stop and round(stop, 2), "buy": round(hi(m, 40), 2), "sell": round(lo(m, 40), 2), "exit": round(lo(m, 20) if pos == 1 else hi(m, 20), 2) if pos else None}


# ── prices, only while someone has the map open ───────────────
GRAN = {5: "M5", 15: "M15", 60: "H1", 240: "H4", 1440: "D"}
DEPTH = {5: 12000, 15: 6000, 60: 5000, 240: 2500, 1440: 700}          # about two months of 5-minute candles
PAGE = 4500


class Map:
    def __init__(self, cfg): self.cfg, self.bars, self.got, self.out, self.locks, self.y10 = cfg, {}, {}, {}, {}, {}

    async def _load(self, client, code, tf, now):
        """Closed candles, topped up once a new one is due. New York days, the way gold charts are drawn."""
        from .sources import clean, parse_oanda_candles
        key, edge = (code, tf), int((now - 4) // (min(tf, 60) * 60))
        if self.got.get(key) == edge: return
        root, token, _ = self.cfg(); have = self.bars.get(key) or []
        need = max(3, min(DEPTH[tf], int((now - have[-1][0]) // (tf * 60)) + 3)) if have else DEPTH[tf]; rows, end = {x[0]: x for x in have}, None
        while need > 0:
            q = {"price": "M", "granularity": GRAN[tf], "count": min(need, PAGE), "alignmentTimezone": "America/New_York", "dailyAlignment": 17, **({"to": end} if end else {})}
            r = await client.get(f"{root}/instruments/{code}/candles", headers={"Authorization": "Bearer " + token}, params=q)
            r.raise_for_status(); new = clean(parse_oanda_candles(r.json()))
            if not new or (end and int(new[0][0]) >= int(end)): break
            rows.update({x[0]: x for x in new}); need -= PAGE; end = str(int(new[0][0]))
        self.bars[key] = [rows[t] for t in sorted(rows)][-DEPTH[tf]:]; self.got[key] = edge

    async def _yield(self, client, tf, now):
        """US 10-year yield from Yahoo: one arrow on the panel, so a failure only leaves it blank."""
        if now - self.y10.get(tf, (0,))[0] < 900: return
        self.y10[tf] = (now, self.y10.get(tf, (0, []))[1])
        try:
            r = await client.get("https://query1.finance.yahoo.com/v8/finance/chart/%5ETNX", params={"interval": {5: "5m", 15: "15m"}.get(tf, "60m"), "range": "1mo" if tf < 60 else "6mo"}, headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
            r.raise_for_status(); x = r.json()["chart"]["result"][0]; self.y10[tf] = (now, [(t, v, v, v, v, 0) for t, v in zip(x["timestamp"], x["indicators"]["quote"][0]["close"]) if v is not None])
        except Exception: pass

    async def view(self, tf, now=None):
        now = now or time.time(); tf = tf if tf in TFS else 5
        if not self.cfg(): return None
        async with self.locks.setdefault(tf, asyncio.Lock()):
            edge = int((now - 4) // 300) if tf == 5 else int((now - 4) // 900)
            if self.out.get(tf, (None,))[0] == edge: return self.out[tf][1]
            fx = {s: s[:3] + "_" + s[3:] for s in WEIGHTS}; want = [("XAU_USD", t) for t in {tf, 60, 240, 1440}] + [(c, tf) for c in ("XAG_USD", "XPT_USD", *fx.values())]; gate = asyncio.Semaphore(6)
            async with httpx.AsyncClient(timeout=20) as client:
                async def one(c, t):
                    async with gate: await self._load(client, c, t, now)
                res = await asyncio.gather(*(one(*w) for w in want), return_exceptions=True); await self._yield(client, tf, now)
            bad = [w for w, r in zip(want, res) if isinstance(r, Exception)]
            if any(c == "XAU_USD" and not self.bars.get((c, t)) for c, t in want): return None
            g = lambda c, t=tf: self.bars.get((c, t)) or []
            out = await asyncio.to_thread(compute, g("XAU_USD"), tf, g("XAU_USD", 60), g("XAU_USD", 240), g("XAU_USD", 1440), g("XAG_USD"), g("XPT_USD"), dollar_index({s: g(c) for s, c in fx.items()}), self.y10.get(tf, (0, []))[1])
            if out and not bad: self.out[tf] = (edge, out)              # a missed download is tried again on the next look
            return out
