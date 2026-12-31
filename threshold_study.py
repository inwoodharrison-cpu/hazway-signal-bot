"""Parallel point-in-time paper threshold experiment. Never writes the trade ledger."""
from collections import defaultdict
import json
from desk_forward import metrics
from strong_policy import TECHNICAL,LOCATION

VERSION="paper-threshold-v2-causal-tech"
LEGACY_VERSION="paper-threshold-v1"
CONFIGS={"strict_8_80":(8,80),"balanced_7_75":(7,75),"score8_support70":(8,70),"score7_support70":(7,70),"score6_support70":(6,70),"score6_support75":(6,75),"score9_support80":(9,80)}

OPPOSITION_CONFIGS={"majority_8_80":(8,80),"majority_7_75":(7,75),"majority_7_70":(7,70)}

FAMILY_CONFIGS={"family_reversal_8_80":(8,80),"family_reversal_7_75":(7,75),"family_breakout_7_75":(7,75),"family_pullback_7_75":(7,75)}
OVERLAP_CONFIGS={"no_analyst_double_count_8_80":(8,80),"no_analyst_double_count_7_75":(7,75)}

def compare(sig,votes,reg,accuracy,score,plan,baseline_min=8):
    import council
    results={}
    technical={v["agent"] for v in votes if v["agent"] in TECHNICAL and v["dir"]==sig["side"] and v["conf"]>=55 and not v.get("veto")}
    opposing={v["agent"] for v in votes if v["agent"] in TECHNICAL and v["dir"] in ("BUY","SELL") and v["dir"]!=sig["side"] and v["conf"]>=55}
    common=[]
    if any(v.get("veto") for v in votes) or not any(v["agent"]=="risk" and not v.get("veto") for v in votes): common.append("risk/news veto or missing approval")
    if plan.get("state")!="reviewed": common.append("execution evidence unavailable")
    if len(technical)<2 or not technical&LOCATION: common.append("technical/location confirmation")
    # Research only: require a technical majority and no high-confidence opposition.
    strong_against=any(v["agent"] in opposing and v["conf"]>=75 for v in votes)
    family=str(sig.get("strat") or sig.get("setup") or "").lower()
    reversal=any(k in family for k in ("liquidity sweep","sweep into","reversal"))
    breakout=any(k in family for k in ("breakout","opening range","donchian","squeeze","orb"))
    pullback="pullback" in family
    for label,(minimum,support) in {**CONFIGS,**OPPOSITION_CONFIGS,**FAMILY_CONFIGS,**OVERLAP_CONFIGS,"configured_baseline":(baseline_min,80)}.items():
        weighted_votes=[v for v in votes if v["agent"]!="analyst" or v.get("veto")] if label in OVERLAP_CONFIGS else votes
        d=council.decide(sig,weighted_votes,reg,accuracy,th={"full":support,"half":support})
        reasons=common.copy()
        family_exception=label.startswith("family_reversal") and reversal and {"liquidity","smc"} <= technical and opposing <= {"structure"} and not strong_against
        if label.startswith("family_reversal") and not reversal: reasons.append("outside reversal research family")
        if label.startswith("family_breakout") and (not breakout or "structure" not in technical or not technical & {"atlas","smc"}): reasons.append("breakout family / structure and location confirmation")
        if label.startswith("family_pullback") and (not pullback or "structure" not in technical or not technical & {"smc","atlas"} or reg.get("dir") != ("up" if sig["side"]=="BUY" else "down")): reasons.append("pullback family / trend and location confirmation")
        if opposing and not family_exception and (label not in OPPOSITION_CONFIGS or strong_against or len(technical)<=len(opposing)):
            reasons.append("opposing technical evidence")
        if score<minimum: reasons.append("quant floor")
        if d["verdict"]!="TAKE" or d["support"]<support: reasons.append("council support")
        results[label]={"eligible":not reasons,"reasons":reasons,"score":score,"support":d["support"]}
    return {"version":VERSION,"configs":results}

def report(rows):
    from collections import Counter
    groups=defaultdict(list); blocked=defaultdict(Counter); extra=defaultdict(list)
    observed=0;legacy=0
    coverage=defaultdict(int)
    for study,result in rows:
        if study.get("version")!=VERSION:
            if study.get("version")==LEGACY_VERSION:legacy+=1
            continue
        observed+=1
        configs=study.get("configs",{})
        baseline=configs.get("configured_baseline",{}).get("eligible")
        for k,c in configs.items():
            coverage[k]+=1
            if c["eligible"]:
                groups[k].append(result)
                if not baseline: extra[k].append(result)
            else: blocked[k].update(c["reasons"])
    return {"version":VERSION,"observed":observed,"legacy_observed_excluded":legacy,"groups":{k:{"observed":coverage[k],"eligible":len(groups[k]),**metrics(groups[k]),"tp2_rate":sum(r["status"]=="TP2" for r in groups[k])/sum("R" in r for r in groups[k]) if any("R" in r for r in groups[k]) else None,"additional_vs_configured":metrics(extra[k]),"blocked":dict(blocked[k])} for k in [*CONFIGS,*OPPOSITION_CONFIGS,*FAMILY_CONFIGS,*OVERLAP_CONFIGS,"configured_baseline"]},"scope":"Same observed candidates and fixed original paper entry; overlapping cohorts, not portfolio returns. Safety vetoes and entry-location requirements retained; majority variants test moderate technical disagreement. No automatic promotion."}

def official_report(con):
    from desk_forward import VERSION as FORWARD
    exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone()
    rows=[]
    timing=defaultdict(list)
    timing_seen=defaultdict(int)
    if exists:
        for raw,outcome in con.execute("""SELECT c.evidence,f.result FROM desk_cases c LEFT JOIN desk_forward f
                    ON c.case_id=f.case_id AND f.version=? AND f.variant='original'""",(FORWARD,)):
            d=json.loads(raw); sig=d.get("signal") or {}; result=json.loads(outcome) if outcome else {"status":"pending"}
            rows.append((sig.get("threshold_study") or {},result))
            study=sig.get("timing_study") or {}
            for age in ("150","180","300"):
                if age not in study: continue
                timing_seen[age]+=1
                if study[age].get("block") is None: timing[age].append(result)
                if age!="150" and study.get("150",{}).get("block")=="confirmation unclosed or expired" and study[age].get("block") is None:
                    timing["recovered_"+age].append(result)
    out=report(rows)
    out["timing_only"]={"scope":"Observed council cases only; original forward outcome, other approval gates not implied; not a simulated extended fill window.","groups":{age:{"observed":timing_seen[age.replace("recovered_","")],"timing_pass":len(timing[age]),**metrics(timing[age])} for age in ("150","180","300","recovered_180","recovered_300")}}
    return out

def assess_research(S,hits,minutes,observed):
    """Read-only broader scanner assessment; missing daily trend explicitly unverified."""
    if not hits: return
    import council, smc, time
    from strong_policy import complete_fives,timing_block
    from desk_accountability import usable_intel,calendar_block
    from execution_plan import review
    A=S.agents
    c=complete_fives(minutes)
    if not c: return
    st=A.get_settings(S)
    intel=usable_intel(A.INTEL,A.EVIDENCE_STAMPS,observed)
    intel.update(structure=smc.structure(c),liquidity=smc.liquidity(c),smc=smc.smc(c))
    cal=calendar_block(A.NEWS,observed)
    news={} if cal else dict(A.NEWS)
    reg=intel.get("regime") or {}
    quote=S.shared_quote()
    for x in hits:
        try:
            sig={**x,"symbol":"XAUUSD","setup":"SNIPER · "+x["strat"]}
            rb=A.hedge(S,sig,st) or cal or timing_block(sig,minutes,time.time(),quote,S.ZONE_PCT)
            score,parts=A.quant_score(sig,c,None,intel,news)
            row=next((r for r in ((st.get("leaderboard") or {}).get("rows") or []) if r["strategy"]==x["strat"]),None)
            votes=council.collect(sig,{"intel":intel,"news":news,"row":row,"vault_ok":A.vault_ok(x["strat"]),"copy_same":None,"risk_block":rb,"score":score,"parts":parts,"reg":reg})
            plan=review(sig,minutes,quote,None,S.MAX_SL_PIPS*(2.5 if str(x["tf"])=="60" else 1),S.PIP)
            x["threshold_study"]=compare(sig,votes,reg,st.get("agent_accuracy") or {},score,plan,st["min_score"])
            x["threshold_study"]["daily_trend"]="unavailable in research snapshot; zero points"
        except Exception as e:
            x["threshold_study"]={"state":"unavailable","reason":type(e).__name__}
