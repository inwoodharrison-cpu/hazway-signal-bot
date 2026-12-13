"""Run an isolated 3D Desk preview on localhost with synthetic data and no bot workers."""
import json
import math
import mimetypes
import random
import re
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

BASE = Path(__file__).resolve().parents[1]
STATIC = BASE / "static"
NAMES = dict(re.findall(r'"(\w+)":\s*\{"name":\s*"([^"]+)"', (BASE/'server.py').read_text().split('AGENTS = {')[1].split('\n}')[0]))
FEEDS = {
    'listener': ('running', "Scanning three setups on M5", "Checked the latest XAUUSD candle", "No confirmed break of the London high"),
    'analyst': ('ok', "BUY now would score 5/10, a SELL 3/10", "No volume confirmation", "Scored the M15 breakout"),
    'risk': ('ok', "Daily risk budget available", "Spread inside limit", "No active news lockout"),
    'regime': ('ok', "Moderate uptrend on H1", "ATR back inside normal range", "Measured M15 volatility"),
    'head': ('idle', "Waiting for a confirmed setup", "Council on standby", "Rejected a weak breakout"),
    'notifier': ('idle', "No message queued", "Demo mode active", "Telegram disabled in preview"),
    'manager': ('idle', "No open calls to manage", "Review complete", "Read the paper account"),
    'structure': ('running', "Checking the M15 higher low", "Higher high confirmed on M5", "H1 trend holds above London open"),
    'liquidity': ('ok', "Equal highs near 3,734.20", "Asia high tested twice", "No downside sweep"),
    'smc': ('ok', "Fresh H1 demand zone", "One gap remains open", "M15 supply zone retested"),
    'atlas': ('ok', "Mapped 9 key levels", "London range updated", "Added weekly midpoint"),
    'news': ('ok', "No high impact release imminent", "Calendar synchronized", "Read the latest headlines"),
    'macro': ('ok', "Dollar and yields easing", "DXY below resistance", "Reviewed four inverse markets"),
    'etf': ('ok', "GLD and IAU flows steady", "Refreshed holdings", "No outsized volume print"),
    'tide': ('ok', "Funds remain net long", "Weekly positions compared", "CFTC report reviewed"),
    'crowd': ('ok', "Retail positioning 43% long", "Sentiment inside normal range", "Positioning refreshed"),
    'copy': ('idle', "Watching two channels", "No verified call", "Cross-checked the last entry"),
    'researcher': ('running', "Testing London range breakouts", "Ranked 12 variants", "Updated strategy table"),
    'optimizer': ('running', "Comparing stop distances", "Swept M15 lookbacks", "Built a new parameter grid"),
    'vault': ('ok', "One-year validation complete", "Checked unseen data", "Reviewed monthly drawdown"),
    'archive': ('idle', "Journal up to date", "Checked closed calls", "No outstanding results"),
    'coach': ('idle', "Waiting for weekly close", "Summarized the last session", "Reviewed setup quality"),
    'health': ('ok', "All demo feeds responding", "Heartbeat check complete", "Storage checks passed"),
    'doctor': ('idle', "No repairs required", "Verified price timestamps", "Checked agent health"),
}
assert len(NAMES) == 24 and NAMES.keys() == FEEDS.keys()
MARKET = {"open": True, "note": "Demo data only"}
BIAS = {"bias": "BULLISH", "parts": [{"name":"Structure","bias":"BULLISH"},{"name":"Macro","bias":"BULLISH"}]}
INVERSE = [('dxy', 'Dollar index', 98.4), ('us10y','US 10Y',4.25), ('jpy','USDJPY',153.16), ('chf','USDCHF',0.91)]
def stamp(t):
    return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='seconds')

# A prior meeting stays at the same timestamp while the preview is open.
COUNCIL = dict(sim=True, t=stamp(time.time()-600), side='BUY', entry=3728.80,
               sl=3722.40, tp1=3735.20, tp2=3744.80, strat='M15 pullback', tf='15', regime='TRENDING',
               verdict='WAIT', support=71, risk_pct=0,
               headline='WAIT · 71% support · 5 for, 3 against · Watch for a close above the Asia high.',
               votes=[dict(agent=k,dir=d,conf=c,reason=r,veto=False) for k,d,c,r in [
                   ('risk','NEUTRAL',0,'64 pip stop is inside the 80 pip limit'),
                   ('news','NEUTRAL',0,'No releases due in the next hour'),
                   ('structure','BUY',85,'Higher lows on H1, M15 and M5'),
                   ('liquidity','SELL',70,'Asia high swept and rejected'),
                   ('smc','SELL',65,'Entry sits under an unfilled supply gap'),
                   ('atlas','SELL',55,'Resistance close to entry limits upside'),
                   ('macro','BUY',70,'Dollar and yields both easing'),
                   ('etf','NEUTRAL',0,'GLD holdings unchanged'),
                   ('tide','NEUTRAL',0,'No extreme fund positioning'),
                   ('crowd','NEUTRAL',0,'Retail is 43% long and still balanced'),
                   ('researcher','BUY',64,'Pullback held in 60% of recent cases'),
                   ('vault','BUY',60,'Passed one-year validation'),
                   ('copy','NEUTRAL',0,'No verified trade on the same side'),
                   ('analyst','NEUTRAL',0,'Checklist score of 5 out of 10'),
                   ('regime','BUY',60,'Orderly H1 trend favors a pullback'),
               ]])

def state():
    now = int(time.time())
    agents, logs, events = {}, {}, []
    for i, (key, (status,*notes)) in enumerate(FEEDS.items()):
        cadence = (8+i%3*3) if status == "running" else 90+i*3
        tick = (now+i*4)//cadence
        last = tick*cadence-i*4
        if status == 'running':
            notes[0] += ' · pass ' + str(1+tick%99)
        logs[key] = [dict(t=stamp(last-120*j), note=note, status=status if j==0 else 'ok', n=1) for j,note in enumerate(notes)]
        agents[key] = dict(name=NAMES[key],status=status,last=stamp(last),note=notes[0])
        events.append(dict(agent=key,**logs[key][0]))
    events.sort(key=lambda e:e['t'],reverse=True)
    strategies = ["London breakout", "Opening range", "M15 pullback"]
    return dict(preview=True, agents=agents, agent_log=logs, events=events, chat=events, signals=[], councils=[COUNCIL], waiting=[],
                bias=BIAS, market=MARKET, server_time=stamp(now), stats={'total':0}, record={}, news={'bias':'NEUTRAL'},
                paper=dict(balance=10000,pnl=0,pct=0,today=0,week=0,max_dd_pct=0,trades=[]),
                leaderboard=dict(session='London',by_session={'London':strategies},rows=[]),
                intel=dict(crowd=dict(long_pct=43), structure=dict(bias='BULLISH'), macro=dict(bias='BULLISH',why=FEEDS['macro'][1],
                 markets=[dict(key=k,name=n,last=p,chg_4h_pct=-.18,corr_gold=-.61,level_state='Below resistance',inverse_now=True,for_gold='BULLISH') for k,n,p in INVERSE])))

def chart(tf,price=3729.24):
    now = int(time.time())
    end = now - now % (tf*60)
    rng = random.Random(tf*31+int(price))
    bars = []
    close = price + math.sin(now/10)*price*.00014
    for i in range(360):
        start = close - rng.gauss(.018,.92)*price*.00025
        bars.append(dict(time=end-i*tf*60, open=round(start,4), close=round(close,4),
                         high=round(max(start,close)+rng.random()*price*.00022,4),
                         low=round(min(start,close)-rng.random()*price*.00022,4)))
        close = start
    return dict(ok=True, preview=True, candles=bars[::-1], markers=[],zones=[],levels=[
      dict(price=round(price*(1+j*.0006),4),name=n,side=('R' if j>0 else 'S'))
      for j,n in [(4,'Week high'),(2,'Day high'),(1,'Asia high'),(-1,'London open'),(-2,'Day low'),(-4,'Week low')]])

class Demo(BaseHTTPRequestHandler):
    def send(self, data, mime='application/json'):
        if not isinstance(data,bytes):
            data=json.dumps(data).encode()
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self' data: blob:; script-src 'self' 'unsafe-inline' blob:; style-src 'self' 'unsafe-inline'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):
            pass
    def do_GET(self):
        u = urlsplit(self.path)
        p = u.path
        if p in ('/', '/desk.html','/desk'):
            page=(BASE/'desk.html').read_text()
            page=re.sub(r'<link[^>]+https://fonts[^>]+>', '',page)
            page=page.replace('HAZWAY DESK · Reactor','DEMO · HAZWAY DESK').replace('LIVE CHART','DEMO CHART').replace('HAZWAY DESK · ONLINE','HAZWAY DESK · DEMO')
            return self.send(page.encode(),'text/html; charset=utf-8')
        if p == '/static/hz.js':
            js=(STATIC/'hz.js').read_text().replace('LIVE CONTROL ROOM','DEMO DATA').replace('● LIVE','● DEMO').replace('href="/os"','href="/"').replace('>OS<small>STRATEGY ENGINE','>DEMO<small>PREVIEW ONLY')
            return self.send(js.encode(),'application/javascript; charset=utf-8')
        if p == '/static/lwc.js':
            p = '/static/lightweight-charts.js'
        if p.startswith('/static/'):
            asset = (STATIC/p[8:]).resolve()
            if asset.is_relative_to(STATIC) and asset.is_file():
                return self.send(asset.read_bytes(),mimetypes.guess_type(asset)[0] or 'application/octet-stream')
        if p == '/api/state':
            return self.send(state())
        if p == '/api/chart':
            tf = parse_qs(u.query).get('tf',['5'])[0]
            return self.send(chart(int(tf) if tf in ['1','5','15','60','240'] else 5))
        if p == '/api/history':
            return self.send(dict(ok=True,done=True,candles=[]))
        if p == '/api/markets':
            return self.send(dict(markets=[dict(key=k,name=n,**chart(60,price)) for k,n,price in INVERSE]))
        if p == '/api/pulse':
            return self.send(dict(preview=True,bias=BIAS,market=MARKET))
        if p == '/api/replay/days':
            return self.send(dict(days=[]))
        if p == '/favicon.ico':
            return self.send(b'','image/x-icon')
        self.send_error(404)
    def log_message(self,*args):
        pass

if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1',3000),Demo).serve_forever()
