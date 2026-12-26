import re,json,urllib.request as u,urllib.parse as q,time
from concurrent.futures import ThreadPoolExecutor as TP
src=open('abroad.py').read();M=eval(src[src.index("M={")+2:src.index("\ndef g(s)")])
K={'UK':'UK','Germany':'DE','France, Netherlands, Spain, Italy':'EU','Japan':'JP'}
def g(s):
    for k in range(3):
        try:
            j=json.load(u.urlopen(u.Request(f'https://query1.finance.yahoo.com/v8/finance/chart/{q.quote(s)}?range=5d&interval=1d',headers={'User-Agent':'Mozilla/5.0'}),timeout=30))['chart']['result'][0];return j['meta'].get('longName') or j['meta'].get('shortName') or s,(j.get('timestamp') or [0])[-1],j['meta'].get('currency')
        except Exception as e:
            if '404' in str(e): return None
            time.sleep(2)
out={}
for nm,(ix,tk,suf) in M.items():
    with TP(5) as p: r=list(p.map(g,[t+suf for t in tk]))
    good=[[t+suf,re.sub(r',? (plc|PLC|p\.l\.c\.|AG|SE|S\.A\.|SA|N\.V\.|NV|S\.p\.A\.|SpA|Corporation|Co\., Ltd\.|Ltd\.?|Limited|Inc\.?|Aktiengesellschaft|Société anonyme|KGaA|& Co)\b\.?.*$','',x[0])] for t,x in zip(tk,r) if x and x[1]>1797800000]
    out[K[nm]]={'index':ix,'list':good};print(nm,len(tk),len(good),'dropped',[t for t,x in zip(tk,r) if not(x and x[1]>1797800000)],{x[2] for x in r if x},good[:4])
json.dump(out,open('/home/claude/hazway-signal-bot/scanner/shares_world.json','w'),separators=(',',':'),ensure_ascii=False)
