"""Frozen four-timeframe advisory evidence; never authorizes or blocks a trade."""
import math
import json
from execution_plan import aggregate, swings
from strong_policy import closed_minutes, confirmed_at
VERSION="mtf-advisory-v1"

def native_closed(history, tf, cutoff):
    out={}
    for b in (history or {}).get(tf,[]):
        try:
            if b.get("complete") is not True: continue
            t=int(b["time"])
            o,h,l,c=(float(b[k]) for k in ("open","high","low","close"))
            if t%(tf*60) or t+tf*60>cutoff or not all(math.isfinite(x) and x>0 for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h: continue
            out[t]=dict(time=t,open=o,high=h,low=l,close=c)
        except (KeyError,ValueError,TypeError,OverflowError): continue
    return [out[t] for t in sorted(out)]

def ema(values,period):
    x=sum(values[:period])/period
    for v in values[period:]: x+=(v-x)*2/(period+1)
    return x

def stage(direction, rows, tf, cutoff, **extra):
    return dict(direction=direction,bars=len(rows),closed_at=rows[-1]["time"]+tf*60 if rows else None,**extra)

def usable(rows,tf,cutoff,minimum):
    return len(rows)>=minimum and 0<=cutoff-(rows[-1]["time"]+tf*60)<tf*60

def context(minutes,history,cutoff):
    m=closed_minutes(minutes,cutoff)
    bars={tf:aggregate(m,tf,cutoff) for tf in (5,15)}
    for tf in (60,240):
        bars[tf]=native_closed(history,tf,cutoff)
        # Never fill gaps or splice providers. Local aggregation is a fallback
        # only when native history is unavailable; it is the same OANDA minutes.
        if not usable(bars[tf],tf,cutoff,50 if tf==240 else 12):
            alt=aggregate(m,tf,cutoff)
            if usable(alt,tf,cutoff,50 if tf==240 else 12): bars[tf]=alt
    b=bars[240]; d="UNAVAILABLE"
    if usable(b,240,cutoff,50):
        c=[x["close"] for x in b]; fast,slow=ema(c,20),ema(c,50)
        d="BUY" if c[-1]>fast>slow else "SELL" if c[-1]<fast<slow else "NEUTRAL"
    four=stage(d,b,240,cutoff,rule="close / EMA20 / EMA50 alignment")
    b=bars[60]; d="UNAVAILABLE"
    event=None; prior=None; highs=[]; lows=[]
    if usable(b,60,cutoff,12):
        # Confirm each fractal only on two subsequent CLOSED candles; do not
        # treat a weekend/history gap as a pivot confirmation.
        ix={x["time"]:i for i,x in enumerate(b)}
        piv=[]
        for x in swings(b,60):
            i=ix[x["time"]]; near=b[i-2:i+3]
            if len(near)==5 and all(y["time"]-z["time"]==3600 for z,y in zip(near,near[1:])):
                piv.append(x)
        highs=[x["price"] for x in piv if x["kind"]=="swing high"]; lows=[x["price"] for x in piv if x["kind"]=="swing low"]
        d="NEUTRAL"
        if len(highs)>=2 and len(lows)>=2:
            if highs[-1]>highs[-2] and lows[-1]>lows[-2]: d="BUY"
            elif highs[-1]<highs[-2] and lows[-1]<lows[-2]: d="SELL"
        prior=d
        if highs and lows:
            if b[-1]["close"]>highs[-1]:
                d="BUY"; event="CHoCH UP" if prior=="SELL" else "BOS UP"
            elif b[-1]["close"]<lows[-1]:
                d="SELL"; event="CHoCH DOWN" if prior=="BUY" else "BOS DOWN"
    one=stage(d,b,60,cutoff,rule="confirmed swing HH/HL, LH/LL, BOS or CHoCH",
              structure_event=event,trend_before_break=prior,
              swing_high=highs[-1] if highs else None,swing_low=lows[-1] if lows else None)
    b=bars[15]; d="UNAVAILABLE"; kind=None
    if usable(b,15,cutoff,4) and all(y["time"]-x["time"]==900 for x,y in zip(b[-4:-1],b[-3:])):
        z=b[-1]; hi=max(x["high"] for x in b[-4:-1]); lo=min(x["low"] for x in b[-4:-1]); d="NEUTRAL"
        buy_sweep=z["low"]<lo<z["close"]; sell_sweep=z["high"]>hi>z["close"]
        if buy_sweep and sell_sweep: kind="two-sided sweep"
        elif z["close"]>hi: d,kind="BUY","range breakout"
        elif z["close"]<lo: d,kind="SELL","range breakout"
        elif buy_sweep and z["close"]>z["open"]: d,kind="BUY","sweep and reclaim"
        elif sell_sweep and z["close"]<z["open"]: d,kind="SELL","sweep and rejection"
        else:
            prior=b[-2]; mid=(prior["high"]+prior["low"])/2
            if z["low"]<=mid<z["close"] and z["close"]>z["open"] and prior["close"]>prior["open"]: d,kind="BUY","pullback rejection"
            elif z["high"]>=mid>z["close"] and z["close"]<z["open"] and prior["close"]<prior["open"]: d,kind="SELL","pullback rejection"
    fifteen=stage(d,b,15,cutoff,rule="range breakout, sweep or pullback rejection",setup=kind)
    b=bars[5]; d="UNAVAILABLE"
    if usable(b,5,cutoff,2) and b[-1]["time"]-b[-2]["time"]==300:
        z,p=b[-1],b[-2]
        d="BUY" if z["close"]>z["open"] and z["close"]>p["close"] else "SELL" if z["close"]<z["open"] and z["close"]<p["close"] else "NEUTRAL"
    five=stage(d,b,5,cutoff,rule="closed directional candle with follow-through")
    return {"version":VERSION,"mode":"advisory only","cutoff":cutoff,"4h_direction":four,"1h_structure":one,"15m_setup":fifteen,"5m_entry":five}

KEYS=("4h_direction","1h_structure","15m_setup","5m_entry")
# Shared evidence routing, not extra mandatory confirmations or separate trade calls.
ROLE_STAGES={
    "head":KEYS,"listener":KEYS,"analyst":KEYS,
    "atlas":("4h_direction","1h_structure"),"regime":("4h_direction",),
    "structure":("1h_structure",),"liquidity":("15m_setup",),
    "smc":("1h_structure","15m_setup"),"risk":("1h_structure","5m_entry"),
    "researcher":KEYS,"optimizer":KEYS,"coach":KEYS,
}
def role_evidence(ctx,role):
    return {k:ctx[k] for k in ROLE_STAGES.get(role,()) if k in ctx}

def review(sig,minutes,history):
    x=context(minutes,history,confirmed_at(sig)); side=sig["side"]
    for k in KEYS:
        d=x[k]["direction"]
        x[k]["alignment"]="aligned" if d==side else "opposed" if d in ("BUY","SELL") else d.lower()
    x["aligned"]=sum(x[k]["alignment"]=="aligned" for k in KEYS)
    x["complete"]=all(x[k]["direction"]!="UNAVAILABLE" for k in KEYS)
    x["strict_shadow_eligible"]=x["complete"] and x["aligned"]==4
    return x

def report(con):
    from strategy_direct import metrics
    from desk_forward import comparison_metrics
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='strategy_direct_cases'").fetchone():
        return {"version":VERSION,"mode":"advisory only","published":0,"pending":0}
    has=con.execute("SELECT 1 FROM sqlite_master WHERE name='strategy_direct_outcomes'").fetchone()
    outcomes=dict(con.execute("SELECT case_id,result FROM strategy_direct_outcomes")) if has else {}
    cohorts={"baseline":[],"all_four_aligned":[],"not_all_aligned":[],"unavailable":[]}; counts={k:0 for k in cohorts}
    missed_winners=missed_losers=0
    for key,raw in con.execute("SELECT case_id,evidence FROM strategy_direct_cases WHERE signal_id IS NOT NULL ORDER BY confirmed_at,case_id"):
        d=json.loads(raw); x=(d.get("mandatory") or {}).get("timeframe_review") or {}
        if x.get("version")!=VERSION: continue
        k="all_four_aligned" if x["strict_shadow_eligible"] else "not_all_aligned" if x["complete"] else "unavailable"
        for label in ("baseline",k):
            counts[label]+=1
            if key in outcomes: cohorts[label].append(json.loads(outcomes[key]))
        if k!="all_four_aligned" and key in outcomes:
            value=json.loads(outcomes[key]).get("R",0)
            missed_winners+=value>0; missed_losers+=value<0
    return {"version":VERSION,"mode":"advisory only","scope":"Prospective matched published paper candidates, not independent portfolios; mandatory alignment is a shadow filter only.","published":counts["baseline"],"pending":counts["baseline"]-len(cohorts["baseline"]),"strict_shadow_excluded":counts["baseline"]-counts["all_four_aligned"],"excluded_winners":missed_winners,"excluded_losers":missed_losers,"cohorts":{k:{"candidates":counts[k],**metrics(v),"net_R_per_classifiable_candidate":comparison_metrics(v)["net_R_per_classifiable_candidate"]} for k,v in cohorts.items()}}
