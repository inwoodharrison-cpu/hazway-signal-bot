import better as Q,stk as S,numpy as np,pandas as pd,os,json,time,urllib.request as u
from concurrent.futures import ThreadPoolExecutor as TP
yr=S.yr;mr=np.r_[0,Q.sc[1:]/Q.sc[:-1]-1]
def alpha(x,m,k):
    w=lambda z:np.add.reduceat(z[k],np.arange(0,k.sum(),5));y,z=w(x),w(m);X=np.column_stack([np.ones(len(z)),z]);b,*_=np.linalg.lstsq(X,y,rcond=None);r=y-X@b;se=np.sqrt(r.var(ddof=2)*np.linalg.inv(X.T@X)[0,0]);return b[0]*50.4,b[1],b[0]/se
if __name__=='__main__':
    print('settings grid (20 slots, .10% cost): yearly 2000-15 -> 2016-26 [t]')
    ok=0
    for top in(50,100,150):
        for r in(5,10,15):
            s=''
            for q in(.7,.8,.9):
                x,T,_=Q.port(np.where(S.M,(Q.rk>q)&(Q.r2<r)&Q.mk&(Q.dv<=top),False),20,.001);a,b=[x[(yr>=p)&(yr<=e)] for p,e in((2000,2015),(2016,2026))];s+=f"  win>{q}: {a.sum()/16:+.1%}->{b.sum()/11:+.1%} [{S.tst(a):.1f} {S.tst(b):.1f}]"
            print(f' top {top} RSI<{r}',s)
    x,T,us=Q.port(Q.base&(Q.dv<=100),20,.001);np.save('lead.npy',x)
    for a,b in((2000,2015),(2016,2026)):
        k=(yr>=a)&(yr<=b);al=alpha(x,mr,k);print(a,b,f'above what its market exposure explains {al[0]:+.1%}/yr beta {al[1]:.2f} t {al[2]:+.1f} | exposure {us[k].mean():.0%}')
    print('no 200d market filter:',end='');Q.rep('',Q.port(np.where(S.M,(Q.rk>.8)&(Q.r2<10)&(Q.dv<=100),False),20,.001)[0])
    # control: same shares, same days in the market, but NOT after a dip
    rng=np.random.default_rng(0);res=[]
    pool=np.where(S.M,(Q.rk>.8)&(Q.r2>=10)&Q.mk&(Q.dv<=100),False);want=(Q.base&(Q.dv<=100)).sum(1)
    for s in range(40):
        E=np.zeros_like(pool)
        for i in np.flatnonzero(want): c=np.flatnonzero(pool[i]);E[i,rng.permutation(c)[:want[i]]]=1
        # hold 4 days (the usual time)
        X=Q.X.copy();Q.X[:]=False;old=Q.port
        pos={};day=np.zeros(S.n)
        for i in range(260,S.n-1):
            for j in list(pos):
                a=pos[j]
                if a[1]>=4 or np.isnan(S.C[i-1,j]):
                    if not np.isnan(S.O[i,j]): day[i]+=(S.O[i,j]/a[0]-1-.001)/20
                    del pos[j]
            for j in np.flatnonzero(E[i-1]):
                if len(pos)<20 and j not in pos and not np.isnan(S.O[i,j]): pos[j]=[S.O[i,j],0]
            for j,a in pos.items():
                a[1]+=1
                if not np.isnan(S.C[i,j]): day[i]+=(S.C[i,j]/a[0]-1)/20;a[0]=S.C[i,j]
            day[i]-=len(pos)/20*S.FIN
        Q.X[:]=X;res.append([day[(yr>=2000)&(yr<=2015)].sum()/16,day[yr>=2016].sum()/11])
    res=np.array(res);print('same shares, same days, no dip:',[f'{v:+.1%}' for v in res.mean(0)],'best of 40',[f'{v:+.1%}' for v in res.max(0)])
    print({y:f'{x[yr==y].sum():+.1%}' for y in range(2000,2027)});g=T[:,1];b=yr[T[:,0].astype(int)]>=2016;print('trades/week later',b.sum()/11/52,'avg',g[b].mean(),'win',(g[b]>0).mean(),'worst',g.min())
