"""Hazway native paper-only training records. No calls to live publication or settings writes."""
import datetime as dt
import json
import time
import asyncio
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo
from desk_accountability import ROLES, calendar_block
from desk_forward import VERSION as FORWARD_VERSION, metrics

NY=ZoneInfo("America/New_York")
UK=ZoneInfo("Europe/London")
VERSION="training-centre-v1"

def bounds(day):
    d=dt.date.fromisoformat(day)
    return (int(dt.datetime.combine(d-dt.timedelta(days=1),dt.time(18),NY).timestamp()),
            int(dt.datetime.combine(d,dt.time(17),NY).timestamp()))

def current_day():
    now=dt.datetime.now(NY)
    day=now.date()+dt.timedelta(days=1) if now.hour>=18 else now.date()
    while day.weekday()>=5: day+=dt.timedelta(days=1)
    return day.isoformat()

def latest_day():
    d=dt.datetime.now(NY)
    day=d.date() if d.hour>=17 else d.date()-dt.timedelta(days=1)
    while day.weekday()>=5: day-=dt.timedelta(days=1)
    return day.isoformat()

def schema(con):
    con.execute("CREATE TABLE IF NOT EXISTS training_days(day TEXT PRIMARY KEY, report TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS training_briefings(day TEXT PRIMARY KEY, briefing TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS training_attempts(day TEXT PRIMARY KEY, started REAL NOT NULL, state TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS training_scan_audit(at REAL PRIMARY KEY, evidence TEXT NOT NULL)")

def readiness(S):
    from desk_accountability import age_of
    now=time.time(); quote=S.shared_quote(); roster=S.desk_roster()
    st=S.agents.get_settings(S)
    scan=S.agents.SCAN_TIMING.get("last") or {}
    age=age_of(scan.get("at"),now)
    calendar=calendar_block(S.agents.NEWS,now)
    market,why=S.agents.market_status()
    checks=[
      {"name":"Market","ok":market,"detail":why or "Market hours open"},
      {"name":"Live spot","ok":quote.get("status")=="STREAMING" and quote.get("streaming") is True and (quote.get("age_s") if quote.get("age_s") is not None else 999)<=15,"detail":quote.get("status","Unknown")},
      {"name":"Confirmed scanner","ok":age is not None and age<=180,"detail":f"Last scan age {age:.1f}s" if age is not None else "Not measured"},
      {"name":"Calendar","ok":calendar is None,"detail":calendar or "Calendar gate clear"},
      {"name":"Telegram","ok":(roster["roles"]["notifier"].get("evidence") or {}).get("state")=="connection verified","detail":"Connection health, not proof of alert delivery"},
      {"name":"Strong signal policy","ok":st["min_score"]>=8,"detail":f"Quant floor {st['min_score']}/10; council and risk gates unchanged"},
      {"name":"Workers","ok":all(x["worker_state"]=="running" for x in roster["roles"].values()),"detail":"Worker task state; not proof of profitable decisions"}
    ]
    return {"at":now,"checks":checks,"ready":all(x["ok"] for x in checks),"scope":"Operational readiness, not a trade recommendation","roles":roster["roles"]}

def freeze_briefing(S,day):
    # Record the real configuration at capture time, never claim a retroactive freeze.
    with S.db() as con:
        schema(con)
        if con.execute("SELECT 1 FROM training_briefings WHERE day=?",(day,)).fetchone(): return
    st=S.agents.get_settings(S); at=time.time(); start,end=bounds(day)
    data={"day":day,"captured_at":at,"before_session":at<=start,"settings":{k:st.get(k) for k in ("by_session","entry_mode","dropped","min_score","max_per_day")},
          "max_stop_pips":S.MAX_SL_PIPS,"readiness":readiness(S),"scope":"Configuration snapshot; live changes are not disabled by this record"}
    with S.db() as con:
        schema(con); con.execute("INSERT OR IGNORE INTO training_briefings VALUES(?,?)",(day,json.dumps(data,default=str)))

def record_scan(S,at,report):
    """Called after the live decision pipeline. Missing rows mean missing evidence."""
    with S.db() as con:
        schema(con)
        con.execute("INSERT OR IGNORE INTO training_scan_audit VALUES(?,?)",(at,json.dumps(report,default=str)))
        con.execute("DELETE FROM training_scan_audit WHERE at<?",(time.time()-35*86400,))

def cohort(S,day):
    start,end=bounds(day); groups=defaultdict(list); votes=defaultdict(list); rejected=Counter(); cases=[]
    with S.db() as con:
        exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone()
        forward=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_forward'").fetchone()
        if exists:
            for cid,raw,selection in con.execute("SELECT case_id,evidence,selection FROM desk_cases WHERE confirmed_at>=? AND confirmed_at<?",(start,end)):
                d=json.loads(raw); result=None
                if forward:
                    row=con.execute("SELECT result FROM desk_forward WHERE case_id=? AND version=? AND variant='original'",(cid,FORWARD_VERSION)).fetchone()
                    if row: result=json.loads(row[0])
                r=result or {"status":"pending_or_not_graded"}
                cases.append({"id":cid,"strategy":d.get("strategy"),"time":d.get("confirmed_at"),"score":d.get("score"),"decision":d.get("decision"),"selection":selection,"signal":d.get("signal"),"result":r})
                groups["all_reviewed"].append(r); groups["strategy:"+str(d.get("strategy"))].append(r)
                import strategies as SG
                groups["session:"+SG.session_of(d["confirmed_at"])].append(r)
                if d.get("decision")=="TAKE":
                    for n in (8,9,10):
                        if d.get("score",0)>=n: groups["score_"+str(n)].append(r)
                else: rejected[str(d.get("decision"))]+=1
                if "R" in r:
                    for v in d.get("votes",[]):
                        if v.get("dir") not in ("BUY","SELL") or v.get("veto"): continue
                        agree=v["dir"]==d["signal"]["side"]
                        votes[v["agent"]].append((r["R"] if agree else -r["R"],agree))
        audit=[{"at":r[0],**json.loads(r[1])} for r in con.execute("SELECT at,evidence FROM training_scan_audit WHERE at>=? AND at<? ORDER BY at",(start,end))] if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='training_scan_audit'").fetchone() else []
    role_rows={}
    for k,(dept,job,loop,ttl) in ROLES.items():
        a=votes[k]
        role_rows[k]={"department":dept,"job":job,"resolved_votes":len(a),"signed_R_per_vote":round(sum(x[0] for x in a)/len(a),4) if a else None,
                      "assessment":"directional vote diagnostic; not causal performance" if a else "No resolved directional vote evidence"}
    for k in ("all_reviewed","score_8","score_9","score_10"): groups.setdefault(k,[])
    return {"cases":cases,"scan_audit":{"scans_recorded":len(audit),"timing_rejections":sum(len(x.get("rejected",[])) for x in audit),"recent":audit[-150:]},"groups":{k:metrics(v) for k,v in groups.items()},"roles":role_rows,"rejections":dict(rejected),"scope":"Actual recorded council cases; excludes undetected or pre-council timing-rejected setups. Candidate outcomes overlap and are not portfolio P&L."}

def stored(S):
    with S.db() as con:
        schema(con)
        reports=[json.loads(r[0]) for r in con.execute("SELECT report FROM training_days ORDER BY day DESC LIMIT 14")]
        briefings=[json.loads(r[0]) for r in con.execute("SELECT briefing FROM training_briefings ORDER BY day DESC LIMIT 7")]
        attempts=[dict(r) for r in con.execute("SELECT * FROM training_attempts ORDER BY day DESC LIMIT 7")]
    return {"version":VERSION,"reports":reports,"briefings":briefings,"attempts":attempts,"readiness":readiness(S),"current_cohort":cohort(S,current_day())}

async def run_day(S,day):
    from sweep_displacement import report
    from strong_policy import closed_minutes
    start,end=bounds(day)
    if time.time()<end: return
    with S.db() as con:
        schema(con)
        # Claim once, preventing multiple workers/restarts from starting the same expensive run.
        claim=con.execute("INSERT OR IGNORE INTO training_attempts VALUES(?,?,?)",(day,time.time(),"running"))
        if not claim.rowcount: return
    try:
        data=await S._history(dt.datetime.fromtimestamp(start-4*3600,dt.timezone.utc),dt.datetime.fromtimestamp(end,dt.timezone.utc),1)
        data=closed_minutes(data,end)
        actual={x["time"] for x in data if start<=x["time"]<end}
        expected=set(range(start,end,60))
        missing=len(expected-actual)
        result=await asyncio.to_thread(report,data,start,end) if len(actual)>0 else None
        record={"day":day,"created_at":time.time(),"version":VERSION,"state":"complete" if not missing and result else "partial",
                "source":"Dukascopy XAU/USD historical candles","coverage":{"expected_minutes":len(expected),"received_minutes":len(actual),"missing_minutes":missing},
                "research":result,"cohort":cohort(S,day),
                "limitations":["Research detector only, not a full live strategy replay.","Fixed illustrative execution cost; no broker fills.","Historical news, macro and point-in-time strategy selection not reconstructed.","Unresolved positions and missing data excluded from resolved outcomes."],
                "debrief":["Compare early rejection vs displacement only on independent samples.","Investigate rejected candidates with actual fill evidence.","Do not promote strategy changes based on a single session."]}
    except Exception as e:
        record={"day":day,"created_at":time.time(),"version":VERSION,"state":"blocked","error":str(e)[:180],"cohort":cohort(S,day)}
    with S.db() as con:
        schema(con); con.execute("INSERT OR REPLACE INTO training_days VALUES(?,?)",(day,json.dumps(record,allow_nan=False,default=str)))
        con.execute("UPDATE training_attempts SET state=? WHERE day=?",(record["state"],day))
    print("TRAINING_DAY",day,record["state"],flush=True)

async def loop(S):
    await asyncio.sleep(30)
    while True:
        try:
            now=dt.datetime.now(NY)
            day=now.date()+dt.timedelta(days=1) if now.hour>=17 else now.date()
            while day.weekday()>=5: day+=dt.timedelta(days=1)
            await asyncio.to_thread(freeze_briefing,S,day.isoformat())
            uk=dt.datetime.now(UK)
            if uk.hour==23 and uk.minute>=30:
                await run_day(S,latest_day())
        except Exception as e:
            print("TRAINING_LOOP_ERROR",str(e)[:160],flush=True)
        await asyncio.sleep(60)
