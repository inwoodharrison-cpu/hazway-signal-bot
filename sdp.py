"""
Hazway SDP logic in Python — mirrors hazway_sdp_bot.pine so the dashboard chart
shows the same trendlines, sweeps and signals as TradingView.
candles: list of dicts {time (unix s), open, high, low, close}, oldest first.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

LDN = ZoneInfo("Europe/London")

def compute(c, piv=5, sweep_lookback=30, pip=0.10, max_sl=80, buf=5, rr1=2.0, rr2=3.0,
            sess=(7, 20), use_sess=True):
    n = len(c)
    markers, signals = [], []
    last_h = prev_h = last_l = prev_l = None   # (bar, price)
    bull = bear = None                          # [start_bar, extreme]
    tl_hist = []                                # trendline segments drawn
    for j in range(n):
        i = j - piv                              # pivot candidate now confirmed
        if i >= piv:
            win = c[i - piv:j + 1]
            if c[i]["high"] == max(x["high"] for x in win) and c[i]["high"] > max(x["high"] for x in c[i - piv:i]):
                prev_h, last_h = last_h, (i, c[i]["high"])
                if prev_h: tl_hist.append(("res", prev_h, last_h))
            if c[i]["low"] == min(x["low"] for x in win) and c[i]["low"] < min(x["low"] for x in c[i - piv:i]):
                prev_l, last_l = last_l, (i, c[i]["low"])
                if prev_l: tl_hist.append(("sup", prev_l, last_l))

        def tl(a, b):
            if a and b and a[0] != b[0]:
                return b[1] + (b[1] - a[1]) / (b[0] - a[0]) * (j - b[0])
            return None
        sup, res = tl(prev_l, last_l), tl(prev_h, last_h)

        bull_on = bull and j - bull[0] <= sweep_lookback
        bear_on = bear and j - bear[0] <= sweep_lookback
        if sup is not None and c[j]["low"] < sup and j > last_l[0] + piv:
            if bull_on: bull[1] = min(bull[1], c[j]["low"])
            else:
                bull = [j, c[j]["low"]]
                markers.append({"time": c[j]["time"], "position": "belowBar", "color": "#3dffa2", "shape": "circle", "text": "sweep"})
        if res is not None and c[j]["high"] > res and j > last_h[0] + piv:
            if bear_on: bear[1] = max(bear[1], c[j]["high"])
            else:
                bear = [j, c[j]["high"]]
                markers.append({"time": c[j]["time"], "position": "aboveBar", "color": "#ff4d6d", "shape": "circle", "text": "sweep"})
        bull_on = bull and j - bull[0] <= sweep_lookback
        bear_on = bear and j - bear[0] <= sweep_lookback

        h = datetime.fromtimestamp(c[j]["time"], timezone.utc).astimezone(LDN).hour
        in_sess = (not use_sess) or (sess[0] <= h < sess[1])
        if j == 0: continue
        cl, pc = c[j]["close"], c[j - 1]["close"]

        for side in ("BUY", "SELL"):
            if side == "BUY":
                ok = bull_on and last_h and cl > last_h[1] and pc <= last_h[1]
                ext = bull[1] if ok else None
            else:
                ok = bear_on and last_l and cl < last_l[1] and pc >= last_l[1]
                ext = bear[1] if ok else None
            if not (ok and in_sess): continue
            sl = ext - buf * pip if side == "BUY" else ext + buf * pip
            risk = abs(cl - sl); rp = risk / pip
            up = side == "BUY"
            if rp <= max_sl and risk > 0:
                tp1 = cl + risk * rr1 if up else cl - risk * rr1
                tp2 = cl + risk * rr2 if up else cl - risk * rr2
                signals.append({"time": c[j]["time"], "side": side, "entry": round(cl, 2), "sl": round(sl, 2),
                                "tp1": round(tp1, 2), "tp2": round(tp2, 2), "risk_pips": round(rp, 1)})
                markers.append({"time": c[j]["time"], "position": "belowBar" if up else "aboveBar",
                                "color": "#3dffa2" if up else "#ff4d6d", "shape": "arrowUp" if up else "arrowDown",
                                "text": f"{side} {cl:.2f}"})
            else:
                markers.append({"time": c[j]["time"], "position": "belowBar" if up else "aboveBar",
                                "color": "#5f74a8", "shape": "square", "text": f"skip {rp:.0f}p"})
            if up: bull = None
            else: bear = None

    # last 6 trendlines, extended to the latest bar
    lines = []
    for kind, a, b in tl_hist[-6:]:
        slope = (b[1] - a[1]) / (b[0] - a[0])
        lines.append({"kind": kind, "points": [{"time": c[a[0]]["time"], "value": a[1]},
                                               {"time": c[n - 1]["time"], "value": b[1] + slope * (n - 1 - b[0])}]})
    markers.sort(key=lambda m: m["time"])
    return {"markers": markers, "signals": signals, "lines": lines,
            "armed": "BUY" if bull_on else "SELL" if bear_on else None}
