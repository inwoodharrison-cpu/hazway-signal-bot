import better as Q,stk as S,numpy as np,pandas as pd
def book(j0,i0,cost=.0015,slots=20):
    C,O,L,n=S.C,S.O,S.L,S.n;pc=S.sh(C);A=S.ma(np.nan_to_num(np.maximum(S.H-L,np.maximum(abs(S.H-pc),abs(L-pc)))),14)
    M=np.zeros((n,S.m),bool);M[:,j0]=~np.isnan(C[:,j0]);old=C/S.sh(C,252);ok=M&~np.isnan(Q.mom);rk=pd.DataFrame(np.where(ok,Q.mom,np.nan)).rank(axis=1,pct=True).values;dv=pd.DataFrame(np.where(ok,S.ma(S.Q,50),np.nan)).rank(axis=1,ascending=False).values
    E=ok&(rk>.8)&(Q.r2<10)&Q.mk&(dv<=100);d=(S.T//86400).astype(int);pos={};T=[]
    for i in range(i0+1,n-1):
        for j in list(pos):
            a=pos[j]
            if Q.X[i-1,j] or a[1]>=10: T.append((j,a[2],O[i,j]/a[0]-1-cost-.065*(d[i]-d[a[2]])/365));del pos[j]
        for j in sorted([j for j in np.flatnonzero(E[i-1]) if j not in pos and not np.isnan(O[i,j])],key=lambda j:Q.r2[i-1,j])[:slots-len(pos)]: pos[j]=[O[i,j],0,i,C[i-1,j]-0,A[i-1,j]]
        for j in list(pos):
            a=pos[j];a[1]+=1;s=a[0]-6*a[4]
            if L[i,j]<=s: T.append((j,a[2],min(O[i,j],s)/a[0]-1-cost-.065*(d[i]-d[a[2]])/365));del pos[j]
    return T
