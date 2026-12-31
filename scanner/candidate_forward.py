"""Exact current registry identity -> observed forward paper model outcomes.

No history, generic detector duplicates, cross-profile target selection or
execution. Read-only and aggregate; never promote a candidate.
"""
import json
import time
from collections import Counter, defaultdict
from . import target_study as T

VERSION="candidate-forward-evidence-v1"
MODES={"structural 60–100p":100,"aligned wider structural 100–200p":200}
SCOPE="Exact registry ID and selected TP1/cap, causal next-open paper model; costs and outcomes modeled, not historical backtest or actual trades. Sessions and candidates may overlap. No automatic promotion."

def _metrics(rows):
    known=[];stress=[];hits=0;days=set();resolved_days=set()
    for s,v,day in rows:
        days.add(day)
        hits+=v.get("tp1_hit") is True
        if v.get("status")=="open" or not T.number(v.get("net_R")):continue
        r=v["net_R"];known.append(r);resolved_days.add(day)
        risk=s.get("risk");spread=s.get("spread")
        if T.number(risk) and risk>0 and T.number(spread) and spread>=0:
            stress.append(r-(.1+.5*spread)/risk)
    n=len(rows);k=len(known);stressed=sum(stress) if k and len(stress)==k else None
    screen=bool(n>=30 and k>=30 and len(resolved_days)>=10 and hits/n>=.75 and k/n>=.8 and stressed is not None and stressed>0)
    return {"entered":n,"resolved":k,"unknown_or_open":n-k,"tp1_hits":hits,"tp1_lower_bound":round(hits/n,4) if n else None,
            "wilson_lower_95":T.wilson_lower(hits,n),"observed_utc_days":len(days),"resolved_utc_days":len(resolved_days),
            "known_R":round(sum(known),4) if known else None,"stressed_R":round(stressed,4) if stressed is not None else None,
            "research_screen":screen}

def summary(db,candidates,now=None):
    now=time.time() if now is None else now
    by_name={c["forward_name"]:c for c in candidates}
    out={c["id"]:{"version":VERSION,"state":"unavailable","activation":False,"scope":SCOPE,
         "target_pips":c["profile"].get("tp1_pips"),"cap_pips":MODES.get(c["profile"].get("mode"))} for c in candidates}
    if not by_name:return out
    try:
        with db() as con:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prospective_target_cases'").fetchone():
                for v in out.values():v["state"]="awaiting forward study"
                return out
            qs=",".join("?" for _ in by_name)
            rows=con.execute(f"""SELECT strategy,session,observed,state,done FROM prospective_target_cases
                WHERE version=? AND strategy IN ({qs}) AND observed>=? AND observed<=?
                ORDER BY observed,id""",(T.VERSION,*by_name,now-T.RETENTION,now)).fetchall()
    except Exception:return out
    data=defaultdict(list);sessions=defaultdict(lambda:defaultdict(list));counts=defaultdict(Counter);hold_reasons=defaultdict(Counter)
    for name,session,observed,raw,done in rows:
        c=by_name[name];key=c["id"];cap=out[key]["cap_pips"];target=out[key]["target_pips"]
        if cap is None or target not in T.TARGETS:continue
        count=counts[key]
        try:
            s=json.loads(raw)
            if s.get("version")!=T.VERSION or s.get("strategy")!=name or s.get("session")!=session or s.get("observed")!=observed or not T.number(observed):
                raise ValueError("mismatched stored identity")
            if s.get("cap_pips") not in (None,cap):
                count["other_cap"]+=1;continue
            count["observed"]+=1
            if s.get("entered") is not True:
                count["pending_entry" if not done else "held_or_unfilled"]+=1
                if done:
                    reason=s.get("reason")
                    safe_reasons={"next open outside original chase allowance","next open risk outside selected research cap",
                        "entry outside original zone or invalidated","over 100-pip structural stop; strict four-timeframe alignment absent",
                        "stop outside research cap","structural policy held","incomplete structural candles","fresh post-confirmation OANDA quote unavailable",
                        "invalid protective stop","invalid target geometry","missing entry minute","own-exit strategy excluded from generic target study",
                        "research preparation budget","invalid research evidence"}
                    hold_reasons[key][reason if isinstance(reason,str) and reason in safe_reasons else "unclassified hold"]+=1
                continue
            if s.get("cap_pips")!=cap:raise ValueError("unknown entered cap")
            v=s.get("variants",{}).get(str(target))
            if not isinstance(v,dict):raise ValueError("missing selected variant")
            day=int(observed)//86400
            data[key].append((s,v,day));sessions[key][session].append((s,v,day))
        except (ValueError,TypeError,AttributeError,KeyError,OverflowError):
            count["unknown_records"]+=1
    for key,v in out.items():
        if v["cap_pips"] is None or v["target_pips"] not in T.TARGETS:
            v["state"]="unsupported profile";continue
        k=counts[key]
        v.update(state="recorded",**{n:k[n] for n in ("observed","held_or_unfilled","pending_entry","other_cap","unknown_records")},
                 hold_reasons=dict(hold_reasons[key]),**_metrics(data[key]),sessions=[{"session":s,**_metrics(rs)} for s,rs in sorted(sessions[key].items())])
        if k["unknown_records"]:v["research_screen"]=False
    return out
