import numpy as np,pandas as pd,sys
import stk as S
n,m=S.n,S.m;C,O,H,L=S.C,S.O,S.H,S.L;yr=S.yr
d=np.nan_to_num(np.diff(C,axis=0,prepend=C[:1]));e=lambda x:pd.DataFrame(x).ewm(alpha=.5,adjust=False).mean().values
u,v=e(np.maximum(d,0)),e(np.maximum(-d,0));r2=100*u/(u+v+1e-12);sc=S.spy[:,6];mk=(sc>pd.Series(sc).rolling(200).mean().values)[:,None]
mom=S.sh(C,21)/S.sh(C,252)-1;pct=lambda X:pd.DataFrame(np.where(S.M,X,np.nan)).rank(axis=1,pct=True).values;rk=pct(mom)
dv=pd.DataFrame(np.where(S.M,S.ma(S.Q,50),np.nan)).rank(axis=1,ascending=False).values
X=C>S.ma(C,5)
def port(E,slots,cost,key=None):
    """a real book: at most `slots` open, deepest dip first, equal size, whole account = 1x"""
    pos={};day=np.zeros(n);T=[];used=np.zeros(n);key=r2 if key is None else key
    for i in range(260,n-1):
        if len(pos):
            for j in list(pos):
                a=pos[j]
                if X[i-1,j] or a[1]>=10 or np.isnan(C[i-1,j]):
                    if not np.isnan(O[i,j]): day[i]+=(O[i,j]/a[2]-1-cost)/slots;T.append((i,O[i,j]/a[0]-1-cost));del pos[j]
        free=slots-len(pos)
        if free>0:
            c=[j for j in np.flatnonzero(E[i-1]) if j not in pos and not np.isnan(O[i,j])]
            for j in sorted(c,key=lambda j:key[i-1,j])[:free]: pos[j]=[O[i,j],0,O[i,j]]
        for j,a in pos.items():
            a[1]+=1
            if not np.isnan(C[i,j]): day[i]+=(C[i,j]/a[2]-1)/slots;a[2]=C[i,j]
        used[i]=len(pos)/slots;day[i]-=used[i]*S.FIN
    return day,np.array(T),used
def rep(nm,x,T=None,show=True):
    s=f"{nm:52}"
    for a,b in((2000,2015),(2016,2026)):
        k=(yr>=a)&(yr<=b);z=x[k];q=np.r_[0,np.cumsum(z)];s+=f"| {z.sum()/(b-a+1):+6.1%} drop {(np.maximum.accumulate(q)-q).max():4.0%} sharpe {z.mean()/z.std()*252**.5:+.2f} t {S.tst(z):+.1f} "
        if T is not None: w=yr[T[:,0].astype(int)];w=(w>=a)&(w<=b);s+=f"n {w.sum()} win {(T[w,1]>0).mean():.0%} "
    print(s,flush=True)
base=np.where(S.M,(rk>.8)&(r2<10)&mk,False);B={}
if __name__=='__main__':
    for top in(500,200,100):
        E=base&(dv<=top)
        for sl in(10,20):
            for c in(.0015,.0008): x,T,us=port(E,sl,c);B[(top,sl,c)]=x;rep(f'top {top} by turnover, {sl} slots, cost {c:.2%}, used {us[yr>=2016].mean():.0%}',x,T)
    # momentum measured inside the liquid group
    for top in(200,100):
        g=np.where(dv<=top,mom,np.nan);r=pd.DataFrame(g).rank(axis=1,pct=True).values
        for q in(.5,.7): x,T,us=port(np.where(S.M,(r>q)&(r2<10)&mk,False),10,.0008);B[(top,'in',q)]=x;rep(f'top {top}, best {1-q:.0%} of them, 10 slots, .08%',x,T)
    sp=np.r_[0,sc[1:]/sc[:-1]-1];hold=sp*np.r_[0,mk[:-1,0]];nof=hold;cfd=hold-np.r_[0,mk[:-1,0]]*S.FIN
    rep('S&P above 200d, own it outright',nof);rep('S&P above 200d, as a CFD',cfd)
    b=B[(500,20,.0015)]
    print('corr dips vs S&P trend',np.corrcoef(b[yr>=2000],nof[yr>=2000])[0,1].round(2))
