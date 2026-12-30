"""Frozen point-in-time decision comparisons; no live policy writes.
Only existing real council votes are tested. Mandatory safety checks stay in place.
"""
from collections import defaultdict
from strong_policy import strong_review
from desk_forward import metrics, classified_result
VERSION="council-ablation-v1"
PROTECTED={"risk","news"}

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
            "scope":"Remove one observed non-veto vote; all other evidence and original execution gates fixed. Not an independent trading agent or causal profit estimate."}

def report(con,forward_version):
    from desk_accountability import ROLES
    out={k:{"job":job,"observed":0,"changed":0,"would_add":[], "would_remove":[],"legacy_would_add":[],"legacy_would_remove":[],"unclassifiable":0} for k,(_,job,_,_) in ROLES.items()}
    exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone()
    if exists:
        import json
        for raw,result in con.execute("""SELECT c.evidence,f.result FROM desk_cases c LEFT JOIN desk_forward f
                ON c.case_id=f.case_id AND f.version=? AND f.variant='original'""",(forward_version,)):
            d=json.loads(raw); a=(d.get("signal") or {}).get("decision_audit") or {}
            if a.get("version")!=VERSION or a.get("state")!="recorded": continue
            cls,r=classified_result(result) if result else ("pending",{"status":"pending"})
            for role,x in a.get("alternatives",{}).items():
                if role not in out: continue
                o=out[role]; o["observed"]+=1
                if x.get("changed"):
                    o["changed"]+=1
                    k="would_add" if x["without_vote_approved"] else "would_remove"
                    if cls=="current":o[k].append(r)
                    elif cls=="legacy":o["legacy_"+k].append(r)
                    else:o["unclassifiable"]+=1
    for k,o in out.items():
        o["would_add"]=metrics(o["would_add"])
        o["would_remove"]=metrics(o["would_remove"])
        o["legacy_would_add"]=metrics(o["legacy_would_add"])
        o["legacy_would_remove"]=metrics(o["legacy_would_remove"])
        o["scope"]="Safety vote not removed" if k in PROTECTED else "Point-in-time voting diagnostic" if o["observed"] else "No ablation sample; operational role or no recorded vote"
    return {"version":VERSION,"roles":out,"scope":"Prospective candidate comparisons; primary added/removed outcome cohorts use current minute integrity only, legacy descriptive outcomes separately. Not independent portfolio P&L. No weight changes or automatic promotion."}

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
