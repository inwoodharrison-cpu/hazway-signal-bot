"""Frozen Head Trader challenger. Evaluates the same candidate before its outcome is known.
Advisory only: compare against the existing council before considering a policy change.
"""
import math
from strong_policy import confirmed_at, timing_block
VERSION="head-challenge-v1"

def challenge(sig,plan,decision,votes,score,st,regime,now,quote,minutes,zone_pct,strategy_row=None):
    checks=[]
    def check(name,ok,detail):
        checks.append({"name":name,"state":"unknown" if ok is None else "pass" if ok else "fail","detail":detail})
    block=timing_block(sig,minutes,now,quote,zone_pct)
    check("Entry timing and location",block is None,block or "Fresh confirmed setup and indicative quote within existing entry zone")
    original=plan.get("original") or {}
    flags=plan.get("flags") or []
    if plan.get("state")=="reviewed":
        check("Structural invalidation",not any("stop is inside" in x for x in flags),"Stop assessed against observed reaction extreme")
        check("Confirmation direction",not any("body opposes" in x for x in flags),"Direction of completed confirmation candle")
        nearest=plan.get("nearest_opposition")
        room=nearest.get("distance_R") if nearest else None
        check("Room to TP1",room>=original.get("rr1",2) if room is not None else None,"Nearest confirmed opposing level at "+str(room)+"R" if room is not None else "No opposing level established; not proof of open space")
        check("Room to TP2",room>=original.get("rr2",3) if room is not None else None,"Nearest confirmed opposing level at "+str(room)+"R" if room is not None else "No opposing level established")
    else:
        for name in ("Structural invalidation","Confirmation direction","Room to TP1","Room to TP2"): check(name,None,"Execution evidence unavailable")
    technical={v["agent"] for v in votes if v.get("agent") in ("structure","liquidity","smc","atlas") and v.get("dir")==sig["side"] and v.get("conf",0)>=55 and not v.get("veto")}
    check("Technical confirmation",len(technical)>=2 and bool(technical & {"liquidity","smc","atlas"}),", ".join(sorted(technical)) or "No agreeing technical specialists")
    check("Council and risk",decision.get("verdict")=="TAKE" and not any(v.get("veto") for v in votes),str(decision.get("verdict"))+" · "+str(decision.get("support"))+"% support")
    check("Quant floor",score>=st["min_score"],str(score)+"/10 (not a win probability)")
    check("Independent forward strategy evidence",None,"Historical leaderboard qualification is exploratory, not independent forward validation")
    check("Actual executable spread and slippage",None,"Broker bid/ask and fills unavailable")
    hard={"Entry timing and location","Structural invalidation","Confirmation direction","Room to TP1","Technical confirmation","Council and risk","Quant floor"}
    failures=[x["name"] for x in checks if x["state"]=="fail"]
    unknown=[x["name"] for x in checks if x["state"]=="unknown"]
    veto=any(x in hard for x in failures)
    # Unknown evidence is not converted into a success. Comparison tests this exact rule only.
    return {"version":VERSION,"mode":"advisory; live council unchanged","at":now,"confirmation_age_s":round(now-confirmed_at(sig),2),
            "verdict":"would hold" if veto else "no tested hard failure","checks":checks,"failed":failures,"unknown":unknown,
            "strategy":sig.get("setup"),"regime":(regime or {}).get("regime"),"baseline":decision.get("verdict"),
            "note":"Research rule; no hard veto or approval is added to production by this review."}
