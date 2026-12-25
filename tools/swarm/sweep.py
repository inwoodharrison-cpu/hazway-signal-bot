import numpy as np,pickle,datetime as dt,sys
from numba import njit,prange
Z=np.load('sw.npz',allow_pickle=True);T,O,C,SP,ny,nyd,ld=[Z[k] for k in('T','O','C','SP','ny','nyd','ld')];names=list(Z['names']);G=np.array(Z['groups']);fin=Z['fin'].astype(float);n,m=O.shape
# off-scale prices (JPN225, USDCNH, XAGAUD): against a slow median
for j in range(m):
    i=np.flatnonzero(~np.isnan(C[:,j]));c=C[i,j];p=np.pad(c,12,mode='edge');w=np.median(np.lib.stride_tricks.sliding_window_view(p,25),axis=1);u=np.median(c)
    bad=(abs(np.log(c/w))>.5)|(abs(np.log(O[i,j]/w))>.5)
    seg=np.flatnonzero(abs(np.diff(np.log(c[~bad])))>1)
    if len(seg): print('scale jump',names[j],len(seg)); q=np.flatnonzero(~bad);parts=np.split(q,seg+1);U=np.median(c[max(parts,key=len)]);bad|=~np.isin(np.arange(len(c)),np.concatenate([x for x in parts if abs(np.log(np.median(c[x])/U))<1]))
    for M in(O,C,SP): M[i[bad],j]=np.nan
op=~np.isnan(O)
@njit
def ff(X):
    Y=X.copy()
    for j in range(X.shape[1]):
        for i in range(1,X.shape[0]):
            if np.isnan(Y[i,j]): Y[i,j]=Y[i-1,j]
    return Y
OF=ff(np.where(op,O,ff(C)));CF=ff(C);LC=np.log(CF)
R=np.zeros((n,m));R[:-1]=np.log(OF[1:]/OF[:-1]);R=np.nan_to_num(R)      # held over bar k: open k to open k+1
hr=np.zeros((n,m));hr[1:]=np.nan_to_num(LC[1:]-LC[:-1])
@njit
def ew(x,op,hl):
    a=1-.5**(1/hl);o=np.full(x.shape,np.nan)
    for j in range(x.shape[1]):
        v=0.;w=0.
        for i in range(x.shape[0]):
            if op[i,j]: v=(1-a)*v+a*x[i,j]**2;w=(1-a)*w+a
            if w>.7: o[i,j]=np.sqrt(v/w)
    return o
V=ew(hr,op,480)*np.sqrt(24)          # one usual day, seen up to bar k
gap=np.r_[np.diff(T),3600]/31557600.
day=((T//86400)-(T[0]//86400)).astype(np.int64);nd=day[-1]+1;CUT=dt.datetime(2022,1,1,tzinfo=dt.timezone.utc).timestamp();cd=int(CUT//86400-T[0]//86400)
@njit(parallel=True)
def pnl(W,R,SP,V,op,gap,fin,day,nd,F):
    """W[k]: wanted position (in usual-day units) decided on data up to the close of bar k-1, traded at the open of bar k if the market is open."""
    n,m=W.shape;out=np.zeros((m,nd,2));cnt=np.zeros((m,nd))
    for j in prange(m):
        p=0.
        for k in range(1,n):
            if op[k,j]:
                w=W[k,j]
                if np.isnan(w): w=p*V[k-1,j] if p!=0 else 0.
                v=V[k-1,j]
                t=0. if (np.isnan(v) or v<=0) else (w/v)
                if np.isnan(W[k,j]): t=p
                elif p!=0 and t*p>0 and abs(t/p-1)<.25: t=p        # small size changes are not worth a trade
                if t!=p:
                    out[j,day[k],1]+=abs(t-p)*SP[k,j]*.75; 
                    if t!=0: cnt[j,day[k]]+=1
                    p=t
            if p!=0: out[j,day[k],0]+=p*R[k,j];out[j,day[k],1]+=abs(p)*fin[j]*gap[k]
    return out,cnt
def st(x):
    """t on weekly sums"""
    w=np.add.reduceat(x,np.arange(0,len(x),7));w=w
    s=w.std(ddof=1);return 0. if s==0 else w.mean()/s*len(w)**.5
RES=[]
gs={g:np.flatnonzero(G==g) for g in sorted(set(G))};gs['ALL']=np.arange(m)
def score(tag,W,grp=None,both=True):
    W=np.asarray(W,float);W[0]=0
    o,c=pnl(W,R,SP,V,op,gap,fin,day,nd,0)
    for g,ix in (gs.items() if grp is None else [(grp,gs.get(grp,np.arange(m)))]):
        if not len(ix) or not c[ix].sum(): continue
        a=o[ix,:,0].sum(0);k=o[ix,:,1].sum(0);q=c[ix].sum(0)
        for sg in((1,-1) if both else(1,)):
            x=sg*a-k;RES.append(dict(tag=tag,g=g,sg=sg,n1=q[:cd].sum(),n2=q[cd:].sum(),t1=st(x[:cd]),t2=st(x[cd:]),g1=st(sg*a[:cd]),g2=st(sg*a[cd:]),a1=x[:cd].sum()/max(1,q[:cd].sum()),a2=x[cd:].sum()/max(1,q[cd:].sum()),x=x.astype(np.float32)))
def lag(X,k=1): Y=np.full(X.shape,np.nan);Y[k:]=X[:-k];return Y
def dem(X):
    Y=np.full(X.shape,np.nan)
    for g,ix in gs.items():
        if g!='ALL' and len(ix)>2: Y[:,ix]=X[:,ix]-np.nanmean(X[:,ix],axis=1,keepdims=True)
    return Y
import warnings;warnings.filterwarnings('ignore')
# hours back in trading time: use calendar-hour grid index (T has only traded hours)
def ret(L): X=np.full((n,m),np.nan);X[L:]=(LC[L:]-LC[:-L]);return X
def z(L): return ret(L)/(V*np.sqrt(L/24))
if __name__=='__main__':
    print('loaded',n,m,flush=True);E1=np.ones(m)
    hold=lambda cond_t,W: np.where(cond_t[:,None],W,np.nan)
    # A. fixed daily windows, New York clock: own group long (FX majors turned into dollar long)
    usd=np.array([-1. if s in('EURUSD','GBPUSD','AUDUSD','NZDUSD') else 1. for s in names])
    for a in range(0,24,2):
        for h in(2,4,8,12):
            b=(a+h)%24;W=np.full((n,m),np.nan);W[ny==a]=usd;W[ny==b]=0;score(f'window NY {a:02d}+{h}h',W)
    print('A',len(RES),flush=True)
    # B. each market's own hour-of-day habit, learned from its trailing year(s)
    X=np.where(op,R/np.where(V>0,lag(V),np.nan),np.nan);X=np.nan_to_num(np.clip(X,-3,3))
    for LB in(250,500):
        for th in(2.,3.):
            W=np.zeros((n,m))
            for h in range(24):
                i=np.flatnonzero(ny==h);x=X[i];cs=np.cumsum(x,0);c2=np.cumsum(x**2,0);mu=np.full(x.shape,np.nan);s=mu.copy();mu[LB+1:]=(cs[LB:-1]-cs[:-LB-1])/LB;s[LB+1:]=np.sqrt(np.maximum((c2[LB:-1]-c2[:-LB-1])/LB-mu[LB+1:]**2,1e-9)/LB);tt=mu/s;W[i]=np.where(abs(tt)>th,np.sign(tt),0)
            score(f'hour habit {LB}d t>{th:.0f}',W)
    print('B',len(RES),flush=True)
    # C. lagging behind its group: catch up (+) or keep going (-)
    for L in(4,8,24,72,120):
        d=dem(z(L))
        for th in(1.,2.):
            for H in(4,24,72):
                step=(np.arange(n)%H==0) if H!=24 else (ny==3);s=lag(np.where(abs(d)>th,-np.sign(d),0));score(f'group laggard {L}h>{th:.0f} hold {H}h',hold(step,s))
    print('C',len(RES),flush=True)
    # D. day-to-day ranking inside each group, all members, rebalanced at three hours
    for L in(24,72,120,240,480,1440):
        d=dem(z(L));s=lag(np.clip(-d,-2,2))
        for a in(3,10,20): score(f'rank reversal {L//24}d at NY {a}',hold(ny==a,s))
    print('D',len(RES),flush=True)
    # E. big move, snap back (+) or carry on (-), one market at a time
    for L in(1,4,24,72,120):
        q=z(L)
        for th in(1.5,2.5,3.5):
            for H in(4,24,72):
                s=lag(np.where(abs(q)>th,-np.sign(q),0));W=np.full((n,m),np.nan);nz=np.nan_to_num(s)!=0
                last=np.where(nz,np.arange(n)[:,None],-10**9);last=np.maximum.accumulate(last,0);age=np.arange(n)[:,None]-last
                W=np.where(nz,s,np.where(age==H,0.,np.nan));score(f'big move {L}h>{th} hold {H}h',W)
    print('E',len(RES),flush=True)
    # F. passing it on: US index move leads others
    us=[names.index(x) for x in('SPX500','NAS100','US30')]
    def lead(src,nm):
        for L in(4,8,24):
            q=np.nanmean(z(L)[:,src],axis=1)
            for a in(16,18,20,22,0,2,3):
                for h in(2,6,12):
                    for th in(0,1.):
                        W=np.full((n,m),np.nan);s=np.r_[0,q[:-1]];sig=np.where(abs(s)>th,np.sign(s),0.);W[ny==a]=sig[ny==a][:,None]*(usd if nm!='US index' else 1);W[ny==(a+h)%24]=0;W[:,src]=0;score(f'{nm} leads {L}h NY {a:02d}+{h}h>{th:.0f}',W)
    lead(us,'US index');print('F',len(RES),flush=True)
    # G. early move predicts late move (own market)
    for a0 in(2,3,8,9,18):
        for a1 in(4,9,10,12,14):
            for a2 in(12,14,15):
                if not a0%24<a1<=a2: continue
                for h in(1,2,4):
                    r0=np.full((n,m),np.nan);r0[ny==a0]=LC[ny==a0];r0=ff(r0);s=lag(np.sign(LC-r0));W=np.full((n,m),np.nan);W[ny==a2]=np.where(True,s,0)[ny==a2] if a1==a2 else ff(np.where((ny==a1)[:,None],s,np.nan))[ny==a2];W[ny==(a2+h)%24]=0;score(f'early move NY {a0}-{a1} then {a2}+{h}h',W)
    print('G',len(RES),flush=True)
    # H. trend, many speeds together, daily
    for Ls in((24,),(120,),(240,),(480,),(1440,),(2880,),(5760,),(480,1440,5760),(120,480,1440)):
        s=lag(sum(np.clip(z(L),-2,2)/2 for L in Ls)/len(Ls))
        for a in(3,10): score(f'trend {"/".join(str(L//24) for L in Ls)}d at NY {a}',hold(ny==a,s))
    # I. weekend gap
    first=np.r_[False,np.diff(T)>86400];g0=np.zeros((n,m));
    prev=lag(LC);g0=np.where(first[:,None],(np.log(OF)-prev)/lag(V),np.nan)
    for th in(.25,.5,1.):
        for H in(4,12,24,72):
            W=np.full((n,m),np.nan);i=np.flatnonzero(first)+1;i=i[i+H<n];q=g0[i-1];W[i]=np.where(abs(q)>th,-np.sign(q),0);W[i+H]=0;score(f'weekend gap >{th} hold {H}h',W)
    pickle.dump((RES,names,T[0],cd),open('sweep.pkl','wb'));print('total',len(RES),flush=True)
