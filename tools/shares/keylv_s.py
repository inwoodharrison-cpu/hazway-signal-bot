import stk as S,numpy as np,pandas as pd
from numba import njit
n,m=S.n,S.m;C,O,H,L=S.C,S.O,S.H,S.L;d=np.nan_to_num(np.diff(C,axis=0,prepend=C[:1]));e=lambda x:pd.DataFrame(x).ewm(alpha=.5,adjust=False).mean().values
u,v=e(np.maximum(d,0)),e(np.maximum(-d,0));r2=100*u/(u+v+1e-12);sc=S.spy[:,6];mk=(sc>pd.Series(sc).rolling(200).mean().values)[:,None]
mom=S.sh(C,21)/S.sh(C,252)-1;rk=pd.DataFrame(np.where(S.M,mom,np.nan)).rank(axis=1,pct=True).values
E=np.where(S.M,(rk>.8)&(r2<10)&mk,False);X=C>S.ma(C,5);pc=S.sh(C);A=S.ma(np.nan_to_num(np.maximum(H-L,np.maximum(abs(H-pc),abs(L-pc)))),14)
lo=lambda k:S.rmin(L,k);hi=lambda k:S.rmax(H,k);big=np.full((n,m),1e12);zero=np.zeros((n,m));s50=S.ma(C,50)
ST={'none':zero,'5-day low':lo(5)-.25*A,'10-day low':lo(10)-.25*A,'20-day low':lo(20)-.25*A,'60-day low':lo(60)-.25*A,'50-day average':s50-.25*A}
TG={'bounce only':big,'5-day high':hi(5),'10-day high':hi(10),'20-day high':hi(20),'1-year high':hi(252)}
@njit
def run(E,X,A,O,H,L,C,SL,TP,mx,use):
    n,m=E.shape;day=np.zeros(n);cnt=np.zeros(n);op=np.zeros(n);T=[]
    for j in range(m):
        i=15
        while i<n-2:
            if not E[i,j] or np.isnan(O[i+1,j]) or not A[i,j]>0: i+=1;continue
            p0=O[i+1,j];s=SL[i,j];t=TP[i,j]
            if np.isnan(s) or np.isnan(t): i+=1;continue
            if s>0: s=min(s,p0-.5*A[i,j])
            if t<p0+.25*A[i,j]: i+=1;continue
            prev=p0;k=i+1;cnt[k]+=1;out=np.nan;last=i+1
            while k<n:
                if np.isnan(C[k,j]): k+=1;continue
                op[k]+=1;last=k
                if k>i+1 and O[k,j]<=s: out=O[k,j]
                elif k>i+1 and O[k,j]>=t: out=O[k,j]
                elif L[k,j]<=s: out=s
                elif H[k,j]>=t: out=t
                if not np.isnan(out): day[k]+=out/prev-1;break
                day[k]+=C[k,j]/prev-1;prev=C[k,j]
                if (use and X[k,j]) or k-i>=mx:
                    q=k+1
                    while q<n and np.isnan(O[q,j]): q+=1
                    out=O[q,j] if q<n else prev
                    if q<n: day[q]+=out/prev-1;last=q
                    break
                k+=1
            if np.isnan(out): out=prev
            T.append((i+1,out/p0-1));i=max(last,i+1)
    return day,cnt,op,T
R=[]
for mode,mx,use in(('bounce exit too',10,True),('level only, 20 days max',20,False)):
    for a,sl in ST.items():
        for b,tp in TG.items():
            dy,c,o,T=run(E,X,A,O,H,L,C,sl,tp,mx,use);x=(dy-c*.0015-o*S.FIN)/np.maximum(o,20);T=np.array(T);yy=S.yr[T[:,0].astype(int)];r=[mode,a,b]
            for p,q in((2000,2015),(2016,2026)):
                k=(S.yr>=p)&(S.yr<=q);z=x[k];w=np.r_[0,np.cumsum(z)];t=T[(yy>=p)&(yy<=q),1]-.0015;r+=[S.tst(z),z.sum()/(q-p+1),(np.maximum.accumulate(w)-w).max(),(t>0).mean(),len(t)]
            R.append(r)
print(len(R),'max later t',round(max(r[8] for r in R),2))
for r in sorted(R,key=lambda r:-r[3]): print(f"{r[0]:24} stop {r[1]:15} target {r[2]:12} t {r[3]:+.1f} {r[4]:+.1%} drop {r[5]:.0%} | later t {r[8]:+.1f} {r[9]:+.1%} drop {r[10]:.0%} win {r[11]:.0%} n {r[12]}")
