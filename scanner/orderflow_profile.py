"""Read-only research profiles from admitted Binance XAUUSDT minute ladders.

No collection, no candles-as-flow, no signals/orders. Public results should not
be exposed without the separate venue data's entitlement review.
"""
from contextlib import closing
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from . import orderflow_evidence as E

VERSION = "xauusdt-profile-exact-minutes-v1"
MAX_LEVELS = 100_000
MAX_SQLITE_INT = (1 << 63) - 1
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
AREA = Decimal("0.70")
PROFILE_SCOPE = (
    "Separate Binance XAUUSDT venue; observed admitted minute ladders only. "
    "Native executed base quantity (sell + buy), not quote notional or OANDA tick volume. "
    "POC highest quantity, ties lower price; 70% value area starts at POC and expands to the "
    "larger next adjacent traded price row, ties lower; includes complete rows. "
    "Raw receipt digest syntax checked; raw aggregate trades were not retained, so it cannot "
    "be recomputed from the ladder. Window digest fingerprints stored evidence, not independent attestation."
)


def _window(start, end, as_of):
    return (all(type(x) is int and 0 <= x <= MAX_SQLITE_INT for x in (start, end, as_of))
            and start % E.MINUTE == end % E.MINUTE == 0
            and 0 < end-start <= E.MAX_MINUTES*E.MINUTE and end <= as_of)


def _result(start, end, as_of):
    expected = (end-start)//E.MINUTE if _window(start,end,as_of) else None
    return {"version":VERSION,"source":E.SOURCE,"receipt_version":E.VERSION,
            "price_unit":"USDT venue quote price","volume_unit":"native XAUUSDT aggregate-trade quantity",
            "start_ms":start,"end_exclusive_ms":end,"as_of_ms":as_of,
            "expected_minutes":expected,"validated_prefix_minutes":0,"status":"unknown",
            "scope":PROFILE_SCOPE}


def _unknown(out, reason, minute=None):
    out["reason"]=reason
    if minute is not None:
        out["first_unverified_minute_ms"]=minute
    return out


def _read_db(db):
    # Do not create an absent DB or table. Both windows of a comparison use a
    # single read transaction, preventing mixed snapshots during admission.
    con=sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro",uri=True,timeout=2)
    con.row_factory=sqlite3.Row
    con.execute("BEGIN")
    return con


def _canonical(v):
    if type(v) is not str:
        raise ValueError("noncanonical decimal")
    x=E.decimal(v)
    if E.fmt(x)!=v:
        raise ValueError("noncanonical decimal")
    return x


def _validate(row, as_of):
    t=row["minute"]
    if row["status"]=="conflict":
        raise ValueError("conflict")
    if row["status"]!="admitted":
        raise ValueError("not_admitted")
    if row["source"]!=E.SOURCE or type(row["version"]) is not int or row["version"]!=E.VERSION:
        raise ValueError("source_or_version")
    if not isinstance(row["digest"],str) or not SHA256.fullmatch(row["digest"]):
        raise ValueError("digest")
    observed, first, last, requested=(E.integer(row[k]) for k in
                                       ("observed_at","source_start","source_end","reference_requested_at"))
    if observed>as_of:
        raise ValueError("not_observed_as_of")
    end=t+E.MINUTE
    if not first<t<end<=last<=observed or not end<=requested<=observed<=end+E.MINUTE:
        raise ValueError("source_bounds")
    n, a, b=(E.integer(row[k]) for k in ("aggregate_count","first_id","last_id"))
    if not 0<n<=E.MAX_TRADES or b-a+1!=n:
        raise ValueError("aggregate_ids")
    raw=row["ladder"]
    if not isinstance(raw,str) or len(raw.encode())>E.MAX_BYTES:
        raise ValueError("ladder_size")
    try:
        levels=json.loads(raw)
        if not isinstance(levels,list) or not 0<len(levels)<=min(E.MAX_ROWS,n):
            raise ValueError("ladder_rows")
        out={}; sell=buy=Decimal(0); prev=Decimal(0)
        for level in levels:
            if not isinstance(level,list) or len(level)!=3:
                raise ValueError("ladder_row")
            p,s,buy_q=map(_canonical,level)
            if p<=prev or s+buy_q<=0:
                raise ValueError("ladder_order_or_volume")
            prev=p; sell+=s; buy+=buy_q
            out[p]=s+buy_q
        total=_canonical(row["total"])
        if total<=0 or sell+buy!=total or E.fmt(buy-sell)!=row["delta"]:
            raise ValueError("ladder_totals")
    except (TypeError,KeyError,InvalidOperation,OverflowError,json.JSONDecodeError):
        raise ValueError("invalid_ladder") from None
    return out,total,n,a,b


class EvidenceError(ValueError):
    def __init__(self,reason,minute=None):
        super().__init__(reason)
        self.reason,self.minute=reason,minute


def _verified_minutes(con,start,end,as_of):
    """Shared receipt/continuity reader; caller must use a 50-digit Decimal context."""
    if not _window(start,end,as_of):
        raise EvidenceError("invalid_or_incomplete_window")
    rows=con.execute("""SELECT minute,source,version,observed_at,source_start,source_end,
            reference_requested_at,total,delta,aggregate_count,first_id,last_id,digest,status,
            CASE WHEN length(CAST(ladder AS BLOB))<=? THEN ladder END AS ladder
            FROM orderflow_minute_evidence WHERE minute>=? AND minute<? ORDER BY minute LIMIT ?""",
            (E.MAX_BYTES,start,end,E.MAX_MINUTES+1))
    bytes_=0; prior_id=None; seen_digests=set(); expected=start
    for row in rows:
        if row["minute"]!=expected:
            raise EvidenceError("missing_or_misaligned_minute",expected)
        try:
            levels,vol,n,first,last=_validate(row,as_of)
        except (ValueError,TypeError,KeyError,InvalidOperation,OverflowError) as exc:
            reason=str(exc) if isinstance(exc,ValueError) and len(str(exc))<=64 else "invalid_receipt"
            raise EvidenceError(reason,expected) from None
        if (prior_id is not None and first!=prior_id+1) or row["digest"] in seen_digests:
            raise EvidenceError("cross_minute_id_or_digest_conflict",expected)
        prior_id=last; seen_digests.add(row["digest"])
        bytes_+=len(row["ladder"].encode())
        if bytes_>E.MAX_LADDER_BYTES:
            raise EvidenceError("window_storage_bound",expected)
        yield row,levels,vol,n,first,last
        expected+=E.MINUTE
    if expected!=end:
        raise EvidenceError("missing_or_misaligned_minute",expected)


def _calculate(con,start,end,as_of):
    out=_result(start,end,as_of)
    prices={}; total=Decimal(0); n_trades=0; prior_id=None; initial_id=None
    fingerprint=hashlib.sha256(json.dumps([VERSION,start,end,E.SOURCE,E.VERSION],separators=(",",":")).encode())
    with localcontext() as ctx:
        ctx.prec=50
        try:
            for row,levels,vol,n,first,last in _verified_minutes(con,start,end,as_of):
                if initial_id is None: initial_id=first
                prior_id=last
                for p,v in levels.items():
                    prices[p]=prices.get(p,Decimal(0))+v
                    if len(prices)>MAX_LEVELS:
                        return _unknown(out,"window_price_levels_bound",row["minute"])
                total+=vol; n_trades+=n
                fingerprint.update(json.dumps(dict(row),sort_keys=True,separators=(",",":")).encode())
                fingerprint.update(b"\n")
                out["validated_prefix_minutes"]+=1
        except EvidenceError as exc:
            return _unknown(out,exc.reason,exc.minute)
        ordered=sorted(prices)
        i=max(range(len(ordered)),key=lambda k:(prices[ordered[k]],-ordered[k]))
        lo=hi=i; area=prices[ordered[i]]
        while area<total*AREA:
            left=prices[ordered[lo-1]] if lo>0 else None
            right=prices[ordered[hi+1]] if hi+1<len(ordered) else None
            if left is not None and (right is None or left>=right):
                lo-=1; area+=left
            else:
                hi+=1; area+=right
        out.update(status="complete",poc=E.fmt(ordered[i]),vah=E.fmt(ordered[hi]),val=E.fmt(ordered[lo]),
                   executed_quantity=E.fmt(total),poc_quantity=E.fmt(prices[ordered[i]]),
                   value_area_quantity=E.fmt(area),value_area_target_fraction="0.70",
                   value_area_realized_fraction=E.fmt((area/total).quantize(Decimal("0.000000000001"))),
                   traded_price_levels=len(prices),aggregate_trade_count=n_trades,
                   first_aggregate_id=initial_id,last_aggregate_id=prior_id,evidence_digest=fingerprint.hexdigest())
        return out


def profile(db,start,end,*,as_of):
    """Aligned [start,end) UTC milliseconds; an unknown has no price levels."""
    out=_result(start,end,as_of)
    if not _window(start,end,as_of):
        return _unknown(out,"invalid_or_incomplete_window")
    try:
        with closing(_read_db(db)) as con:
            return _calculate(con,start,end,as_of)
    except (sqlite3.Error,OSError,TypeError,ValueError):
        return _unknown(out,"evidence_unavailable")


def migration(db,prior_start,prior_end,current_start,current_end,*,as_of):
    """Two completed non-overlapping windows, not a trading decision.

    Up/down only when POC, VAH and VAL all strictly migrate in one direction;
    mixed/flat level movement is balanced, never a directional signal.
    """
    out={"version":VERSION,"direction":"unknown","scope":PROFILE_SCOPE,
         "migration_rule":"All POC/VAH/VAL strictly higher -> up; all strictly lower -> down; otherwise balanced."}
    if (not _window(prior_start,prior_end,as_of) or not _window(current_start,current_end,as_of)
            or prior_end>current_start):
        return _unknown(out,"invalid_or_overlapping_windows")
    try:
        with closing(_read_db(db)) as con:
            prior=_calculate(con,prior_start,prior_end,as_of)
            current=_calculate(con,current_start,current_end,as_of)
    except (sqlite3.Error,OSError,TypeError,ValueError):
        return _unknown(out,"evidence_unavailable")
    out.update(prior=prior,current=current)
    if prior["status"]!="complete" or current["status"]!="complete":
        return _unknown(out,"unverified_window")
    if prior_end==current_start and current["first_aggregate_id"]!=prior["last_aggregate_id"]+1:
        return _unknown(out,"cross_window_id_conflict")
    move=[Decimal(current[k])-Decimal(prior[k]) for k in ("poc","vah","val")]
    out["direction"]="up" if all(x>0 for x in move) else "down" if all(x<0 for x in move) else "balanced"
    return out
