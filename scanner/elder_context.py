"""Read-only advisory context for future ElderTrades-inspired research.

A dependency contract, NOT the strategy, an entry gate or a trading signal.
Input OANDA snapshots must be supplied by a trusted adapter; this module does
not fetch or authenticate broker data. No cross-venue level mapping exists.
"""
import hashlib
import json
import math

import smc
from . import orderflow_profile as P

VERSION = "elder-context-advisory-v1"
MAX_PRICE_ROWS = 2000
H4_COUNT = 30   # documented minimum of smc.structure_tf
M30_MS = 30 * 60 * 1000
SCOPE = ("Advisory context only; compatibility compares directions, not prices, "
         "not a signal, strategy, eligibility check, control-transfer confirmation or profitability proof. "
         "OANDA USD spot price and separate Binance USDT executed-flow profiles remain distinct.")


def _number(x):
    try: return type(x) in (int,float) and math.isfinite(x)
    except OverflowError: return False


def _clock(x):
    return type(x) is int and 0<=x<=(1<<63)//1000-1


def _stage(state, **kw):
    return {"state":state,**kw}


def _valid_snapshot(s,cutoff):
    return (isinstance(s,dict) and s.get("source")=="oanda" and s.get("sym")=="XAUUSD"
            and s.get("price_basis") in ("mid","bid","ask") and _number(s.get("observed_at"))
            and 0<=s["observed_at"]<=cutoff and isinstance(s.get("bars"),dict))


def _price_window(s,tf,end,n):
    """Exact native bar window; no partial bucket, stitching or weekend fill."""
    step=tf*60; start=end-step*n
    rows=s["bars"].get(tf)
    base={"tf_minutes":tf,"start_s":start,"end_exclusive_s":end,"expected_bars":n,
          "source":"OANDA XAUUSD","price_basis":s["price_basis"],"snapshot_observed_at_s":s["observed_at"]}
    if not isinstance(rows,(list,tuple)) or len(rows)>MAX_PRICE_ROWS or not rows or start<0:
        return _stage("unavailable",**base),[]
    selected={}; conflicts=set(); invalid=set()
    for row in rows:
        if not isinstance(row,dict) or not _clock(row.get("time")):
            return _stage("unavailable",reason="malformed_price_row",**base),[]
        t=row["time"]
        if not start<=t<end: continue   # later forming/future rows never enter the window
        if t%step:
            return _stage("unaligned",reason="native_bar_not_on_grid",**base),[]
        if row.get("complete") is not True or t+step>s["observed_at"]:
            continue
        vals=tuple(row.get(k) for k in ("open","high","low","close"))
        if not all(_number(x) for x in vals) or not 0<vals[2]<=min(vals[0],vals[3])<=max(vals[0],vals[3])<=vals[1]:
            invalid.add(t);continue
        v=dict(time=t,**dict(zip(("open","high","low","close"),vals)))
        if t in selected and selected[t]!=v: conflicts.add(t)
        selected[t]=v
    for t in range(start,end,step):
        if t not in selected or t in conflicts or t in invalid:
            reason="conflicting_or_invalid_bar" if t in conflicts or t in invalid else "missing_completed_bar"
            return _stage("gap",reason=reason,first_unverified_bar_s=t,**base),[]
    evidence=[selected[t] for t in range(start,end,step)]
    digest=hashlib.sha256(json.dumps([base,evidence],sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return _stage("complete",evidence_digest=digest,**base),evidence


def _h4(s,cutoff):
    out,b=_price_window(s,240,cutoff//14400*14400,H4_COUNT)
    if out["state"]!="complete": return out
    structure=smc.structure_tf(b)
    return {**out,"criterion":"smc.structure_tf: confirmed three-bar HH/HL/LH/LL and closing BOS/CHoCH",
            "direction":{"UP":"up","DOWN":"down","RANGE":"balanced"}.get(structure["trend"],"unknown"),
            "structure":structure}


def _location(s,zone,cutoff):
    out,rows=_price_window(s,15,cutoff//900*900,1)
    if out["state"]!="complete": return out
    out["price_close"]=rows[0]["close"]
    if not isinstance(zone,dict):
        return {**out,"state":"unavailable","reason":"no_provided_confirmed_zone"}
    # An adapter-provided zone is not an independently reproduced detector.
    # It must be observed and known before the latest closed price bar began.
    t=zone.get("source_bar_at_s"); known=zone.get("known_at_s"); observed=zone.get("observed_at_s")
    lo,hi=zone.get("bottom"),zone.get("top"); ident=zone.get("evidence_id")
    if not (zone.get("source")=="oanda" and zone.get("sym")=="XAUUSD"
            and zone.get("price_basis")==s["price_basis"] and zone.get("tf_minutes")==15
            and zone.get("kind") in ("DEMAND","SUPPLY") and isinstance(ident,str) and 0<len(ident)<=128
            and _clock(t) and t%900==0 and _number(known) and _number(observed)
            and t+900<=known<=observed<=rows[0]["time"]
            and _number(lo) and _number(hi) and 0<lo<=hi):
        return {**out,"state":"unavailable","reason":"zone_provenance_or_causality_unverified"}
    src,_=_price_window(s,15,t+900,1)
    if src["state"]!="complete":
        return {**out,"state":src["state"],"reason":"zone_source_bar_unverified","zone_source":src}
    px=out["price_close"]
    return {**out,"state":"observed","zone_kind":zone["kind"],"zone_evidence_id":ident,
            "zone_bottom":lo,"zone_top":hi,"zone_known_at_s":known,"zone_observed_at_s":observed,"zone_source":src,
            "location":"below" if px<lo else "above" if px>hi else "inside",
            "scope":"Provided OANDA zone provenance checked, detector/active validity and reaction not independently confirmed; not compared to venue profile."}


def _five(s,cutoff):
    out,rows=_price_window(s,5,cutoff//300*300,1)
    if out["state"]=="complete":
        out.update(state="observed",bar=rows[0])
    return {**out,"control_transfer":"unavailable","control_transfer_reason":"genuine footprint sequence not yet qualified"}


def _migration(db,windows,cutoff):
    if (not isinstance(windows,(list,tuple)) or len(windows)!=4
            or not all(type(x) is int and x>=0 and x%M30_MS==0 for x in windows)):
        return _stage("unaligned",reason="require_explicit_30m_aligned_windows")
    a,b,c,d=windows
    if not a<b<=c<d<=cutoff*1000:
        return _stage("unavailable",reason="overlapping_forming_or_future_windows")
    evidence=P.migration(db,a,b,c,d,as_of=cutoff*1000)
    if evidence["direction"]=="unknown":
        states=[evidence.get(k) or {} for k in ("prior","current")]
        reasons={x.get("reason") for x in states}
        state="gap" if reasons.intersection({"missing_or_misaligned_minute","conflict","cross_minute_id_or_digest_conflict"}) or evidence.get("reason")=="cross_window_id_conflict" else "unavailable"
    else:
        state="complete"
    return _stage(state,direction=evidence["direction"],windows_ms=list(windows),
                  current_window_age_s=cutoff-d//1000,evidence=evidence)


def context(db, snapshot, windows_ms, zone=None, *, as_of_s):
    """Assemble frozen, non-executable direction/location evidence.

    windows_ms = (prior_start, prior_end, current_start, current_end), all
    aligned to 30m UTC. Explicit caller-selected completed session windows may
    have different durations; ages remain visible. No basis mapping is
    accepted/guessed: that is a separate future verified research prerequisite.
    """
    result={"version":VERSION,"mode":"advisory_only","as_of_s":as_of_s,"scope":SCOPE,
            "direction_compatibility":"unknown",
            "cross_venue_location":_stage("unavailable",reason="no verified contemporaneous basis and uncertainty mapping")}
    if not _clock(as_of_s):
        return {**result,"state":"unavailable","reason":"invalid_cutoff"}
    if _valid_snapshot(snapshot,as_of_s):
        h4=_h4(snapshot,as_of_s)
        fifteen=_location(snapshot,zone,as_of_s)
        five=_five(snapshot,as_of_s)
    else:
        h4=fifteen=_stage("unavailable",reason="invalid_or_unobserved_OANDA_snapshot")
        five={**h4,"control_transfer":"unavailable"}
    m30=_migration(db,windows_ms,as_of_s)
    if h4["state"]==m30["state"]=="complete":
        a,b=h4["direction"],m30["direction"]
        if a==b and a in ("up","down"):
            result["direction_compatibility"]="compatible_"+a
        elif "unknown" not in (a,b):
            result["direction_compatibility"]="unaligned"
    return {**result,"state":"advisory","h4_structure":h4,"m30_profile_migration":m30,
            "m15_location":fifteen,"m5_observation":five}
