"""Closed-bar HayZ-inspired research context. No signal, trade, or gate.

Trusted adapter supplies OANDA XAUUSD MID snapshots using elder_context's
contract. All labels are transparent provisional price-action heuristics,
not evidence of intent, real order flow, or a forecast.
"""
from statistics import median
from scanner.elder_context import _price_window, _valid_snapshot, _number
from trading_intelligence import aggregate

VERSION = "trade-room-advisory-v1"
SCOPE = ("Closed OANDA XAUUSD MID bars only. AMD is a descriptive range/sweep/"
         "follow-through heuristic, not proof of manipulation or an entry signal. "
         "Liquidity levels are observed prior prices, not resting orders; "
         "hypothetical projections are separate and are not forecasts.")
MAX_AGE = 120
RANGE_BARS = 12
BASELINE_BARS = 12
MONITOR_BARS = 6
LEVEL_BARS = 20


def _range(rows):
    return min(r["low"] for r in rows), max(r["high"] for r in rows)


def _compression(rows, i):
    """The 12 bars ending before i, compared to the preceding 12 bars."""
    if i < RANGE_BARS + BASELINE_BARS:
        return None
    base = rows[i-RANGE_BARS-BASELINE_BARS:i-RANGE_BARS]
    window = rows[i-RANGE_BARS:i]
    lo,hi = _range(window)
    normal = median(b["high"]-b["low"] for b in base)
    if normal <= 0 or not hi > lo or hi-lo > 3*normal:
        return None
    return {"lo":lo,"hi":hi,"scale":normal,"start_s":window[0]["time"],
            "established_at_s":window[-1]["time"]+300}


def amd(rows):
    """Only the last three completed 5m bars can be a reaction, no lookahead."""
    ind={"phase":"indeterminate","direction":"unknown","reason":"no compressed-range sequence"}
    for i in range(len(rows)-1,max(23,len(rows)-4),-1):
        box=_compression(rows,i)
        if box is None: continue
        b=rows[i];lo,hi=box["lo"],box["hi"];margin=.05*box["scale"]
        # First reaction must reclaim a prior level on the same completed bar.
        down=b["low"]<lo-margin and b["close"]>lo
        up=b["high"]>hi+margin and b["close"]<hi
        if not (up or down): continue
        base={"range":box,"sweep_at_s":b["time"]+300,
              "criterion":"12-bar compressed range, 5% median-range breach and closed reclaim"}
        if up and down:
            return {**ind,**base,"reason":"both boundaries swept on one candle"}
        side="up" if down else "down";follow=rows[i+1:]
        # If multiple subsequent candles cross either threshold, temporal
        # ordering matters; an invalidated sequence is not distribution.
        for c in follow:
            if (down and c["close"]<=lo) or (up and c["close"]>=hi):
                return {**ind,**base,"reason":"reclaim invalidated by later close"}
        if follow and ((down and follow[-1]["close"]>hi) or (up and follow[-1]["close"]<lo)):
            return {**base,"phase":"distribution","direction":side,"confirmed_at_s":follow[-1]["time"]+300,
                    "reason":"subsequent closed displacement beyond opposite range boundary"}
        return {**base,"phase":"manipulation","direction":"unknown","reason":"closed sweep/reclaim; no opposite range close confirmed"}
    box=_compression(rows,len(rows))
    if box is not None:
        return {"phase":"accumulation","direction":"unknown","range":box,"reason":"12-bar range <= 3x preceding median bar range"}
    return ind


def liquidity(rows,tf):
    """Freeze actual earlier range extremes, then classify six later bars."""
    if len(rows)!=LEVEL_BARS+MONITOR_BARS:return []
    prior,after=rows[:LEVEL_BARS],rows[LEVEL_BARS:]
    step=tf*60
    out=[]
    for key,side in (("high","above"),("low","below")):
        origin=(max if key=="high" else min)(prior,key=lambda b:b[key])
        price=origin[key];ev=[]
        for b in after:
            extreme=b[key]
            if (extreme>price if key=="high" else extreme<price):
                state="swept_reclaimed" if (b["close"]<price if key=="high" else b["close"]>price) else "breached"
                ev.append({"state":state,"closed_at_s":b["time"]+step})
            elif extreme==price:
                ev.append({"state":"touched","closed_at_s":b["time"]+step})
        out.append({"name":f"{tf}m prior {LEVEL_BARS}-bar {key}","price":price,"tf_minutes":tf,
                    "side_of_range":side,"origin_open_s":origin["time"],
                    "established_at_s":prior[-1]["time"]+step,"monitor_start_s":after[0]["time"],
                    "monitor_end_s":after[-1]["time"]+step,"events":ev,
                    "state":ev[-1]["state"] if ev else "untouched_in_observed_window",
                    "provenance":"observed_prior_range_extreme"})
    return out


def observe(snapshot,cutoff):
    out={"version":VERSION,"scope":SCOPE,"state":"unavailable","amd":{"phase":"indeterminate"},
         "liquidity":[],"targets":{"observed_above":[],"observed_below":[],"projected":[]},"coverage":{}}
    if not _number(cutoff) or cutoff<360*60 or not _valid_snapshot(snapshot,cutoff) or snapshot["price_basis"]!="mid":
        return {**out,"reason":"invalid snapshot, source, or clock"}
    if cutoff-snapshot["observed_at"]>MAX_AGE:
        return {**out,"reason":"stale snapshot"}
    end=int(cutoff)//300*300
    cov,m1=_price_window(snapshot,1,end,180)
    out["coverage"]["1"]=cov
    if cov["state"]!="complete":
        return {**out,"reason":"primary M1 window incomplete"}
    fives=aggregate(m1,5)
    if len(fives)!=36:return {**out,"reason":"complete 5m aggregation unavailable"}
    px=fives[-1]["close"];out.update(state="observed",as_of_s=cutoff,reference_closed_at_s=end,reference_price=px,amd=amd(fives))
    for tf in (5,15,60,240):
        if tf==5:
            rows=fives[-26:]
            out["coverage"][str(tf)]={"state":"complete","source":"contiguous native M1 aggregation","end_exclusive_s":end}
        else:
            cov,rows=_price_window(snapshot,tf,int(cutoff)//(tf*60)*(tf*60),26)
            out["coverage"][str(tf)]=cov
            if cov["state"]!="complete":continue
        out["liquidity"].extend(liquidity(rows,tf))
    out["liquidity"].sort(key=lambda l:(abs(l["price"]-px),-l["tf_minutes"],l["name"]))
    for rank,l in enumerate(out["liquidity"],1):
        l["rank"]=rank;l["distance"]=abs(l["price"]-px)
        if l["state"]=="untouched_in_observed_window" and l["price"]!=px:
            out["targets"]["observed_above" if l["price"]>px else "observed_below"].append(
                {k:l[k] for k in ("name","price","tf_minutes","origin_open_s","established_at_s","provenance","rank")})
    box=out["amd"].get("range")
    if box:
        width=box["hi"]-box["lo"]
        out["targets"]["projected"]=[{"price":box["hi"]+width,"provenance":"hypothetical_range_width_extension","basis_range":box},
            *([{"price":box["lo"]-width,"provenance":"hypothetical_range_width_extension","basis_range":box}] if box["lo"]>width else [])]
    return out
