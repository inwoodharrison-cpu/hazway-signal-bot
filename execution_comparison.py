"""Paired execution research, not a live trading module.

Input: frozen strategy candidates with a point-in-time score and 1m BID candles.
All variants use identical candidates; no retrospectively selected entry or target.
"""
from bisect import bisect_left
from collections import Counter
from strong_policy import confirmed_at, closed_minutes
from execution_plan import review

THRESHOLDS=(6,7,8,9)
MODES=("original","structural_stop","structural_targets")
def simulate(sig, minutes, times, spread=.25, delay=0, slippage=.05):
    t=confirmed_at(sig)+delay*60
    i=bisect_left(times,t)
    if i>=len(times) or times[i]!=t:
        return {"status":"missing entry bar"}
    b=minutes[i]; sign=1 if sig["side"]=="BUY" else -1
    e,sl,t1,t2=(sig[k] for k in ("entry","sl","tp1","tp2"))
    # Indicative reference quote follows original live entry zone; actual fill
    # pays spread on BUY and adverse slippage on either side.
    width=abs(e-sl)*.25
    ref=b["open"]
    if not (e-width<=ref<=e if sign==1 else e<=ref<=e+width):
        return {"status":"outside entry zone"}
    # Check any elapsed complete bars before the simulated publication.
    j=bisect_left(times,confirmed_at(sig))
    if times[j:i]!=list(range(confirmed_at(sig),t,60)):
        return {"status":"missing pre-entry bars"}
    for x in minutes[j:i]:
        if (x["low"]<=sl or x["high"]>=t1) if sign==1 else (x["high"]+spread>=sl or x["low"]+spread<=t1):
            return {"status":"invalidated before entry"}
    fill=ref+(spread if sign==1 else 0)+sign*slippage
    risk=sign*(fill-sl)
    if risk<=0 or not 0<sign*(t1-fill)<sign*(t2-fill):
        return {"status":"invalid fill"}
    stop=sl; half=False; pnl=0.; size=1.
    last=t
    for x in minutes[i:i+1440]:
        if x["time"]!=last:
            return {"status":"missing exit history"}
        last+=60
        offset=0 if sign==1 else spread
        o,h,l=(x[k]+offset for k in ("open","high","low"))
        hit_stop=l<=stop if sign==1 else h>=stop
        hit1=h>=t1 if sign==1 else l<=t1
        hit2=h>=t2 if sign==1 else l<=t2
        # Stop first on ambiguous bars; gaps receive the worse open.
        if hit_stop:
            exit_px=(min(o,stop) if sign==1 else max(o,stop))-sign*slippage
            pnl+=size*sign*(exit_px-fill)
            return {"status":"BE" if half else "SL","R":pnl/risk,"tp1":half,"tp2":False,"close_time":last}
        if not half and hit1:
            pnl+=.5*sign*(t1-fill);size=.5;half=True;stop=fill
            # Intrabar ordering after TP1 is unknown. Defer the runner to
            # breakeven rather than award TP2 if its new stop was also touched.
            if (l<=stop if sign==1 else h>=stop):
                pnl-=size*slippage
                return {"status":"BE","R":pnl/risk,"tp1":True,"tp2":False,"close_time":last}
        if half and hit2:
            pnl+=size*sign*(t2-fill)
            return {"status":"TP2","R":pnl/risk,"tp1":True,"tp2":True,"close_time":last}
    if last!=t+86400:
        return {"status":"insufficient exit history"}
    x=minutes[i+1439]
    exit_px=x["close"]+(spread if sign==-1 else 0)-sign*slippage
    pnl+=size*sign*(exit_px-fill)
    return {"status":"TIMEOUT","R":pnl/risk,"tp1":half,"tp2":False,"close_time":last}

def summarize(outcomes):
    closed=sorted((o for o in outcomes if "R" in o),key=lambda o:o["close_time"])
    rs=[o["R"] for o in closed]; n=len(rs)
    equity=peak=dd=0.
    for r in rs:
        equity+=r;peak=max(peak,equity);dd=max(dd,peak-equity)
    losses=-sum(min(0,r) for r in rs)
    return {"opportunities":len(outcomes),"closed":n,"net_R":round(sum(rs),3),
            "expectancy_R":round(sum(rs)/n,4) if n else None,
            "win_rate":sum(r>0 for r in rs)/n if n else None,
            "tp1_rate":sum(o["tp1"] for o in closed)/n if n else None,
            "tp2_rate":sum(o["tp2"] for o in closed)/n if n else None,
            "profit_factor":round(sum(max(0,r) for r in rs)/losses,3) if losses else None,
            "closed_drawdown_R":round(dd,3),"outcomes":dict(Counter(o["status"] for o in outcomes))}

def compare(candidates, candles, spread=.25, delay=0, slippage=.05):
    if not 0<=spread<=5 or delay not in (0,1,2) or not 0<=slippage<=1:
        raise ValueError("invalid cost or delay")
    if not candles: raise ValueError("no historical minute candles")
    minutes=closed_minutes(candles,max(b["time"] for b in candles)+60)
    times=[b["time"] for b in minutes]
    results={(m,s):[] for m in MODES for s in THRESHOLDS}
    for sig in sorted(candidates,key=confirmed_at):
        if type(sig.get("score")) is not int or not 0<=sig["score"]<=10:
            raise ValueError("require frozen point-in-time score for every candidate")
        t=confirmed_at(sig);idx=bisect_left(times,t)
        # Exactly the historical data that the live execution review could see.
        plan=review(sig,minutes[max(0,idx-5000):idx],max_stop_pips=200 if str(sig["tf"])=="60" else 80)
        alt=plan.get("alternative") or {}
        variants={"original":sig}
        if alt:
            sign=1 if sig["side"]=="BUY" else -1
            r=abs(sig["entry"]-alt["sl"])
            variants["structural_stop"]={**sig,"sl":alt["sl"],"tp1":round(sig["entry"]+sign*2*r,2),"tp2":round(sig["entry"]+sign*3*r,2)}
            targets=alt.get("targets") or []
            if len(targets)>=2:
                variants["structural_targets"]={**sig,"sl":alt["sl"],"tp1":targets[0]["price"],"tp2":targets[1]["price"]}
        for mode in MODES:
            outcome=simulate(variants[mode],minutes,times,spread,delay,slippage) if mode in variants else {"status":"no structural plan"}
            for score in THRESHOLDS:
                if sig["score"]>=score:results[mode,score].append(outcome)
    return {"mode":"research only; individual trade outcomes, not account equity or full live council replay",
            "spread":spread,"slippage":slippage,"delay_minutes":delay,"candidates":len(candidates),
            "rows":[{"execution":m,"minimum_score":s,**summarize(results[m,s])} for m in MODES for s in THRESHOLDS],
            "limitations":["Scores must have been computed without future data; no automatic threshold promotion.",
                           "One-minute OHLC cannot recover true tick order; conservative same-bar rules.",
                           "Missing history is not scored; concurrent trades and live risk limits not modeled."]}

if __name__=="__main__":
    import argparse,json
    p=argparse.ArgumentParser()
    p.add_argument("candidates");p.add_argument("candles");p.add_argument("--delay",type=int,default=0)
    a=p.parse_args()
    with open(a.candidates) as f: candidates=json.load(f)
    with open(a.candles) as f: candles=json.load(f)
    print(json.dumps(compare(candidates,candles,delay=a.delay),indent=2))
