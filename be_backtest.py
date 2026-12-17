import datetime as dt, bisect, time, json, gzip, base64, multiprocessing as mp
import dukascopy_python as D
import strategies as SG, paper_lineup as PL
from strong_policy import confirmed_at
from agents import trading_bar
U=dt.timezone.utc
end=dt.datetime(2026,12,17,19,0,tzinfo=U); start=end-dt.timedelta(days=740)
m1={}; a=start
while a<end:
    b=min(a+dt.timedelta(days=15),end)
    for k in range(5):
        try:
            for x in D.fetch_candles("XAU-USD",1,D.TimeUnit.MINUTE,D.OfferSide.BID,a,b):
                t=int(x.timestamp.timestamp())
                if trading_bar(t): m1[t]=dict(time=t,open=float(x.open),high=float(x.high),low=float(x.low),close=float(x.close))
            break
        except Exception as e:
            print("retry",a,type(e).__name__,flush=True); time.sleep(5)
    else: raise SystemExit(f"no data for {a}")
    a=b
c1=[m1[t] for t in sorted(m1)]; del m1; T=[x["time"] for x in c1]
print("minutes",len(c1),dt.datetime.fromtimestamp(T[0],U),dt.datetime.fromtimestamp(T[-1],U),flush=True)
c5=[];cur=None
for x in c1:
    k=x["time"]//300*300
    if cur and cur["time"]==k:
        cur["high"]=max(cur["high"],x["high"]);cur["low"]=min(cur["low"],x["low"]);cur["close"]=x["close"]
    else:
        cur={**x,"time":k};c5.append(cur)
T5=[x["time"] for x in c5]
SG.register_tuned([("donchian",(50,),15)])
SPREAD=.30
def sign(s): return 1 if s["side"]=="BUY" else -1
def walk(s,i0,e):
    sg=sign(s); sl,t1,t2=s["sl"],s["tp1"],s["tp2"]; risk=abs(e-sl)
    r1=abs(t1-e)/risk; r2=abs(t2-e)/risk; part=False
    for i in range(i0,len(c1)):
        b=c1[i]
        adv=b["low"] if sg==1 else b["high"]; fav=b["high"] if sg==1 else b["low"]
        if sg*(adv-(e if part else sl))<=0: return ((.5*r1 if part else -1)-SPREAD/risk),b["time"]
        if sg*(fav-t2)>=0: return .5*r1+.5*r2-SPREAD/risk,b["time"]
        if sg*(fav-t1)>=0: part=True
    return None
def market(s):
    i=bisect.bisect_left(T,confirmed_at(s))
    if i>=len(c1): return None
    b=c1[i]; e=s["entry"]; sg=sign(s)
    if not b["low"]-.3<=e<=b["high"]+.3:
        e=b["open"]
        if not (sg*(e-s["sl"])>0.5 and sg*(s["tp1"]-e)>0): return ("missed",b["time"])
    return walk(s,i,e)
def pullback(s,depth=.25,wait=60):
    sg=sign(s); lim=s["entry"]-sg*depth*abs(s["entry"]-s["sl"])
    for i in range(bisect.bisect_left(T,confirmed_at(s)),len(c1)):
        b=c1[i]
        if b["time"]>=confirmed_at(s)+wait*60: return ("missed",b["time"])
        adv=b["low"] if sg==1 else b["high"]; fav=b["high"] if sg==1 else b["low"]
        if sg*(adv-lim)<=-.05:
            if sg*(adv-s["sl"])<=0: return (-1-SPREAD/abs(lim-s["sl"]),b["time"])
            return walk(s,i+1,lim)
        if sg*(fav-s["tp1"])>=0: return ("missed",b["time"])
    return None
def retarget(s,r2):
    if r2 is None: return s
    k=sign(s)*abs(s["entry"]-s["sl"])
    return {**s,"tp1":s["entry"]+2*k,"tp2":s["entry"]+r2*k}
def signals(name):
    tf=SG.ALL[name][2]; base=c1 if tf==1 else c5; step=60*86400; warm=15*86400
    BT=T if tf==1 else T5; out={}; a=BT[0]
    while a<=BT[-1]:
        chunk=base[bisect.bisect_left(BT,a-warm):bisect.bisect_left(BT,a+step)]
        if chunk:
            sigs=SG.signals(name,chunk if tf!=1 else None,"market",chunk)
            for x in sigs:
                if a<=x["time"]<a+step: out[(x["time"],x["side"])]={**x,"tf":tf}
        a+=step
    return [out[k] for k in sorted(out)]
def job(name):
    t0=time.time(); res={}
    try: sigs=signals(name)
    except Exception as e: return name,{"error":repr(e)},0
    for en,fn in (("market",market),("pullback",pullback)):
        for tn,r2 in (("own",None),("3R",3),("5R",5)):
            busy={};rows=[]
            for s0 in sigs:
                s=retarget(s0,r2)
                if confirmed_at(s)<busy.get(s["side"],0): continue
                if abs(s["entry"]-s["sl"])<0.5: continue
                out=fn(s)
                if not out: continue
                r,t=out;busy[s["side"]]=t+60
                if r!="missed": rows.append((confirmed_at(s)//60,int(t)//60,round(r*100)))
            res[f"{en}|{tn}"]=rows
    return name,res,time.time()-t0
names=list(SG.LINEUP)
print("strategies",len(names),flush=True)
allres={}
with mp.get_context("fork").Pool(4) as p:
    for name,res,secs in p.imap_unordered(job,names):
        allres[name]=res
        print(f"done {len(allres)}/{len(names)} {secs:6.0f}s {name} {res.get('error','')}",flush=True)
blob=base64.b64encode(gzip.compress(json.dumps(allres,separators=(",",":")).encode(),9)).decode()
for i in range(0,len(blob),4000): print("DATA|"+blob[i:i+4000],flush=True)
print("DATA_END",len(blob))
