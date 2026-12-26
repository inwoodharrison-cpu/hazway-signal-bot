import pickle,numpy as np
R,names,T0,cd=pickle.load(open('sweep.pkl','rb'));from statistics import NormalDist as N
R=[r for r in R if r['n1']>=100 and r['n2']>=30];n=len(R);print('usable',n,'luck best-of-n t',round(N().inv_cdf(1-1/n),2))
t1=np.array([r['t1'] for r in R]);t2=np.array([r['t2'] for r in R]);print('after costs: positive in 2015-21',(t1>0).mean().round(3),'t>2',(t1>2).sum(),'t>3',(t1>3).sum(),'| corr',np.corrcoef(t1,t2)[0,1].round(3))
g1=np.array([r['g1'] for r in R]);g2=np.array([r['g2'] for r in R]);print('before costs corr',np.corrcoef(g1,g2)[0,1].round(3))
for c in(2,2.5,3,3.5): 
    k=t1>c;print(c,k.sum(),'later positive',(t2[k]>0).mean().round(2),'mean later t',t2[k].mean().round(2))
R.sort(key=lambda r:-r['t1'])
for r in R[:45]: print(f"{r['g']:15}{'+' if r['sg']>0 else '-'} {r['tag']:42} n {int(r['n1'])}/{int(r['n2'])} t {r['t1']:.2f} -> {r['t2']:.2f} | gross {r['g1']:.1f} -> {r['g2']:.1f}")
print('=== real before costs?')
R.sort(key=lambda r:-r['g1']);k=[r for r in R if r['g1']>3.6];print(len(k),'of them later gross>2:',sum(r['g2']>2 for r in k),'later gross mean',np.mean([r['g2'] for r in k]).round(2))
seen={}
for r in k:
    f=(r['g'],r['sg'],r['tag'].split()[0]+r['tag'].split()[1]);seen[f]=seen.get(f,0)+1
    if seen[f]<=3: 
        gr=r['a1']; print(f"{r['g']:15}{'+' if r['sg']>0 else '-'} {r['tag']:42} n {int(r['n1'])}/{int(r['n2'])} gross {r['g1']:.1f} -> {r['g2']:.1f} net {r['t1']:.1f} -> {r['t2']:.1f}")
print(len(seen))
