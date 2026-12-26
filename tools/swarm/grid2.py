import json,numpy as np,datetime as dt
from numba import njit
g=np.array([r[:5] for r in json.load(open('gold/gold.json'))],float);g=g[g[:,2]>=g[:,3]];g=g[g[:,3]>0];g=g[np.argsort(g[:,0])]
print(len(g),dt.datetime.utcfromtimestamp(g[0,0]).date(),dt.datetime.utcfromtimestamp(g[-1,0]).date(),g[:,3].min(),g[:,2].max())
@njit
def run(g,i0,step,tp,mult,lev,maxn,sp,two):
    """$1,000 account. Buy (and sell, if two) baskets: first trade = lev x account, add mult-times bigger each step against, close all at average + tp. Wiped out when equity on the worst price of a candle hits zero."""
    bal=1000.;n=np.zeros(2);q=np.zeros(2);cost=np.zeros(2);last=np.zeros(2);sz=np.zeros(2);days=[];d0=int(g[i0,0]//86400);b0=bal;peak=bal;worst=0.
    for i in range(i0,len(g)):
        t,o,h,l,c=g[i];d=int(t//86400)
        if d!=d0:
            days.append(bal-b0);b0=bal;d0=d
        eq=bal
        for s in range(2 if two else 1):
            D=1-2*s
            if n[s]==0: sz[s]=lev*bal/o;q[s]=sz[s];cost[s]=q[s]*o*(1+D*sp);last[s]=o;n[s]=1
            adv=l if s==0 else h;fav=h if s==0 else l
            while n[s]<maxn and D*(last[s]*(1-D*step)-adv)>=0:
                p=last[s]*(1-D*step);sz[s]*=mult;q[s]+=sz[s];cost[s]+=sz[s]*p*(1+D*sp);last[s]=p;n[s]+=1
            eq+=D*(q[s]*adv-cost[s])
        # both sides can't be at their worst together, so test each extreme
        if two:
            e1=bal+(q[0]*l-cost[0])-(q[1]*l-cost[1]);e2=bal+(q[0]*h-cost[0])-(q[1]*h-cost[1]);eq=min(e1,e2)
        if eq<=0: days.append(-b0);return days,i,b0
        for s in range(2 if two else 1):
            D=1-2*s;fav=h if s==0 else l;a=cost[s]/q[s];x=a*(1+D*tp)
            if D*(c-x)>=0: bal+=D*(q[s]*x-cost[s]);n[s]=0;q[s]=0;cost[s]=0
    return days,-1,bal
S=np.searchsorted(g[:,0],[dt.datetime(y,m,1,tzinfo=dt.timezone.utc).timestamp() for y in range(2018,2023) for m in range(1,13)])
for nm,a in {'1.0x, same-size adds, 1% steps':(.01,.005,1.,1.,20,.0001,True),'0.5x, 1.3x adds, .5% steps':(.005,.0025,1.3,.5,12,.0001,True),'0.2x, 1.5x adds, .5% steps':(.005,.0025,1.5,.2,10,.0001,True),'0.1x, 1.5x adds, .5% steps':(.005,.0025,1.5,.1,10,.0001,True)}.items():
    L=[];W=[];M=[];life=[]
    for i in S:
        d,e,b=run(g,i,*a);d=np.array(d[:-1] if e>=0 else d);k=d[d!=0];W.append((k>0).mean() if len(k) else np.nan);life.append((g[e,0]-g[i,0])/86400 if e>=0 else 9e9);M.append(b)
    life=np.array(life);print(f"{nm}: winning days {np.nanmean(W):.1%} | wiped out {np.mean(life<9e8):.0%} of {len(S)} starts, within 3 months {np.mean(life<91):.0%}, 1 year {np.mean(life<365):.0%} | median life {np.median(life[life<9e8]):.0f} days | median balance day before end ${np.median(M):,.0f}")
