import sys,sqlite3,os,numpy as np;sys.path.insert(0,'/home/claude/hazway-signal-bot')
import better as Q,stk as S,stopchk0 as K
from scanner import shares as H
D={s:np.load(f'px/{s}.npy') for s in S.tk};
def conv(x):
    x=x[(x[:,6]>0)&(x[:,3]>0)];f=x[:,6]/x[:,4];return np.column_stack([x[:,0]//86400,x[:,1]*f,x[:,2]*f,x[:,3]*f,x[:,6],x[:,5]*x[:,4],x[:,4]])
D={k:conv(v) for k,v in D.items()};spy=conv(S.spy);days=(S.T//86400).astype(int);rng=np.random.default_rng(3);E=Q.base&(Q.dv<=100);same=tot=0
for i in rng.choice(np.arange(3000,S.n-2),60,False):
    mem={S.tk[j]:D[S.tk[j]][-9999:] for j in np.flatnonzero(S.M[i])};w={k:v[(v[:,0]<=days[i])&(v[:,0]>days[i]-760)] for k,v in mem.items()}
    p=H.picks(w,spy[spy[:,0]<=days[i]],days[i]);a={x['s'] for x in p['list']};b={S.tk[j] for j in np.flatnonzero(E[i])};tot+=len(a|b);same+=len(a&b)
    if a!=b: print(days[i],'live',a-b,'test',b-a)
print('picks the same',same,'of',tot)
# run the nightly book over 2 years with a fixed list, and the study's book on the same list
j0=np.flatnonzero(S.M[S.n-30]);keep=[S.tk[j] for j in j0];H.LIST=[(k,k,'') for k in keep];H.NAMES={k:(k,'') for k in keep}
os.path.exists('p.db') and os.remove('p.db');db=lambda:sqlite3.connect('p.db')
with db() as c: c.execute('CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)')
h=H.Shares(db);h.costs=lambda:{};i0=S.n-505
for i in range(i0,S.n-1):
    lim=days[i];h.data={k:D[k][(D[k][:,0]<=lim)&(D[k][:,0]>lim-760)] for k in keep};h.data={k:v for k,v in h.data.items() if len(v)};h.spy=spy[(spy[:,0]<=lim)&(spy[:,0]>lim-760)];H.GOOD=.5
    h.step(H.opens(lim)+7.5*3600)
v=h.view();R=H.B.rows(db,"SELECT * FROM scanner_shares WHERE status='CLOSED'");print('live book: trades',len(R),'avg',np.mean([r['ret'] for r in R]),'win',np.mean([r['ret']>0 for r in R]),'account',v['stats']['account'])
T=K.book(j0,i0);print('study book: trades',len(T),'avg',np.mean([t[2] for t in T]),'win',np.mean([t[2]>0 for t in T]))
a={(r['sym'],r['day']) for r in R};b={(S.tk[t[0]],int(days[t[1]])) for t in T};print('same entries',len(a&b),'only live',len(a-b),'only study',len(b-a),sorted(a-b)[:5],sorted(b-a)[:5])
