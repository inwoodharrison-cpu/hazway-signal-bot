import sys,sqlite3,os,json,time,numpy as np;sys.path.insert(0,'/home/claude/hazway-signal-bot')
from scanner import shares as H
from multiprocessing import Pool
def conv(x):
    x=x[(x[:,6]>0)&(x[:,3]>0)];f=x[:,6]/x[:,4];y=np.column_stack([x[:,0],x[:,1]*f,x[:,2]*f,x[:,3]*f,x[:,6],np.nan_to_num(x[:,5])*x[:,4],x[:,4]]);return y[np.unique(y[:,0],return_index=True)[1]]
def run(r):
    D={}
    for s in dict(H.WORLD[r]['list']):
        if os.path.exists(f'ex/{s}.npy'):
            x=np.load(f'ex/{s}.npy');x=x[(x[:,5]>0)];b=np.flatnonzero(np.abs(np.diff(np.log(x[:,6])))>.7);x=x[b[-1]+1:] if len(b) else x
            if len(x)>300: D[s]=conv(x)
    ix=conv(np.load('ex/'+H.REGIONS[r]['index'].replace('^','_')+'.npy'));f=f'/dev/shm/w{r}.db';os.path.exists(f) and os.remove(f);con=sqlite3.connect(f,isolation_level=None);con.execute('PRAGMA synchronous=OFF');con.execute('PRAGMA journal_mode=MEMORY')
    class W:
        def __enter__(s): return con
        def __exit__(s,*a): return False
    con.execute('CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)');h=H.Shares(lambda:W(),r);h.r=dict(h.r,good=0,least=10);h.costs=lambda:{};acc=[];yr=[]
    pos={s:0 for s in D}
    for d in ix[:,0].astype(int):
        y=H.dt.date.fromordinal(719163+d).year
        if y<2000: continue
        dd={}
        for s,x in D.items():
            k=np.searchsorted(x[:,0],d,side='right')
            if k: dd[s]=x[max(0,k-300):k]
        k=np.searchsorted(ix[:,0],d,side='right');h.data=dd;h.spy=ix[max(0,k-300):k]
        try: h.step(H.opens(d,r)+36000)
        except RuntimeError: continue
        a=con.execute("SELECT TOTAL(ret) FROM scanner_shares WHERE status='CLOSED'").fetchone()[0]+con.execute("SELECT TOTAL(live) FROM scanner_shares WHERE status='OPEN'").fetchone()[0];acc.append(a/h.r['slots']);yr.append(y)
    acc,yr=np.array(acc),np.array(yr);out={}
    T=con.execute("SELECT day,ret FROM scanner_shares WHERE status='CLOSED'").fetchall();ty=np.array([H.dt.date.fromordinal(719163+t[0]).year for t in T]);tr=np.array([t[1] for t in T]);inc=np.diff(np.r_[0,acc])
    for k,a,b in(('a',2000,2015),('b',2016,2026)):
        z=inc[(yr>=a)&(yr<=b)];c=np.r_[0,np.cumsum(z)];w=np.add.reduceat(z,np.arange(0,len(z),5));q=(ty>=a)&(ty<=b);out[k]={'years':f'{max(a,int(yr.min()))} to {b}','year':round(z.sum()/(len(z)/252),4),'drop':round((np.maximum.accumulate(c)-c).max(),3),'n':int(q.sum()),'win':round((tr[q]>0).mean(),3),'t':round(w.mean()/w.std(ddof=1)*len(w)**.5,2),'avg':round(tr[q].mean(),5)}
    out['week']=round(out['b']['n']/11/52,1);return r,len(D),out
if __name__=='__main__':
    t0=time.time();J=H.WORLD
    with Pool(2) as p:
        for r,n,o in p.imap_unordered(run,['UK','DE','EU','JP']): print(r,n,o,round(time.time()-t0),flush=True);J[r]['test']=o
    json.dump(J,open('/home/claude/hazway-signal-bot/scanner/shares_world.json','w'),separators=(',',':'),ensure_ascii=False)
