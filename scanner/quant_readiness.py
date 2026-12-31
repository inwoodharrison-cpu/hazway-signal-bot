"""Quant-trader evidence scorecard; read-only and explicitly not an activation gate."""
from scanner.target_study import report as target_report

VERSION="quant-readiness-v1"

def scorecard(research, bridge, operational):
    rows=[]
    for group in research.get("groups",[]):
        for target,v in group.get("variants",{}).items():
            if target not in ("100","110","120","130"):continue
            rows.append({"strategy":group["strategy"],"session":group["session"],"cap_pips":group["cap_pips"],"tp1_pips":int(target),
                         **{k:v.get(k) for k in ("entered","tp1_hits","tp1_lower_bound","wilson_lower_95","known_outcomes","unknown_or_open","observed_utc_days","known_expectancy_R","known_profit_factor","cost_haircut_R","research_screen")}})
    # Show breadth and strongest observed sample size rather than cherry-pick a winner.
    rows.sort(key=lambda r:(-int(r["known_outcomes"] or 0),-int(r["entered"] or 0),r["strategy"],r["session"],r["cap_pips"],r["tp1_pips"]))
    terminal=bridge.get("terminal_receipt")=="fresh_report"
    parity=bridge.get("actual_execution_parity")=="verified"
    spec=bridge.get("broker_volume_specs")=="verified"
    checks=[
      {"name":"Operational paper desk","ok":operational is True,"detail":"Feed, scanner, calendar and worker checks; not strategy proof"},
      {"name":"Current forward TP1 evidence","ok":any(r["research_screen"] is True for r in rows),"detail":"30 resolved, 10 UTC observation days, 75% conservative observed TP1 rate, <=20% unresolved, positive stressed R; only a research screen"},
      {"name":"Independent prospective confirmation","ok":False,"detail":"Not yet independently validated after selection; overlapping candidates and repeated parameter comparisons are not independent"},
      {"name":"Fresh MT5 terminal receipt","ok":terminal,"detail":"A heartbeat alone is not proof of execution"},
      {"name":"Broker specifications verified","ok":spec,"detail":"Actual symbol tick/lot/margin specifications and cost evidence required"},
      {"name":"Paper-to-demo fill and exit parity","ok":parity,"detail":"Exact entry, partial targets, BE, stops, trailing, gaps, rejection and restart must be verified in demo"},
    ]
    return {"version":VERSION,"state":"not cleared for real money","live_ready":False,"activation":False,
            "checks":checks,"research_state":research.get("state","unavailable"),
            "cases":research.get("candidates",0),"modeled_entries":research.get("entered",0),
            "screened_cohorts":len(rows),"research_screen_passes":sum(r["research_screen"] is True for r in rows),
            "sample_cohorts":rows[:12],"scope":"Quantitative research evidence and broker parity gaps; no trade instruction or permission."}

def report(S, bridge, operational, now):
    try:
        with S.db() as con: research=target_report(con,now)
    except Exception:research={"state":"unavailable"}
    return scorecard(research,bridge,operational)
