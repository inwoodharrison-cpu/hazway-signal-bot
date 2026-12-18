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





SPLIT=int(dt.datetime(2026,2,28,tzinfo=U).timestamp())
def mirror(sec,S=5,W=16,M=16,IMP=1.0,RR=2.0,BUF=0.2,KZ=False):
    t,o,h,l,c=agg(sec); atr=atr14(h,l,c); n=len(t); out=[]
    for sg in (1,-1):
        H,L,C=(h,l,c) if sg==1 else (-l,-h,-c)
        st=[0]*16; lv=[]; SHl=None
        for i in range(2*S+1,n):
            a=atr[i]
            if a!=a: continue
            a1=atr[i-1] if atr[i-1]==atr[i-1] else a
            j=i-S
            ph=H[j] if (H[j]>H[j-S:j].max() and H[j]>=H[j+1:i+1].max()) else None
            pl=L[j] if (L[j]<L[j-S:j].min() and L[j]<=L[j+1:i+1].min()) else None
            if ph is not None: SHl=ph
            for k in range(len(lv)-1,-1,-1):
                if L[i]<lv[k]:
                    if C[i]>lv[k] and SHl is not None:
                        st[0]=1;st[1]=i;st[2]=L[i];st[3]=SHl;st[4]=i+W
                    lv.pop(k)
            if pl is not None:
                lv.append(pl)
                if len(lv)>10: lv.pop(0)
            hr=int((t[i]%86400)//3600); kz=(7<=hr<10) or (12<=hr<16); allow=(not KZ) or kz
            armed=False
            if st[0]==1:
                if i>st[4]: st[0]=0
                elif i>st[1] and st[5]==0 and allow:
                    fv=L[i]>H[i-2] and L[i]-H[i-2]>=0.1*a and (H[i-1]-L[i-1])>=IMP*a1 and i-2>=st[1]
                    if fv and (C[i-1]>st[3] or C[i]>st[3]):
                        top=L[i];bot=H[i-2];ce=(top+bot)/2;sl=bot-BUF*a;risk=ce-sl
                        if 0.15*a<=risk<=2.5*a:
                            st[5]=1;st[6]=top;st[7]=bot;st[8]=i+1;st[9]=i+M;st[10]=ce;st[11]=sl;st[12]=ce+RR*risk;armed=True;st[14]=t[i]
                        st[0]=0
            os_=st[5]
            if os_==1 and not armed and i>=st[8]:
                if i>st[9]: st[5]=0
                elif L[i]<=st[10]:
                    if L[i]<=st[11]: out.append((st[14],-1.0-0.0)); st[5]=0
                    else: st[5]=2
                elif C[i]<st[7]:
                    out.append((st[14],'F')); st[5]=0
            elif os_==2:
                if L[i]<=st[11]: out.append((st[14],-1.0)); st[5]=0
                elif H[i]>=st[12]: out.append((st[14],RR)); st[5]=0
    return out
for (sec,S,W,M) in ((900,5,16,16),(900,3,12,16),(300,5,24,24)):
  for KZ in (False,True):
    r=mirror(sec,S,W,M,KZ=KZ)
    def summ(x):
        f=sum(1 for _,v in x if v=='F'); tr=[v for _,v in x if v!='F']
        w=sum(1 for v in tr if v>0); k=len(tr)
        return f"trades={k} hit={w} stopped={k-w} failed={f} win={100*w/k:.0f}%" if k else "none"
    print(f"tf={sec//60}m swing={S} killzoneOnly={KZ} ALL:",summ(r),"| 2R net (no spread) R=",round(sum(v for _,v in r if v!='F'),1),flush=True)
    print("   first half:",summ([x for x in r if x[0]<SPLIT]),"| second half:",summ([x for x in r if x[0]>=SPLIT]),flush=True)
