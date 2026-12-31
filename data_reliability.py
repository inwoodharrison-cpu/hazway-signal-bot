"""Bounded private quote archive and same-provider closed-minute gap repair."""
import asyncio
import datetime as dt
import math
import json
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
        self.last_error_type=None
        self.inflight=0
        self.state="waiting"
    def capture(self,quote,seq):
        # Synchronous bounded enqueue only; no disk/network access on the feed path.
        if len(self.queue)==QUEUE_CAP: self.dropped+=1
        self.queue.append((BOOT,int(seq),quote["timestamp"],quote["received_at"],quote["bid"],quote["ask"]))
        self.accepted+=1
    def flush(self,batch):
        with closing(sqlite3.connect(self.path,timeout=1.0)) as con:
            with con:
                con.execute("PRAGMA busy_timeout=1000")
                con.execute("CREATE TABLE IF NOT EXISTS ticks (boot TEXT, seq INTEGER, at REAL, received REAL, bid REAL, ask REAL, PRIMARY KEY(boot,seq))")
                con.execute("CREATE INDEX IF NOT EXISTS tick_at ON ticks(received)")
                con.executemany("INSERT OR IGNORE INTO ticks VALUES(?,?,?,?,?,?)",batch)
                con.execute("DELETE FROM ticks WHERE received<?",(time.time()-RETAIN,))
                con.execute("DELETE FROM ticks WHERE rowid IN (SELECT rowid FROM ticks ORDER BY received DESC,rowid DESC LIMIT -1 OFFSET ?)",(CAP,))
        return len(batch)
    async def drain_once(self):
        batch=[self.queue.popleft() for _ in range(min(1024,len(self.queue)))]
        if not batch: return
        self.inflight=len(batch)
        try:
            self.persisted+=await asyncio.to_thread(self.flush,batch)
            self.last_write=time.time(); self.state="recording"
        except Exception as e:
            self.errors+=1; self.last_error_type=type(e).__name__
            # Keep recent queued prices and retry failed writes on the next
            # cycle. Only discard the oldest samples if bounded storage fills.
            room=max(0,QUEUE_CAP-len(self.queue))
            retained=batch[-room:] if room else []
            self.queue.extendleft(reversed(retained))
            self.dropped+=len(batch)-len(retained)
            self.state="retrying archive write"
        finally:
            self.inflight=0
    async def run(self):
        while True:
            await asyncio.sleep(10)
            await self.drain_once()
    def status(self):
        return {"state":self.state,"received_this_boot":self.accepted,"persisted_this_boot":self.persisted,
                "queued":len(self.queue),"inflight":self.inflight,"last_error_type":self.last_error_type,"dropped_this_boot":self.dropped,"write_errors":self.errors,"last_write":self.last_write,
                "retention_max_rows":CAP,"retention_max_seconds":RETAIN,"source":"OANDA received bid/ask samples; not complete exchange ticks",
                "scope":"private local archive, no price export or signal authority"}

# Reuse the private, bounded quote store; do not export raw broker prices.
REPLAY_EXPIRY_GRACE=3600
REPLAY_BATCH=8
REPLAY_STATE={"state":"waiting","last_run":None,"resolved":0}
_REPLAY_CURSOR=0

def replay_cycle(S, archive, now=None):
    from desk_forward import (HORIZON, QUOTE_VERSION, sampled_quote_result,
                              quote_replay_schema, quote_replay_summary)
    global _REPLAY_CURSOR
    now=time.time() if now is None else now
    with closing(sqlite3.connect(archive.path,timeout=.25)) as quotes:
        if not quotes.execute("SELECT 1 FROM sqlite_master WHERE name='ticks'").fetchone(): return
        earliest,watermark=quotes.execute("SELECT MIN(received),MAX(received) FROM ticks").fetchone()
        if watermark is None: return
        with S.db() as con:
            quote_replay_schema(con)
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name='strategy_direct_cases'").fetchone(): return
            candidates=con.execute("""SELECT d.case_id,d.evidence FROM strategy_direct_cases d
                LEFT JOIN strategy_direct_quote_outcomes o ON o.case_id=d.case_id AND o.version=?
                WHERE o.case_id IS NULL AND d.confirmed_at>=? ORDER BY d.confirmed_at DESC LIMIT 200""",
                (QUOTE_VERSION,now-RETAIN-REPLAY_EXPIRY_GRACE)).fetchall()
        results=[]; eligible=[]
        for key,raw in candidates:
            try: case=json.loads(raw)
            except (TypeError,ValueError): continue
            proof=case.get("mandatory") or {}
            if not proof.get("verified") or not proof.get("risk_checks"): continue
            if not proof.get("structure_gate") and not proof.get("timeframe_review") and case.get("council") in (None,"pending","error","unavailable"): continue
            decision=proof.get("decision_at")
            if not isinstance(decision,(int,float)) or not math.isfinite(decision) or decision>watermark: continue
            eligible.append((key,case,decision))
        if eligible:
            # Rotate bounded work to prevent a still-open trade from starving
            # more recent candidates on a busy session.
            offset=_REPLAY_CURSOR%len(eligible)
            work=(eligible[offset:]+eligible[:offset])[:REPLAY_BATCH]
            _REPLAY_CURSOR=(offset+len(work))%len(eligible)
        else: work=[]
        for key,case,decision in work:
            # One consistent archive snapshot per case; release the read lock
            # between cases. Stream the already bounded archive instead of
            # permanently dropping the tail of busy sessions at 60,000 samples.
            with quotes:
                quotes.execute("BEGIN")
                first,last=quotes.execute("SELECT MIN(received),MAX(received) FROM ticks").fetchone()
                if first is None or last is None:
                    continue
                if decision<first:
                    result={"status":"outside_archive","samples":0,"observed_seconds":0}
                else:
                    with closing(quotes.execute("""SELECT boot,seq,at,received,bid,ask FROM ticks
                        WHERE received>=? AND received<=? ORDER BY received,rowid""",
                        (decision,min(last,decision+HORIZON+15)))) as rows:
                        result=sampled_quote_result(case.get("signal") or {},rows,decision,last)
                if result is not None: results.append((key,QUOTE_VERSION,json.dumps(result)))
        with S.db() as con:
            con.executemany("INSERT OR IGNORE INTO strategy_direct_quote_outcomes VALUES(?,?,?)",results)
            summary=quote_replay_summary(con)
        REPLAY_STATE.update(state="sampled quote research",last_run=now,resolved=summary["resolved"],
            statuses=summary["statuses"],archive_span_seconds=round(watermark-earliest,1),
            recent_eligible_before_batch=len(eligible),recent_batch_processed=len(work),
            legacy_outcomes=summary["legacy_outcomes"])

async def replay_loop(S, archive):
    while True:
        await asyncio.sleep(60)
        try:
            await asyncio.to_thread(replay_cycle,S,archive)
        except Exception as e:
            REPLAY_STATE.update(state="research unavailable: "+type(e).__name__)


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
        if window[0]<=t<window[1] and b["complete"] and t+60<=now and t not in getattr(broker,"history_pending",{}).get(1,{}) and not existing.get(t,{}).get("complete"):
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
        from scanner.worker_supervisor import start as continuous_start
        enabled=lambda:S.SIGNAL_MODE=="paper"
        continuous_start(S,"quote_archive_task",archive.run,enabled)
        continuous_start(S,"history_repair_task",lambda:repair_loop(S),enabled)
        continuous_start(S,"quote_replay_task",lambda:replay_loop(S,archive),enabled)
    @S.app.get("/api/desk/data-reliability")
    def status():
        n=S.agents.NEWS
        return JSONResponse({"quote_archive":archive.status(),"history_repair":dict(REPAIR),"quote_replay":dict(REPLAY_STATE),
            "calendar":{"source":n.get("calendar_source"),"at":n.get("calendar_at"),"valid":n.get("calendar_valid"),"providers":n.get("calendar_health")},
            "history_integrity":{"conflicting_completed_observations":getattr(S.BROKER,"history_conflict_count",0),
                "pending_timeframes":{str(k):len(v) for k,v in getattr(S.BROKER,"history_pending",{}).items() if v},
                "scope":"Conflicts withheld until matching completed provider observations; no raw prices."},
            "scope":"aggregate diagnostics only; no raw broker prices, no trading permissions"},headers={"Cache-Control":"no-store"})
