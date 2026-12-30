"""Canonical read-only trading context used by the Scanner and Trade Room.

Advisory research only. Never modifies strategy gates, emits signals or publishes
orders. A video demonstrates concepts, not the original private algorithm.
"""
from scanner.elder_context import _price_window
import math


def _num(v):
    return type(v) in (int, float) and math.isfinite(v)


def _h1_window(snapshot,end,count=30):
    # Gold has a scheduled daily pause. Do not require 30 uninterrupted
    # clock-hours (impossible in normal sessions), and never fill the pause.
    from agent_market_data import scheduled_closed
    rows=[]
    for t in range(end-3600,end-96*3600,-3600):
        if any(scheduled_closed(x,"OANDA") for x in range(t,t+3600,60)):
            continue  # omit any session-closure/partial H1 bucket
        cov,bar=_price_window(snapshot,60,t+3600,1)
        if cov["state"]!="complete":return []
        rows.extend(bar)
        if len(rows)==count:return list(reversed(rows))
    return []


def h1_poi(snapshot, now, price):
    """Independent H1 FVG + confirmed swing break, distal-anchored 100-pip model.

    The fixed-width research zone is distinct from the actual FVG and the
    scanner's canonical zones. Require gap-free H1 within scheduled sessions and subsequent M15
    evidence. No future pivot, wick-only break, or silent promotion.
    """
    if not snapshot or not _num(price) or price <= 0:
        return None
    end = int(now)//3600*3600
    rows=_h1_window(snapshot,end)
    if len(rows)!=30:return None
    from smc import swings
    for i in range(len(rows)-1, max(8, len(rows)-9), -1):
        a, b, c = rows[i-2:i+1]
        if b["time"]-a["time"]!=3600 or c["time"]-b["time"]!=3600:continue
        hs, ls = swings(rows[:i-1], k=3)  # pivot known before either breakout bar
        # Flat/tied prices are not distinct structural pivots.
        hs=[(j,p) for j,p in hs if rows[j+3]["time"]-rows[j-3]["time"]==6*3600 and all(p>rows[k]["high"] for k in range(j-3,j+4) if k!=j)]
        ls=[(j,p) for j,p in ls if rows[j+3]["time"]-rows[j-3]["time"]==6*3600 and all(p<rows[k]["low"] for k in range(j-3,j+4) if k!=j)]
        if hs and c["low"] > a["high"] and c["close"] > hs[-1][1] and (a["close"] <= hs[-1][1] < b["close"] or b["close"] <= hs[-1][1] < c["close"]):
            side, gap_lo, gap_hi, edge, swing = "demand", a["high"], c["low"], a["high"], hs[-1][1]
            lo, hi = edge, edge+10
        elif ls and c["high"] < a["low"] and c["close"] < ls[-1][1] and (a["close"] >= ls[-1][1] > b["close"] or b["close"] >= ls[-1][1] > c["close"]):
            side, gap_lo, gap_hi, edge, swing = "supply", c["high"], a["low"], a["low"], ls[-1][1]
            lo, hi = edge-10, edge
        else:
            continue
        if lo<=0: continue
        known=c["time"]+3600
        # Every subsequent completed M15 must be observable before calling it active.
        end15=int(now)//900*900
        n=(end15-known)//900
        after=[]
        if n:
            follow,after=_price_window(snapshot,15,end15,n)
            if follow["state"]!="complete": continue
        invalid=any(r["close"]<lo if side=="demand" else r["close"]>hi for r in after)
        if invalid: continue
        return {"kind":"H1 FVG + confirmed swing break","side":side,"bottom":lo,"top":hi,
                "distal":edge,"fvg_bottom":gap_lo,"fvg_top":gap_hi,"swing_break":swing,
                "born":known,"distance":max(0, price-hi,lo-price),"at_zone":lo<=price<=hi,
                "source":"OANDA completed H1 and M15","width_pips":100,"touch_bars":sum(r["high"]>=lo and r["low"]<=hi for r in after),
                "scope":"Independent fixed-width research model; not a canonical scanner zone or entry call."}
    return None


def compose(*, quote, poi, analysis, verdict, fundamentals, scanner, charts, previous_levels, snapshot, now):
    """Select advisory evidence once, so all views display the same logic."""
    price=quote.get("price")
    common={"version":"shared-trade-plan-v1","as_of":now,
            "scope":"Read-only context. Strategy Direct remains the sole paper-signal authority.",
            "verdict":verdict,"fundamental_bias":fundamentals.get("bias"),
            "amd":analysis.get("amd",{}),"scanner_context":scanner,
            "poi":None,"research_poi":None,"targets":[],"draws":[]}
    if not _num(price) or quote.get("state")!="streaming":
        return {**common,"state":"unavailable","coach":"Fresh OANDA price required; wait for the feed."}
    side={"bullish structure":"demand","bearish structure":"supply"}.get(verdict)
    zones=poi.get("zones",[]) if poi.get("state")=="observed" else []
    # Prefer an aligned active zone, then aligned watch zone; never relabel
    # a countertrend zone as aligned or override the strategy engine.
    aligned=[z for z in zones if side is None or z["side"]==side]
    selected=next((z for z in aligned if z["at_zone"]),None) or next(iter(aligned),None) or next(iter(zones),None)
    if selected:
        selected={**selected,"alignment":"aligned" if side and selected["side"]==side else "countertrend" if side else "mixed",
                  "provenance":"canonical scanner zone"}
    research=h1_poi(snapshot,now,price)
    coach=poi.get("next","Wait for verified context.")
    if selected:
        coach=("Wait for a completed M1 reclaim and structure confirmation; a touch is not entry."
               if selected["at_zone"] else "Monitor the selected zone; wait for retest and confirmation. Do not chase.")
        if selected["alignment"]=="countertrend": coach="Countertrend zone. "+coach
    elif research:
        coach="H1 research zone only. No canonical scanner setup; wait for independent confirmation."
    direction=1 if side=="demand" else -1 if side=="supply" else 0
    # Mixed context must not manufacture one directional target plan.
    targets=[];draws=[]
    if direction:
        t=analysis.get("targets",{})
        def still_ahead(rows,sign):
            return [r for r in rows if _num(r.get("price")) and sign*(r["price"]-price)>0]
        prior=[{**r,"provenance":"observed historical price; not evidence of resting orders or unswept liquidity"} for r in previous_levels]
        observed=still_ahead(t.get("observed_above" if direction>0 else "observed_below",[])+prior,direction)
        counter=still_ahead(t.get("observed_below" if direction>0 else "observed_above",[])+prior,-direction)
        observed.sort(key=lambda r:abs(r["price"]-price));counter.sort(key=lambda r:abs(r["price"]-price))
        first=next(iter(observed),None)
        htf=next((r for r in observed if r.get("tf_minutes",0)>=60 and first and direction*(r["price"]-first["price"])>0),None)
        if htf is None and first:
            htf=next((r for r in observed if direction*(r["price"]-first["price"])>0),None)
        draws=[{"label":"First draw","level":first},{"label":"Countertrend draw","level":next(iter(counter),None)},
               {"label":"HTF / next structural objective","level":htf}]
        if first: targets.append({"slot":1,"kind":"observed","level":first})
        if htf: targets.append({"slot":2,"kind":"observed","level":htf})
        base=htf or first
        # Use verified exact H4 range, not an arbitrary client-side projection.
        if base and snapshot:
            cov,h4=_price_window(snapshot,240,int(now)//14400*14400,10)
            if cov["state"]=="complete":
                width=sum(b["high"]-b["low"] for b in h4)/len(h4)
                if width>0:
                    for i in (1,2):
                        px=base["price"]+direction*i*width
                        if px>0: targets.append({"slot":i+2,"kind":"projected","level":{"price":px,"name":f"{i} × recent H4 average range","provenance":"hypothetical extension from observed objective"}})
    return {**common,"state":"observed","poi":selected,"research_poi":research,
            "coach":coach,"targets":targets,"draws":draws}
