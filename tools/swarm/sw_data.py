import pickle,glob,os,sys,numpy as np,datetime as dt
from zoneinfo import ZoneInfo
sys.path.insert(0,'/home/claude/hazway-signal-bot')
from scanner import lab as L
S='/tmp/claude-0/s/067065181703/scratchpad/'
names,groups,D=[],[],{}
for f in sorted(glob.glob(S+'h1/*.pkl')):
    s=os.path.basename(f)[:-4];g,b,a=pickle.load(open(f,'rb'));A={r[0]:r for r in a};rows=[]
    for x in b:
        y=A.get(x[0])
        if not y or x[2]==x[3]==y[2]==y[3] or not 0<x[4]<=y[4]*1.0001: continue
        rows.append((x[0],(x[1]+y[1])/2,(x[4]+y[4])/2,max(0,y[1]-x[1]),(x[2]+y[2])/2,(x[3]+y[3])/2))
    if len(rows)<5000: continue
    names.append(s);groups.append(g);D[s]=np.array(rows)
T=np.unique(np.concatenate([d[:,0] for d in D.values()]));T=T[T>=1420070400];n=len(T);m=len(names);print(n,m)
O,C,SP,HI,LO=(np.full((n,m),np.nan) for _ in range(5))
for j,s in enumerate(names):
    d=D[s];d=d[d[:,0]>=T[0]]
    # one-bar spikes that reverse are broken prints
    r=np.diff(np.log(d[:,2]),prepend=np.log(d[0,2]));q=np.r_[r[1:],0];sd=np.median(np.abs(r))*1.48+1e-9
    bad=(np.abs(r)>25*sd)&(np.abs(r+q)<.3*np.abs(r));k=~(bad|np.r_[False,bad[:-1]]);d=d[k]
    i=np.searchsorted(T,d[:,0]);O[i,j]=d[:,1];C[i,j]=d[:,2];SP[i,j]=np.maximum(d[:,3]/d[:,1],L.FLOOR[groups[j]]);HI[i,j]=d[:,4];LO[i,j]=d[:,5]
    print(s,len(d),int(bad.sum()),end=' | ')
def loc(z): 
    Z=ZoneInfo(z);x=[dt.datetime.fromtimestamp(t,Z) for t in T];return np.array([q.hour for q in x]),np.array([q.weekday() for q in x])
ny,nyd=loc('America/New_York');ld,_=loc('Europe/London')
np.savez(S+'sw.npz',T=T,O=O,C=C,SP=SP,HI=HI,LO=LO,ny=ny,nyd=nyd,ld=ld,names=names,groups=groups,fin=[L.FINANCE[g] for g in groups])
