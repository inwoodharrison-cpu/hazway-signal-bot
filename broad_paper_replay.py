"""Broad chronological paper research, independent of the live scanner's armed list.
No settings writes, orders, notifications or ledger changes. Candidate statistics,
not a portfolio simulation. Historical external evidence is unavailable.
"""
from collections import defaultdict, Counter
from strong_policy import closed_minutes, complete_fives, confirmed_at
from desk_forward import paper_result
from decision_audit import threshold_grid, outcome_metrics
import time

VERSION="broad-paper-v1"

def replay(minutes,start,end,brief,quant_score,budget_s=120,grade_end=None):
    import strategies as SG, smc as SM, council as CO
    from execution_plan import review as execution_review
    grade_end=end if grade_end is None else max(end,grade_end)
    rows=closed_minutes(minutes,grade_end)
    fives=complete_fives(rows)
    st=brief.get("settings") or {}
    bys=st.get("by_session") or {}
    modes=st.get("entry_mode") or {}
    dropped=st.get("dropped") or {}
    lineup=dict(SG.LINEUP)
    lineup.update(SG.ZONE_LINEUP)
    groups=defaultdict(list); cases=[]; errors=Counter()
    seen=set(); checks=Counter(); j=0; started=time.monotonic()
    last_checkpoint=None; limited=False
    for i,b in enumerate(rows):
        t=b["time"]+60
        while j<len(fives) and fives[j]["time"]+300<=t: j+=1
        if t<start or t>=end: continue
        if time.monotonic()-started>=budget_s:
            limited=True
            break
        past=fives[max(0,j-1000):j]
        prefix=rows[max(0,i-4999):i+1]
        if len(past)<40: continue
        last_checkpoint=t
        fresh=[]
        for name,(_,_,tf) in lineup.items():
            if time.monotonic()-started>=budget_s:
                limited=True
                break
            if t%(tf*60): continue
            # Require complete constituent candles, including the last closed bar.
            if [x["time"] for x in prefix[-tf:]]!=list(range(t-tf*60,t,60)): continue
            checks[name]+=1
            try:
                for x in SG.signals(name,past,"market",prefix):
                    sig={**x,"strat":name,"tf":str(tf),"symbol":"XAUUSD","setup":name}
                    key=(name,sig["time"],sig["side"])
                    if key not in seen and confirmed_at(sig)==t:
                        seen.add(key); fresh.append(sig)
            except Exception as e:
                errors["scan:"+name+":"+type(e).__name__]+=1
        if not fresh: continue
        try:
            intel={"structure":SM.structure(past),"liquidity":SM.liquidity(past),"smc":SM.smc(past)}
            reg=CO.regime(past)
        except Exception as e:
            errors["technical:"+type(e).__name__]+=1
            continue
        for sig in fresh:
            name=sig["strat"]
            why=[]
            if not brief.get("selection_unknown"):
                if name not in (bys.get(SG.session_of(sig["time"])) or []): why.append("not armed for session")
                if name in dropped: why.append("benched")
                if modes.get(name,"market")!="market": why.append("non-market entry configured")
            try:
                # Future minutes are used ONLY for grading after the decision is frozen.
                risk_cap=float(brief.get("max_stop_pips",80))*(2.5 if sig["tf"]=="60" else 1)
                risk_block="stop cap" if sig["risk_pips"]>risk_cap else None
                if (t//3600)%24 in (21,22): risk_block=risk_block or "thin hour"
                score,parts=quant_score(sig,past,None,intel,{})
                votes=CO.collect(sig,{"intel":intel,"news":{},"row":None,"vault_ok":False,"copy_same":None,
                                     "risk_block":risk_block,"score":score,"parts":parts,"reg":reg})
                decision=CO.decide(sig,votes,reg,brief.get("agent_accuracy") or {})
                plan=execution_review(sig,prefix,max_stop_pips=risk_cap)
                grid=threshold_grid(sig,votes,decision,score,plan)
                baseline=grid[f"{max(8,min(10,int(st.get('min_score',8))))}/80"]
                reasons=why+baseline["reasons"]
                r=paper_result(sig,sig,rows,t,grade_end) or {"status":"pending"}
                groups["all"].append(r)
                groups["strategy:"+name].append(r)
                groups["score:"+str(score)].append(r)
                groups["session:"+SG.session_of(sig["time"])].append(r)
                if not baseline["eligible"]: groups["technical_gate_held"].append(r)
                else: groups["technical_gate_eligible"].append(r)
                if why: groups["excluded_by_selection"].append(r)
                for reason in reasons: groups["rejection:"+reason].append(r)
                for key,gate in grid.items():
                    if gate["eligible"]: groups["threshold:"+key].append(r)
                cases.append({"at":t,"strategy":name,"side":sig["side"],"tf":sig["tf"],
                              "entry":sig["entry"],"sl":sig["sl"],"tp1":sig["tp1"],"tp2":sig["tp2"],
                              "score":score,"support":decision["support"],"reasons":reasons,
                              "grid":grid,"result":r})
            except Exception as e:
                errors["assessment:"+name+":"+type(e).__name__]+=1
    for n in (7,8,9,10):
        groups.setdefault("score:"+str(n),[])
        for c in (60,70,80): groups.setdefault(f"threshold:{n}/{c}",[])
    return {"version":VERSION,"state":"partial" if limited or errors or not brief.get("before_session") else "completed available chronological replay",
            "scope":"All registered market-entry variants, independent overlapping candidate outcomes, not executable broker trades or portfolio P&L. Historical news, quotes, daily trend and external evidence unavailable. No Fibonacci replay or adaptive optimisation.",
            "start":start,"end":end,"grade_end":grade_end,"selection_known":not brief.get("selection_unknown"),"last_checkpoint":last_checkpoint,"budget_exhausted":limited,
            "registered":len(lineup),"strategies_checked":dict(checks),"errors":dict(errors),
            "groups":{k:outcome_metrics(v) for k,v in groups.items()},
            "case_count":len(cases),"cases":cases}
