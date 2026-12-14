"""Experimental order-block reaction scanner. All input candles must be closed.
No broker calls, no order execution. Timestamps are candle opens (UTC seconds).
Parameters are test hypotheses, not validated trading edge.
"""
import math

def aggregate(c5, tf):
    """Strict complete, contiguous buckets; timestamp at bucket open."""
    groups = {}
    for x in c5:
        t = int(x["time"])
        if t % 300: continue
        groups.setdefault(t // (tf*60), {})[t] = x
    out = []
    for bucket, rows in sorted(groups.items()):
        start = bucket*tf*60
        stamps = list(range(start, start+tf*60, 300))
        if not all(t in rows for t in stamps): continue
        b = [rows[t] for t in stamps]
        out.append(dict(time=start, open=b[0]["open"], close=b[-1]["close"],
                        high=max(x["high"] for x in b), low=min(x["low"] for x in b)))
    return out

def mean_range(b):
    return sum(x["high"]-x["low"] for x in b)/len(b) if b else 0

def discover(c5, tf=15):
    """Last opposing candle before a displacement close beyond prior structure."""
    b = aggregate(c5, tf)
    zones = []
    for i in range(15,len(b)):
        prev, impulse = b[i-1], b[i]
        a = mean_range(b[i-15:i-1])
        if a <= 0 or abs(impulse["close"]-impulse["open"]) < 1.3*a: continue
        if impulse["time"] != prev["time"]+tf*60: continue
        bull = prev["close"] < prev["open"] and impulse["close"] > impulse["open"] and impulse["close"] > max(x["high"] for x in b[i-7:i])
        bear = prev["close"] > prev["open"] and impulse["close"] < impulse["open"] and impulse["close"] < min(x["low"] for x in b[i-7:i])
        if not (bull or bear): continue
        zones.append(dict(id=f"{tf}:{prev['time']}:{'BUY' if bull else 'SELL'}",
                          tf=tf, side="BUY" if bull else "SELL", bottom=prev["low"],
                          top=prev["high"], formed_at=impulse["time"]+tf*60,
                          strength=round(abs(impulse["close"]-impulse["open"])/a,2)))
    return zones

def reaction(zone, c5, max_wait_bars=3):
    """First retest -> closed rejection -> later close beyond prior micro structure.
    Any breach of the far edge invalidates the zone; only one first-touch opportunity.
    """
    sign = 1 if zone["side"] == "BUY" else -1
    lo, hi = zone["bottom"], zone["top"]
    edge = hi if sign==1 else lo
    touch = reject = None
    trigger = None
    extreme = None
    after = [x for x in c5 if x["time"] >= zone["formed_at"]]
    for i,x in enumerate(after):
        if x["low"] <= lo if sign==1 else x["high"] >= hi:
            return dict(zone, state="INVALIDATED")
        if touch is None:
            if x["low"] <= hi and x["high"] >= lo:
                touch = i
                extreme = x["low"] if sign==1 else x["high"]
            else: continue
        if i-touch > max_wait_bars: return dict(zone,state="EXPIRED")
        extreme = min(extreme,x["low"]) if sign==1 else max(extreme,x["high"])
        if reject is None:
            span = x["high"]-x["low"]
            wick = min(x["open"],x["close"])-x["low"] if sign==1 else x["high"]-max(x["open"],x["close"])
            if span > 0 and sign*(x["close"]-edge)>0 and sign*(x["close"]-x["open"])>0 and wick >= .20*span:
                reject=i
                prior=after[max(0,i-3):i+1]
                trigger=max(z["high"] for z in prior) if sign==1 else min(z["low"] for z in prior)
            continue
        if sign*(x["close"]-trigger)>0 and sign*(x["close"]-x["open"])>0:
            # Risk is measured beyond the whole zone, not a cosmetically tight stop.
            a=mean_range(after[max(0,i-13):i+1])
            stop=lo-.15*a if sign==1 else hi+.15*a
            risk=sign*(x["close"]-stop)
            # One alert candidate on the confirming bar only.
            if not 1.5 <= risk <= 8.0 or sign*(x["close"]-edge) > .65*a:
                return dict(zone,state="REJECTED_RISK_OR_CHASE")
            # If a later completed bar exists, do not recreate the old candidate.
            if i != len(after)-1: return dict(zone,state="CONSUMED")
            return dict(zone,state="CONFIRMED",time=x["time"],entry=round(x["close"],2),
                        sl=round(stop,2),tp1=round(x["close"]+sign*2*risk,2),
                        tp2=round(x["close"]+sign*3*risk,2),risk_pips=round(risk/.1,1),
                        touched_at=after[touch]["time"],rejected_at=after[reject]["time"],
                        structure_level=trigger)
    state="WATCHING" if touch is None else "TOUCHED" if reject is None else "REJECTED_WAIT_BOS"
    return dict(zone,state=state)

def scan(c5, tfs=(15,60)):
    """Candidates and nearby unconsumed zones. No look-ahead from later bars."""
    if not c5:return []
    px=c5[-1]["close"]
    zones=[reaction(z,c5) for tf in tfs for z in discover(c5,tf)]
    live=[z for z in zones if z["state"] in ("WATCHING","TOUCHED","REJECTED_WAIT_BOS","CONFIRMED")]
    live.sort(key=lambda z:(0 if z["state"]=="CONFIRMED" else 1,abs(px-(z["top"]+z["bottom"])/2),-z["tf"]))
    return live

def technical_gate(candidate, structure, opposing_zones):
    """Conservative trend-continuation trial, not a reversal strategy."""
    wanted="UP" if candidate["side"]=="BUY" else "DOWN"
    tfs=(structure or {}).get("tfs") or {}
    if any((tfs.get(k) or {}).get("trend")!=wanted for k in ("H4","H1")):
        return "H4/H1 trend not aligned"
    sign=1 if candidate["side"]=="BUY" else -1
    for z in opposing_zones:
        if z["side"]==candidate["side"] or z["state"]!="WATCHING": continue
        edge=z["bottom"] if sign==1 else z["top"]
        if 0 <= sign*(edge-candidate["entry"]) < sign*(candidate["tp1"]-candidate["entry"]):
            return "opposing order block before TP1"
    return None
