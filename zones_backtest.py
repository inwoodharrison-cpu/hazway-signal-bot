import datetime as dt, time, json, gzip, base64, itertools, random
import numpy as np
from numba import njit
import dukascopy_python as D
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
                if trading_bar(t): m1[t]=(float(x.open),float(x.high),float(x.low),float(x.close))
            break
        except Exception as e:
            print("retry",a,type(e).__name__,flush=True); time.sleep(5)
    else: raise SystemExit(f"no data for {a}")
    a=b
TA=np.array(sorted(m1)); O1=np.array([m1[t][0] for t in TA]);H1=np.array([m1[t][1] for t in TA]);L1=np.array([m1[t][2] for t in TA]);C1=np.array([m1[t][3] for t in TA])
del m1
print("minutes",len(TA),dt.datetime.fromtimestamp(TA[0],U),dt.datetime.fromtimestamp(TA[-1],U),flush=True)

def agg(sec):
    k=TA//sec*sec; idx=np.flatnonzero(np.r_[True,k[1:]!=k[:-1]]); ends=np.r_[idx[1:],len(TA)]
    t=k[idx]; o=O1[idx]; c=C1[ends-1]
    h=np.maximum.reduceat(H1,idx); l=np.minimum.reduceat(L1,idx)
    return t,o,h,l,c
def atr14(h,l,c):
    tr=np.maximum(h-l,np.r_[h[0]-l[0],np.maximum(abs(h[1:]-c[:-1]),abs(l[1:]-c[:-1]))]); out=np.full(len(tr),np.nan)
    if len(tr)<14: return out
    out[13]=tr[:14].mean()
    for i in range(14,len(tr)): out[i]=(out[i-1]*13+tr[i])/14
    return out

def engine(t,o,h,l,c,atr,S,IMP,TH,FVG,AGE=150):
    n=len(c); Z=[]; HL=[]; LL=[]; ev=[()]*n
    def add(sell,top,bot,left,i):
        tol=0.25*atr[i]
        for z in Z:
            if z[2]==sell and bot<=z[0]+tol and top>=z[1]-tol:
                z[3]+=1; return
        Z.append([top,bot,sell,1,i,left,False,0,False])
        if len(Z)>150: Z.pop(0)
    for i in range(2*S+1,n):
        a=atr[i-S]
        if a!=a or atr[i]!=atr[i]: continue
        j=i-S
        hj=h[j]; lj=l[j]
        if hj>h[j-S:j].max() and hj>=h[j+1:i+1].max():
            HL.append((hj,j))
            if hj-l[j+1:i+1].min()>=IMP*a:
                bt=max(o[j],c[j]); th=min(max(hj-bt,TH*a),a); add(True,hj,hj-th,j,i)
        if lj<l[j-S:j].min() and lj<=l[j+1:i+1].min():
            LL.append((lj,j))
            if h[j+1:i+1].max()-lj>=IMP*a:
                bb=min(o[j],c[j]); th=min(max(bb-lj,TH*a),a); add(False,lj+th,lj,j,i)
        if FVG:
            if h[i]<l[i-2] and l[i-2]-h[i]>=0.1*atr[i] and h[i-1]-l[i-1]>=IMP*atr[i-1]: add(True,l[i-2],h[i],i-2,i)
            if l[i]>h[i-2] and l[i]-h[i-2]>=0.1*atr[i] and h[i-1]-l[i-1]>=IMP*atr[i-1]: add(False,l[i],h[i-2],i-2,i)
        e=[]
        swH=swL=False
        if HL:
            keep=[]
            for lv in HL:
                if i-lv[1]>AGE: continue
                if h[i]>lv[0]:
                    if c[i]<lv[0]: swH=True
                    continue
                keep.append(lv)
            HL=keep
        if LL:
            keep=[]
            for lv in LL:
                if i-lv[1]>AGE: continue
                if l[i]<lv[0]:
                    if c[i]>lv[0]: swL=True
                    continue
                keep.append(lv)
            LL=keep
        newf=[]; hs=hb=0
        for z in Z:
            if z[6] or z[4]==i: continue
            if z[2]:
                if c[i]>z[0]:
                    z[6]=True
                    if z[7]<2: newf.append([z[0],z[1],False,2,i,i,False,z[7]+1,True])
                elif h[i]>=z[1]:
                    if h[i-1]<z[1]: z[3]+=1
                    hs=max(hs,z[3])
                    if c[i]<z[1]: e.append(('rej',-1,z[0],z[1],z[3],z[8],c[i]<o[i]))
            else:
                if c[i]<z[1]:
                    z[6]=True
                    if z[7]<2: newf.append([z[0],z[1],True,2,i,i,False,z[7]+1,True])
                elif l[i]<=z[0]:
                    if l[i-1]>z[0]: z[3]+=1
                    hb=max(hb,z[3])
                    if c[i]>z[0]: e.append(('rej',1,z[0],z[1],z[3],z[8],c[i]>o[i]))
        if swH: e.append(('sweep',-1,h[i],0,hs,False,c[i]<o[i]))
        if swL: e.append(('sweep',1,l[i],0,hb,False,c[i]>o[i]))
        if newf or any(z[6] for z in Z):
            Z=[z for z in Z if not z[6]]+newf
        ev[i]=tuple(e)
    return ev

@njit
def walk(H,L,C,i0,sg,e,sl,tp,maxb):
    risk=abs(e-sl); rr=abs(tp-e)/risk
    for i in range(i0,min(len(H),i0+maxb)):
        adv=L[i] if sg==1 else H[i]; fav=H[i] if sg==1 else L[i]
        if sg*(adv-sl)<=0: return -1.0,i
        if sg*(fav-tp)>=0: return rr,i
    j=min(len(H),i0+maxb)-1
    return sg*(C[j]-e)/risk,j

SPREAD=0.45
SPLIT=int(dt.datetime(2026,2,28,tzinfo=U).timestamp())
SETS={"sweep+":("sweep+",),"sweep+,flip":("sweep+","flip"),"sweep+,flip,reject":("sweep+","flip","rej"),"reject":("rej",),"flip":("flip",),"sweep":("sweep",)}
def signals(ev,t,atr,o,c,types,minstr,buf,cndl):
    out=[]
    for i,e in enumerate(ev):
        if not e: continue
        best=None
        for k in e:
            kind,sg,x,y,st,flip,col=k
            if cndl and not col: continue
            if kind=="sweep":
                if "sweep+" in types and st>=minstr: pr=0
                elif "sweep" in types: pr=3
                else: continue
                sl=x+buf*atr[i] if sg==-1 else x-buf*atr[i]
            else:
                if st<minstr: continue
                if flip and "flip" in types: pr=1
                elif (not flip) and "rej" in types: pr=2
                else: continue
                dist=x if sg==-1 else y     # sell: zone top; buy: zone bottom
                sl=dist+buf*atr[i] if sg==-1 else dist-buf*atr[i]
            if best is None or pr<best[0]: best=(pr,sg,sl)
        if best: out.append((i,best[1],best[2]))
    return out
def simulate(sig,t,rows,maxr=8.0,minr=1.0,rr=2.0,maxb=720):
    res=[]; last=-1; rk=[]
    for i,sg,sl in sig:
        i1=int(np.searchsorted(TA,t[i]+rows,side="left"))
        if i1>=len(TA) or i1<=last: continue
        e=O1[i1]; risk=sg*(e-sl)
        if risk<minr or risk>maxr: continue
        tp=e+sg*rr*risk
        r,j=walk(H1,L1,C1,i1,sg,e,sl,tp,maxb); last=j
        res.append((t[i],r-SPREAD/risk,risk))
    return res
def stat(res,lo,hi):
    r=[x[1] for x in res if lo<=x[0]<hi]
    if not r: return (0,0.0,0.0)
    return (len(r),round(sum(r),1),round(sum(1 for x in r if x>0)/len(r),3))

results=[]; best_cache={}
for tf,sec in (("15m",900),("1h",3600)):
    t,o,h,l,c=agg(sec); atr=atr14(h,l,c)
    for S,IMP,FVG in itertools.product((3,5,8,12),(1.0,1.6,2.2),(True,False)):
        ev=engine(t,o,h,l,c,atr,S,IMP,0.35,FVG)
        nev=sum(len(e) for e in ev)
        print(tf,S,IMP,FVG,"events",nev,flush=True)
        for sname,types in SETS.items():
            for minstr,buf,cndl,rr in itertools.product((1,2,3),(0.1,0.3,0.6),(True,False),(1.5,2.0,3.0)):
                sig=signals(ev,t,atr,o,c,types,minstr,buf,cndl)
                if len(sig)<20: continue
                res=simulate(sig,t,sec,rr=rr)
                tr=stat(res,0,SPLIT); te=stat(res,SPLIT,10**12)
                results.append(dict(tf=tf,S=S,imp=IMP,fvg=FVG,types=sname,minstr=minstr,buf=buf,candle=cndl,rr=rr,train=tr,test=te))
                if tr[0]>=60 and te[0]>=30 and tr[1]/tr[0]>0.08: best_cache[len(results)-1]=res
print("configs",len(results),flush=True)
ok=[(k,r) for k,r in enumerate(results) if r["train"][0]>=60 and r["test"][0]>=30]
ok.sort(key=lambda kr:-kr[1]["train"][1]/kr[1]["train"][0])
print("TOP 25 by TRAIN avg R (train to Feb 2026, test after):")
for k,r in ok[:25]: print(json.dumps(r),"avgTrain",round(r["train"][1]/r["train"][0],3),"avgTest",round(r["test"][1]/max(1,r["test"][0]),3),flush=True)
both=[(k,r) for k,r in ok if r["train"][1]>0 and r["test"][1]>0]
print("configs with enough trades:",len(ok),"profitable in both periods:",len(both),flush=True)
# null test on best-by-train
okc=[x for x in ok if x[0] in best_cache]
if okc:
    k0,r0=okc[0]; res=best_cache[k0]; te=[x for x in res if x[0]>=SPLIT]
    avg=sum(x[1] for x in te)/len(te); rk=[x[2] for x in te]
    sec=900 if r0["tf"]=="15m" else 3600
    lo=int(np.searchsorted(TA,SPLIT)); hi=len(TA)-800
    nulls=[]; rng=random.Random(7)
    for rep in range(300):
        tot=0;n=0
        for _ in range(len(te)):
            i1=rng.randrange(lo,hi); sg=rng.choice((1,-1)); risk=rng.choice(rk); e=O1[i1]; sl=e-sg*risk; tp=e+sg*r0["rr"]*risk
            r,_j=walk(H1,L1,C1,i1,sg,e,sl,tp,720); tot+=r-SPREAD/risk; n+=1
        nulls.append(tot/n)
    nulls.sort()
    print("NULL for best config: its test avg",round(avg,3),"random-entry avg mean",round(sum(nulls)/len(nulls),3),"95th pct",round(nulls[int(.95*len(nulls))],3),flush=True)
blob=base64.b64encode(gzip.compress(json.dumps(results).encode())).decode()
print("DATA|"+blob)
