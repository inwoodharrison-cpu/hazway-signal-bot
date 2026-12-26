import sweep as S,numpy as np
rng=np.random.default_rng(1);n,m=S.n,S.m;ix=S.gs['INDICES'];fxx=S.gs['FX MAJORS']
fut=np.zeros((n,m));fut[:-12]=S.LC[12:]-S.LC[:-12];fut/=S.V
for a in(.05,.1,.2):   # signal = a little of the next 12 hours + noise, once a day at 3am NY, held 12h
    sig=a*fut+rng.normal(size=(n,m))*np.nanstd(fut);W=np.full((n,m),np.nan);W[S.ny==3]=np.sign(S.lag(sig))[S.ny==3];W[S.ny==15]=0
    S.RES.clear();S.score('planted',W,None,False)
    print(f'planted correlation ~{a}',{r['g']:(round(r['t1'],1),round(r['t2'],1)) for r in S.RES if r['g'] in('INDICES','FX MAJORS','ALL')})
S.RES.clear();S.score('hold',np.ones((n,m)),None,False);print('just holding',{r['g']:(round(r['t1'],1),round(r['t2'],1)) for r in S.RES})
