"""Free existing OANDA quote sample proxy; not venue trade flow or an entry gate."""
from contextlib import closing
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from threading import Lock
import math
import sqlite3
import time

VERSION="oanda-received-quote-activity-v1"
WINDOW=300
GAP=15
ARCHIVE_GRACE=15
MAX_ROWS=5000
CACHE_SECONDS=30
SCOPE=("Existing OANDA received bid/ask samples only. Up/down/unchanged midpoint observations are quote activity, not executed trades, aggression, exchange volume, delta, absorption, or a complete tick tape. "
       "Continuity refers to this process archive only. Not a strategy, order, broker fill or profitability proof. No new provider request or archive capture.")

def _num(v):
    try:return type(v) in (int,float) and math.isfinite(v)
    except OverflowError:return False

def summary(path,as_of=None):
    stamp=time.time() if as_of is None else as_of
    out={"version":VERSION,"scope":SCOPE,"state":"unavailable","as_of_s":stamp,
         "source":"OANDA XAU_USD stored bid/ask samples","window_s":WINDOW,
         "archive_grace_s":ARCHIVE_GRACE,"quote_activity":None}
    if not _num(stamp) or stamp<WINDOW+ARCHIVE_GRACE:
        return {**out,"reason":"invalid_clock"}
    end=int((stamp-ARCHIVE_GRACE)//WINDOW)*WINDOW;start=end-WINDOW
    out.update(start_s=start,end_exclusive_s=end,window_age_s=round(stamp-end,2))
    try:
        if not path or not Path(path).is_file():return {**out,"reason":"archive_not_found"}
        with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True,timeout=.25)) as con:
            con.execute("PRAGMA query_only=ON")
            if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ticks'").fetchone():
                return {**out,"reason":"archive_not_initialized"}
            rows=con.execute("""SELECT boot,seq,at,received,bid,ask FROM ticks
                WHERE received>=? AND received<? ORDER BY received, rowid LIMIT ?""",(start,end,MAX_ROWS+1)).fetchall()
    except (OSError,sqlite3.Error,ValueError,TypeError):return {**out,"reason":"archive_unreadable"}
    if len(rows)>MAX_ROWS:return {**out,"reason":"window_bound_exceeded"}
    out["observed_sample_rows"]=len(rows)
    if not rows:return {**out,"state":"missing","reason":"no_stored_samples_in_window"}
    past=None;unique=up=down=flat=repeat=0;previous_mid=None
    first_receipt=None;last_receipt=None;max_gap=0.0
    for boot,seq,at,receipt,bid,ask in rows:
        if not isinstance(boot,str) or not boot or len(boot)>128 or type(seq) is not int or seq<0 or not all(_num(x) for x in (at,receipt,bid,ask)) or not 0<bid<=ask or not -3<=receipt-at<=GAP:
            return {**out,"state":"gap","reason":"invalid_observed_quote"}
        if past:
            prev_boot,prev_seq,prev_at,prev_receipt,prev_bid,prev_ask=past
            gap=receipt-prev_receipt
            if boot!=prev_boot or seq!=prev_seq+1 or at<prev_at or gap<0 or gap>GAP:
                return {**out,"state":"gap","reason":"archive_sequence_or_receipt_gap"}
            max_gap=max(max_gap,gap)
            if at==prev_at:
                if bid!=prev_bid or ask!=prev_ask:return {**out,"state":"gap","reason":"conflicting_provider_timestamp"}
                repeat+=1;past=(boot,seq,at,receipt,bid,ask);last_receipt=receipt;continue
        else:first_receipt=receipt
        midpoint=(Decimal(str(bid))+Decimal(str(ask)))/2
        if previous_mid is not None:
            if midpoint>previous_mid:up+=1
            elif midpoint<previous_mid:down+=1
            else:flat+=1
        unique+=1;previous_mid=midpoint;past=(boot,seq,at,receipt,bid,ask);last_receipt=receipt
    if first_receipt-start>GAP or end-last_receipt>GAP:return {**out,"state":"gap","reason":"window_boundary_gap"}
    changes=up+down+flat
    out.update(state="observed_contiguous_samples",quote_activity={
        "unique_provider_observations":unique,"repeated_provider_observations":repeat,
        "up_midpoint":up,"down_midpoint":down,"unchanged_midpoint":flat,
        "signed_quote_change_fraction":round((up-down)/changes,4) if changes else None,
        "max_receipt_gap_s":round(max_gap,3)})
    return out

_lock=Lock()
_cache=None
def cached_summary(path,as_of=None):
    global _cache
    stamp=time.time() if as_of is None else as_of
    with _lock:
        if _cache is not None:
            stored_path,at,data=_cache
            if path==stored_path and 0<=stamp-at<CACHE_SECONDS:return deepcopy(data)
        data=summary(path,stamp)
        _cache=(path,stamp,data)
        return deepcopy(data)
