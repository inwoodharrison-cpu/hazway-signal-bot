"""Historical scanner paper replay; no broker orders or synthetic fills.
Closed native OANDA candles and their bid/ask sides, not historical ticks.
The historical calendar and independent Signal Bot decision ledger are absent.
"""
import asyncio
from bisect import bisect_right
import datetime as dt
import gzip
import json
import math
import os
import re
import sqlite3
import tempfile
import time
import types

import httpx

from . import book as B
from . import history as H
from . import universe as U
from .sources import _iso

STEP, FRAME = 900, 1800
VERSION = "scanner-paper-replay-v3"


def at(m, t, step=STEP):
    """Only completed native candles; never re-date an old closing quote."""
    x = U.Market(m.sym, m.group, m.source, m.code, m.name, m.currencies, m.badge, m.digits)
    tf0=step//60
    for tf, rows in m.bars.items():
        k=bisect_right(rows,t-tf*60,key=lambda r:r[0])
        x.bars[tf]=rows[max(0,k-(3500 if tf==5 and m.sym=="XAUUSD" else 400)):k]
    sides=getattr(m,"execution",{}).get(tf0,{})
    stamp=t-step
    exact=sides.get(stamp)
    if exact and x.bars.get(tf0) and x.bars[tf0][-1][0]==stamp:
        bid,ask=exact[0][4],exact[1][4]
        x.quote={"bid":bid,"ask":ask,"mid":(bid+ask)/2,"ts":t,"tradeable":True,"historical":True}
        x.replay_bars={"BUY":[exact[0]],"SELL":[exact[1]]}
        x.replay_step=step
    return x


def missing_open_prices(db, snapshots):
    return sorted({t["sym"] for t in B.rows(db,"SELECT sym FROM scanner_paper WHERE status='OPEN'")
                   if not getattr(snapshots.get(t["sym"]),"quote",None)})


def run(day, markets, lab=None, progress=lambda p: None, note="", gold_only=False):
    """Research with the current scanner rules, not historical actual or Auto fills."""
    from . import service as V
    if B.rules()["live"]: raise RuntimeError("paper mode required for replay")
    start=int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()); end=start+86400
    step=300 if gold_only else STEP
    f=tempfile.NamedTemporaryFile(suffix=".db",delete=False).name
    def db():
        c=sqlite3.connect(f); c.row_factory=sqlite3.Row; return c
    try:
        with db() as con:
            con.execute("CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT)")
            con.execute("CREATE TABLE signals(id INTEGER PRIMARY KEY,received TEXT,symbol TEXT,side TEXT,entry REAL,sl REAL,tp1 REAL,tp2 REAL,score REAL,setup TEXT,status TEXT,upd_bar INTEGER,r_out REAL)")
            if gold_only: con.execute("INSERT INTO settings VALUES('scanner_gold_mode','1')")
        sc=V.Scanner(types.SimpleNamespace(db=db,agents=types.SimpleNamespace(NEWS={}),TG_TOKEN="",TG_CHAT=""))
        if lab is not None: sc.lab.data=lab
        sc.auto=False
        sc.src.mode,sc.src.status,frames="oanda",{"oanda":"historical replay"},[]
        sc.bridge=None
        t=start; gap=None; after=start
        while t<end:
            snapshots={s:at(m,t,step) for s,m in markets.items()}
            missing=missing_open_prices(db,snapshots)
            if missing:
                gap={"at":t,"symbols":missing}; break
            sc.src.markets={s:m for s,m in snapshots.items() if m.quote}
            # This is deliberately a technical counterfactual; no historical news claimed.
            sc.compute(t,{"calendar_valid":True,"calendar_at":dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat()})
            # Never approve, send, or mark a waiting broker idea filled.
            if (t-start)%FRAME==0 or t+step>=end: frames.append({"t":t,"data":sc.view(True,t)})
            after=t
            progress((t-start)/86400*.95); t+=step
        last=max((m.bars[step//60][-1][0]+step for m in markets.values() if m.bars.get(step//60)),default=after)
        while gap is None and t<=last and B.rows(db,"SELECT 1 FROM scanner_paper WHERE status='OPEN' LIMIT 1"):
            sc.src.markets={s:at(m,t,step) for s,m in markets.items()}
            missing=missing_open_prices(db,sc.src.markets)
            if missing:
                gap={"at":t,"symbols":missing}; break
            sc.mark_paper(t)  # includes the existing rule exits; no new entries
            after=t; t+=step
        rows=[[int(x["opened"]),int(x["closed"]) if x["closed"] else None,x["sym"],1 if x["side"]=="BUY" else -1,x["setup"],float(f"{x['entry']:.6g}"),float(f"{x['exit']:.6g}") if x["exit"] else None,
               round(x["r"] if x["r"] is not None else x["live_r"] or 0,2),x["status"],0] for x in B.rows(db,"SELECT * FROM scanner_paper ORDER BY opened,id")]
        if gap: note+=" Replay stopped at an open trade's missing price interval; unresolved trades are not counted."
        return {"version":VERSION,"gold_only":gold_only,"date":day,"label":dt.date.fromisoformat(day).strftime("%A %-d %B %Y"),"note":note,"markets":len(markets),"frames":frames,"trades":rows,"total_r":0,
                "paper_r":round(sum(x[7] for x in rows if x[1] is not None),2),"open_at_end":sum(x[1] is None for x in rows),"after":after,"data_gap":gap,"step_seconds":step,"auto_fills_simulated":False}
    finally:
        try: os.unlink(f)
        except OSError: pass


def day_of(v):
    """A checked date, or None."""
    try:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", str(v or "")): return None
        d = dt.date.fromisoformat(str(v))
        return str(d) if dt.date(2019, 1, 1) <= d < dt.datetime.now(dt.timezone.utc).date() else None
    except ValueError: return None


def merge_candles(rows, sides, conflicts, payload, *, step=None, start=None, end=None):
    """Retain identical repeats, but quarantine conflicting completed observations.

    Keep the conflict set across pages so a later repeat cannot resurrect a gap.
    Bounds describe the requested full interval (not each individual page).
    """
    for x in (payload or {}).get("candles",[]):
        try:
            if x.get("complete") is not True: continue
            vals=[tuple(float(x[s][k]) for k in "ohlc") for s in ("mid","bid","ask")]
            if not all(all(math.isfinite(z) and z>0 for z in v) and v[2]<=min(v[0],v[3])<=max(v[0],v[3])<=v[1] for v in vals): continue
            m,b,a=vals; raw=_iso(x["time"]); vol=float(x.get("volume") or 0)
            if not math.isfinite(raw) or raw%1: continue
            t=int(raw)
            if (step is not None and t%step) or (start is not None and t<start) or (end is not None and t+(step or 0)>end): continue
            if not math.isfinite(vol) or vol<0 or not b[3]<a[3] or not b[0]<=a[0] or t in conflicts: continue
            row=(t,*m,vol); pair=((t,*b,vol),(t,*a,vol))
            if t in rows and (rows[t]!=row or sides[t]!=pair):
                conflicts.add(t); rows.pop(t,None); sides.pop(t,None)
                continue
            rows[t]=row; sides[t]=pair
        except (KeyError,TypeError,ValueError,OverflowError): continue


def candles(payload):
    """Require actual midpoint and both executable sides; reject invalid/conflicting bars."""
    rows,sides={},{}
    merge_candles(rows,sides,set(),payload)
    return [rows[t] for t in sorted(rows)],sides


class Desk:
    """One replay at a time, in the background. The last ten finished ones are kept."""
    def __init__(self, sc): self.sc, self.job = sc, None

    def saved(self, day):
        got=B.rows(self.sc.S.db,"SELECT data FROM scanner_replays WHERE date=?",(day,))
        if not got: return None
        try:
            raw=gzip.decompress(got[0]["data"]); data=json.loads(raw)
            return raw if data.get("version")==VERSION and data.get("gold_only")==bool(self.sc.gold_mode) else None
        except (OSError,ValueError,TypeError): return None

    def status(self, day):
        if not day: return json.dumps({"state": "failed", "progress": 0, "message": "Pick a day from 1 January 2019 up to yesterday."}).encode()
        done, j = self.saved(day), self.job
        if done: return b'{"state":"ready","progress":1,"message":"","data":' + done + b"}"
        if j and j["day"] == day: return json.dumps({k: j[k] for k in ("state", "progress", "message")}).encode()
        return b'{"state":"none","progress":0,"message":""}'

    def start(self, day):
        if not day: return False, "Pick a day from 1 January 2019 up to yesterday."
        if self.saved(day): return True, "Ready."
        if self.job and self.job["state"] == "running": return self.job["day"] == day, "Already building " + self.job["day"] + "."
        cfg = self.sc.src.oanda_cfg() if self.sc.src.mode == "oanda" else None
        if not cfg: return False, "Replays need the OANDA price feed, and it isn't connected."
        self.job = {"day": day, "gold_only":bool(self.sc.gold_mode), "state": "running", "progress": 0, "message": "Downloading closed OANDA prices"}
        self.job["task"] = asyncio.get_running_loop().create_task(self.build(self.job, cfg, [m for m in self.sc.src.markets.values() if m.source == "oanda" and (not self.job["gold_only"] or m.sym=="XAUUSD")]))
        return True, "Started. It takes a few minutes."

    async def build(self, job, cfg, live):
        try:
            t0 = dt.datetime.fromisoformat(job["day"]).replace(tzinfo=dt.timezone.utc).timestamp(); ms = {}
            async with httpx.AsyncClient(timeout=30) as client:
                async def get(m, gran, a, b):
                    rows, sides, conflicts, step, t = {}, {}, set(), {"M5":300,"M15":900,"H1":3600,"H4":14400,"D":86400}[gran], a
                    while t < b:
                        r=await client.get(f"{cfg[0]}/instruments/{m.code}/candles",headers={"Authorization":"Bearer "+cfg[1]},
                            params={"price":"MBA","granularity":gran,"from":str(int(t)),"to":str(int(min(b,t+4900*step))),"alignmentTimezone":"UTC","dailyAlignment":0})
                        r.raise_for_status(); merge_candles(rows,sides,conflicts,r.json(),step=step,start=a,end=b); t+=4900*step
                        await asyncio.sleep(.05)
                    return [rows[t] for t in sorted(rows)],sides
                for k,m in enumerate(live):
                    job["progress"]=round(.5*k/max(1,len(live)),3); end=min(time.time()-60,t0+9*86400)
                    try:
                        bars={}; execution={}
                        for tf,gran,days in ((15,"M15",9),(60,"H1",60),(240,"H4",100),(1440,"D",560)):
                            bars[tf],execution[tf]=await get(m,gran,t0-days*86400,end)
                        if job["gold_only"]:
                            bars[5],execution[5]=await get(m,"M5",t0-14*86400,end)
                    except httpx.HTTPError: continue
                    if any(len(bars[tf])<n for tf,n in ((15,100),(60,120),(240,120),(1440,220))): continue
                    if job["gold_only"] and len(bars.get(5,[]))<400: continue
                    x=U.Market(m.sym,m.group,m.source,m.code,m.name,m.currencies,m.badge,m.digits)
                    x.bars=bars; x.execution=execution; ms[m.sym]=x
            if (job["gold_only"] and "XAUUSD" not in ms) or (not job["gold_only"] and len(ms)<10):
                raise RuntimeError("insufficient native OANDA history for this replay")
            job["message"]="Replaying paper setups"
            def tick(p): job["progress"]=round(.5+p/2,3)
            lab,why=H.picks_on(t0,self.sc.lab.data)
            note=f"Paper-only technical replay of {len(ms)} OANDA market(s), using current scanner rules and {'5' if job['gold_only'] else '15'}-minute closing quotes and executable-side candles. {why} No historical news, actual tick sequence, independent Signal Bot calls, or MT5 fills; never evidence of Auto execution."
            data=await asyncio.to_thread(lambda:json.dumps(run(job["day"],ms,lab,tick,note,job["gold_only"]),separators=(",",":")).encode())
            with self.sc.S.db() as con:
                con.execute("INSERT OR REPLACE INTO scanner_replays VALUES(?,?,?)", (job["day"], time.time(), gzip.compress(data, 6)))
                con.execute("DELETE FROM scanner_replays WHERE date NOT IN (SELECT date FROM scanner_replays ORDER BY made DESC LIMIT 10)")
            job.update(state="ready", progress=1)
        except Exception as exc:
            job.update(state="failed", message="That day couldn't be replayed: " + (str(exc)[:100] if isinstance(exc, RuntimeError) else type(exc).__name__))

