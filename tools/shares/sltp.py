import stk as S,numpy as np,pandas as pd
from numba import njit
n,m=S.n,S.m;C,O,H,L=S.C,S.O,S.H,S.L;d=np.nan_to_num(np.diff(C,axis=0,prepend=C[:1]));e=lambda x:pd.DataFrame(x).ewm(alpha=.5,adjust=False).mean().values
u,v=e(np.maximum(d,0)),e(np.maximum(-d,0));r2=100*u/(u+v+1e-12);sc=S.spy[:,6];mk=(sc>pd.Series(sc).rolling(200).mean().values)[:,None]
mom=S.sh(C,21)/S.sh(C,252)-1;rk=pd.DataFrame(np.where(S.M,mom,np.nan)).rank(axis=1,pct=True).values
E=np.where(S.M,(rk>.8)&(r2<10)&mk,False);X=C>S.ma(C,5);pc=S.sh(C);tr=np.maximum(H-L,np.maximum(abs(H-pc),abs(L-pc)));A=S.ma(np.nan_to_num(tr),14)
@njit
def run(E,X,A,O,H,L,C,sl,tp,mx,use):
    n,m=E.shape;day=np.zeros(n);cnt=np.zeros(n);op=np.zeros(n);T=[]
    for j in range(m):
        i=15
        while i<n-2:
            if not E[i,j] or np.isnan(O[i+1,j]) or not A[i,j]>0: i+=1;continue
            p0=O[i+1,j];s=p0-sl*A[i,j];t=p0+tp*A[i,j];prev=p0;k=i+1;cnt[k]+=1;out=np.nan;last=i+1
            while k<n:
                if np.isnan(C[k,j]): k+=1;continue
                op[k]+=1;last=k
                if k>i+1 and O[k,j]<=s: out=O[k,j]
                elif k>i+1 and O[k,j]>=t: out=O[k,j]
                elif L[k,j]<=s: out=s                 # stop first when a day touches both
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
            T.append((i+1,out/p0-1,last-i));i=max(last,i+1)
    return day,cnt,op,T
R=[]
for mode,mx,use in(('sell on bounce, 10 days max',10,True),('stop/target only, 10 days max',10,False),('stop/target only, 20 days max',20,False)):
    for sl in(1,1.5,2,3,4,6,99):
        for tp in(.5,1,1.5,2,3,5,99):
            if not use and sl==99 and tp==99: continue
            dy,c,o,T=run(E,X,A,O,H,L,C,float(sl),float(tp),mx,use);x=(dy-c*.0015-o*S.FIN)/np.maximum(o,20);T=np.array(T);yy=S.yr[T[:,0].astype(int)];r=[mode,sl,tp]
            for a,b in((2000,2015),(2016,2026)):
                k=(S.yr>=a)&(S.yr<=b);z=x[k];q=np.r_[0,np.cumsum(z)];t=T[(yy>=a)&(yy<=b),1]-.0015;r+=[S.tst(z),z.sum()/(b-a+1),(np.maximum.accumulate(q)-q).max(),(t>0).mean(),len(t),t.min()]
            R.append(r)
f=lambda v:'none' if v==99 else str(v)
def pr(r): print(f"{r[0]:31} SL {f(r[1]):>4} TP {f(r[2]):>4} | t {r[3]:+.1f} {r[4]:+.1%} drop {r[5]:.0%} win {r[6]:.0%} | later t {r[9]:+.1f} {r[10]:+.1%} drop {r[11]:.0%} win {r[12]:.0%} n {r[13]} worst {r[14]:.0%}")
print('baseline');[pr(r) for r in R if r[1]==99 and r[2]==99]
print('best by first period');[pr(r) for r in sorted(R,key=lambda r:-r[3])[:10]]
print('worst');[pr(r) for r in sorted(R,key=lambda r:r[3])[:4]]
a=np.array([[r[3],r[9],r[10]] for r in R]);print(len(R),'corr',np.corrcoef(a[:,0],a[:,1])[0,1].round(2),'later positive',(a[:,2]>0).mean().round(2),'max later t',a[:,1].max().round(2))
print('no-target, bounce exit, by stop');[pr(r) for r in R if r[0][:4]=='sell' and r[2]==99]
print('no-stop, bounce exit, by target');[pr(r) for r in R if r[0][:4]=='sell' and r[1]==99]
