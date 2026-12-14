"""Compare independently detected BUY and SELL setups before council approval.

This is a candidate safety policy, not an established trading edge. No synthetic
opposite trade is invented from a rejected signal. Macro votes are context only.
"""
from strategy_rulebook import review
from consolidation_gate import evaluate
from entry_timing import entry_gate


def compare_cases(candidates, c1, c5, now, zone_pct, source):
    cases = {side: {"qualified": [], "held": []} for side in ("BUY", "SELL")}
    for sig in candidates:
        side = sig.get("side")
        if side not in cases:
            continue
        strat = sig["strat"]
        tf = str(sig["tf"])
        basis = c1 if tf == "1" else c5
        interval = 60 if tf == "1" else 300
        history = [x for x in basis if x["time"] <= sig["time"] and x["time"] + interval <= now]
        rule = review(strat, sig, history, now)
        range_result = evaluate(history, side)
        timing_reason, timing = entry_gate(sig, c1 if source == "spot" else [], now, zone_pct)
        reasons = [r for r in (rule.get("reason"), None if range_result["allow"] else range_result["reason"], timing_reason) if r]
        item = {"strategy":strat, "time":sig["time"], "tf":tf, "entry":sig["entry"],
                "rule":rule, "range":range_result, "timing":timing, "reasons":reasons}
        cases[side]["held" if reasons else "qualified"].append(item)
    buy, sell = bool(cases["BUY"]["qualified"]), bool(cases["SELL"]["qualified"])
    if buy and sell:
        decision, reason = "NO TRADE", "conflicting independently confirmed setups"
    elif buy or sell:
        decision, reason = ("BUY" if buy else "SELL"), "one direction has eligible price-action evidence; council still required"
    else:
        decision, reason = "NO TRADE", "neither direction has an eligible confirmed setup"
    return {"decision":decision,"reason":reason,"cases":cases,"assessed_at":now}


def candidate_allowed(report, sig, strat):
    side = sig.get("side")
    if report.get("decision") != side:
        return False
    return any(x["strategy"]==strat and x["time"]==sig["time"] and x["entry"]==sig["entry"]
               for x in report["cases"][side]["qualified"])
