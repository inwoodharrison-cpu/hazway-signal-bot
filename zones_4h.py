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
                if trading_bar(t): m1[t]=(float(x.open),float(x.high),float(x.low),float(x.close),float(x.volume))
            break
        except Exception as e:
            print("retry",a,type(e).__name__,flush=True); time.sleep(5)
    else: raise SystemExit(f"no data for {a}")
    a=b
TA=np.array(sorted(m1)); O1=np.array([m1[t][0] for t in TA]);H1=np.array([m1[t][1] for t in TA]);L1=np.array([m1[t][2] for t in TA]);C1=np.array([m1[t][3] for t in TA]);V1=np.array([m1[t][4] for t in TA])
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

SPREAD=0.45
SPLIT=int(dt.datetime(2026,2,28,tzinfo=U).timestamp())
t,o,h,l,c=agg(900); atr=atr14(h,l,c); n=len(t)
cand={}
for i in range(n):
    cand.setdefault(int(t[i])//14400,[]).append(i)
keys=sorted(cand)
rows=[]
for ki in range(1,len(keys)):
    k=keys[ki]
    if k-1 not in cand: continue
    idx=cand[k]
    if len(idx)<12: continue
    prev=cand[k-1]
    pHi=max(h[q] for q in prev); pLo=min(l[q] for q in prev)
    O4=o[idx[0]]
    rl=l[idx[0]]; rh=h[idx[0]]
    done=False
    for jj in range(1,len(idx)-1):
        i=idx[jj]
        rl=min(rl,l[i]); rh=max(rh,h[i])
        a_=atr[i]
        for sg in (1,-1):
            if sg==1:
                cross=c[i]>O4 and c[i-1]<=O4
                wick=O4-rl
                swept=rl<pLo
                sl=rl-0.2*a_
            else:
                cross=c[i]<O4 and c[i-1]>=O4
                wick=rh-O4
                swept=rh>pHi
                sl=rh+0.2*a_
            if not cross or wick<0.5*a_: continue
            j=int(np.searchsorted(TA,t[i]+900,side="left"))
            if j>=len(TA): continue
            en=O1[j]; risk=sg*(en-sl)
            if risk<1.0 or risk>12.0: continue
            res={}
            for rr in (1.0,1.5,2.0,3.0):
                r,_=walk(H1,L1,C1,j,sg,en,sl,en+sg*rr*risk,480); res[rr]=r-SPREAD/risk
            hr=int((t[i]%86400)//3600)
            rows.append(dict(t=int(t[i]),sg=sg,wick=float(wick/a_),swept=bool(swept),jj=jj,sess=7<=hr<17,risk=float(risk),res=res))
            done=True
            break
        if done: break
print("4h candles",len(keys),"trades",len(rows),flush=True)
def stat(sel,rr):
    m=len(sel)
    if m==0: return "n=0"
    av=sum(r["res"][rr] for r in sel)/m; wr=sum(1 for r in sel if r["res"][rr]>0)/m
    return f"n={m} win={wr*100:.0f}% avgR={av:+.3f}"
def show(lab,f):
    for rr in (1.0,1.5,2.0,3.0):
        sel=[r for r in rows if f(r)]
        print(f" {lab} target {rr}R | train {stat([r for r in sel if r['t']<SPLIT],rr)} | test {stat([r for r in sel if r['t']>=SPLIT],rr)}",flush=True)
show("ALL wick+flip",lambda r:True)
show("swept previous 4H high/low",lambda r:r["swept"])
show("NOT swept",lambda r:not r["swept"])
show("wick>=1.0 ATR",lambda r:r["wick"]>=1.0)
show("wick>=1.0 ATR + swept",lambda r:r["wick"]>=1.0 and r["swept"])
show("London/NY hours",lambda r:r["sess"])
show("swept + London/NY",lambda r:r["swept"] and r["sess"])
