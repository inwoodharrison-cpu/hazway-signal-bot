"""Read-only quote and recorded mark provenance for the Auto paper ledger."""
import math
from . import book as B

def numeric(v):
    return type(v) in (float,int) and math.isfinite(v)

def projection(t, market, now, private):
    # The execution watermark can move on a completed candle or manual
    # action without any new executable quote or change to recorded R.
    # Legacy rows never stored value timestamps, so their age is unknown.
    mark = t.get("valuation_at")
    r = t.get("live_r")
    valid_mark = numeric(mark) and t["opened"] <= mark <= now
    age = round(now-mark,1) if valid_mark else None
    state = ("unavailable" if not numeric(r) else
             "unknown_time" if age is None else
             "stale" if age > 300 else "recorded")
    q = getattr(market,"quote",None) or {}
    same = market is not None and getattr(market,"source",None)==t.get("source")
    at = q.get("ts")
    valid_quote = same and numeric(at) and at <= now and B.paper_quote(t,q,now)
    return {"now": q["bid" if t["side"]=="BUY" else "ask"] if private and valid_quote else None,
            "quote_at": at if private and valid_quote else None,
            "quote_source": t.get("source") if private and valid_quote else None,
            "quote_basis": ("bid" if t["side"]=="BUY" else "ask") if private and valid_quote else None,
            "quote_status": ("available" if valid_quote else "unavailable") if private else "private",
            "mark_at": mark if valid_mark else None,
            "mark_age_s": age,
            "mark_status": state,
            "mark_source": "recorded_auto_paper" if numeric(r) else None}
