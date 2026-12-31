"""The strategy writer: makes up its own rules, writes them as Python, tests them on real prices and throws nearly all of them away.

IDEA   one trigger and one or two conditions, drawn from the building blocks below, plus a market group, a chart and an exit.
CODE   the idea is written out as a short Python function. That text is what runs, in the tests and live: nothing is shown that isn't used.
TEST   every market in the group, with the Lab's costs. 2015 to 2021 is for learning. 2022 onwards is locked away until the idea has passed everything else.
KEEP   the few that survive go on paper. Written strategies are never marked "passed", so none can reach real money on a backtest.

The pass marks (MARKS) were set before the first run. The more ideas are tried, the more pass by luck, so the count is always shown.
Only the building blocks can appear in the code: an idea's name is checked against them before anything is run.
"""
import functools
import random

import numpy as np

from . import lab as L

SPLIT = 1640995200                    # 1 Jan 2022
MARKS = {"min_n": 100, "need_t": 3.0, "around_t": 1.0, "unseen_n": 30, "unseen_t": 2.0}
MIN_BARS = 260
WEEKLY = 300

# name: (settings, plain English, line for buying, line for selling). {p} is the setting.
TRIGGERS = {
    "break": ((10, 20, 40, 80), "price closes beyond its {p}-bar high or low", "c > highest(h, {p})", "c < lowest(l, {p})"),
    "fakeout": ((10, 20, 40, 80), "price pokes through its {p}-bar high or low, then closes back inside", "(l < lowest(l, {p})) & (c > lowest(l, {p}))", "(h > highest(h, {p})) & (c < highest(h, {p}))"),
    "stretch": ((1.5, 2, 2.5, 3), "price is {p} deviations from its 20-bar average, expecting a snap back", "stretch(c, 20) < -{p}", "stretch(c, 20) > {p}"),
    "dip": ((5, 10, 15, 25), "a sharp two-bar dip or spike (RSI-2 past {p}), expecting a snap back", "rsi(c, 2) < {p}", "rsi(c, 2) > 100 - {p}"),
    "tired": ((3, 4, 5, 6), "{p} closes in a row one way, expecting a turn", "streak(c) <= -{p}", "streak(c) >= {p}"),
    "run": ((3, 4, 5, 6), "{p} closes in a row one way, expecting more", "streak(c) >= {p}", "streak(c) <= -{p}"),
    "thrust": ((1.5, 2, 2.5, 3), "one bar moves {p} times the normal range, expecting more", "c - o > {p} * atr", "o - c > {p} * atr"),
    "shock": ((1.5, 2, 2.5, 3), "one bar moves {p} times the normal range, expecting a snap back", "o - c > {p} * atr", "c - o > {p} * atr"),
    "touch": ((20, 35, 50, 100), "price dips to its {p}-bar average and closes back on the right side", "(l <= average(c, {p})) & (c > average(c, {p})) & (c > o)", "(h >= average(c, {p})) & (c < average(c, {p})) & (c < o)"),
}
FILTERS = {
    "with200": ("with the 200-bar trend", "c > average(c, 200)", "c < average(c, 200)"),
    "against200": ("against the 200-bar trend", "c < average(c, 200)", "c > average(c, 200)"),
    "with50": ("with the 50-bar trend", "c > average(c, 50)", "c < average(c, 50)"),
    "trending": ("only when price is travelling in a line", "straight(c, 20) > 0.35", None),
    "ranging": ("only when price is going sideways", "straight(c, 20) < 0.25", None),
    "wild": ("only when moves are bigger than normal", "atr > 1.25 * middle(atr, 100)", None),
    "calm": ("only when moves are smaller than normal", "atr < 0.9 * middle(atr, 100)", None),
    "strongclose": ("only if the bar closes near its end", "place(h, l, c) > 0.7", "place(h, l, c) < 0.3"),
    "weakclose": ("only if the bar closes against the trade", "place(h, l, c) < 0.3", "place(h, l, c) > 0.7"),
    "london": ("only 7am to noon GMT", "(hour >= 7) & (hour < 12)", None),
    "newyork": ("only 1pm to 6pm GMT", "(hour >= 13) & (hour < 18)", None),
    "asia": ("only midnight to 7am GMT", "hour < 7", None),
    "early": ("only Monday to Wednesday", "weekday <= 2", None),
    "late": ("only Thursday and Friday", "weekday >= 3", None),
}
CLASH = [{"with200", "against200"}, {"with50", "against200"}, {"trending", "ranging"}, {"wild", "calm"}, {"strongclose", "weakclose"}, {"london", "newyork", "asia"}, {"early", "late"}, {"with200", "with50"}]
HOURS = {"london", "newyork", "asia"}


# ── what the written code may use ─────────────────────────────
def _streak(c):
    up = np.r_[0, np.sign(np.diff(c))]; at = np.arange(len(c)); start = np.maximum.accumulate(np.where(np.r_[True, up[1:] != up[:-1]], at, 0))
    return up * (at - start + 1)


def _stretch(c, n):
    m = L.sma(c, n); return (c - m) / np.sqrt(np.maximum(L.sma(c * c, n) - m * m, 1e-18))


def _rsi(c, n):
    d = np.diff(c, prepend=c[0]); u, v = L._ema(np.maximum(d, 0), 1 / n), L._ema(np.maximum(-d, 0), 1 / n); return 100 * u / np.maximum(u + v, 1e-18)


def _straight(c, n):
    s = np.abs(np.diff(c, prepend=c[0])); return np.abs(c - L.shift(c, n)) / np.maximum(L.sma(s, n) * n, 1e-18)


def _middle(x, n):
    out = np.full(len(x), np.nan)
    if len(x) >= n: out[n - 1:] = np.median(np.lib.stride_tricks.sliding_window_view(x, n), axis=1)
    return out


TOOLS = {"highest": lambda x, n: L._roll(x, n, True), "lowest": lambda x, n: L._roll(x, n, False), "average": L.sma, "stretch": _stretch, "rsi": _rsi, "streak": _streak, "straight": _straight,
         "middle": _middle, "place": lambda h, l, c: (c - l) / np.maximum(h - l, 1e-12)}


# ── idea and code ─────────────────────────────────────────────
def parse(family):
    """'W:break+with200+london' -> ('break', ('with200', 'london')). None unless every part is a known building block."""
    if not family.startswith("W:"): return None
    a, *f = family[2:].split("+")
    return (a, tuple(f)) if a in TRIGGERS and 1 <= len(f) <= 2 and len(set(f)) == len(f) and all(x in FILTERS for x in f) else None


def ideas(seed, count, seen=(), groups=None):
    """`count` new ideas, the same ones every time for the same seed. An idea is written as a Lab spec: (group, 'W:...', setting, chart, exit, side)."""
    r, out, seen = random.Random(seed), [], set(seen); groups = list(groups) if groups is not None else [g for g in L.FLOOR if g != "CRYPTO"]
    if not groups or any(g not in L.FLOOR for g in groups): return []
    for _ in range(count * 50):
        if len(out) >= count: break
        a = r.choice(list(TRIGGERS)); f = r.sample(list(FILTERS), r.choice((1, 2, 2))); tf = r.choice((60, 240, 1440)); g = r.choice(groups)
        if any(len(k & set(f)) > 1 for k in CLASH) or (tf > 60 and HOURS & set(f)): continue
        s = (g, "W:" + "+".join([a, *sorted(f)]), r.choice(TRIGGERS[a][0]), tf, r.choice(list(L.EXITS)), r.choice(L.SIDES) if g in ("INDICES", "METALS") else "both")
        if L.sid(s) in seen: continue
        seen.add(L.sid(s)); out.append(s)
    return out


def words(s):
    a, f = parse(s[1]); k, r, hold = L.EXITS[s[4]]
    return f"{'Buy' if s[5] == 'long' else 'Trade'} when {TRIGGERS[a][1].format(p=s[2])}, {' and '.join(FILTERS[x][0] for x in f)}. Stop {k:g} ATR, target {r:g}R, out after {hold} bars."


@functools.lru_cache(4096)
def code(family, p):
    a, f = parse(family); _, _, buy, sell = TRIGGERS[a]; out = ["def setup(o, h, l, c, atr, hour, weekday):", f"    buy  = {buy.format(p=p)}", f"    sell = {sell.format(p=p)}"]
    for x in f:
        note, b, q = FILTERS[x]; out.append(f"    # {note}")
        if q is None: out += [f"    ok   = {b}", "    buy, sell = buy & ok, sell & ok"]
        else: out += [f"    buy  = buy & ({b})", f"    sell = sell & ({q})"]
    return "\n".join(out + ["    return buy, sell"])


@functools.lru_cache(4096)
def _built(family, p):
    space = {"__builtins__": {}, **TOOLS}; exec(compile(code(family, p), "written", "exec"), space); return space["setup"]       # text from code() only: fixed blocks and a number


def signals(b, family, p):
    s = np.zeros(len(b["c"]), np.int8)
    if len(s) < MIN_BARS or not parse(family) or p not in TRIGGERS[parse(family)[0]][0]: return s
    t = b["t"]
    with np.errstate(invalid="ignore", divide="ignore"): buy, sell = _built(family, p)(b["o"], b["h"], b["l"], b["c"], b["atr"], (t % 86400) // 3600, (t // 86400 + 3) % 7)
    s[buy & ~sell] = 1; s[sell & ~buy] = -1
    return s


# ── test ──────────────────────────────────────────────────────
def _family(s):
    """What has to be run to judge one idea: itself, its near settings, the other exits, and itself with costs doubled."""
    ps = TRIGGERS[parse(s[1])[0]][0]; k = ps.index(s[2]); near = [ps[j] for j in (k - 1, k + 1) if 0 <= j < len(ps)]
    return [("near", (*s[:2], q, *s[3:])) for q in near] + [("near", (*s[:4], x, s[5])) for x in L.EXITS if x != s[4]]


def test_market(fr, group, batch, start, now):
    """{idea: {'own': months, 'near': [months...], 'dear': months}} for one market. Small enough to add up over all of them."""
    out = {}; run = lambda b, sig, s, cost: L.months(L._sim(*(b[q] for q in ("t", "o", "h", "l", "c", "atr")), b["sp"] * cost, sig, *L.EXITS[s[4]], s[5] == "long", L.FINANCE[group]), now, start)
    for s in batch:
        if s[0] != group: continue
        b = fr[s[3]]; sig = signals(b, s[1], s[2])
        out[L.sid(s)] = {"own": run(b, sig, s, 1.0), "dear": run(b, sig, s, 2.0), "near": [run(b, sig if q[2] == s[2] else signals(b, q[1], q[2]), q, 1.0) for _, q in _family(s)]}
    return out


def add(total, one):
    for i, v in one.items():
        if i not in total: total[i] = v
        else: a = total[i]; a["own"] = a["own"] + v["own"]; a["dear"] = a["dear"] + v["dear"]; a["near"] = [x + y for x, y in zip(a["near"], v["near"])]


def _score(mm, n=1):
    k = int(mm[0].sum())
    if k < n: return {"n": k, "avg": None, "t": 0.0}
    avg = mm[1].sum() / k; by = mm[1] - avg * mm[0]; M = mm.shape[1]; se = float(np.sqrt((by ** 2).sum() * M / max(1, M - 1)) / k)
    return {"n": k, "avg": round(float(avg), 3), "t": round(float(avg / se), 2) if se > 0 else 0.0}


STEPS = ("too few trades", "lost after costs", "could be luck", "broke in the stress test", "failed on unseen years", "kept")


def judge(v, start):
    """Which step stopped it. Unseen years are only looked at once everything before has been passed."""
    at = round((SPLIT - start) / (L.YEAR / 12)); own = v["own"]; a = _score(own[:, :at]); out = {"n": a["n"], "avg": a["avg"], "t": a["t"]}
    if a["n"] < MARKS["min_n"]: return {**out, "step": 0}
    if a["avg"] <= 0: return {**out, "step": 1}
    yrs = [own[1][k:k + 12].sum() for k in range(0, at, 12) if own[0][k:k + 12].sum()]
    if a["t"] < MARKS["need_t"] or sum(y > 0 for y in yrs) < .7 * len(yrs): return {**out, "step": 2}
    near = [_score(m[:, :at], 20)["t"] for m in v["near"]]
    if sum(near) / len(near) < MARKS["around_t"] or (_score(v["dear"][:, :at])["avg"] or 0) <= 0: return {**out, "step": 3}
    u = _score(own[:, at:]); out["unseen"] = u
    if u["n"] < MARKS["unseen_n"] or u["avg"] <= 0 or u["t"] < MARKS["unseen_t"]: return {**out, "step": 4}
    return {**out, "step": 5}


def verdicts(total, start):
    return [{"id": i, **judge(v, start)} for i, v in total.items()]

# A separate Gold-only receipt. Repeated historical screens are not independent
# proof. These generated ideas have no paper/live activation path.
GOLD_WEEKLY=48
def gold_ideas(seed, seen=()):
    return ideas(seed,GOLD_WEEKLY,seen,groups=("METALS",))

def gold_screen(rows, spreads, batch, start, now):
    """Only XAU/USD native OANDA H1 bid/ask rows; never pooled metals."""
    if not batch or len(rows)!=len(spreads) or len(rows)<15000 or any(x[0]!="METALS" for x in batch):
        return {"state":"unavailable","reason":"insufficient Gold-only native history or no generated rules","activation":False}
    t=np.asarray([r[0] for r in rows],dtype=float)
    sp=np.asarray(spreads,dtype=float)
    if not np.all(np.isfinite(t)) or not np.all(np.isfinite(sp)) or np.any(sp<0) or np.any(np.diff(t)<=0) or t[0]>=SPLIT or t[-1]<=SPLIT:
        return {"state":"unavailable","reason":"chronological training/later Gold history or spread evidence unavailable","activation":False}
    frame=L.frames(rows,spreads,"METALS")
    judged=verdicts(test_market(frame,"METALS",batch,start,now),start)
    byid={L.sid(s):s for s in batch}
    results=[]
    for v in sorted(judged,key=lambda v:(v.get("step",0),v.get("unseen",{}).get("t",0),v.get("t",0)),reverse=True):
        spec=byid[v["id"]]
        results.append({**v,"rules":words(spec),"code":code(spec[1],spec[2]),"tf":spec[3],
                        "exit":{"atr_multiple":L.EXITS[spec[4]][0],"target_R":L.EXITS[spec[4]][1],"hold_bars":L.EXITS[spec[4]][2]},
                        "status":"historical screen passed, research only" if v["step"]==5 else STEPS[v["step"]],
                        "activation_eligible":False,"owner_review_required":True})
    return {"state":"recorded","source":"OANDA XAU/USD H1 bid/ask; H1/H4/D1 conditional rule research",
            "first_bar":int(t[0]),"last_bar":int(t[-1]),"bars":len(rows),"tested":len(results),
            "screen_passed":sum(r["step"]==5 for r in results),"results":results,
            "activation":False,"scope":"Historical exploratory rule discovery after modeled spread/financing/slippage and doubled-spread stress. Reused years are not independent holdout proof. H1/H4/D1 ATR exits are not the 100-130 pip scalp TP1 path. Exact causal M1 structural-stop/TP1 validation on future Gold data and explicit owner review are required before activation."}
