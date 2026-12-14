"""Advisory execution review. Never moves the live strategy's SL or targets.
Uses only complete candles at confirmation; alternative plans are for replay.
"""
import math
from strong_policy import confirmed_at, closed_minutes

def aggregate(rows, tf, cutoff):
    step=tf*60
    groups={}
    for b in rows:
        if b["time"]+60<=cutoff:
            groups.setdefault(b["time"]//step*step,[]).append(b)
    return [{"time":t,"open":xs[0]["open"],"high":max(x["high"] for x in xs),
             "low":min(x["low"] for x in xs),"close":xs[-1]["close"]}
            for t,xs in sorted(groups.items())
            if [x["time"] for x in xs]==list(range(t,t+step,60))]

def swings(rows, tf, k=2):
    out=[]
    rows=rows[-100:]
    for i in range(k,len(rows)-k):
        b=rows[i]; near=rows[i-k:i]+rows[i+1:i+k+1]
        if b["high"]>max(x["high"] for x in near):
            out.append({"price":b["high"],"kind":"swing high","tf":tf,"time":b["time"]})
        if b["low"]<min(x["low"] for x in near):
            out.append({"price":b["low"],"kind":"swing low","tf":tf,"time":b["time"]})
    return out

def review(sig, minutes, quote=None, sdp=None, max_stop_pips=80, pip=.1):
    cutoff=confirmed_at(sig)
    side=sig["side"]
    sign=1 if side=="BUY" else -1
    e,sl,t1,t2=(float(sig[k]) for k in ("entry","sl","tp1","tp2"))
    risk=sign*(e-sl)
    if side not in ("BUY","SELL") or not all(math.isfinite(v) and v>0 for v in (e,sl,t1,t2)) or risk<=0 or not 0<sign*(t1-e)<sign*(t2-e):
        return {"state":"invalid","reason":"invalid original trade geometry"}
    original={"entry":e,"sl":sl,"tp1":t1,"tp2":t2,"risk_pips":round(risk/pip,2),
              "rr1":round(sign*(t1-e)/risk,2),"rr2":round(sign*(t2-e)/risk,2)}
    m=closed_minutes(minutes,cutoff)
    tf=int(sig["tf"])
    basis=aggregate(m,tf,cutoff)
    if len(basis)<15 or basis[-1]["time"]+tf*60!=cutoff:
        return {"state":"unavailable","reason":"missing completed confirmation timeframe","original":original}
    b=basis[-1]; recent=basis[-15:-1]
    atr=sum(x["high"]-x["low"] for x in recent)/len(recent)
    if atr<=0: return {"state":"unavailable","reason":"flat reference candles","original":original}
    # Stop candidates are based on the observed reaction, not on a desired R multiple.
    setup=str(sig.get("setup","")).lower()
    reversal=any(k in setup for k in ("sweep","reversion","rejection","bounce","sdp"))
    reaction=b["low"] if sign==1 else b["high"]
    if not reversal:
        reaction=(min(x["low"] for x in basis[-3:]) if sign==1 else max(x["high"] for x in basis[-3:]))
    buffer=max(.25,.15*atr)
    proposed_sl=math.floor((reaction-buffer)*100)/100 if sign==1 else math.ceil((reaction+buffer)*100)/100
    proposed_risk=sign*(e-proposed_sl)
    levels=[]
    for tf_ in (5,15,60,240):
        levels.extend(swings(aggregate(m,tf_,cutoff),tf_))
    # Only matching, confirmed indicator evidence at or before the setup.
    if sdp and sdp.get("fresh") and sdp.get("bar_close",0)<=cutoff and cutoff-sdp["bar_close"]<=sdp.get("tf",5)*60:
        for z in sdp.get("zones",[]):
            kind=z.get("kind")
            if kind=="SUPPLY" and sign==1: p=z.get("bottom")
            elif kind=="DEMAND" and sign==-1: p=z.get("top")
            else: continue
            if isinstance(p,(float,int)) and math.isfinite(p):
                levels.append({"price":p,"kind":"SDP "+kind,"tf":sdp["tf"],"time":sdp["bar_time"]})
    ahead=sorted([x for x in levels if sign*(x["price"]-e)>0 and
                  (x["kind"]!="swing high" or sign==1) and (x["kind"]!="swing low" or sign==-1)],
                 key=lambda x:(sign*(x["price"]-e),-x["tf"]))
    distinct=[]
    for x in ahead:
        if not distinct or abs(x["price"]-distinct[-1]["price"])>=buffer:
            distinct.append(x)
    for x in distinct:
        x["distance_R"]=round(sign*(x["price"]-e)/risk,2)
    nearest=distinct[0] if distinct else None
    flags=[]
    if sign*(sl-reaction)>=0: flags.append("original stop is inside the observed reaction extreme")
    if nearest and sign*(nearest["price"]-t1)<0: flags.append("confirmed opposing level before TP1")
    if nearest and sign*(nearest["price"]-t2)<0: flags.append("confirmed opposing level before TP2")
    if sign*(b["close"]-b["open"])<=0: flags.append("confirmation candle body opposes trade direction")
    # No assumed live fill: report the quote separately from the strategy entry.
    px=(quote or {}).get("price")
    ref=None
    if isinstance(px,(float,int)) and math.isfinite(px) and (quote or {}).get("streaming") is True:
        r=sign*(px-sl)
        if r>0:
            ref={"price":px,"risk_pips":round(r/pip,2),"rr1":round(sign*(t1-px)/r,2),"rr2":round(sign*(t2-px)/r,2),"source":"indicative spot, not executable bid/ask"}
    alternative=None
    if 0<proposed_risk<=max_stop_pips*pip:
        targets=[]
        for x in distinct:
            target=round(x["price"]-sign*buffer,2)
            rr=sign*(target-e)/proposed_risk
            if rr>=1.0 and (not targets or abs(target-targets[-1]["price"])>=buffer):
                targets.append({"price":target,"rr":round(rr,2),"level":x})
        alternative={"entry":e,"sl":proposed_sl,"risk_pips":round(proposed_risk/pip,2),
                     "targets":targets[:2],"mode":"research only; not approved for live calls"}
    return {"state":"reviewed","mode":"advisory only","confirmed_at":cutoff,"original":original,
            "reaction_extreme":reaction,"reaction_basis":"confirmation candle" if reversal else "last three completed setup candles",
            "buffer":round(buffer,3),"nearest_opposition":nearest,"opposing_levels":distinct[:5],
            "flags":flags,"indicative_quote":ref,"alternative":alternative}
