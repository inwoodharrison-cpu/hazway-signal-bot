"""Paper-only Strategy Direct authorization and audit. No broker execution."""
import os
import json
import time
from strong_policy import confirmed_at, closed_minutes, complete_fives

VERSION = "strategy-direct-v1"
TOKEN = object()  # process-local capability, never accepted from JSON

def enabled(mode):
    return mode == "paper" and os.getenv("HAZWAY_STRATEGY_DIRECT", "1") == "1"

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
            if not (row and (row[1] is not None or data.get("mandatory")) and state is None):
                data["signal"]={k:sig.get(k) for k in ("strat","tf","side","time","entry","sl","tp1","tp2","risk_pips")}
            if sig.get("quality_policy") is not None: data["quality_policy"]=sig["quality_policy"]
            if sig.get("strategy_direct") is not None: data["mandatory"]=sig["strategy_direct"]
            if state is not None and not (row and row[1] is not None and state!="published"): data.update(state=state,reason=reason)
            data.update(extra)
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
    from desk_forward import paper_result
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
        if not proof.get("timeframe_review") and case.get("council") in (None,"pending","error","unavailable"): continue
        decision=proof.get("decision_at")
        if not decision: continue
        sig=case["signal"]
        outcome=paper_result(sig,sig,minutes,decision,now)
        if outcome is not None:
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

def report(S):
    """Matched candidate evidence, not a simulation of independent portfolios."""
    with S.db() as con:
        schema(con)
        exists=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='strategy_direct_outcomes'").fetchone()
        rows=con.execute("SELECT case_id,evidence,signal_id FROM strategy_direct_cases ORDER BY confirmed_at,case_id").fetchall()
        outcomes=dict(con.execute("SELECT case_id,result FROM strategy_direct_outcomes")) if exists else {}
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
    for key,raw,sid in rows:
        d=json.loads(raw); proof=d.get("mandatory") or {}
        if not proof.get("verified") or not proof.get("risk_checks"): continue
        all_valid.append(d)
        if sid: published_count+=1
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
    return {"version":VERSION,"scope":"Matched candidate shadow outcomes at the same recorded direct decision time; fixed research cost and conservative full-minute fills. Not independent portfolio returns; no extra main ledger trades.",
            "verified_risk_clear":len(all_valid),"direct_published":published_count,"pending":pending,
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
