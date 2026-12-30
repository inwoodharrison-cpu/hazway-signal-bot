"""Paper-only precision execution and prospective paired research.
No broker orders, strategy promotion, or use of non-spot history for gold entries.
"""
import math, json, datetime as dt
from collections import defaultdict
from statistics import median
from strong_policy import closed_minutes, confirmed_at, timing_block, MAX_SIGNAL_AGE
from execution_plan import aggregate
VERSION="precision-v1"
MAX_SPREAD_R=.15
MAX_CHASE_R=.05
ENTRY_TIMING_VERSION="next-confirmed-open-shadow-v1"

def regime(minutes,cutoff):
    b=aggregate(closed_minutes(minutes,cutoff),5,cutoff)[-97:]
    if len(b)<49 or any(y["time"]-x["time"]!=300 for x,y in zip(b,b[1:])):
        return {"state":"unavailable","reason":"insufficient consecutive 5m spot candles"}
    c=[x["close"] for x in b]
    def er(xs):
        travel=sum(abs(y-x) for x,y in zip(xs,xs[1:]))
        return abs(xs[-1]-xs[0])/travel if travel else 0
    short=c[-13:]; prior=c[-49:-12]
    scale=median(x["high"]-x["low"] for x in b[:-12])
    recent=median(x["high"]-x["low"] for x in b[-12:])
    if scale<=0: return {"state":"unavailable","reason":"flat history"}
    ratio=recent/scale
    d=lambda xs: "BUY" if xs[-1]>xs[0] else "SELL" if xs[-1]<xs[0] else "NEUTRAL"
    a,z=d(prior),d(short)
    state="volatile" if ratio>=1.8 else "reversing" if er(prior)>=.35 and er(short)>=.35 and a!=z and "NEUTRAL" not in (a,z) else "trending" if er(c[-49:])>=.35 else "quiet" if ratio<=.6 else "ranging"
    return {"state":state,"direction":z,"prior_direction":a,"efficiency":round(er(c[-49:]),4),"volatility_ratio":round(ratio,4),"confirmed_at":b[-1]["time"]+300}

def macro_context(macro,now):
    out={}
    for x in (macro or {}).get("markets",[]):
        key=x.get("key")
        if key not in ("dxy","us10y","silver"): continue
        try:
            t=float(x["closed_at"]); age=now-t
            if not 0<=age<=45*60: raise ValueError("stale")
            out[key]={"state":"available","closed_at":t,"age_s":round(age,1),"source":x.get("source"),"for_gold":x.get("for_gold"),"chg_4h_pct":x.get("chg_4h_pct")}
        except (KeyError,TypeError,ValueError):
            out[key]={"state":"unavailable or stale","source":x.get("source")}
    for k in ("dxy","us10y","silver"): out.setdefault(k,{"state":"unavailable"})
    return {"scope":"External market context only; never substitutes for spot XAUUSD or independently authorizes a trade","markets":out}

def retest(sig,minutes,now,quote,zone_pct,was_waiting):
    reason=timing_block(sig,minutes,now,quote,zone_pct)
    if reason=="price outside original entry zone":
        px=float(quote["price"]); sign=1 if sig["side"]=="BUY" else -1
        if sign*(px-float(sig["sl"]))<=0 or sign*(px-float(sig["tp1"]))>=0:
            return {"state":"invalid","reason":"observed quote touched stop or TP1 before entry"}
        return {"state":"watch","reason":reason,"expires_at":confirmed_at(sig)+MAX_SIGNAL_AGE}
    if reason: return {"state":"invalid","reason":reason}
    if not was_waiting: return {"state":"immediate","reason":"original entry zone available"}
    t=confirmed_at(sig); sign=1 if sig["side"]=="BUY" else -1
    e=float(sig["entry"]); width=abs(e-float(sig["sl"]))*min(.25,max(0,zone_pct))
    lo,hi=(e-width,e) if sign==1 else (e,e+width)
    post=[b for b in closed_minutes(minutes,now) if b["time"]>=t]
    last=post[-1] if post else None
    if last and last["low"]<=hi and last["high"]>=lo and lo<=last["close"]<=hi and sign*(last["close"]-last["open"])>0:
        return {"state":"retest confirmed","closed_at":last["time"]+60,"reason":"post-confirmation closed directional retest in original entry zone"}
    return {"state":"watch","reason":"waiting for closed directional 1m retest","expires_at":t+MAX_SIGNAL_AGE}

def execution(sig,quote,now):
    out={"version":VERSION,"state":"passed","reason":"point-in-time paper execution check","source":quote.get("provider"),"spread_state":"unavailable; not observed","assumed_entry":sig["entry"]}
    try:
        t=float(quote["timestamp"]); age=now-t
        if not -3<=age<=15 or t<confirmed_at(sig) or not quote.get("streaming"): raise ValueError("stale quote")
        out["quote_age_s"]=round(age,3)
        if "bid" not in quote or "ask" not in quote:
            if quote.get("provider")=="oanda": raise ValueError("OANDA bid/ask unavailable")
            return out
        bid,ask=float(quote["bid"]),float(quote["ask"])
        if not all(math.isfinite(x) for x in (bid,ask)) or not 0<bid<=ask: raise ValueError("invalid bid/ask")
        sign=1 if sig["side"]=="BUY" else -1
        e,sl=float(sig["entry"]),float(sig["sl"]); risk=sign*(e-sl)
        if risk<=0: raise ValueError("invalid risk")
        px=ask if sign==1 else bid
        out.update(spread_state="observed",spread=round(ask-bid,4),spread_R=round((ask-bid)/risk,5),indicative_side_price=px,entry_deviation_R=round(sign*(px-e)/risk,5))
        if ask-bid>MAX_SPREAD_R*risk: raise ValueError("excessive observed spread")
        if sign*(px-e)>MAX_CHASE_R*risk: raise ValueError("executable-side quote beyond entry tolerance")
        return out
    except (KeyError,TypeError,ValueError,OverflowError) as e:
        return {**out,"state":"held","reason":str(e)}

def target_variant(sig,gate):
    """Price targets just before known unbroken structural levels; shadow only."""
    e,sl,t1,t2=(float(sig[k]) for k in ("entry","sl","tp1","tp2"))
    sign=1 if sig["side"]=="BUY" else -1; risk=sign*(e-sl)
    if risk<=0: return None
    buffer=max(.25,float((sig.get("quality_policy") or {}).get("buffer",.25)))
    levels=gate.get("nearest_opposition") or []
    prices=sorted({round(float(p["price"])-sign*buffer,2) for p in levels if p.get("tf",0)>=15 and sign*(float(p["price"])-e)>0},key=lambda p:sign*(p-e))
    # Do not invent target levels beyond observed structure or the original objectives.
    if not prices: return None
    a=prices[0]
    if not risk<=sign*(a-e)<=sign*(t1-e): return None
    b=next((p for p in prices[1:] if sign*(p-e)>=1.5*risk and sign*(p-a)>=.25*risk and sign*(p-e)<=sign*(t2-e)),None)
    if b is None: return None
    return {"entry":e,"sl":sl,"tp1":a,"tp2":b}

def evidence(sig,minutes,gate,quote,macro,now):
    ctx=regime(minutes,confirmed_at(sig))
    execution_check=execution(sig,quote,now)
    plans={"original":{k:sig[k] for k in ("entry","sl","tp1","tp2")}}
    from desk_forward import entry_variants
    plans.update(entry_variants(sig))
    target=target_variant(sig,gate)
    if target: plans["structure_targets"]=target
    # Freeze prospective timing alternatives before future bars appear. The
    # decision occurs after the confirmation close; an already-past candle
    # open is never credited. Standard official geometry remains unchanged.
    try:tf=int(sig.get("tf"))
    except (TypeError,ValueError):tf=None
    timing={"version":ENTRY_TIMING_VERSION,"decision_at":now,"variants":{"next_m1_open":60},
            "scope":"First fully available minute after actual modeled decision; optional next setup-timeframe boundary. Same frozen stop/targets and illustrative cost. No hindsight or order."}
    if tf in (5,15,30,60,240):timing["variants"]["next_setup_open"]=tf*60
    return {"version":VERSION,"decision_at":now,"entry_timing":timing,"execution":execution_check,"regime":ctx,
            "macro":macro_context(macro,now),"strategy_requirements":(sig.get("strategy_direct") or {}).get("required",[]),
            "entry_stage":sig.get("precision_entry",{"state":"immediate"}),"plans":plans,
            "structure_state":gate.get("state"),"trap_evidence":gate.get("opposing_sweeps",[]),
            "scope":"Original official geometry unchanged; paired variants for independent observation only"}

def next_open_result(sig,plan,minutes,decision,interval,now):
    """Read-only paired alternative, entry at the next feasible native MID open.
    An observed stop/TP1 before the waiting boundary invalidates the setup.
    Use the same original research horizon and conservative entry-bar stop.
    """
    from desk_forward import HORIZON,COST_PRICE,paper_result
    if type(interval) is not int or interval not in (60,300,900,1800,3600,14400):return {"status":"invalid_timing"}
    try:
        if not math.isfinite(decision) or not math.isfinite(now):return {"status":"invalid_timing"}
        sign=1 if sig["side"]=="BUY" else -1
        if sig["side"] not in ("BUY","SELL"):return {"status":"invalid_timing"}
        old,stop,t1,t2=(float(plan[k]) for k in ("entry","sl","tp1","tp2"))
        if not all(math.isfinite(x) and x>0 for x in (old,stop,t1,t2)) or not sign*(old-stop)>0 or not 0<sign*(t1-old)<sign*(t2-old):return {"status":"invalid_timing"}
    except (ValueError,TypeError,KeyError,OverflowError):return {"status":"invalid_timing"}
    first=(int(decision)//60+1)*60
    target=(int(decision)//interval+1)*interval
    expiry=first+HORIZON
    # Need a completed entry minute before it can be evaluated. The price
    # is its open, not its eventual close/range midpoint.
    if now<target+60:return None
    by={r["time"]:r for r in closed_minutes(minutes,min(now,expiry))}
    if not by or max(by)+60<target+60:return {"status":"data_gap","timing_stage":"missing_entry_window"} if now>=expiry else None
    for t in range(first,target,60):
        b=by.get(t)
        if not b:return {"status":"data_gap","timing_stage":"waiting"}
        if (b["low"]<=stop or b["high"]>=t1) if sign==1 else (b["high"]>=stop or b["low"]<=t1):
            return {"status":"unfilled","timing_stage":"invalidated_before_entry"}
    entry=by.get(target)
    if not entry:return {"status":"data_gap","timing_stage":"entry_open"}
    px=entry["open"];risk=sign*(px-stop)
    if not risk>0 or sign*(t1-px)<=0:return {"status":"unfilled","timing_stage":"open_outside_plan"}
    # Compare the same frozen stop under the approved Gold cap rather than
    # silently widening or shrinking the stop to make a variant eligible.
    if not 6-1e-8<=risk<=10+1e-8:return {"status":"unfilled","timing_stage":"outside_gold_stop_band"}
    revised={**plan,"entry":px}
    outcome=paper_result(sig,revised,list(by.values()),target-1,min(now,expiry))
    if outcome is None and now>=expiry:
        return {"status":"horizon_open" if max(by)+60>=expiry else "data_gap","timing_stage":"original_horizon_elapsed"}
    if outcome is None:return None
    outcome["timing_stage"]="next_open_model"
    if "R" in outcome:outcome["cost_R"]=round(COST_PRICE/risk,6)
    return outcome

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS precision_outcomes(case_id TEXT, variant TEXT, result TEXT NOT NULL, PRIMARY KEY(case_id,variant))""")

def advance(con,minutes,now):
    from desk_forward import paper_result,COST_PRICE,BAR_INTEGRITY_VERSION
    schema(con)
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='strategy_direct_cases'").fetchone(): return
    minutes=closed_minutes(minutes,now)
    for key,raw,signal_id in con.execute("SELECT case_id,evidence,signal_id FROM strategy_direct_cases WHERE confirmed_at>=?",(now-3*86400,)).fetchall():
        d=json.loads(raw); p=(d.get("mandatory") or {}).get("precision") or {}
        if p.get("version")!=VERSION: continue
        for k,plan in p["plans"].items():
            if con.execute("SELECT 1 FROM precision_outcomes WHERE case_id=? AND variant=?",(key,k)).fetchone(): continue
            result=paper_result(d["signal"],plan,minutes,p["decision_at"],now)
            if result is not None:
                result["integrity_version"]=BAR_INTEGRITY_VERSION
                if "R" in result: result["cost_R"]=round(COST_PRICE/abs(plan["entry"]-plan["sl"]),6)
                from scanner.precision_epoch import stamp_result
                stamp_result(result,key,d,p,k,signal_id,now)
                con.execute("INSERT OR IGNORE INTO precision_outcomes VALUES(?,?,?)",(key,k,json.dumps(result)))
        timing=p.get("entry_timing") or {}
        # Only a newly frozen, actually published standard candidate enters
        # this comparison; older rows cannot be reconstructed retroactively.
        publication=d.get("published_at")
        decision=p.get("decision_at")
        # The ledger insertion must precede the first feasible minute. A
        # delayed publication (including pending-limit fills) cannot inherit
        # a now-past entry opportunity from the earlier gate calculation.
        timely=(type(publication) in (int,float) and type(decision) in (int,float)
                and math.isfinite(publication) and math.isfinite(decision)
                and decision<=publication<(int(decision)//60+1)*60)
        if d.get("state")=="published" and type(signal_id) is int and signal_id>0 and timely and timing.get("version")==ENTRY_TIMING_VERSION and timing.get("decision_at")==decision:
            for k,interval in (timing.get("variants") or {}).items():
                if k not in ("next_m1_open","next_setup_open") or con.execute("SELECT 1 FROM precision_outcomes WHERE case_id=? AND variant=?",(key,k)).fetchone():continue
                result=next_open_result(d["signal"],p["plans"]["original"],minutes,p["decision_at"],interval,now)
                if result is not None:
                    result.update(integrity_version=BAR_INTEGRITY_VERSION,entry_timing_version=ENTRY_TIMING_VERSION)
                    from scanner.precision_epoch import stamp_result
                    stamp_result(result,key,d,p,k,signal_id,now)
                    con.execute("INSERT OR IGNORE INTO precision_outcomes VALUES(?,?,?)",(key,k,json.dumps(result)))

def report(con):
    from desk_forward import comparison_metrics,BAR_INTEGRITY_VERSION,classified_result
    from scanner.precision_epoch import summary as epoch_summary
    from time import time
    schema(con); pairs=defaultdict(dict); contexts={}; counts=defaultdict(int); recent=[]
    epoch_coverage=epoch_summary(con,time())
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='strategy_direct_cases'").fetchone(): return {"version":VERSION,"candidates":0,"receipt_epoch_coverage":epoch_coverage}
    outcomes=defaultdict(dict); invalid_outcomes=0; invalid_cases=0
    for key,k,r in con.execute("SELECT case_id,variant,CASE WHEN length(CAST(result AS BLOB))<=65536 THEN result END FROM precision_outcomes"):
        try: value=json.loads(r)
        except (ValueError,TypeError): value=None
        if not isinstance(value,dict):
            invalid_outcomes+=1
            continue
        outcomes[key][k]=value
    has_ledger=bool(con.execute("SELECT 1 FROM sqlite_master WHERE name='signals'").fetchone())
    ledger_cols={r[1] for r in con.execute("PRAGMA table_info(signals)")} if has_ledger else set()
    for key,raw,sid in con.execute("SELECT case_id,evidence,signal_id FROM strategy_direct_cases ORDER BY confirmed_at,case_id"):
        try:
            d=json.loads(raw)
            if not isinstance(d,dict) or not isinstance(d.get("mandatory") or {},dict):
                raise ValueError("invalid case")
            p=(d.get("mandatory") or {}).get("precision") or {}
            if not isinstance(p,dict):
                raise ValueError("invalid precision")
            if p.get("version")!=VERSION: continue
            decision=p["decision_at"]
            if type(decision) not in (float,int) or not math.isfinite(decision): raise ValueError("invalid decision")
            dt.datetime.fromtimestamp(decision,dt.timezone.utc)
            if not isinstance(p["execution"]["state"],str) or not isinstance(p["regime"]["state"],str):
                raise ValueError("invalid context")
        except (ValueError,TypeError,KeyError,AttributeError,OSError,OverflowError):
            invalid_cases+=1
            continue
        pairs[key]=outcomes[key]; contexts[key]=p; counts[p["execution"]["state"]]+=1
        official=None
        if sid and {"status","tracking_version","tracking_state"}<=ledger_cols:
            row=con.execute("SELECT status,tracking_version,tracking_state FROM signals WHERE id=?",(sid,)).fetchone()
            if row: official={"status":row[0],"tracking_version":row[1],"tracking_state":row[2],"scope":"Official paper ledger, not broker fills"}
        recent.append({"case":key,"official_signal_id":sid,"official_outcome":official,"strategy":(d.get("signal") or {}).get("strat") if isinstance(d.get("signal"),dict) else None,"state":d.get("state"),"reason":d.get("reason"),"evidence":p,"outcomes":pairs[key]})
    comparisons={}
    days=sorted({dt.datetime.fromtimestamp(p["decision_at"],dt.timezone.utc).date().isoformat() for p in contexts.values()})
    development=set(days[:10]); holdout=set(days[10:])
    def classifiable(v,k):
        return all(x in v and classified_result(v[x])[0]=="current"
                   and ("R" in v[x] or v[x].get("status")=="unfilled") for x in ("original",k))
    for k in ("retracement_25","retracement_50","structure_targets","next_m1_open","next_setup_open"):
        duo=[v for v in pairs.values() if classifiable(v,k) and (not k.startswith("next_") or v[k].get("entry_timing_version")==ENTRY_TIMING_VERSION)]
        def matched_stats(vs):
            return {"matched":len(vs),"original":comparison_metrics([v["original"] for v in vs]),"alternative":comparison_metrics([v[k] for v in vs])}
        def subset(ds):
            return [v for key,v in pairs.items() if dt.datetime.fromtimestamp(contexts[key]["decision_at"],dt.timezone.utc).date().isoformat() in ds
                    and classifiable(v,k) and (not k.startswith("next_") or v[k].get("entry_timing_version")==ENTRY_TIMING_VERSION)]
        comparisons[k]={**matched_stats(duo),"development":matched_stats(subset(development)),"later_holdout":matched_stats(subset(holdout))}
    regimes=defaultdict(list); strat_regimes=defaultdict(list)
    for r in recent:
        key=r["case"]; v=pairs[key]
        if "original" in v and v["original"].get("integrity_version")==BAR_INTEGRITY_VERSION:
            state=contexts[key]["regime"]["state"]
            regimes[state].append(v["original"])
            strat_regimes[str(r["strategy"])+" | "+state].append(v["original"])
    return {"version":VERSION,"candidates":len(pairs),"receipt_epoch_coverage":epoch_coverage,"minute_integrity":{"version":BAR_INTEGRITY_VERSION,
        "legacy_outcomes":sum(r.get("integrity_version")!=BAR_INTEGRITY_VERSION for v in pairs.values() for r in v.values()),"invalid_outcome_rows":invalid_outcomes,"invalid_case_rows":invalid_cases,
        "scope":"Paired and regime comparisons use only the corrected candle-integrity cohort; legacy outcomes remain in recent."},"execution_counts":dict(counts),"paired":comparisons,"regimes":{k:comparison_metrics(v) for k,v in regimes.items()},"strategy_regimes":{k:comparison_metrics(v) for k,v in strat_regimes.items()},"recent":recent[-30:],
            "holdout":{"development_days":len(development),"later_days":len(holdout),"rule":"First ten observed UTC days development; strictly later days held out; descriptive, overlapping paper candidates only"},"scope":"Frozen forward paper variants, including feasible next-open timing on newly observed published candidates only. Stop-first closed native minute model, fixed cost and stress test; no broker fills or automatic promotion"}
