"""Independent validation of technical-analysis candle provenance."""
import math

def closed_five_snapshot(rows, now):
    out={}
    for row in rows or []:
        try:
            t=float(row["time"])
            o,h,l,c=(float(row[k]) for k in ("open","high","low","close"))
            if not math.isfinite(t) or t!=int(t) or t%300 or t+300>now:
                continue
            if not all(math.isfinite(x) and x>0 for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:
                continue
            out[int(t)]=dict(time=int(t),open=o,high=h,low=l,close=c)
        except (TypeError,ValueError,KeyError,OverflowError):
            continue
    return [out[t] for t in sorted(out)]

def fresh_five_snapshot(rows,now):
    if not rows:
        return False
    try:
        t=float(rows[-1]["time"])
        return math.isfinite(t) and t%300==0 and 0<=now-(t+300)<=375
    except (KeyError,ValueError,TypeError,OverflowError):
        return False
