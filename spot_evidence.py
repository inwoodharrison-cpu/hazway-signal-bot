"""Independent canonical validation of completed technical-analysis candles."""
import math

def closed_frame_snapshot(rows, tf, now=None):
    if type(tf) is not int or tf<=0:return []
    step=tf*60;out={};conflicts=set()
    for row in rows or []:
        try:
            if row.get("complete") is False or isinstance(row["time"],bool):continue
            t=float(row["time"])
            o,h,l,c=(float(row[k]) for k in ("open","high","low","close"))
            if not math.isfinite(t) or t!=int(t) or t%step or (now is not None and t+step>now):continue
            if not all(math.isfinite(x) and x>0 for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:continue
            value=dict(time=int(t),open=o,high=h,low=l,close=c)
            if int(t) in out and out[int(t)]!=value:conflicts.add(int(t))
            out[int(t)]=value
        except (TypeError,ValueError,KeyError,OverflowError,AttributeError):continue
    return [out[t] for t in sorted(out) if t not in conflicts]

def closed_five_snapshot(rows, now):
    return closed_frame_snapshot(rows,5,now)

def fresh_five_snapshot(rows,now):
    if not rows:return False
    try:
        t=float(rows[-1]["time"])
        return (rows[-1].get("complete") is not False and math.isfinite(t) and t%300==0 and
                0<=now-(t+300)<=375 and bool(closed_frame_snapshot([rows[-1]],5,now)))
    except (KeyError,ValueError,TypeError,OverflowError,AttributeError):return False
