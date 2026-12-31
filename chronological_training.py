"""Chronological session training. No future outcomes are used in candidate decisions.
Uses frozen recorded config, spot closed candles and the actual technical council.
Missing historical macro/calendar/quotes are explicitly unverified; paper only.
"""
import datetime as dt
from collections import Counter
from strong_policy import closed_minutes,complete_fives,confirmed_at,strong_review
from desk_forward import COST_PRICE,ENTRY_WINDOW,HORIZON,metrics
VERSION="chronological-council-v2-causal-tech"

def advance(p,b):
    """Advance exactly one closed minute; never credit targets on the entry bar."""
    t=b["time"]; sign=1 if p["side"]=="BUY" else -1
    if t<p["start"] or p["state"] not in ("pending","OPEN","TP1"): return
    if t!=p["next"]:
        p.update(state="data_gap",close_time=t+60); return
    p["next"]=t+60
    if t>=p["start"]+HORIZON:
        p.update(state="horizon_open" if p["state"]!="pending" else "unfilled",close_time=t+60); return
    e,sl,t1,t2=(p[k] for k in ("entry","sl","tp1","tp2"))
    risk=sign*(e-sl)
    hit=lambda x: b["low"]<=x if sign==1 else b["high"]>=x
    target=lambda x: b["high"]>=x if sign==1 else b["low"]<=x
    def close(state,r):
        p.update(state=state,R=round(r-COST_PRICE/risk,4),close_time=t+60,tp1=state in ("BE","TP2"))
    if p["state"]=="pending":
        if t>=p["start"]+ENTRY_WINDOW: p.update(state="unfilled",close_time=t+60); return
        if not b["low"]<=e<=b["high"]: return
        p.update(state="OPEN",fill_time=t+60)
        if hit(sl): close("SL",-1)
        return
    partial=p["state"]=="TP1"
    if hit(e if partial else sl): close("BE" if partial else "SL",.5*sign*(t1-e)/risk if partial else -1)
    elif target(t2): close("TP2",.5*sign*(t1+t2-2*e)/risk)
    elif target(t1) and not partial: p.update(state="TP1",tp1=True,tp1_time=t+60)

def position(sig,t):
    return {**sig,"start":t+60,"next":t+60,"state":"pending","tp1":False}

def outcome(p):
    return {"status":p["state"],**({"R":p["R"],"tp1":p["tp1"]} if "R" in p else {})}

def simulate(minutes,start,end,brief,quant_score,scan_candidates):
    import strategies as SG, smc as SM, council as CO
    from execution_plan import review as execution_review
    from desk_accountability import ROLES
    rows=closed_minutes(minutes,end); fives=complete_fives(rows)
    st=brief.get("settings") or {}; bys=st.get("by_session") or {}
    modes=st.get("entry_mode") or {}; dropped=st.get("dropped") or {}
    names={n for a in bys.values() for n in a}
    eligible=sorted(n for n in names if n in SG.LINEUP and modes.get(n,"market")=="market" and n not in dropped)
    one=any(SG.LINEUP[n][2]==1 for n in eligible)
    min_score=max(8,min(10,int(st.get("min_score",8))))
    max_sl=float(brief.get("max_stop_pips",80))
    # A frozen paper-mode briefing explicitly stores null for no daily cap.
    # Preserve finite legacy caps; do not invent a limit for paper replay.
    raw_cap=st.get("max_per_day",10)
    cap=None if raw_cap is None else int(raw_cap)
    active=[]; calls=[]; cases=[]; seen=set(); stops=[]; daily=Counter(); role_counts=Counter()
    errors=[]; checks=0; j=0
    # Live algorithm is invoked on actual prefixes, not full-day arrays.
    # At each close first process already-open positions, then evaluate new candidates.
    for i,b in enumerate(rows):
        t=b["time"]+60
        while j<len(fives) and fives[j]["time"]+300<=t: j+=1
        if t<start or t>end: continue
        for p in active:
            old=p["state"]; advance(p,b)
            if p["state"]=="SL" and old!="SL": stops.append(p["close_time"])
        active=[p for p in active if p["state"] in ("pending","OPEN","TP1")]
        if t>=end or (not one and t%300): continue
        prefix=rows[max(0,i-4999):i+1]
        past=fives[max(0,j-1000):j]
        if len(past)<40 or not eligible: continue
        checks+=1
        try:
            # Exactly the real scanner's current rules, only frozen eligible strategies.
            fresh=scan_candidates(past,prefix,bys,dropped,modes,seen,t)
        except Exception as e:
            if len(errors)<20: errors.append({"at":t,"stage":"scan","error":type(e).__name__})
            continue
        if not fresh: continue
        for x in fresh: seen.add((x["strat"],x["time"]))
        role_counts["listener"]+=len(fresh)
        try:
            it={"structure":SM.structure(past),"liquidity":SM.liquidity(past),"smc":SM.smc(past)}
            reg=CO.regime(past)
            for k in ("structure","liquidity","smc","regime"): role_counts[k]+=1
        except Exception as e:
            if len(errors)<20: errors.append({"at":t,"stage":"technical","error":type(e).__name__})
            continue
        approved=[]
        for x in fresh:
            sig={**x,"symbol":"XAUUSD","setup":"SNIPER · "+x["strat"]}
            why=None
            utc=dt.datetime.fromtimestamp(t,dt.timezone.utc); key=utc.date().isoformat()
            if x["risk_pips"]>max_sl*(2.5 if str(x["tf"])=="60" else 1): why="stop cap"
            elif utc.hour in (21,22): why="thin hour"
            elif cap is not None and daily[key]>=cap: why="daily cap"
            elif any(p["strat"]==x["strat"] and p["side"]==x["side"] for p in active): why="existing exposure"
            # Only consecutive RESOLVED outcomes observed by this time can pause.
            resolved=sorted((p for p in calls if "R" in p and p.get("close_time",t+1)<=t),key=lambda p:p["close_time"])
            if not why and len(resolved)>=3 and all(p["state"]=="SL" for p in resolved[-3:]) and t-resolved[-1]["close_time"]<7200: why="three-stop pause"
            role_counts["risk"]+=1
            try:
                sc,parts=quant_score(sig,past,None,it,{})
                votes=CO.collect(sig,{"intel":it,"news":{},"row":None,"vault_ok":False,"copy_same":None,"risk_block":why,"score":sc,"parts":parts,"reg":reg})
                decision=CO.decide(sig,votes,reg,brief.get("agent_accuracy") or {})
                sr=strong_review(sig,votes,decision,sc,min_score)
                ep=execution_review(sig,prefix,max_stop_pips=max_sl*(2.5 if str(x["tf"])=="60" else 1))
                ok=sr["approved"] and ep.get("state")=="reviewed"
                for k in ("analyst","head"): role_counts[k]+=1
                case={"at":t,"strategy":x["strat"],"side":x["side"],"tf":x["tf"],"score":sc,"support":decision["support"],
                      "technical_verdict":"paper eligible" if ok else "held","reasons":sr["reasons"]+([] if ep.get("state")=="reviewed" else ["execution evidence unavailable"]),
                      "historical_calendar":"unavailable","execution_quote":"unavailable","votes":votes,"flags":ep.get("flags",[])}
                cases.append(case)
                if ok: approved.append((sig,case))
            except Exception as e:
                if len(errors)<20: errors.append({"at":t,"stage":"council","error":type(e).__name__})
        if not approved or len({x[0]["side"] for x in approved})!=1: continue
        sig,case=max(approved,key=lambda x:(-len(x[1]["flags"]),x[1]["score"],x[1]["support"],confirmed_at(x[0])))
        case["selected_for_paper"]=True
        p=position(sig,t); calls.append(p); active.append(p); daily[dt.datetime.fromtimestamp(t,dt.timezone.utc).date().isoformat()]+=1
    role_counts["manager"]=len(calls); role_counts["archive"]=sum("R" in p for p in calls)
    roles={}
    for k,(_,job,_,_) in ROLES.items():
        roles[k]={"job":job,"evaluations":role_counts[k],"state":"replayed with available evidence" if role_counts[k] else "no replay evidence or operational role"}
    result=[outcome(p) for p in calls]
    return {"version":VERSION,"technical_evidence_version":SM.TECHNICAL_VERSION,"state":"partial evidence" if errors or not brief.get("before_session") else "technical replay complete",
            "scope":"Technical council paper replay only. No historical executable quotes, news calendar, macro, external positioning or actual alert delivery. Not a full live-policy or 24-independent-agent simulation.",
            "configuration_before_session":bool(brief.get("before_session")),"armed":eligible,"excluded":sorted(names-set(eligible)),
            "checkpoints":checks,"cases":len(cases),"errors":errors,"roles":roles,"metrics":metrics(result),
            "examples":cases[-100:],"positions":[{k:p.get(k) for k in ("strat","side","tf","entry","sl","tp1","tp2","start","state","fill_time","close_time","R")} for p in calls[-100:]]}

def self_test():
    sig={"side":"BUY","entry":100,"sl":98,"tp1":104,"tp2":106}
    p=position(sig,300)
    advance(p,{"time":300,"low":90,"high":110})
    assert p["state"]=="pending"
    advance(p,{"time":360,"low":99,"high":107})
    assert p["state"]=="OPEN"
    advance(p,{"time":420,"low":100,"high":104})
    assert p["state"]=="TP1"
    advance(p,{"time":480,"low":99,"high":107})
    assert p["state"]=="BE" and p["close_time"]==540
    q=position(sig,300);advance(q,{"time":420,"low":99,"high":107})
    assert q["state"]=="data_gap"
    q=position(sig,300)
    for t in (360,420,480,540): advance(q,{"time":t,"low":101,"high":102})
    assert q["state"]=="unfilled"
    return 6
