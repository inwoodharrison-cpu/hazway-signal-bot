import stk as S,numpy as np,pandas as pd
n,m=S.n,S.m;C=S.C;d=np.nan_to_num(np.diff(C,axis=0,prepend=C[:1]))
e=lambda x:pd.DataFrame(x).ewm(alpha=.5,adjust=False).mean().values
u,v=e(np.maximum(d,0)),e(np.maximum(-d,0));r2=100*u/(u+v+1e-12);sc=S.spy[:,6];mk=(sc>pd.Series(sc).rolling(200).mean().values)[:,None]
mom=S.sh(C,21)/S.sh(C,252)-1;rk=pd.DataFrame(np.where(S.M,mom,np.nan)).rank(axis=1,pct=True).values
W,N=S.hold(np.where(S.M,(rk>.8)&(r2<10)&mk,0).astype(float),C>S.ma(C,5),10,S.O);k=W.sum(1)
def rep(nm,x):
    for a,b in((2000,2015),(2016,2026)):
        z=x[(S.yr>=a)&(S.yr<=b)];q=np.cumsum(z);y=b-a+1;print(f"  {nm:34} {a}-{b}: {z.sum()/y:+.1%}/yr worst drop {(np.maximum.accumulate(np.r_[0,q])[1:]-q).max():.0%} sharpe {z.mean()/z.std()*252**.5:.2f} t {S.tst(z):+.1f}",end='')
    print()
for c in(0,.0005,.0015,.003):
    for f in(.065,) if c else(0,.065): rep(f'round trip {c:.2%} finance {f:.1%}',((W*S.OO).sum(1)-W.sum(1)*f/252-N.sum(1)*c)/np.maximum(k,20))
sp=np.r_[0,sc[1:]/sc[:-1]-1];rep('own S&P 500, no borrowing',sp);rep('own S&P only when above 200d avg',sp*np.r_[0,mk[:-1,0]])
x=((W*S.OO).sum(1)-W.sum(1)*.065/252-N.sum(1)*.0015)/np.maximum(k,20);print({y:f'{x[S.yr==y].sum():+.1%}' for y in range(2000,2027)});B=S.yr>=2016
print('trades a week since 2016',N[B].sum()/11/52,'median open at once',np.median(k[B&(k>0)]),'days with any',(k[B]>0).mean(),'win rate n/a; max open',k.max());print('avg hold days',W[B].sum()/N[B].sum())
