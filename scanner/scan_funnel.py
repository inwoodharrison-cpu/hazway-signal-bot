"""Bounded actual scan audit aggregation, not missed trades or promotion."""
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from threading import Lock
from collections import Counter
import json
import math
import sqlite3
import time
from scanner.config_epoch import valid_stamp, VERSION as EPOCH_VERSION
from scanner import detector_coverage as DC

VERSION="scan-funnel-coverage-v2"
HOURS=3
MAX_ROWS=1000
MAX_ROW_BYTES=64*1024
MAX_INSPECT_BYTES=4*1024*1024
SCOPE=("Recorded completed Signal Bot scan audits only; missing cycles are not no-candidate observations. "
       "Same candidate may recur across cycles; stage totals are candidate-cycle observations, not distinct trades. "
       "Arming coverage uses only valid versioned cycles; legacy detection counts cannot explain whether strategies were armed. "
       "Pending limit receipts are separate from publication. No counterfactual fills, P&L, expiry or activation change.")
FIELDS=("armed","detected","timing_held","timing_eligible","conflict_held")
SESSIONS=("ASIA","LONDON","OVERLAP","NEW YORK")
ARM_FIELDS=("armed_cycles","unarmed_cycles","armed_no_detection","unarmed_no_detection","armed_detected","unarmed_detected")
ARM_SCOPE=("Arming reflects the effective current-session lineup at each recorded scan, not real-time settings. "
           "Boundary detections can belong to an earlier session. Only valid versioned cycles; no inference from legacy.")

def _integer(x):return type(x) is int and 0<=x<=10000

def _candidate(r,strategy_field="strat",time_field="time"):
    if not isinstance(r,dict):return None
    name,t,side,tf=(r.get(k) for k in (strategy_field,time_field,"side","tf"))
    if not isinstance(name,str) or len(name)>200 or type(t) not in (int,float) or not math.isfinite(t) or t<0 or t%1 or side not in ("BUY","SELL") or str(tf) not in ("1","5","15","60","240"):
        return None
    return name,int(t),side,str(tf)

def _funnel(r):
    if not isinstance(r,dict) or r.get("version")!="scan-funnel-v1" or r.get("mode") not in ("strategy_direct","council"):return None
    if not all(_integer(r.get(k)) for k in FIELDS):return None
    if r["detected"]!=r["timing_held"]+r["timing_eligible"] or r["conflict_held"]>r["timing_eligible"]:return None
    if r["mode"]=="strategy_direct":
        keys=("attempted","published","pending","held_or_error")
        if not all(_integer(r.get(k)) for k in keys):return None
        if r["attempted"]!=r["timing_eligible"]-r["conflict_held"] or r["attempted"]!=r["published"]+r["pending"]+r["held_or_error"]:return None
    return r

def summary(path,now=None):
    stamp=time.time() if now is None else now
    out={"version":VERSION,"scope":SCOPE,"as_of_s":stamp,"hours":HOURS,"state":"unavailable",
         "counts":None,"versioned_stage_counts":None,"arming_coverage":None,"config_epoch_coverage":None,
         "detector_observation_coverage":None,"london_midpoint_input_coverage":None,"overlap_sd_input_coverage":None}
    if type(stamp) not in (int,float) or not math.isfinite(stamp) or stamp<HOURS*3600:return {**out,"reason":"invalid_clock"}
    start=stamp-HOURS*3600
    try:
        if not path or not Path(path).is_file():return {**out,"reason":"storage_unavailable"}
        with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True,timeout=.25)) as con:
            con.execute("PRAGMA query_only=ON")
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name='training_scan_audit' AND type='table'").fetchone():
                return {**out,"reason":"no_scan_audit_table"}
            count=con.execute("SELECT COUNT(*) FROM training_scan_audit WHERE at>=? AND at<=?",(start,stamp)).fetchone()[0]
            counts=Counter(stored_cycles=count,inspected_cycles=0,valid_cycles=0,malformed_cycles=0,legacy_cycles=0,
                versioned_cycles=0,invalid_versioned_cycles=0,cycles_no_detected=0,cycles_with_conflict=0)
            stages=Counter();modes=Counter();distinct=set();held=set();exp180=set();exp300=set();nbytes=0
            arming=Counter({k:0 for k in ARM_FIELDS});sessions={};latest=None
            epochs=Counter();epoch_unknown=0;epoch_latest=None;epoch_latest_seen=False
            detector_totals=Counter({k:0 for k in DC.COUNT_FIELDS});detector_known=0;detector_latest=None
            london_states=Counter();london_no_detection=Counter();london_latest=None;london_unattributed=0
            overlap_states=Counter();overlap_zone_states=Counter();overlap_no_detection=Counter();overlap_latest=None;overlap_unattributed=0
            for at,raw in con.execute("""SELECT at,CASE WHEN length(CAST(evidence AS BLOB))<=? THEN evidence END
                FROM training_scan_audit WHERE at>=? AND at<=? ORDER BY at DESC LIMIT ?""",(MAX_ROW_BYTES,start,stamp,MAX_ROWS)):
                if isinstance(raw,str):
                    nbytes+=len(raw.encode())
                    if nbytes>MAX_INSPECT_BYTES:break
                counts["inspected_cycles"]+=1
                try:r=json.loads(raw) if isinstance(raw,str) else None
                except (ValueError,TypeError):r=None
                if not isinstance(r,dict) or not isinstance(r.get("detected"),list) or not isinstance(r.get("rejected"),list):
                    counts["malformed_cycles"]+=1;continue
                rows=r["detected"];rejs=r["rejected"]
                if len(rows)>500 or len(rejs)>500:
                    counts["malformed_cycles"]+=1;continue
                d=[_candidate(x) for x in rows];h=[_candidate(x,"strategy") for x in rejs]
                if None in d or None in h:
                    counts["malformed_cycles"]+=1;continue
                counts["valid_cycles"]+=1
                if not d:counts["cycles_no_detected"]+=1
                if r.get("conflict") is True:counts["cycles_with_conflict"]+=1
                distinct.update(d);held.update(h)
                if "funnel" not in r:counts["legacy_cycles"]+=1;continue
                f=_funnel(r["funnel"])
                if not f or f["detected"]!=len(d) or f["timing_held"]!=len(h):
                    counts["invalid_versioned_cycles"]+=1;continue
                counts["versioned_cycles"]+=1;modes[f["mode"]]+=1;stages.update({k:f[k] for k in FIELDS})
                stamp_epoch=r.get("config_epoch")
                epoch_id=stamp_epoch["id"] if valid_stamp(stamp_epoch) else None
                if epoch_id is None:epoch_unknown+=1
                else:epochs[epoch_id]+=1
                if not epoch_latest_seen:
                    epoch_latest=epoch_id;epoch_latest_seen=True
                session=r.get("session")
                session=session if isinstance(session,str) and session in SESSIONS else "UNKNOWN"
                group="armed" if f["armed"] else "unarmed"
                event=group+("_detected" if f["detected"] else "_no_detection")
                session_counts=sessions.setdefault(session,Counter({k:0 for k in ARM_FIELDS}))
                for c in (arming,session_counts):
                    c[group+"_cycles"]+=1;c[event]+=1
                if latest is None:
                    latest={"at":at,"age_s":round(stamp-at,1),"session":session,
                            "armed":f["armed"],"detected":f["detected"],"mode":f["mode"],
                            "state":event}
                if f["mode"]=="strategy_direct":stages.update({k:f[k] for k in ("attempted","published","pending","held_or_error")})
                names=DC.active_names(r,f["armed"])
                observed=DC.active_counts(r,names)
                if observed is not None:
                    detector_known+=1;detector_totals.update(observed)
                if detector_latest is None:
                    detector_latest={"at":at,"counts":observed}
                if session=="LONDON" and f["armed"]:
                    if names is None:london_unattributed+=1
                    elif DC.LONDON in names:
                        coverage=DC.valid_input(r.get("london_midpoint_input"),at)
                        state=coverage["state"] if coverage is not None else "unavailable"
                        london_states[state]+=1
                        if not f["detected"]:london_no_detection[state]+=1
                        if london_latest is None:
                            london_latest={"at":at,"detected":f["detected"],"state":state,"coverage":coverage}
                if session=="OVERLAP" and f["armed"]:
                    if names is None:overlap_unattributed+=1
                    elif DC.OVERLAP in names:
                        coverage=DC.valid_overlap_input(r.get("overlap_sd_input"),at)
                        specific=DC.active_counts(r,{DC.OVERLAP})
                        if coverage is not None and (specific is None or coverage["risk_cap_rejections"]>specific["raw"]):coverage=None
                        state=coverage["state"] if coverage is not None else "unavailable"
                        zone_state=coverage["zone_state"] if coverage is not None else "unavailable"
                        overlap_states[state]+=1;overlap_zone_states[zone_state]+=1
                        if not f["detected"]:overlap_no_detection[zone_state]+=1
                        if overlap_latest is None:overlap_latest={"at":at,"detected":f["detected"],"state":state,"coverage":coverage}
                diag=r.get("detector_counts")
                if isinstance(diag,list) and len(diag)<=250:
                    for row in diag:
                        if not isinstance(row,dict) or not isinstance(row.get("recent_expired"),list):continue
                        for x in row["recent_expired"][:10]:
                            if not isinstance(x,dict):continue
                            key=_candidate(dict(x,strategy=row.get("strategy")),"strategy","confirmed_at")
                            age=x.get("age_s")
                            if key is None or type(age) not in (int,float) or not math.isfinite(age) or not 150<age<=300:continue
                            exp300.add(key)
                            if age<=180:exp180.add(key)
            counts.update(uninspected_cycles=count-counts["inspected_cycles"],distinct_detected=len(distinct),distinct_timing_held=len(distinct&held),
                          distinct_near_expiry_180=len(exp180),distinct_near_expiry_300=len(exp300))
            return {**out,"state":"recorded" if count else "no_recorded_cycles","counts":dict(counts),
                    "versioned_stage_counts":dict(stages) if counts["versioned_cycles"] else None,
                    "versioned_modes":dict(modes),"limit_scans":MAX_ROWS,
                    "arming_coverage":{**arming,"latest_versioned":latest,"by_session":{k:dict(v) for k,v in sessions.items()},"scope":ARM_SCOPE} if latest else None,
                    "config_epoch_coverage":{"version":EPOCH_VERSION,"known_cycles":sum(epochs.values()),
                        "unknown_cycles":epoch_unknown,"distinct_epochs":len(epochs),
                        "latest_epoch":epoch_latest,"latest_epoch_cycles":epochs.get(epoch_latest,0),
                        "scope":"Valid versioned completed scans only; opaque configuration digests, not execution or decision-time policy certification."},
                    "detector_observation_coverage":{"version":DC.COUNT_VERSION,"known_cycles":detector_known,
                        "unknown_cycles":counts["versioned_cycles"]-detector_known,
                        "candidate_cycle_counts":dict(detector_totals) if detector_known else None,"latest":detector_latest,
                        "scope":"Current-session armed detector outputs in recorded scans, including historical repeated or expired outputs; not unique setups, missed trades, or trade eligibility."},
                    "london_midpoint_input_coverage":{"version":DC.INPUT_VERSION,
                        "known_cycles":sum(london_states.values())-london_states["unavailable"],
                        "unknown_cycles":london_states["unavailable"],"unattributed_london_armed_cycles":london_unattributed,
                        "states":dict(london_states),"armed_no_detection_states":dict(london_no_detection),"latest":london_latest,
                        "scope":"Midpoint strategy only, actual scan input M5 timestamp constituent coverage for due closed M15 buckets. A due candle can still be arriving. First possible confirmation time is not a trade. No price, valid-setup or feed-fault proof."},
                    "overlap_sd_input_coverage":{"version":DC.OVERLAP_VERSION,
                        "known_cycles":sum(overlap_states.values())-overlap_states["unavailable"],
                        "unknown_cycles":overlap_states["unavailable"],"unattributed_overlap_armed_cycles":overlap_unattributed,
                        "states":dict(overlap_states),"zone_states":dict(overlap_zone_states),
                        "armed_no_detection_zone_states":dict(overlap_no_detection),"latest":overlap_latest,
                        "scope":"Actual S/D zone-rejection 5m (1h zones) detector traversal, counts of its finite observed M5 slice and due overlaps. Zone pool is unconsumed in observed inputs only, not proven history or distinct opportunities. First encounter/break/rejection and detector spacing/risk-cap counts are not publication or trade eligibility. No price geometry, rerun or strategy change."},
                    "near_expiry_scope":"Bounded recently expired candidate identities preserved in versioned scans; observation only, no eligibility or timing change."}
    except (sqlite3.Error,OSError,ValueError,TypeError,OverflowError):return {**out,"reason":"storage_unavailable"}

_lock=Lock();_cache=None
def cached_summary(path,now=None):
    global _cache
    stamp=time.time() if now is None else now
    with _lock:
        if _cache:
            p,t,value=_cache
            if p==path and 0<=stamp-t<30:return deepcopy(value)
        value=summary(path,stamp);_cache=(path,stamp,value)
        return deepcopy(value)
