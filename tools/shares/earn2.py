import earn as X,better as Q,stk as S,numpy as np
d,T=X.book(X.E0&~(X.cov&(X.since<=2)));r=np.array([t[2] for t in T]);y=S.yr[np.array([t[0] for t in T])]
for a,b in((2000,2015),(2016,2026)): k=(y>=a)&(y<=b);print(a,b,k.sum(),r[k].mean().round(5),(r[k]>0).mean().round(3),'per week',(k.sum()/(b-a+1)/52).round(1))
for w in(0,1,2,3,4,6): Q.rep(f'skip within {w+1} sessions',X.book(X.E0&~(X.cov&(X.since<=w)))[0])
