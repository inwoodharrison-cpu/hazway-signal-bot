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
