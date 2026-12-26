import better as Q,stk as S,numpy as np
pc=S.sh(S.C);A=S.ma(np.nan_to_num(np.maximum(S.H-S.L,np.maximum(abs(S.H-pc),abs(S.L-pc)))),14);C,O,L,n,yr=S.C,S.O,S.L,S.n,S.yr;E=Q.base&(Q.dv<=100)
def book(slots,k,cost=.001):
    pos={};day=np.zeros(n);T=[]
    for i in range(260,n-1):
        for j in list(pos):
            a=pos[j]
            if Q.X[i-1,j] or a[1]>=10 or np.isnan(C[i-1,j]):
                if not np.isnan(O[i,j]): day[i]+=(O[i,j]/a[2]-1-cost)/slots;T.append((i,O[i,j]/a[0]-1-cost));del pos[j]
        c=[j for j in np.flatnonzero(E[i-1]) if j not in pos and not np.isnan(O[i,j])]
        for j in sorted(c,key=lambda j:Q.r2[i-1,j])[:slots-len(pos)]: pos[j]=[O[i,j],0,O[i,j],O[i,j]-k*A[i-1,j]]
        for j in list(pos):
            a=pos[j];a[1]+=1
            if L[i,j]<=a[3]: x=min(O[i,j],a[3]);day[i]+=(x/a[2]-1-cost)/slots;T.append((i,x/a[0]-1-cost));del pos[j]
            elif not np.isnan(C[i,j]): day[i]+=(C[i,j]/a[2]-1)/slots;a[2]=C[i,j]
        day[i]-=len(pos)/slots*S.FIN
    return day,np.array(T)
for sl in(10,20,30):
    for k in(3,6,99): x,T=book(sl,k);Q.rep(f'{sl} slots, stop {k} ATR',x,T)
