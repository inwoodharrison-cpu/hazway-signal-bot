"""Prospective candidate research; never sends orders or changes live thresholds."""
import json
import math
import time
from collections import Counter, defaultdict

VERSION="forward-v1"
BAR_INTEGRITY_VERSION="minute-integrity-v2"
HORIZON=24*3600
ENTRY_WINDOW=180
COST_PRICE=.25 # fixed research assumption, not an observed broker spread

def paper_result(sig, plan, minutes, reviewed_at, now):
    """Use only full minutes after review. Exact entry touch; conservative same-bar ordering."""
    start=(int(reviewed_at)//60+1)*60
    expiry=start+HORIZON
    if not minutes: return None
    # A provider's current incomplete/late minute is not a historical gap.
    # Ignore malformed clock values rather than letting one crash the whole
    # research worker. A missing expected minute is still a data gap.
    valid_times=[b.get("time") for b in minutes if isinstance(b,dict)
                 and isinstance(b.get("time"),(int,float)) and not isinstance(b["time"],bool)
                 and math.isfinite(b["time"]) and b["time"]%60==0]
    if not valid_times: return None
    now=min(now,max(valid_times)+60)
    if now<start+60: return None
    try:
        e,sl,t1,t2=(float(plan[k]) for k in ("entry","sl","tp1","tp2"))
        if sig["side"] not in ("BUY","SELL"): return {"status":"invalid"}
        sign=1 if sig["side"]=="BUY" else -1
        risk=sign*(e-sl)
        if not all(math.isfinite(x) and x>0 for x in (e,sl,t1,t2)) or not risk>0 or not 0<sign*(t1-e)<sign*(t2-e): return {"status":"invalid"}
    except (KeyError,TypeError,ValueError,OverflowError): return {"status":"invalid"}
    stop=sl; filled=False; partial=False
    by_time={}; bad_times=set()
    for b in minutes:
        if not isinstance(b,dict): continue
        ts=b.get("time")
        if not isinstance(ts,(int,float)) or isinstance(ts,bool) or not math.isfinite(ts) or ts%60: continue
        if not (start<=ts<expiry and ts+60<=now): continue
        try:
            hi,lo=float(b["high"]),float(b["low"])
            if not (math.isfinite(hi) and math.isfinite(lo) and 0<lo<=hi) or b.get("complete") is False:
                raise ValueError("invalid range")
            for key in ("open","close"):
                if key in b and not lo<=float(b[key])<=hi: raise ValueError("invalid OHLC")
            price_range={"high":hi,"low":lo}
            if ts in by_time and by_time[ts]!=price_range: bad_times.add(ts)
            by_time[ts]=price_range
        except (KeyError,TypeError,ValueError,OverflowError):
            bad_times.add(ts)
    for ts in range(start,min(expiry,int(now)//60*60),60):
        # Once the full entry window has elapsed, later missing candles cannot
        # retroactively make an unfilled order ambiguous.
        if not filled and ts>=start+ENTRY_WINDOW: return {"status":"unfilled"}
        b=by_time.get(ts)
        if b is None or ts in bad_times: return {"status":"data_gap"}
        if not filled:
            if not b["low"]<=e<=b["high"]: continue
            filled=True
            # A stop on the entry bar is conservatively counted; no target credit.
            if (b["low"]<=sl if sign==1 else b["high"]>=sl): return {"status":"SL","R":round(-1-COST_PRICE/risk,4),"tp1":False}
            continue
        hit_stop=b["low"]<=stop if sign==1 else b["high"]>=stop
        hit_1=b["high"]>=t1 if sign==1 else b["low"]<=t1
        hit_2=b["high"]>=t2 if sign==1 else b["low"]<=t2
        r1=sign*(t1-e)/risk; r2=sign*(t2-e)/risk
        if hit_stop: return {"status":"BE" if partial else "SL","R":round((.5*r1 if partial else -1)-COST_PRICE/risk,4),"tp1":partial}
        if hit_2: return {"status":"TP2","R":round(.5*r1+.5*r2-COST_PRICE/risk,4),"tp1":True}
        if hit_1 and not partial:
            partial=True; stop=e
    if not filled and now>=start+ENTRY_WINDOW: return {"status":"unfilled"}
    if now>=expiry: return {"status":"horizon_open" if filled else "unfilled"}
    return None

# Independent sampled quote diagnostics, not a replacement for the full-minute
# policy or a claim of actual broker fills. Executable sides include spread.
QUOTE_VERSION="oanda-market-sample-v2"
QUOTE_GAP=15
QUOTE_SCOPE=("First received OANDA bid/ask sample after a recorded decision; "
             "market-entry approximation, fixed plan stop and targets, half at TP1 "
             "then break-even and TP2; no extra latency, commission or slippage model. "
             "Sampled quotes are not complete exchange ticks or broker fills.")

def sampled_quote_result(sig, samples, decision, watermark):
    """Samples: (boot, seq, provider time, receipt time, bid, ask), ordered by receipt."""
    try:
        side=sig["side"]
        if side not in ("BUY","SELL"): return {"status":"invalid"}
        sign=1 if side=="BUY" else -1
        planned,stop,t1,t2=(float(sig[k]) for k in ("entry","sl","tp1","tp2"))
        if not all(math.isfinite(v) and v>0 for v in (planned,stop,t1,t2)) or not sign*(planned-stop)>0 or not 0<sign*(t1-planned)<sign*(t2-planned):
            return {"status":"invalid"}
        if not math.isfinite(decision) or not math.isfinite(watermark): return {"status":"invalid"}
    except (KeyError,TypeError,ValueError,OverflowError): return {"status":"invalid"}
    previous=None; entry=None; partial=False; first=None; n=0
    expiry=decision+HORIZON
    def done(status, r=None):
        result={"status":status,"samples":n,"observed_seconds":round(max(0,min(expiry,previous[3])-decision),3) if previous else 0}
        if r is not None: result.update(R=round(r,4),tp1=partial)
        if first is not None: result["entry_delay_s"]=round(first-decision,3)
        return result
    for row in samples:
        try:
            boot,seq,at,received,bid,ask=row
            if not boot or not isinstance(seq,int) or not all(math.isfinite(v) for v in (at,received,bid,ask)) or not 0<bid<=ask or not -3<=received-at<=QUOTE_GAP:
                return done("data_gap")
        except (TypeError,ValueError,OverflowError): return done("data_gap")
        if received<decision: continue
        if received>watermark: break
        if previous is None:
            if received-decision>QUOTE_GAP: return done("data_gap")
        else:
            pb,ps,pat,pr=previous
            if boot!=pb or seq!=ps+1 or at<pat or received<pr or received-pr>QUOTE_GAP: return done("data_gap")
        if received>=expiry:
            previous=(boot,seq,at,received)
            return done("horizon_open")
        previous=(boot,seq,at,received)
        n+=1
        executable=bid if sign==1 else ask
        if entry is None:
            first=received; entry=ask if sign==1 else bid
            risk=sign*(entry-stop)
            if not risk>0 or not 0<sign*(t1-entry)<sign*(t2-entry):
                return done("entry_outside_plan")
        r1=sign*(t1-entry)/risk; r2=sign*(t2-entry)/risk
        if sign*(executable-stop)<=0:
            # A stop can gap through its level; use observed executable quote.
            rest=sign*(executable-entry)/risk
            return done("BE" if partial else "SL", .5*r1+.5*rest if partial else rest)
        if sign*(executable-t2)>=0:
            partial=True
            return done("TP2", .5*r1+.5*r2)
        if not partial and sign*(executable-t1)>=0:
            partial=True; stop=entry
    if previous is None:
        return done("data_gap") if watermark>=decision+QUOTE_GAP else None
    if min(watermark,expiry)-previous[3]>QUOTE_GAP: return done("data_gap")
    return done("horizon_open") if watermark>=expiry else None

def quote_replay_schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS strategy_direct_quote_outcomes(
        case_id TEXT NOT NULL, version TEXT NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY(case_id,version))""")

def quote_replay_summary(con):
    exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='strategy_direct_quote_outcomes'").fetchone()
    current=dict((k,json.loads(r)) for k,r in con.execute("SELECT case_id,result FROM strategy_direct_quote_outcomes WHERE version=?",(QUOTE_VERSION,))) if exists else {}
    legacy=con.execute("SELECT COUNT(*) FROM strategy_direct_quote_outcomes WHERE version<>?",(QUOTE_VERSION,)).fetchone()[0] if exists else 0
    # Compare identical case IDs only; minute and quote models have different
    # entry/cost assumptions. Unresolved and legacy cases cannot enter the pair.
    minute_exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='strategy_direct_outcomes'").fetchone()
    paired=[]; exclusions=Counter()
    minute=dict((k,json.loads(r)) for k,r in con.execute("""SELECT m.case_id,m.result FROM strategy_direct_outcomes m
        JOIN strategy_direct_quote_outcomes q ON q.case_id=m.case_id WHERE q.version=?""",(QUOTE_VERSION,))) if minute_exists and exists else {}
    for key,q in current.items():
        m=minute.get(key)
        if "R" not in q: exclusions["quote_"+q.get("status","unknown")]+=1
        elif not m: exclusions["minute_missing"]+=1
        elif m.get("integrity_version")!=BAR_INTEGRITY_VERSION: exclusions["minute_legacy"]+=1
        elif "R" not in m: exclusions["minute_"+m.get("status","unknown")]+=1
        elif not all(isinstance(x["R"],(int,float)) and not isinstance(x["R"],bool) and math.isfinite(x["R"]) for x in (m,q)):
            exclusions["invalid_R"]+=1
        else: paired.append((m,q))
    return {"version":QUOTE_VERSION,"scope":QUOTE_SCOPE,"research_only":True,"legacy_outcomes":legacy,
            "matched_case_comparison":{"scope":"Current-version resolved outcomes on identical case IDs; distinct execution assumptions, descriptive only.",
                "pairs":len(paired),"exclusions":dict(exclusions),"minute":metrics([m for m,q in paired]),
                "quote":metrics([q for m,q in paired])},**metrics(list(current.values()))}


def entry_variants(sig):
    """Frozen alternative entries; keep original stop and targets. Paper only."""
    e=float(sig["entry"]); stop=float(sig["sl"]); sign=1 if sig["side"]=="BUY" else -1
    risk=sign*(e-stop)
    if not math.isfinite(risk) or risk<=0: return {}
    return {"retracement_"+str(int(p*100)):{"entry":round(e-sign*p*risk,2),"sl":stop,
            "tp1":sig["tp1"],"tp2":sig["tp2"]} for p in (.25,.5)}

def comparison_metrics(results):
    # Compare an eligible paired cohort, including missed entries as zero return.
    # Gaps, pending and open horizon outcomes do not establish a realised return.
    values=[r["R"] if "R" in r else 0.0 for r in results if "R" in r or r.get("status")=="unfilled"]
    return {**metrics(results),"classifiable":len(values),"unfilled":sum(r.get("status")=="unfilled" for r in results),
            "net_R_per_classifiable_candidate":round(sum(values)/len(values),4) if values else None,
            "stress_2x_cost_R":round(sum((r["R"]-r["cost_R"]) if "R" in r else 0.0 for r in results if "R" in r or r.get("status")=="unfilled")/len(values),4)
            if values and all("cost_R" in r for r in results if "R" in r) else None}

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS desk_forward(
       case_id TEXT NOT NULL, version TEXT NOT NULL, variant TEXT NOT NULL,
       result TEXT NOT NULL, PRIMARY KEY(case_id,version,variant))""")
    con.execute("""CREATE TABLE IF NOT EXISTS desk_delivery(
       signal_id INTEGER NOT NULL, channel TEXT NOT NULL, state TEXT NOT NULL,
       confirmation_age_s REAL, quote_age_s REAL, request_ms REAL,
       recorded_at REAL NOT NULL, PRIMARY KEY(signal_id,channel))""")

def advance(con, minutes, now):
    schema(con)
    if not minutes: return
    # Existing candidates may have been evaluated before this policy was frozen:
    # exclude them rather than retrospectively assigning them to the new cohort.
    exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone()
    if not exists: return
    rows=con.execute("SELECT case_id,evidence FROM desk_cases WHERE confirmed_at>=?",(int(now)-3*86400,)).fetchall()
    con.execute("DELETE FROM desk_forward WHERE case_id NOT IN (SELECT case_id FROM desk_cases)")
    done={(r[0],r[1]) for r in con.execute("""SELECT f.case_id,f.variant FROM desk_forward f
        JOIN desk_cases c ON c.case_id=f.case_id WHERE f.version=? AND c.confirmed_at>=?""",(VERSION,int(now)-3*86400))}
    for case_id,raw in rows:
        d=json.loads(raw)
        if d.get("forward_version")!=VERSION: continue
        sig=d["signal"]; ep=sig.get("execution_review") or {}
        plans={"original":sig}
        a=ep.get("alternative") or {}; targets=a.get("targets") or []
        if len(targets)>=2: plans["structural"]={**a,"tp1":targets[0]["price"],"tp2":targets[1]["price"]}
        if (sig.get("decision_audit") or {}).get("version")=="council-ablation-v1":
            plans.update(entry_variants(sig))
        for variant,plan in plans.items():
            if (case_id,variant) in done: continue
            r=paper_result(sig,plan,minutes,d["reviewed_at"],now)
            if r is not None:
                r["integrity_version"]=BAR_INTEGRITY_VERSION
                if "R" in r:
                    risk=abs(float(plan["entry"])-float(plan["sl"]))
                    if risk>0: r["cost_R"]=round(COST_PRICE/risk,6)
                con.execute("INSERT OR IGNORE INTO desk_forward VALUES(?,?,?,?)",(case_id,VERSION,variant,json.dumps(r)))

def delivery(con, sid, channel, state, confirmation_age, quote_age, request_ms):
    schema(con)
    con.execute("INSERT OR REPLACE INTO desk_delivery VALUES(?,?,?,?,?,?,?)",
                (sid,channel,state,confirmation_age,quote_age,request_ms,time.time()))

def metrics(results):
    states=Counter(x["status"] for x in results)
    rs=[x["R"] for x in results if "R" in x]
    n=len(rs)
    return {"resolved":n,"statuses":dict(states),"avg_R":round(sum(rs)/n,4) if n else None,
            "total_R":round(sum(rs),4) if n else None,
            "tp1_rate":round(sum(bool(x.get("tp1")) for x in results if "R" in x)/n,4) if n else None,
            "win_rate":round(sum(r>0 for r in rs)/n,4) if n else None}

def classified_result(result):
    """Reporting-only version and finite-R admissibility. Don't rewrite a row."""
    try:
        r=json.loads(result) if isinstance(result,str) else result
    except (ValueError,TypeError):r=None
    if not isinstance(r,dict) or not isinstance(r.get("status"),str):
        return "invalid",{"status":"invalid_or_missing_result"}
    r=dict(r)
    if "R" in r:
        value=r["R"]
        try:valid=type(value) in (int,float) and math.isfinite(value)
        except OverflowError:valid=False
        if not valid or r["status"] not in ("SL","BE","TP2","BE0","EOD"):return "invalid",{"status":"invalid_R"}
    if "cost_R" in r:
        try:cost_valid=type(r["cost_R"]) in (int,float) and math.isfinite(r["cost_R"]) and r["cost_R"]>=0
        except OverflowError:cost_valid=False
        if not cost_valid:r.pop("cost_R",None)
    if "tp1" in r and type(r["tp1"]) is not bool:r.pop("tp1",None)
    return ("current" if r.get("integrity_version")==BAR_INTEGRITY_VERSION else "legacy"),r

def _report_cohort():
    return {"groups":defaultdict(list),"votes":defaultdict(list),"pairs":defaultdict(dict),
            "challenged":defaultdict(list),"misses":defaultdict(list),"entry_pairs":defaultdict(dict)}

def _append_report(co,case_id,variant,d,r):
    if variant=="original":
        co["groups"]["all_reviewed"].append(r)
        h=(d.get("signal") or {}).get("head_challenge") or {}
        if h.get("version")=="head-challenge-v1":
            if d.get("decision")=="TAKE":
                co["challenged"]["baseline_approved"].append(r)
                if h.get("verdict")=="would hold":
                    co["challenged"]["challenger_would_hold"].append(r)
                    for reason in h.get("failed",[]):co["misses"][reason].append(r)
                else:co["challenged"]["challenger_retained"].append(r)
            else:co["challenged"]["baseline_rejected"].append(r)
        score=d.get("score")
        if d.get("decision")=="TAKE" and type(score) in (int,float) and math.isfinite(score):
            for threshold in (6,7,8,9,10):
                if score>=threshold:co["groups"]["approved_score_ge_"+str(threshold)].append(r)
        if "R" in r:
            sig=d.get("signal") or {}; side=sig.get("side")
            by_role=defaultdict(set)
            for v in d.get("votes") or []:
                if isinstance(v,dict) and isinstance(v.get("agent"),str) and v.get("dir") in ("BUY","SELL","NEUTRAL"):
                    by_role[v["agent"]].add((v["dir"],bool(v.get("veto"))))
            for role, choices in by_role.items():
                if len(choices)!=1:continue
                direction,veto=next(iter(choices))
                if veto or direction not in ("BUY","SELL") or side not in ("BUY","SELL"):continue
                co["votes"][role].append((direction==side,r["R"]))
    if "R" in r:co["pairs"][case_id][variant]=r
    if ((d.get("signal") or {}).get("decision_audit") or {}).get("version")=="council-ablation-v1":
        co["entry_pairs"][case_id][variant]=r

def _finalize_report(co,legacy=False):
    groups,challenged=co["groups"],co["challenged"]
    for t in (6,7,8,9,10):groups.setdefault("approved_score_ge_"+str(t),[])
    groups.setdefault("all_reviewed",[])
    for k in ("baseline_approved","challenger_would_hold","challenger_retained","baseline_rejected"):challenged.setdefault(k,[])
    paired=[p for p in co["pairs"].values() if "original" in p and "structural" in p]
    entry={}
    for mode in ("retracement_25","retracement_50"):
        both=[p for p in co["entry_pairs"].values() if all(k in p and ("R" in p[k] or p[k].get("status")=="unfilled") for k in ("original",mode))]
        entry[mode]={"pairs":len(both),"original":comparison_metrics([p["original"] for p in both]),
                     "alternative":comparison_metrics([p[mode] for p in both])}
    mean=lambda xs:round(sum(xs)/len(xs),4) if xs else None
    votes={}
    for role,vals in co["votes"].items():
        agree=[v for yes,v in vals if yes];oppose=[v for yes,v in vals if not yes]
        votes[role]={"resolved_votes":len(vals),"agreement":len(agree),"opposition":len(oppose),
                     "agreement_candidate_mean_R":mean(agree),"opposition_candidate_mean_R":mean(oppose),
                     "signed_outcome_R":None,"scope":"Original candidate R by vote direction, not reverse hypothetical trade or causal role P&L."}
    label="Legacy basis/integrity unverified; descriptive historical records only." if legacy else "Current minute-integrity cohort only."
    return {"score_groups":{k:metrics(v) for k,v in groups.items()},
            "paired_execution":{"pairs":len(paired),"original":metrics([p["original"] for p in paired]),"structural":metrics([p["structural"] for p in paired])},
            "entry_comparison":entry,"directional_vote_diagnostics":votes,
            "head_challenge":{"version":"head-challenge-v1","groups":{k:metrics(v) for k,v in challenged.items()},
                "failed_checks":{k:metrics(v) for k,v in co["misses"].items()},"scope":label+" Candidate outcomes overlap; no production veto added."}}

def report(con):
    schema(con)
    current,legacy=_report_cohort(),_report_cohort()
    cases=0;coverage=Counter()
    exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone()
    if exists:
        for case_id,variant,raw,result in con.execute("""SELECT c.case_id,f.variant,c.evidence,f.result
              FROM desk_forward f JOIN desk_cases c ON c.case_id=f.case_id WHERE f.version=?""",(VERSION,)):
            try:d=json.loads(raw)
            except (TypeError,ValueError):d=None
            if not isinstance(d,dict):coverage["malformed_case"]+=1;continue
            if variant=="original":cases+=1
            cls,r=classified_result(result);coverage[cls]+=1
            if cls=="invalid":continue
            _append_report(current if cls=="current" else legacy,case_id,variant,d,r)
    cohort=0
    if exists:
        for row in con.execute("SELECT evidence FROM desk_cases"):
            try:
                d=json.loads(row[0])
                if isinstance(d,dict) and d.get("forward_version")==VERSION:cohort+=1
            except (TypeError,ValueError):continue
    rows=[dict(r) for r in con.execute("""SELECT channel,state,confirmation_age_s,quote_age_s,request_ms,recorded_at
        FROM desk_delivery ORDER BY recorded_at DESC LIMIT 200""")]
    from decision_audit import report as decision_report
    return {"version":VERSION,"minute_integrity":{"version":BAR_INTEGRITY_VERSION,"counts":dict(coverage),
             "scope":"Current-version-only primary comparisons. Legacy-only paired groups are descriptive, mixed pairs are not admitted, invalid outcomes excluded. No promotion."},
            **_finalize_report(current),"legacy_descriptive":_finalize_report(legacy,legacy=True),
            "decision_audit":decision_report(con,VERSION),"scope":"Forward paper candidates only; no broker fills. Overlapping thresholds and correlated setups, not independent samples.",
            "assumptions":{"entry_window_s":ENTRY_WINDOW,"horizon_s":HORIZON,"fixed_cost_price":COST_PRICE,"same_bar":"stop first; no target credit on entry bar"},
            "cohort_candidates":cohort,"pending_candidates":max(0,cohort-cases),"closed_or_classified_candidates":cases,
            "delivery_recent":rows,"minimum_sample_warning":"Do not promote rules on these descriptive statistics alone; require independent chronological validation and realistic execution costs."}
