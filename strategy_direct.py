"""Paper-only Strategy Direct authorization and audit. No broker execution."""
import os
import json
import time
import math
from collections import defaultdict
from datetime import datetime, timezone
from statistics import mean, stdev
from strong_policy import confirmed_at, closed_minutes, complete_fives

VERSION = "strategy-direct-v1"
TOKEN = object()  # process-local capability, never accepted from JSON

def enabled(mode):
    # The owner-approved focus strategies are published as tested, with the council advisory.
    return mode == "paper" and "1" in (os.getenv("HAZWAY_STRATEGY_DIRECT", "0"), os.getenv("HAZWAY_FOCUS", "1"))

def authorized(mode, token):
    return enabled(mode) and token is TOKEN

def requirements(fn, params):
    # Descriptions of the predicates already implemented by the strategy,
    # not a second generic checklist or a confidence score.
    rules = {
        "ema_pullback": ["Fast/slow EMA trend and close on trend side of slow EMA", "Fast EMA crossed back in trend direction after pullback", "Four-bar extreme touched fast EMA"],
        "donchian": ["Close beyond prior Donchian range", "Close on directional side of EMA200"],
        "asia_breakout": ["Asia range has at least 40 bars", "First close outside Asia range in programmed trading window"],
        "rsi2": ["RSI(2) reaches configured directional extreme", "Close on directional side of EMA200"],
        "bb_squeeze": ["Prior bandwidth within 110% of 100-bar minimum", "Close outside directional Bollinger band"],
        "pdh_sweep": ["Prior-day extreme swept", "Close back inside prior-day extreme"],
        "macd_trend": ["MACD crosses signal line in trend direction", "MACD on pullback side of zero", "Close on directional side of EMA200"],
        "sd_zone": ["Higher-timeframe tight base and displacement establish known zone", "First return to unbroken zone", "Touch and close outside zone in rejection direction"],
        "swing_sweep": ["Previously confirmed swing within lookback", "Swing extreme swept", "Close back inside swing"],
        "key_zone": ["At least two key levels cluster within programmed tolerance", "Open outside, wick into, close outside same side", "Zone not used in prior six hours"],
        "sdp_sweep": ["Confirmed trendline pivot and sweep within lookback", "Close crosses opposite confirmed structure", "Programmed SDP London-clock session"],
        "london_range_mid": ["Complete 00:00-07:00 UK range", "First 15m close outside the range before 10:00 UK with a body of at least half the candle"],
        "vwap_pullback": ["Warm-up bars of the day done and the last 6 closes all on one side of the day's VWAP", "Bar dips back to VWAP and closes away from it in the trend direction, in the candle's direction"],
        "sweep_wick": ["Confirmed swing high/low from the last 40 bars swept", "Close back inside the swing with a rejection wick of at least 0.6 ATR", "Closed inside the programmed 07:00-17:00 UTC window"],
        "reaction_zone": ["Strong higher-timeframe breakout candle leaves a zone (last opposite-coloured candle before it)", "Fresh zone: not yet closed through and not yet revisited", "Price enters the zone from outside and closes back out the right way (reaction candle)"],
        "asia_sweep_bos": ["Complete 00:00-07:00 UTC Asian range", "Range high/low swept inside the programmed London-open window", "Close breaks the last 6 bars' structure the other way and back inside the range"],
        "time_range_break": ["Complete frozen programmed UTC range", "First 15m close beyond the range before the programmed cut-off, one per side per day"],
        "ny_orb": ["08:20 ET candle sets non-doji direction", "Existing detector requires a subsequent bar"],
    }
    if fn in ("london_breakout", "london_orb"):
        out = ["Complete frozen programmed UK range", "First confirmed breakout in configured window without missing intervening bars"]
        if params.get("mode") == "retest":
            out += ["Later retest within programmed time limit without close back inside range", "Retest touches edge within tolerance and closes directionally"]
        return out
    out = rules.get(fn)
    if fn == "swing_sweep" and params.get("zone_tf"):
        out = out + ["Sweep inside previously known directional supply/demand zone"]
    return out

def verify(candidate, lineup, armed, entry_modes, dropped, minutes, now, strategy_signals, session_of):
    name = candidate["strat"]
    tf = str(candidate["tf"])
    result = {"version":VERSION,"strategy":name,"tf":tf,"required":[],"satisfied":[],
              "optional":[], "verified":False,"reason":None}
    if name not in lineup or name in dropped or entry_modes.get(name,"market") != "market":
        result["reason"]="strategy not armed for market entry"; return result
    fn, params, variant_tf = lineup[name]
    result["parameters"]=dict(params)
    result["required"]=requirements(fn.__name__,params) or []
    if not result["required"] or tf != str(variant_tf) or name not in armed.get(session_of(candidate["time"]),[]):
        result["reason"]="unrecognized variant or strategy session mismatch"; return result
    t=confirmed_at(candidate)
    if t>now:
        result["reason"]="confirmation candle not closed"; return result
    # Re-run the exact shared live/backtest rule with future candles removed.
    # A backdated or repainting detection cannot obtain authorization.
    prefix=closed_minutes(minutes,t)
    if not prefix or prefix[-1]["time"]+60 != t:
        result["reason"]="confirmation history missing"; return result
    fields=("time","side","entry","sl","tp1","tp2","risk_pips")
    matches=strategy_signals(name,complete_fives(prefix),"market",prefix)
    if not any(all(row.get(k)==candidate.get(k) for k in fields) for row in matches):
        result["reason"]="mandatory strategy rule not reproduced at confirmation close"; return result
    result["verified"]=True
    result["satisfied"]=list(result["required"])
    return result

def schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS strategy_direct_cases(
        case_id TEXT PRIMARY KEY, confirmed_at INTEGER NOT NULL,
        evidence TEXT NOT NULL, signal_id INTEGER)""")

def case_key(sig):
    return json.dumps([sig.get("strat"),confirmed_at(sig),sig["side"]],separators=(",",":"))

def record(S, sig, state, reason=None, signal_id=None, **extra):
    key=case_key(sig)
    try:
        with S.db() as con:
            schema(con)
            row=con.execute("SELECT evidence,signal_id FROM strategy_direct_cases WHERE case_id=?",(key,)).fetchone()
            data=json.loads(row[0]) if row else {}
            data.update({"version":VERSION,"updated_at":time.time()})
            # Subsequent advisory reviews must not overwrite the final geometry
            # or mandatory evidence of a held/published structural decision.
            frozen=bool(row and (row[1] is not None or (data.get("mandatory") and state is None)))
            if not frozen:
                data["signal"]={k:sig.get(k) for k in ("strat","tf","side","time","entry","sl","tp1","tp2","risk_pips")}
            if not frozen and sig.get("quality_policy") is not None: data["quality_policy"]=sig["quality_policy"]
            if not frozen and sig.get("strategy_direct") is not None: data["mandatory"]=sig["strategy_direct"]
            if state is not None and not (row and row[1] is not None and state!="published"): data.update(state=state,reason=reason)
            # Config provenance is report-only; keep old unstamped cases unknown and
            # never permit a subsequent advisory receipt to rewrite the first stamp.
            from scanner.config_epoch import first_receipt
            data.update({k:v for k,v in extra.items() if k not in ("first_receipt_epoch","receipt_epoch_changed","receipt_epoch_unverified")})
            first_receipt(data, row is not None, sig, decision_receipt=state is not None)
            con.execute("INSERT OR REPLACE INTO strategy_direct_cases VALUES(?,?,?,?)",
                        (key,confirmed_at(sig),json.dumps(data,default=str),signal_id if signal_id is not None else row[1] if row else None))
    except Exception as e:
        print("STRATEGY_DIRECT_AUDIT_ERROR",type(e).__name__,flush=True)
    print("STRATEGY_DIRECT",json.dumps({"case":key,"state":state,"reason":reason,"signal_id":signal_id}),flush=True)

def recent(S, limit=50):
    with S.db() as con:
        schema(con)
        rows=con.execute("""SELECT d.evidence,d.signal_id,s.status,s.tg_msg_id,s.tg_private_id
            FROM strategy_direct_cases d LEFT JOIN signals s ON s.id=d.signal_id
            ORDER BY d.confirmed_at DESC LIMIT ?""",(limit,)).fetchall()
        has_delivery=con.execute("SELECT 1 FROM sqlite_master WHERE name='desk_delivery'").fetchone()
        deliveries={}
        if has_delivery:
            for sid,channel,state,age,quote_age,request_ms in con.execute("""SELECT d.signal_id,d.channel,d.state,d.confirmation_age_s,d.quote_age_s,d.request_ms FROM desk_delivery d
                JOIN strategy_direct_cases c ON c.signal_id=d.signal_id ORDER BY c.confirmed_at DESC LIMIT 200"""):
                deliveries.setdefault(sid,[]).append({"channel":channel,"state":state,"confirmation_age_s":age,"quote_age_s":quote_age,"request_ms":request_ms})
    return [{**json.loads(r[0]),"signal_id":r[1],"trade_outcome":r[2],
             "telegram_group_id":r[3],"telegram_private_id":r[4],"delivery":deliveries.get(r[1],[])} for r in rows]

def advance(con, minutes, now):
    """Separate, chronological shadow outcomes; never inserts into signals."""
    from desk_forward import paper_result,BAR_INTEGRITY_VERSION
    schema(con)
    con.execute("""CREATE TABLE IF NOT EXISTS strategy_direct_outcomes(
        case_id TEXT PRIMARY KEY, result TEXT NOT NULL)""")
    for key,raw in con.execute("""SELECT d.case_id,d.evidence FROM strategy_direct_cases d
        LEFT JOIN strategy_direct_outcomes o ON o.case_id=d.case_id
        WHERE o.case_id IS NULL AND d.confirmed_at>=?""",(int(now)-3*86400,)).fetchall():
        case=json.loads(raw)
        proof=case.get("mandatory") or {}
        if not proof.get("verified") or not proof.get("risk_checks"): continue
        # MTF cohort tracks published decisions independently of advisory council completion.
        if not proof.get("structure_gate") and not proof.get("timeframe_review") and case.get("council") in (None,"pending","error","unavailable"): continue
        decision=proof.get("decision_at")
        if not decision: continue
        sig=case["signal"]
        outcome=paper_result(sig,sig,minutes,decision,now)
        if outcome is not None:
            outcome["integrity_version"]=BAR_INTEGRITY_VERSION
            outcome["observed_at"]=float(now)  # knowledge cutoff, not the entry or simulated exit time
            con.execute("INSERT OR IGNORE INTO strategy_direct_outcomes VALUES(?,?)",(key,json.dumps(outcome)))

def metrics(cases):
    resolved=[x for x in cases if "R" in x]
    values=[x["R"] for x in resolved]
    n=len(values)
    win=sum(x for x in values if x>0); loss=-sum(x for x in values if x<0)
    balance=peak=drawdown=0
    for value in values:
        balance+=value; peak=max(peak,balance); drawdown=max(drawdown,peak-balance)
    rate=lambda status: round(sum(x.get("status")==status for x in resolved)/n,4) if n else None
    return {"setups":len(cases),"resolved":n,"tp1_rate":round(sum(bool(x.get("tp1")) for x in resolved)/n,4) if n else None,
            "tp2_rate":rate("TP2"),"sl_rate":rate("SL"),"be_rate":rate("BE"),
            "expectancy_R":round(sum(values)/n,4) if n else None,
            "profit_factor":round(win/loss,4) if loss else None,
            "drawdown_R":round(drawdown,4) if n else None,
            "unfilled":sum(x.get("status")=="unfilled" for x in cases)}

def selection_evidence(con, now=None, regime=None, *, coverage=None):
    """Comparable prospective results for the current entry/range policy only.

    The optional coverage report is diagnostic only; it cannot affect ordering.
    Include missing, legacy, and unclassifiable outcomes in the denominator,
    rather than silently describing only successfully modelled outcomes.
    """
    from structure_gate import VERSION as GATE_VERSION
    from desk_forward import BAR_INTEGRITY_VERSION
    now=time.time() if now is None else now
    schema(con)
    exists=con.execute("SELECT 1 FROM sqlite_master WHERE name='strategy_direct_outcomes'").fetchone()
    if not exists and coverage is None:return {}
    groups=defaultdict(list)
    # The hot ordering path retains its original inner join. Only a report
    # explicitly requesting coverage inspects pending cases.
    join="LEFT JOIN" if coverage is not None else "JOIN"
    if exists:
        sql=f"""SELECT d.evidence,o.result,d.confirmed_at
            FROM strategy_direct_cases d {join} strategy_direct_outcomes o ON o.case_id=d.case_id
            WHERE d.confirmed_at>=? AND d.confirmed_at<? ORDER BY d.confirmed_at"""
    else:
        sql="""SELECT evidence,NULL,confirmed_at FROM strategy_direct_cases
            WHERE confirmed_at>=? AND confirmed_at<? ORDER BY confirmed_at"""
    diagnostics=defaultdict(lambda: defaultdict(list))
    for raw,outcome,t in con.execute(sql,(now-60*86400,now)):
        try:
            d=json.loads(raw)
            if not isinstance(d,dict):continue
            g=(d.get("mandatory") or {}).get("structure_gate") or {}
            name=(d.get("signal") or {}).get("strat")
            if not isinstance(name,str) or not name: continue
            precision=(d.get("mandatory") or {}).get("precision") or {}
            if precision and precision.get("execution",{}).get("state")!="passed": continue
            if regime is not None and precision.get("regime",{}).get("state")!=regime: continue
            if g.get("version")!=GATE_VERSION or g.get("state")!="passed": continue
        except (ValueError,TypeError,AttributeError,OverflowError):
            continue
        def assess():
            if outcome is None:return "pending",None
            try:
                result=json.loads(outcome)
                if not isinstance(result,dict):return "invalid",None
                if result.get("integrity_version")!=BAR_INTEGRITY_VERSION:return "legacy",None
                observed=result.get("observed_at")
                if type(observed) not in (int,float) or not math.isfinite(observed) or observed<t:return "invalid",None
                if observed>now:return "not_observed_at_cutoff",None
                status=result.get("status")
                value=result.get("R")
                if status=="unfilled":
                    return ("invalid",None) if "R" in result else ("unfilled",result)
                if status in ("data_gap","horizon_open") and "R" not in result:return status,None
                if status not in ("SL","BE","TP2") or type(value) not in (int,float) or not math.isfinite(value):return "invalid",None
                return "resolved",result
            except (ValueError,TypeError,AttributeError,OverflowError):
                return "invalid",None
        category,result=assess()
        if coverage is not None:
            diagnostics[name]["recent_14d" if t>=now-14*86400 else "prior_46d"].append((category,result))
        if result is None:continue
        day=datetime.fromtimestamp(t,timezone.utc).date().isoformat()
        groups[name].append((day,result))
    out={}
    for name,items in groups.items():
        # Use day-level means to avoid treating clusters of correlated calls as independent.
        daily=defaultdict(list)
        for day,result in items: daily[day].append(result.get("R",0.0))
        values=[mean(v) for v in daily.values()]
        resolved=sum("R" in r for _,r in items)
        eligible=resolved>=30 and len(values)>=10
        lower=mean(values)-2*stdev(values)/math.sqrt(len(values)) if eligible else None
        out[name]={"resolved":resolved,"days":len(values),"classifiable":len(items),
                   "mean_daily_candidate_R":round(mean(values),4),"conservative_order_score":round(lower,4) if lower is not None else None,
                   "eligible_for_ordering":eligible,**metrics([r for _,r in items])}
    if coverage is not None:
        from collections import Counter
        def summarize(items):
            counts=Counter(k for k,_ in items)
            classifiable=[r for _,r in items if r is not None]
            return {"recorded":len(items),"classifiable":len(classifiable),
                    "classifiable_rate":round(len(classifiable)/len(items),4) if items else None,
                    "status_counts":dict(counts),
                    "mean_classifiable_candidate_R":round(mean(r.get("R",0.) for r in classifiable),4) if classifiable else None}
        for name,periods in diagnostics.items():
            recent,prior=periods["recent_14d"],periods["prior_46d"]
            coverage[name]={"all_60d":summarize(recent+prior),"recent_14d":summarize(recent),"prior_46d":summarize(prior)}
    return out

def prioritize(con, candidates, now=None, regime=None):
    """Only order competing same-side cases; never suppress an armed strategy."""
    if len(candidates)<2 or len({x["side"] for x in candidates})!=1: return candidates
    evidence=selection_evidence(con,now,regime)
    if not all(evidence.get(x["strat"],{}).get("eligible_for_ordering") for x in candidates): return candidates
    return sorted(candidates,key=lambda x:-evidence[x["strat"]]["conservative_order_score"])

def report(S):
    """Matched candidate evidence, not a simulation of independent portfolios."""
    with S.db() as con:
        schema(con)
        exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='strategy_direct_outcomes'").fetchone()
        rows=con.execute("SELECT case_id,evidence,signal_id FROM strategy_direct_cases ORDER BY confirmed_at,case_id").fetchall()
        outcomes=dict(con.execute("SELECT case_id,result FROM strategy_direct_outcomes")) if exists else {}
        selection_coverage={}
        selection=selection_evidence(con,coverage=selection_coverage)
        from desk_forward import quote_replay_summary,BAR_INTEGRITY_VERSION
        sample_replay=quote_replay_summary(con)
        # Historical cohort: the original desk already stored actual prospective
        # council decisions and modeled outcomes; do not fabricate missing votes.
        past=[]
        historical=con.execute("SELECT COUNT(*) FROM sqlite_master WHERE name IN ('desk_cases','desk_forward')").fetchone()[0]==2
        if historical:
            from desk_forward import VERSION as FWD
            for raw,result in con.execute("""SELECT c.evidence,f.result FROM desk_cases c
                JOIN desk_forward f ON f.case_id=c.case_id
                LEFT JOIN strategy_direct_cases d ON d.case_id=c.case_id
                WHERE f.version=? AND f.variant='original' AND d.case_id IS NULL
                ORDER BY c.confirmed_at,c.case_id""",(FWD,)):
                x=json.loads(raw); risk=next((v for v in x.get("votes",[]) if v.get("agent")=="risk"),None)
                if risk and not risk.get("veto"):
                    past.append((x,json.loads(result)))
    all_valid=[]; direct=[]; council=[]; rejected=[]; pending=0; published_count=0
    structure_groups={"passed":[],"held":[]}; structure_counts={"passed":0,"held":0}
    structure_reasons={}
    policy_paths=defaultdict(int)
    rejection_groups=defaultdict(list); rejected_counts=defaultdict(int); next_trade_audits=[]
    for key,raw,sid in rows:
        d=json.loads(raw); proof=d.get("mandatory") or {}
        if d.get("state")=="rejected" and not sid:
            reason=d.get("reason") or "unspecified"
            rejected_counts[reason]+=1
            if key in outcomes: rejection_groups[reason].append(json.loads(outcomes[key]))
        if not proof.get("verified") or not proof.get("risk_checks"): continue
        all_valid.append(d)
        path=proof.get("policy_path")
        if path not in ("strategy_specific_as_tested","standard_structural"):path="legacy_unclassified"
        policy_paths[path]+=1
        if sid:
            published_count+=1
            q=proof.get("quality_policy") or d.get("quality_policy") or {}
            if q.get("version")=="quality-v5-60-100-wick-clearance" and (proof.get("structure_gate") or {}).get("version")=="structure-gate-v2-range-entry":
                next_trade_audits.append({"signal_id":sid,"strategy":d["signal"].get("strat"),"side":d["signal"].get("side"),
                    "entry":d["signal"].get("entry"),"sl":d["signal"].get("sl"),"risk_pips":d["signal"].get("risk_pips"),
                    "clearance_pips":q.get("actual_clearance_pips"),"spread_source":q.get("spread_source"),
                    "entry_range":(proof.get("structure_gate") or {}).get("entry_range"),"outcome":json.loads(outcomes[key]) if key in outcomes else None})
        gate=proof.get("structure_gate") or {}
        state=gate.get("state")
        if state in structure_counts:
            structure_counts[state]+=1
            for reason in gate.get("failed",[]):
                structure_reasons[reason]=structure_reasons.get(reason,0)+1
            if key in outcomes: structure_groups[state].append(json.loads(outcomes[key]))
        if key not in outcomes: pending+=1; continue
        outcome=json.loads(outcomes[key])
        if sid: direct.append(outcome)
        if d.get("baseline_selected"): council.append(outcome)
        if d.get("council") in ("SKIP","WAIT"): rejected.append(outcome)
    current=sum(json.loads(v).get("integrity_version")==BAR_INTEGRITY_VERSION for v in outcomes.values())
    return {"version":VERSION,"minute_integrity":{"version":BAR_INTEGRITY_VERSION,"current":current,
            "legacy":len(outcomes)-current,"scope":"Only the current integrity cohort can affect same-side strategy ordering; historic comparisons remain descriptive."},"scope":"Matched candidate shadow outcomes at the same recorded direct decision time; fixed research cost and conservative full-minute fills. Not independent portfolio returns; no extra main ledger trades.",
            "sampled_quote_replay":sample_replay,
            "strategy_selection":{"scope":"Current-policy prospective spot shadow results; minimum 30 resolved across 10 UTC days; same-side order only; no auto-promotion or extra veto", "strategies":selection,
                "diagnostic_coverage":{"scope":"Current-policy gate-passed candidates, including otherwise excluded outcomes and unfilled as zero. Recent vs prior descriptive windows only, unequal length and correlated; no deterioration threshold, promotion, veto, or change to ordering.", "strategies":selection_coverage}},
            "rejection_benchmark":{"scope":"All recorded direct holds by reason; shadow outcomes only for frozen verified risk-clear cases, after actual decision, stop first, fixed modeled cost; no broker fills or inferred missed trades",
                "groups":{k:{"recorded_holds":n,"classified":len(rejection_groups[k]),"possible_missed_winners":sum(x.get("R",0)>0 for x in rejection_groups[k]),"possible_avoided_losses":sum(x.get("R",0)<0 for x in rejection_groups[k]),**metrics(rejection_groups[k])} for k,n in rejected_counts.items()}},
            "post_upgrade_trade_audit":next_trade_audits[-20:],
            "verified_risk_clear":len(all_valid),"direct_published":published_count,"pending":pending,
            "publication_policy_paths":{"scope":"Reported direct case policy metadata; older rows lack path classification; no inferred generic gate pass or policy change.","counts":dict(policy_paths)},
            "direct":metrics(direct),"council_selected":metrics(council),
            "structure_gate":{"scope":"Prospective matched candidate paper outcomes at the same decision time; held setups never enter the official ledger.",
                "counts":structure_counts,"reasons":structure_reasons,
                "cohorts":{k:{"candidates":structure_counts[k],**metrics(v)} for k,v in structure_groups.items()}},
            "profitable_council_rejects":sum(x.get("R",0)>0 for x in rejected),
            "losing_council_rejects":sum(x.get("R",0)<0 for x in rejected),
            "historical":{"scope":"Existing original forward cases, risk vote clear; retrospective candidate comparison, not a full chronological Strategy Direct backtest.",
                          "all":metrics([v for x,v in past]),"council_take":metrics([v for x,v in past if x.get("decision")=="TAKE"]),
                          "profitable_council_rejects":sum(v.get("R",0)>0 for x,v in past if x.get("decision")!="TAKE"),
                          "losing_council_rejects":sum(v.get("R",0)<0 for x,v in past if x.get("decision")!="TAKE")}}
