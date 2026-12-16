"""Read-only per-role observed evidence; no invented outcomes or causal attribution."""
import json
from collections import defaultdict
from desk_accountability import ROLES

def report(con):
    rows={k:{"department":v[0],"job":v[1],"votes_recorded":0,"agreement_outcomes":[],"opposition_outcomes":[],"vetoes":0} for k,v in ROLES.items()}
    total=0
    exists=lambda table: bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())
    if exists("desk_cases"):
        has_forward=exists("desk_forward")
        for cid,raw in con.execute("SELECT case_id,evidence FROM desk_cases ORDER BY confirmed_at DESC LIMIT 500"):
            try: d=json.loads(raw)
            except (TypeError,ValueError): continue
            sig=d.get("signal") or {}; result={}
            if has_forward:
                r=con.execute("SELECT result FROM desk_forward WHERE case_id=? AND version='forward-v1' AND variant='original'",(cid,)).fetchone()
                if r:
                    try: result=json.loads(r[0])
                    except (TypeError,ValueError): pass
            total+=1; seen=set()
            for v in d.get("votes") or []:
                key=v.get("agent")
                if key not in rows or key in seen: continue
                seen.add(key); x=rows[key]; x["votes_recorded"]+=1
                if v.get("veto"): x["vetoes"]+=1; continue
                if v.get("dir") not in ("BUY","SELL") or sig.get("side") not in ("BUY","SELL"): continue
                if not isinstance(result.get("R"),(int,float)): continue
                k="agreement_outcomes" if v["dir"]==sig["side"] else "opposition_outcomes"
                x[k].append(result["R"])
    for x in rows.values():
        for k in ("agreement_outcomes","opposition_outcomes"):
            vals=x[k]; x[k]={"resolved":len(vals),"candidate_mean_R":round(sum(vals)/len(vals),4) if vals else None}
        x["assessment"]="Recorded votes only; candidate outcomes are not individual trading P&L" if x["votes_recorded"] else "No recorded directional/veto assessment in this cohort"
    return {"cases_examined":total,"roles":rows,"scope":"Latest 500 recorded council cases, forward original paper outcomes only. No reverse hypothetical trades, causal scores or agent promotion."}

def install(S):
    from fastapi.responses import JSONResponse
    from contextlib import closing
    @S.app.get("/api/desk/agent-evidence")
    def evidence():
        with closing(S.db()) as con:
            con.execute("PRAGMA query_only=ON")
            con.execute("PRAGMA busy_timeout=250")
            return JSONResponse(report(con),headers={"Cache-Control":"no-store"})
