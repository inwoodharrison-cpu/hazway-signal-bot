"""Bounded private quote archive and same-provider closed-minute gap repair."""
import asyncio
import datetime as dt
import math
import sqlite3
import time
import uuid
from collections import deque
from contextlib import closing
import httpx

CAP=100000
QUEUE_CAP=4096
RETAIN=86400
BOOT=uuid.uuid4().hex
UTC=dt.timezone.utc

class Archive:
    def __init__(self,path):
        self.path=path
        self.queue=deque(maxlen=QUEUE_CAP)
        self.accepted=self.dropped=self.persisted=self.errors=0
        self.last_write=None
        self.state="waiting"
    def capture(self,quote,seq):
        # Synchronous bounded enqueue only; no disk/network access on the feed path.
        if len(self.queue)==QUEUE_CAP: self.dropped+=1
        self.queue.append((BOOT,int(seq),quote["timestamp"],quote["received_at"],quote["bid"],quote["ask"]))
        self.accepted+=1
    def flush(self,batch):
        with closing(sqlite3.connect(self.path,timeout=.25)) as con:
            with con:
                con.execute("PRAGMA busy_timeout=250")
                con.execute("CREATE TABLE IF NOT EXISTS ticks (boot TEXT, seq INTEGER, at REAL, received REAL, bid REAL, ask REAL, PRIMARY KEY(boot,seq))")
                con.execute("CREATE INDEX IF NOT EXISTS tick_at ON ticks(received)")
                con.executemany("INSERT OR IGNORE INTO ticks VALUES(?,?,?,?,?,?)",batch)
                con.execute("DELETE FROM ticks WHERE received<?",(time.time()-RETAIN,))
                con.execute("DELETE FROM ticks WHERE rowid IN (SELECT rowid FROM ticks ORDER BY received DESC,rowid DESC LIMIT -1 OFFSET ?)",(CAP,))
        return len(batch)
    async def run(self):
        while True:
            await asyncio.sleep(10)
            batch=[self.queue.popleft() for _ in range(min(1024,len(self.queue)))]
            if not batch: continue
            try:
                self.persisted+=await asyncio.to_thread(self.flush,batch)
                self.last_write=time.time(); self.state="recording"
            except Exception:
                self.errors+=1; self.dropped+=len(batch); self.state="archive unavailable"
    def status(self):
        return {"state":self.state,"received_this_boot":self.accepted,"persisted_this_boot":self.persisted,
                "queued":len(self.queue),"dropped_this_boot":self.dropped,"write_errors":self.errors,"last_write":self.last_write,
                "retention_max_rows":CAP,"retention_max_seconds":RETAIN,"source":"OANDA received bid/ask samples; not complete exchange ticks",
                "scope":"private local archive, no price export or signal authority"}

def gap_window(rows,now,trading_bar):
    by={b["time"] for b in rows if b.get("complete") and b["time"]+60<=now}
    if not by: return None
    end=min(max(by),int(now)//60*60-60)
    start=max(min(by),end-180*60)
    missing=[t for t in range(start,end,60) if trading_bar(t) and t not in by]
    if not missing: return None
    first=missing[0]; last=first
    for t in missing[1:]:
        if t!=last+60 or t-first>=59*60: break
        last=t
    return first,last+60

def merge_repair(broker,payload,window,now):
    """Parse only completed missing minutes from the requested authoritative interval."""
    from broker_feed import BrokerFeed
    # Independent parser instance: never clobber existing candle cache or freshness.
    scratch=BrokerFeed()
    if not scratch.ingest_history(1,payload,now): return 0
    existing={b["time"]:b for b in broker.history.get(1,[])}
    count=0
    for b in scratch.history[1]:
        t=b["time"]
        if window[0]<=t<window[1] and b["complete"] and t+60<=now and not existing.get(t,{}).get("complete"):
            existing[t]=b; count+=1
    if count: broker.history[1]=[existing[t] for t in sorted(existing)][-5000:]
    return count

REPAIR={"state":"waiting","attempts":0,"recovered_minutes":0,"last_attempt":None}
async def repair_loop(S):
    from broker_feed import HOSTS,clean_token
    import os
    token=clean_token(os.getenv("OANDA_PRACTICE_TOKEN") or os.getenv("OANDA_API_TOKEN") or "")
    while True:
        await asyncio.sleep(300)
        b=S.BROKER; stamp=time.time()
        if not token or b.environment is None or not S.agents.market_status()[0] or not b.snapshot(stamp)["fresh"]: continue
        window=gap_window(b.history.get(1,[]),stamp,S.agents.trading_bar)
        if not window: REPAIR["state"]="no recent closed-minute gaps"; continue
        REPAIR.update(state="checking OANDA gap",attempts=REPAIR["attempts"]+1,last_attempt=stamp)
        env=b.environment
        try:
            async with httpx.AsyncClient(timeout=10,headers={"Authorization":"Bearer "+token}) as c:
                r=await c.get(HOSTS[env][0]+"/instruments/XAU_USD/candles",params={"price":"M","granularity":"M1",
                    "from":dt.datetime.fromtimestamp(window[0],UTC).isoformat(),"to":dt.datetime.fromtimestamp(window[1],UTC).isoformat(),"includeFirst":"true"})
                r.raise_for_status()
                if b.environment!=env: continue
                n=merge_repair(b,r.json(),window,time.time())
                REPAIR.update(state="recovered real OANDA minutes" if n else "no completed replacement returned",recovered_minutes=REPAIR["recovered_minutes"]+n)
        except Exception as e:
            REPAIR["state"]="repair unavailable: "+type(e).__name__

def install(S):
    from fastapi.responses import JSONResponse
    archive=Archive(S.DB_PATH+".oanda-quote-audit.sqlite3")
    @S.app.on_event("startup")
    async def start():
        if S.SIGNAL_MODE!="paper": return
        S.BROKER.audit_capture=archive.capture
        S.app.state.quote_archive_task=asyncio.create_task(archive.run())
        S.app.state.history_repair_task=asyncio.create_task(repair_loop(S))
    @S.app.get("/api/desk/data-reliability")
    def status():
        n=S.agents.NEWS
        return JSONResponse({"quote_archive":archive.status(),"history_repair":dict(REPAIR),
            "calendar":{"source":n.get("calendar_source"),"at":n.get("calendar_at"),"valid":n.get("calendar_valid"),"providers":n.get("calendar_health")},
            "scope":"aggregate diagnostics only; no raw broker prices, no trading permissions"},headers={"Cache-Control":"no-store"})
