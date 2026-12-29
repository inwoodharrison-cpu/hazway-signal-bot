"""Python port of quant/playbook.js analyse() so the server can watch for Swing setups without the app open.
It must stay rule-for-rule identical to the JS; tests/test_playbook_parity.py replays real-shaped candles through both and compares.
Pure functions, no I/O. Candles are dicts of equal-length lists: t (epoch seconds), o, h, l, c."""
import math
import datetime as dt

PROF = {
    "scalp": dict(ema=(20, 50), piv=3, look=150, near=.7, stop=.5, minStop=.8, maxStop=2.2, tgt=2.2, minRR=1.3, sess=True),
    "swing": dict(ema=(50, 200), piv=5, look=500, near=1.0, stop=1.0, minStop=1.5, maxStop=3, tgt=2.5, minRR=2, sess=False),
}


def _ema(a, n):
    k = 2 / (n + 1)
    out, e = [], a[0]
    for i, x in enumerate(a):
        e = x * k + e * (1 - k) if i else a[0]
        out.append(e)
    return out


def _tr(d, i):
    return max(d["h"][i] - d["l"][i], abs(d["h"][i] - d["c"][i - 1]), abs(d["l"][i] - d["c"][i - 1]))


def _atr(d, n=14):
    m = len(d["c"])
    out = [math.nan] * m
    s = 0.0
    for i in range(1, m):
        s += _tr(d, i)
        if i > n:
            s -= _tr(d, i - n)
        if i >= n:
            out[i] = s / n
    return out


def _med(a):
    b = sorted(x for x in a if not math.isnan(x))
    return b[len(b) // 2] if b else math.nan


def _day(t):
    return t // 86400


def _week(t):
    return int((t / 86400 + 3) // 7)


def analyse(d, tf, mode="swing", now=None):
    """Returns the same fields the app uses: state ENTER/SETUP/WAIT, side, trigger, plan{entry,stop,tp1,tp2,risk}, alert."""
    P = PROF.get(mode, PROF["scalp"])
    n = len(d["c"])
    if n < 60:
        return {"state": "WAIT", "side": None, "plan": None, "alert": False}
    atrs = _atr(d)
    atr = atrs[n - 1]
    if math.isnan(atr):
        atr = [x for x in atrs if not math.isnan(x)][-1]
    p = d["c"][n - 1]
    now = d["t"][n - 1] if now is None else now
    e1, e2 = _ema(d["c"], P["ema"][0]), _ema(d["c"], P["ema"][1])
    slope = (e1[n - 1] - e1[n - 6]) / atr
    bias = "up" if (p > e1[n - 1] > e2[n - 1] and slope > .1) else "down" if (p < e1[n - 1] < e2[n - 1] and slope < -.1) else "flat"
    L = []

    def add(price, label, kind, st, top=None, bottom=None):
        top = price if top is None else top
        bottom = price if bottom is None else bottom
        if not math.isnan(price):
            L.append(dict(price=price, label=label, kind=kind, str=st, top=max(top, bottom), bottom=min(top, bottom)))

    key = _week if mode == "swing" else _day
    cur = key(d["t"][n - 1])
    pH = pL = None
    tH, tL = -math.inf, math.inf
    prev_key = None
    pH, pL = -math.inf, math.inf
    vs = vw = 0.0
    for i in range(n - 1, max(0, n - P["look"] * 3) - 1, -1):
        k = key(d["t"][i])
        if k == cur:
            tH, tL = max(tH, d["h"][i]), min(tL, d["l"][i])
        else:
            if prev_key is None:
                prev_key = k
            if k == prev_key:
                pH, pL = max(pH, d["h"][i]), min(pL, d["l"][i])
            else:
                break
    per = "week" if mode == "swing" else "day"
    if pH > -math.inf:
        add(pH, f"Prior {per} high", "ph", 4)
        add(pL, f"Prior {per} low", "pl", 4)
    if tH > -math.inf:
        nm = "Week" if mode == "swing" else "Today"
        add(tH, nm + " high", "th", 3)
        add(tL, nm + " low", "tl", 3)
    k = P["piv"]
    frm = max(k, n - P["look"])
    pivH, pivL = [], []
    for i in range(n - 1 - k, frm - 1, -1):
        hi = lo = True
        for j in range(i - k, i + k + 1):
            if d["h"][j] > d["h"][i]:
                hi = False
            if d["l"][j] < d["l"][i]:
                lo = False
        if hi:
            add(d["h"][i], "Swing high", "sh", 2)
            pivH.append(i)
        if lo:
            add(d["l"][i], "Swing low", "sl", 2)
            pivL.append(i)
    # order blocks
    obs = []
    for i in range(n - 5, max(1, n - P["look"]) - 1, -1):
        ai = atrs[i] if not math.isnan(atrs[i]) and atrs[i] else atr
        hiMax = max(d["h"][i + 1:i + 4])
        loMin = min(d["l"][i + 1:i + 4])
        bull = d["c"][i] < d["o"][i] and hiMax - d["c"][i] >= 1.6 * ai
        bear = d["c"][i] > d["o"][i] and d["c"][i] - loMin >= 1.6 * ai
        if not bull and not bear:
            continue
        mit = False
        for j in range(i + 4, n):
            if (d["c"][j] < d["l"][i]) if bull else (d["c"][j] > d["h"][i]):
                mit = True
                break
        if not mit and not any(o["bull"] == bull and o["i"] > i and o["i"] - i <= 3 for o in obs):
            obs.append(dict(i=i, bull=bull, top=d["h"][i], bottom=d["l"][i]))

    def near_ob(bull):
        c = [o for o in obs if o["bull"] == bull and abs((o["top"] + o["bottom"]) / 2 - p) <= 10 * atr
             and ((o["bottom"] <= p + .3 * atr) if bull else (o["top"] >= p - .3 * atr))]
        return sorted(c, key=lambda o: -o["i"])[:2]
    for o in near_ob(True):
        add((o["top"] + o["bottom"]) / 2, "Bull OB", "obd", 5, o["top"], o["bottom"])
    for o in near_ob(False):
        add((o["top"] + o["bottom"]) / 2, "Bear OB", "obs", 5, o["top"], o["bottom"])
    # liquidity and sweeps
    bsl, ssl, sweeps = [], [], []
    for i in pivH:
        lvl = d["h"][i]
        j = next((q for q in range(i + k + 1, n) if d["h"][q] > lvl), -1)
        if j < 0:
            bsl.append(dict(i=i, price=lvl))
        elif n - 1 - j <= 6 and d["c"][j] < lvl and all(c < lvl for c in d["c"][j:n]):
            sweeps.append(dict(side="BSL", price=lvl, wick=d["h"][j], j=j))
    for i in pivL:
        lvl = d["l"][i]
        j = next((q for q in range(i + k + 1, n) if d["l"][q] < lvl), -1)
        if j < 0:
            ssl.append(dict(i=i, price=lvl))
        elif n - 1 - j <= 6 and d["c"][j] > lvl and all(c > lvl for c in d["c"][j:n]):
            sweeps.append(dict(side="SSL", price=lvl, wick=d["l"][j], j=j))
    ups = sorted([x for x in bsl if x["price"] > p], key=lambda x: x["price"])
    dns = sorted([x for x in ssl if x["price"] < p], key=lambda x: -x["price"])
    bslUp, sslDn = (ups[0] if ups else None), (dns[0] if dns else None)
    if bslUp:
        add(bslUp["price"], "BSL", "bsl", 4)
    if sslDn:
        add(sslDn["price"], "SSL", "ssl", 4)
    step = 10 ** math.floor(math.log10(p)) / 100
    r0 = round(p / step) * step
    for q in range(-2, 3):
        add(r0 + q * step, "Round", "rn", 1)
    # merge near-duplicates (stable by price like Array.sort)
    L.sort(key=lambda x: x["price"])
    M = []
    zk = lambda kind: kind.startswith("z") or kind.startswith("ob")
    for l in L:
        q = M[-1] if M else None
        if q and abs(q["price"] - l["price"]) < .3 * atr and not (zk(q["kind"]) and zk(l["kind"])):
            if l["str"] > q["str"]:
                M[-1] = l
        else:
            M.append(l)
    dem = lambda l: l["kind"] in ("zd", "obd")
    sup0 = lambda l: l["kind"] in ("zs", "obs")
    liq = lambda l: l["kind"] in ("bsl", "ssl")
    sup = sorted([l for l in M if (False if liq(l) else (l["bottom"] <= p + .15 * atr) if dem(l) else False if sup0(l) else l["top"] <= p + .15 * atr)], key=lambda l: -l["top"])
    res = sorted([l for l in M if (False if liq(l) else (l["top"] >= p - .15 * atr) if sup0(l) else False if dem(l) else l["bottom"] >= p - .15 * atr)], key=lambda l: l["bottom"])
    dS = lambda l: max(0, p - l["top"]) / atr if l else math.inf
    dR = lambda l: max(0, l["bottom"] - p) / atr if l else math.inf
    hr = dt.datetime.fromtimestamp(now, dt.timezone.utc).hour
    active = (not P["sess"]) or (7 <= hr < 20)
    lively = not (atr < .55 * _med(atrs[-120:]))
    kk = n - 2
    rng = (d["h"][kk] - d["l"][kk]) or 1e-9
    body = abs(d["c"][kk] - d["o"][kk])
    lw = min(d["o"][kk], d["c"][kk]) - d["l"][kk]
    uw = d["h"][kk] - max(d["o"][kk], d["c"][kk])

    def trig(side, lv):
        if side == "BUY":
            if d["l"][kk] <= lv["top"] + .2 * atr and d["c"][kk] > lv["bottom"] and lw >= .45 * rng and d["c"][kk] >= d["l"][kk] + .6 * rng:
                return "rejection"
            return "reclaim" if (d["c"][kk - 1] < lv["top"] and d["c"][kk] > lv["top"] and body >= .5 * rng) else None
        if d["h"][kk] >= lv["bottom"] - .2 * atr and d["c"][kk] < lv["top"] and uw >= .45 * rng and d["c"][kk] <= d["h"][kk] - .6 * rng:
            return "rejection"
        return "reclaim" if (d["c"][kk - 1] > lv["bottom"] and d["c"][kk] < lv["bottom"] and body >= .5 * rng) else None
    sS = sup[0] if sup else None
    rR = res[0] if res else None
    side = lv = None
    okB = sS and dS(sS) <= P["near"] and bias != "down"
    okS = rR and dR(rR) <= P["near"] and bias != "up"
    if okB and (not okS or dS(sS) <= dR(rR)):
        side, lv = "BUY", sS
    elif okS:
        side, lv = "SELL", rR
    sweepTrig = False
    if sweeps:
        sw = sorted(sweeps, key=lambda s: -s["j"])[0]
        buyS = sw["side"] == "SSL"
        pseudo = dict(price=sw["price"], top=sw["price"], bottom=sw["wick"]) if buyS else dict(price=sw["price"], top=sw["wick"], bottom=sw["price"])
        pseudo.update(label="SSL sweep" if buyS else "BSL sweep", str=5, kind="sweep")
        dd = max(0, p - pseudo["top"]) / atr if buyS else max(0, pseudo["bottom"] - p) / atr
        if dd <= P["near"] * 1.5:
            side, lv, sweepTrig = ("BUY" if buyS else "SELL"), pseudo, True
    out = dict(state="WAIT", side=None, bias=bias, atr=atr, price=p, plan=None, alert=False, trigger=None, mode=mode)
    stretched = abs(p - e1[n - 1]) > 2.5 * atr
    if not active or not lively or not side:
        return out
    buy = side == "BUY"
    t = "sweep" if sweepTrig else trig(side, lv)
    over = stretched and t != "sweep"
    stop = lv["bottom"] - P["stop"] * atr if buy else lv["top"] + P["stop"] * atr
    if abs(p - stop) < P["minStop"] * atr:
        stop = p - P["minStop"] * atr if buy else p + P["minStop"] * atr
    risk = abs(p - stop)
    tp1 = p + P["minRR"] * risk if buy else p - P["minRR"] * risk
    liqT = bslUp if buy else sslDn
    useLiq = liqT and abs(liqT["price"] - p) >= (P["minRR"] + .3) * risk
    tp2 = liqT["price"] if useLiq else (p + P["tgt"] * risk if buy else p - P["tgt"] * risk)
    opp = next((l for l in (res if buy else sup) if l["str"] >= 3), None)
    room = (not opp) or ((opp["bottom"] - p) if buy else (p - opp["top"])) >= P["minRR"] * risk
    tooFar = risk > P["maxStop"] * atr
    broke = p < lv["bottom"] - .2 * atr if buy else p > lv["top"] + .2 * atr
    trendOk = bias == ("up" if buy else "down")
    out.update(side=side, trigger=t, trendAligned=trendOk, levelKind=lv["kind"])
    if broke or tooFar or not room or over:
        return out
    out["alert"] = mode == "swing" and bool(t) and trendOk
    out["state"] = "ENTER" if out["alert"] else "SETUP"
    out["plan"] = dict(entry=p, stop=stop, tp1=tp1, tp2=tp2, risk=risk) if out["alert"] else None
    return out
