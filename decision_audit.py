"""Frozen point-in-time decision comparisons; no live policy writes.
Only existing real council votes are tested. Mandatory safety checks stay in place.
"""
from collections import defaultdict
from strong_policy import strong_review
from desk_forward import metrics
VERSION="council-ablation-v1"
PROTECTED={"risk","news"}

def threshold_grid(sig,votes,decision,score,plan):
    """Research only. Vary two numeric gates; retain specialist vetoes and location checks."""
    support=decision.get("support",0)
    results={}
    for floor in (7,8,9,10):
        for council_floor in (60,70,80):
            # Council's normal 80% gate is replaced only for this hypothetical.
            adjusted={**decision,"support":80 if support>=council_floor else 0,
                      "verdict":"TAKE" if support>=council_floor else "SKIP"}
            review=strong_review(sig,votes,adjusted,score,floor)
            reasons=list(review["reasons"])
            if plan.get("state")!="reviewed": reasons.append("execution evidence unavailable")
            results[f"{floor}/{council_floor}"]={"eligible":not reasons,"reasons":reasons}
    return results

def outcome_metrics(rows):
    result=metrics(rows)
    rs=[r["R"] for r in rows if "R" in r]
    gains=sum(x for x in rs if x>0); losses=-sum(x for x in rs if x<0)
    return {**result,"tp2_rate":sum(r.get("status")=="TP2" for r in rows if "R" in r)/len(rs) if rs else None,
            "profit_factor":round(gains/losses,4) if losses else None,
            "positive":sum(x>0 for x in rs),"negative":sum(x<0 for x in rs)}

def compare(sig,votes,regime,accuracy,thresholds,score,min_score,plan,baseline):
    import council as CO
    def evaluate(v):
        d=CO.decide(sig,v,regime,accuracy,th=thresholds)
        r=strong_review(sig,v,d,score,min_score)
        return bool(r["approved"] and plan.get("state")=="reviewed")
    base=evaluate(votes)
    if base!=(baseline=="TAKE"):
        return {"version":VERSION,"state":"baseline mismatch","baseline":baseline,"alternatives":{}}
    results={}
    for role in sorted({v["agent"] for v in votes}):
        selected=[v for v in votes if v["agent"]==role]
        if role in PROTECTED or any(v.get("veto") for v in selected): continue
        alternative=evaluate([v for v in votes if v["agent"]!=role])
        results[role]={"without_vote_approved":alternative,"changed":alternative!=base}
    return {"version":VERSION,"state":"recorded","baseline_approved":base,"alternatives":results,
            "threshold_grid":threshold_grid(sig,votes,CO.decide(sig,votes,regime,accuracy,th=thresholds),score,plan),
            "scope":"Remove one observed non-veto vote; all other evidence and original execution gates fixed. Not an independent trading agent or causal profit estimate."}

def report(con,forward_version):
    from desk_accountability import ROLES
    out={k:{"job":job,"observed":0,"changed":0,"would_add":[], "would_remove":[]} for k,(_,job,_,_) in ROLES.items()}
    exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone()
    score_groups=defaultdict(list); grid=defaultdict(list); rejection_groups=defaultdict(list)
    if exists:
        import json
        for raw,result in con.execute("""SELECT c.evidence,f.result FROM desk_cases c LEFT JOIN desk_forward f
                ON c.case_id=f.case_id AND f.version=? AND f.variant='original'""",(forward_version,)):
            d=json.loads(raw); a=(d.get("signal") or {}).get("decision_audit") or {}
            if a.get("version")!=VERSION or a.get("state")!="recorded": continue
            r=json.loads(result) if result else {"status":"pending"}
            score_groups[str(d.get("score"))].append(r)
            for key,x in a.get("threshold_grid",{}).items():
                if x.get("eligible"): grid[key].append(r)
            if not a.get("baseline_approved"):
                for reason in (d.get("signal",{}).get("strong_review") or {}).get("reasons",[]): rejection_groups[reason].append(r)
            for role,x in a.get("alternatives",{}).items():
                if role not in out: continue
                o=out[role]; o["observed"]+=1
                if x.get("changed"):
                    o["changed"]+=1
                    o["would_add" if x["without_vote_approved"] else "would_remove"].append(r)
    for k,o in out.items():
        o["would_add"]=metrics(o["would_add"])
        o["would_remove"]=metrics(o["would_remove"])
        o["scope"]="Safety vote not removed" if k in PROTECTED else "Point-in-time voting diagnostic" if o["observed"] else "No ablation sample; operational role or no recorded vote"
    return {"version":VERSION,"roles":out,"exact_scores":{str(n):outcome_metrics(score_groups[str(n)]) for n in (7,8,9,10)},
            "threshold_grid":{f"{n}/{c}":outcome_metrics(grid[f"{n}/{c}"]) for n in (7,8,9,10) for c in (60,70,80)},
            "rejection_outcomes":{k:outcome_metrics(v) for k,v in rejection_groups.items()},"scope":"Prospective candidate comparisons; not independent portfolio P&L. No weight changes or automatic promotion."}

def self_test():
    import council as CO
    # No directional evidence or valid execution can create an approval.
    sig={"side":"BUY","risk_pips":50}
    votes=[{"agent":"risk","dir":"NEUTRAL","conf":0,"veto":False,"reason":"pass"},
           {"agent":"structure","dir":"BUY","conf":90,"veto":False,"reason":"trend"},
           {"agent":"liquidity","dir":"BUY","conf":90,"veto":False,"reason":"sweep"},
           {"agent":"atlas","dir":"BUY","conf":80,"veto":False,"reason":"level"}]
    baseline=CO.decide(sig,votes,{}, {},th=CO.TH)
    approved=strong_review(sig,votes,baseline,8,8)["approved"]
    x=compare(sig,votes,{}, {},CO.TH,8,8,{"state":"reviewed"},"TAKE" if approved else "SKIP")
    assert x["state"]=="recorded" and "risk" not in x["alternatives"]
    assert len(x["alternatives"])==3
    y=compare(sig,votes,{}, {},CO.TH,8,8,{"state":"unavailable"},"SKIP")
    assert y["state"]=="recorded" and all(not a["without_vote_approved"] for a in y["alternatives"].values())
    return 3
