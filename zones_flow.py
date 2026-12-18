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
t,o,h,l,c=agg(900); atr=atr14(h,l,c)
n=len(t)
# per-15m proxies from 1m candles
rng=np.maximum(H1-L1,1e-9)
dl=V1*(2*(C1-L1)/rng-1)          # close-location delta proxy
cd=np.concatenate([[0],np.cumsum(dl)]); cv=np.concatenate([[0],np.cumsum(V1)])
i0=np.searchsorted(TA,t,side="left"); i1_=np.searchsorted(TA,t+900,side="left")
bd=cd[i1_]-cd[i0]; bv=cv[i1_]-cv[i0]
vavg=np.array([bv[max(0,i-20):i].mean() if i>5 else np.nan for i in range(n)])
print("vol sample",V1[:5],bv[1000:1003],flush=True)
rows=[]
for S,IMP in ((8,2.2),(12,2.2),(5,1.6)):
    ev=engine(t,o,h,l,c,atr,S,IMP,0.35,True)
    for i,e in enumerate(ev):
        for k in e:
            kind,sg,x,y,st,flip,col=k
            if st<2 or not col: continue
            if kind=="rej": sl=(x+0.3*atr[i]) if sg==-1 else (y-0.3*atr[i])
            else: sl=x+0.3*atr[i] if sg==-1 else x-0.3*atr[i]
            j=int(np.searchsorted(TA,t[i]+900,side="left"))
            if j>=len(TA): continue
            en=O1[j]; risk=sg*(en-sl)
            if risk<1.0 or risk>8.0: continue
            r,_=walk(H1,L1,C1,j,sg,en,sl,en+sg*3.0*risk,720); r3=r-SPREAD/risk
            vr=bv[i]/vavg[i] if vavg[i]==vavg[i] and vavg[i]>0 else np.nan
            dn=bd[i]/bv[i] if bv[i]>0 else 0.0
            rows.append(dict(cfg=f"S{S}i{IMP}",kind=kind,sg=sg,t=int(t[i]),r3=r3,vr=float(vr),dn=float(dn),small=bool((h[i]-l[i])<atr[i]),rejc=bool((c[i]<o[i]) if sg==-1 else (c[i]>o[i]))))
print("events",len(rows),flush=True)
def summ(sel):
    n_=len(sel)
    if n_==0: return (0,0.0,0.0)
    return (n_,round(sum(x["r3"] for x in sel)/n_,3),round(sum(1 for x in sel if x["r3"]>0)/n_,3))
def show(lab,f,base):
    sel=[r for r in base if f(r)]
    print("  ",lab,"train",summ([r for r in sel if r["t"]<SPLIT]),"test",summ([r for r in sel if r["t"]>=SPLIT]),flush=True)
for cfg in sorted(set(r["cfg"] for r in rows)):
    for kind in ("rej","sweep"):
        base=[r for r in rows if r["cfg"]==cfg and r["kind"]==kind]
        print("==",cfg,kind,flush=True)
        show("all",lambda r:True,base)
        # delta agrees with trade direction (sell wants negative delta share)
        show("delta agrees",lambda r:r["dn"]*r["sg"]<0 ,base)
        show("delta disagrees (absorbed)",lambda r:r["dn"]*r["sg"]>0 ,base)
        for T in (1.2,1.5,2.0):
            show(f"vol>={T}x avg",lambda r:r["vr"]>=T,base)
            show(f"vol>={T}x avg + small range (absorption)",lambda r:r["vr"]>=T and r["small"],base)
            show(f"vol>={T}x avg + delta agrees",lambda r:r["vr"]>=T and r["dn"]*r["sg"]<0,base)
        show("vol<1x avg",lambda r:r["vr"]<1.0,base)
