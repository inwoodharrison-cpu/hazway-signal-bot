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


import numpy as np
from numba import njit
O=np.array([x["open"] for x in c1]);H=np.array([x["high"] for x in c1]);L=np.array([x["low"] for x in c1]);C=np.array([x["close"] for x in c1]);TA=np.array(T)
@njit
def walk(H,L,C,TA,i0,sg,e,sl,tp,tmax):
    risk=abs(e-sl)
    for i in range(i0,len(H)):
        adv=L[i] if sg==1 else H[i]; fav=H[i] if sg==1 else L[i]
        if sg*(adv-sl)<=0: return -1.0,i
        if sg*(fav-tp)>=0: return sg*(tp-e)/risk,i
        if TA[i]+60>=tmax: return sg*(C[i]-e)/risk,i
    return np.nan,-1
def bars(tf):
    out=[];cur=None
    for x in c1:
        k=x["time"]//(tf*60)*(tf*60)
        if cur and cur[0]==k:
            cur[2]=max(cur[2],x["high"]);cur[3]=min(cur[3],x["low"]);cur[4]=x["close"]
        else: cur=[k,x["open"],x["high"],x["low"],x["close"]];out.append(cur)
    b=np.array(out);return b[:,0].astype(np.int64),b[:,1],b[:,2],b[:,3],b[:,4]
def sma(x,n):
    out=np.full(len(x),np.nan);c=np.cumsum(np.insert(x,0,0.0));out[n-1:]=(c[n:]-c[:-n])/n;return out
def rsi(c,n):
    d=np.diff(c,prepend=c[0]);g=np.maximum(d,0);l=np.maximum(-d,0);out=np.full(len(c),50.0);ag=al=0.0
    for i in range(1,len(c)):
        ag=(ag*(n-1)+g[i])/n;al=(al*(n-1)+l[i])/n
        out[i]=100.0 if al==0 else 100-100/(1+ag/al)
    return out
def roll(x,n,fn):
    from numpy.lib.stride_tricks import sliding_window_view as W
    out=np.full(len(x),np.nan);out[n:]=fn(W(x,n)[:-1],axis=1);return out   # previous n bars, excludes current
def custom(kind,tf):
    t,o,h,l,c=bars(tf);pc=np.roll(c,1);tr=np.maximum(h,pc)-np.minimum(l,pc);atr=sma(tr,14);out=[]
    if kind=="connors":
        r=rsi(c,2);m=sma(c,200);buy=(r<5)&(c>m);sell=(r>95)&(c<m);bsl=c-1.5*atr;ssl=c+1.5*atr
    elif kind=="rsi14":
        r=rsi(c,14);buy=(r<25);sell=(r>75);bsl=c-1.5*atr;ssl=c+1.5*atr
    elif kind=="bands":
        m=sma(c,20);sd=np.sqrt(np.maximum(sma(c*c,20)-m*m,0));r=rsi(c,14);buy=(c<m-2*sd)&(r<35);sell=(c>m+2*sd)&(r>65);bsl=c-1.5*atr;ssl=c+1.5*atr
    elif kind=="soup":
        n=60 if tf==1 else 24;hh=roll(h,n,np.max);ll=roll(l,n,np.min);buy=(l<ll)&(c>ll);sell=(h>hh)&(c<hh);bsl=l-.2*atr;ssl=h+.2*atr
    elif kind=="breakout":
        n=60 if tf==1 else 24;hh=roll(h,n,np.max);ll=roll(l,n,np.min);buy=(c>hh);sell=(c<ll);bsl=c-1.5*atr;ssl=c+1.5*atr
    elif kind=="burst":
        body=c-o;buy=body>1.5*atr;sell=body<-1.5*atr;bsl=c-1.2*atr;ssl=c+1.2*atr
    for i in np.where((buy|sell)&~np.isnan(atr))[0]:
        if i<210: continue
        out.append((int(t[i])+tf*60,1 if buy[i] else -1,float(bsl[i] if buy[i] else ssl[i])))
    return out
def bot(name):
    tf=SG.ALL[name][2]; base=c1 if tf==1 else c5; step=60*86400; warm=15*86400
    BT=T if tf==1 else T5; out={}; a=BT[0]
    while a<=BT[-1]:
        chunk=base[bisect.bisect_left(BT,a-warm):bisect.bisect_left(BT,a+step)]
        if chunk:
            for x in SG.signals(name,chunk if tf!=1 else None,"market",chunk):
                if a<=x["time"]<a+step: out[(x["time"],x["side"])]=(confirmed_at({**x,"tf":tf}),1 if x["side"]=="BUY" else -1,float(x["sl"]))
        a+=step
    return [out[k] for k in sorted(out)]
E0=int(end.timestamp()); D=86400; HO=E0-182*D; S0=E0-730*D; M=S0+(HO-S0)//2
SPREADS=(0.0,.15,.30,.50)
def summarise(rows):
    out={}
    for lab,a,b in (("h1",S0,M),("h2",M,HO),("new",HO,E0)):
        v=[x for x in rows if a<=x[0]<b]; d={"n":len(v),"win":sum(x[1]-.3/x[2]>0 for x in v)}
        for sp in SPREADS:
            eq=pk=dd=0.0
            for _,g,k in v:
                eq+=g-sp/k;pk=max(pk,eq);dd=max(dd,pk-eq)
            d[str(sp)]=(round(eq,1),round(dd,1))
        out[lab]=d
    return out
CUSTOM={"Connors RSI(2)":"connors","RSI(14) fade":"rsi14","Bollinger + RSI fade":"bands","Turtle Soup":"soup","1-hour breakout" :"breakout","Momentum burst":"burst"}
def job(name):
    t0=time.time()
    if "@" in name:
        k,tf=name.split("@");sigs=custom(CUSTOM[k],int(tf))
    else: sigs=bot(name)
    res={}
    for sess,(h0,h1_) in (("all day",(0,24)),("London+NY",(7,17))):
        use=[x for x in sigs if h0<=(x[0]%86400)//3600<h1_]
        for tpR in (1,1.5,2,3):
            for hold in (15,30,60,120):
                busy={1:0,-1:0};rows=[]
                for ca,sg,sl in use:
                    if ca<busy[sg]: continue
                    i0=int(np.searchsorted(TA,ca))
                    if i0>=len(TA) or TA[i0]-ca>300: continue
                    e=O[i0];risk=sg*(e-sl)
                    if not 1.0<=risk<=8.0: continue
                    g,xi=walk(H,L,C,TA,i0,sg,e,sl,e+sg*tpR*risk,int(TA[i0])+hold*60)
                    if xi<0: continue
                    busy[sg]=int(TA[xi])+60;rows.append((ca,g,risk))
                res[f"{sess}|{tpR}R|{hold}m"]=summarise(rows)
    return name,res,time.time()-t0
names=[n for n in SG.LINEUP if SG.ALL[n][2] in (1,5)]+[f"{k}@{tf}" for k in CUSTOM for tf in (1,5)]
print("to test",len(names),flush=True)
allres={}
with mp.get_context("fork").Pool(4) as p:
    for name,res,secs in p.imap_unordered(job,names):
        allres[name]=res
        print(f"done {len(allres)}/{len(names)} {secs:6.0f}s {name}",flush=True)
blob=base64.b64encode(gzip.compress(json.dumps(allres,separators=(",",":"),default=lambda o:o.item()).encode(),9)).decode()
for i in range(0,len(blob),8000): print("DATA|"+blob[i:i+8000],flush=True)
print("DATA_END",len(blob))
