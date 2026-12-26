"""The same fixed rules on big shares outside the US, never looked at before. Today's members only, so it is judged against owning the same shares."""
import numpy as np,pandas as pd,json,os,time,urllib.request as u,urllib.parse as q,datetime as dt
from concurrent.futures import ThreadPoolExecutor as TP
M={'UK':('^FTSE','AZN SHEL HSBA ULVR BP RIO GSK DGE BATS GLEN REL LSEG NG BARC LLOY NWG STAN PRU VOD TSCO CPG AAL ANTO BA RR SSE CRH EXPN IMB LGEN AV RKT ABF NXT III AHT SGE SMIN SN BNZL INF WPP ITRK HLMA SPX CRDA MNDI SVT UU PSON KGF SBRY MKS IAG EZJ BT-A TW PSN BDEV BRBY RTO JD FRES WTB LAND BLND SGRO ADM HIK WEIR IMI DCC'.split(),'.L'),
'Germany':('^GDAXI','SAP SIE ALV DTE MUV2 BAS BAYN BMW MBG VOW3 ADS IFX DHL DB1 EOAN RWE MRK HEN3 FRE FME BEI CON HEI DBK CBK MTX SY1 QIA PUM LHA TKA ZAL HNR1 G1A LEG EVK LXS SAX BOSS GBF KRN RHM'.split(),'.DE'),
'France, Netherlands, Spain, Italy':('^STOXX50E','MC.PA OR.PA RMS.PA TTE.PA SAN.PA AIR.PA SU.PA AI.PA BNP.PA CS.PA DG.PA SAF.PA KER.PA RI.PA BN.PA ACA.PA GLE.PA ORA.PA VIE.PA CAP.PA ML.PA RNO.PA LR.PA SGO.PA ENGI.PA HO.PA PUB.PA CA.PA EN.PA AC.PA ASML.AS INGA.AS AD.AS PHIA.AS HEIA.AS AKZA.AS WKL.AS ASM.AS KPN.AS RAND.AS SAN.MC BBVA.MC IBE.MC ITX.MC TEF.MC REP.MC ACS.MC FER.MC AMS.MC ENEL.MI ENI.MI ISP.MI UCG.MI G.MI STM.PA TIT.MI PRY.MI'.split(),''),
'Japan':('^N225','7203 6758 9984 8306 6861 6098 9432 8035 4063 9433 8316 6501 7974 4502 8058 7267 6902 8001 6954 8031 6367 4568 7741 9022 8411 6273 6981 4503 3382 8766 2914 6594 7751 5108 6702 4661 8053 4543 6503 9020 8002 7733 6762 4901 8591 6326 1925 6301 7201 5401 9101 9104 9107 6857 6146 6920 8015 2502 2503 4452 4911 1605 5020 9501 9503 7011 7012'.split(),'.T')}
def g(s):
    f='ex/'+s.replace('^','_')+'.npy'
    if os.path.exists(f): return np.load(f)
    for k in range(3):
        try:
            j=json.load(u.urlopen(u.Request(f'https://query1.finance.yahoo.com/v8/finance/chart/{q.quote(s)}?period1=915148800&period2=1798156800&interval=1d',headers={'User-Agent':'Mozilla/5.0'}),timeout=30))['chart']['result'][0]
            z=j['indicators']['quote'][0];x=np.column_stack([np.array(j['timestamp'],float)//86400]+[np.array(z[c],float) for c in('open','high','low','close','volume')]+[np.array(j['indicators']['adjclose'][0]['adjclose'],float)]);x=x[~np.isnan(x[:,1:5]).any(1)];np.save(f,x);return x
        except Exception as e:
            if '404' in str(e): return None
            time.sleep(2+3*k)
yr0=lambda d:dt.date.fromordinal(719163+int(d)).year
allx=[]
for nm,(ix,tk,suf) in M.items():
    with TP(6) as p: D=list(p.map(g,[ix]+[t+suf for t in tk]))
    I=D[0];T=I[:,0];n=len(T);D=[d for d in D[1:] if d is not None and len(d)>600];m=len(D);O,H,L,C,V=(np.full((n,m),np.nan) for _ in range(5))
    for j,x in enumerate(D):
        i=np.searchsorted(T,x[:,0]);k=(i<n);k[k]&=T[i[k]]==x[k,0];x,i=x[k],i[k];f=x[:,6]/x[:,4]
        for A,c in((O,1),(H,2),(L,3),(C,4)): A[i,j]=x[:,c]*f
        bad=(x[:,1]==x[:,4])&(x[:,2]==x[:,3])|(x[:,5]==0);O[i[bad],j]=np.nan       # no real trading that day
    lr=np.abs(np.log(C[1:]/pd.DataFrame(C).ffill().values[:-1]));b=lr>.7;C[1:][b]=np.nan
    CF=pd.DataFrame(C).ffill(limit=5).values;d=np.nan_to_num(np.diff(CF,axis=0,prepend=CF[:1]));e=lambda x:pd.DataFrame(x).ewm(alpha=.5,adjust=False).mean().values
    a,w=e(np.maximum(d,0)),e(np.maximum(-d,0));r2=100*a/(a+w+1e-12);mk=I[:,4]>pd.Series(I[:,4]).rolling(200).mean().values;m5=pd.DataFrame(CF).rolling(5).mean().values
    sh=lambda X,k:np.vstack([np.full((k,X.shape[1]),np.nan),X[:-k]]);mom=sh(CF,21)/sh(CF,252)-1;rk=pd.DataFrame(mom).rank(axis=1,pct=True).values
    E=(rk>.8)&(r2<10)&mk[:,None];OO=np.zeros((n,m));pos={};day=np.zeros(n);ctl=np.zeros(n);tr=[];us=np.zeros(n);SL=10
    own=np.nan_to_num(np.nanmean(np.where(rk>.8,np.nan_to_num(CF/sh(CF,1)-1),np.nan),axis=1)) # the winners, held daily
    for i in range(260,n-1):
        for j in list(pos):
            q_=pos[j]
            if CF[i-1,j]>m5[i-1,j] or q_[1]>=10 or np.isnan(CF[i-1,j]):
                if not np.isnan(O[i,j]): day[i]+=(O[i,j]/q_[2]-1-.0015)/SL;tr.append((i,O[i,j]/q_[0]-1-.0015));del pos[j]
        c=[j for j in np.flatnonzero(E[i-1]) if j not in pos and not np.isnan(O[i,j])]
        for j in sorted(c,key=lambda j:r2[i-1,j])[:SL-len(pos)]: pos[j]=[O[i,j],0,O[i,j]]
        for j,q_ in pos.items():
            q_[1]+=1
            if not np.isnan(C[i,j]): day[i]+=(C[i,j]/q_[2]-1)/SL;q_[2]=C[i,j]
        us[i]=len(pos)/SL;day[i]-=us[i]*.065/252;ctl[i]=us[i]*(own[i]-.065/252)
    y=np.array([yr0(t) for t in T]);tst=lambda x:(lambda w:w.mean()/w.std(ddof=1)*len(w)**.5)(np.add.reduceat(x,np.arange(0,len(x),5)))
    tr=np.array(tr);s=f'{nm:34} {m} shares '
    for p,q1 in((2000,2015),(2016,2026)):
        k=(y>=p)&(y<=q1);z=day[k];Y=len(z)/252;h=z-ctl[k];qq=np.r_[0,np.cumsum(z)];v=y[tr[:,0].astype(int)];v=(v>=p)&(v<=q1);s+=f'| {p}: {z.sum()/Y:+.1%}/yr t {tst(z):+.1f} drop {(np.maximum.accumulate(qq)-qq).max():.0%} beat holding same winners {h.sum()/Y:+.1%} t {tst(h):+.1f} n {v.sum()} avg {tr[v,1].mean():+.2%} '
    print(s,flush=True)
