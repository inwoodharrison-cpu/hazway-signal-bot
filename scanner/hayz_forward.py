"""Independent HayZ-style H1 POI entry research, using the shared zone model.

Only the closing minute is emitted, after a gap-free six-hour-or-shorter
observation window. No registration in Strategy Direct, no order actions.
"""
from scanner.shared_trade_plan import h1_poi
from strong_policy import closed_minutes

METHODS=("first retest","proximal reclaim","inside rejection")
PREFIX="H1 POI research · "

def candidates(snapshot, minutes, checkpoint):
    if not snapshot:return [],"native snapshot unavailable"
    bars=closed_minutes(minutes,checkpoint)
    if not bars or bars[-1]["time"]!=checkpoint-60:return [],"closing minute missing"
    # The zone must have been knowable before the closing confirmation bar.
    z=h1_poi(snapshot,checkpoint-60,bars[-1]["open"])
    if not z:return [],"no confirmed H1 research POI"
    born=z["born"]; lo,hi=z["bottom"],z["top"]
    if not 0<checkpoint-born<=6*3600:return [],"POI outside six-hour window"
    follow=[b for b in bars if born<=b["time"]<checkpoint]
    if [b["time"] for b in follow]!=list(range(born,checkpoint,60)):
        return [],"POI minute coverage incomplete"
    sign=1 if z["side"]=="demand" else -1
    found=set();out=[]
    for b in follow:
        t,o,l,h,c=(b[k] for k in ("time","open","low","high","close"))
        if sign*(c-(lo if sign==1 else hi))<0:
            return [],"POI invalidated by completed minute"
        if not (h>=lo and l<=hi):continue
        matched=[METHODS[0]]
        if sign*(c-(hi if sign==1 else lo))>0 and sign*(c-o)>0:matched.append(METHODS[1])
        if lo<=c<=hi and sign*(c-o)>0 and abs(c-o)>=.25*(h-l):matched.append(METHODS[2])
        for method in matched:
            if method in found:continue
            found.add(method)
            if t!=checkpoint-60:continue
            stop=min(lo,l)-.5 if sign==1 else max(hi,h)+.5
            risk=sign*(c-stop)
            if not risk>0:continue
            out.append({"strat":PREFIX+method,"side":"BUY" if sign==1 else "SELL",
                        "tf":"1","time":t,"entry":c,"sl":stop,"tp1":c+sign*risk,
                        "tp2":c+sign*3*risk,"risk_pips":risk*10,
                        "research_only":True,"zone_born":born,"zone_distal":z["distal"],
                        "source":"shared H1 FVG + confirmed swing break v1"})
    return out,"observed closing confirmation" if out else "watching; no fresh first confirmation"
