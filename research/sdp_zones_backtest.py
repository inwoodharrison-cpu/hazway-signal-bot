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

def zones(rule,kind):
    d=res(g,rule); O,Hh,Ll,C=[d[k].to_numpy(float) for k in ('open','high','low','close')]
    end=d.index.as_unit('s').asi8+int(rule[:-3])*60
    atr=pd.Series(np.maximum(Hh-Ll,np.maximum(abs(Hh-np.r_[C[0],C[:-1]]),abs(Ll-np.r_[C[0],C[:-1]])))).ewm(alpha=1/14,adjust=False).mean().to_numpy()
    ev=[]  # (known_at, side(+1 demand / -1 supply), top, bottom, strength in ATR)
    for i in range(2,len(d)):
        if kind=='sd':
            for k in (1,2):
                a=i-k
                if k==2 and not (C[a]>O[a] and C[a+1]<=O[a+1] or C[a]<O[a] and C[a+1]>=O[a+1]): continue
                if C[a]>O[a] and C[i]<Ll[a] and Hh[a]-C[i]>1.5*atr[a]: ev.append((end[i],-1,Hh[a],Ll[a],(Hh[a]-C[i])/atr[a])); break
                if C[a]<O[a] and C[i]>Hh[a] and C[i]-Ll[a]>1.5*atr[a]: ev.append((end[i],1,Hh[a],Ll[a],(C[i]-Ll[a])/atr[a])); break
        else:
            if Ll[i]-Hh[i-2]>0.5: ev.append((end[i],1,Ll[i],Hh[i-2],(Ll[i]-Hh[i-2])/atr[i-1]))
            if Ll[i-2]-Hh[i]>0.5: ev.append((end[i],-1,Ll[i-2],Hh[i],(Ll[i-2]-Hh[i])/atr[i-1]))
    return ev
SD=zones('5min','sd'); FV=zones('15min','fvg')
def zsignals(src,strong,use_levels,maxSl=6.0,tol=0.5):
    """src: subset of ('sd','fvg'). strong: 'any' | 'held' (reacted once before) | 'big' (large move away)"""
    feeds=[(SD,3.0) if x=='sd' else (FV,1.0) for x in src]
    ptr=[0]*len(feeds); live=[{1:[],-1:[]} for _ in feeds]
    out=[]; fS=fB=sS=sB=None; fsh=fsl=fbl=fbL=ssh=sbl=0; zs=zb=False
    for i in range(1,len(B)):
        t=T[i]+600
        for n,(ev,big) in enumerate(feeds):
            while ptr[n]<len(ev) and ev[ptr[n]][0]<=t:
                _,sd,top,bot,st=ev[ptr[n]]; ptr[n]+=1
                l=live[n][sd]; l.append([top,bot,st>=big,False,i])
                if len(l)>8: l.pop(0)
            live[n][-1]=[z for z in live[n][-1] if not c[i]>z[0]]
            live[n][1]=[z for z in live[n][1] if not c[i]<z[1]]
        if i<start: continue
        fs=c[i]<o[i] and c[i-1]>o[i-1]; fb=c[i]>o[i] and c[i-1]<o[i-1]
        LS=LB=None; ZS=ZB=False
        for below,flag in ((True,fs),(False,fb)):
            if not flag: continue
            ext=max(hi[i],hi[i-1]) if below else min(lo[i],lo[i-1])
            cands=[]
            if use_levels:
                a=ACT[i]
                m=(ext>=a-tol)&(ext<=a+maxSl)&(c[i]<a)&(c[i-3]<a) if below else (ext<=a+tol)&(ext>=a-maxSl)&(c[i]>a)&(c[i-3]>a)
                cands+=[(abs(x-ext),x,False) for x in a[m]]
            for n in range(len(feeds)):
                for z in live[n][-1 if below else 1]:
                    top,bot,isbig,held,born=z
                    edge=bot if below else top
                    if below: ok=ext>=bot-tol and ext<=top+tol and c[i]<bot and c[i-3]<bot
                    else: ok=ext<=top+tol and ext>=bot-tol and c[i]>top and c[i-3]>top
                    if ok and (strong=='any' or (strong=='held' and held) or (strong=='big' and isbig)):
                        cands.append((abs(edge-ext),edge,True))
            if cands:
                _,L,isz=min(cands)
                if below: LS,ZS=L,isz
                else: LB,ZB=L,isz
        # mark zones that have now reacted
        for n in range(len(feeds)):
            for z in live[n][-1]:
                if i>z[4]+1 and hi[i]>=z[1] and c[i]<z[1]: z[3]=True
            for z in live[n][1]:
                if i>z[4]+1 and lo[i]<=z[0] and c[i]>z[0]: z[3]=True
        oks=sil[i]<0; okb=sil[i]>0
        if LS is not None: fS=i; fsh=max(hi[i],hi[i-1]); fsl=LS; zs=ZS
        if LB is not None: fB=i; fbl=min(lo[i],lo[i-1]); fbL=LB; zb=ZB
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
P={'TP50':([(1,5)],False),'half100 half300 BE':([(.5,10),(.5,30)],True),'hold300':([(1,30)],False)}
def rep(name,sig):
    for pn,(parts,be) in P.items():
        R,Y,F,risk=run(sig,parts,be_after=be)
        print(f"{name:30s} {pn:20s} n={len(R):5d} win {F.mean()*100:4.1f}% net {R.sum():+6.0f}R t={R.mean()/R.std()*len(R)**.5:+.2f}",' '.join(f"{y%100}:{R[Y==y].sum():+.0f}" for y in range(2022,2027)),flush=True)
rep('levels only (now)',zsignals((),'any',True))
for st in ('any','big','held'):
    for src in (('fvg',),('sd',)):
        rep(f'{src[0]} {st} alone',zsignals(src,st,False))
    rep(f'levels + both {st}',zsignals(('sd','fvg'),st,True))
