"""Candidate live-entry timing gate. No order execution or changes to strategy parameters."""
import math

MAX_SIGNAL_AGE = 150  # seconds after confirmation; covers the 110s scanner interval
MAX_QUOTE_AGE = 120   # completed 1-minute candle close, not an executable bid/ask
MAX_ZONE_PCT = 0.25

def closed_minutes(candles, now):
    by_time = {}
    for x in candles or []:
        try:
            t = int(x["time"])
            if t % 60 or t + 60 > now: continue
            values = [float(x[k]) for k in ("open", "high", "low", "close")]
            o, h, l, c = values
            if not all(math.isfinite(v) and v > 0 for v in values) or l > min(o,c) or h < max(o,c): continue
            by_time[t] = dict(zip(("open","high","low","close"), values), time=t)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return [by_time[t] for t in sorted(by_time)]

def confirmation_time(sig):
    # Higher-TF signals are stamped with the final underlying 5m candle's OPEN.
    return int(sig["time"]) + (60 if str(sig.get("tf")) == "1" else 300)

def entry_gate(sig, minutes, now, zone_pct=0.25):
    confirmed = confirmation_time(sig)
    age = now - confirmed
    if age < 0: return "confirmation candle still forming", None
    if age > MAX_SIGNAL_AGE: return "signal expired", None
    rows = closed_minutes(minutes, now)
    if not rows: return "no completed 1m price", None
    quote_time = rows[-1]["time"] + 60
    if now - quote_time > MAX_QUOTE_AGE: return "stale price feed", None
    if quote_time < confirmed: return "price predates confirmation", None
    if sig.get("side") not in ("BUY","SELL"): return "invalid side", None
    sign = 1 if sig["side"] == "BUY" else -1
    entry, sl, tp = [float(sig[k]) for k in ("entry","sl","tp1")]
    risk = sign * (entry - sl)
    if not all(math.isfinite(v) for v in (entry, sl, tp)) or risk <= 0 or sign*(tp-entry) <= 0:
        return "invalid trade levels", None
    # Reject any already-invalidated move, even if price has returned to the zone.
    # The confirmation candle is excluded: market signals become known at its close.
    post = [x for x in rows if x["time"] >= confirmed]
    if len(post) != (quote_time-confirmed)//60: return "missing post-confirmation minutes", None
    for x in post:
        if (x["low"] <= sl or x["high"] >= tp) if sign == 1 else (x["high"] >= sl or x["low"] <= tp):
            return "stop or TP1 already touched", None
    px = rows[-1]["close"]
    width = min(MAX_ZONE_PCT, max(0, float(zone_pct))) * risk
    move = sign * (px-entry)
    if move > 1e-8 or move < -width-1e-8:
        return "price outside original entry zone", None
    return None, {"confirmed_at": confirmed, "quote_at": quote_time, "checked_at": now,
                  "signal_age_s": round(age, 1), "quote_age_s": round(now-quote_time, 1),
                  "reference_price": px, "entry_zone_low": min(entry,entry-sign*width),
                  "entry_zone_high": max(entry,entry-sign*width)}
