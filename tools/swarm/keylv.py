"""Stops and targets from key levels against the Lab's ATR ones, every Lab strategy, 102 markets, hourly data. Chosen on 2015-21, scored on 2022-26."""
import sys,glob,os,pickle,collections,numpy as np;sys.path.insert(0,'/home/claude/hazway-signal-bot')
from numba import njit
from multiprocessing import Pool
from scanner import lab as L
S='/tmp/claude-0/s/067065181703/scratchpad/';CUT=1640995200;T0=1420070400
MODES=['ATR quick (now)','ATR swing (now)','recent low, 2R','20-bar low, 2R','recent low -> next level','20-bar low -> next level','recent low -> next level, skip under 1.5R','recent low, trail under 10-bar low','broken/last-day level -> next level']
@njit(cache=True)
def sim(t,o,h,l,c,a,sp,s,lo5,hi5,lo20,hi20,lo60,hi60,pdl,pdh,pwl,pwh,lo10,hi10,mode,lng,fin):
    n=len(c);out=np.empty((n//2+2,3));k=0;i=220
    while i<n-1:
        d=s[i]
        if d==0 or (lng and d<0) or not a[i]>0: i+=1;continue
        cost=sp[i+1]*.75;e=o[i+1]+d*cost;A=a[i];hold=60;trail=False
        if mode==0: st=e-d*1.5*A;tg=e+d*1.5*A;hold=24
        elif mode==1: st=e-d*2*A;tg=e+d*4*A
        else:
            if mode in(2,4,6,7): st=lo5[i] if d>0 else hi5[i]
            elif mode in(3,5): st=lo20[i] if d>0 else hi20[i]
            else:                       # nearest of last day / last week level that sits behind the entry
                st=lo20[i] if d>0 else hi20[i]
                for v in((pdl[i],pwl[i],pdh[i],pwh[i])):
                    if d*(e-v)>.5*A and d*(v-st)>0: st=v
            st-=d*.25*A;r=d*(e-st)
            if r<.75*A: st=e-d*.75*A
            if r>5*A: i+=1;continue            # level too far away to use
            r=d*(e-st)
            if mode in(2,3): tg=e+d*2*r
            elif mode==7: tg=e+d*1e9;trail=True;hold=150
            else:
                need=1.5 if mode==6 else 1.;tg=np.nan;block=False
                for v in((hi20[i] if d>0 else lo20[i],hi60[i] if d>0 else lo60[i],pdh[i] if d>0 else pdl[i],pwh[i] if d>0 else pwl[i])):
                    g=d*(v-e)
                    if g<=.1*A: continue
                    if g<need*r:
                        block=True;continue
                    if np.isnan(tg) or d*(tg-v)>0: tg=v
                if mode==6 and block: i+=1;continue        # a level in the way before 1.5R
                if np.isnan(tg): tg=e+d*3*r                 # open space: 3R, as the scanner does
        r=d*(e-st);x=np.nan;j=i+1
        while j<n and j<=i+hold:
            hf=sp[j]*.5;w=(l[j] if d>0 else h[j])-d*hf;b=(h[j] if d>0 else l[j])-d*hf;op=o[j]-d*hf
            if d*(w-st)<=0: x=(op if j>i+1 and d*(op-st)<0 else st)-d*.25*sp[j];break
            if d*(b-tg)>=0: x=tg;break
            if trail:
                v=(lo10[j] if d>0 else hi10[j])-d*.25*a[j]
                if d*(v-st)>0 and d*(c[j]-d*hf-v)>0: st=v
            j+=1
        if np.isnan(x):
            if j>=n: break
            x=o[j]-d*sp[j]*.75
        out[k,0]=t[i+1];out[k,1]=t[j];out[k,2]=(d*(x-e)-fin*e*(t[j]-t[i+1])/31557600)/r;k+=1;i=max(j,i+1)
    return out[:k]
def roll(x,k,f):
    w=np.lib.stride_tricks.sliding_window_view(x,k);y=np.empty(len(x));y[:k-1]=np.nan;y[k-1:]=getattr(w,f)(1);y[:k-1]=y[k-1];return y
def prev(t,h,l,key):
    k=key(t);at=np.flatnonzero(np.r_[True,k[1:]!=k[:-1]]);H=np.maximum.reduceat(h,at);Lw=np.minimum.reduceat(l,at);q=np.cumsum(np.r_[True,k[1:]!=k[:-1]])-1;return np.where(q>0,Lw[q-1],Lw[0]),np.where(q>0,H[q-1],H[0])
def one(f):
    s=os.path.basename(f)[:-4];g,b,a=pickle.load(open(f,'rb'));A={r[0]:r for r in a};rows=[];sp=[]
    for x in b:
        y=A.get(x[0])
        if y and x[0]>=T0-86400*300 and 0<x[4]<=y[4]*1.0001 and not x[2]==x[3]: rows.append((x[0],*((x[q]+y[q])/2 for q in(1,2,3,4))));sp.append(max(0,y[1]-x[1]))
    if len(rows)<5000: return {}
    R=np.array(rows);sp=np.array(sp);c=R[:,4];med=np.median(np.lib.stride_tricks.sliding_window_view(np.pad(c,12,mode='edge'),25),axis=1);k=np.abs(np.log(c/med))<.3
    for q in(1,2,3): k&=np.abs(np.log(R[:,q]/med))<.3
    R,sp=R[k],sp[k];j=np.flatnonzero(np.abs(np.diff(np.log(R[:,4])))>.7)
    if len(j): R,sp=R[j[-1]+1:],sp[j[-1]+1:]
    if len(R)<5000: return {}
    out=collections.defaultdict(lambda:np.zeros((2,4)));wk=collections.defaultdict(lambda:np.zeros(620,np.float32))
    for tf,F in L.frames(R,sp,g).items():
        if len(F['c'])<400: continue
        h,l,t=F['h'],F['l'],F['t'];e=[roll(l,5,'min'),roll(h,5,'max'),roll(l,20,'min'),roll(h,20,'max'),roll(l,60,'min'),roll(h,60,'max'),*prev(t,h,l,lambda z:z//86400),*prev(t,h,l,lambda z:(z//86400+3)//7),roll(l,10,'min'),roll(h,10,'max')]
        for fam,ps in L.FAMILIES.items():
            if tf!=60 and 'range' in fam: continue
            for p in ps:
                sg=L.signals(F,fam,p,tf)
                for lng in(False,True):
                    for m in range(len(MODES)):
                        r=sim(*(F[q] for q in('t','o','h','l','c','atr','sp')),sg,*e,m,lng,L.FINANCE[g]);r=r[r[:,0]>=T0]
                        if len(r): np.add.at(wk[(g,fam,p,tf,lng,m)],((r[:,1]-T0)//604800).astype(int).clip(0,619),r[:,2]);q=out[(g,fam,p,tf,lng,m)];B=r[:,0]>=CUT;q[0]+=[(~B).sum(),r[~B,2].sum(),(r[~B,2]>0).sum(),0];q[1]+=[B.sum(),r[B,2].sum(),(r[B,2]>0).sum(),0]
    return {k:(out[k],wk[k]) for k in out}
if __name__=='__main__':
    tot={}
    with Pool(4) as p:
        for d in p.imap_unordered(one,sorted(glob.glob(S+'h1/*.pkl'))):
            for k,(a,w) in d.items():
                if k in tot: tot[k][0]+=a;tot[k][1]+=w
                else: tot[k]=[a.copy(),w.copy()]
    pickle.dump(tot,open('keylv.pkl','wb'));cw=(CUT-T0)//604800
    t=lambda x:0 if x.std()==0 else x.mean()/x.std(ddof=1)*len(x)**.5
    print(len(tot),'versions');rows=[]
    for k,(a,w) in tot.items():
        if a[0,0]>=100 and a[1,0]>=40: rows.append((k,t(w[:cw]),t(w[cw:624]),a[0,1]/a[0,0],a[1,1]/a[1,0],a[1,2]/a[1,0],int(a[0,0]),int(a[1,0])))
    from statistics import NormalDist as N;print('enough trades',len(rows),'luck bar',round(N().inv_cdf(1-1/len(rows)),2))
    for m,nm in enumerate(MODES):
        q=[r for r in rows if r[0][5]==m];x=np.array([r[1:6] for r in q]);best=max(q,key=lambda r:r[1]);top=sorted(q,key=lambda r:-r[1])[:20]
        a=sum(tot[k][0] for k in tot if k[5]==m)
        print(f"{nm:42} avg/trade {a[0,1]/a[0,0]:+.3f} -> {a[1,1]/a[1,0]:+.3f} win {a[1,2]/a[1,0]:.0%} | versions up later {(x[:,3]>0).mean():.0%} | top 20 by first years: later avg {np.mean([r[4] for r in top]):+.3f}, mean t {np.mean([r[2] for r in top]):+.2f}")
    print('best overall')
    for r in sorted(rows,key=lambda r:-r[1])[:14]: print(f"  {r[0][0]} {r[0][1]} {r[0][2]} {L.TFS[r[0][3]]} {'longs' if r[0][4] else 'both'} [{MODES[r[0][5]]}] t {r[1]:.1f} -> {r[2]:+.1f} avg {r[3]:+.2f} -> {r[4]:+.2f} n {r[6]}/{r[7]}")
    print('the three on paper now')
    for g,f,p in(('INDICES','Stretch fade',2.5),('ENERGY','Breakout retest',50),('METALS','ADX trend',20)):
        for m in range(len(MODES)):
            v=tot.get((g,f,p,1440,True,m))
            if v: a,w=v;print(f"  {f:16} {MODES[m]:42} n {int(a[0,0])}/{int(a[1,0])} t {t(w[:cw]):+.1f} -> {t(w[cw:624]):+.1f} avg {a[0,1]/a[0,0]:+.2f} -> {a[1,1]/max(1,a[1,0]):+.2f}")
