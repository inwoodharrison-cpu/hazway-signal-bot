"""Owner-only, read-only export of one explicitly selected stored paper plan."""
import json
import re
import sqlite3
from scanner.paper_plan_contract import VERSION,signal_plan,auto_plan

MAX_RAW=64*1024
_MAX_ID=2**53-1
_ID=re.compile(r"[1-9][0-9]{0,15}")


def record_id(value):
    if not isinstance(value,str) or not _ID.fullmatch(value):
        return None
    n=int(value)
    return n if n<=_MAX_ID else None


def _row(con, sql, args):
    q=con.execute(sql,args); r=q.fetchone()
    return dict(zip((x[0] for x in q.description),r)) if r is not None else None


def _decode(value):
    try:
        x=json.loads(value)
        return x if isinstance(x,dict) else None
    except (ValueError,TypeError):return None


def _paper_signal_receipt(con,row,identity):
    """Exact stored direct publication receipt, never infer paper from age."""
    from strategy_direct import case_key,VERSION as DIRECT_VERSION
    try:
        raw=_decode(row["raw"])
        if not raw or not isinstance(raw.get("strategy_direct"),dict) or raw["strategy_direct"].get("verified") is not True or raw["strategy_direct"].get("version")!=DIRECT_VERSION:
            return False
        if raw.get("symbol")!="XAUUSD" or any(raw.get(k)!=row[k] for k in ("side","entry","sl","tp1","tp2")):
            return False
        from strong_policy import confirmed_at
        key=case_key(raw)
        receipt=_row(con,"""SELECT signal_id,confirmed_at, CASE WHEN length(CAST(evidence AS BLOB))<=? THEN evidence END AS evidence
                           FROM strategy_direct_cases WHERE case_id=?""",(MAX_RAW,key))
        if not receipt or type(receipt["signal_id"]) is not int or receipt["signal_id"]!=identity or receipt["confirmed_at"]!=confirmed_at(raw):return False
        d=_decode(receipt["evidence"])
        if not d or d.get("version")!=DIRECT_VERSION or d.get("state")!="published":return False
        proof,sig=d.get("mandatory"),d.get("signal")
        return (isinstance(proof,dict) and proof.get("version")==DIRECT_VERSION and proof.get("verified") is True
                and isinstance(sig,dict) and case_key(sig)==key
                and all(sig.get(k)==row[k] for k in ("side","entry","sl","tp1","tp2")))
    except (KeyError,TypeError,ValueError,OverflowError,sqlite3.Error):
        return False


def preview(con,book,identity,*,now,be80_enabled,paper_mode):
    """Return status plus described plan only. Unknown/unsupported never exports geometry."""
    failure=lambda state,reason,status=409:(status,{"version":VERSION,"state":state,"reason":reason,"activation":False,"wire_version":"not_implemented","plan":None})
    if not paper_mode:return failure("unknown","paper_mode_unavailable")
    if book not in ("signal","auto") or type(identity) is not int or not 0<identity<=_MAX_ID:
        return failure("unknown","invalid_record_selection",400)
    try:
        if book=="signal":
            row=_row(con,"""SELECT symbol,status,side,entry,sl,tp1,tp2,received,tracking_version,be80_bar,
                CASE WHEN length(CAST(raw AS BLOB))<=? THEN raw END AS raw
                FROM signals WHERE id=? AND symbol='XAUUSD'""",(MAX_RAW,identity))
            if row is None:return failure("unknown","record_not_found",404)
            if not _paper_signal_receipt(con,row,identity):
                return failure("unknown","paper_direct_receipt_not_verified")
            plan=signal_plan(row,now=now,be80_enabled=be80_enabled)
        else:
            row=_row(con,"""SELECT sym,origin,source,status,side,entry,stop,target,opened,close_by,trail,
                lock,partial_at,partial_profile,partial_be,partial_tiers,manual_target,best,mark_at
                FROM scanner_paper WHERE id=? AND sym='XAUUSD' AND origin='gold'""",(identity,))
            if row is None:return failure("unknown","record_not_found",404)
            plan=auto_plan(row,now=now)
        if plan.get("state")!="described":
            return failure("unsupported" if plan.get("state")=="unsupported" else "unknown",plan.get("reason") or "source_plan_not_described")
        # This is the same contract root accepted by the standalone Python
        # arithmetic adapter. No broker specs, balances, credentials or raw
        # evidence. Selection and timestamp are read provenance, not a lock.
        return 200,{**plan,"export":{"book":book,"record_id":identity,"observed_at":now,
            "scope":"Stored source-plan snapshot only; no order, sizing, broker approval or future freshness guarantee."}}
    except (sqlite3.Error,TypeError,ValueError,OverflowError):
        return failure("unknown","record_or_schema_unavailable")
