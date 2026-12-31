"""Read-only per-role observed evidence; no invented outcomes or causal attribution."""
import json
import math
import time
from collections import Counter
from desk_accountability import ROLES, age_of
from desk_forward import VERSION as FORWARD_VERSION, BAR_INTEGRITY_VERSION

def _object(raw):
    try:
        x=json.loads(raw)
        return x if isinstance(x,dict) else {}
    except (TypeError,ValueError): return {}

def _finite_R(result):
    r=result.get("R")
    try:return type(r) in (int,float) and math.isfinite(r)
    except (TypeError,OverflowError):return False

def _summary(vals):
    n=len(vals)
    try:mean=math.fsum(v/n for v in vals) if n else None
    except (OverflowError,ValueError):mean=None
    return {"resolved":n,"candidate_mean_R":round(mean,4) if mean is not None and math.isfinite(mean) else None}

def pipeline_receipts(con,now):
    """Bounded durable work counts, separate from role votes and heartbeat."""
    from scanner.scan_funnel import _funnel
    scope="Recent persisted shared-pipeline receipts, not independent agent activity, unique trades or P&L."
    out={"window_hours":3,"scope":scope,"signal_scan":{"state":"unavailable"},"research_scan":{"state":"unavailable"}}
    exists=lambda table: bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())
    def rows(table,clock):
        # Table/clock names are fixed below; no external SQL input.
        return con.execute(f"SELECT {clock},CASE WHEN length(CAST(evidence AS BLOB))<=65536 THEN evidence END FROM {table} WHERE {clock}>=? AND {clock}<=? ORDER BY {clock} DESC LIMIT 500",(now-10800,now))
    if exists("training_scan_audit"):
        c=Counter();latest=None
        for at,raw in rows("training_scan_audit","at"):
            c["inspected"]+=1;d=_object(raw);f=_funnel(d.get("funnel"))
            if not f:c["unknown_or_legacy"]+=1;continue
            c["verified_scan_receipts"]+=1
            c["armed_cycles"]+=int(f["armed"]>0)
            c["detected_candidate_cycles"]+=f["detected"]
            c["timing_held"]+=f["timing_held"]
            if f["mode"]=="strategy_direct":
                c["direct_attempts"]+=f["attempted"];c["published"]+=f["published"];c["pending"]+=f["pending"]
            if latest is None:latest=at
        out["signal_scan"]={"state":"recorded","latest_at":latest,**{k:c[k] for k in ("inspected","unknown_or_legacy","verified_scan_receipts","armed_cycles","detected_candidate_cycles","timing_held","direct_attempts","published","pending")}}
    if exists("all_session_scan_audit"):
        c=Counter();latest=None
        for at,raw in rows("all_session_scan_audit","checkpoint"):
            c["inspected"]+=1;d=_object(raw)
            if d.get("provider")!="oanda" or not isinstance(d.get("checked"),list):
                c["unknown_or_legacy"]+=1;continue
            c["oanda_research_receipts"]+=1;c["strategy_checks"]+=len({x for x in d["checked"] if isinstance(x,str)})
            w=d.get("candidate_watch")
            w=w if isinstance(w,dict) else {}
            ids=w.get("checked_ids")
            if isinstance(ids,list) and all(isinstance(x,str) for x in ids) and len(set(ids))==len(ids)==w.get("checked"):
                c["candidate_watch_checks"]+=len(ids)
            if latest is None:latest=at
        out["research_scan"]={"state":"recorded","latest_at":latest,**{k:c[k] for k in ("inspected","unknown_or_legacy","oanda_research_receipts","strategy_checks","candidate_watch_checks")}}
    return out

def report(con, transfers=(), now=None):
    rows={k:{"department":v[0],"job":v[1],"votes_recorded":0,"agreement_outcomes":[],"opposition_outcomes":[],
        "legacy_agreement_outcomes":[],"legacy_opposition_outcomes":[],"vetoes":0,
        "veto_outcomes":[],"legacy_veto_outcomes":[],"neutral_votes":0,"conflicting_votes":0,"unresolved_votes":0,
        "transfers":{"sent":0,"received":0,"kinds":Counter(),"last_age_s":None}} for k,v in ROLES.items()}
    total=0; excluded=Counter();technical_versions=Counter()
    exists=lambda table: bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())
    if exists("desk_cases"):
        if exists("desk_forward"):
            cases=con.execute("""SELECT c.evidence,f.result FROM desk_cases c
                LEFT JOIN desk_forward f ON f.case_id=c.case_id AND f.version=? AND f.variant='original'
                ORDER BY c.confirmed_at DESC,c.case_id DESC LIMIT 500""",(FORWARD_VERSION,))
        else:
            cases=con.execute("SELECT evidence,NULL FROM desk_cases ORDER BY confirmed_at DESC,case_id DESC LIMIT 500")
        for raw,outcome in cases:
            d=_object(raw); result=_object(outcome)
            if not d:
                excluded["malformed_case"]+=1; continue
            sig=d.get("signal")
            sig=sig if isinstance(sig,dict) else {}
            total+=1; recorded={}
            from smc import TECHNICAL_VERSION
            versions=sig.get("technical_evidence_versions") or {}
            if not isinstance(versions,dict):versions={}
            category="current verified context version" if all(versions.get(k)==TECHNICAL_VERSION for k in ("structure","liquidity","smc")) else "missing or mixed technical context version"
            technical_versions[category]+=1
            cohort="current" if result.get("integrity_version")==BAR_INTEGRITY_VERSION else "legacy"
            if not result: excluded["unresolved_or_malformed_outcome"]+=1
            elif not _finite_R(result): excluded["no_finite_resolved_R"]+=1
            else: excluded[cohort+"_resolved"]+=1
            votes=d.get("votes")
            for v in votes if isinstance(votes,list) else []:
                if not isinstance(v,dict): continue
                key=v.get("agent")
                if not isinstance(key,str) or key not in rows: continue
                # Collapse identical direction/veto evidence but never select a
                # convenient side from conflicting records for the same role.
                direction=v.get("dir")
                direction=direction if isinstance(direction,str) and direction in ("BUY","SELL","NEUTRAL") else None
                flag=v.get("veto",False)
                flag=flag if type(flag) is bool else None
                recorded.setdefault(key,set()).add((direction,flag))
            for key,choices in recorded.items():
                x=rows[key]; x["votes_recorded"]+=1
                if len(choices)!=1 or any(flag is None for _,flag in choices):
                    x["conflicting_votes"]+=1;continue
                direction,veto=next(iter(choices))
                if veto:
                    x["vetoes"]+=1
                    if _finite_R(result):x[("legacy_" if cohort=="legacy" else "")+"veto_outcomes"].append(result["R"])
                    else:x["unresolved_votes"]+=1
                    continue
                if direction=="NEUTRAL":x["neutral_votes"]+=1;continue
                if direction not in ("BUY","SELL") or sig.get("side") not in ("BUY","SELL") or not _finite_R(result):
                    x["unresolved_votes"]+=1;continue
                k="agreement_outcomes" if direction==sig["side"] else "opposition_outcomes"
                if cohort=="legacy": k="legacy_"+k
                x[k].append(result["R"])
    # Actual bounded in-process transfers; no note/price data or invented agent
    # relationships. Heartbeats and events do not establish independent reasoning.
    now=time.time() if now is None else now
    seen=set(); transfer_count=0
    for v in list(transfers)[:240]:
        if not isinstance(v,dict): continue
        key=v.get("id"); sender=v.get("agent"); recipient=v.get("recipient")
        if not isinstance(key,str) or not key or key in seen or not isinstance(sender,str) or not isinstance(recipient,str):
            continue
        if sender not in rows or recipient not in rows or sender==recipient or v.get("status")!="ok": continue
        age=age_of(v.get("t"),now)
        if age is None: continue
        seen.add(key);transfer_count+=1
        kind=v.get("kind")
        kind=kind[:60] if isinstance(kind,str) and kind else "unspecified"
        for role,field in ((sender,"sent"),(recipient,"received")):
            t=rows[role]["transfers"];t[field]+=1;t["kinds"][kind]+=1
            age=round(max(0,age),1)
            if t["last_age_s"] is None or age<t["last_age_s"]: t["last_age_s"]=age
    for x in rows.values():
        for k in ("agreement_outcomes","opposition_outcomes","legacy_agreement_outcomes","legacy_opposition_outcomes","veto_outcomes","legacy_veto_outcomes"):
            x[k]=_summary(x[k])
        x["transfers"]["kinds"]=dict(x["transfers"]["kinds"])
        x["assessment"]="Recorded votes only; candidate outcomes are not individual trading P&L" if x["votes_recorded"] else "No recorded directional/veto assessment in this cohort"
    role_coverage={"registered_roles":len(rows),"roles_with_recorded_votes":sum(x["votes_recorded"]>0 for x in rows.values()),
                   "roles_with_current_directional_outcomes":sum(x["agreement_outcomes"]["resolved"]+x["opposition_outcomes"]["resolved"]>0 for x in rows.values()),
                   "roles_with_current_veto_outcomes":sum(x["veto_outcomes"]["resolved"]>0 for x in rows.values()),
                   "roles_with_observed_transfers":sum(x["transfers"]["sent"]+x["transfers"]["received"]>0 for x in rows.values()),
                   "conflicting_vote_cases_by_role":sum(x["conflicting_votes"] for x in rows.values()),
                   "scope":"Observed candidate-role pairs, not independent roles' P&L, not attribution or proof of incremental benefit."}
    return {"cases_examined":total,"roles":rows,"role_coverage":role_coverage,"forward_integrity":{"version":BAR_INTEGRITY_VERSION,"counts":dict(excluded),
        "scope":"Current-version finite original paper R in unprefixed assessments; legacy results are separately descriptive."},
        "technical_context_versions":dict(technical_versions),"operational_receipts":pipeline_receipts(con,now),"learning":"Research associations only. Opposing stopped calls is not evidence of profitable reverse trades; no automatic weight promotion.",
        "transfer_coverage":{"recorded_events":transfer_count,"scope":"Up to 240 valid recent transfers from the current process; not persistent history or causal proof."},
        "scope":"Latest 500 recorded council cases, forward original paper outcomes only. Veto R describes the original hypothetical candidate, not a trade taken or prevented by the role. No reverse hypothetical trades, causal scores or agent promotion."}

def install(S):
    from fastapi.responses import JSONResponse
    from contextlib import closing
    @S.app.get("/api/desk/agent-evidence")
    def evidence():
        with closing(S.db()) as con:
            con.execute("PRAGMA query_only=ON")
            con.execute("PRAGMA busy_timeout=250")
            return JSONResponse(report(con,list(getattr(S,"DESK_TRANSFERS",()))),headers={"Cache-Control":"no-store"})
