"""A 1-10 strength rating shown on a trade alert. Display only: it never changes whether a trade is sent."""
import confluence

def price_points(sig, candles, long_history=None):
    bars = list(candles or [])
    if bars:
        bars = [x for x in (long_history or []) if x["time"] < bars[0]["time"]] + bars
    t = int(sig["time"])
    bars = [x for x in bars if x["time"] <= t][-3000:]
    if len(bars) < confluence.MIN_BARS or t - bars[-1]["time"] > 900: return None
    want = 1 if sig["side"] == "BUY" else -1
    return sum(v == want for v in confluence.features(bars).values())

def team_points(sig):
    council = sig.get("council") or {}
    if council.get("votes"):
        support = council.get("support") or 0
        agree = {v["agent"] for v in council["votes"] if v.get("agent") in ("structure", "liquidity", "smc", "atlas")
                 and v.get("dir") == sig["side"] and v.get("conf", 0) >= 55 and not v.get("veto")}
        return (2 if support >= 90 else 1 if support >= 80 else 0) + (2 if len(agree) >= 3 else 1 if len(agree) == 2 else 0)
    mtf = (sig.get("strategy_direct") or {}).get("timeframe_review") or {}
    return int(mtf["aligned"]) if "aligned" in mtf else None

def rate(sig, candles, long_history=None):
    """1-10, or None when there isn't enough evidence to give an honest number."""
    try:
        price, team = price_points(sig, candles, long_history), team_points(sig)
        if price is None: return None
        if team is None:
            # Strategy trades are sent before the team has voted: score them on the four chart checks alone.
            if not (sig.get("strategy_direct") or {}).get("verified"): return None
            # Scored on what actually won over 9 months: 3 of 4 checks agreeing did best,
            # all 4 did clearly worse (the move has often already happened).
            return (4, 3, 6, 8, 5)[price]
        return max(1, min(10, int(price * 1.5 + min(4, team) + 0.5)))
    except Exception:
        return None

def label(n):
    return "Very strong" if n >= 9 else "Strong" if n >= 7 else "Decent" if n >= 5 else "Weak"
