"""Aggregate-only read side; never starts or initializes research collection."""
from contextlib import closing
from decimal import InvalidOperation, localcontext
import hashlib
import json
from pathlib import Path
import sqlite3

from . import orderflow_evidence as E, orderflow_profile as P, elder_freeze as F, elder_transfer as X

VERSION="orderflow-status-aggregate-v1"
RECENT_MINUTES=60
MAX_LEDGER_INSPECT_BYTES=2*1024*1024
SCOPE=("Stored separate-venue research evidence only. Retained status labels are not validation; recent "
       "receipt checks assess the retained records, not a live connection, entitlement or independent source "
       "authentication. Missing older history may have expired, been pruned or never been captured. Frozen "
       "copies are as recorded, not current provider revalidation or profitability proof.")


def _empty(state):
    return {"state":state}


def _venue(c,as_of):
    out={"state":"not_initialized","retention":{"configured_max_minutes":E.MAX_MINUTES,
         "configured_max_ladder_bytes":E.MAX_LADDER_BYTES,"older_history":"unknown"},
         "retained":None,"recent":None}
    if not F._table(c,"orderflow_minute_evidence"):return out
    end=as_of//E.MINUTE*E.MINUTE
    start=end-RECENT_MINUTES*E.MINUTE
    rows=c.execute("SELECT minute,CASE status WHEN 'admitted' THEN 'admitted' WHEN 'conflict' THEN 'conflict' ELSE 'other' END AS status FROM orderflow_minute_evidence LIMIT ?",(E.MAX_MINUTES+1,)).fetchall()
    if len(rows)>E.MAX_MINUTES:
        out["state"]="storage_bound_exceeded"
        return out
    retained={"rows":len(rows),"admitted_labels":0,"conflict_labels":0,"other_labels":0,
              "older_than_configured_time_bound":0,"noncompleted_or_invalid_time_rows":0}
    for row in rows:
        t=row["minute"]; state=row["status"]
        retained["admitted_labels" if state=="admitted" else "conflict_labels" if state=="conflict" else "other_labels"]+=1
        if type(t) is not int or t<0 or t%E.MINUTE or t>=end:
            retained["noncompleted_or_invalid_time_rows"]+=1
        elif t<as_of-E.RETENTION:
            retained["older_than_configured_time_bound"]+=1
    out["retained"]=retained
    # Bounded actual receipt validation for the recent fixed denominator, not
    # revalidation of every retained ladder or reconstruction of missing rows.
    rows=c.execute("""SELECT minute,CASE WHEN length(source)<=128 THEN source END AS source,
                      version,observed_at,source_start,source_end,reference_requested_at,
                      CASE WHEN length(total)<=32 THEN total END AS total,
                      CASE WHEN length(delta)<=32 THEN delta END AS delta,
                      aggregate_count,first_id,last_id,CASE WHEN length(digest)=64 THEN digest END AS digest,
                      CASE WHEN length(status)<=16 THEN status END AS status,
                      CASE WHEN length(CAST(ladder AS BLOB))<=? THEN ladder END AS ladder
                      FROM orderflow_minute_evidence WHERE minute>=? AND minute<? ORDER BY minute LIMIT ?""",
                      (E.MAX_BYTES,start,end,RECENT_MINUTES+1)).fetchall()
    if len(rows)>RECENT_MINUTES:
        out["state"]="recent_storage_bound_exceeded";return out
    by={}; dup=set()
    for row in rows:
        if row["minute"] in by: dup.add(row["minute"])
        by[row["minute"]]=row
    recent={"expected_completed_minutes":RECENT_MINUTES,"receipt_checked_minutes":0,"conflict_minutes":0,
            "not_observed_as_of_minutes":0,"invalid_minutes":0,"missing_minutes":0,
            "contiguous_verified_suffix_minutes":0,"misaligned_rows":sum(type(t) is not int or t%E.MINUTE!=0 for t in by)}
    prior_id=None; suffix=0; seen=set()
    with localcontext() as ctx:
        ctx.prec=50
        for t in range(start,end,E.MINUTE):
            row=by.get(t); category=None
            if t in dup: category="invalid_minutes"
            elif row is None: category="missing_minutes"
            elif row["status"]=="conflict": category="conflict_minutes"
            else:
                try:
                    _,_,_,first,last=P._validate(row,as_of)
                    if (prior_id is not None and first!=prior_id+1) or row["digest"] in seen:
                        category="invalid_minutes"
                    else:
                        recent["receipt_checked_minutes"]+=1;suffix+=1;prior_id=last;seen.add(row["digest"])
                except (ValueError,TypeError,KeyError,InvalidOperation,OverflowError) as exc:
                    category="not_observed_as_of_minutes" if str(exc)=="not_observed_as_of" else "invalid_minutes"
            if category:
                recent[category]+=1;suffix=0;prior_id=None
    recent["contiguous_verified_suffix_minutes"]=suffix
    out["recent"]=recent
    out["state"]=("empty" if not retained["rows"] else "complete_recent_window" if recent["receipt_checked_minutes"]==RECENT_MINUTES
                  and not recent["misaligned_rows"] else "partial_recent_window" if recent["receipt_checked_minutes"] else "no_verified_recent_minutes")
    return out


def _meta(c,table):
    return c.execute(f"SELECT CASE WHEN length(case_id)<=64 THEN case_id END AS case_id,typeof(payload) AS kind,length(CAST(payload AS BLOB)) AS bytes,CASE WHEN length(digest)=64 THEN digest END AS digest FROM {table} ORDER BY case_id LIMIT ?",
                     (F.MAX_CASES+1,)).fetchall()


def _bounded(row,limit):
    return (isinstance(row["case_id"],str) and P.SHA256.fullmatch(row["case_id"]) and row["kind"]=="text"
            and type(row["bytes"]) is int and 0<row["bytes"]<=limit and isinstance(row["digest"],str)
            and P.SHA256.fullmatch(row["digest"]))


def _decl_ok(d,as_of):
    if not isinstance(d,dict):return False
    a,b,start,end,declared,recorded=(d.get(k) for k in ("prior_start_ms","prior_end_exclusive_ms","start_ms","end_exclusive_ms",
                                                         "declared_at_ms","recorded_at_ms"))
    p=d.get("frozen_prior_profile");level=d.get("level")
    return (all(F._integer(x) for x in (a,b,start,end,declared,recorded)) and end-start==X.FIVE and start%X.FIVE==0
            and P._window(a,b,declared) and b<=declared<=recorded<=min(as_of,start-F.DECLARE_LEAD_MS)
            and start<=declared+X.FIVE and level in ("poc","vah","val")
            and d.get("case_id")==F._hash(F._json(F._identity(a,b,level,start))) and d.get("basis_mapping")=="unknown"
            and d.get("source")==E.SOURCE and d.get("receipt_version")==E.VERSION and d.get("profile_version")==P.VERSION
            and isinstance(p,dict) and p.get("status")=="complete" and p.get("version")==P.VERSION and p.get("source")==E.SOURCE
            and p.get("receipt_version")==E.VERSION and p.get("start_ms")==a and p.get("end_exclusive_ms")==b
            and p.get("as_of_ms")==declared and isinstance(d.get("profile_digest"),str)
            and P.SHA256.fullmatch(d["profile_digest"]) and p.get("evidence_digest")==d["profile_digest"])


def _obs_ok(o,d,as_of):
    if not isinstance(o,dict) or o.get("declaration_digest")!=F._hash(F._json(d)) or o.get("basis_mapping")!="unknown":
        return False
    decision,recorded=o.get("decision_at_ms"),o.get("recorded_at_ms")
    start,end=d["start_ms"],d["end_exclusive_ms"]
    if not all(F._integer(x) for x in (decision,recorded)) or not end<=decision<=recorded<=as_of:return False
    if o.get("state")=="unavailable":
        reason=o.get("reason")
        valid_reason=(reason=="decision_window_elapsed" and decision>end+F.DECISION_GRACE_MS) or (reason=="frozen_record_size_limit" and decision<=end+F.DECISION_GRACE_MS)
        return valid_reason and not any(k in o for k in ("venue_evidence","venue_receipts","oanda"))
    v=o.get("venue_evidence"); rows=o.get("venue_receipts"); spot=o.get("oanda")
    if not (o.get("state")=="frozen" and recorded<=end+F.DECISION_GRACE_MS and isinstance(v,dict)
            and v.get("status") in ("matched","not_observed") and v.get("metrics_status")=="complete"
            and v.get("version")==X.VERSION and v.get("source")==E.SOURCE and v.get("receipt_version")==E.VERSION
            and v.get("start_ms")==start and v.get("end_exclusive_ms")==end and v.get("as_of_ms")==decision
            and v.get("validated_prefix_minutes")==5 and isinstance(rows,list) and len(rows)==5
            and isinstance(spot,dict) and spot.get("captured_at_ms")==decision and spot.get("basis_mapping")=="unknown"
            and spot.get("source")=="OANDA XAU_USD scanner native cache" and isinstance(spot.get("candle"),dict)
            and isinstance(spot.get("quote"),dict)):return False
    # Recheck the actually frozen five receipts and manifest without consulting
    # any now-mutable source row or disclosing their values.
    h=hashlib.sha256(json.dumps([X.VERSION,start,end,E.SOURCE,E.VERSION],separators=(",",":")).encode())
    previous=None;digests=set()
    with localcontext() as ctx:
        ctx.prec=50
        for i,row in enumerate(rows):
            if not isinstance(row,dict) or row.get("minute")!=start+i*E.MINUTE:return False
            _,_,_,first,last=P._validate(row,decision)
            if (previous is not None and first!=previous+1) or row["digest"] in digests:return False
            previous=last;digests.add(row["digest"])
            h.update(json.dumps(row,sort_keys=True,separators=(",",":")).encode());h.update(b"\n")
    return h.hexdigest()==v.get("window_evidence_digest")


def _ledger(c,as_of):
    out={"state":"not_initialized","counts":None,"max_cases":F.MAX_CASES,
         "inspection_byte_limit":MAX_LEDGER_INSPECT_BYTES,"snapshot_scope":"Frozen record integrity only; not current source revalidation",
         "counts_scope":"Classified cases only; pending_past_deadline is part of pending. Uninspected cases are not classified."}
    dt="elder_research_declarations";ot="elder_research_observations"
    has_d,has_o=F._table(c,dt),F._table(c,ot)
    if not has_d and not has_o:return out
    if not has_d or not has_o:return {**out,"state":"incomplete_storage_schema"}
    declarations,observations=_meta(c,dt),_meta(c,ot)
    if max(len(declarations),len(observations))>F.MAX_CASES:return {**out,"state":"storage_bound_exceeded"}
    obs={r["case_id"]:r for r in observations if isinstance(r["case_id"],str) and P.SHA256.fullmatch(r["case_id"])}
    counts={"declared_rows":len(declarations),"observation_rows":len(observations),"pending":0,"pending_past_deadline":0,
            "frozen":0,"frozen_matched":0,"frozen_not_observed":0,"unavailable":0,"corrupt_cases":0,"uninspected_cases":0,
            "orphan_observations":len(observations)-len(obs)+len(set(obs)-{r["case_id"] for r in declarations})}
    inspected_bytes=0
    for row in declarations:
        key=row["case_id"]; other=obs.get(key)
        if not _bounded(row,F.MAX_DECLARATION_BYTES) or (other is not None and not _bounded(other,F.MAX_OBSERVATION_BYTES)):
            counts["corrupt_cases"]+=1;continue
        total=row["bytes"]+(other["bytes"] if other is not None else 0)
        if inspected_bytes+total>MAX_LEDGER_INSPECT_BYTES:
            counts["uninspected_cases"]+=1;continue
        inspected_bytes+=total
        try:
            d=F._read(c,dt,key)
            if not _decl_ok(d,as_of):
                counts["corrupt_cases"]+=1;continue
            if other is None:
                counts["pending"]+=1
                if as_of>d["end_exclusive_ms"]+F.DECISION_GRACE_MS:counts["pending_past_deadline"]+=1
                continue
            o=F._read(c,ot,key)
            if not _obs_ok(o,d,as_of):
                counts["corrupt_cases"]+=1;continue
            if o["state"]=="unavailable":counts["unavailable"]+=1
            else:
                counts["frozen"]+=1
                counts["frozen_matched" if o["venue_evidence"]["status"]=="matched" else "frozen_not_observed"]+=1
        except (ValueError,TypeError,KeyError,InvalidOperation,OverflowError,AttributeError):
            counts["corrupt_cases"]+=1
    out.update(state="partial_inspection" if counts["uninspected_cases"] else "records_with_integrity_issues" if counts["corrupt_cases"] or counts["orphan_observations"] else "empty" if not declarations else "inspected",
               counts=counts)
    return out


def summary(db,as_of_ms):
    """Return only counts, bounded status labels and static provenance metadata."""
    out={"version":VERSION,"venue":"Binance USD-M XAUUSDT (separate venue; not OANDA or COMEX)",
         "as_of_ms":as_of_ms,"source_entitlement":"not_verified","live_source_validation":"not_assessed",
         "cross_venue_basis":"unknown","provider_calls":False,"collector_started":False,"strategy_activation":False,
         "scope":SCOPE,"database_state":"unavailable","venue_evidence":_empty("unavailable"),"prospective":_empty("unavailable")}
    if not F._integer(as_of_ms) or as_of_ms<RECENT_MINUTES*E.MINUTE:
        return {**out,"database_state":"invalid_check_time"}
    try:
        if not Path(db).is_file():return {**out,"database_state":"not_found"}
        with closing(P._read_db(db)) as c:
            out["database_state"]="readable"
            for key,fn in (("venue_evidence",_venue),("prospective",_ledger)):
                try:out[key]=fn(c,as_of_ms)
                except (sqlite3.Error,TypeError,ValueError,OverflowError,KeyError):
                    out[key]=_empty("storage_unavailable_or_invalid")
    except (sqlite3.Error,OSError,ValueError,TypeError):
        pass
    return out

# Public status can be polled by each open chart; amortize the bounded
# SQLite inspection without ever returning this as a fresh venue connection.
from copy import deepcopy
from threading import Lock
STATUS_CACHE_MS=15_000
_STATUS_LOCK=Lock()
_STATUS_CACHE=None

def cached_summary(db,as_of_ms):
    """At most one fresh DB inspection per 15s in this process for its DB."""
    global _STATUS_CACHE
    with _STATUS_LOCK:
        if _STATUS_CACHE is not None:
            path,stamp,snapshot=_STATUS_CACHE
            if db==path and 0<=as_of_ms-stamp<STATUS_CACHE_MS:
                return deepcopy(snapshot)
        snapshot=summary(db,as_of_ms)
        _STATUS_CACHE=(db,as_of_ms,snapshot)
        return deepcopy(snapshot)
