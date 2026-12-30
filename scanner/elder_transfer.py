"""Five-minute genuine separate-venue evidence, NOT a strategy or signal.

Only admitted Binance XAUUSDT ladders supply executed quantities. Minute
ladders have price extrema and signed delta but lost the intraminute ordering.
The sequence below is a conservative cross-minute observation, not proof of
absorption, exhaustion, participant trapping or control transfer.
"""
from contextlib import closing
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import sqlite3

from . import orderflow_evidence as E
from . import orderflow_profile as P

VERSION = "elder-transfer-minute-evidence-v1"
FIVE = 5 * E.MINUTE
SCOPE = (
    "Internal research evidence only. Minute delta = native taker buy quantity minus taker sell quantity; "
    "executed min/max are not OHLC opens/closes and cannot establish within-minute order. "
    "An adverse-delta minute straddling a prior known venue level, followed by a distinct later "
    "minute entirely beyond that level on the opposite side with opposing aggregate delta, is a "
    "cross-minute match only. No threshold calibration, individual participant identity, absorption, "
    "exhaustion, trapped-participant or actual control-transfer proof. No OANDA/COMEX price mapping or "
    "volume proxy; no trade, decision gate, eligibility or profitability claim. "
    "Declaration time is supplied by the trusted caller, not independently timestamp-attested. "
    "Receipt digest format/uniqueness checked; raw trades discarded, window digest fingerprints stored evidence only."
)


def _result(start,end,as_of):
    return {"version":VERSION,"source":E.SOURCE,"receipt_version":E.VERSION,
            "price_unit":"USDT venue quote price","quantity_unit":"native XAUUSDT aggregate-trade quantity",
            "start_ms":start,"end_exclusive_ms":end,"as_of_ms":as_of,"status":"unavailable",
            "expected_minutes":5,"validated_prefix_minutes":0,"metrics_status":"unavailable","scope":SCOPE}


def _declaration(con,d,start):
    """Reproduce the specific prior computed profile as of the declared time."""
    if not isinstance(d,dict):
        return None,"prior_level_not_declared"
    a,b,at=(d.get(k) for k in ("prior_start_ms","prior_end_exclusive_ms","declared_at_ms"))
    digest=d.get("profile_digest"); level=d.get("level")
    if not (d.get("source")==E.SOURCE and d.get("profile_version")==P.VERSION
            and d.get("receipt_version")==E.VERSION and level in ("poc","vah","val")
            and isinstance(digest,str) and P.SHA256.fullmatch(digest)
            and P._window(a,b,at) and at<=start):
        return None,"invalid_or_late_level_declaration"
    evidence=P._calculate(con,a,b,at)
    if evidence["status"]!="complete":
        return evidence,"prior_profile_unavailable"
    if evidence.get("evidence_digest")!=digest:
        return None,"prior_profile_digest_mismatch"
    return evidence,None


def _observe(con,start,end,as_of,declaration):
    out=_result(start,end,as_of)
    minutes=[]; first_id=None; last_id=None; fingerprint=hashlib.sha256(
        json.dumps([VERSION,start,end,E.SOURCE,E.VERSION],separators=(",",":")).encode())
    with localcontext() as ctx:
        ctx.prec=50
        try:
            for row,levels,vol,n,first,last in P._verified_minutes(con,start,end,as_of):
                if first_id is None: first_id=first
                last_id=last
                delta=Decimal(row["delta"])
                # Shared validation has already recomputed volume and delta
                # from canonical price-side ladder rows.
                minutes.append({"minute_ms":row["minute"],"observed_at_ms":row["observed_at"],
                                "executed_min":E.fmt(min(levels)),"executed_max":E.fmt(max(levels)),
                                "quantity":E.fmt(vol),"delta":E.fmt(delta),
                                "taker_buy":E.fmt((vol+delta)/2),"taker_sell":E.fmt((vol-delta)/2),
                                "aggregate_count":n,"receipt_digest":row["digest"]})
                fingerprint.update(json.dumps(dict(row),sort_keys=True,separators=(",",":")).encode())
                fingerprint.update(b"\n")
                out["validated_prefix_minutes"]+=1
        except P.EvidenceError as exc:
            out["reason"]=exc.reason
            if exc.minute is not None: out["first_unverified_minute_ms"]=exc.minute
            return out
        out.update(metrics_status="complete",minutes=minutes,executed_quantity=E.fmt(sum(Decimal(m["quantity"]) for m in minutes)),
                   signed_delta=E.fmt(sum(Decimal(m["delta"]) for m in minutes)),
                   first_aggregate_id=first_id,last_aggregate_id=last_id,window_evidence_digest=fingerprint.hexdigest())
        prior,reason=_declaration(con,declaration,start)
        if reason:
            out["reason"]=reason
            if prior is not None: out["prior_profile"]=prior
            return out
        # Do not silently bridge an adjacent prior/current ID discontinuity.
        if prior["end_exclusive_ms"]==start and prior["last_aggregate_id"]+1!=first_id:
            out["reason"]="cross_window_id_conflict"; return out
        px=Decimal(prior[declaration["level"]])
        out["level_evidence"]={"level":declaration["level"],"price":E.fmt(px),
                               "declared_at_ms":declaration["declared_at_ms"],"profile_digest":prior["evidence_digest"],
                               "prior_start_ms":prior["start_ms"],"prior_end_exclusive_ms":prior["end_exclusive_ms"],
                               "source":E.SOURCE}
        probes={"up":[],"down":[]}; matches=[]
        for m in minutes:
            lo,hi,delta=map(Decimal,(m["executed_min"],m["executed_max"],m["delta"]))
            # A later wholly opposite-side minute is stronger than merely a
            # favorable high/low. We cannot observe a close in stored ladders.
            behavior="above" if lo>px else "below" if hi<px else "straddles" if lo<px<hi else "touches"
            m["level_behavior"]=behavior
            for direction,opposing in (("up",behavior=="above" and delta>0),
                                        ("down",behavior=="below" and delta<0)):
                if probes[direction] and opposing:
                    # First later match only for each outstanding probe; no
                    # unobserved intra-minute sequence or repeated match credit.
                    matches.extend({"direction":direction,"probe_minute_ms":p,"later_minute_ms":m["minute_ms"]}
                                   for p in probes[direction])
                    probes[direction].clear()
            if behavior=="straddles":
                if delta<0: probes["up"].append(m["minute_ms"])
                if delta>0: probes["down"].append(m["minute_ms"])
        out.update(status="matched" if matches else "not_observed",matches=matches,
                   matched_direction=("mixed" if len({m["direction"] for m in matches})>1 else
                                      matches[0]["direction"] if matches else None))
        return out


def observe(db,start,end,*,as_of,declaration=None):
    """Exactly one aligned UTC 5m window of completed observed venue minutes.

    Caller declaration contains source, profile_version, receipt_version,
    prior_start_ms, prior_end_exclusive_ms, declared_at_ms, level
    ('poc'/'vah'/'val') and the previously recorded profile_digest. Recompute
    that prior evidence in the same read snapshot; no caller raw price accepted.
    Valid current metrics survive a missing/unverified prior declaration, but
    a match cannot be asserted. A missing current minute exposes only a prefix
    coverage count, never a partial-window delta.
    """
    out=_result(start,end,as_of)
    if not P._window(start,end,as_of) or end-start!=FIVE or start%FIVE:
        return {**out,"reason":"invalid_or_incomplete_5m_window"}
    try:
        with closing(P._read_db(db)) as con:
            return _observe(con,start,end,as_of,declaration)
    except (sqlite3.Error,OSError,TypeError,ValueError,InvalidOperation,OverflowError):
        return {**out,"reason":"evidence_unavailable"}
