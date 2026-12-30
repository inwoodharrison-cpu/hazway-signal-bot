"""Private, versioned source-plan description and exact volume-grid preflight.

No order serialization, execution, sizing from balance/risk, or activation.
Only explicit stored paper plan semantics are described; unknown fails closed.
"""
import datetime as dt
import json
import math
from decimal import Decimal, InvalidOperation
from fractions import Fraction

VERSION = "gold-paper-plan-v1"
V1_WIRE = "not_implemented"
_MAX_SAFE = Decimal("1000000000000")
_MAX_VOLUME = Decimal("1000000000")


def _decimal(value, *, volume=False, positive=True):
    if isinstance(value,bool) or not isinstance(value,(int,float,str,Decimal)):
        raise ValueError("invalid_decimal")
    raw=str(value)
    if len(raw)>40:
        raise ValueError("invalid_decimal")
    x=Decimal(raw)
    if not x.is_finite() or abs(x)>(_MAX_VOLUME if volume else _MAX_SAFE) or (x<=0 if positive else x<0):
        raise ValueError("invalid_decimal")
    if x.as_tuple().exponent < (-8 if volume else -16):
        raise ValueError("invalid_volume_precision")
    return x


def _str(value):
    """Canonical non-exponent exact decimal string, no rounding."""
    x=value if isinstance(value,Decimal) else _decimal(value,positive=False)
    if x==0:return "0"
    text=format(x,"f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _blank(book):
    return {"version":VERSION,"source_book":book,"source_version":None,"source_policy":None,
            "state":"unknown","reason":"missing_source_metadata","activation":False,
            "wire_version":V1_WIRE,"wire_v1_support":"unknown","legs":[]}


def _geometry(row, stop_key):
    side=row.get("side")
    if side not in ("BUY","SELL"):
        raise ValueError("invalid_side")
    e,s=_decimal(row["entry"]),_decimal(row[stop_key])
    sign=1 if side=="BUY" else -1
    risk=sign*(e-s)
    if risk<=0:
        raise ValueError("invalid_initial_stop")
    return side,e,s,sign,risk


def _target(price,e,sign,risk):
    px=_decimal(price)
    reward=sign*(px-e)
    if reward<=0:
        raise ValueError("invalid_target")
    # R is a derived informational ratio; avoid rounding nonterminating
    # decimal divisions into a purported exact value. Price and fraction
    # remain exact; ratio as rational numerator/denominator is lossless.
    r=Fraction(reward)/Fraction(risk)
    return {"target":_str(px),"r_ratio":{"n":str(r.numerator),"d":str(r.denominator)}}


def _leg(price,e,sign,risk,fraction,filled=False):
    return {"kind":"target","fraction":_str(fraction),"filled":bool(filled),**_target(price,e,sign,risk)}


def _integer_count(v):
    if isinstance(v,bool) or type(v) not in (int,float) or not math.isfinite(v) or int(v)!=v or v<0:
        raise ValueError("invalid_partial_count")
    return int(v)


def _time(v):
    if not isinstance(v,str) or len(v)>80:
        raise ValueError("invalid_received_time")
    t=dt.datetime.fromisoformat(v.replace("Z","+00:00"))
    if t.tzinfo is None:t=t.replace(tzinfo=dt.timezone.utc)
    return int(t.timestamp())


def signal_plan(row, *, now=None, be80_enabled=None):
    """Stored Signal Bot targets plus its recorded tracking/exit provenance."""
    from signal_tracking import VERSION as TRACKING_VERSION, BE_TRIGGER, BE_ACTIVE_FROM
    from paper_v2 import eod_for
    out=_blank("signal")
    try:
        if not {"symbol","status","received","tracking_version","be80_bar","raw"} <= set(row):
            raise ValueError("missing_signal_metadata")
        if row.get("symbol")!="XAUUSD" or row.get("status") not in ("OPEN","TP1"):
            raise ValueError("not_open_gold")
        side,e,s,sign,risk=_geometry(row,"sl")
        received=_time(row.get("received"))
        clock=_decimal(now)
        if received<=0 or received>clock:raise ValueError("future_received")
        raw=json.loads(row["raw"])
        if not isinstance(raw,dict):raise ValueError("invalid_raw")
        meta=raw.get("paper_v2",{})
        if not isinstance(meta,dict):raise ValueError("invalid_metadata")
        mode=meta.get("exit")
        if mode not in (None,"part","single","eod"):raise ValueError("invalid_exit_mode")
        a,b=_decimal(row["tp1"]),_decimal(row["tp2"])
        if not 0<sign*(a-e)<=sign*(b-e):raise ValueError("invalid_targets")
        single=a==b
        if (mode=="part" and single) or (mode in ("single","eod") and not single):
            raise ValueError("metadata_targets_conflict")
        state=row["status"];filled=1 if state=="TP1" else 0
        if single and filled:raise ValueError("single_target_partial_conflict")
        legs=[_leg(b,e,sign,risk,"1")] if single else [_leg(a,e,sign,risk,"0.5",filled==1),_leg(b,e,sign,risk,"0.5")]
        deadline={"mode":"none"}
        if mode=="eod":
            deadline={"mode":"utc_deadline","at":_str(Decimal(eod_for(received//60*60+60))),
                      "source":"stored_received_plus_paper_v2_eod_rule"}
        armed=row.get("be80_bar") is not None
        if armed and not received<=_decimal(row["be80_bar"])<=clock:
            raise ValueError("invalid_armed_be_clock")
        early={"mode":"unknown","source":"runtime_setting_not_persisted"}
        if type(be80_enabled) is bool:
            early={"mode":"fixed_distance" if be80_enabled or armed else "disabled","source":"current_runtime_setting_not_original_plan"}
            if be80_enabled or armed:early.update(distance=_str(BE_TRIGGER),already_armed=armed,activation_from=BE_ACTIVE_FROM,trigger="completed_minute_then_next_minute")
        out.update(side=side,entry=_str(e),initial_stop=_str(s),recorded_effective_stop=None if armed else _str(e if filled else s),
                   recorded_stop_scope="early_be_armed_not_broker_stop" if armed else "stored_signal_state_not_broker_stop",legs=legs,source_policy=mode or "stored_target_model",
                   source_version=row.get("tracking_version") if isinstance(row.get("tracking_version"),str) else None,
                   be={"mode":"none"} if single else {"mode":"after_target","after_leg":1,"to":"entry"},
                   early_be=early,trail={"mode":"none"},profit_lock={"mode":"none"},deadline=deadline,
                   uncapped_runner=False,partial_tiers_already_filled=filled,
                   wire_v1_support="unsupported" if mode=="eod" else "conditional")
        if out["source_version"]!=TRACKING_VERSION:
            out.update(state="unknown",reason="tracking_version_not_current")
        elif filled:
            out.update(state="unsupported",reason="existing_partial_not_new_plan")
        elif deadline["mode"]=="utc_deadline" and _decimal(deadline["at"])<=clock:
            out.update(state="unsupported",reason="stored_deadline_already_due")
        elif early["mode"]=="unknown":
            out.update(state="unknown",reason="early_be_runtime_setting_unknown")
        elif early["mode"]=="fixed_distance":
            out.update(state="unsupported",reason="fixed_distance_be_not_preflight_supported",wire_v1_support="unsupported")
        else:
            out.update(state="described",reason="source_geometry_and_exit_model_described")
    except (KeyError,TypeError,ValueError,InvalidOperation,OverflowError,OSError):
        out.update(state="unknown",reason="invalid_or_missing_signal_metadata")
    return out


def auto_plan(row, *, now=None):
    """Describe stored Auto paper exit profiles, not pre-overlay MT5 ideas."""
    from scanner import book as B
    out=_blank("auto")
    try:
        if not {"sym","origin","source","status","opened","close_by","trail","lock","partial_at","partial_profile","partial_be","partial_tiers","manual_target","best","mark_at"} <= set(row):
            raise ValueError("missing_auto_metadata")
        if row.get("sym")!="XAUUSD" or row.get("origin")!="gold" or row.get("source")!="oanda" or row.get("status")!="OPEN":
            raise ValueError("not_open_native_gold")
        side,e,s,sign,risk=_geometry(row,"stop")
        opened=_decimal(row["opened"])
        clock=_decimal(now)
        if opened>clock:raise ValueError("future_open")
        deadline=_decimal(row["close_by"]) if row.get("close_by") is not None else opened+Decimal(B.PAPER_MAX_AGE)
        if deadline<=opened:raise ValueError("invalid_deadline")
        close={"mode":"utc_deadline","at":_str(deadline),"source":"stored_close_by" if row.get("close_by") is not None else "stored_opened_plus_book_default"}
        trail=_decimal(row["trail"],positive=False) if row.get("trail") is not None else Decimal(0)
        lock=_decimal(row["lock"],positive=False) if row.get("lock") is not None else Decimal(0)
        trail_info={"mode":"distance","distance":_str(trail)} if trail else {"mode":"none"}
        lock_info={"mode":"after_gain","trigger_distance":_str(B.GOLD_LOCK),"distance":_str(lock)} if lock else {"mode":"none"}
        out.update(side=side,entry=_str(e),initial_stop=_str(s),deadline=close,trail=trail_info,profit_lock=lock_info,
                   early_be={"mode":"none"},uncapped_runner=False,partial_tiers_already_filled=0)
        if row.get("partial_at") is None:
            # A pre-overlay/unversioned fixed plan can preserve its stored
            # target, but open_ended is a display test, not proof that the
            # actual paper_step ignores the finite target. Never create a runner.
            target=row["manual_target"] if row.get("manual_target") is not None else row["target"]
            out.update(legs=[_leg(target,e,sign,risk,"1")],be={"mode":"none"},
                       source_policy="stored_manual_target" if row.get("manual_target") is not None else "stored_finite_target",
                       state="unknown",reason="unversioned_nonpartial_plan")
            return out
        at=_decimal(row["partial_at"])
        if at<opened or at>clock:raise ValueError("partial_clock_invalid")
        if row.get("manual_target") is not None:raise ValueError("partial_and_manual_target_conflict")
        profile=row.get("partial_profile")
        if profile not in (B.GOLD_PARTIAL_PROFILE,B.GOLD_PARTIAL_PROFILE_OLD,B.GOLD_RUN_PROFILE):
            out.update(source_policy="unknown_partial_profile",reason="unversioned_or_unknown_partial_profile")
            return out
        if type(row.get("partial_be")) not in (bool,int,float) or row["partial_be"] not in (0,1):
            raise ValueError("unknown_partial_be")
        count=_integer_count(row.get("partial_tiers"))
        runner=profile==B.GOLD_RUN_PROFILE
        if profile==B.GOLD_PARTIAL_PROFILE:fr=("0.25","0.25","0.25","0.25")
        elif runner:fr=("0.4","0.6")
        else:fr=("0.4","0.4","0.2")
        priced=1 if runner else len(fr)
        if count>priced or (not runner and count==priced):raise ValueError("inconsistent_open_partial_count")
        # Use the exact actual tracker-derived target output, not a new
        # rounded level. Cross-check known profile and unmodified stored stop
        # math against the source implementation; a drift is unclassified.
        info=B.partial_info(row)
        targets=info["targets"]
        if info["tiers"]!=count or len(targets)!=priced:
            raise ValueError("partial_info_mismatch")
        legs=[]
        for i,t in enumerate(targets):
            expected=row["entry"]+sign*abs(row["entry"]-row["stop"])*(i+1)
            if t.get("r")!=i+1 or t.get("filled") is not (i<count) or _str(t["fraction"])!=fr[i] or t["price"]!=expected:
                raise ValueError("partial_info_mismatch")
            leg=_leg(t["price"],e,sign,risk,fr[i],i<count)
            leg["tier_r"]=i+1
            legs.append(leg)
        if runner:legs.append({"kind":"runner","fraction":"0.6","target":None,"r_ratio":None,"filled":False})
        out.update(source_policy=profile,source_version=profile,legs=legs,
                   be={"mode":"after_target","after_leg":1,"to":"entry"} if bool(row["partial_be"]) else {"mode":"none"},
                   uncapped_runner=runner,partial_tiers_already_filled=count,wire_v1_support="unsupported")
        # The recorded paper stop is separate from initial risk. It may be
        # tightened by already-earned BE or stored best/trail/lock. No live
        # quote is fetched; missing/stale dynamic watermark fails closed.
        if row.get("best") is not None:_decimal(row["best"])
        effective=_decimal(B.stop_now(row))
        if sign*(effective-s)<0:raise ValueError("recorded_stop_loosened")
        out.update(recorded_effective_stop=_str(effective),recorded_stop_scope="stored_paper_watermark_not_live_or_broker_stop")
        dynamic=bool(trail or lock or (count and row.get("partial_be")))
        stamp=row.get("mark_at")
        if dynamic and (stamp is None or not 0<_decimal(stamp)<=clock or clock-_decimal(stamp)>300):
            out.update(state="unknown",reason="dynamic_stop_watermark_stale_or_missing")
        elif runner:
            out.update(state="unsupported",reason="uncapped_runner_preflight_unsupported")
        elif count:
            out.update(state="unsupported",reason="existing_partial_not_new_plan")
        elif effective!=s:
            out.update(state="unsupported",reason="recorded_stop_already_adjusted")
        elif deadline<=clock:
            out.update(state="unsupported",reason="stored_deadline_already_due")
        elif lock:
            out.update(state="unsupported",reason="profit_lock_preflight_unsupported")
        else:
            out.update(state="described",reason="persisted_partial_profile_described")
    except (KeyError,TypeError,ValueError,InvalidOperation,OverflowError):
        out.update(state="unknown",reason="invalid_or_missing_auto_metadata")
    return out


def partition_volume(plan, *, total, minimum, maximum, step):
    """Exact integer-step allocation of caller's already specified total.

    No risk sizing, currency conversion, recommendation, or fallback. A result
    only certifies arithmetic representability of source-plan fractions.
    """
    out={"version":VERSION,"activation":False,"scope":"Hypothetical exact step partition only; not order sizing, volume recommendation, risk or execution approval."}
    try:
        if not isinstance(plan,dict) or plan.get("version")!=VERSION or plan.get("state")!="described" or plan.get("activation") is not False or plan.get("wire_version")!=V1_WIRE:
            return {**out,"state":"rejected","reason":"source_plan_not_described"}
        if plan.get("uncapped_runner") is not False or plan.get("partial_tiers_already_filled")!=0:
            return {**out,"state":"rejected","reason":"runner_or_existing_partial"}
        if plan.get("recorded_effective_stop")!=plan.get("initial_stop") or (plan.get("early_be") or {}).get("mode") not in ("none","disabled") or (plan.get("profit_lock") or {}).get("mode")!="none":
            return {**out,"state":"rejected","reason":"recorded_stop_or_extra_exit_state_not_supported"}
        legs=plan.get("legs")
        if not isinstance(legs,list) or not 1<=len(legs)<=4 or any(not isinstance(x,dict) or x.get("kind")!="target" or x.get("filled") is not False for x in legs):
            return {**out,"state":"rejected","reason":"unsupported_legs"}
        amounts=[Fraction(_decimal(x["fraction"],volume=True)) for x in legs]
        from signal_tracking import VERSION as TRACKING_VERSION
        from scanner import book as B
        if plan.get("source_book")=="signal" and plan.get("source_version")==TRACKING_VERSION:
            expected=[Fraction(1)] if len(legs)==1 else [Fraction(1,2)]*2
        elif plan.get("source_book")=="auto" and plan.get("source_version")==B.GOLD_PARTIAL_PROFILE:
            expected=[Fraction(1,4)]*4
        elif plan.get("source_book")=="auto" and plan.get("source_version")==B.GOLD_PARTIAL_PROFILE_OLD:
            expected=[Fraction(2,5),Fraction(2,5),Fraction(1,5)]
        else:
            return {**out,"state":"rejected","reason":"source_version_not_supported"}
        if amounts!=expected:
            return {**out,"state":"rejected","reason":"fractions_do_not_match_source_profile"}
        e,stop=_decimal(plan["entry"]),_decimal(plan["initial_stop"])
        side=plan.get("side")
        if side not in ("BUY","SELL"):raise ValueError("invalid_side")
        sign=1 if side=="BUY" else -1
        rewards=[sign*(_decimal(x["target"])-e) for x in legs]
        if not sign*(e-stop)>0 or rewards[0]<=0 or any(a>=b for a,b in zip(rewards,rewards[1:])):
            return {**out,"state":"rejected","reason":"invalid_target_geometry"}
        if sum(amounts)!=1:
            return {**out,"state":"rejected","reason":"fractions_do_not_sum_to_one"}
        t,lo,hi,inc=(Fraction(_decimal(x,volume=True)) for x in (total,minimum,maximum,step))
        if lo>hi or (lo/inc).denominator!=1 or (hi/inc).denominator!=1:
            return {**out,"state":"rejected","reason":"unknown_volume_grid"}
        units=t/inc
        if not lo<=t<=hi or units.denominator!=1 or units>2**53-1:
            return {**out,"state":"rejected","reason":"total_outside_volume_grid"}
        part=[units*f for f in amounts]
        if any(u.denominator!=1 for u in part):
            return {**out,"state":"rejected","reason":"nonintegral_exact_fraction"}
        if any(not lo<=u*inc<=hi for u in part):
            return {**out,"state":"rejected","reason":"leg_outside_broker_volume_bounds"}
        return {**out,"state":"representable","reason":"exact_integer_steps","total_step_units":int(units),
                "leg_step_units":[int(u) for u in part],"wire_v1_support":plan["wire_v1_support"]}
    except (KeyError,TypeError,ValueError,InvalidOperation,OverflowError,ZeroDivisionError):
        return {**out,"state":"rejected","reason":"invalid_or_missing_volume_or_fraction"}
