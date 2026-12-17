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
SPS=(.15,.30,.40,.50,.60)

import numpy as np
from numba import njit
O=np.array([x["open"] for x in c1]);H=np.array([x["high"] for x in c1]);L=np.array([x["low"] for x in c1]);C=np.array([x["close"] for x in c1]);TA=np.array(T)
PART,SINGLE,EOD,TRAIL,CHAN=0,1,2,3,4
@njit
def walk(H,L,C,TA,clo,chi,i0,sg,e,sl,mode,t1,t2,be,trail,eod,spread):
    risk=abs(e-sl); r1=sg*(t1-e)/risk; r2=sg*(t2-e)/risk
    part=False; armed=False; stop=sl; best=e
    for i in range(i0,len(H)):
        adv=L[i] if sg==1 else H[i]; fav=H[i] if sg==1 else L[i]
        cur=stop
        if mode==CHAN:
            ch=clo[i] if sg==1 else chi[i]
            if not np.isnan(ch) and sg*(ch-cur)>0: cur=ch
        if sg*(adv-cur)<=0:
            if mode==PART: return (0.5*r1 if part else -1.0)-spread/risk,i
            return sg*(cur-e)/risk-spread/risk,i
        if mode==PART:
            if sg*(fav-t2)>=0: return 0.5*r1+0.5*r2-spread/risk,i
            if not part and sg*(fav-t1)>=0: part=True; stop=e
        elif mode==SINGLE or mode==EOD:
            if sg*(fav-t2)>=0: return r2-spread/risk,i
            if be>0 and not armed and sg*(fav-e)>=be*risk: armed=True; stop=e
            if mode==EOD and TA[i]+60>=eod: return sg*(C[i]-e)/risk-spread/risk,i
        elif mode==TRAIL:
            if sg*(fav-best)>0: best=fav
            ns=best-sg*trail
            if sg*(ns-stop)>0: stop=ns
    return np.nan,-1
@njit
def find_fill(H,L,i0,tmax,TA,sg,lim,sl,t1):
    for i in range(i0,len(H)):
        if TA[i]>=tmax: return -2,i
        adv=L[i] if sg==1 else H[i]; fav=H[i] if sg==1 else L[i]
        if sg*(adv-lim)<=-0.05:
            return (-3 if sg*(adv-sl)<=0 else 1),i
        if sg*(fav-t1)>=0: return -2,i
    return -1,-1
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
def tf_arrays(tf):
    bars=[];cur=None
    for x in c1:
        k=x["time"]//(tf*60)*(tf*60)
        if cur and cur[0]==k:
            cur[1]=max(cur[1],x["high"]);cur[2]=min(cur[2],x["low"]);cur[3]=x["close"]
        else: cur=[k,x["high"],x["low"],x["close"]];bars.append(cur)
    b=np.array(bars); tr=np.maximum(b[1:,1],b[:-1,3])-np.minimum(b[1:,2],b[:-1,3])
    atr=np.full(len(b),np.nan); lo=np.full(len(b)+1,np.nan); hi=np.full(len(b)+1,np.nan)
    for j in range(15,len(b)): atr[j]=tr[j-14:j].mean()
    for j in range(10,len(b)+1): lo[j]=b[j-10:j,2].min(); hi[j]=b[j-10:j,1].max()
    ends=b[:,0]+tf*60
    done=np.searchsorted(ends,TA,side="right")
    return ends,atr,lo[done],hi[done]
NAMES={"Donchian breakout 15m (50) \u26a1":15,"London breakout 15m (midpoint stop)":15,"Hazway SDP 5m (swing 7)":5,"VWAP pullback 15m":15,"London ORB 15m (retest)":15}
ENT=[("market",0),("pb15",.15),("pb25",.25),("pb38",.38)]
STOPS=[("own0.75","own",.75),("own","own",1),("own1.25","own",1.25),("own1.5","own",1.5),("atr1","atr",1),("atr1.5","atr",1.5),("atr2","atr",2),("atr3","atr",3)]
EX=[(f"half{a}/{b}",PART,a,b,0) for a,b in ((1,2),(1,3),(1.5,3),(1.5,4),(2,3),(2,4),(2,5),(2,6),(2,8))]+\
   [(f"tp{b}",SINGLE,0,b,0) for b in (1.5,2,2.5,3,4,5)]+[("tp2.5 be1.5",SINGLE,0,2.5,1.5),("10R or end of day",EOD,0,10,0),("chandelier 3ATR",TRAIL,0,0,0),("turtle 10-bar exit",CHAN,0,0,0)]
def eod_for(t):
    d=t//86400*86400+21*3600
    return d if d>t+600 else d+86400
CHOSEN={"Donchian breakout 15m (50) \u26a1":("pb25","own","10R or end of day"),"VWAP pullback 15m":("market","own1.25","tp5"),"London ORB 15m (retest)":("pb15","own1.25","tp5"),"Hazway SDP 5m (swing 7)":("market","own1.5","half2/6"),"London breakout 15m (midpoint stop)":("market","own","half2/5")}
def job(name):
    t0=time.time(); tf=NAMES[name]; ends,atr,clo,chi=tf_arrays(tf); sigs=signals(name); res={}
    for SP in SPS:
     global SPREAD; SPREAD=SP
     for en,depth in ENT:
        if en!=CHOSEN[name][0]: continue
        for sn,kind,k in STOPS:
            if sn!=CHOSEN[name][1]: continue
            prep=[]
            for s0 in sigs:
                sg=1 if s0["side"]=="BUY" else -1; ca=confirmed_at(s0); e0=s0["entry"]
                j=np.searchsorted(ends,ca,side="right")-1; a=atr[j]
                if np.isnan(a): continue
                dist=abs(e0-s0["sl"])*k if kind=="own" else a*k
                if dist<0.5: continue
                prep.append((s0,sg,ca,e0,dist,a))
            for xn,mode,a1,a2,be in EX:
                if xn!=CHOSEN[name][2]: continue
                busy={1:0,-1:0};rows=[]
                for s0,sg,ca,e0,dist,a in prep:
                    if ca<busy[sg]: continue
                    sl=e0-sg*dist
                    if mode==PART: t1=e0+sg*a1*dist
                    else: t1=e0+sg*2*dist
                    t2=e0+sg*(a2 if a2 else 1000)*dist
                    i0=int(np.searchsorted(TA,ca))
                    if i0>=len(TA): continue
                    if depth==0:
                        e=e0
                        if not L[i0]-.3<=e<=H[i0]+.3:
                            e=O[i0]
                            if not (sg*(e-sl)>.5 and sg*(t1-e)>0): busy[sg]=int(TA[i0])+60; continue
                        st=i0
                    else:
                        e=e0-sg*depth*dist
                        code,fi=find_fill(H,L,i0,ca+3600,TA,sg,e,sl,t1)
                        if code==-1: continue
                        if code==-2: busy[sg]=int(TA[fi])+60; continue
                        if code==-3:
                            rows.append((ca//60,int(TA[fi])//60,round((-1-SPREAD/abs(e-sl))*100))); busy[sg]=int(TA[fi])+60; continue
                        st=fi+1
                    r,xi=walk(H,L,C,TA,clo,chi,st,sg,e,sl,mode,t1,t2,float(be),3*a,eod_for(int(TA[min(st,len(TA)-1)])),SPREAD)
                    if xi<0: continue
                    busy[sg]=int(TA[xi])+60; rows.append((ca//60,int(TA[xi])//60,int(round(r*100))))
                res[f"{SP}"]=rows
    return name,res,time.time()-t0
allres={}
with mp.get_context("fork").Pool(4) as p:
    for name,res,secs in p.imap_unordered(job,list(NAMES)):
        allres[name]=res
        print(f"done {len(allres)}/5 {secs:6.0f}s {name} combos {len(res)}",flush=True)
blob=base64.b64encode(gzip.compress(json.dumps(allres,separators=(",",":")).encode(),6)).decode()
for i in range(0,len(blob),8000): print("DATA|"+blob[i:i+8000],flush=True)
print("DATA_END",len(blob))
