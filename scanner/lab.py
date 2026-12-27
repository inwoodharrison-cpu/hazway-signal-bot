"""The Strategy Lab: tests thousands of versions of well-known strategies on every market group and keeps only what holds up.

How it avoids fooling itself:
  * A strategy is judged on a whole market group (all FX crosses, all indices...), never on the one market where it got lucky.
  * PASSED needs 100+ trades spread over at least 5 years, a t-score of 3.5 or more measured across months, profit in at least 70% of the years, and a net profit
    over the last five years, using all history before that moment. With thousands of strategies tried, some look great by luck, so the bar is far above the usual 2.
  * A strategy cannot go live without that five-year profit. Missing years are a no. The live gates in book.py enforce the same rule.
  * Its neighbours have to work too: the same idea with other settings and exits is half of every strategy's score.
  * A strategy that failed on older years than the Lab can see is never passed, however good it looks since (HELD).
  * ON TRIAL is the best of the rest (score 1.5+). They trade on demo and paper only, to gather evidence.
  * The picking itself was marked on quarters it had not seen (tools/lab_longrun.py). A first version that looked at only three years
    failed that exam and was thrown away (tools/lab_study.py).
  * Costs are the real hourly bid/ask spread or a retail floor, whichever is dearer, plus slippage and overnight financing.
  * Entries are at the next bar's open. If a bar touches both stop and target, it counts as the stop. Gaps through the stop fill worse.

The live bot and the studies run this same code.
"""
import math
import statistics
import zlib

import numpy as np

try:
    from numba import njit
except ImportError:                                     # slower, same answers
    def njit(*a, **k): return a[0] if a and callable(a[0]) else (lambda f: f)

HOUR, DAY, YEAR = 3600, 86400, 31557600
FLOOR = {"FX MAJORS": .00010, "FX CROSSES": .00018, "METALS": .00009, "INDICES": .00012, "ENERGY": .0007, "CRYPTO": .0010, "BONDS & SOFTS": .0008}     # retail spread, share of price
FINANCE = {"FX MAJORS": .015, "FX CROSSES": .02, "METALS": .04, "INDICES": .04, "ENERGY": .05, "CRYPTO": .15, "BONDS & SOFTS": .04}                      # a year, charged both ways
SLIP = .25                                              # extra cost per side, as a share of the spread
TFS = {60: "H1", 240: "H4", 1440: "D1"}
EXITS = {"quick": (1.5, 1.0, 24), "swing": (2.0, 2.0, 60), "runner": (3.0, 3.0, 150), "timed": (3.0, 5.0, 10)}          # stop in ATRs, target in R, most bars held
FAMILIES = {"Breakout": (20, 55, 100), "Breakout retest": (20, 50), "Trend pullback": (100, 200), "Dip in a trend": (5, 10), "Stretch fade": (2.0, 2.5),
            "Momentum": (24, 120), "Liquidity sweep": (20, 50), "Squeeze break": (20,), "London range break": (7,), "London range fade": (7,), "New York range break": (13,),
            "Supertrend": (2, 3), "MACD cross": (200,), "Golden cross": (50, 100), "Ichimoku cloud break": (26,), "Keltner break": (20, 50), "ADX trend": (20, 30),
            "Double sevens": (7,), "Bar strength dip": (.1, .2), "Inside bar break": (100,), "Engulfing": (100,), "Fair value gap": (100,), "Turn of the month": (1,), "Overnight hold": (20,)}
# Where each idea comes from. None were invented here.
SOURCE = {"Breakout": "Donchian channels, the Turtle traders", "Breakout retest": "Classic support-turned-resistance retest", "Trend pullback": "Moving average pullback in a trend",
          "Dip in a trend": "Larry Connors, RSI-2", "Stretch fade": "Bollinger Bands mean reversion", "Momentum": "Time-series momentum, Moskowitz, Ooi and Pedersen (2012)",
          "Liquidity sweep": "Turtle Soup, Linda Raschke; also called a stop hunt", "Squeeze break": "Bollinger squeeze, John Bollinger", "London range break": "Asian range breakout at the London open",
          "London range fade": "False break of the Asian range", "New York range break": "Morning range breakout at the New York open", "Supertrend": "Supertrend, Olivier Seban",
          "MACD cross": "MACD, Gerald Appel, with a 200 average filter", "Golden cross": "50/200 moving average cross", "Ichimoku cloud break": "Ichimoku, Goichi Hosoda",
          "Keltner break": "Keltner channel breakout", "ADX trend": "ADX and DI cross, Welles Wilder", "Double sevens": "Larry Connors, Double Sevens", "Bar strength dip": "Internal Bar Strength mean reversion",
          "Inside bar break": "Inside bar breakout with the trend", "Engulfing": "Engulfing candle with the trend", "Fair value gap": "Three-candle gap retest, ICT style",
          "Turn of the month": "Turn-of-the-month effect, Lakonishok and Smidt (1988)", "Overnight hold": "Overnight return effect in stock indices"}
ABOUT = {"Breakout": "Buys a new high, sells a new low.", "Breakout retest": "Waits for the broken level to be tested and hold.", "Trend pullback": "Joins a trend when price dips to its average.",
         "Dip in a trend": "Buys a very short, sharp dip while the bigger trend is up.", "Stretch fade": "Waits until price is stretched far from its 20-bar average, then trades the snap back.",
         "Momentum": "Buys what has been rising, sells what has been falling.", "Liquidity sweep": "Trades the snap back after a spike through an old high or low.", "Squeeze break": "Trades the break after a very quiet spell.",
         "London range break": "Trades the break of the overnight range at the London open.", "London range fade": "Trades against that break.", "New York range break": "Trades the break of the morning range in New York.",
         "Supertrend": "Follows the Supertrend line when it flips.", "MACD cross": "Follows MACD crosses in the direction of the trend.", "Golden cross": "Follows the medium average crossing the 200.",
         "Ichimoku cloud break": "Trades a close through the cloud.", "Keltner break": "Trades a strong push out of the channel.", "ADX trend": "Joins a move once trend strength is confirmed.",
         "Double sevens": "Buys a seven-bar low in an uptrend.", "Bar strength dip": "Buys a weak close in an uptrend.", "Inside bar break": "Trades the break of a pause bar with the trend.",
         "Engulfing": "Trades an engulfing candle with the trend.", "Fair value gap": "Enters when price returns to a fast three-candle gap.", "Turn of the month": "Buys at the end of the month.", "Overnight hold": "Buys late in the day and holds."}
SIDES = ("both", "long")
SHORT = {"need_t": 3.0, "min_n": 60, "steady": 1.0, "years": 3, "min_years": 3}         # first attempt, kept for the record: failed on unseen quarters
LONG = {"need_t": 3.5, "min_n": 100, "steady": .7, "years": None, "min_years": 5}       # what the live Lab uses
FIVE_YEAR_MONTHS = 60                                                                 # last five years of the month table; live money is refused without this
TRIAL_T, MAX_PICKS = 1.5, 14
HELD = {("INDICES", "Stretch fade"): "Lost money on 1999 to 2014 (588 trades, -0.10R each), before the years it was picked on. Not cleared for real money."}     # tools/new_ideas.py
RULE = 3                                                # goes up when the picking rule changes, so picks saved under an old rule are not kept


# ── indicators ────────────────────────────────────────────────
@njit(cache=True)
def _roll(x, n, hi):
    out = np.full(len(x), np.nan)
    for i in range(n, len(x)):
        m = x[i - n]
        for k in range(i - n + 1, i):
            if (x[k] > m) == hi and x[k] != m: m = x[k]
        out[i] = m
    return out                                          # extreme of the n bars BEFORE bar i


def sma(x, n):
    c = np.cumsum(np.r_[0.0, x]); out = np.full(len(x), np.nan); out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


@njit(cache=True)
def _ema(x, a):
    out = np.empty(len(x)); e = x[0]
    for i in range(len(x)):
        e += a * (x[i] - e); out[i] = e
    return out


def atr(h, l, c, n=14):
    p = np.r_[c[0], c[:-1]]
    return _ema(np.maximum(h - l, np.maximum(np.abs(h - p), np.abs(l - p))), 1 / n)


def shift(x, k=1):
    return np.r_[np.full(k, np.nan), x[:-k]]


@njit(cache=True)
def _retest(h, l, c, a, level_hi, level_lo, wait):
    """Close through the level, then a dip back to it that holds, within `wait` bars."""
    n = len(c); out = np.zeros(n, np.int8); up = dn = np.nan; u0 = d0 = -10**9
    for i in range(1, n):
        if not np.isnan(up):
            if i - u0 > wait or c[i] < up - .5 * a[i]: up = np.nan
            elif l[i] <= up + .25 * a[i] and c[i] > up: out[i] = 1; up = np.nan
        if not np.isnan(dn):
            if i - d0 > wait or c[i] > dn + .5 * a[i]: dn = np.nan
            elif h[i] >= dn - .25 * a[i] and c[i] < dn: out[i] = -1; dn = np.nan
        if c[i] > level_hi[i] and c[i - 1] <= level_hi[i]: up = level_hi[i]; u0 = i
        if c[i] < level_lo[i] and c[i - 1] >= level_lo[i]: dn = level_lo[i]; d0 = i
    return out


@njit(cache=True)
def _supertrend(h, l, c, a, k):
    n = len(c); out = np.zeros(n, np.int8); up = dn = np.nan; d = 0
    for i in range(1, n):
        m = (h[i] + l[i]) / 2; u, v = m - k * a[i], m + k * a[i]
        up = u if np.isnan(up) or c[i - 1] < up else max(up, u); dn = v if np.isnan(dn) or c[i - 1] > dn else min(dn, v)
        q = 1 if c[i] > dn else -1 if c[i] < up else d
        if q != d and d != 0: out[i] = q
        if q != d:
            if q > 0: up = u
            else: dn = v
        d = q
    return out


@njit(cache=True)
def _fvg(o, h, l, c, a, m):
    """A three-candle gap in the trend's direction, bought or sold on the first dip into it that holds (within 30 bars)."""
    n = len(c); out = np.zeros(n, np.int8); lo = hi = np.nan; at = 0; side = 0
    for i in range(2, n):
        if side != 0:
            if i - at > 30 or (side > 0 and c[i] < lo) or (side < 0 and c[i] > hi): side = 0
            elif side > 0 and l[i] <= hi and c[i] > o[i]: out[i] = 1; side = 0
            elif side < 0 and h[i] >= lo and c[i] < o[i]: out[i] = -1; side = 0
        if l[i] - h[i - 2] > .3 * a[i] and c[i] > m[i]: side = 1; lo = h[i - 2]; hi = l[i]; at = i
        elif l[i - 2] - h[i] > .3 * a[i] and c[i] < m[i]: side = -1; lo = h[i]; hi = l[i - 2]; at = i
    return out


@njit(cache=True)
def _range_break(t, h, l, c, end, last, fade):
    """The range from midnight to `end` o'clock UTC, then the first hourly close outside it before `last`."""
    n = len(c); out = np.zeros(n, np.int8); day = -1; hi = -1e18; lo = 1e18; cnt = 0; done = False
    for i in range(n):
        d = t[i] // 86400; hr = (t[i] % 86400) // 3600
        if d != day: day = d; hi = -1e18; lo = 1e18; cnt = 0; done = False
        if hr < end: hi = max(hi, h[i]); lo = min(lo, l[i]); cnt += 1
        elif hr < last and not done and cnt >= end - 2:
            if c[i] > hi: out[i] = -1 if fade else 1; done = True
            elif c[i] < lo: out[i] = 1 if fade else -1; done = True
    return out


def signals(b, family, p, tf):
    """+1 / -1 / 0 on each closed bar. b: dict of arrays t,o,h,l,c."""
    t, o, h, l, c = (b[k] for k in "tohlc"); a = b["atr"]; s = np.zeros(len(c), np.int8)
    if family.startswith("W:"):                         # one the strategy writer made up
        from . import writer
        return writer.signals(b, family, p)
    if len(c) < 260: return s
    with np.errstate(invalid="ignore", divide="ignore"):
        if family == "Breakout":
            H, L = _roll(h, p, True), _roll(l, p, False); q = shift(c)
            s[(c > H) & (q <= H)] = 1; s[(c < L) & (q >= L)] = -1
        elif family == "Breakout retest": s = _retest(h, l, c, a, _roll(h, p, True), _roll(l, p, False), 24)
        elif family == "Trend pullback":
            m, f, e = sma(c, p), sma(c, p // 2), _ema(c, 2 / 21)
            s[(c > m) & (f > m) & (l <= e) & (c > e) & (c > o)] = 1; s[(c < m) & (f < m) & (h >= e) & (c < e) & (c < o)] = -1
        elif family == "Dip in a trend":
            d = np.diff(c, prepend=c[0]); u, v = _ema(np.maximum(d, 0), .5), _ema(np.maximum(-d, 0), .5); rsi = 100 * u / (u + v); m = sma(c, 200)
            s[(rsi < p) & (c > m)] = 1; s[(rsi > 100 - p) & (c < m)] = -1
        elif family == "Stretch fade":
            m = sma(c, 20); sd = np.sqrt(np.maximum(sma(c * c, 20) - m * m, 1e-18)); z = (c - m) / sd; q = shift(z)
            s[(z < -p) & (q >= -p)] = 1; s[(z > p) & (q <= p)] = -1
        elif family == "Momentum":
            r = (c - shift(c, p)) / (a * math.sqrt(p)); span = t // (tf * 60 * max(1, p // 2)); every = np.r_[False, span[1:] != span[:-1]]      # by the calendar, so it never depends on how much history is loaded
            s[(r > .6) & every] = 1; s[(r < -.6) & every] = -1
        elif family == "Liquidity sweep":
            H, L = _roll(h, p, True), _roll(l, p, False)
            s[(l < L - .1 * a) & (c > L) & (c > o)] = 1; s[(h > H + .1 * a) & (c < H) & (c < o)] = -1
        elif family == "Squeeze break":
            m = sma(c, p); sd = np.sqrt(np.maximum(sma(c * c, p) - m * m, 1e-18)) / a; tight = shift(sd) <= 1.1 * _roll(sd, 100, False)
            H, L = _roll(h, p, True), _roll(l, p, False); s[tight & (c > H)] = 1; s[tight & (c < L)] = -1
        elif family == "Supertrend": s = _supertrend(h, l, c, a, float(p))
        elif family == "MACD cross":
            d = _ema(c, 2 / 13) - _ema(c, 2 / 27); x = d - _ema(d, .2); q = shift(x); m = sma(c, p)
            s[(x > 0) & (q <= 0) & (c > m)] = 1; s[(x < 0) & (q >= 0) & (c < m)] = -1
        elif family == "Golden cross":
            x = sma(c, p) - sma(c, 200); q = shift(x); s[(x > 0) & (q <= 0)] = 1; s[(x < 0) & (q >= 0)] = -1
        elif family == "Ichimoku cloud break":
            mid = lambda k: (_roll(h, k, True) + _roll(l, k, False)) / 2
            A, B = shift((mid(9) + mid(26)) / 2, p), shift(mid(52), p); top, bot = np.maximum(A, B), np.minimum(A, B); q = shift(c)
            s[(c > top) & (q <= shift(top)) & (mid(9) > mid(26))] = 1; s[(c < bot) & (q >= shift(bot)) & (mid(9) < mid(26))] = -1
        elif family == "Keltner break":
            m = _ema(c, 2 / (p + 1)); z = (c - m) / a; q = shift(z); s[(z > 2) & (q <= 2)] = 1; s[(z < -2) & (q >= -2)] = -1
        elif family == "ADX trend":
            u, d = np.diff(h, prepend=h[0]), -np.diff(l, prepend=l[0]); P, M = _ema(np.where((u > d) & (u > 0), u, 0.0), 1 / 14) / a, _ema(np.where((d > u) & (d > 0), d, 0.0), 1 / 14) / a
            x = _ema(100 * np.abs(P - M) / np.maximum(P + M, 1e-12), 1 / 14); g = P - M; q = shift(g); s[(g > 0) & (q <= 0) & (x > p)] = 1; s[(g < 0) & (q >= 0) & (x > p)] = -1
        elif family == "Double sevens":
            m = sma(c, 200); s[(c > m) & (c < _roll(c, p, False))] = 1; s[(c < m) & (c > _roll(c, p, True))] = -1
        elif family == "Bar strength dip":
            m = sma(c, 200); x = (c - l) / np.maximum(h - l, 1e-12); big = h - l > .5 * a; s[(x < p) & (c > m) & big] = 1; s[(x > 1 - p) & (c < m) & big] = -1
        elif family == "Inside bar break":
            m = sma(c, p); ins = (shift(h) < shift(h, 2)) & (shift(l) > shift(l, 2)); s[ins & (c > shift(h, 2)) & (c > m)] = 1; s[ins & (c < shift(l, 2)) & (c < m)] = -1
        elif family == "Engulfing":
            m = sma(c, p); O, C = shift(o), shift(c); s[(C < O) & (c > O) & (o <= C) & (c > m) & (c - o > .5 * a)] = 1; s[(C > O) & (c < O) & (o >= C) & (c < m) & (o - c > .5 * a)] = -1
        elif family == "Fair value gap": s = _fvg(o, h, l, c, a, np.nan_to_num(sma(c, p), nan=c[0]))
        elif family == "Turn of the month":
            if tf == 1440:                              # the last weekday of the month: known in advance from the calendar, not from the data
                D = t.astype("datetime64[s]").astype("datetime64[D]"); s[np.is_busday(D) & (np.busday_offset(D, 1, roll="forward").astype("datetime64[M]") != D.astype("datetime64[M]"))] = 1
        elif family == "Overnight hold":
            if tf == 60: s[(t % DAY) // HOUR == p] = 1
        elif tf == 60: s = _range_break(t, h, l, c, p, p + 5, family.endswith("fade"))
    return s


@njit(cache=True)
def _one(i, d, t, o, h, l, c, a, sp, stop_atr, target_r, hold, fin):
    """One trade from a signal on bar i. Returns (exit bar, R, entry, exit, how: 1 target, -1 stop, 0 time); exit bar -1 = still open when the data ends."""
    n = len(c); cost = sp[i + 1] * (.5 + SLIP); e = o[i + 1] + d * cost; risk = stop_atr * a[i]
    stop, targ = e - d * risk, e + d * target_r * risk; x = np.nan; j = i + 1; how = 0
    while j < n and j <= i + hold:
        half = sp[j] * .5; worst = (l[j] if d > 0 else h[j]) - d * half; best = (h[j] if d > 0 else l[j]) - d * half; op = o[j] - d * half
        if d * (worst - stop) <= 0:
            x = op if j > i + 1 and d * (op - stop) < 0 else stop
            x -= d * SLIP * sp[j]; how = -1; break
        if d * (best - targ) >= 0: x = targ; how = 1; break
        j += 1
    if np.isnan(x):
        if j >= n: return -1, 0.0, e, 0.0, 0
        x = o[j] - d * sp[j] * (.5 + SLIP)
    return j, (d * (x - e) - fin * e * (t[j] - t[i + 1]) / 31557600) / risk, e, x, how


@njit(cache=True)
def _sim(t, o, h, l, c, a, sp, s, stop_atr, target_r, hold, long_only, fin):
    """One trade at a time. Returns rows of (entry time, exit time, R)."""
    n = len(c); out = np.empty((n // 2 + 2, 3)); k = 0; i = 220
    while i < n - 1:
        d = s[i]
        if d == 0 or (long_only and d < 0) or not a[i] > 0: i += 1; continue
        j, r, e, x, how = _one(i, d, t, o, h, l, c, a, sp, stop_atr, target_r, hold, fin)
        if j < 0: break
        out[k, 0] = t[i + 1]; out[k, 1] = t[j]; out[k, 2] = r; k += 1; i = max(j, i + 1)
    return out[:k]


@njit(cache=True)
def _calls(t, o, h, l, c, a, sp, s, stop_atr, target_r, hold, long_only, fin):
    """Every signal as its own trade: (entry time, exit time, R, side, entry, exit, how, spread as a share of the stop). The trade book decides which it could take."""
    n = len(c); out = np.empty((n, 8)); k = 0
    for i in range(220, n - 1):
        d = s[i]
        if d == 0 or (long_only and d < 0) or not a[i] > 0: continue
        j, r, e, x, how = _one(i, d, t, o, h, l, c, a, sp, stop_atr, target_r, hold, fin)
        if j < 0: continue
        out[k, 0] = t[i + 1]; out[k, 1] = t[j]; out[k, 2] = r; out[k, 3] = d; out[k, 4] = e; out[k, 5] = x; out[k, 6] = how; out[k, 7] = sp[i + 1] / (stop_atr * a[i]); k += 1
    return out[:k]


# ── bars ──────────────────────────────────────────────────────
def frames(rows, spread, group):
    """rows: hourly (t,o,h,l,c) mid prices, spread per bar. Gives H1, H4 and D1 with a cost column."""
    x = np.asarray(rows, float); sp = np.maximum(np.asarray(spread, float), FLOOR[group] * x[:, 4]); out = {}
    for tf in TFS:
        if tf == 60: t, o, h, l, c, s = x[:, 0].astype(np.int64), x[:, 1], x[:, 2], x[:, 3], x[:, 4], sp
        else:
            key = x[:, 0].astype(np.int64) // (tf * 60); at = np.flatnonzero(np.r_[True, key[1:] != key[:-1]]); end = np.r_[at[1:], len(x)] - 1
            t, o, h, l, c, s = key[at] * tf * 60, x[at, 1], np.maximum.reduceat(x[:, 2], at), np.minimum.reduceat(x[:, 3], at), x[end, 4], sp[at]
        out[tf] = {"t": t, "o": o.copy(), "h": h.copy(), "l": l.copy(), "c": c.copy(), "sp": s.copy()}
        out[tf]["atr"] = atr(out[tf]["h"], out[tf]["l"], out[tf]["c"])
    return out


def specs(groups):
    return [(g, f, p, tf, x, sd) for g in groups for f, ps in FAMILIES.items() for p in ps for tf in TFS if tf == 60 or "range" not in f
            for x in EXITS for sd in SIDES]


def name(s):
    if s[1].startswith("W:"): return f"Written {zlib.crc32(sid(s).encode()) % 0xfffff:05x} · {TFS[s[3]]} · {s[4]}" + (" · longs" if s[5] == "long" else "")
    return f"{s[1]} {s[2]:g} · {TFS[s[3]]} · {s[4]}" + (" · longs" if s[5] == "long" else "")
def sid(s): return "|".join(map(str, s))


def test_market(fr, group):
    """Every strategy on one market. {spec: rows}"""
    out = {}
    for tf, b in fr.items():
        for f, ps in FAMILIES.items():
            if tf != 60 and "range" in f: continue
            for p in ps:
                s = signals(b, f, p, tf)
                for x, (k, r, hold) in EXITS.items():
                    for sd in SIDES: out[(group, f, p, tf, x, sd)] = _sim(*(b[q] for q in ("t", "o", "h", "l", "c", "atr", "sp")), s, k, r, hold, sd == "long", FINANCE[group])
    return out


def calls(fr, s):
    """Every signal one strategy gave on one market, with how each would have ended. For the results history."""
    b = fr[s[3]]; k, r, hold = EXITS[s[4]]
    return _calls(*(b[q] for q in ("t", "o", "h", "l", "c", "atr", "sp")), signals(b, s[1], s[2], s[3]), k, r, hold, s[5] == "long", FINANCE[s[0]])


# ── judging ───────────────────────────────────────────────────
def months(tr, now, start):
    """(trades, total R) in each month from `start` to `now`. All that judging needs, and small enough to add up over 120 markets."""
    M = max(1, round((now - start) / (YEAR / 12))); x = tr[(tr[:, 0] >= start) & (tr[:, 1] < now)]; m = np.minimum(((x[:, 1] - start) // (YEAR / 12)).astype(np.int64), M - 1)
    return np.array([np.bincount(m, minlength=M), np.bincount(m, x[:, 2], M)])


def five_year(mm):
    """Last five years of the month table must exist, have trades in each of those years, and finish above zero after costs.

    Missing history is a no, not a pass. This is the live-money bar; Lab `passed` and the gates both use it.
    """
    if mm is None or getattr(mm, "ndim", 0) != 2 or mm.shape[1] < FIVE_YEAR_MONTHS:
        return {"ok": False, "r": None, "n": 0, "years": 0, "why": "less than five years of history"}
    last = mm[:, -FIVE_YEAR_MONTHS:]
    n, r = int(last[0].sum()), float(last[1].sum())
    yrs = [last[1][k:k + 12].sum() for k in range(0, FIVE_YEAR_MONTHS, 12) if last[0][k:k + 12].sum()]
    if len(yrs) < 5:
        return {"ok": False, "r": round(r, 3), "n": n, "years": len(yrs), "why": "trades in fewer than five of the last five years"}
    if r <= 0:
        return {"ok": False, "r": round(r, 3), "n": n, "years": len(yrs), "why": "not profitable over the last five years"}
    return {"ok": True, "r": round(r, 3), "n": n, "years": len(yrs), "why": None}


def five_year_from_years(years, last_year):
    """Same rule from calendar-year buckets [{y, r, n}, ...]. Used by the sweep when the month table is not in hand."""
    by = {int(x["y"]): x for x in (years or [])}
    have = [by[y] for y in range(int(last_year) - 4, int(last_year) + 1) if y in by and (by[y].get("n") or 0)]
    r = sum(float(x["r"]) for x in have); n = sum(int(x["n"]) for x in have)
    if len(have) < 5:
        return {"ok": False, "r": round(r, 3), "n": n, "years": len(have), "why": "trades in fewer than five of the last five years"}
    if r <= 0:
        return {"ok": False, "r": round(r, 3), "n": n, "years": len(have), "why": "not profitable over the last five years"}
    return {"ok": True, "r": round(r, 3), "n": n, "years": len(have), "why": None}


def grade(mm, rule=LONG):
    """Average, error measured across months (trades close together move together), t-score, and whether enough years made money."""
    n, M = mm[0].sum(), mm.shape[1]
    if n < rule["min_n"] or M < 13: return None
    avg = mm[1].sum() / n; by = mm[1] - avg * mm[0]; se = math.sqrt((by ** 2).sum() * M / (M - 1)) / n
    yrs = [mm[1][k:k + 12].sum() for k in range(0, M, 12) if mm[0][k:k + 12].sum()]
    if len(yrs) < rule["min_years"]: return None                    # a year or two of a new market is a mood, not a record
    fy = five_year(mm)
    return {"n": int(n), "avg": float(avg), "t": float(avg / se) if se > 0 else 0.0, "steady": sum(y > 0 for y in yrs) >= rule["steady"] * len(yrs), "five_year": fy}


def choose(book, rule=LONG, trial=False):
    """book: {spec: months}. One version of each idea in each group, strongest first. trial=True adds the runners-up, marked.

    A version is only as good as its neighbours. Its score is half its own t-score and half the average t-score of the same idea with
    other settings and exits, so one lucky setting surrounded by losers can't win (tools/lab_improve.py is the test of this)."""
    G = {s: g for s, g in ((s, grade(mm, rule)) for s, mm in book.items()) if g}; near = {}
    for s, g in G.items(): near.setdefault((s[0], s[1], s[3], s[5]), []).append(g["t"])
    best = {}
    for s, g in G.items():
        around = near[(s[0], s[1], s[3], s[5])]; g["score"] = .5 * g["t"] + .5 * sum(around) / len(around)
        if g["avg"] <= 0: continue
        g["passed"] = bool(g["t"] >= rule["need_t"] and g["steady"] and g["score"] >= TRIAL_T and s[:2] not in HELD and g["five_year"]["ok"])
        if (g["passed"] or (trial and g["score"] >= TRIAL_T)) and (g["passed"], g["score"]) > best.get(s[:2], ((False, 0),))[0]: best[s[:2]] = ((g["passed"], g["score"]), s, g)
    return [(s, g) for _, s, g in sorted(best.values(), key=lambda v: (-v[0][0], -v[0][1]))[:MAX_PICKS]]


def luck_bar(tries):
    """The t-score the best of `tries` worthless strategies would be expected to reach by luck alone (Bailey and Lopez de Prado, the Deflated Sharpe
    Ratio). It counts every version as a separate try, which is stricter than need be: many versions are close cousins."""
    if tries < 2: return 0.0
    z = statistics.NormalDist().inv_cdf; return round(.4227843351 * z(1 - 1 / tries) + .5772156649 * z(1 - 1 / (tries * math.e)), 2)


def cut(mm, now, start):
    """A table from months() made up to a later date, shortened to what was known at `now`. Only exact when both fall on month steps from `start`."""
    return mm[:, :max(1, round((now - start) / (YEAR / 12)))]


def pick(pool, now, start, rule=LONG, trial=False):
    return choose({s: months(tr, now, start) for s, tr in pool.items()}, rule, trial)


def pool_up(tests):
    """[{spec: rows}] from many markets -> {spec: all rows, oldest first}"""
    out = {}
    for one in tests:
        for s, r in one.items(): out.setdefault(s, []).append(r)
    return {s: (lambda x: x[np.argsort(x[:, 0], kind="stable")])(np.concatenate(v)) for s, v in out.items()}


def walk(pool, first, last, start, rule=LONG, step=YEAR / 4):
    """The honest record: every quarter pick on the past, trade the next quarter unseen."""
    unseen, log, t = [], [], first
    while t < last:
        chosen = pick(pool, t, t - rule["years"] * YEAR if rule["years"] else start, rule)
        for s, _ in chosen:
            x = pool[s]; unseen += [(a, b, r, s) for a, b, r in x[(x[:, 0] >= t) & (x[:, 0] < min(t + step, last))]]
        log.append((t, [s for s, _ in chosen])); t += step
    return unseen, log


def record(unseen):
    if not unseen: return {"n": 0, "win": None, "avg": None, "se": None, "t": None, "total": 0.0, "dd": 0.0}
    x = np.array([(a, b, r) for a, b, r, _ in unseen]); x = x[np.argsort(x[:, 1])]; r = x[:, 2]; m = (x[:, 1] // (YEAR / 12)).astype(np.int64); m -= m.min()
    by = np.bincount(m, r - r.mean()); se = math.sqrt((by ** 2).sum() * len(by) / max(1, len(by) - 1)) / len(r); cum = np.r_[0, np.cumsum(r)]
    return {"n": len(r), "win": round(float((r > 0).mean()), 3), "avg": round(float(r.mean()), 4), "se": round(se, 4), "t": round(float(r.mean() / se), 2) if se else 0.0,
            "total": round(float(r.sum()), 1), "dd": round(float((np.maximum.accumulate(cum) - cum).max()), 1)}


def live_signal(b, s):
    """Did strategy `s` fire on the newest closed bar? Returns side and distances for a trade plan, or None."""
    g, f, p, tf, x, sd = s; v = signals(b, f, p, tf)[-1]; k, r, hold = EXITS[x]
    if v == 0 or (sd == "long" and v < 0) or not b["atr"][-1] > 0: return None
    return {"side": "BUY" if v > 0 else "SELL", "risk": float(k * b["atr"][-1]), "rr": r, "hold": hold * tf * 60, "bar": int(b["t"][-1])}


def capped_hold(hold, now, group=None, always_open=False, sym=None):
    """Lab hold in seconds, shortened so a non-crypto trade cannot run past Friday 20:30 UK."""
    from . import book as B
    return B.cap_hold(hold, now, always_open=always_open or group == "CRYPTO", group=group, sym=sym)


REGIME_LOOKBACK = 24
REGIME_NEED = 20


def regime_at(b, i):
    """trending / ranging / volatile at bar i, using the same labels as desk.regime."""
    if b is None or i is None or i < REGIME_LOOKBACK: return "unknown"
    atr = float(b["atr"][i]) if b["atr"][i] == b["atr"][i] else 0.0
    if atr <= 0: return "unknown"
    window = b["c"][i - REGIME_LOOKBACK + 1:i + 1]
    path = (window - window[0]) / atr
    span = float(np.max(path) - np.min(path))
    signed = np.diff(window)
    denom = float(np.abs(signed).sum())
    trend = abs(float(signed.sum()) / denom) if denom else 0.0
    if span >= 2.4: return "volatile"
    if trend >= 0.35: return "trending"
    return "ranging"


def regime_now(b):
    if not b or "c" not in b or len(b["c"]) < REGIME_LOOKBACK: return "unknown"
    return regime_at(b, len(b["c"]) - 1)


def regime_split(trades, bars):
    """{regime: {n, avg, total}} for simulated trades tagged by the regime at entry."""
    out = {k: {"n": 0, "total": 0.0} for k in ("trending", "ranging", "volatile", "unknown")}
    if trades is None or bars is None or len(trades) == 0: 
        return {k: {"n": 0, "avg": None, "total": 0.0} for k in out}
    times = bars["t"]
    for row in trades:
        t0, r = float(row[0]), float(row[2])
        i = int(np.searchsorted(times, t0, side="right") - 1)
        label = regime_at(bars, i)
        out[label]["n"] += 1; out[label]["total"] += r
    return {k: {"n": v["n"], "avg": round(v["total"] / v["n"], 3) if v["n"] else None, "total": round(v["total"], 3)} for k, v in out.items()}


def merge_regime(a, b):
    if not a: return b
    if not b: return a
    out = {}
    for k in ("trending", "ranging", "volatile", "unknown"):
        n = (a.get(k) or {}).get("n", 0) + (b.get(k) or {}).get("n", 0)
        total = (a.get(k) or {}).get("total", 0.0) + (b.get(k) or {}).get("total", 0.0)
        out[k] = {"n": n, "avg": round(total / n, 3) if n else None, "total": round(total, 3)}
    return out


def regime_blocked(stats, label, need=REGIME_NEED):
    """Mute a strategy in a regime where its own backtest is clearly losing, once that regime has enough trades."""
    rec = (stats or {}).get(label) or {}
    return bool(label and label != "unknown" and rec.get("n", 0) >= need and rec.get("avg") is not None and rec["avg"] < 0)
