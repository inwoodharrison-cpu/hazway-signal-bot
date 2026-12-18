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

@njit
def walk(H,L,C,i0,sg,e,sl,tp,maxb):
    risk=abs(e-sl); rr=abs(tp-e)/risk
    for i in range(i0,min(len(H),i0+maxb)):
        adv=L[i] if sg==1 else H[i]; fav=H[i] if sg==1 else L[i]
        if sg*(adv-sl)<=0: return -1.0,i
        if sg*(fav-tp)>=0: return rr,i
    j=min(len(H),i0+maxb)-1
    return sg*(C[j]-e)/risk,j




@njit
def firstTouch(L,k0,kend,lvl):
    for k in range(k0,min(kend,len(L))):
        if L[k]<=lvl: return k
    return -1

SPREAD=0.45
SPLIT=int(dt.datetime(2026,2,28,tzinfo=U).timestamp())
H1n=-L1; L1n=-H1; C1n=-C1

def gen(sec,S,W,M,IMP,tag):
    t,o,h,l,c=agg(sec); atr=atr14(h,l,c); n=len(t); rows=[]
    for sg in (1,-1):
        if sg==1: O,H,L,Cc,HH,LL,CC=o,h,l,c,H1,L1,C1
        else: O,H,L,Cc,HH,LL,CC=-o,-l,-h,-c,H1n,L1n,C1n
        sw_hi=[]; sw_lo=[]; setups=[]; orders=[]; lastSweep=-999
        for i in range(2*S+1,n):
            a=atr[i]
            if a!=a: continue
            j=i-S
            if H[j]>H[j-S:j].max() and H[j]>=H[j+1:i+1].max(): sw_hi.append((H[j],j))
            if L[j]<L[j-S:j].min() and L[j]<=L[j+1:i+1].min(): sw_lo.append((L[j],j))
            # sweep of unswept swing low (wick through, close back above)
            keep=[]
            for lv in sw_lo:
                if i-lv[1]>150: continue
                if L[i]<lv[0]:
                    if Cc[i]>lv[0]:
                        his=[x for x in sw_hi if x[1]<i and x[1]>lv[1]-60]
                        if his:
                            SH=his[-1][0]
                            setups.append(dict(s=i,lowx=L[i],SH=SH,exp=i+W)); lastSweep=i
                    continue
                keep.append(lv)
            sw_lo=keep
            # fvg + bos + displacement at bar i
            fv=L[i]>H[i-2] and L[i]-H[i-2]>=0.1*a and (H[i-1]-L[i-1])>=IMP*atr[i-1]
            bos_ok=lambda SH:(Cc[i-1]>SH or Cc[i]>SH)
            if fv:
                for st in setups:
                    if st.get('done') or i>st['exp'] or i-2<st['s']: continue
                    if bos_ok(st['SH']):
                        st['done']=True
                        orders.append(dict(top=L[i],bot=H[i-2],start=i+1,exp=i+M,lowx=min(st['lowx'],L[st['s']:i+1].min()),leg=H[st['s']:i+1].max(),tg='sweep'))
                if i-lastSweep>40 and not any(not st.get('done') and i<=st['exp'] for st in setups):
                    SHs=[x for x in sw_hi if x[1]<i-2]
                    if SHs and (Cc[i-1]>SHs[-1][0] or Cc[i]>SHs[-1][0]):
                        orders.append(dict(top=L[i],bot=H[i-2],start=i+1,exp=i+M,lowx=L[max(0,i-12):i+1].min(),leg=H[i-12:i+1].max(),tg='nosweep'))
            setups=[st for st in setups if i<=st['exp'] and not st.get('done')]
            # manage orders
            rem=[]
            for od in orders:
                if i<od['start']: rem.append(od); continue
                if i>od['exp']: continue
                ce=(od['top']+od['bot'])/2
                if L[i]<=ce:
                    k0=int(np.searchsorted(TA,t[i],side="left")); k1=k0+sec//60
                    f=firstTouch(LL,k0,k1,ce)
                    if f<0: continue
                    hr=int((t[i]%86400)//3600)
                    for slt in ('fvg','sweep'):
                        a_=atr[i]
                        sl=(od['bot'] if slt=='fvg' else od['lowx'])-0.2*a_
                        risk=ce-sl
                        if risk<1.0 or risk>14.0: continue
                        res={}
                        for rr in (1.0,1.5,2.0,3.0,'leg'):
                            if rr=='leg':
                                if od['leg']-ce<0.8*risk: res[rr]=None; continue
                                tp=od['leg']
                            else: tp=ce+rr*risk
                            r,_=walk(HH,LL,CC,f,1,ce,sl,tp,480); res[rr]=r-SPREAD/risk
                        rows.append(dict(t=int(t[i]),sg=sg,tag=od['tg'],slt=slt,hr=hr,risk=float(risk),res=res))
                    continue
                if Cc[i]<od['bot']: continue
                rem.append(od)
            orders=rem
    return rows

def stat(sel,rr):
    sel=[r for r in sel if r["res"][rr] is not None]; m=len(sel)
    if m==0: return "n=0"
    av=sum(r["res"][rr] for r in sel)/m; wr=sum(1 for r in sel if r["res"][rr]>0)/m
    return f"n={m} win={wr*100:.0f}% avgR={av:+.3f}"
def show(rows,lab,f):
    for rr in (1.0,1.5,2.0,3.0,'leg'):
        sel=[r for r in rows if f(r)]
        print(f" {lab} tp={rr} | train {stat([r for r in sel if r['t']<SPLIT],rr)} | test {stat([r for r in sel if r['t']>=SPLIT],rr)}",flush=True)

for sec,S,W,M,IMP in ((900,3,12,16,1.0),(900,5,16,16,1.0),(300,5,24,24,1.0),(900,3,12,16,0.7)):
    rows=gen(sec,S,W,M,IMP,'x')
    print(f"==== tf={sec//60}m swing={S} window={W} orderlife={M} imp={IMP} total={len(rows)}",flush=True)
    for slt in ('fvg','sweep'):
        print("-- SL at",slt,flush=True)
        show(rows,"SWEEP setup",lambda r:r['tag']=='sweep' and r['slt']==slt)
        show(rows,"NO sweep   ",lambda r:r['tag']=='nosweep' and r['slt']==slt)
        show(rows,"SWEEP+killzone(7-10,12-16)",lambda r:r['tag']=='sweep' and r['slt']==slt and (7<=r['hr']<10 or 12<=r['hr']<16))
        show(rows,"SWEEP long only",lambda r:r['tag']=='sweep' and r['slt']==slt and r['sg']==1)
        show(rows,"SWEEP short only",lambda r:r['tag']=='sweep' and r['slt']==slt and r['sg']==-1)
