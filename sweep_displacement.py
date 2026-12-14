"""Research-only sweep rejection and displacement. Closed bars; no future pivots."""
from statistics import median
VERSION="sweep-displacement-v1"

def detect(bars, tf, lookback=16, max_wait=3, max_stop_pips=80):
    if tf not in (1,5,15): raise ValueError("unsupported timeframe")
    pending={}; out=[]; step=tf*60; base=60 if tf==1 else 300
    for i,b in enumerate(bars):
        if i and b["time"]-bars[i-1]["time"]!=step: pending.clear()
        if i<lookback: continue
        prior=bars[i-lookback:i]
        if any(y["time"]-x["time"]!=step for x,y in zip(prior,prior[1:]+[b])): continue
        scale=median(x["high"]-x["low"] for x in prior)
        if scale<=0: continue
        hi=max(x["high"] for x in prior); lo=min(x["low"] for x in prior)
        for side in ("SELL","BUY"):
            sign=-1 if side=="SELL" else 1
            sell=sign<0
            old=pending.get(side)
            if old and (i-old["i"]>max_wait or (b["high"]>old["extreme"] if sell else b["low"]<old["extreme"])):
                pending.pop(side,None); old=None
            swept=(b["high"]>hi+.05*scale and b["close"]<hi if sell else b["low"]<lo-.05*scale and b["close"]>lo)
            body=sign*(b["close"]-b["open"])
            if swept:
                old={"i":i,"t":b["time"],"extreme":b["high"] if sell else b["low"],"trigger":b["low"] if sell else b["high"],"level":hi if sell else lo,"obstacle":lo if sell else hi,"scale":scale}
                pending[side]=old
            if not old: continue
            mode=None
            if swept and body>=.35*scale: mode="early_rejection"
            elif i>old["i"] and body>=1.2*old["scale"] and (b["close"]<old["trigger"] if sell else b["close"]>old["trigger"]):
                mode="displacement"; pending.pop(side,None)
            if not mode: continue
            entry=round(b["close"],2); sl=round(old["extreme"]-sign*.15*old["scale"],2)
            risk=sign*(entry-sl)
            if not .1<=risk<=max_stop_pips/10: continue
            room=sign*(old["obstacle"]-entry)/risk
            if room<1: continue
            out.append({"time":b["time"],"confirmed_at":b["time"]+base,"tf":str(tf),"side":side,"mode":mode,"entry":entry,"sl":sl,"tp1":round(entry+sign*2*risk,2),"tp2":round(entry+sign*3*risk,2),"risk_pips":round(risk*10,1),"sweep_time":old["t"],"swept_level":old["level"],"room_R":round(room,2),"fvg":bool(i>=2 and (b["high"]<bars[i-2]["low"] if sell else b["low"]>bars[i-2]["high"]))})
    return out

def report(minutes,start,end):
    from strong_policy import closed_minutes, complete_fives
    from desk_forward import paper_result, metrics
    import strategies as SG
    rows=closed_minutes(minutes,end); fives=complete_fives(rows)
    groups={}; examples=[]
    for tf in (1,5,15):
        bars=rows if tf==1 else fives if tf==5 else SG.resample(fives,tf)
        for mode in ("early_rejection","displacement"):
            xs=[x for x in detect(bars,tf) if x["mode"]==mode and start<=x["confirmed_at"]<end]
            results=[]
            for x in xs:
                outcome=paper_result(x,x,rows,x["confirmed_at"],end) or {"status":"pending_at_end"}
                results.append(outcome); examples.append({**x,"outcome":outcome})
            groups[str(tf)+"m "+mode]={"candidates":len(xs),**metrics(results)}
    return {"version":VERSION,"scope":"Experimental historical paper outcomes, not live calls. Range extremes are liquidity proxies, not verified supply zones.","groups":groups,"examples":examples}
