"""Paper-only trade plans for the five focus strategies, as tested on two years of spot gold.

Each strategy has its own entry (market or a limit order a fraction of the stop back), stop
width, and exit (single target, half at 2R then the rest, or a target with a 21:00 UTC close).
All levels are measured from the signal's original entry, exactly as the backtest did.
Nothing here touches live mode."""
import math

PIP = 0.10
EOD_HOUR = 21           # UTC
PULLBACK_WINDOW = 3600  # a limit order is cancelled an hour after the signal confirmed
FILL_VERSION = "pending-contiguous-mid-v2"
FILL_THROUGH = 0.05     # price must trade this far through the limit to count as filled

# depth: share of the stop distance the limit sits back from the signal entry (0 = market)
# stop: multiple of the strategy's own stop distance
# exit: "single" (all out at tp R), "part" (half at tp1 R, stop to entry, rest at tp R), "eod" (tp R or close at 21:00 UTC)
CONFIG = {
    "Donchian breakout 15m (50) \u26a1": {"depth": .25, "stop": 1.0, "exit": "eod", "tp1": 2, "tp": 10},
    "London breakout 15m (midpoint stop)": {"depth": 0, "stop": 1.0, "exit": "part", "tp1": 2, "tp": 5},
    "Hazway SDP 5m (swing 7)": {"depth": 0, "stop": 1.5, "exit": "part", "tp1": 2, "tp": 6},
    "VWAP pullback 15m": {"depth": 0, "stop": 1.25, "exit": "single", "tp1": 2, "tp": 5},
    "London ORB 15m (retest)": {"depth": .15, "stop": 1.25, "exit": "single", "tp1": 2, "tp": 5},
    "Liquidity sweep 15m (wick 0.6)": {"depth": 0, "stop": 1.0, "exit": "part", "tp1": 2, "tp": 5},
}
NAMES = list(CONFIG)


def applies(strat):
    return strat in CONFIG


def cfg_for(setup):
    """Config for a stored call, found from its setup text."""
    for n, c in CONFIG.items():
        if n in (setup or ""):
            return c
    return None


def r_tp2(c):
    """R banked when the final target is hit, measured against the real stop distance."""
    d = c["depth"]
    full = (c["tp"] + d) / (1 - d)
    if c["exit"] == "part":
        return round(0.5 * ((c["tp1"] + d) / (1 - d)) + 0.5 * full, 4)
    return round(full, 4)


def r_be(c):
    d = c["depth"]
    return round(0.5 * (c["tp1"] + d) / (1 - d), 4) if c["exit"] == "part" else 0.0


def eod_for(t):
    d = int(t) // 86400 * 86400 + EOD_HOUR * 3600
    return d if d > t + 600 else d + 86400


def plan(sig, now_ts=None):
    """Return the plan for a confirmed signal, or a string with the reason it can't be traded.

    The plan holds entry, sl, tp1, tp2, risk_pips, pending (limit order) and eod_at."""
    c = CONFIG.get(sig.get("strat"))
    if not c:
        import paper_lineup as PL
        if sig.get("strat") in PL._proven_names():      # proven extras trade the plan they were scanned with: own stop, 2R half off, 3R
            return None
        return "not a focus strategy"
    try:
        side = 1 if sig["side"] == "BUY" else -1
        e0 = float(sig.get("chased_from", sig["entry"]))
        px = float(sig["entry"])
        dist = abs(e0 - float(sig["sl"])) * c["stop"]
    except (KeyError, TypeError, ValueError):
        return "invalid signal levels"
    if not (math.isfinite(dist) and math.isfinite(e0) and dist >= 0.5):
        return "stop too tight for the tested plan"
    sl = round(e0 - side * dist, 2)
    t2 = round(e0 + side * c["tp"] * dist, 2)
    t1 = round(e0 + side * c["tp1"] * dist, 2)
    pending = c["depth"] > 0
    entry = round(e0 - side * c["depth"] * dist, 2) if pending else round(px, 2)
    if not pending and not (side * (entry - sl) > .5 and side * (t1 - entry) > 0):
        return "price already past the first target"
    out = {"entry": entry, "sl": sl, "tp1": t2 if c["exit"] in ("single", "eod") else t1, "tp2": t2,
           "risk_pips": round(abs(entry - sl) / PIP, 1), "pending": pending, "cancel_level": t1,
           "e0": e0, "exit": c["exit"], "depth": c["depth"], "stop_mult": c["stop"]}
    return out


def apply(sig):
    """Rewrite a signal in place with its tested plan. Returns None or a reason to reject."""
    p = plan(sig)
    if p is None:
        return None
    if isinstance(p, str):
        return p
    sig.update({k: p[k] for k in ("entry", "sl", "tp1", "tp2", "risk_pips")})
    sig["paper_v2"] = {k: p[k] for k in ("pending", "cancel_level", "e0", "exit", "depth", "stop_mult")}
    return None


def scan_fill(minutes, sig, ca, *, now=None):
    """Walk only consecutive completed minutes from confirmation.

    Fill-through, stop-first on fill, target-before-fill and the one-hour
    deadline are unchanged. A missing/invalid/conflicting minute leaves the
    path unknown; later extrema cannot fabricate a fill or expiry.
    Returns waiting, data_gap (first unverified minute), filled, stopped, cancel.
    """
    from strong_policy import closed_minutes
    minutes=list(minutes or [])
    if type(ca) is not int or ca%60:
        return "data_gap",ca
    if now is None:
        # Compatibility for direct research callers supplying closed bars.
        times=[]
        for b in minutes or []:
            try:
                t=float(b["time"])
                if math.isfinite(t) and t%60==0:times.append(t)
            except (KeyError,TypeError,ValueError,OverflowError):continue
        now=max(times,default=ca-60)+60
    by={b["time"]:b for b in closed_minutes(minutes,now)}
    side=1 if sig["side"]=="BUY" else -1
    lim,sl,t1=float(sig["entry"]),float(sig["sl"]),float(sig["paper_v2"]["cancel_level"])
    deadline=ca+PULLBACK_WINDOW
    upto=min(deadline,int(now)//60*60)
    for t in range(ca,upto,60):
        b=by.get(t)
        if b is None:return "data_gap",t
        adv=b["low"] if side==1 else b["high"]
        fav=b["high"] if side==1 else b["low"]
        if side*(adv-lim)<=-FILL_THROUGH:
            return ("stopped",t) if side*(adv-sl)<=0 else ("filled",t)
        if side*(fav-t1)>=0:
            return "cancel","price reached the first target before the pullback"
    if upto>=deadline:return "cancel","limit order expired after an hour"
    return "waiting",None
