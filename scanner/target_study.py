"""Versioned paired forward study for the existing all-session research worker.

Read-only with respect to orders, signals, strategy selection and accounts.
Candidate stops are frozen by actual Trade Quality at observation, and every
exit variant uses the same next-open fill approximation. No historical import.
"""
import hashlib,json,math,time,sqlite3
from collections import Counter,defaultdict
from strong_policy import confirmed_at,closed_minutes,CHASE_PCT
import trade_quality as Q

VERSION="prospective-target-v1"
TARGETS=(100,110,120,130)
SLIPPAGE=.05
PART=.4
MAX_PENDING_PER_CYCLE=250
RETENTION=35*86400

def number(x):return type(x) in (int,float) and math.isfinite(x)

def wilson_lower(hits,n):
    if not n:return None
    p=hits/n;z=1.95996398454
    return round((p+z*z/(2*n)-z*math.sqrt((p*(1-p)+z*z/(4*n))/n))/(1+z*z/n),4)

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS prospective_target_cases(
        id TEXT PRIMARY KEY, version TEXT NOT NULL, observed REAL NOT NULL, strategy TEXT NOT NULL,
        session TEXT NOT NULL, state TEXT NOT NULL, done INTEGER NOT NULL, updated REAL NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS prospective_target_active ON prospective_target_cases(done,updated)")
    con.execute("CREATE INDEX IF NOT EXISTS prospective_target_time ON prospective_target_cases(observed)")
    con.execute("CREATE INDEX IF NOT EXISTS prospective_target_identity ON prospective_target_cases(version,strategy,observed)")

def case_id(sig):
    return hashlib.sha256(json.dumps([VERSION,sig["strat"],sig["side"],int(sig["time"])],separators=(",",":")).encode()).hexdigest()

def prepare(hits,minutes,quote,observed,history=None,armed=(),budget_s=2):
    """Capture actual decisions only, including holds. Never calls a provider."""
    from strategies import session_of
    from timeframe_review import review
    q=quote or {}; start=time.monotonic();out=[]; regimes={}
    quote_ok=q.get("provider")=="oanda" and q.get("streaming") is True and all(number(q.get(k)) for k in ("timestamp","bid","ask")) and 0<=observed-q["timestamp"]<=15 and 0<q["bid"]<=q["ask"]
    for sig in hits:
        try:
            at=confirmed_at(sig);name=sig["strat"];side=sig["side"];tf=int(sig["tf"]);key=case_id(sig);session=session_of(at-1)
        except (ValueError,KeyError,TypeError,OverflowError):continue
        base={"observed":observed,"confirmed_at":at,"strategy":name,"side":side,"tf":tf,"session":session,
              "armed_for_publication":name in armed,"version":VERSION,"quality_version":Q.VERSION,"phase":"held","reason":None,
              "stop_diagnostic_version":"paper-stop-path-v1"}
        def held(reason):
            out.append((key,{**base,"reason":reason}))
        if time.monotonic()-start>=budget_s:held("research preparation budget");continue
        if not number(observed) or not 0<=observed-at<=75 or not quote_ok or q["timestamp"]<at:
            held("fresh post-confirmation OANDA quote unavailable");continue
        try:
            e=float(sig["entry"]);raw_stop=float(sig["sl"]);sign=1 if side=="BUY" else -1
            raw_risk=sign*(e-raw_stop);mid=(q["bid"]+q["ask"])/2
            if side not in ("BUY","SELL") or not raw_risk>0 or abs(mid-e)>CHASE_PCT*raw_risk or sign*(mid-raw_stop)<=0:
                held("entry outside original zone or invalidated");continue
            # Own-exit strategy results cannot be represented as a generic ladder.
            if sig.get("exit_plan")=="dappa" or "own_R" in sig:
                held("own-exit strategy excluded from generic target study");continue
            plan,proof=Q.plan(sig,minutes,q)
            if isinstance(proof.get("stop_binding"),str):
                base["standard_stop_binding"]=proof["stop_binding"]
                base["standard_required_pips"]=proof.get("required_pips")
            cap=100; alignment="not_required"
            if plan is None and "requires more than" in proof.get("reason",""):
                ctx=review(sig,minutes,history or {})
                if not ctx.get("strict_shadow_eligible"):
                    held("over 100-pip structural stop; strict four-timeframe alignment absent");continue
                plan,proof=Q.research_plan(sig,minutes,q,max_pips=200)
                cap=200;alignment="four_timeframes_aligned"
            if plan is None:
                reason=str(proof.get("reason",""))
                category=("incomplete structural candles" if "insufficient" in reason else "stop outside research cap" if "requires more than" in reason else "structural policy held")
                held(category);continue
            d=sign*(plan["entry"]-plan["sl"])
            if not d>0:held("invalid protective stop");continue
            rrs=[sign*(plan[k]-plan["entry"])/d for k in ("tp1","tp2")]
            if not 0<rrs[0]<rrs[1]:held("invalid target geometry");continue
            if at not in regimes:
                from precision_engine import regime
                regimes[at]=regime(minutes,at).get("state","unavailable")
            data={**base,"phase":"awaiting_entry","cap_pips":cap,"alignment":alignment,"regime":regimes[at],
                  "first":(int(observed)//60+1)*60,"stop":plan["sl"],"reference":mid,"raw_entry":e,
                  "raw_risk":raw_risk,"spread":q["ask"]-q["bid"],"spread_at":q["timestamp"],
                  "rrs":rrs,"horizon":Q.HORIZONS.get(tf,6*3600),"proof":proof}
            out.append((key,data))
        except (ValueError,KeyError,TypeError,OverflowError,AttributeError):held("invalid research evidence")
    return out

def save(con,prepared,now):
    schema(con)
    for key,s in prepared:
        con.execute("INSERT OR IGNORE INTO prospective_target_cases VALUES(?,?,?,?,?,?,?,?)",
                    (key,VERSION,s["observed"],s["strategy"],s["session"],json.dumps(s,allow_nan=False),int(s["phase"]=="held"),now))

def _finish(v,status,r=None):
    v.update(status=status,net_R=round(r,6) if r is not None else None)

def advance_state(s,bars,now):
    """One incremental causal walk across the SAME entry/cost for all variants."""
    if s.get("phase") in ("held","finished"):return s
    latest=max(bars,default=-1)
    sign=1 if s["side"]=="BUY" else -1
    cost=s["spread"]/2+SLIPPAGE
    if s["phase"]=="awaiting_entry":
        t=s["first"]
        if latest<t or now<t+60:return s
        b=bars.get(t)
        if b is None:return {**s,"phase":"finished","reason":"missing entry minute","entered":False}
        entry=b["open"]+sign*cost
        risk=sign*(entry-(s["stop"]-sign*cost))
        if abs(b["open"]-s["reference"])>CHASE_PCT*s["raw_risk"] or abs(b["open"]-s["raw_entry"])>CHASE_PCT*s["raw_risk"]:
            return {**s,"phase":"finished","reason":"next open outside original chase allowance","entered":False}
        if not 6-1e-7<=risk<=s["cap_pips"]/10+1e-7:
            return {**s,"phase":"finished","reason":"next open risk outside selected research cap","entered":False}
        variants={}
        targets={"baseline":(s["rrs"][0]*risk,s["rrs"][1]*risk),**{str(p):(p/10,30.) for p in TARGETS}}
        for name,(p1,p2) in targets.items():
            if not 0<p1<p2:continue
            variants[name]={"status":"open","tp1_hit":False,"bank":0.,"remaining":1.,
                            "stop":s["stop"],"tp1":entry+sign*p1,"tp2":entry+sign*p2}
        s.update(phase="tracking",entered=True,entry=entry,risk=risk,entry_at=t,cursor=t,variants=variants)
    entry,risk=s["entry"],s["risk"]
    expiry=s["entry_at"]+s["horizon"]
    def result(v,px):return v["bank"]+v["remaining"]*sign*(px-sign*cost-entry)/risk
    for t in range(s["cursor"],min(latest+60,int(now)//60*60,expiry),60):
        b=bars.get(t)
        if b is None:
            for v in s["variants"].values():
                if v["status"]=="open":_finish(v,"data_gap_unknown")
            s.update(phase="finished",reason="missing confirmed minute",cursor=t);return s
        for name,v in s["variants"].items():
            if v["status"]!="open":continue
            stop=v["stop"]; adverse=b["low"] if sign>0 else b["high"]; fav=b["high"] if sign>0 else b["low"]
            diagnose=(name=="100" and s.get("cap_pips")==100 and s.get("stop_diagnostic_version")=="paper-stop-path-v1" and not v["tp1_hit"])
            def record_stop():
                if diagnose:
                    v["stop_evidence"]={"minute":t,"pre_stop_mfe_pips":v.get("pre_stop_mfe_pips",0.),
                        "same_minute_target_contact":sign*(fav-sign*cost-v["tp1"])>=0,
                        "overshoot_pips":round(max(0.,sign*(stop-adverse))/.1,3)}
            if sign*(b["open"]-stop)<=0:
                record_stop()
                _finish(v,"BE_or_gap" if v["tp1_hit"] else "SL_or_gap",result(v,b["open"]));continue
            if sign*(adverse-stop)<=0:
                record_stop()
                _finish(v,"BE" if v["tp1_hit"] else "SL",result(v,stop));continue
            if diagnose:
                v["pre_stop_mfe_pips"]=max(v.get("pre_stop_mfe_pips",0.),round(max(0.,sign*(fav-entry)-cost)/.1,3))
            if not v["tp1_hit"] and sign*(fav-sign*cost-v["tp1"])>=0:
                v["tp1_hit"]=True
                v["bank"]=PART*sign*(v["tp1"]-entry)/risk
                v["remaining"]=1-PART
                v["stop"]=entry+sign*cost
                if sign*(adverse-v["stop"])<=0:
                    _finish(v,"BE",result(v,v["stop"]));continue
            if v["tp1_hit"] and sign*(fav-sign*cost-v["tp2"])>=0:
                _finish(v,"TP2",v["bank"]+v["remaining"]*sign*(v["tp2"]-entry)/risk);continue
            if t+60>=expiry:_finish(v,"expiry_after_tp1" if v["tp1_hit"] else "expiry_before_tp1",result(v,b["close"]))
        s["cursor"]=t+60
        if all(v["status"]!="open" for v in s["variants"].values()):
            s["phase"]="finished";return s
    return s

def advance(con,minutes,now):
    schema(con)
    bars={b["time"]:b for b in closed_minutes(minutes,now)}
    # Fair bounded work. Revisit old rows in FIFO order and preserve expiry/gap state.
    for ident,raw in con.execute("SELECT id,state FROM prospective_target_cases WHERE version=? AND done=0 ORDER BY updated,id LIMIT ?",(VERSION,MAX_PENDING_PER_CYCLE)).fetchall():
        try:
            s=json.loads(raw);new=advance_state(s,bars,now)
            con.execute("UPDATE prospective_target_cases SET state=?,done=?,updated=? WHERE id=?",
                        (json.dumps(new,allow_nan=False),int(new["phase"]=="finished"),now,ident))
        except (ValueError,KeyError,TypeError,OverflowError):
            # Malformed evidence stays explicitly unclassifiable, never counted a hit.
            con.execute("UPDATE prospective_target_cases SET done=1,updated=? WHERE id=?",(now,ident))
    con.execute("DELETE FROM prospective_target_cases WHERE observed<? AND done=1",(now-RETENTION,))
    con.execute("SAVEPOINT stop_paths")
    try:
        from . import stop_diagnostics as D
        D.schema(con)
        # Reconcile from durable exact stop evidence, including finished main
        # cases. A receipt is committed atomically with the idempotent capture;
        # a rolled-back diagnostics transaction cannot lose the handoff.
        D.reconcile(con,now,MAX_PENDING_PER_CYCLE)
        D.advance(con,bars,now)
        con.execute("RELEASE stop_paths")
    except Exception as exc:
        con.execute("ROLLBACK TO stop_paths");con.execute("RELEASE stop_paths")
        print("STOP_PATH_RESEARCH_ERROR",type(exc).__name__,flush=True)

def report(con,now=None):
    """Public-safe counts and R only; no private prices, raw plans, or case IDs."""
    now=time.time() if now is None else now
    scope="Prospective OANDA confirmed MID only; observed spread at decision plus fixed 0.05 adverse slippage per side, next-open approximation; 40% partial, cost-adjusted BE, 300p runner. Baseline uses stored raw R ratio on the identical modeled fill and stop, not actual publication. Stop first, gaps unknown; overlapping variants not independent or broker fills. No automatic promotion. Cost haircut is an extra modeled 0.10 + half observed spread per closed case; not a new fill path or portfolio return."
    out={"version":VERSION,"scope":scope,"state":"not_initialized","activation":False,"window_days":35,
         "candidates":0,"entered":0,"holds":{},"groups":[],"pending":0,
         "target_pips":list(TARGETS)}
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prospective_target_cases'").fetchone():return out
    out["state"]="recorded"
    groups=defaultdict(lambda:defaultdict(list)); holds=Counter();hold_groups=defaultdict(Counter);stop_bindings=Counter();cap_unknown=0;legacy_stops=instrumented_stops=0
    for raw,done in con.execute("SELECT state,done FROM prospective_target_cases WHERE version=? AND observed>=? AND observed<=?",(VERSION,now-RETENTION,now)):
        out["candidates"]+=1;out["pending"]+=not done
        try:s=json.loads(raw)
        except (TypeError,ValueError):holds["unclassified evidence"]+=1;continue
        if s.get("entered") is not True:
            reason=s.get("reason") or "awaiting next entry minute"
            holds[reason]+=1
            if isinstance(s.get("session"),str) and isinstance(s.get("strategy"),str):
                hold_groups[(s["session"],s["strategy"])][reason]+=1
            if reason.startswith("over 100-pip structural stop") or reason=="stop outside research cap":
                binding=s.get("standard_stop_binding")
                if isinstance(binding,str):stop_bindings[binding]+=1
                else:cap_unknown+=1
            continue
        out["entered"]+=1
        if s.get("cap_pips")==100:
            stop100=(s.get("variants") or {}).get("100") or {}
            if stop100.get("status") in ("SL","SL_or_gap"):
                if isinstance(stop100.get("stop_evidence"),dict):instrumented_stops+=1
                else:legacy_stops+=1
        k=(s["session"],s["strategy"],s["cap_pips"])
        for v,detail in (s.get("variants") or {}).items():
            groups[k][v].append({**detail,"observed_day":int(s["observed"])//86400,"risk":s.get("risk"),"spread":s.get("spread"),"regime":s.get("regime","unavailable")})
    out["holds"]=dict(holds)
    out["hold_groups"]=[{"session":k[0],"strategy":k[1],"holds":dict(v)} for k,v in sorted(hold_groups.items())]
    out["stop_cap_attribution"]={"binding_constraints":dict(stop_bindings),"unknown_legacy_or_missing":cap_unknown,
        "scope":"Actual standard stop-plan proof only; never clamp protective stop or infer legacy cause."}
    combined=defaultdict(list)
    for (session,strategy,cap),variants in sorted(groups.items()):
        row={"session":session,"strategy":strategy,"cap_pips":cap,"variants":{}}
        for variant,rows in sorted(variants.items()):
            combined[(cap,variant)].extend(rows)
            eligible=len(rows);hits=sum(r.get("tp1_hit") is True for r in rows);known=[r["net_R"] for r in rows if number(r.get("net_R"))]
            # A cost haircut tests economic sensitivity only, not a changed
            # fill/stop path. It is deliberately not a profit prediction.
            stress=[r["net_R"]-(.1+.5*r["spread"])/r["risk"] for r in rows if number(r.get("net_R")) and number(r.get("risk")) and r["risk"]>0 and number(r.get("spread")) and r["spread"]>=0]
            gains=sum(x for x in known if x>0);losses=-sum(x for x in known if x<0)
            days=len({r["observed_day"] for r in rows})
            screen=(eligible>=30 and len(known)>=30 and days>=10 and hits/eligible>=.75 and len(known)/eligible>=.8 and len(stress)==len(known) and sum(stress)>0)
            regime_rows=[]
            for label in sorted({r["regime"] for r in rows}):
                subset=[r for r in rows if r["regime"]==label]
                resolved=[r["net_R"] for r in subset if number(r.get("net_R"))]
                regime_rows.append({"regime":label,"entered":len(subset),"tp1_hits":sum(r.get("tp1_hit") is True for r in subset),
                                   "resolved":len(resolved),"known_R":round(sum(resolved),4) if resolved else None})
            row["variants"][variant]={"regimes":regime_rows,"entered":eligible,"tp1_hits":hits,"tp1_lower_bound":round(hits/eligible,4),"wilson_lower_95":wilson_lower(hits,eligible),
               "observed_utc_days":days,"known_expectancy_R":round(sum(known)/len(known),4) if known else None,
               "known_profit_factor":round(gains/losses,4) if losses else None,
               "cost_haircut_R":round(sum(stress),4) if stress and len(stress)==len(known) else None,
               "research_screen":bool(screen),
               "known_R":round(sum(known),4) if known else None,"known_outcomes":len(known),"unknown_or_open":eligible-len(known),
               "statuses":dict(Counter(r.get("status","unknown") for r in rows))}
        row["qualification"]="research only; independent later sample and cost stress required"
        out["groups"].append(row)
    out["overview"]=[{"cap_pips":cap,"variant":variant,"entered":len(rows),
                      "tp1_hits":sum(r.get("tp1_hit") is True for r in rows),
                      "known_outcomes":sum(number(r.get("net_R")) for r in rows),
                      "wilson_lower_95":wilson_lower(sum(r.get("tp1_hit") is True for r in rows),len(rows))}
                     for (cap,variant),rows in sorted(combined.items())]
    try:
        from .stop_diagnostics import report as stop_report
        out["stop_path_study"]={**stop_report(con,now),"legacy_stop_observations_without_exact_minute":legacy_stops,
                                 "instrumented_stop_observations_before_alias_dedup":instrumented_stops}
    except (ValueError,TypeError,KeyError,OverflowError,sqlite3.Error):
        out["stop_path_study"]={"state":"unavailable","activation":False}
    try:
        from .entry_timing import report as entry_report
        out["entry_timing"]=entry_report(con,now)
    except (ValueError,TypeError,KeyError,OverflowError,sqlite3.Error):
        out["entry_timing"]={"state":"unavailable","activation":False}
    return out
