import numpy as np,csv,os,datetime as dt,pickle,warnings;warnings.filterwarnings('ignore')
from numba import njit
ep=lambda s:dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp()
spy=np.load('px/SPY.npy');T=spy[:,0];n=len(T);iv={}
for r in csv.DictReader(open('iv.csv')): iv.setdefault(r['ticker'],[]).append((ep(r['start_date']),ep(r['end_date']) if r['end_date'] else 9e18))
tk=[s for s in sorted(iv) if os.path.exists(f'px/{s}.npy')];m=len(tk);O,H,L,C,Q,P=(np.full((n,m),np.nan) for _ in range(6));M=np.zeros((n,m),bool)
for j,s in enumerate(tk):
    x=np.load(f'px/{s}.npy');i=np.searchsorted(T,x[:,0]);k=(i<n)&(T[np.minimum(i,n-1)]==x[:,0]);x,i=x[k],i[k]
    f=x[:,6]/x[:,4];ok=(f>0)&(x[:,3]>0);x,i,f=x[ok],i[ok],f[ok]
    for A,c in((O,1),(H,2),(L,3),(C,4)): A[i,j]=x[:,c]*f
    Q[i,j]=x[:,5]*x[:,4];P[i,j]=x[:,4]
    for a,b in iv[s]: M[(T>=a)&(T<b),j]=1
bad=np.abs(np.log(C[1:]/C[:-1]))>1.;C[1:][bad]=np.nan;O[1:][bad]=np.nan;M&=~np.isnan(C)
yr=np.array([dt.datetime.fromtimestamp(t,dt.timezone.utc).year for t in T])
if __name__=='__main__': print({y:(int(M[yr==y].sum(1).mean())) for y in range(2000,2027,2)},'members with prices (of ~500)')
def sh(X,k=1):
    if k==0: return X
    Y=np.full(X.shape,np.nan);Y[k:]=X[:-k];return Y
def ma(X,k): c=np.nancumsum(np.nan_to_num(X),0);o=np.full(X.shape,np.nan);o[k:]=(c[k:]-c[:-k])/k;v=np.cumsum(np.isnan(X),0);b=np.ones(X.shape,bool);b[k:]=(v[k:]-v[:-k])>0;o[b]=np.nan;return o
import pandas as pd
rmax=lambda X,k:pd.DataFrame(X).rolling(k,min_periods=k).max().values
rmin=lambda X,k:pd.DataFrame(X).rolling(k,min_periods=k).min().values
R=C/sh(C)-1;OO=np.full((n,m),np.nan);OO[:-1]=O[1:]/O[:-1]-1;OO=np.where(np.isnan(OO),0,OO);OO=np.clip(OO,-.9,1.5)
@njit
def hold(E,X,mx,O):
    """E: entry sign at a close, X: exit flag at a close. Position over open i+1 -> i+2 stored at row i+1."""
    n,m=E.shape;W=np.zeros((n,m));N=np.zeros((n,m))
    for j in range(m):
        p=0;a=0
        for i in range(n-1):
            if p!=0:
                a+=1
                if a>=mx or X[i,j]: p=0
            if p==0 and E[i,j]!=0 and not np.isnan(O[i+1,j]): p=E[i,j];a=0;N[i+1,j]=1
            W[i+1,j]=p
    return W,N
COST=.0015;FIN=.065/252       # round trip spread + slippage 0.15%, CFD financing 6.5% a year on longs, nothing earned on shorts
uni=np.array([np.nanmean(OO[i][M[i]]) if M[i].any() else 0 for i in range(n)])
A=(yr>=2000)&(yr<=2015);B=yr>=2016
def tst(x):
    w=np.add.reduceat(x,np.arange(0,len(x),5));s=w.std(ddof=1);return 0 if s==0 else w.mean()/s*len(w)**.5
RES=[]
def score(tag,E,X,mx):
    W,N=hold(np.where(M,np.nan_to_num(E),0),np.nan_to_num(X).astype(bool),mx,O);k=np.abs(W).sum(1);w=1/np.maximum(k,20)
    g=(W*OO).sum(1);net=W.sum(1);fin=np.maximum(W,0).sum(1)*FIN;cst=N.sum(1)*COST
    raw=(g-fin-cst)*w;hd=(g-net*uni-cst)*w                # hedged: against owning everything, financing nets off
    tr=N.sum(1);per=lambda z:( (g-net*uni-cst)[z].sum()/max(1,tr[z].sum()),(g-fin-cst)[z].sum()/max(1,tr[z].sum()))
    RES.append(dict(tag=tag,nA=int(tr[A].sum()),nB=int(tr[B].sum()),t=(tst(raw[A]),tst(raw[B])),h=(tst(hd[A]),tst(hd[B])),pa=per(A),pb=per(B),raw=raw,hd=hd,yA=raw[A].sum()/16,yB=raw[B].sum()/11,gross=(tst(((g-net*uni)*w)[A]),tst(((g-net*uni)*w)[B]))))
if __name__=='__main__':
    no=np.zeros((n,m));up=C>ma(C,200);d=np.nan_to_num(np.diff(C,axis=0,prepend=C[:1]));
    def rsi(k):
        u=pd.DataFrame(np.maximum(d,0)).ewm(alpha=1/k,adjust=False).mean().values;v=pd.DataFrame(np.maximum(-d,0)).ewm(alpha=1/k,adjust=False).mean().values;return 100*u/(u+v+1e-12)
    r2=rsi(2);m5=ma(C,5);ibs=(C-L)/(H-L+1e-9);sc=spy[:,6];mk=(sc>pd.Series(sc).rolling(200).mean().values)[:,None]
    vol=np.sqrt(ma(np.nan_to_num(R)**2,20));res={k:C/sh(C,k)-1 for k in(1,3,5,10)};res={k:v-np.nanmean(np.where(M,v,np.nan),1,keepdims=True) for k,v in res.items()}
    for reg,g in(('',True),(' market up',mk),(' market down',~mk)):
        for th in(5,10): score(f'RSI2<{th} above 200{reg}',(r2<th)&up&g,C>m5,10);score(f'RSI2>{100-th} below 200 short{reg}',-1.*((r2>100-th)&~up&g),C<m5,10)
        for h in(1,3,5): score(f'weak close, above 200, hold {h}{reg}',(ibs<.1)&up&g,no,h)
        for k in(1,3,5,10):
            z=res[k]/(vol*k**.5)
            for th in(2.,3.):
                for h in(1,3,5,10): score(f'fell more than market {k}d>{th} hold {h}{reg}',(z<-th)&g,no,h);score(f'rose more than market {k}d>{th} short hold {h}{reg}',-1.*((z>th)&g),no,h)
        for k in(4,5,6): score(f'{k} down days above 200{reg}',(sum((sh(d,q)<0).astype(int) for q in range(k))==k)&up&g,C>m5,10)
        gapv=O/sh(C)-1;vr=Q/sh(ma(Q,50))
        for th in(.04,.08):
            for h in(1,5,20,60):
                for sg,nm in((1,'follow'),(-1,'fade')): score(f'news gap up>{th:.0%} {nm} {h}d{reg}',sg*((gapv>th)&(vr>2)&g)*1.,no,h);score(f'news gap down>{th:.0%} {nm} {h}d{reg}',-sg*((gapv<-th)&(vr>2)&g)*1.,no,h)
        hi=sh(rmax(H,252))
        for h in(5,20,60): score(f'new 1-year high on volume hold {h}{reg}',(C>hi)&(vr>1.5)&g,no,h)
        mom=sh(C,21)/sh(C,252)-1;rk=pd.DataFrame(np.where(M,mom,np.nan)).rank(axis=1,pct=True).values;me=np.r_[np.diff(np.array([dt.datetime.fromtimestamp(t,dt.timezone.utc).month for t in T]))!=0,False][:,None]
        for q in(.9,.95): score(f'12-month winners top {1-q:.0%} monthly{reg}',(rk>q)&me&g,me*1.,30);score(f'12-month losers short bottom {1-q:.0%}{reg}',-1.*((rk<1-q)&me&g),me*1.,30)
        # dip inside a strong stock
        for th in(10,): score(f'12-month winners RSI2<{th}{reg}',(rk>.8)&(r2<th)&g,C>m5,10)
    pickle.dump([{k:v for k,v in r.items() if k not in('raw','hd')} for r in RES],open('res.pkl','wb'))
    from statistics import NormalDist as ND;U=[r for r in RES if r['nA']>=200 and r['nB']>=100];bar=ND().inv_cdf(1-1/(2*len(U)));print(len(U),'tests, luck bar',round(bar,2))
    a=np.array([r['t'] for r in U]);h=np.array([r['h'] for r in U]);print('money: corr',np.corrcoef(a.T)[0,1].round(2),'| vs owning all: corr',np.corrcoef(h.T)[0,1].round(2))
    for nm,key in(('MADE MONEY by itself','t'),('BEAT owning all the shares','h')):
        print(nm);
        for r in sorted(U,key=lambda r:-r[key][0])[:16]: print(f"  {r['tag']:58} n {r['nA']}/{r['nB']} t {r['t'][0]:+.1f}->{r['t'][1]:+.1f} vs all {r['h'][0]:+.1f}->{r['h'][1]:+.1f} per trade {r['pa'][1]:+.2%}->{r['pb'][1]:+.2%} (vs all {r['pa'][0]:+.2%}->{r['pb'][0]:+.2%}) yr {r['yA']:+.1%}->{r['yB']:+.1%}")
