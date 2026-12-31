"""Hazway native paper-only training records. No calls to live publication or settings writes."""
import datetime as dt
import json
import time
import asyncio
import math
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo
from desk_accountability import ROLES, calendar_block
from desk_forward import VERSION as FORWARD_VERSION, BAR_INTEGRITY_VERSION, metrics, classified_result

NY=ZoneInfo("America/New_York")
UK=ZoneInfo("Europe/London")
VERSION="training-centre-v1"

def _trading_day(d):
    from agent_market_data import gold_holiday
    return d.weekday()<5 and not gold_holiday(d)

def bounds(day):
    """Expected OANDA market-open minutes for the New York trading date.
    Holiday/weekend dates have an empty window; do not retry nonexistent bars.
    Existing stored reports are never rewritten by changing this calendar.
    """
    from agent_market_data import OANDA_GOLD_OPEN, OANDA_GOLD_CLOSE, OANDA_GOLD_EARLY_CLOSES
    d=dt.date.fromisoformat(day)
    end=int(dt.datetime.combine(d,OANDA_GOLD_EARLY_CLOSES.get(d,OANDA_GOLD_CLOSE),NY).timestamp())
    if not _trading_day(d):return end,end
    start=int(dt.datetime.combine(d-dt.timedelta(days=1),OANDA_GOLD_OPEN,NY).timestamp())
    return start,end

def current_day(now=None):
    ny=(now or dt.datetime.now(NY)).astimezone(NY)
    d=ny.date()
    # Once the session ends, prepare the next actual trading day.
    if _trading_day(d) and ny.timestamp()>=bounds(d.isoformat())[1]:
        d+=dt.timedelta(days=1)
    while not _trading_day(d):d+=dt.timedelta(days=1)
    return d.isoformat()

def latest_day(now=None):
    ny=(now or dt.datetime.now(NY)).astimezone(NY)
    d=ny.date()
    if _trading_day(d) and ny.timestamp()<bounds(d.isoformat())[1]:
        d-=dt.timedelta(days=1)
    while not _trading_day(d):d-=dt.timedelta(days=1)
    return d.isoformat()

def schema(con):
    con.execute("CREATE TABLE IF NOT EXISTS training_days(day TEXT PRIMARY KEY, report TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS training_briefings(day TEXT PRIMARY KEY, briefing TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS training_attempts(day TEXT PRIMARY KEY, started REAL NOT NULL, state TEXT NOT NULL)")
    cols={r[1] for r in con.execute("PRAGMA table_info(training_attempts)")}
    if "attempts" not in cols:
        con.execute("ALTER TABLE training_attempts ADD COLUMN attempts INTEGER NOT NULL DEFAULT 1")
    con.execute("CREATE TABLE IF NOT EXISTS training_scan_audit(at REAL PRIMARY KEY, evidence TEXT NOT NULL)")

def readiness(S):
    from desk_accountability import age_of
    now=time.time(); quote=S.shared_quote(); roster=S.desk_roster()
    st=S.agents.get_settings(S)
    scan=S.agents.SCAN_TIMING.get("last") or {}
    age=age_of(scan.get("at"),now)
    raw_bar_age=scan.get("newest_confirmed_minute_age_s")
    bar_age=max(0,age)+raw_bar_age if age is not None and type(raw_bar_age) in (int,float) and math.isfinite(raw_bar_age) and raw_bar_age>=0 else None
    calendar=calendar_block(S.agents.NEWS,now)
    market,why=S.agents.market_status()
    from strategy_direct import enabled as direct_enabled
    direct=direct_enabled(getattr(S,"SIGNAL_MODE",None))
    from scanner.worker_supervisor import status as continuous_status
    continuous=continuous_status(S)
    checks=[
      {"name":"Market","ok":market,"detail":why or "Market hours open"},
      {"name":"Live spot","ok":quote.get("status")=="STREAMING" and quote.get("streaming") is True and (quote.get("age_s") if quote.get("age_s") is not None else 999)<=15,"detail":quote.get("status","Unknown")},
      {"name":"Confirmed scanner","ok":age is not None and age<=180 and bar_age is not None and bar_age<=90,
       "detail":(f"Last scan age {age:.1f}s · confirmed M1 age {bar_age:.1f}s" if bar_age is not None else "Fresh confirmed M1 evidence not measured")},
      {"name":"Calendar","ok":calendar is None,"detail":calendar or "Calendar gate clear"},
      {"name":"Telegram","ok":(roster["roles"]["notifier"].get("evidence") or {}).get("state")=="connection verified","detail":"Connection health, not proof of alert delivery"},
      {"name":"Strong signal policy","ok":direct or st["min_score"]>=8,"detail":"Strategy Direct: mandatory strategy, structure and safety checks; council score advisory" if direct else f"Quant floor {st['min_score']}/10; council and risk gates unchanged"},
      {"name":"Workers","ok":all(x["worker_state"]=="running" for x in roster["roles"].values()) and not continuous["faults"],
       "detail":f"{continuous['running']}/{continuous['registered']} continuous app tasks running; registered role workers checked separately. Task state, not outcome proof"}
    ]
    result={"at":now,"checks":checks,"ready":all(x["ok"] for x in checks),"scope":"Operational readiness, not a trade recommendation","roles":roster["roles"],"continuous_workers":continuous}
    from scanner.signal_coverage import current as signal_coverage
    result["signal_coverage"]=signal_coverage(S,now)
    if getattr(S,"SIGNAL_MODE",None)=="paper":
        from structure_gate import config as structure_config
        from trade_quality import config as quality_config
        result.update(structure_policy=structure_config(),stop_policy=quality_config(),
                      last_structure_gate=(getattr(S.agents,"INTEL",{}) or {}).get("structure_gate"))
    # Diagnostic only: do not include plan support in the operational ready gate.
    try:
        from scanner.bridge_compatibility import report as bridge_compatibility
        result["mt5_plan_compatibility"]=bridge_compatibility(S,now)
    except Exception:
        result["mt5_plan_compatibility"]={"version":"mt5-paper-plan-compat-v1","state":"unavailable",
            "actual_execution_parity":"not_verified","scope":"Compatibility diagnostic unavailable; operational readiness is independent."}
    from scanner.quant_readiness import report as quant_report
    result["quant_readiness"]=quant_report(S,result["mt5_plan_compatibility"],result["ready"],now)
    return result

def freeze_briefing(S,day):
    # Record the real configuration at capture time, never claim a retroactive freeze.
    start,end=bounds(day)
    if start>=end:return
    with S.db() as con:
        schema(con)
        if con.execute("SELECT 1 FROM training_briefings WHERE day=?",(day,)).fetchone(): return
    st=S.agents.get_settings(S); at=time.time()
    data={"day":day,"captured_at":at,"before_session":at<=start,"settings":{k:st.get(k) for k in ("by_session","entry_mode","dropped","min_score","max_per_day")},
          "max_stop_pips":S.MAX_SL_PIPS,"legacy_replay_stop_cap":S.MAX_SL_PIPS,"agent_accuracy":st.get("agent_accuracy") or {},"readiness":readiness(S),"scope":"Configuration snapshot; live changes are not disabled by this record"}
    with S.db() as con:
        schema(con); con.execute("INSERT OR IGNORE INTO training_briefings VALUES(?,?)",(day,json.dumps(data,default=str)))

def record_scan(S,at,report):
    """Called after the live decision pipeline. Missing rows mean missing evidence."""
    with S.db() as con:
        schema(con)
        con.execute("INSERT OR IGNORE INTO training_scan_audit VALUES(?,?)",(at,json.dumps(report,default=str)))
        from opportunity_review import capture_scan
        capture_scan(con,at,report)
        con.execute("DELETE FROM training_scan_audit WHERE at<?",(time.time()-35*86400,))

def cohort(S,day):
    start,end=bounds(day); groups=defaultdict(list); legacy=defaultdict(list); votes=defaultdict(list); rejected=Counter(); cases=[]; integrity=Counter()
    with S.db() as con:
        exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone()
        forward=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_forward'").fetchone()
        if exists:
            for cid,raw,selection in con.execute("SELECT case_id,evidence,selection FROM desk_cases WHERE confirmed_at>=? AND confirmed_at<?",(start,end)):
                try:d=json.loads(raw)
                except (TypeError,ValueError):d=None
                if not isinstance(d,dict):integrity["malformed_case"]+=1;continue
                result=None
                if forward:
                    row=con.execute("SELECT result FROM desk_forward WHERE case_id=? AND version=? AND variant='original'",(cid,FORWARD_VERSION)).fetchone()
                    if row: result=row[0]
                cls,r=classified_result(result) if result else ("pending",{"status":"pending_or_not_graded"})
                integrity[cls]+=1
                cases.append({"id":cid,"strategy":d.get("strategy"),"time":d.get("confirmed_at"),"score":d.get("score"),"decision":d.get("decision"),"selection":selection,"signal":d.get("signal"),"result":r,"result_integrity":cls})
                from strategies import session_of
                keys=["all_reviewed","strategy:"+str(d.get("strategy"))]
                t=d.get("confirmed_at")
                if type(t) in (int,float) and math.isfinite(t):keys.append("session:"+session_of(t))
                if d.get("decision")=="TAKE":
                    score=d.get("score")
                    if type(score) in (int,float) and math.isfinite(score):
                        for n in (8,9,10):
                            if score>=n:keys.append("score_"+str(n))
                else:rejected[str(d.get("decision"))]+=1
                # Primary report includes current outcomes only, with explicit
                # unresolved/legacy placeholders in stage counts. Old records
                # remain separately descriptive, not recertified or rewritten.
                for k in keys:
                    groups[k].append(r if cls=="current" else {"status":"legacy_unverified" if cls=="legacy" else r.get("status")})
                    if cls=="legacy":legacy[k].append(r)
                if cls=="current" and "R" in r:
                    buckets=defaultdict(set);sig=d.get("signal") or {}
                    for v in d.get("votes") or []:
                        if not isinstance(v,dict) or not isinstance(v.get("agent"),str) or v.get("dir") not in ("BUY","SELL","NEUTRAL"):continue
                        buckets[v["agent"]].add((v["dir"],bool(v.get("veto"))))
                    for k,choices in buckets.items():
                        if len(choices)!=1:continue
                        direction,veto=next(iter(choices))
                        if direction not in ("BUY","SELL") or veto or sig.get("side") not in ("BUY","SELL"):continue
                        votes[k].append((direction==sig["side"],r["R"]))
        audit=[{"at":r[0],**json.loads(r[1])} for r in con.execute("SELECT at,evidence FROM training_scan_audit WHERE at>=? AND at<? ORDER BY at",(start,end))] if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='training_scan_audit'").fetchone() else []
    role_rows={}
    avg=lambda vals:round(sum(vals)/len(vals),4) if vals else None
    for k,(dept,job,loop,ttl) in ROLES.items():
        a=votes[k];agreement=[v for yes,v in a if yes];opposition=[v for yes,v in a if not yes]
        role_rows[k]={"department":dept,"job":job,"resolved_votes":len(a),"signed_R_per_vote":None,
            "agreement":len(agreement),"opposition":len(opposition),"agreement_candidate_mean_R":avg(agreement),"opposition_candidate_mean_R":avg(opposition),
            "assessment":"Current original candidate R by decision direction; not a reverse trade or causal performance" if a else "No current resolved directional vote evidence"}
    for k in ("all_reviewed","score_8","score_9","score_10"):groups.setdefault(k,[]);legacy.setdefault(k,[])
    return {"integrity_version":BAR_INTEGRITY_VERSION,"integrity_counts":dict(integrity),"cases":cases,"scan_audit":{"scans_recorded":len(audit),"timing_rejections":sum(len(x.get("rejected",[])) for x in audit),"recent":audit[-150:]},
            "groups":{k:metrics(v) for k,v in groups.items()},"legacy_groups":{k:metrics(v) for k,v in legacy.items()},"roles":role_rows,"rejections":dict(rejected),
            "scope":"Current minute-integrity candidate outcomes only; legacy groups separately descriptive. Actual council cases exclude undetected and pre-council rejections; overlapping observations are not portfolio P&L."}

def stored(S):
    with S.db() as con:
        schema(con)
        reports=[json.loads(r[0]) for r in con.execute("SELECT report FROM training_days ORDER BY day DESC LIMIT 14")]
        briefings=[json.loads(r[0]) for r in con.execute("SELECT briefing FROM training_briefings ORDER BY day DESC LIMIT 7")]
        attempts=[dict(r) for r in con.execute("SELECT * FROM training_attempts ORDER BY day DESC LIMIT 7")]
    from trading_intelligence import study
    from desk_forward import report as forward_report
    with S.db() as con:
        forward=forward_report(con)
        head=forward.get("head_challenge")
        from precision_engine import report as precision_report
        precision=precision_report(con)
        timing={k:v for k,v in (precision.get("paired") or {}).items() if k.startswith("next_")}
        from opportunity_review import report as opportunity_report
        opportunity=opportunity_report(con)
    from asia_paper import research_report
    day=current_day()
    start,end=bounds(day)
    paper_research=research_report(S,start,end)
    return {"session_paper_research":paper_research,"version":VERSION,"reports":reports,"briefings":briefings,"attempts":attempts,"readiness":readiness(S),"current_cohort":cohort(S,day),"intelligence_study":study(S),"head_challenge":head,"opportunity_review":opportunity,"decision_audit":forward.get("decision_audit"),"entry_comparison":forward.get("entry_comparison"),"precision_entry_timing":{"pairs":timing,"scope":"Newly frozen published standard candidates, prospective next feasible open vs original; fixed modeled cost and same stop/targets; no strategy promotion."}}

# Actual paper-workflow milestones. Never mark a live agent as training independently.
CITY_PHASE={"day":None,"phase":"idle","at":None}
def set_phase(day,phase):
    CITY_PHASE.update(day=day,phase=phase,at=time.time())

def city_view(S):
    day=current_day()
    with S.db() as con:
        schema(con)
        attempt=con.execute("SELECT day,state,started FROM training_attempts ORDER BY day DESC LIMIT 1").fetchone()
        latest=con.execute("SELECT report FROM training_days ORDER BY day DESC LIMIT 1").fetchone()
        brief=con.execute("SELECT briefing FROM training_briefings WHERE day=?",(day,)).fetchone()
        last_scan=con.execute("SELECT at,evidence FROM training_scan_audit ORDER BY at DESC LIMIT 1").fetchone()
    record=json.loads(latest[0]) if latest else {}
    briefing=json.loads(brief[0]) if brief else {}
    scan=json.loads(last_scan[1]) if last_scan else {}
    phase=dict(CITY_PHASE)
    research=record.get("research") or {}
    groups=research.get("groups") or {}
    cohort_record=record.get("cohort") or {}
    checks=readiness(S)
    def room(name,rows,keys,active=False,stamp=None):
        return {"name":name,"rows":rows,"actors":{k:{"status":"running" if active else "ok" if stamp else "idle",
                "note":rows[0] if rows else "Awaiting recorded paper evidence","last":dt.datetime.fromtimestamp(stamp,dt.timezone.utc).isoformat() if stamp else None} for k in keys}}
    from asia_paper import research_report, schema as paper_schema
    from strong_policy import confirmed_at
    from strategies import LINEUP, session_of
    start,end=bounds(day)
    paper=research_report(S,start,end)
    with S.db() as con:
        paper_schema(con)
        row=con.execute("SELECT checkpoint,evidence FROM all_session_scan_audit WHERE checkpoint>? AND checkpoint<=? ORDER BY checkpoint DESC LIMIT 1",(start,end)).fetchone()
        recent_paper_scans=[json.loads(x[0]) for x in con.execute("SELECT evidence FROM all_session_scan_audit ORDER BY checkpoint DESC LIMIT 12")]
        recent_cases=[]
        for cid,observed,raw,result in con.execute("SELECT id,observed,signal,result FROM asia_paper_cases WHERE observed>=? ORDER BY observed DESC LIMIT 40",(time.time()-3*86400,)):
            sig=json.loads(raw)
            recent_cases.append({"id":cid,"observed":observed,"session":session_of(confirmed_at(sig)-1),
                "strategy":sig["strat"],"side":sig["side"],"tf":sig["tf"],
                "plan":{k:sig.get(k) for k in ("entry","sl","tp1","tp2")},"result":json.loads(result) if result else {"status":"pending"}})
        official_scans=[{"at":x[0],**json.loads(x[1])} for x in con.execute("SELECT at,evidence FROM training_scan_audit ORDER BY at DESC LIMIT 12")]
    latest_paper={**json.loads(row[1]),"checkpoint":row[0]} if row else None
    coverage=paper["coverage"]
    reviews=[x for x in S.DESK_TRANSFERS if x.get("kind")=="session_paper_review"]
    scans=sum(x["scans"] for x in coverage.values())
    checked=sum(x["checked"] for x in coverage.values())
    due=sum(x["due"] for x in coverage.values())
    resolved=sum(x["resolved"] for x in paper["strategies"])
    candidates=sum(x["candidates"] for x in paper["strategies"])
    paper.update({"recent_scans":recent_paper_scans,"recent_cases":recent_cases,"official_scans":official_scans,"day":day,"registered":[{"name":n,"tf":v[2]} for n,v in sorted(dict(LINEUP).items())],
                  "latest_scan":latest_paper,"latest_review":reviews[0] if reviews else None,
                  "current_session":session_of(time.time()),"market_open":S.agents.market_status()[0]})
    scan_rows=[f"{scans} recorded scans · {checked}/{due} due checks",f"{candidates} candidates · {resolved} resolved",
               *[f"{k}: {v['checked']}/{v['due']} checks · {v['partial']} partial scans" for k,v in coverage.items()]]
    p=phase["phase"]
    rooms=[
        room("Briefing Room",["Session "+day,"Readiness: "+("all checks clear" if checks["ready"] else "checks require attention"),
             *[x["name"]+": "+x["detail"] for x in checks["checks"]]],["head","health"],False,briefing.get("captured_at")),
        room("Simulation Room",["Paper workflow: "+p, "Scheduled 23:30 UK","Latest run: "+str(record.get("state","not recorded")),
             "Minute coverage: "+str((record.get("coverage") or {}).get("received_minutes","unavailable"))+" / "+str((record.get("coverage") or {}).get("expected_minutes","unavailable"))],["listener","liquidity","structure","smc"],p in ("loading candles","testing sweep strategies","chronological technical replay"),phase["at"] if p!="idle" else record.get("created_at")),
        room("Performance Room",["Saved session "+str(record.get("day","pending")),"Current integrity cohort" if cohort_record.get("integrity_version")==BAR_INTEGRITY_VERSION else "Legacy saved cohort · not re-certified",*["Score "+str(n)+": "+str((cohort_record.get("groups",{}).get("score_"+str(n)) or {}).get("resolved",0))+" resolved" for n in (8,9,10)],
             "Resolved outcomes only; not portfolio P&L"],["analyst","archive"],False,record.get("created_at")),
        room("Review Room",["Latest recorded scan: "+(dt.datetime.fromtimestamp(last_scan[0],UK).strftime("%H:%M:%S UK") if last_scan else "pending"),
             "Detected: "+str(len(scan.get("detected",[])))+" | timing rejects: "+str(len(scan.get("rejected",[]))),
             *[str(r.get("strategy"))+": "+str(r.get("reason")) for r in scan.get("rejected",[])[:3]],
             "No detection is not proof no valid setup existed"],["coach","risk"],p=="saving debrief",phase["at"] if p=="saving debrief" else last_scan[0] if last_scan else None),
        room("Strategy Lab",["Sweep rejection vs displacement · paper only",
             *[k+": "+str(v.get("resolved",0))+" resolved" for k,v in groups.items()],
             "Independent validation required"],["researcher","optimizer","vault"],p=="testing sweep strategies",phase["at"] if p=="testing sweep strategies" else record.get("created_at"))
    ]
    rooms[1]["rows"] += scan_rows
    rooms[2]["rows"] = scan_rows + ["Research outcomes overlap; not account P&L"] + rooms[2]["rows"]
    rooms[3]["rows"] += ["Research review: "+reviews[0]["note"] if reviews else "No recorded research review this process"]
    rooms[4]["rows"] = [f"{len(paper['registered'])} registered strategies",*scan_rows,"Paper only; no automatic promotion"]
    return {"session_paper_research":paper,"server_time":dt.datetime.now(dt.timezone.utc).isoformat(),"day":day,"phase":phase,
            "latest":dict(attempt) if attempt else None,"rooms":rooms,"scope":"Training room avatars visualise recorded paper workflow, not additional independent live agents."}

async def _research_section(fn,*args):
    """Isolate each research result; non-JSON/invalid output cannot poison the debrief."""
    try:
        value=await asyncio.to_thread(fn,*args)
        if not isinstance(value,dict): raise ValueError("No structured research result")
        json.dumps(value,allow_nan=False,default=str)
        return value,None
    except Exception as e:
        return None,type(e).__name__+": "+str(e)[:100]

TRAINING_GAP_MAX_REQUESTS=8
TRAINING_GAP_MAX_MINUTES=60

def _minute_ranges(stamps):
    """Sorted contiguous half-open UTC minute intervals."""
    groups=[]
    for t in sorted(stamps):
        if groups and groups[-1][1]==t: groups[-1][1]=t+60
        else: groups.append([t,t+60])
    return groups

def recover_training_gaps(raw,start,end,fetch=None):
    """Training-only exact BID backfill; never overwrite or synthesize a bar."""
    from strong_policy import closed_minutes
    from feeds import training_bid_gap
    fetch=fetch or training_bid_gap
    # Identify conflicting valid cache rows before canonicalisation drops
    # them; a later response cannot silently choose between them.
    seen={}; conflicted=set()
    for b in raw or []:
        for row in closed_minutes([b],end):
            t=row["time"]
            if t in seen and seen[t]!=row: conflicted.add(t)
            seen[t]=row
    data={t:x for t,x in seen.items() if t not in conflicted}
    expected=set(range(start,end,60))
    initial=expected-data.keys()
    recovered=set(); requests=[]; budget=TRAINING_GAP_MAX_MINUTES
    if end<=int(time.time()):
        for lo,hi in _minute_ranges(initial-conflicted):
            count=(hi-lo)//60
            if len(requests)>=TRAINING_GAP_MAX_REQUESTS or count>budget: continue
            budget-=count
            info={"start":lo,"end":hi,"recovered_minutes":0}
            requests.append(info)
            try:
                fetched=fetch(lo,hi)
                if not isinstance(fetched,list) or len(fetched)>61:
                    raise ValueError("invalid historical gap rows")
                # Only explicitly complete, valid bars inside the requested
                # gap. Canonicalisation drops conflicting provider duplicates.
                for row in closed_minutes([x for x in fetched if isinstance(x,dict) and x.get("complete") is True],end):
                    t=row["time"]
                    if lo<=t<hi and t in initial and t not in conflicted and t not in data:
                        data[t]=row; recovered.add(t); info["recovered_minutes"]+=1
                info["state"]="returned" if info["recovered_minutes"] else "no eligible completed bars"
            except Exception as exc:
                info["state"]="unavailable"
                info["error"]=type(exc).__name__
    evidence={"source":"OANDA XAU/USD M1 BID exact uncached retry","initial_missing_minutes":len(initial),
        "initial_missing_ranges":_minute_ranges(initial),"cached_conflict_ranges":_minute_ranges(initial&conflicted),
        "requests":requests,"recovered_minutes":len(recovered),"remaining_missing_ranges":_minute_ranges(expected-data.keys())}
    return [data[t] for t in sorted(data)],evidence

async def run_day(S,day):
    from sweep_displacement import report
    start,end=bounds(day)
    if start>=end or time.time()<end:return
    with S.db() as con:
        schema(con)
        # Atomic bounded retry for a failed or interrupted report, not a second live strategy run.
        at=time.time()
        claim=con.execute("""INSERT INTO training_attempts(day,started,state,attempts) VALUES(?,?,?,1)
            ON CONFLICT(day) DO UPDATE SET started=excluded.started,state='running',attempts=training_attempts.attempts+1
            WHERE training_attempts.attempts<3 AND
            ((training_attempts.state IN ('blocked','partial') AND training_attempts.started<?)
             OR (training_attempts.state='running' AND training_attempts.started<?))""",
            (day,at,"running",at-1800,at-7200))
        if not claim.rowcount: return
    record={"day":day,"created_at":time.time(),"version":VERSION,"state":"blocked"}
    try:
        try:
            set_phase(day,"loading candles")
            data=await S._history(dt.datetime.fromtimestamp(start-5*86400,dt.timezone.utc),dt.datetime.fromtimestamp(end,dt.timezone.utc),1)
            data,gap_recovery=await asyncio.to_thread(recover_training_gaps,data,start,end)
            actual={x["time"] for x in data if start<=x["time"]<end}
            expected=set(range(start,end,60))
            missing=len(expected-actual)
            result=research_error=intelligence=intelligence_error=technical=technical_error=None
            if actual:
                set_phase(day,"testing sweep strategies")
                result,research_error=await _research_section(report,data,start,end)
                try:
                    from trading_intelligence import historical
                    intelligence,intelligence_error=await _research_section(historical,data,start,end)
                except Exception as e:
                    intelligence_error=type(e).__name__+": "+str(e)[:100]
                try:
                    with S.db() as con:
                        row=con.execute("SELECT briefing FROM training_briefings WHERE day=?",(day,)).fetchone()
                    brief=json.loads(row[0]) if row else None
                    if brief:
                        from chronological_training import simulate
                        set_phase(day,"chronological technical replay")
                        technical,technical_error=await _research_section(simulate,data,start,end,brief,S.agents.quant_score,S.agents.scan_candidates)
                    else:
                        technical_error="No recorded session configuration; cannot reconstruct historical lineup"
                except Exception as e:
                    technical_error=type(e).__name__+": "+str(e)[:100]
            record.update({"state":"complete" if not missing and result and intelligence and technical and technical.get("state")=="technical replay complete" else "partial",
                "technical_replay":technical,"technical_error":technical_error,
                "intelligence_benchmark":intelligence,"intelligence_error":intelligence_error,
                "source":"OANDA XAU/USD historical candles","coverage":{"expected_minutes":len(expected),"received_minutes":len(actual),"missing_minutes":missing,"gap_recovery":gap_recovery,
                    "schedule":"OANDA regular XAU/USD New York 18:05 reopening; minute buckets through 16:59, prior reports preserved"},
                "research":result,"research_error":research_error,
                "limitations":["Chronological technical council plus sweep/radar research; unavailable historical live inputs and operational roles are not reconstructed.","Fixed illustrative execution cost; no broker fills.","Historical news, macro and point-in-time strategy selection not reconstructed.","Unresolved positions and missing data excluded from resolved outcomes."],
                "debrief":["Compare early rejection vs displacement only on independent samples.","Investigate rejected candidates with actual fill evidence.","Do not promote strategy changes based on a single session."]})
        except Exception as e:
            record.update(state="blocked",error=type(e).__name__+": "+str(e)[:160])
        # These independently persisted cohorts can still be useful when replay is blocked.
        record["cohort"],record["cohort_error"]=await _research_section(cohort,S,day)
        try:
            from asia_paper import research_report
            record["session_paper_research"],record["session_paper_error"]=await _research_section(research_report,S,start,end)
        except Exception as e:
            record.update(session_paper_research=None,session_paper_error=type(e).__name__+": "+str(e)[:100])
        if record["state"]=="complete" and (record["cohort_error"] or record["session_paper_error"]):
            record["state"]="partial"
        set_phase(day,"saving debrief")
        payload=json.dumps(record,allow_nan=False,default=str)
        with S.db() as con:
            schema(con)
            # A worker whose lease was superseded must not overwrite a newer report.
            done=con.execute("UPDATE training_attempts SET state=? WHERE day=? AND started=? AND state='running'",(record["state"],day,at))
            if not done.rowcount: return
            con.execute("INSERT OR REPLACE INTO training_days VALUES(?,?)",(day,payload))
        print("TRAINING_DAY",day,record["state"],flush=True)
    finally:
        set_phase(day,"idle")

async def _training_iteration(S,last_review,now=None):
    now=now or dt.datetime.now(NY)
    day=current_day(now)
    # A scheduled debrief must not depend on briefing or periodic diagnostics succeeding.
    try:
        uk=now.astimezone(UK)
        completed_day=latest_day(now)
        close_time=dt.datetime.fromtimestamp(bounds(completed_day)[1],UK)
        due=dt.datetime.combine(close_time.date(),dt.time(23,30),UK)
        if 0<=(uk-due).total_seconds()<21600:
            await run_day(S,completed_day)
    except Exception as e:
        print("TRAINING_DAY_ERROR",type(e).__name__,str(e)[:100],flush=True)
    try:
        await asyncio.to_thread(freeze_briefing,S,day)
    except Exception as e:
        print("TRAINING_BRIEFING_ERROR",type(e).__name__,str(e)[:100],flush=True)
    bucket=int(time.time()//300)
    if bucket!=last_review:
        try:
            from asia_paper import research_report
            start,end=bounds(day)
            paper=await asyncio.to_thread(research_report,S,start,end)
            if paper["coverage"]:
                scans=sum(x["scans"] for x in paper["coverage"].values())
                resolved=sum(x["resolved"] for x in paper["strategies"])
                note=f"Paper research reviewed: {scans} recorded scans, {resolved} resolved candidates; no promotion"
                S.record_transfer("researcher","archive",note,"session_paper_review")
                print("HAZWAY_SESSION_TRAINING",json.dumps(paper,default=str),flush=True)
        except Exception as e:
            print("TRAINING_REVIEW_ERROR",type(e).__name__,str(e)[:100],flush=True)
        # Empty or failed diagnostic reads retry at the next bucket, not every minute.
        last_review=bucket
    return last_review

async def loop(S):
    await asyncio.sleep(30)
    last_review=None
    while True:
        try:
            last_review=await _training_iteration(S,last_review)
        except Exception as e:
            print("TRAINING_LOOP_ERROR",str(e)[:160],flush=True)
        await asyncio.sleep(60)
