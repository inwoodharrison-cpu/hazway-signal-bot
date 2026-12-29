"""Gold entry rules taken from a long history test, 27 Dec 2026.

Data: HistData 1-minute XAUUSD, Mar 2009 to Jan 2026. 7,500 variants; rules kept only for what they did on 2009-2021, then
scored on 2022-2026. Costs: 0.35 spread and slippage a trade, 5% a year to hold a long overnight. Stop counts first when a
minute touches both. With that many variants some of this is luck; the edge is small and has had losing years.

Core: three rules that may trade real money (through every existing gate and switch), at half size until proven live.
Daily: thinner rules that add activity (about one signal a day). Paper and demo only.
Nothing that traded more often than this held up after costs, so quiet days are expected.
tools/gold_rules_test.py re-runs the core numbers through this file.
"""
import datetime as dt
import json
import os
from zoneinfo import ZoneInfo

import numpy as np

TF = {5: 300, 15: 900, 60: 3600, 240: 14400, 1440: 86400}
FRESH = 1800                       # a signal is acted on for 30 minutes after its candle closes; the core test held up to 60 late
NO_TARGET = 10.0                   # trailing rules have no target in the test; MT5 needs one, so it sits far away
FRESH_M5 = 420                     # a 5-minute entry goes stale sooner; the test still held 5 minutes late
FRAME = {5: "M5", 15: "M15", 60: "H1", 240: "H4", 1440: "daily"}
CORE = {
    "gold-break": ("Gold H4 breakout", "Buys a new 55-candle 4-hour high while gold is above its 200-day average."),
    "gold-pull4": ("Gold H4 pullback", "Buys or sells the turn after a dip to the 4-hour average, with the daily trend."),
    "gold-asia": ("Gold Asia pullback", "The same turn on the 1-hour chart, only from midnight to 7am UK."),
}
SMC = ("Gold 5m sweep + shift + gap", "Sweep of a 1-hour level, a break the other way, then the retest of the gap it left, with the 4-hour trend. Paper and demo only.")
# Published rules from named traders, tested unchanged on OANDA gold, Jan 2023 to Dec 2026 (0.35 a trade). Paper and demo only.
TRADERS = {
    "gold-range": ("Gold range breakout (Rene Balke)", "Range 03:05 to 06:05 broker time, enter on the break of either side, stop 1% away, no target, out at 18:55. One buy and one sell a day."),
    "gold-third": ("Gold H4 third pullback (Rayner Teo)", "4-hour 20 and 50 averages, third pullback or later, stop 2 ATR, out when a 4-hour candle closes past the 50. Paper only."),
}
OWN = ("smc", "range", "third")    # tested on their own: the daily set cannot crowd them out
NEW_YORK = ZoneInfo("America/New_York")
NAME = {"trend": "breakout", "pullback": "pullback", "sweep": "sweep", "dip": "dip"}
WHEN = {"all": (0, 1440), "london_ny": (420, 1020), "london": (420, 660), "ny": (780, 1020), "asia": (0, 420)}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gold_rules.json")) as f:
    RULES = {r["id"]: r for r in json.load(f)}
for key, r in RULES.items():
    r["tag"], r["about"] = CORE.get(key) or TRADERS.get(key) or (SMC if r["kind"] == "smc" else None) or (f"Gold daily {NAME[r['kind']]} {FRAME[r['tf']]}", "Daily set: paper and demo only.")
    r["seconds"] = TF[r["tf"]] * r["hold"]


def ema(x, n):
    out = np.empty(len(x)); a = 2 / (n + 1); v = x[0]
    for i, p in enumerate(x):
        v += a * (p - v); out[i] = v
    return out


def atr(h, l, c, n=14):
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    out = np.empty(len(tr)); v = tr[0]
    for i, x in enumerate(tr):
        v += (x - v) / n; out[i] = v
    return out


def _cols(rows):
    a = np.asarray([r[:5] for r in rows], float)
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4]


def _closed(rows, tf, now):
    return [r for r in rows or [] if r[0] + TF[tf] <= now]


def broker(ts):
    """The usual MT5 broker clock: New York plus seven hours."""
    return dt.datetime.fromtimestamp(float(ts), NEW_YORK).replace(tzinfo=None) + dt.timedelta(hours=7)


def _range_day(rows, now):
    """Today's 03:05-06:05 range, the candles closed since, and when the day's trades end. None outside 06:05-18:55."""
    today = broker(now)
    if today.weekday() > 4 or not 365 <= today.hour * 60 + today.minute < 1135:
        return None
    rng, after = [], []
    for r in _closed(rows, 5, now)[-240:]:
        b = broker(r[0]); m = b.hour * 60 + b.minute
        if b.date() == today.date() and m >= 185:
            (rng if m < 365 else after).append(r)
    # A missing bar can hide the true range high/low or an earlier breakout.
    # Require the exact 36 closed M5 slots and every subsequent completed slot.
    def slots(rr):
        return [broker(r[0]).hour*60+broker(r[0]).minute for r in rr]
    completed=(today.hour*60+today.minute)//5*5
    if slots(rng)!=list(range(185,365,5)) or slots(after)!=list(range(365,completed,5)):
        return None
    try:
        if any(r[0]%300 or not all(np.isfinite(float(v)) and float(v)>0 for v in r[1:5])
               or not r[3]<=min(r[1],r[4])<=max(r[1],r[4])<=r[2] for r in rng+after):
            return None
    except (TypeError,ValueError,IndexError,OverflowError):
        return None
    end = today.replace(hour=18, minute=55, second=0, microsecond=0) - dt.timedelta(hours=7)
    return max(r[2] for r in rng), min(r[3] for r in rng), after, end.replace(tzinfo=NEW_YORK).timestamp()


def _range_signals(rule, key, bars, now, price):
    got = _range_day(bars.get(5), now)
    if not got:
        return []
    hi, lo, after, end = got
    out = []
    for side in (1, -1):
        level = hi if side > 0 else lo
        hit = lambda r: r[2] >= level if side > 0 else r[3] <= level
        if any(hit(r) for r in after[:-1]):                        # the order filled earlier today
            continue
        just = bool(after) and hit(after[-1]) and now - (after[-1][0] + 300) <= FRESH_M5
        through = bool(price) and (price[1] >= level if side > 0 else price[0] <= level)
        if just or through:
            entry = (price[1] if side > 0 else price[0]) if price else level
            out.append({"rule": key, "core": False, "side": "BUY" if side > 0 else "SELL", "risk": entry * rule["stop"] / 100,
                        "rr": NO_TARGET, "trail": 0.0, "bar": int(end) * 2 + (side > 0), "until": end})
    return out


def _third(rule, t, o, h, l, c, a, closed_at, get, daily, london):
    fast, slow = ema(c, 20), ema(c, 50)
    count, was, inside = 0, 0, False
    for i in range(60, len(c)):
        side = 1 if fast[i] > slow[i] else -1
        if side != was:
            count, was, inside = 0, side, False
        touch = l[i] <= fast[i] if side > 0 else h[i] >= fast[i]
        if touch and not inside:
            count += 1
        inside = touch
    if count >= 3 and touch and (c[-1] - fast[-1]) * was > 0:
        return was, rule["stop"] * atr(h, l, c, 20)[-1]
    return 0, 0


def third_exit(bars, side, opened, now):
    """True once a 4-hour candle that closed after the entry has closed past the 50 average."""
    rows = _closed(bars.get(240), 240, now)
    if len(rows) < 120 or rows[-1][0] + TF[240] <= opened:
        return False
    c = np.array([r[4] for r in rows], float)
    return bool((c[-1] - ema(c, 50)[-1]) * (1 if side == "BUY" else -1) < 0)


def signals(bars, now, london, price=None):
    """bars: {minutes: rows of (time, open, high, low, close, ...)}. london(ts) gives a UK datetime. Returns every rule that
    fired on its last closed candle. Never looks at a candle that has not closed."""
    cache = {}

    def get(tf):
        if tf not in cache:
            rows = _closed(bars.get(tf), tf, now)
            cache[tf] = _cols(rows) if len(rows) >= 60 else None
        return cache[tf]

    days = get(1440)
    if days is None or len(days[0]) < 220:
        return []

    def daily(before):                                             # closes of days that had finished by then
        return days[4][days[0] + 86400 <= before]

    out = []
    for key, rule in RULES.items():
        tf, kind = rule["tf"], rule["kind"]
        if kind == "range":
            out += _range_signals(rule, key, bars, now, price)
            continue
        got = get(tf)
        if got is None or len(got[0]) < 120:
            continue
        t, o, h, l, c = got
        closed_at = t[-1] + TF[tf]
        if not 0 <= now - closed_at <= (FRESH_M5 if tf == 5 else FRESH):
            continue
        a = atr(h, l, c)[-1]
        if not a > 0:
            continue
        side, risk = _FIRE[kind](rule, t, o, h, l, c, a, closed_at, get, daily, london)
        if side and risk > 0:
            out.append({"rule": key, "core": rule["core"], "side": "BUY" if side > 0 else "SELL", "risk": float(risk),
                        "rr": float(rule["tp"] or NO_TARGET), "trail": float(rule["trail"] * risk), "bar": int(t[-1])})
    for g in out:                                                   # the owner (29 Dec 2026): no gold stop wider than 150 pips
        if g["risk"] > GOLD_MAX_RISK:
            g["risk_was"], g["risk"] = g["risk"], GOLD_MAX_RISK
    return out


# A gold pip is $0.10. The swing-based stop of the H4 pullback was 440 pips on 29 Dec 2026. Tested on 16 years of real gold, bringing a wider
# stop in to 150 pips (the same entry, a nearer stop; the trail and the rule's own exit untouched) made +160R against +134R without a cap,
# while skipping those trades instead made less (+132R). So the stop is shortened, not the trade dropped.
GOLD_MAX_RISK = 15.0

NEAR, FAR = 0.15, 0.9              # a level worth waiting for sits this far back towards the stop, as a share of the risk
RETEST_WAIT = 12 * 3600            # and then turn again on a 15-minute candle within this long, or the signal is dropped
AS_TESTED = ("range", "smc")       # these place their own entry: a stop order at a level, and a gap retest


def _zone(bars, tf, bar, side, risk, m15):
    """The first place price can retest before entry: the near edge of an unfilled fair value gap left by the move
    (15-minute or 1-hour), or the level the signal candle closed through. (price, what it is), or None."""
    closed_at, e0, found = bar[0] + TF[tf], bar[4], []
    for minutes, rows in ((15, m15), (60, bars.get(60) or [])):
        seen = [r for r in rows if r[0] + TF[minutes] <= closed_at][-26:]
        for n in range(2, len(seen)):
            a, b, after = seen[n - 2], seen[n], seen[n + 1:]
            if side < 0 and a[3] > b[2] and b[2] > e0 and max((x[2] for x in after), default=b[2]) < a[3]:
                found.append((b[2], "fair value gap"))
            if side > 0 and a[2] < b[3] and b[3] < e0 and min((x[3] for x in after), default=b[3]) > a[2]:
                found.append((b[3], "fair value gap"))
    before = [r for r in bars.get(tf) or [] if r[0] < bar[0]]
    if before:
        level = before[-1][3] if side < 0 else before[-1][2]
        if side * (e0 - level) > 0:
            found.append((level, "broken level"))
    good = [z for z in found if NEAR * risk <= side * (e0 - z[0]) < FAR * risk]
    return min(good, key=lambda z: side * (e0 - z[0])) if good else None


def _agrees(bars, at, side):
    """The 4-hour and daily candles closed by then are both on the trade's side of their 20 average."""
    for tf in (240, 1440):
        c = np.array([r[4] for r in bars.get(tf) or [] if r[0] + TF[tf] <= at][-200:], float)
        if len(c) < 30 or (c[-1] - ema(c, 20)[-1]) * side <= 0:
            return False
    return True


# Reuse the scanner's existing quarter-R drift limit. A signal is a direction,
# not permission to take an old entry after price has run away.
ENTRY_DRIFT_R = 0.25
ENTRY_VARIANTS = ("current_retest", "rearm_retest", "zone_reclaim", "reclaim_second_touch", "next_candle_followthrough", "next_candle_break")


def _setup_seeds(bars, now, london):
    """Generate each already-confirmed directional setup and its point-in-time zone."""
    m15 = _closed(bars.get(15), 15, now)
    if len(m15) < 3:
        return
    closes = sorted({r[0] + TF[tf] for tf in (60, 240, 1440) for r in (bars.get(tf) or [])[-14:] if now - RETEST_WAIT - FRESH <= r[0] + TF[tf] <= now})
    done = set()
    for at in closes:
        for g in signals(bars, at, london):
            if RULES[g["rule"]]["kind"] in AS_TESTED or (g["rule"], g["bar"]) in done:
                continue
            done.add((g["rule"], g["bar"]))
            tf = RULES[g["rule"]]["tf"]
            bar = next((r for r in bars.get(tf) or [] if r[0] == g["bar"]), None)
            if bar is None:
                continue
            side = 1 if g["side"] == "BUY" else -1
            zone = _zone(bars, tf, bar, side, g["risk"], m15)
            if not zone:
                continue
            yield {**g, "zone": zone[0], "zone_why": zone[1],
                   "setup_at": bar[0] + TF[tf], "structural_stop": bar[4] - side * g["risk"]}, m15


def retest_candidates(g, m15, now):
    """Replay completed candles strictly in order. Retests may re-arm but invalidated
    setups never do. The two experimental variants are for research only.

    current_retest: original first directional rejection, but invalidation is checked.
    rearm_retest: wait for a new touch if the first entry was missed.
    zone_reclaim: touch, close back beyond the zone, directional body >= 30% of
    the candle and close in its outer 40%.
    reclaim_second_touch: a second, distinct reclaimed zone test, not a higher
    score on the first candle. Followthrough enters after a subsequent closed
    candle advances the rejection close, or breaks its high/low. All variants
    use the same original stop unless explicitly comparing a wider stop offline.
    """
    side = 1 if g["side"] == "BUY" else -1
    start, stop, level = g["setup_at"], g["structural_stop"], g["zone"]
    latest = {v: None for v in ENTRY_VARIANTS}
    step=TF[15]
    if not isinstance(start,(int,float)) or not np.isfinite(start) or start%step: return None
    start=int(start)
    # The missing candle may have hit the original invalidation level.
    # Never re-arm or claim a retest from a non-contiguous observed history.
    end=min(int(now)//step*step,start+RETEST_WAIT)
    if end>start:
        required=list(range(start-step,end,step))
        observed=[r[0] for r in m15 if start-step<=r[0]<end]
        if observed!=required:
            return None
    pulled, distinct, touched, last, rejection = False, 0, False, None, None
    for row in m15:
        t, o, h, l, c = row[:5]
        if t + TF[15] > now:
            break
        if t < start:
            last = row
            continue
        if t >= start + RETEST_WAIT:
            break
        if l <= stop if side > 0 else h >= stop:
            return None                       # structural invalidation is permanent
        hit = l <= level if side > 0 else h >= level
        if hit and not touched:
            distinct += 1
        touched = hit
        pulled = pulled or hit
        turn = last is not None and (c-o)*side > 0 and (c-last[4])*side > 0
        if pulled and turn:
            if latest["current_retest"] is None:
                latest["current_retest"] = row  # baseline: first rejection only
            latest["rearm_retest"] = row
            pulled = False                     # a new entry must have a new touch
        span = h-l
        reclaim = hit and turn and (c-level)*side > 0 and span > 0 and abs(c-o) >= .30*span and (c-l if side>0 else h-c) >= .60*span
        if rejection is not None and t == rejection[0]+TF[15]:
            if (c-rejection[4])*side > 0 and (c-level)*side > 0:
                latest["next_candle_followthrough"] = row
            if (c-(rejection[2] if side>0 else rejection[3]))*side > 0:
                latest["next_candle_break"] = row
        if reclaim:
            rejection = row
            latest["zone_reclaim"] = row
            if distinct >= 2:
                latest["reclaim_second_touch"] = row
        last = row
    return latest


def _setups(bars, now, london):
    """Original rule's direction with a new retest lifecycle, not stale signals."""
    for g, m15 in _setup_seeds(bars, now, london):
        variants = retest_candidates(g, m15, now)
        if variants is None:
            continue
        row = variants["current_retest"]
        if row is not None and now - (row[0]+TF[15]) <= FRESH:
            yield g, (row, g["structural_stop"])
        elif now < g["setup_at"] + RETEST_WAIT:
            yield g, None                     # continue looking for a fresh retest


def executable_entry(g, row, price, now):
    """A fresh, executable quote near the confirming close; do not chase it.
    Price is (bid, ask), not an optimistic mid. No quote: a historical caller
    may inspect the confirmation, but it has not proved executable live."""
    if row is None or now > g["setup_at"]+RETEST_WAIT or not 0 <= now - (row[0]+TF[15]) <= FRESH:
        return False
    if not price:
        return True
    bid, ask = price
    if not 0 < bid < ask < float("inf"):
        return False
    side = 1 if g["side"] == "BUY" else -1
    entry, exit_quote = (ask, bid) if side > 0 else (bid, ask)
    stop, reference = g["structural_stop"], row[4]
    risk = side * (reference-stop)
    return risk > 0 and side*(exit_quote-stop)>0 and abs(entry-reference) <= ENTRY_DRIFT_R*risk


def entry_research(bars, now, london, price):
    """Separate, cost-aware candidates from the same directional setups. Never a
    call, broker order, or automatic promotion. Each setup/variant is unique."""
    for g, m15 in _setup_seeds(bars, now, london):
        variants = retest_candidates(g, m15, now)
        if variants is None:
            continue
        for variant, row in variants.items():
            if executable_entry(g, row, price, now):
                yield {**g, "variant": variant, "confirmation_at": row[0]+TF[15],
                       "confirmation_price": row[4]}


def entries(bars, now, london, price=None, research=None):
    """Trade only a current retest, not an expired confirmation. Keep the setup
    alive for a new retest until its original stop or window is invalidated.
    Experimental reclaim variants remain in the separate research ledger."""
    out = [g for g in signals(bars, now, london, price) if RULES[g["rule"]]["kind"] in AS_TESTED]
    for g, m15 in _setup_seeds(bars, now, london):
        variants = retest_candidates(g, m15, now)
        if variants is None:
            continue
        for variant, row in variants.items():
            if not executable_entry(g, row, price, now):
                continue
            candidate = {**g, "variant": variant, "confirmation_at": row[0]+TF[15],
                         "confirmation_price": row[4], "stop": g["structural_stop"]}
            if research is not None:
                research.append(candidate)
            if variant == "current_retest":
                out.append({**candidate, "agree": _agrees(bars, candidate["confirmation_at"], 1 if g["side"]=="BUY" else -1)})
    return out

def watch(bars, now, prices=True, london=None):
    """What each core rule is waiting for right now, in plain words, from closed candles only. prices=False keeps levels out."""
    days = _closed(bars.get(1440), 1440, now); h4 = _closed(bars.get(240), 240, now); h1 = _closed(bars.get(60), 60, now)
    if len(days) < 220 or len(h4) < 120 or len(h1) < 120:
        return {}
    dc = np.array([d[4] for d in days], float)
    e50, e200 = ema(dc, 50)[-1], ema(dc, 200)[-1]
    trend = 1 if e50 > e200 and dc[-1] > e200 else -1 if e50 < e200 and dc[-1] < e200 else 0
    top = max(r[2] for r in h4[-55:])
    level = lambda x, word: f"{x:,.2f}" if prices else word
    out = {"gold-break": f"Waiting for a 4-hour close above {level(top, 'its 55-candle high')}" if dc[-1] > e200 else "Off: gold is under its 200-day average"}
    for key, rows, when in (("gold-pull4", h4, ""), ("gold-asia", h1, ", midnight to 7am UK")):
        if not trend:
            out[key] = "Off: no clear daily trend"
            continue
        line = ema(np.array([r[4] for r in rows], float), 20)[-1]
        out[key] = f"Daily trend {'up' if trend > 0 else 'down'}: waiting for a dip to {level(line, 'the average')} and a turn {'up' if trend > 0 else 'down'}{when}"
    way = _h4_way(_cols(h4), now)
    out["gold-smc"] = (f"4-hour trend {'up' if way > 0 else 'down'}: waiting for a sweep of 1-hour {'support' if way > 0 else 'resistance'}, a break back and a gap retest, 7am to 5pm UK"
                       if way else "Off: no clear 4-hour trend")
    got = _range_day(bars.get(5), now)
    out["gold-range"] = (f"Waiting for a break above {level(got[0], 'the range high')} or below {level(got[1], 'the range low')}, until 18:55 broker time"
                         if got else "Sets its range 1am to 4am UK, then trades the break")
    out["gold-third"] = "Waiting for a third pullback to the 4-hour 20 average, with the trend"
    if london:
        for g, fill in _setups(bars, now, london):
            if not fill:
                where = f"{g['zone']:,.2f} ({g['zone_why']})" if prices else f"the {g['zone_why']}"
                out[g["rule"]] = f"{'Buy' if g['side'] == 'BUY' else 'Sell'} signal seen: waiting for a retest of {where} and a rejection (entry alternatives tested in research)"
    return out


def _allowed(way, side):
    return way == "both" or (way == "long" and side > 0) or (way == "short" and side < 0)


def _with_day(n, side, closed_at, daily):
    """The last finished day is on the trade's side of its n-day average."""
    if not n:
        return True
    d = daily(closed_at // 86400 * 86400)
    return np.sign(d[-1] - ema(d, n)[-1]) == side


def _trend(rule, t, o, h, l, c, a, closed_at, get, daily, london):
    n = rule["n"]
    hh, ll, hp, lp = h[-n - 1:-1].max(), l[-n - 1:-1].min(), h[-n - 2:-2].max(), l[-n - 2:-2].min()
    up, dn = c[-1] > hh, c[-1] < ll
    if not (up or dn) or (up and c[-2] > hp) or (dn and c[-2] < lp):
        return 0, 0
    side = 1 if up else -1
    if not _allowed(rule["way"], side) or not _with_day(rule["day"], side, closed_at, daily):
        return 0, 0
    return side, a * rule["stop"]


def _pullback(rule, t, o, h, l, c, a, closed_at, get, daily, london):
    lo, hi = WHEN[rule["when"]]; uk = london(closed_at)
    if not lo <= uk.hour * 60 + uk.minute < hi:
        return 0, 0
    if rule["ht"] == 1440:
        hc = daily(closed_at)
    else:
        ht = get(rule["ht"])
        if ht is None:
            return 0, 0
        hc = ht[4][ht[0] + TF[rule["ht"]] <= closed_at]
    if len(hc) < 120:
        return 0, 0
    fast, slow = ema(hc, rule["fast"])[-1], ema(hc, rule["slow"])[-1]
    trend = 1 if fast > slow and hc[-1] > slow else -1 if fast < slow and hc[-1] < slow else 0
    if not trend or not _allowed(rule["way"], trend):
        return 0, 0
    e = ema(c, rule["dip"])
    near = e[-1]
    if trend == 1:
        fired = (l[-1] <= near or l[-2] <= near) and c[-1] > near and c[-1] > o[-1] and c[-1] > h[-2]
        swing = c[-1] - l[-6:].min() + .2 * a
    else:
        fired = (h[-1] >= near or h[-2] >= near) and c[-1] < near and c[-1] < o[-1] and c[-1] < l[-2]
        swing = h[-6:].max() - c[-1] + .2 * a
    if not fired:
        return 0, 0
    return trend, max(swing, a) if rule["stop"] == "swing" else a * float(rule["stop"][3:])


def _sweep(rule, t, o, h, l, c, a, closed_at, get, daily, london):
    hours = get(60)
    if hours is None:
        return 0, 0
    bar_day = lambda ts: london(ts).date()
    today = bar_day(t[-1])
    start = [london(x) for x in t[-110:]]
    mine = [i for i, d in zip(range(len(t) - len(start), len(t)), start) if d.date() == today]
    levels, asia_hi, asia_lo = {}, None, None
    for ts, hi, lo in zip(hours[0], hours[2], hours[3]):
        u = london(ts); d = u.date()
        if d < today:
            was = levels.get(d); levels[d] = (max(hi, was[0]), min(lo, was[1])) if was else (hi, lo)
        elif d == today and u.hour < 7:
            asia_hi = hi if asia_hi is None else max(asia_hi, hi); asia_lo = lo if asia_lo is None else min(asia_lo, lo)
    past = [levels[d] for d in sorted(levels)][-5:]
    after = 420 if rule["level"] == "asia" else 0
    if rule["level"] == "asia":
        H, L = asia_hi, asia_lo
    elif len(past) < (5 if rule["level"] == "week" else 1):
        return 0, 0
    elif rule["level"] == "week":
        H, L = max(x[0] for x in past), min(x[1] for x in past)
    else:
        H, L = past[-1]
    if H is None:
        return 0, 0

    def swept(i):
        u = london(t[i])
        if u.hour * 60 + u.minute < after:
            return 0
        dn = h[i] > H and c[i] < H
        up = l[i] < L and c[i] > L
        return 1 if up and not dn else -1 if dn and not up else 0

    side = swept(len(t) - 1)
    if not side or any(swept(i) == side for i in mine[:-1]):      # only the first reclaim of the day counts
        return 0, 0
    u = london(t[-1]); lo, hi = WHEN[rule["when"]]
    if not lo <= u.hour * 60 + u.minute < hi or not _with_day(rule["day"], side, closed_at, daily):
        return 0, 0
    if rule["stop"] == "atr2":
        return side, 2 * a
    wick = (c[-1] - l[-1] if side > 0 else h[-1] - c[-1]) + .3 * a
    return side, max(wick, a)


def _dip(rule, t, o, h, l, c, a, closed_at, get, daily, london):
    up = dn = None
    for x in np.diff(c, prepend=c[0]):
        u, d = max(x, 0), max(-x, 0)
        up, dn = (u, d) if up is None else (up + .5 * (u - up), dn + .5 * (d - dn))
    rsi = 100 * up / (up + dn + 1e-12)
    side = 1 if rsi < rule["rsi"] else -1 if rsi > 100 - rule["rsi"] else 0
    if not side or np.sign(c[-1] - ema(c, rule["ema"])[-1]) != side or not _allowed(rule["way"], side):
        return 0, 0
    return side, a * rule["stop"]


def _swing_levels(h, l, k=3):
    """The last swing high and low known as each candle closes. A swing needs k lower (higher) candles either side."""
    n = len(h); hi = np.full(n, np.nan); lo = np.full(n, np.nan); a = b = np.nan
    for i in range(n):
        j = i - k
        if j >= k:
            if h[j] == h[j - k:i + 1].max(): a = h[j]
            if l[j] == l[j - k:i + 1].min(): b = l[j]
        hi[i], lo[i] = a, b
    return hi, lo


def _h4_way(h4, before):
    """4-hour direction from the last candle that had closed: close beyond a 50 average that is moving the same way."""
    c = h4[4][h4[0] + TF[240] <= before]
    if len(c) < 120:
        return 0
    e = ema(c, 50)
    return 1 if c[-1] > e[-1] > e[-4] else -1 if c[-1] < e[-1] < e[-4] else 0


def _smc(rule, t, o, h, l, c, a, closed_at, get, daily, london):
    """Liquidity sweep of a 1-hour swing, then a close through the pre-sweep extreme that leaves a gap, then the first candle
    that dips back into the gap and closes with the trade. Longs are written out; shorts are the same on flipped prices."""
    hours, four = get(60), get(240)
    uk = london(closed_at)
    if hours is None or four is None or len(t) < 300 or not 7 <= uk.hour < 17:
        return 0, 0
    side = _h4_way(four, closed_at)
    if not side:
        return 0, 0
    n = len(c)
    O, C = side * o, side * c
    H, L = (h, l) if side > 0 else (-l, -h)
    Hh, Hl = (hours[2], hours[3]) if side > 0 else (-hours[3], -hours[2])
    level = _swing_levels(Hh, Hl)[1]
    known = np.searchsorted(hours[0] + TF[60], t + TF[rule["tf"]], side="right") - 1      # last closed hour at each candle
    every = atr(h, l, c)
    state = None
    for i in range(max(60, n - 360), n):
        j = known[i - 1]
        sup = level[j] if j >= 0 else np.nan
        if L[i] < sup and C[i] > sup and L[i - 12:i].min() >= sup:
            state = [i, L[i], H[i - 6:i + 1].max(), None]
        if not state:
            continue
        start, low, top, gap = state
        if i - start > 48 or C[i] < low:
            state = None
        elif gap is None:
            if i > start + 1 and C[i] > top:
                for q in range(i, start + 1, -1):
                    if L[q] > H[q - 2]:
                        state[3] = (H[q - 2], L[q], i); break
        elif i > gap[2] and L[i] <= gap[1] and C[i] > gap[0] and C[i] > O[i]:
            if i == n - 1:
                hourly = atr(hours[2], hours[3], hours[4])[-1]
                return side, float(max(C[i] - (low - .1 * every[i]), rule["stop"] * hourly))
            state = None
    return 0, 0


_FIRE = {"third": _third, "smc": _smc, "trend": _trend, "pullback": _pullback, "sweep": _sweep, "dip": _dip}
