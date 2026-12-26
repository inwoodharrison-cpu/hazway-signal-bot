import json,os,time,urllib.request as u,numpy as np,threading
from concurrent.futures import ThreadPoolExecutor as TP
import csv
T=json.load(open('../kr/cik.json'));C={v['ticker']:v['cik_str'] for v in T.values()};tk=[f[:-4] for f in os.listdir('px')];os.makedirs('sec',exist_ok=True);lock=threading.Lock();last=[0]
def get(p):
    with lock:
        w=.13-(time.time()-last[0]); 
        if w>0: time.sleep(w)
        last[0]=time.time()
    return json.load(u.urlopen(u.Request('https://data.sec.gov/submissions/'+p,headers={'User-Agent':'Hazway research contact@example.com'}),timeout=30))
def one(s):
    f=f'sec/{s}.json';c=C.get(s.replace('.','-'))
    if os.path.exists(f): return 1
    if not c: return 0
    try:
        j=get(f'CIK{c:010d}.json');L=[j['filings']['recent']]+[get(x['name']) for x in j['filings'].get('files',[])];o=[]
        for r in L: o+=[r['acceptanceDateTime'][k] for k in range(len(r['form'])) if r['form'][k]=='8-K' and '2.02' in r['items'][k]]
        json.dump(sorted(o),open(f,'w'));return 1
    except Exception as e: return -1
with TP(4) as p: r=list(p.map(one,tk))
print(len(tk),{k:r.count(k) for k in set(r)})
