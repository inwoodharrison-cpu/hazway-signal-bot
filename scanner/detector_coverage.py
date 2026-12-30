"""Read-only detector diagnostics from the exact scan input timestamps.

No candle prices, detector re-run, network calls or eligibility decisions.
"""
import datetime as dt
import math
from collections import Counter
from zoneinfo import ZoneInfo

COUNT_VERSION="scan-detector-counts-v1"
INPUT_VERSION="london-midpoint-input-v1"
LONDON="London breakout 15m (midpoint stop)"
COUNT_FIELDS=("raw","duplicate","expired","future","session_excluded","eligible")
UK=ZoneInfo("Europe/London")
M5=300
M15=900
MAX_INPUT=20000
MAX_STRATEGIES=250
STATES=("range_input_incomplete","waiting_first_london_close","london_prefix_input_incomplete",
        "aligned_inputs_available","window_elapsed")

def _clock(stamp):
    if type(stamp) not in (int,float) or not math.isfinite(stamp): return None
    try: day=dt.datetime.fromtimestamp(stamp,UK).date()
    except (ValueError,OverflowError,OSError): return None
    def local(hour):
        return int(dt.datetime.combine(day,dt.time(hour),UK).timestamp())
    start,finish,cutoff=map(local,(0,7,10))
    if not finish<=stamp<local(12):return None
    due=min(cutoff,int(stamp)//M15*M15)
    return start,finish,cutoff,due

def _state(re,rc,le,lc,elapsed):
    if rc<re:return "range_input_incomplete"
    if le==0:return "waiting_first_london_close"
    if lc<le:return "london_prefix_input_incomplete"
    return "window_elapsed" if elapsed else "aligned_inputs_available"

def london_input(fives,stamp):
    """Timestamp completeness of M5 inputs used to form the required M15s.
    A due bar may simply be arriving; this is not proof of a data-feed fault.
    """
    bounds=_clock(stamp)
    if bounds is None or not isinstance(fives,list) or len(fives)>MAX_INPUT:return None
    start,finish,cutoff,due=bounds
    seen=Counter()
    for row in fives:
        if not isinstance(row,dict):return None
        t=row.get("time")
        if type(t) in (int,float) and math.isfinite(t) and t%M5==0 and start<=t<due:
            seen[int(t)]+=1
    def complete(t):
        return all(seen[x]==1 for x in range(t,t+M15,M5))
    re=(finish-start)//M15
    rc=sum(complete(t) for t in range(start,finish,M15))
    le=(due-finish)//M15
    lc=0
    for t in range(finish,due,M15):
        if not complete(t):break
        lc+=1
    elapsed=stamp>=cutoff
    return {"version":INPUT_VERSION,"state":_state(re,rc,le,lc,elapsed),
            "range_expected_m15":re,"range_aligned_m15":rc,
            "london_due_m15":le,"london_contiguous_m15":lc,
            "first_possible_confirmation_at":finish+M15,"window_elapsed":elapsed}

def valid_input(row,stamp):
    """Project only fixed safe fields; cross-check persisted counts against clock."""
    if not isinstance(row,dict) or row.get("version")!=INPUT_VERSION:return None
    b=_clock(stamp)
    if b is None:return None
    start,finish,cutoff,due=b
    re,rc,le,lc=(row.get(k) for k in ("range_expected_m15","range_aligned_m15","london_due_m15","london_contiguous_m15"))
    if not all(type(x) is int for x in (re,rc,le,lc)):return None
    if re!=(finish-start)//M15 or le!=(due-finish)//M15 or not(0<=rc<=re and 0<=lc<=le):return None
    elapsed=stamp>=cutoff
    state=_state(re,rc,le,lc,elapsed)
    if row.get("state")!=state or row.get("window_elapsed") is not elapsed or row.get("first_possible_confirmation_at")!=finish+M15:return None
    return {"version":INPUT_VERSION,"state":state,"range_expected_m15":re,"range_aligned_m15":rc,
            "london_due_m15":le,"london_contiguous_m15":lc,
            "first_possible_confirmation_at":finish+M15,"window_elapsed":elapsed}

def active_names(report,armed_count):
    names=report.get("armed")
    if not isinstance(names,list) or len(names)!=armed_count or len(names)>MAX_STRATEGIES:return None
    if not all(isinstance(n,str) and 0<len(n)<=200 for n in names):return None
    if len(set(names))!=len(names):return None
    return set(names)

def active_counts(report,names):
    """Current-session detector raw outputs incl historical/expired candidates;
    not distinct setups. Legacy and malformed count rows stay unknown."""
    if names is None or report.get("detector_counts_version")!=COUNT_VERSION:return None
    rows=report.get("detector_counts")
    if not isinstance(rows,list) or len(rows)>MAX_STRATEGIES:return None
    total=Counter({k:0 for k in COUNT_FIELDS})
    found=set()
    for row in rows:
        if not isinstance(row,dict):return None
        name=row.get("strategy")
        if not isinstance(name,str):return None
        if name not in names:continue
        if name in found or row.get("excluded") is not None:return None
        counts={k:row.get(k) for k in COUNT_FIELDS}
        if not all(type(v) is int and 0<=v<=10000 for v in counts.values()):return None
        if counts["raw"]!=sum(v for k,v in counts.items() if k!="raw"):return None
        total.update(counts);found.add(name)
    return dict(total) if found==names else None

# The only approved overlap strategy. Diagnostics consume its single actual
# detector pass, not a second reconstruction or a trading decision.
OVERLAP="S/D zone rejection 5m (1h zones)"
OVERLAP_VERSION="overlap-sd-zone-input-v1"
H1=3600
ZONE_EVENTS=("waiting","broken","touch_no_rejection","rejection_build_held","rejection_built")
OVERLAP_COUNTS=("session_due_m5","session_present_m5","session_contiguous_m5",
    "history_m5","detector_h1","aligned_detector_h1","zones_observed",
    "zones_live_at_session_start","zones_new_in_session","zone_pool",
    *ZONE_EVENTS,"spaced_rejections","risk_cap_rejections")

def _overlap_clock(stamp):
    if type(stamp) not in (int,float) or not math.isfinite(stamp):return None
    try:day=dt.datetime.fromtimestamp(stamp,UK).date()
    except (ValueError,OverflowError,OSError):return None
    start=int(dt.datetime.combine(day,dt.time(12),UK).timestamp())
    end=int(dt.datetime.combine(day,dt.time(16),UK).timestamp())
    if not start<=stamp<end:return None
    return start,int(stamp)//M5*M5

def _overlap_states(r):
    due=r["session_due_m5"]
    if not due:input_state="waiting_first_overlap_close"
    elif r["session_present_m5"]<due or r["session_contiguous_m5"]<due:
        input_state="overlap_input_incomplete"
    elif r["aligned_detector_h1"]<r["detector_h1"]:
        input_state="detector_hour_alignment_uncertain"
    elif r["detector_h1"]<18:input_state="insufficient_zone_history"
    else:input_state="aligned_inputs_available"
    if not r["zone_pool"]:zone_state="no_unconsumed_observed_zones"
    elif r["risk_cap_rejections"]:zone_state="rejections_survived_detector_cap"
    elif r["rejection_built"]:zone_state="rejections_filtered_by_spacing_or_cap"
    elif r["rejection_build_held"]:zone_state="rejection_geometry_not_accepted"
    elif r["broken"] or r["touch_no_rejection"]:zone_state="first_encounters_without_rejection"
    else:zone_state="waiting_first_touch"
    return input_state,zone_state

def overlap_input(fives,stamp,trace):
    """Project one actual S/D detector traversal to observed zone-cycle counts.
    "Unconsumed" only means no encounter seen in this finite supplied slice.
    Timestamps must be ordered, singly aligned, closed; gaps are not filled.
    """
    bounds=_overlap_clock(stamp)
    if bounds is None or not isinstance(fives,list) or not 0<len(fives)<=MAX_INPUT or not isinstance(trace,dict):return None
    start,due=bounds
    times=[]
    for row in fives:
        if not isinstance(row,dict):return None
        t=row.get("time")
        if type(t) not in (int,float) or not math.isfinite(t) or t<0 or t%M5 or t+M5>due or (times and t<=times[-1]):return None
        times.append(int(t))
    seen=set(times)
    # Count independently verified constituent timestamps for actual higher bars.
    complete_hours={h+H1-M5 for h in {t//H1*H1 for t in times}
                    if all(t in seen for t in range(h,h+H1,M5))}
    hs=trace.get("higher_times")
    if not isinstance(hs,list) or len(hs)>len(times) or not all(type(t) is int and t in seen for t in hs) or len(set(hs))!=len(hs):return None
    raw=trace.get("zone_events")
    if not isinstance(raw,list) or len(raw)>max(0,len(hs)-17):return None
    zones=Counter({k:0 for k in ZONE_EVENTS});known_seen=set();built_times=Counter()
    old=new=0
    for z in raw:
        if not isinstance(z,(tuple,list)) or len(z)!=3:return None
        known,t,kind=z
        if type(known) is not int or known not in hs or known in known_seen or not isinstance(kind,str) or kind not in ZONE_EVENTS:return None
        known_seen.add(known)
        if (t is None)!=(kind=="waiting"):return None
        if t is not None and (type(t) is not int or t not in seen or t<=known):return None
        # Only zones known before their event; previous-session consumed
        # zones aren't included in today's overlap pool.
        if t is not None and t<start:continue
        if known+M5<=start:old+=1
        else:new+=1
        zones[kind]+=1
        if kind=="rejection_built":built_times[t]+=1
    def result_times(k):
        x=trace.get(k)
        if not isinstance(x,list) or len(x)>len(raw) or not all(type(t) is int and t in seen for t in x):return None
        return Counter(t for t in x if start<=t<due)
    spaced=result_times("spaced_times");cap=result_times("risk_cap_times")
    if spaced is None or cap is None or any(n>spaced[t] for t,n in cap.items()) or any(n>built_times[t] for t,n in spaced.items()):return None
    sp=sum(spaced.values());cp=sum(cap.values())
    if not 0<=cp<=sp<=zones["rejection_built"]:return None
    expected=(due-start)//M5
    present=sum(t in seen for t in range(start,due,M5))
    contiguous=0
    for t in range(start,due,M5):
        if t not in seen:break
        contiguous+=1
    r={"version":OVERLAP_VERSION,"session_due_m5":expected,"session_present_m5":present,"session_contiguous_m5":contiguous,
       "last_closed_m5_at":times[-1]+M5,"history_m5":len(times),"detector_h1":len(hs),
       "aligned_detector_h1":sum(t in complete_hours for t in hs),"zones_observed":len(raw),
       "zones_live_at_session_start":old,"zones_new_in_session":new,"zone_pool":old+new,**zones,
       "spaced_rejections":sp,"risk_cap_rejections":cp}
    r["state"],r["zone_state"]=_overlap_states(r)
    return r

def valid_overlap_input(row,stamp):
    """Strict safe projection of fixed counts for a completed overlap audit."""
    bounds=_overlap_clock(stamp)
    if bounds is None or not isinstance(row,dict) or row.get("version")!=OVERLAP_VERSION:return None
    start,due=bounds
    if not all(type(row.get(k)) is int and 0<=row[k]<=MAX_INPUT for k in OVERLAP_COUNTS):return None
    last=row.get("last_closed_m5_at")
    if type(last) is not int or not 0<last<=due or last%M5:return None
    r={"version":OVERLAP_VERSION,**{k:row[k] for k in OVERLAP_COUNTS},"last_closed_m5_at":last}
    if (r["session_due_m5"]!=(due-start)//M5 or not 0<=r["session_contiguous_m5"]<=r["session_present_m5"]<=r["session_due_m5"]
        or r["session_present_m5"]>r["history_m5"] or r["history_m5"]==0
        or not 0<=r["aligned_detector_h1"]<=r["detector_h1"]<=r["history_m5"]//12
        or not 0<=r["zone_pool"]<=r["zones_observed"]<=max(0,r["detector_h1"]-17)
        or r["zone_pool"]!=r["zones_live_at_session_start"]+r["zones_new_in_session"] or r["zone_pool"]!=sum(r[k] for k in ZONE_EVENTS)
        or not 0<=r["risk_cap_rejections"]<=r["spaced_rejections"]<=r["rejection_built"]):return None
    if r["session_present_m5"]==r["session_due_m5"] and r["session_due_m5"] and last!=due:return None
    r["state"],r["zone_state"]=_overlap_states(r)
    if row.get("state")!=r["state"] or row.get("zone_state")!=r["zone_state"]:return None
    return r
