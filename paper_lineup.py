"""Explicit paper-only lineup experiment. No persistent or live-mode promotion."""
VERSION="paper-diversified-v2-orb"
LONDON_ORB=["London ORB 15m (close)","London ORB 15m (retest)","London ORB 1h range (15m close)","London ORB 1h range (15m retest)","London ORB 1h range (1h close)"]
TARGET=8
COMMON=[
    "Liquidity sweep 5m", "S/D zone rejection 5m (1h zones)",
    "Key zone bounce 15m", "Hazway SDP 5m (swing 5)",
    "EMA pullback 15m (21/55)", "Bollinger squeeze 5m",
    "Prev-day high/low sweep 5m", "Sweep into S/D zone 15m (1h zones)",
    "RSI(2) reversion 5m (10/90)", "Donchian breakout 15m (20)",
]
PRIORITY={
    "ASIA":["Key zone bounce 5m","Liquidity sweep 5m","RSI(2) reversion 5m (10/90)"],
    "LONDON":["London breakout 5m (Asia range)","London breakout 5m (retest)","Prev-day high/low sweep 5m","Liquidity sweep 5m"],
    "OVERLAP":["S/D zone rejection 5m (1h zones)","EMA pullback 15m (21/55)","Hazway SDP 5m (swing 5)"],
    "NEW YORK":["NY opening range 5m (candle stop)","Liquidity sweep 5m","Sweep into S/D zone 15m (1h zones)"],
}

def expand(settings, lineup, mode, vault_allowed=None):
    # Fail closed for missing or unfamiliar mode; preserve original settings object.
    if mode!="paper": return settings
    base=settings.get("by_session") or {}
    modes=settings.get("entry_mode") or {}
    dropped=settings.get("dropped") or {}
    out={k:list(v) for k,v in base.items()}
    additions={}
    for session,priority in PRIORITY.items():
        names=out.setdefault(session,[])
        def eligible(n):
            return n in lineup and n not in dropped and modes.get(n,"market")=="market"
        count=sum(eligible(n) for n in dict.fromkeys(names))
        additions[session]=[]
        for n in dict.fromkeys(priority+COMMON):
            if count>=TARGET and not (session=="LONDON" and n in ("London breakout 5m (Asia range)","London breakout 5m (retest)")): break
            if n in names or not eligible(n) or (vault_allowed is not None and not vault_allowed(n,session)): continue
            names.append(n)
            additions[session].append(n)
            count+=1
        # Owner-requested additional London paper variants: extend, never replace the prior eight.
        if session=="LONDON":
            for n in LONDON_ORB:
                if n in names or not eligible(n) or (vault_allowed is not None and not vault_allowed(n,session)): continue
                names.append(n)
                additions[session].append(n)
    return {**settings,"by_session":out,"paper_lineup":{"version":VERSION,"target":TARGET,"additions":additions,
        "baseline":base,"scope":"Owner-approved paper-only experiment; no live-mode change or automatic promotion."}}

def effective_armed(settings, lineup):
    """The same eligibility filter as the official scanner, for all read-only displays."""
    dropped=settings.get("dropped") or {}
    modes=settings.get("entry_mode") or {}
    return {session:list(dict.fromkeys(n for n in names if n in lineup and n not in dropped and modes.get(n,"market")=="market"))
            for session,names in (settings.get("by_session") or {}).items()}


# Owner-approved (17 Dec 2026): paper scanning is limited to the three strategies chosen from
# nine months of spot gold after spread. Set HAZWAY_FOCUS=0 to restore the full line-up.
import paper_v2 as V2
FOCUS=list(V2.NAMES)

# Owner-approved (23 Dec 2026): paper scanning is cut to four strategies that were positive over the
# three-year test, each only in the sessions listed. Set HAZWAY_CORE=0 to restore the wider line-up.
# 25 Dec 2026: the two that lost money on 2017-2023, years they were not picked on, in these same sessions, were stopped:
#   VWAP pullback 15m                         1,320 trades  -26R
#   Liquidity sweep 15m (wick 0.6, 17-21 UTC)   224 trades  -45R
# The two left roughly broke even there (+22R from 993 and +2R from 108), so they stay on paper. Asia and New York have none for now.
CORE={
    "London breakout 15m (midpoint stop)": ("LONDON",),
    "S/D zone rejection 5m (1h zones)": ("OVERLAP",),
}

TP2_R = 5.0          # runner target for the focus strategies (TP1 stays 2R, half off)
_R_OF = {"TP2": 2.5, "BE": 1.0, "BE0": 0.0, "SL": -1.0, "TP1": 1.0}


def r_of(status, setup=None, r_out=None):
    """R banked for a closed call before spread, from that strategy's own tested plan."""
    if status == "EOD":
        return float(r_out or 0.0)
    c = V2.cfg_for(setup)
    if c and status == "TP2":
        return V2.r_tp2(c)
    if c and status == "BE":
        return V2.r_be(c)
    return _R_OF[status]


def as_tested(sig, mode):
    """True for a focus or proven strategy in paper mode: it is taken with its own tested stop and targets."""
    import os
    return mode=="paper" and os.getenv("HAZWAY_FOCUS","1")=="1" and (sig.get("strat") in FOCUS or sig.get("strat") in _proven_names())

_PROVEN_CACHE = {}
def _proven_names():
    """Names in proven.json that are armed somewhere (file read once per change)."""
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "proven.json")
    try: m = os.path.getmtime(path)
    except OSError: return set()
    if _PROVEN_CACHE.get("m") != m:
        _PROVEN_CACHE["m"] = m
        try:
            res = __import__("json").load(open(path)).get("strategies") or {}
            _PROVEN_CACHE["n"] = {n for n, v in res.items() if v.get("proven") and v.get("armed_sessions") and n not in FOCUS}
        except Exception: _PROVEN_CACHE["n"] = set()
    return _PROVEN_CACHE["n"]

def proven_extra(lineup, path=None):
    """Strategies beyond FOCUS that passed tools/proven_scan.py (a year of gold, spread paid, positive in the first 8
    months AND the last 4, 3 of 4 quarters up), each armed only in the sessions where it earned its R.
    They use the generic 2R/3R plan the scan was run with, and still need the Head Trader's 8/10. Missing or
    unreadable proven.json means no extras (fail closed)."""
    import json, os
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "proven.json")
    try: res = json.load(open(path)).get("strategies") or {}
    except Exception: return {}
    return {n: list(v.get("armed_sessions") or []) for n, v in res.items()
            if v.get("proven") and v.get("armed_sessions") and n in lineup and n not in FOCUS}

def _policy_receipt(before,after,lineup,policy):
    """Explain the publication gate, not an activation request."""
    proposed=effective_armed(before,lineup)
    effective=effective_armed(after,lineup)
    sessions={}
    for session in PRIORITY:
        wanted=proposed.get(session,[])
        armed=effective.get(session,[])
        research_only=[n for n in wanted if n not in armed]
        sessions[session]={"armed":len(armed),"research_lineup_count":len(wanted),
            "research_only":len(research_only),"reason":"selected validated core has no strategy in this session" if policy=="validated_core" and not armed else "selected policy permits recorded armed strategies" if armed else "no eligible market-entry strategy under selected policy"}
    return {"version":"paper-policy-receipt-v1","policy":policy,"sessions":sessions,
            "scope":"All-session research remains separate. The publication policy is not automatically widened or promoted."}

def focus(settings, strategies_module, mode):
    import os
    if mode!="paper":return settings
    if os.getenv("HAZWAY_FOCUS","1")!="1":
        return {**settings,"paper_policy_receipt":_policy_receipt(settings,settings,strategies_module.LINEUP,"configured_paper_lineup")}
    strategies_module.register_tuned([("donchian",(50,),15)])
    names=[n for n in FOCUS if n in strategies_module.LINEUP]
    if len(names)!=len(FOCUS): return settings
    if os.getenv("HAZWAY_CORE","1")=="1":
        by={s:[n for n,ss in CORE.items() if s in ss and n in strategies_module.LINEUP] for s in strategies_module.SESSIONS}
        armed=[n for n in CORE if n in strategies_module.LINEUP]
        after={**settings,"by_session":by,"entry_mode":{**(settings.get("entry_mode") or {}),**{n:"market" for n in armed}},
            "paper_focus":[n for n in armed if n in FOCUS],"paper_proven":{n:list(CORE[n]) for n in armed if n not in FOCUS}}
        return {**after,"paper_policy_receipt":_policy_receipt(settings,after,strategies_module.LINEUP,"validated_core")}
    extra=proven_extra(strategies_module.LINEUP)
    modes={**(settings.get("entry_mode") or {}),**{n:"market" for n in names+list(extra)}}
    by={s:list(names)+[n for n,ss in extra.items() if s in ss] for s in strategies_module.SESSIONS}
    after={**settings,"by_session":by,"entry_mode":modes,"paper_focus":list(names),"paper_proven":extra}
    return {**after,"paper_policy_receipt":_policy_receipt(settings,after,strategies_module.LINEUP,"focus_plus_proven")}
