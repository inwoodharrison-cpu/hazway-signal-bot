"""Bounded, privacy-safe precision outcomes grouped by first scan receipt epoch.

Only newly stamped model outcomes can join; historical rows are not rehabilitated.
The cohort describes the first recorded receipt, never decision-time config/fills.
"""
import json
import math
from collections import Counter
from scanner.config_epoch import valid_stamp, digest

VERSION = "precision-receipt-epoch-v1"
MAX_CASES = 200
MAX_BYTES = 64 * 1024
MAX_RESULT_BYTES = 4096
VARIANTS = ("retracement_25", "retracement_50", "structure_targets", "next_m1_open", "next_setup_open")
FIELDS = ("matched_resolved", "matched_unfilled", "pending", "unknown")


def _finite(x):
    try:
        return type(x) in (int, float) and math.isfinite(x)
    except OverflowError:
        return False


def receipt_group(d):
    if not isinstance(d, dict):
        return "unknown", None
    epoch = d.get("first_receipt_epoch")
    if not valid_stamp(epoch):
        return "unknown", None
    if d.get("receipt_epoch_changed") is True:
        return "mixed", None
    if d.get("receipt_epoch_unverified") is True:
        return "unknown", None
    return "known", epoch["id"]


def _timely(d, p, sid, variant):
    from precision_engine import ENTRY_TIMING_VERSION
    timing = p.get("entry_timing") or {}
    if not isinstance(timing, dict):
        return False
    publication, decision = d.get("published_at"), p.get("decision_at")
    modes = timing.get("variants")
    interval = modes.get(variant) if isinstance(modes, dict) else None
    return (d.get("state") == "published" and type(sid) is int and sid > 0
            and _finite(publication) and _finite(decision)
            and decision <= publication < (int(decision)//60+1)*60
            and timing.get("version") == ENTRY_TIMING_VERSION
            and timing.get("decision_at") == decision
            and type(interval) is int and interval in (60,300,900,1800,3600,14400)
            and (interval == 60 if variant == "next_m1_open" else interval != 60))


def token(key, d, p, variant, sid=None):
    """Internal receipt/plan digest, never projected by the public cohort report."""
    try:
        from strategy_direct import case_key
        from strong_policy import confirmed_at
        from precision_engine import VERSION as PRECISION_VERSION, ENTRY_TIMING_VERSION
        from desk_forward import BAR_INTEGRITY_VERSION
        state, epoch = receipt_group(d)
        if state != "known" or case_key(d["signal"]) != key:
            return None
        if p.get("version") != PRECISION_VERSION or not _finite(p.get("decision_at")) or p["decision_at"] < confirmed_at(d["signal"]):
            return None
        next_open = variant in ("next_m1_open", "next_setup_open")
        if next_open and not _timely(d, p, sid, variant):
            return None
        if variant not in ("original", *VARIANTS):
            return None
        plan = p["plans"]["original" if next_open else variant]
        if not isinstance(plan, dict):
            return None
        levels = [plan[k] for k in ("entry","sl","tp1","tp2")]
        if not all(_finite(x) and x > 0 for x in levels):
            return None
        # Hash private plan geometry only inside the model receipt. It is not
        # exposed by the anonymous outcome projection or epoch aggregate.
        return {"version": VERSION, "epoch": epoch, "proof": digest({
            "case": key, "epoch": epoch, "variant": variant,
            "decision_at": p["decision_at"], "model": BAR_INTEGRITY_VERSION,
            "precision": PRECISION_VERSION, "side": d["signal"]["side"],
            "plan": levels,
            "timing": (ENTRY_TIMING_VERSION, p["entry_timing"]["variants"][variant], d["published_at"], sid) if next_open else None,
        })}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None


def stamp_result(result, key, d, p, variant, sid=None, now=None):
    # Report-only: a problem in provenance never suppresses existing research.
    try:
        t = token(key, d, p, variant, sid)
        if t is not None and _finite(now) and now >= p["decision_at"]:
            result["receipt_epoch_provenance"] = t
            result["receipt_epoch_observed_at"] = now
    except Exception:
        pass


def _classify(row, expected, variant, *, pending, decision, now):
    from desk_forward import classified_result
    from precision_engine import ENTRY_TIMING_VERSION
    if expected is None:
        return "unknown"
    if row is None:
        return "pending" if pending else "unknown"
    kind, value = classified_result(row)
    observed = value.get("receipt_epoch_observed_at") if isinstance(value,dict) else None
    if not isinstance(value,dict) or kind != "current" or value.get("receipt_epoch_provenance") != expected or not _finite(observed) or not decision <= observed <= now:
        return "unknown"
    if variant.startswith("next_") and value.get("entry_timing_version") != ENTRY_TIMING_VERSION:
        return "unknown"
    if "R" in value:
        return "resolved"
    if value.get("status") == "unfilled":
        return "unfilled"
    return "unknown"


def _pair(a, b):
    if "unknown" in (a,b):
        return "unknown"
    if "pending" in (a,b):
        return "pending"
    if "unfilled" in (a,b):
        return "matched_unfilled"
    return "matched_resolved"


def _decode(raw):
    try:
        return json.loads(raw) if isinstance(raw,str) else None
    except (TypeError,ValueError):
        return None


def summary(con, now):
    try:
        return _summary(con,now)
    except Exception:
        return {"version":VERSION,"state":"unavailable","scope":"Receipt epoch coverage unavailable; no outcome inferred."}


def _summary(con, now):
    """Only selected most recent cases and exact primary-key variant rows."""
    from precision_engine import VERSION as PRECISION_VERSION
    from desk_forward import HORIZON
    from strong_policy import confirmed_at
    from strategy_direct import case_key
    out = {"version": VERSION, "scope": "First stored Strategy Direct scan receipt configuration only; not decision-time policy, broker fills or independent performance. Only newly stamped current-model precision pairs, not council desk-forward or legacy outcomes.",
           "state":"recorded","limit_cases": MAX_CASES, "inspected_cases": 0, "uninspected_cases": 0, "groups": []}
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='strategy_direct_cases' AND type='table'").fetchone():
        return out
    total = con.execute("SELECT COUNT(*) FROM strategy_direct_cases").fetchone()[0]
    rows = con.execute("""SELECT case_id,confirmed_at,signal_id,
        CASE WHEN length(CAST(evidence AS BLOB))<=? THEN evidence END
        FROM strategy_direct_cases ORDER BY confirmed_at DESC,case_id LIMIT ?""",(MAX_BYTES,MAX_CASES)).fetchall()
    out["inspected_cases"],out["uninspected_cases"] = len(rows),total-len(rows)
    # One bounded indexed lookup over only these exact identities/variants.
    outcomes = {}
    if rows and con.execute("SELECT 1 FROM sqlite_master WHERE name='precision_outcomes' AND type='table'").fetchone():
        keys = [row[0] for row in rows]
        variants = ("original",*VARIANTS)
        marks = lambda n: ",".join("?" for _ in range(n))
        sql = f"""SELECT case_id,variant,CASE WHEN length(CAST(result AS BLOB))<=? THEN result END
            FROM precision_outcomes WHERE case_id IN ({marks(len(keys))}) AND variant IN ({marks(len(variants))})"""
        for key,k,raw in con.execute(sql,(MAX_RESULT_BYTES,*keys,*variants)):
            # Present malformed/oversize rows stay unknown, not pending.
            outcomes[(key,k)] = _decode(raw) or {}
    # A published next-open comparison requires the exact recorded linked
    # ledger row as well as the case. Ordinary frozen shadows need no ledger.
    ledger = {}
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='signals' AND type='table'").fetchone():
        cols = {r[1] for r in con.execute("PRAGMA table_info(signals)")}
        ids = list({row[2] for row in rows if type(row[2]) is int and row[2] > 0})
        if {"id","raw"} <= cols and ids:
            marks = ",".join("?" for _ in ids)
            for sid,raw in con.execute(f"SELECT id,CASE WHEN length(CAST(raw AS BLOB))<=? THEN raw END FROM signals WHERE id IN ({marks})",(MAX_BYTES,*ids)):
                ledger[sid] = _decode(raw)
    def linked(key,sid,epoch):
        try:
            sig = ledger[sid]
            stamp = sig.get("_scan_config_epoch")
            return case_key(sig)==key and valid_stamp(stamp) and stamp["id"]==epoch
        except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
            return False
    groups = {}
    for key, ca, sid, raw in rows:
        d = _decode(raw)
        state, epoch = receipt_group(d)
        try:
            if case_key(d["signal"]) != key or confirmed_at(d["signal"]) != ca:
                state,epoch = "unknown",None
        except (KeyError,TypeError,AttributeError,ValueError,OverflowError):
            state,epoch = "unknown",None
        group = groups.setdefault((state,epoch), {"state":state,"epoch":epoch,"cases":0,"without_precision":0,"pairs":{}})
        group["cases"] += 1
        p = ((d.get("mandatory") or {}).get("precision") or {}) if isinstance(d,dict) and isinstance(d.get("mandatory"),dict) else {}
        if not isinstance(p,dict) or p.get("version") != PRECISION_VERSION or not isinstance(p.get("plans"),dict) or "original" not in p["plans"] or not _finite(p.get("decision_at")):
            group["without_precision"] += 1
            continue
        planned = [v for v in VARIANTS if (v in p["plans"] if not v.startswith("next_") else _timely(d,p,sid,v))]
        if not planned:
            group["without_precision"] += 1
            continue
        pending = p["decision_at"] <= now <= p["decision_at"] + HORIZON + 60
        for v in planned:
            counts = group["pairs"].setdefault(v,Counter({k:0 for k in FIELDS}))
            a = _classify(outcomes.get((key,"original")), token(key,d,p,"original",sid) if state=="known" else None, "original", pending=pending,decision=p["decision_at"],now=now)
            linked_variant = not v.startswith("next_") or linked(key,sid,epoch)
            b = _classify(outcomes.get((key,v)), token(key,d,p,v,sid) if state=="known" and linked_variant else None, v, pending=pending,decision=p["decision_at"],now=now)
            counts[_pair(a,b)] += 1
    out["groups"] = list(groups.values())
    out["scope"] += " Missing rows inside the research horizon are pending; late, malformed, mixed-epoch, unstamped, mismatched-plan or unlinked next-open evidence is unknown."
    return out
