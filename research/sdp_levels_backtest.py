import glob,sys,numpy as np,pandas as pd
def rd(fs):
    d=pd.concat([pd.read_parquet(f) for f in fs])
    if 'time' not in d.columns: d=d.reset_index()
    d.columns=[c.lower() for c in d.columns]
    tc=[c for c in d.columns if c in('time','timestamp','datetime','time_utc','date')][0]
    t=d[tc]
    if np.issubdtype(t.dtype,np.number): t=pd.to_datetime(t,unit='s' if t.iloc[0]<1e11 else 'ms',utc=True)
    d['T']=pd.to_datetime(t,utc=True)
    if 'volume' not in d.columns: d['volume']=1.0
    return d[['T','open','high','low','close','volume']].drop_duplicates('T').sort_values('T')
oa=rd(sorted(glob.glob('/home/claude/golddata/y5/au/*.parquet'))+sorted(glob.glob('/home/claude/golddata/recent/oa/*.parquet')))
h=pd.read_parquet('/home/claude/golddata/ref/xauusd_M1.parquet',columns=['time_utc','open','high','low','close']).rename(columns={'time_utc':'T'})
h['T']=pd.to_datetime(h['T'],utc=True); h['volume']=1.0
h=h[(h['T']>='2019-01-01')&(h['T']<oa['T'].iloc[0])]
g=pd.concat([h,oa]).set_index('T')
ag=rd(sorted(glob.glob('/home/claude/golddata/y5/ag/*.parquet'))).set_index('T')
def res(d,r): return d.resample(r,label='left',closed='left').agg({'open':'first','high':'max','low':'min','close':'last','volume':'sum'}).dropna(subset=['open'])
B=res(g,'10min'); H=res(g,'60min'); S=res(ag,'10min')
sil=np.sign(S.close-S.open).reindex(B.index).fillna(0).to_numpy()
M_t=g.index.as_unit('s').asi8; M_h=g.high.to_numpy(); M_l=g.low.to_numpy(); M_c=g.close.to_numpy()
T=B.index.as_unit('s').asi8; o,hi,lo,c,v=[B[k].to_numpy(float) for k in ('open','high','low','close','volume')]
# ---- auto levels, rebuilt once a day from 1H swings already confirmed
hh,hl=H.high.to_numpy(),H.low.to_numpy(); ht=H.index.as_unit('s').asi8
piv=[]  # (confirm_time, bar, price)
for i in range(3,len(H)-3):
    if hh[i]==hh[i-3:i+4].max(): piv.append((ht[i+3]+3600,i,hh[i]))
    if hl[i]==hl[i-3:i+4].min(): piv.append((ht[i+3]+3600,i,hl[i]))
pt=np.array([p[0] for p in piv]); pb=np.array([p[1] for p in piv]); pp=np.array([p[2] for p in piv])
def levels(t,tol=5.0,mint=3,gap=7.0,nbar=11600):
    k=np.searchsorted(pt,t,'right'); j=np.searchsorted(ht,t,'left')
    a=np.searchsorted(pb[:k],j-nbar)
    s=np.sort(pp[a:k]); n=len(s)
    if not n: return np.array([])
    L=np.searchsorted(s,s-tol,'left'); R=np.searchsorted(s,s+tol,'right')-1
    cnt=R-L+1; mid=s[(L+R)//2]; out=[]
    for i in np.argsort(-cnt,kind='stable'):
        if cnt[i]<mint or len(out)>=150: break
        y=mid[i]
        if all(abs(x-y)>=gap for x in out): out.append(y)
    return np.array(out)
day=T//86400; idx=B.index; week=(idx.tz_localize(None)-pd.to_timedelta(idx.weekday,unit='D')).normalize().asi8
def profile(p,w):
    if len(p)<=10: return []
    l=p.min(); step=max((p.max()-l)/80,.01); k=np.minimum(80,((p-l)/step).astype(int)); bins=np.bincount(k,weights=w,minlength=81)
    top=int(bins.argmax()); a=b=top; got=bins[top]; tgt=bins.sum()*.7
    while got<tgt and (a>0 or b<80):
        up=bins[b+1] if b<80 else -1; dn=bins[a-1] if a>0 else -1
        if up>=dn: b+=1; got+=up
        else: a-=1; got+=dn
    return [l+(top+.5)*step,l+(b+1)*step,l+a*step]
start=np.searchsorted(T,pd.Timestamp('2022-01-01',tz='UTC').timestamp())
ACT=[None]*len(B); lv=None; vp=[]; ws=0; cache={}
for i in range(len(B)):
    if i and week[i]!=week[i-1]:
        hlc=(hi[ws:i]+lo[ws:i]+c[ws:i])/3; vp=profile(hlc,np.maximum(v[ws:i],1)); ws=i
    if i<start: continue
    if day[i] not in cache: cache[day[i]]=levels(day[i]*86400)
    ACT[i]=np.r_[cache[day[i]],vp]
def signals(flip_only,use_sil,maxSl=6.0,tol=0.5):
    out=[]; fS=fB=sS=sB=None; fsh=fsl=fbl=fbL=ssh=sbl=0
    for i in range(start,len(B)):
        a=ACT[i]
        def react(ext,below):
            if below: m=(ext>=a-tol)&(ext<=a+maxSl)&(c[i]<a)&(c[i-3]<a)
            else: m=(ext<=a+tol)&(ext>=a-maxSl)&(c[i]>a)&(c[i-3]>a)
            if not m.any(): return None
            x=a[m]; return x[np.abs(x-ext).argmin()]
        fs=c[i]<o[i] and c[i-1]>o[i-1]; fb=c[i]>o[i] and c[i-1]<o[i-1]
        LS=react(max(hi[i],hi[i-1]),True) if fs else None
        LB=react(min(lo[i],lo[i-1]),False) if fb else None
        if LS is not None: fS=i; fsh=max(hi[i],hi[i-1]); fsl=LS
        if LB is not None: fB=i; fbl=min(lo[i],lo[i-1]); fbL=LB
        oks=not use_sil or sil[i]<0; okb=not use_sil or sil[i]>0
        if flip_only:
            if LS is not None and fsh+.5-c[i]<=maxSl and oks: out.append((i,-1,fsh+.5))
            if LB is not None and c[i]-(fbl-.5)<=maxSl and okb: out.append((i,1,fbl-.5))
            continue
        if fS is not None and i>fS and i-fS<=8 and hi[i]>fsh: sS=i; ssh=hi[i]; fS=None
        if fB is not None and i>fB and i-fB<=8 and lo[i]<fbl: sB=i; sbl=lo[i]; fB=None
        if sS is not None:
            ssh=max(ssh,hi[i])
            if i-sS>3: sS=None
            elif c[i]<o[i] and c[i]<c[i-1] and c[i]<fsl:
                if ssh+.5-c[i]<=maxSl and oks: out.append((i,-1,ssh+.5))
                sS=None
        if sB is not None:
            sbl=min(sbl,lo[i])
            if i-sB>3: sB=None
            elif c[i]>o[i] and c[i]>c[i-1] and c[i]>fbL:
                if c[i]-(sbl-.5)<=maxSl and okb: out.append((i,1,sbl-.5))
                sB=None
    return out
def run(sig,parts,be_after=True,cost=0.35,hold=3*86400):
    """parts: list of (fraction,target $). Stop moves to entry after the first target."""
    free=0; R=[]; Y=[]; first=[]; risk=[]
    for i,side,sl in sig:
        t0=T[i]+600
        if t0<free: continue
        e=c[i]; r=abs(e-sl)
        if r<=0.05 or (sl-e)*side>0: continue
        j=np.searchsorted(M_t,t0); k=np.searchsorted(M_t,t0+hold)
        if k-j<2: continue
        H_,L_=M_h[j:k],M_l[j:k]; stop=sl; pnl=0.0; left=1.0; p=0; hit1=False; end=k-1
        for m in range(len(H_)):
            if (L_[m]<=stop) if side>0 else (H_[m]>=stop):
                pnl+=left*(stop-e)*side; left=0; end=j+m; break
            while p<len(parts) and ((H_[m]>=e+parts[p][1]) if side>0 else (L_[m]<=e-parts[p][1])):
                f,tg=parts[p]; pnl+=f*tg; left-=f; p+=1; hit1=True
                if be_after: stop=e
            if left<=1e-9: end=j+m; break
        if left>1e-9: pnl+=left*(M_c[k-1]-e)*side
        free=M_t[end]+60
        R.append((pnl-cost)/r); Y.append(pd.Timestamp(T[i],unit='s').year); first.append(hit1); risk.append(r)
    return np.array(R),np.array(Y),np.array(first),np.array(risk)
PLANS={'all at 50 pips':[(1,5)],'all at 100 pips':[(1,10)],'all at 150 pips':[(1,15)],
       '80% at 50, rest 150, stop to entry':[(.8,5),(.2,15)],'thirds 50/100/150, stop to entry':[(1/3,5),(1/3,10),(1/3,15)],
       'runner: half 100, half 300':[(.5,10),(.5,30)]}
for fo in (False,True):
    for us in (True,False):
        sig=signals(fo,us)
        print(f"\n== {'flip only' if fo else 'flip+sweep+structure'} | silver {'on' if us else 'off'} | raw signals {len(sig)}")
        for name,parts in PLANS.items():
            R,Y,F,risk=run(sig,parts); R0=run(sig,parts,cost=0)[0]
            days=len(np.unique(day[start:]))
            print(f"{name:36s} n={len(R)} first target {F.mean()*100:4.1f}% stop ${risk.mean():.1f} net {R.sum():+7.0f}R (no cost {R0.sum():+6.0f}R) "+' '.join(f"{y}:{R[Y==y].sum():+.0f}" for y in range(2022,2027)))
print('trading days',len(np.unique(day[start:])),'from',B.index[start],'to',B.index[-1])

print('\n== robustness (structure entry, silver on)')
sig=signals(False,True)
for a,b in [(5,30),(10,20),(10,30),(10,40),(15,30),(15,45),(20,40),(30,30),(20,20)]:
    for be in (True,False):
        R,Y,F,risk=run(sig,[(.5,a),(.5,b)],be_after=be)
        print(a,b,'BE' if be else 'noBE',f"n={len(R)} net {R.sum():+.0f}R t={R.mean()/R.std()*len(R)**.5:+.2f}",' '.join(f"{R[Y==y].sum():+.0f}" for y in range(2022,2027)))

print('\n== long targets and controls')
def rep(name,sig,T_):
    R,Y,F,risk=run(sig,[(1,T_)],be_after=False)
    R0=run(sig,[(1,T_)],be_after=False,cost=.6)[0]
    print(f"{name:14s} tp{T_:3d} n={len(R)} win {F.mean()*100:4.1f}% net {R.sum():+.0f}R t={R.mean()/R.std()*len(R)**.5:+.2f} cost0.60:{R0.sum():+.0f} ",' '.join(f"{R[Y==y].sum():+.0f}" for y in range(2022,2027)))
for tp in (20,25,30,40,50,60):
    rep('all',sig,tp); rep('buys',[s for s in sig if s[1]>0],tp); rep('sells',[s for s in sig if s[1]<0],tp)
real=list(ACT)
for off in (2.5,3.5,-2.5,-3.5):
    for i in range(start,len(B)): ACT[i]=real[i]+off
    p=signals(False,True)
    for tp in (20,30,40): rep(f'fake lv {off:+}',p,tp)

print('\n== risk')
for i in range(start,len(B)): ACT[i]=real[i]
for tp in (30,40):
    R=run(sig,[(1,tp)],be_after=False)[0]
    eq=np.cumsum(R); dd=(np.maximum.accumulate(np.r_[0,eq])[1:]-eq).max()
    s=m=0
    for r in R: s=s+1 if r<0 else 0; m=max(m,s)
    mon=pd.Series(R,index=pd.to_datetime([T[x[0]] for x in sig][:0]) if False else None)
    bal=1.0; peak=1; mdd=0
    for r in R: bal*=1+0.01*max(r,-1.5); peak=max(peak,bal); mdd=max(mdd,1-bal/peak)
    print(tp,'n',len(R),'per day',round(len(R)/1300,2),'maxDD R',round(dd),'losing streak',m,'1% risk growth x',round(bal,1),'maxDD %',round(mdd*100))
