import csv,json,os,time,urllib.request as u,numpy as np
from concurrent.futures import ThreadPoolExecutor as TP
tk=sorted({r['ticker'] for r in csv.DictReader(open('iv.csv')) if not r['end_date'] or r['end_date']>'2000-01-01'})+['SPY','^VIX']
def g(s):
    f=f'px/{s}.npy'
    if os.path.exists(f): return 'ok'
    y=s.replace('.','-').replace('^','%5E')
    for k in range(4):
        try:
            j=json.load(u.urlopen(u.Request(f'https://query1.finance.yahoo.com/v8/finance/chart/{y}?period1=883612800&period2=1798156800&interval=1d&events=div,split',headers={'User-Agent':'Mozilla/5.0'}),timeout=30))['chart']['result'][0]
            q=j['indicators']['quote'][0];a=j['indicators']['adjclose'][0]['adjclose'];t=np.array(j['timestamp'],float)
            x=np.column_stack([t//86400*86400]+[np.array(q[c],float) for c in('open','high','low','close','volume')]+[np.array(a,float)]);np.save(f,x[~np.isnan(x[:,1:5]).any(1)]);return 'ok'
        except Exception as e:
            if '404' in str(e) or 'timestamp' in str(e) or '400' in str(e): return 'none'
            time.sleep(2+4*k)
    return 'err'
with TP(6) as p: r=list(p.map(g,tk))
from collections import Counter;print(len(tk),Counter(r));print([a for a,b in zip(tk,r) if b!='ok'][:400])
