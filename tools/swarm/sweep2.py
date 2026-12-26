import sweep as S,numpy as np,datetime as dt,pickle,time
from sklearn.linear_model import Ridge
from sklearn.ensemble import HistGradientBoostingRegressor as HG
n,m,T,ny,V,R,SP,op,G,names=S.n,S.m,S.T,S.ny,S.V,S.R,S.SP,S.op,S.G,S.names
ts=lambda y:dt.datetime(y,1,1,tzinfo=dt.timezone.utc).timestamp()
quiet=(ny>=2)&(ny<=15);pre=T<ts(2018)
cost=np.array([np.nanmedian((SP[:,j]/S.lag(V)[:,j])[quiet&(T<ts(2022))]) if (op[:,j]&(T<ts(2018))).sum()>8000 else 9 for j in range(m)])*1.5
U=np.flatnonzero(cost<.08);print('cheap markets',len(U),[names[j] for j in U],flush=True)
usdlong=np.array([(-1 if s.endswith('USD') and len(s)==6 else 1) for s in names])
z={L:np.nan_to_num(S.lag(S.z(L)))[:,U] for L in(1,4,8,24,72,120,480,1440)};d={L:np.nan_to_num(S.lag(S.dem(S.z(L))))[:,U] for L in(4,24,120)}
us=[names.index(x) for x in('SPX500','NAS100','US30')];ux={L:np.nan_to_num(np.r_[0,np.nanmean(S.z(L)[:,us],1)[:-1]]) for L in(4,24)}
fx=[j for j in range(m) if G[j]=='FX MAJORS'];dx={L:np.nan_to_num(np.r_[0,np.nanmean((S.z(L)*usdlong)[:,fx],1)[:-1]]) for L in(4,24)}
lv=S.lag(V)[:,U];vr=np.nan_to_num(lv/np.nanmean(np.stack([S.lag(V,k)[:,U] for k in(480,1440,2880)]),0),nan=1.)
CR=np.vstack([np.zeros((1,m)),np.cumsum(R,0)])[:, U]
def habit(H,LB=250):
    """average same-clock H-hour return over the last 250 days, seen before the bar"""
    F=np.full((n,len(U)),np.nan);F[:n-H]=(CR[H:n]-CR[:n-H]);F/=lv;F=np.nan_to_num(np.clip(F,-4,4));o=np.zeros_like(F)
    for h in range(24):
        i=np.flatnonzero(ny==h);c=np.cumsum(F[i],0);mu=np.zeros((len(i),len(U)));mu[LB+2:]=(c[LB:-2]-c[:-LB-2])/LB;o[i]=mu
    return o
out=[];oU=op[:,U]
for H,dec in((4,range(2,16,4)),(12,(3,)),(24,(3,)),(24,(10,))):
    hb=habit(H);Y=np.full((n,len(U)),np.nan);Y[:n-H]=(CR[H:n]-CR[:n-H]);Y/=lv
    D=np.isin(ny,list(dec))[:,None]&oU&~np.isnan(Y)&~np.isnan(lv);D[:1500]=False;ii,jj=np.nonzero(D)
    c=np.array([hash(g)%97 for g in G[U]]);gi=np.unique(G[U],return_inverse=True)[1]
    X=np.column_stack([z[L][ii,jj] for L in z]+[d[L][ii,jj] for L in d]+[q[ii] for q in(*ux.values(),*dx.values())]+[hb[ii,jj],vr[ii,jj],(ny[ii]),S.nyd[ii],gi[jj]]).astype(np.float32)
    XR=np.column_stack([np.clip(X[:,:-3],-4,4)]+[np.clip(X[:,k],-4,4)*(gi[jj]==g) for g in range(gi.max()+1) for k in range(16)])
    y=np.clip(Y[ii,jj],-4,4);PR={}
    for nm in('ridge','trees'):
        P=np.full((n,len(U)),np.nan)
        for yr in range(2018,2027):
            a=T[ii]<ts(yr)-5*86400;b=(T[ii]>=ts(yr))&(T[ii]<ts(yr+1))
            if nm=='ridge': M=Ridge(alpha=a.sum()*.05).fit(XR[a],y[a]);q=M.predict(XR[b])
            else: M=HG(max_iter=120,learning_rate=.03,max_leaf_nodes=8,min_samples_leaf=2000,l2_regularization=50,random_state=0).fit(X[a],y[a]);q=M.predict(X[b])
            P[ii[b],jj[b]]=q
        k=~np.isnan(P[ii,jj]);tr=T[ii]<ts(2022);ic=[np.corrcoef(P[ii,jj][k&w],y[k&w])[0,1] for w in(tr,~tr)]
        cc=SP[:,U]*1.5/lv
        for mult in(1.,1.5,2.5):
            W=np.full((n,m),np.nan);s=np.where(np.abs(P)>mult*cc,np.sign(P),0.);end=np.zeros((n,len(U)),bool);end[H:]=D[:-H]
            w=np.where(D,s,np.where(end,0,np.nan));w[T<ts(2018)]=0;W[:]=0;W[:,U]=w
            o,cn=S.pnl(W,R,SP,V,op,S.gap,S.fin,S.day,S.nd,0);x=o[:,:,0].sum(0)-o[:,:,1].sum(0);g=o[:,:,0].sum(0);q=cn.sum(0);a0=int(ts(2018)//86400-T[0]//86400);cd=S.cd
            out.append((H,tuple(dec),nm,mult,q[a0:cd].sum(),q[cd:].sum(),S.st(x[a0:cd]),S.st(x[cd:]),x[a0:cd].sum()/max(1,q[a0:cd].sum()),x[cd:].sum()/max(1,q[cd:].sum()),x));r=out[-1]
            print(f"hold {H}h at {list(dec)} {nm:6} need {mult}x cost | trades {int(r[4])}/{int(r[5])} | 2018-21 t {r[6]:+.2f} avg {r[8]:+.3f} -> 2022-26 t {r[7]:+.2f} avg {r[9]:+.3f} (gross t {S.st(g[a0:cd]):+.1f}/{S.st(g[cd:]):+.1f}) ic {ic[0]:+.4f}/{ic[1]:+.4f}",flush=True)
pickle.dump(out,open('sweep2.pkl','wb'))
