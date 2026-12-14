"""Parallel point-in-time paper threshold experiment. Never writes the trade ledger."""
from collections import defaultdict
import json
from desk_forward import metrics
from strong_policy import TECHNICAL,LOCATION

VERSION="paper-threshold-v1"
CONFIGS={"strict_8_80":(8,80),"balanced_7_75":(7,75),"score8_support70":(8,70),"score7_support70":(7,70)}

def compare(sig,votes,reg,accuracy,score,plan,baseline_min=8):
    import council
    results={}
    technical={v["agent"] for v in votes if v["agent"] in TECHNICAL and v["dir"]==sig["side"] and v["conf"]>=55 and not v.get("veto")}
    opposing={v["agent"] for v in votes if v["agent"] in TECHNICAL and v["dir"] in ("BUY","SELL") and v["dir"]!=sig["side"] and v["conf"]>=55}
    common=[]
    if any(v.get("veto") for v in votes) or not any(v["agent"]=="risk" and not v.get("veto") for v in votes): common.append("risk/news veto or missing approval")
    if plan.get("state")!="reviewed": common.append("execution evidence unavailable")
    if len(technical)<2 or not technical&LOCATION: common.append("technical/location confirmation")
    if opposing: common.append("opposing technical evidence")
    for label,(minimum,support) in {**CONFIGS,"configured_baseline":(baseline_min,80)}.items():
        d=council.decide(sig,votes,reg,accuracy,th={"full":support,"half":support})
        reasons=common.copy()
        if score<minimum: reasons.append("quant floor")
        if d["verdict"]!="TAKE" or d["support"]<support: reasons.append("council support")
        results[label]={"eligible":not reasons,"reasons":reasons,"score":score,"support":d["support"]}
    return {"version":VERSION,"configs":results}

def report(rows):
    from collections import Counter
    groups=defaultdict(list); blocked=defaultdict(Counter); extra=defaultdict(list)
    observed=0
    for study,result in rows:
        if study.get("version")!=VERSION: continue
        observed+=1
        configs=study.get("configs",{})
        baseline=configs.get("configured_baseline",{}).get("eligible")
        for k,c in configs.items():
            if c["eligible"]:
                groups[k].append(result)
                if not baseline: extra[k].append(result)
            else: blocked[k].update(c["reasons"])
    return {"version":VERSION,"observed":observed,"groups":{k:{"eligible":len(groups[k]),**metrics(groups[k]),"tp2_rate":sum(r["status"]=="TP2" for r in groups[k])/sum("R" in r for r in groups[k]) if any("R" in r for r in groups[k]) else None,"additional_vs_configured":metrics(extra[k]),"blocked":dict(blocked[k])} for k in [*CONFIGS,"configured_baseline"]},"scope":"Same observed candidates and fixed original paper entry; overlapping cohorts, not portfolio returns. Safety vetoes and technical rules retained. No automatic promotion."}

def official_report(con):
    from desk_forward import VERSION as FORWARD
    exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone()
    rows=[]
    if exists:
        for raw,outcome in con.execute("""SELECT c.evidence,f.result FROM desk_cases c LEFT JOIN desk_forward f
                    ON c.case_id=f.case_id AND f.version=? AND f.variant='original'""",(FORWARD,)):
            d=json.loads(raw); rows.append(((d.get("signal") or {}).get("threshold_study") or {},json.loads(outcome) if outcome else {"status":"pending"}))
    return report(rows)
