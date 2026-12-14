"""Experimental institutional desk policy. Research only until validated.

Separate technical evidence from macro context and historical strategy evidence.
Confidence weights are not probabilities. Never override safety vetoes.
"""

TECHNICAL = frozenset(("structure", "liquidity", "smc", "atlas"))
CONTEXT = frozenset(("macro", "etf", "tide", "crowd", "news"))
RESEARCH = frozenset(("researcher", "vault", "regime"))

def review_decision(sig, votes, decision, case_review=None):
    result = dict(decision)
    if result.get("verdict") != "TAKE":
        return result
    side = sig.get("side")
    technical = {v["agent"] for v in votes if v.get("agent") in TECHNICAL
                 and v.get("dir") == side and v.get("conf", 0) > 0 and not v.get("veto")}
    opposing = {v["agent"] for v in votes if v.get("agent") in TECHNICAL
                and v.get("dir") in ("BUY","SELL") and v.get("dir") != side
                and v.get("conf",0) >= 55}
    risk = next((v for v in votes if v.get("agent")=="risk"),None)
    reasons = []
    if side not in ("BUY","SELL"): reasons.append("invalid direction")
    if not case_review or case_review.get("decision") != side: reasons.append("two-sided case not approved")
    if any(v.get("veto") for v in votes): reasons.append("specialist veto")
    if not risk or risk.get("veto"): reasons.append("risk sign-off missing")
    if len(technical) < 2: reasons.append("fewer than two technical specialists agree")
    if opposing: reasons.append("material opposing technical evidence: "+", ".join(sorted(opposing)))
    result["desk_review"] = {"technical_support":sorted(technical),"technical_opposition":sorted(opposing),
                             "reasons":reasons, "policy":"experimental desk v1"}
    if reasons:
        result.update(verdict="WAIT",risk_pct=0,headline="WAIT · "+"; ".join(reasons))
    return result
