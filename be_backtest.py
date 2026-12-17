import datetime as dt, bisect, time
import dukascopy_python as D
import strategies as SG, paper_lineup as PL
from strong_policy import confirmed_at
from agents import trading_bar
U=dt.timezone.utc
end=dt.datetime.now(U).replace(second=0,microsecond=0); start=end-dt.timedelta(days=275)
m1={}; a=start
while a<end:
    b=min(a+dt.timedelta(days=15),end)
    for k in range(4):
        try:
            for x in D.fetch_candles("XAU-USD",1,D.TimeUnit.MINUTE,D.OfferSide.BID,a,b):
                t=int(x.timestamp.timestamp())
                if trading_bar(t): m1[t]=dict(time=t,open=float(x.open),high=float(x.high),low=float(x.low),close=float(x.close))
            break
        except Exception as e:
            print("retry",a,type(e).__name__,flush=True); time.sleep(5)
    a=b
c1=[m1[t] for t in sorted(m1)]; T=[x["time"] for x in c1]
print("minutes",len(c1),dt.datetime.fromtimestamp(T[0],U),dt.datetime.fromtimestamp(T[-1],U),flush=True)
c5=[];cur=None
for x in c1:
    k=x["time"]//300*300
    if cur and cur["time"]==k:
        cur["high"]=max(cur["high"],x["high"]);cur["low"]=min(cur["low"],x["low"]);cur["close"]=x["close"]
    else:
        cur={**x,"time":k};c5.append(cur)
SG.register_tuned([("donchian",(50,),15)])

SPREAD=.30
def walk(s,i0,entry):
    sg=1 if s["side"]=="BUY" else -1
    e,sl,t1,t2=entry,s["sl"],s["tp1"],s["tp2"]; risk=abs(e-sl)
    r1=abs(t1-e)/risk; r2=abs(t2-e)/risk; part=False
    for i in range(i0,len(c1)):
        b=c1[i]
        adv=b["low"] if sg==1 else b["high"]; fav=b["high"] if sg==1 else b["low"]
        if sg*(adv-(e if part else sl))<=0:
            return ((.5*r1 if part else -1)-SPREAD/risk),b["time"]
        if sg*(fav-t2)>=0: return .5*r1+.5*r2-SPREAD/risk,b["time"]
        if sg*(fav-t1)>=0: part=True
    return None
def pullback(s,depth,wait=60):
    """Limit order `depth` of the way back to the stop; same stop and target prices."""
    sg=1 if s["side"]=="BUY" else -1
    lim=s["entry"]-sg*depth*abs(s["entry"]-s["sl"]); i0=bisect.bisect_left(T,confirmed_at(s))
    for i in range(i0,len(c1)):
        b=c1[i]
        if b["time"]>=confirmed_at(s)+wait*60: return ("missed",b["time"])
        adv=b["low"] if sg==1 else b["high"]; fav=b["high"] if sg==1 else b["low"]
        if sg*(adv-lim)<=-.05:
            if sg*(adv-s["sl"])<=0: return (-1-SPREAD/abs(lim-s["sl"]),b["time"])
            return walk(s,i+1,lim)
        if sg*(fav-s["tp1"])>=0: return ("missed",b["time"])
    return None
def market(s): return walk(s,bisect.bisect_left(T,confirmed_at(s)),s["entry"])
def split(s):
    a=market(s); b=pullback(s,.38)
    if not a or not b: return None
    return (.5*a[0]+(0 if b[0]=="missed" else .5*b[0]), a[1] if b[0]=="missed" else max(a[1],b[1]))
h=[];cur=None
for x in c1:
    k=x["time"]//3600*3600
    if cur and cur[0]==k: cur[1]=x["close"]
    else: cur=[k,x["close"]];h.append(cur)
HT=[x[0]+3600 for x in h];E=[];v=h[0][1]
for x in h: v=x[1]*2/51+v*49/51;E.append(v)
def with_trend(s):
    j=bisect.bisect_right(HT,confirmed_at(s))-1
    if j<50: return False
    return (h[j][1]>E[j])==(s["side"]=="BUY")
split_at=int((end-dt.timedelta(days=91)).timestamp())
V=[("now (market entry)",market,None),
   ("pullback 25%",lambda s:pullback(s,.25),None),
   ("pullback 38%",lambda s:pullback(s,.38),None),
   ("pullback 50%",lambda s:pullback(s,.50),None),
   ("half now, half on 38% pullback",split,None),
   ("only with 1h trend",market,with_trend)]
for name in PL.FOCUS:
    sigs=sorted(({**x,"tf":SG.ALL[name][2]} for x in SG.signals(name,c5,"market",c1)),key=lambda s:s["time"])
    for label,fn,keep in V:
        busy={};rs=[];missed=0
        for s in sigs:
            if keep and not keep(s): continue
            if confirmed_at(s)<busy.get(s["side"],0): continue
            out=fn(s)
            if not out: continue
            r,t=out;busy[s["side"]]=t+60
            if r=="missed": missed+=1
            else: rs.append((confirmed_at(s),r))
        def stat(v):
            eq=pk=dd=0
            for r in v:
                eq+=r;pk=max(pk,eq);dd=max(dd,pk-eq)
            return f"n {len(v)} {eq:+.1f}R dd {dd:.1f}"
        print(f"RESULT | {name} | {label} | all: {stat([r for _,r in rs])} | first 6m: {stat([r for t,r in rs if t<split_at])} | last 3m: {stat([r for t,r in rs if t>=split_at])} | missed {missed}",flush=True)
