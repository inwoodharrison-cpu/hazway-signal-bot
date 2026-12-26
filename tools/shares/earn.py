import json,os,numpy as np,datetime as dt
import better as Q,stk as S
from zoneinfo import ZoneInfo
n,m,yr=S.n,S.m,S.yr;C,O,L=S.C,S.O,S.L;days=(S.T//86400).astype(int);NY=ZoneInfo('America/New_York')
pc=S.sh(C);A=S.ma(np.nan_to_num(np.maximum(S.H-L,np.maximum(abs(S.H-pc),abs(L-pc)))),14)
since=np.full((n,m),999.);until=np.full((n,m),999.);cov=np.zeros((n,m),bool)
for j,s in enumerate(S.tk):
    f=f'sec/{s}.json'
    if not os.path.exists(f): continue
    r=[]
    for x in json.load(open(f)):
        t=dt.datetime.fromisoformat(x.replace('Z','+00:00')).astimezone(NY);d=t.date().toordinal()-719163+(t.hour>=16)       # first session that can react
        i=np.searchsorted(days,d);r.append(i)
    r=np.unique([i for i in r if i<n])
    if len(r)<4: continue
    cov[r[0]:r[-1]+66,j]=1;idx=np.arange(n);k=np.searchsorted(r,idx,side='right');since[k>0,j]=(idx-r[np.maximum(k-1,0)])[k>0];q=k<len(r);until[q,j]=(r[np.minimum(k,len(r)-1)]-idx)[q]
E0=Q.base&(Q.dv<=100)
def book(E,slots=20,k=6,cost=.0015):
    pos={};day=np.zeros(n);T=[]
    for i in range(260,n-1):
        for j in list(pos):
            a=pos[j]
            if Q.X[i-1,j] or a[1]>=10 or np.isnan(C[i-1,j]):
                if not np.isnan(O[i,j]): day[i]+=(O[i,j]/a[2]-1-cost)/slots;T.append((a[4],j,O[i,j]/a[0]-1-cost));del pos[j]
        c=[j for j in np.flatnonzero(E[i-1]) if j not in pos and not np.isnan(O[i,j])]
        for j in sorted(c,key=lambda j:Q.r2[i-1,j])[:slots-len(pos)]: pos[j]=[O[i,j],0,O[i,j],O[i,j]-k*A[i-1,j],i-1]
        for j in list(pos):
            a=pos[j];a[1]+=1
            if L[i,j]<=a[3]: x=min(O[i,j],a[3]);day[i]+=(x/a[2]-1-cost)/slots;T.append((a[4],j,x/a[0]-1-cost));del pos[j]
            elif not np.isnan(C[i,j]): day[i]+=(C[i,j]/a[2]-1)/slots;a[2]=C[i,j]
        day[i]-=len(pos)/slots*S.FIN
    return day,T
if __name__=='__main__':
    day,T=book(E0);Q.rep('as live now',day);T=[t for t in T if cov[t[0],t[1]] and yr[t[0]]>=2005];sig=np.array([t[0] for t in T]);jj=np.array([t[1] for t in T]);r=np.array([t[2] for t in T]);np.save('trades.npy',np.column_stack([sig,jj,r]))
    b=since[sig,jj];u=until[sig,jj]
    for nm,k in(('all with filing data',b>=0),('dip on or within 3 days after results',b<=2),('results due within 5 sessions',u<=5),('neither',(b>2)&(u>5))):
        print(f'{nm:40}',end='')
        for p,q in((2005,2015),(2016,2026)):
            z=r[k&(yr[sig]>=p)&(yr[sig]<=q)];print(f'| {p}: n {len(z)} avg {z.mean():+.2%} win {(z>0).mean():.0%} t {z.mean()/z.std()*len(z)**.5:+.1f} ',end='')
        print()
    Q.rep('skip dips just after results',book(E0&~(cov&(since<=2)))[0]);Q.rep('skip when results due in 5 days',book(E0&~(cov&(until<=5)))[0]);Q.rep('skip both',book(E0&~(cov&((until<=5)|(since<=2))))[0])
