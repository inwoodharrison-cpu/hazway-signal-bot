"""Read-only distinction between an operational scanner and armed Signal Bot strategies."""
import math

SESSIONS = ("ASIA", "LONDON", "OVERLAP", "NEW YORK")
SCOPE = ("Latest completed XAUUSD Signal Bot scan only. The separate Gold Auto strategies "
         "have their own conditions. Arming is not a setup, fill or profitability proof.")

def snapshot(last, now, session_of):
    current = session_of(now)
    result = dict(state="unavailable", session=current, sampled_at=None, armed=None,
                  detected=None, strategies=None, scope=SCOPE)
    if not isinstance(last, dict):
        return result
    at = last.get("at")
    if type(at) not in (int, float) or not math.isfinite(at) or not 0 <= now-at <= 180:
        return result
    sampled = last.get("signal_session")
    if sampled not in SESSIONS or sampled != current:
        return result
    funnel = last.get("funnel")
    if not isinstance(funnel, dict) or funnel.get("version") != "scan-funnel-v1":
        return result
    armed, detected = funnel.get("armed"), funnel.get("detected")
    if type(armed) is not int or type(detected) is not int or not 0 <= armed <= 10000 or not 0 <= detected <= 100000:
        return result
    if armed == 0 and detected != 0:
        return result
    names=last.get("signal_strategies")
    names=(names if isinstance(names,list) and len(names)==armed<=100 and all(isinstance(n,str) and 0<len(n)<=160 for n in names) and len(set(names))==armed else None)
    receipt=last.get("paper_policy_receipt")
    policy=None
    if isinstance(receipt,dict) and receipt.get("version")=="paper-policy-receipt-v1":
        v=(receipt.get("sessions") or {}).get(current)
        if isinstance(v,dict) and v.get("armed")==armed and receipt.get("policy") in ("validated_core","configured_paper_lineup","focus_plus_proven"):
            policy={"name":receipt["policy"],"reason":str(v.get("reason",""))[:160],"research_only":v.get("research_only") if type(v.get("research_only")) is int else None}
    return {**result, "state":"armed" if armed else "unarmed", "sampled_at":at,
            "armed":armed, "detected":detected, "strategies":names,"policy":policy}

def current(server, now):
    try:
        from strategies import session_of
        timing = getattr(server.agents, "SCAN_TIMING", {})
        return snapshot(timing.get("last"), now, session_of)
    except Exception:
        return { "state":"unavailable","session":None,"sampled_at":None,
                 "armed":None,"detected":None,"strategies":None,"scope":SCOPE }
