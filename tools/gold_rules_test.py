"""Re-test scanner/goldrules.py, the live code itself, candle by candle. Usage: python tools/gold_rules_test.py xauusd_M1.parquet"""
import datetime as dt
import os
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import goldrules as R  # noqa: E402

LONDON = ZoneInfo("Europe/London")
uk = lambda ts: dt.datetime.fromtimestamp(ts, LONDON)
d = pd.read_parquet(sys.argv[1]).drop_duplicates("time_utc").sort_values("time_utc")
idx = pd.DatetimeIndex(d.time_utc)
t = idx.asi8 // (10 ** 6 if idx.unit == "us" else 10 ** 9)
o, h, l, c = (d[k].to_numpy(float) for k in ("open", "high", "low", "close"))


def bars(sec):
    k = t // sec; a = np.flatnonzero(np.r_[True, k[1:] != k[:-1]]); b = np.r_[a[1:], len(t)]
    return list(zip((k[a] * sec).tolist(), o[a].tolist(), np.maximum.reduceat(h, a).tolist(), np.minimum.reduceat(l, a).tolist(), c[b - 1].tolist()))


B = {tf: bars(sec) for tf, sec in R.TF.items() if tf != 5}
starts = {tf: np.array([r[0] for r in B[tf]]) for tf in B}
found, seen = [], set()
for close in sorted({r[0] + R.TF[tf] for tf in (60, 240) for r in B[tf]}):
    window = {}
    for tf in (60, 240, 1440):                                                   # the same length of history the live feed holds
        j = np.searchsorted(starts[tf], close - R.TF[tf], side="right")
        window[tf] = B[tf][max(0, j - (400 if tf != 1440 else 400)):j]
    for s in (x for x in R.signals(window, close, uk) if x["core"]):
        if (s["rule"], s["bar"]) not in seen:
            seen.add((s["rule"], s["bar"])); found.append((close, s))


def play(close, s):
    i = np.searchsorted(t, close)
    if i >= len(t):
        return None
    when = uk(int(t[i]))
    if when.weekday() > 4 or (when.weekday() == 4 and when.hour >= 12):
        return None
    side = 1 if s["side"] == "BUY" else -1
    e, risk = o[i], s["risk"]; stop, target, best = e - side * risk, e + side * s["rr"] * risk, e
    days_to_fri = (4 - when.weekday()) % 7
    flat = dt.datetime.combine(when.date() + dt.timedelta(days=days_to_fri), dt.time(20, 30), LONDON).timestamp()
    end = min(flat, t[i] + R.RULES[s["rule"]]["seconds"])
    for j in range(i, len(t)):
        if j > i and t[j] >= end:
            x = o[j]; break
        if j > i and side * (o[j] - stop) <= 0:
            x = o[j]; break
        if (l[j] if side > 0 else -h[j]) <= side * stop:
            x = stop; break
        if (h[j] if side > 0 else -l[j]) >= side * target:
            x = target; break
        best = max(best, h[j]) if side > 0 else min(best, l[j])
        if s["trail"]:
            moved = best - side * s["trail"]
            stop = max(stop, moved) if side > 0 else min(stop, moved)
    else:
        return None
    nights = (t[j] + 7200) // 86400 - (t[i] + 7200) // 86400
    return (side * (x - e) - .35) / risk - (.05 if side > 0 else .01) * e * nights / 365 / risk, int(t[i]), int(t[j]), j


free = {k: 0 for k, rule in R.RULES.items() if rule["core"]}; each = {k: [] for k, rule in R.RULES.items() if rule["core"]}; one = []; busy = 0
for close, s in found:
    got = play(close, s)
    if not got:
        continue
    r, opened, ended, j = got
    if opened >= free[s["rule"]]:
        each[s["rule"]].append((r, opened)); free[s["rule"]] = ended + 60
    if opened >= busy:
        one.append((r, opened)); busy = ended + 60


def report(name, rows):
    r = np.array([x[0] for x in rows]); y = np.array([uk(x[1]).year for x in rows]); eq = np.cumsum(r)
    part = " ".join(f"{a}-{b}: {r[(y >= a) & (y <= b)].mean():+.3f}R/{((y >= a) & (y <= b)).sum()}" for a, b in ((2009, 2017), (2018, 2021), (2022, 2026)))
    print(f"{name:20} n {len(r)}  total {r.sum():+.0f}R  win {np.mean(r > 0):.0%}  worst drop {(np.maximum.accumulate(eq) - eq).max():.0f}R  {part}  2021-25 {r[(y >= 2021) & (y <= 2025)].sum():+.0f}R")


for k in [k for k, rule in R.RULES.items() if rule["core"]]:
    report(k, each[k])
report("one at a time", one)
for year in range(2009, 2027):
    print(year, round(sum(r for r, at in one if uk(at).year == year)), end="; ")
