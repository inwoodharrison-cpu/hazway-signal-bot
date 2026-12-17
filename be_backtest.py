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
def trade(s,be):
    sg=1 if s["side"]=="BUY" else -1
    e,sl,t1,t2=s["entry"],s["sl"],s["tp1"],s["tp2"]; risk=abs(e-sl)
    r1=abs(t1-e)/risk; r2=abs(t2-e)/risk
    armed=False; part=False
    for i in range(bisect.bisect_left(T,confirmed_at(s)),len(c1)):
        b=c1[i]
        adv=b["low"] if sg==1 else b["high"]; fav=b["high"] if sg==1 else b["low"]
        stop=e if part or armed else sl
        if sg*(adv-stop)<=0:
            if part: return "BE after TP1",.5*r1-SPREAD/risk,b["time"]
            if armed: return "BE before TP1",-SPREAD/risk,b["time"]
            return "SL",-1-SPREAD/risk,b["time"]
        if sg*(fav-t2)>=0: return "TP2",.5*r1+.5*r2-SPREAD/risk,b["time"]
        if sg*(fav-t1)>=0: part=True
        elif be and not part and sg*(fav-e)>=be: armed=True
    return None
for name in PL.FOCUS:
    sigs=sorted(({**x,"tf":SG.ALL[name][2]} for x in SG.signals(name,c5,"market",c1)),key=lambda s:s["time"])
    for label,be in (("no rule",None),("80 pips",8.0),("100 pips",10.0),("120 pips",12.0),("150 pips",15.0)):
        busy={};rs=[];n={}
        for s in sigs:
            if confirmed_at(s)<busy.get(s["side"],0): continue
            out=trade(s,be)
            if not out: continue
            st,r,t=out;busy[s["side"]]=t+60;rs.append(r);n[st]=n.get(st,0)+1
        eq=pk=dd=0
        for r in rs:
            eq+=r;pk=max(pk,eq);dd=max(dd,pk-eq)
        print(f"RESULT | {name} | {label} | trades {len(rs)} | {sum(rs):+.1f}R | worst drawdown {dd:.1f}R | {n}",flush=True)
