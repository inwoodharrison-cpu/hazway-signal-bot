
"""Synthetic, non-executing paper-plan lifecycle validation.

Only explicitly described fresh fixed-target plans. Signal: M1 MID touches,
stop first. Auto: closed M15 executable-side bars for stop/time only, and
explicit fresh synthetic executable-side quotes for tier fills. No venue,
spread, order, entry, dynamic trailing, opening-minute or session-gap proof.
Start is an explicitly assumed synthetic boundary, not a stored trade clock.
"""
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from mt5.plan_preflight import preflight_plan
from scanner.paper_plan_contract import partition_volume

VERSION = "demo-paper-lifecycle-v1"
MAX_EVENTS = 10000

def _price(v):
    if not isinstance(v,str) or len(v)>40:
        raise ValueError("price")
    d=Decimal(v)
    if not d.is_finite() or not 0<d<=Decimal("1000000000000") or d.as_tuple().exponent < -16:
        raise ValueError("price")
    return Fraction(d)

def _clock(v):
    if type(v) is not int or not 0<v<=4102444800:
        raise ValueError("clock")
    return v

def _output(state, reason, fills=(), remaining=None, stop=None, duplicates=0):
    return {"version":VERSION,"activation":False,"wire_version":"not_implemented",
            "scope":"Synthetic assumed-open price-level lifecycle only; no broker fills, sizing, actual position or P&L.",
            "state":state,"reason":reason,"events":list(fills),"remaining_steps":remaining,
            "stop":None if stop is None else str(stop),"duplicates_ignored":duplicates}

def replay(plan, *, total, minimum, maximum, step, start, now, events):
    """Pure replay of supplied synthetic events; never imports broker code.

    Each bar is {'kind':'bar','at':start seconds,'open':decimal text,
    'high':...,'low':...,'close':...}; quote is {'kind':'quote','at':seconds,
    'price':decimal text} representing the already selected executable side.
    Quotes certify synthetic observations only, not actual feed freshness.
    Bars must be contiguous by the source interval. Auto quotes may arrive
    within an unclosed bucket; after a partial, the mixed bar is excluded.
    Conflicting repeated identities, missing due bars and unknown inputs
    leave the observed prefix unresolved, not a terminal result. Once terminal,
    the unused suffix (including later corrections) is outside the replay proof;
    a separate corrected-prefix replay is needed to challenge such a result.
    """
    try:
        p=partition_volume(plan,total=total,minimum=minimum,maximum=maximum,step=step)
        q=preflight_plan(plan,total,minimum,maximum,step)
        if p["state"]!="representable" or q["state"]!="volume_only_representable" or p["leg_step_units"]!=[x["steps"] for x in q["legs"]]:
            return _output("rejected","source_or_allocation_not_representable")
        book=plan["source_book"]; interval=60 if book=="signal" else 900
        if plan.get("trail")!={"mode":"none"}:
            return _output("rejected","dynamic_trailing_not_modelled")
        be=plan.get("be")
        if be not in ({"mode":"none"},{"mode":"after_target","after_leg":1,"to":"entry"}):
            return _output("rejected","unknown_be_rule")
        if book=="signal" and ((len(plan["legs"])==2)!=(be["mode"]=="after_target")):
            return _output("rejected","signal_be_mismatch")
        start=_clock(start); now=_clock(now)
        if start%interval or now<start or not isinstance(events,list) or len(events)>MAX_EVENTS:
            return _output("rejected","invalid_synthetic_window")
        deadline=plan["deadline"]
        if deadline["mode"]=="none":
            end=None
        elif deadline["mode"]=="utc_deadline":
            end=Fraction(Decimal(deadline["at"]))
            if end<=start:return _output("rejected","deadline_before_start")
        else:return _output("rejected","unknown_deadline")
        if book=="auto" and end is None:return _output("rejected","unknown_auto_deadline")
        if book=="signal" and ((end is not None)!=(plan["source_policy"]=="eod")):
            return _output("rejected","signal_deadline_mismatch")
        entry=_price(plan["entry"]); stop=_price(plan["initial_stop"])
        targets=[_price(x["target"]) for x in plan["legs"]]
        fractions=[Fraction(x["fraction"]) for x in plan["legs"]]
        units=p["leg_step_units"]; remaining=sum(units)
        sign=1 if plan["side"]=="BUY" else -1
        cursor=start; prior_time=start; count=0; fills=[]; seen={}; duplicates=0
        terminal=None
        def emit(kind, at, px, n, tier=None):
            record={"kind":kind,"at":at,"price":str(px),"step_units":n}
            if tier is not None:record.update(tier=tier,fraction=str(fractions[tier-1]))
            fills.append(record)
        def status(state,reason):
            return _output(state,reason,fills,remaining,stop,duplicates)
        for event in events:
            # A terminal causal prefix is complete; subsequent observations
            # are outside its proof window and cannot rewrite the outcome.
            if terminal:break
            if not isinstance(event,dict):return status("unresolved","malformed_event")
            kind=event.get("kind"); at=_clock(event.get("at"))
            if kind=="bar":
                if set(event)!={"kind","at","open","high","low","close"} or at%interval:
                    return status("unresolved","malformed_bar")
                o,h,l,c=(_price(event[k]) for k in ("open","high","low","close"))
                if not l<=min(o,c)<=max(o,c)<=h:return status("unresolved","invalid_ohlc")
                observed=at+interval; key=(kind,at); value=(o,h,l,c)
            elif kind=="quote" and book=="auto":
                if set(event)!={"kind","at","price"}:return status("unresolved","malformed_quote")
                px=_price(event["price"]);observed=at;key=(kind,at);value=(px,)
            else:return status("unresolved","unsupported_event_basis")
            if key in seen:
                if seen[key]!=value:return status("unresolved","conflicting_duplicate")
                duplicates+=1;continue
            if observed>now:return status("unresolved","unclosed_or_future_event")
            if observed<prior_time:return status("unresolved","out_of_order_event")
            if at<start:return status("unresolved","pre_start_event")
            seen[key]=value;prior_time=observed
            if kind=="bar":
                if at<cursor:
                    # Only the Auto mixed bucket deliberately skipped after a quote-tier.
                    if book=="auto" and at==cursor-interval:continue
                    return status("unresolved","unexpected_bar")
                if at!=cursor:return status("unresolved","missing_completed_bar")
                cursor+=interval
                adverse=l if sign>0 else h; favorable=h if sign>0 else l
                # Auto deadline takes first executable open; Signal EOD waits
                # for closed minute, with stop/targets first.
                if book=="auto" and at>=end:
                    kind_exit="stop" if sign*(o-stop)<=0 else "deadline"
                    emit(kind_exit,at,o,remaining);remaining=0;terminal=kind_exit;continue
                if sign*(adverse-stop)<=0:
                    px=o if book=="auto" and sign*(o-stop)<0 else stop
                    emit("stop",observed,px,remaining);remaining=0;terminal="stop";continue
                if book=="auto":continue
            else:
                if observed>=cursor+interval:return status("unresolved","missing_completed_bar")
                if sign*(px-stop)<=0:
                    emit("stop",observed,px,remaining);remaining=0;terminal="stop";continue
                if observed>=end:
                    emit("deadline",observed,px,remaining);remaining=0;terminal="deadline";continue
                favorable=px
            # Signal completed bar touch and Auto explicit quote have separate bases.
            touched=False
            while count<len(targets) and sign*(favorable-targets[count])>=0:
                emit("target",observed,targets[count],units[count],count+1)
                remaining-=units[count];count+=1;touched=True
            if touched and be["mode"]=="after_target" and count>=be["after_leg"]:
                stop=entry  # never re-check same observed event at the new stop
            if remaining==0:terminal="targets";continue
            if book=="auto" and touched:
                cursor=max(cursor,((observed+interval-1)//interval)*interval)
            if book=="signal" and end is not None and observed>=end:
                emit("deadline",observed,c,remaining);remaining=0;terminal="deadline"
        if terminal:return status("completed",terminal)
        if now>=cursor+interval:return status("unresolved","missing_completed_bar")
        return status("pending","no_terminal_observation")
    except (KeyError,TypeError,ValueError,AttributeError,InvalidOperation,OverflowError,ZeroDivisionError):
        if "fills" in locals():
            return _output("unresolved","invalid_plan_or_event",fills,remaining,stop,duplicates)
        return _output("rejected","invalid_plan_or_event")
