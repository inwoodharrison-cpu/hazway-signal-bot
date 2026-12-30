"""Read-only bridge v1.28 source compatibility, not execution readiness.

The heartbeat does not carry installed EA version, symbol volume constraints,
actual input settings or broker fill proof. Never derive order size.
"""
import json
import math
import os
import sqlite3
from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

VERSION = "mt5-paper-plan-compat-v1"
MAX_CASES = 50
MAX_RAW = 64 * 1024


def _positive(v):
    try:
        return type(v) in (int,float) and math.isfinite(v) and v > 0
    except OverflowError:
        return False


def _number(v):
    return v == 0 and type(v) in (int,float) or _positive(v)


def split_volume(total, minimum, step, maximum):
    """Classify an already-specified hypothetical volume, never calculate lots.

    Mirrors v1.28's floor-half/step and remainder. Input specs must describe
    an aligned grid; malformed/missing broker data is explicitly unknown.
    """
    try:
        if not all(_positive(v) for v in (total,minimum,step,maximum)):
            return "unknown_specs"
        total,minimum,step,maximum = (Decimal(str(v)) for v in (total,minimum,step,maximum))
        if minimum > maximum or any(v.as_tuple().exponent < -8 for v in (total,minimum,step,maximum)):
            return "unknown_specs"
        if minimum % step or maximum % step:
            return "unknown_specs"
        if total < minimum or total > maximum or total % step:
            return "outside_volume_grid"
        half = (total / 2 / step).to_integral_value(rounding=ROUND_FLOOR)*step
        rest = total-half
        if half < minimum or rest < minimum:
            return "no_split_minimum"
        return "equal_two_tickets" if half == rest else "unequal_two_tickets"
    except (InvalidOperation, ValueError, TypeError, OverflowError):
        return "unknown_specs"


def signal_shape(row, *, be80_enabled=False):
    """Stored Signal Bot target model vs the fields actually sent by signal_cards."""
    try:
        side = row["side"]
        if side not in ("BUY","SELL"):
            return "unknown_plan"
        e,s,a,b = (row[k] for k in ("entry","sl","tp1","tp2"))
        if not all(_positive(x) for x in (e,s,a,b)):
            return "unknown_plan"
        sign = 1 if side=="BUY" else -1
        if not sign*(e-s)>0 or not 0<sign*(a-e)<=sign*(b-e):
            return "unknown_plan"
        raw = json.loads(row["raw"])
        if not isinstance(raw,dict):
            return "unknown_plan"
        meta=raw.get("paper_v2",{})
        if not isinstance(meta,dict):
            return "unknown_plan"
        mode=meta.get("exit")
        if mode not in (None,"part","single","eod"):
            return "unknown_plan"
        if (mode=="part" and a==b) or (mode in ("single","eod") and a!=b):
            return "unknown_plan"
        # A partially managed saved call is not the new OPEN signal-card wire path.
        if row.get("status")=="TP1":
            return "existing_partial_not_new_wire"
        if row.get("status")!="OPEN":
            return "unknown_plan"
        if mode=="eod":
            return "unsupported_signal_eod_not_serialized"
        if be80_enabled or row.get("be80_bar") is not None:
            return "unsupported_fixed_80pip_be"
        if a==b:
            # EA accepts equal targets as one final target; signal_cards omits
            # the tested exit flag, so terminal's independent BE/trail may differ.
            return "conditional_single_target_exit_settings_unknown"
        # Two distinct targets and half-at-TP1 + BE model can only map if
        # both legs are legal/equal and terminal's actual settings/fills agree.
        return "conditional_half_half_volume_unknown"
    except (KeyError,TypeError,ValueError,OverflowError):
        return "unknown_plan"


def auto_shape(row):
    """Current saved Auto Gold exits are not the same as pre-overlay MT5 cards."""
    from scanner import book as B
    try:
        if row.get("status")!="OPEN" or row.get("origin")!="gold" or row.get("sym")!="XAUUSD":
            return "unknown_plan"
        side=row["side"]
        e,s=(row[k] for k in ("entry","stop"))
        if side not in ("BUY","SELL") or not all(_positive(x) for x in (e,s)) or not ((s<e) if side=="BUY" else (s>e)):
            return "unknown_plan"
        if row.get("partial_at") is not None:
            if not _positive(row["partial_at"]):
                return "unknown_plan"
            profile=row.get("partial_profile")
            if profile==B.GOLD_PARTIAL_PROFILE:
                return "unsupported_four_quarter_targets"
            if profile in (B.GOLD_PARTIAL_PROFILE_OLD,"owner-override"):
                return "unsupported_three_unequal_targets"
            if profile==B.GOLD_RUN_PROFILE:
                return "unsupported_forty_percent_and_uncapped_runner"
            # Old/unstamped profile: do not infer its actual configured intent.
            return "unknown_partial_profile"
        lock=row.get("lock")
        if lock is not None:
            if not _number(lock):return "unknown_plan"
            if lock>0:return "unsupported_profit_lock"
        # A manual paper target is not serialized by the pre-overlay idea plan.
        if row.get("manual_target") is not None:
            return "unknown_manual_target_linkage"
        trail=row.get("trail")
        if trail is not None and not _number(trail):return "unknown_plan"
        rr=row.get("rr")
        if not _positive(rr):return "unknown_plan"
        if trail or rr>=10:
            # paper open_ended ignores finite placeholder; EA wire needs a TP.
            return "unsupported_uncapped_or_rule_exit"
        target=row.get("target")
        if not _positive(target) or not ((target>e) if side=="BUY" else (target<e)):
            return "unknown_plan"
        return "conditional_fixed_target_no_paper_wire_link"
    except (KeyError,TypeError,ValueError,OverflowError):
        return "unknown_plan"


def _book(con, table, fields, where, assessment):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name=? AND type='table'",(table,)).fetchone():
        return {"state":"unavailable","open_count":None,"inspected":0,"uninspected":None,"shapes":{}}
    try:
        cols={r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        # Required fields are fixed code-owned names. A migration/older schema
        # missing any of them is unknown; never synthesize substitute metadata.
        if not set(fields)<=cols:
            return {"state":"schema_unavailable","open_count":None,"inspected":0,"uninspected":None,"shapes":{}}
        n=con.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]
        columns=",".join(f"CASE WHEN length(CAST(raw AS BLOB))<={MAX_RAW} THEN raw END AS raw" if k=="raw" else k for k in fields)
        cur=con.execute(f"SELECT {columns} FROM {table} WHERE {where} ORDER BY id DESC LIMIT ?",(MAX_CASES,))
        names=[d[0] for d in cur.description]
        counters=Counter();inspected=0
        for row in cur:
            inspected+=1
            counters[assessment(dict(zip(names,row)))]+=1
        return {"state":"recorded" if n else "no_open_plans","open_count":n,"inspected":inspected,"uninspected":n-inspected,"shapes":dict(counters)}
    except (sqlite3.Error,TypeError,ValueError):
        return {"state":"unavailable","open_count":None,"inspected":0,"uninspected":None,"shapes":{}}


def report(S, now):
    """Only bounded aggregate labels; no account, symbol quotes or order geometry."""
    from scanner import book as B
    sc=getattr(S,"SCANNER",None)
    try:
        fresh=bool(sc and sc.live_bridge(now))
    except Exception:
        fresh=False
    result={"version":VERSION,"scope":"Read-only source-level representation against Bridge EA v1.28, not a trade approval, actual broker sizing, parity, or installed terminal verification.",
        "reference_ea_version":"1.28","installed_ea_version":"not_reported",
        "terminal_receipt":"fresh_report" if fresh else "not_currently_verified",
        "broker_volume_specs":"not_reported","terminal_input_settings":"not_reported","actual_execution_parity":"not_verified",
        "wire":{
            "target_slots":2,"first_leg":"floor half to broker step; second leg is remainder",
            "minimum_rule":"If either leg is below broker minimum, EA sends one whole ticket at final target; TP1 touch can still trigger BE, not a partial.",
            "odd_step_rule":"Odd step counts can split unequally. Equal halves cannot be inferred without exact broker volume constraints and actual filled size.",
            "signal_mapping":"Signal cards copy entry, stop, TP1 and final target, not tested exit/EOD metadata. Single-target independent BE/trailing settings may differ.",
            "auto_mapping":"Auto cards send their pre-overlay tested plan, not later stored paper quarter ladder, manual targets or explicit uncapped runner. Nonpartial open-ended display may still enforce a stored finite target; no uncapped intent is inferred.",
            "fill_scope":"Broker entry is rebased to broker price, first leg/second leg may be accepted or refused independently; paper MID results are not fills."
        },
        "reference_profiles":{
            "signal_distinct_targets":"conditional half/half plus BE; exact broker volume/grid and terminal settings unverified",
            "signal_equal_targets":"single final target representable; tested no-extra-BE exit flag not copied",
            "signal_eod":"unsupported by current signal-card mapping",
            B.GOLD_PARTIAL_PROFILE:"unsupported: four quarter targets",
            B.GOLD_PARTIAL_PROFILE_OLD:"unsupported: three unequal targets",
            B.GOLD_RUN_PROFILE:"unsupported: forty percent first target and uncapped runner",
        }}
    result["signal_open_plans"]={"state":"unavailable","open_count":None,"inspected":0,"uninspected":None,"shapes":{}}
    result["auto_gold_open_plans"]=dict(result["signal_open_plans"])
    try:
        with S.db() as con:
            result["signal_open_plans"]=_book(con,"signals",("status","side","entry","sl","tp1","tp2","raw","be80_bar"),
                "symbol='XAUUSD' AND status IN ('OPEN','TP1')",
                lambda r:signal_shape(r,be80_enabled=os.getenv("HAZWAY_BE80","0")=="1"))
            result["auto_gold_open_plans"]=_book(con,"scanner_paper",("status","origin","sym","side","entry","stop","target","rr","trail","lock","manual_target","partial_at","partial_profile"),
                "sym='XAUUSD' AND origin='gold' AND status='OPEN'",auto_shape)
    except Exception:
        pass
    # Separate aggregate of known source-plan representations, never geometry
    # or a transport payload; a missing field/table is explicitly unavailable.
    from scanner.paper_plan_contract import VERSION as PLAN_VERSION, signal_plan, auto_plan
    result["private_plan_contract"]={"version":PLAN_VERSION,"activation":False,"wire_version":"not_implemented",
        "scope":"Counts of private stored source-plan descriptions only. Exact volume partition requires caller-supplied already specified hypothetical total and real broker volume constraints.",
        "signal_open":{"state":"unavailable","open_count":None,"inspected":0,"uninspected":None,"shapes":{}},
        "auto_gold_open":{"state":"unavailable","open_count":None,"inspected":0,"uninspected":None,"shapes":{}}}
    def label(p): return p["state"]+":"+p["reason"]
    try:
        with S.db() as con:
            result["private_plan_contract"]["signal_open"]=_book(con,"signals",("symbol","status","side","entry","sl","tp1","tp2","raw","be80_bar","received","tracking_version"),
                "symbol='XAUUSD' AND status IN ('OPEN','TP1')",
                lambda r:label(signal_plan(r,now=now,be80_enabled=os.getenv("HAZWAY_BE80","0")=="1")))
            result["private_plan_contract"]["auto_gold_open"]=_book(con,"scanner_paper",("status","origin","sym","source","side","entry","stop","target","rr","trail","lock","manual_target","partial_at","partial_profile","partial_be","partial_tiers","opened","close_by","best","mark_at"),
                "sym='XAUUSD' AND origin='gold' AND status='OPEN'",lambda r:label(auto_plan(r,now=now)))
    except Exception:
        pass
    return result
