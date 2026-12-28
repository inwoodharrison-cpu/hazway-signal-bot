"""Read-only GBP display conversion. Never changes broker/account records,
strategy sizing or execution. A current OANDA mid is indicative, not a booked
historical conversion; no rate means no GBP estimate."""
import math
from .sources import quote_live, QUOTE_STALE

def _code(value):
    # MT5 may use GBp (pence), not the same thing as GBP.
    v = str(value or "")
    if v == "GBp": return "GBp"
    return v.upper()

def _quote(sc, sym, now):
    m = getattr(getattr(sc, "src", None), "markets", {}).get(sym)
    q = getattr(m, "quote", None)
    if getattr(m, "source", None) != "oanda" or not quote_live(q, now, 300): return None
    try:
        bid, ask, ts = float(q["bid"]), float(q["ask"]), float(q["ts"])
        if not all(math.isfinite(x) for x in (bid,ask,ts)) or not 0 < bid <= ask or ts > now + 2: return None
        expiry = ts + 300
        if q.get("streaming"): expiry = min(expiry, float(q["received_at"]) + QUOTE_STALE)
        if expiry < now: return None
        return (bid + ask) / 2, ts, expiry
    except (KeyError,ValueError,TypeError): return None

def _pair(sc, a, b, now):
    if a == b: return 1.0, now, now + 300
    direct = _quote(sc, a+b, now)
    if direct: return direct
    invert = _quote(sc, b+a, now)
    if invert: return 1 / invert[0], invert[1], invert[2]
    return None

def rate(sc, currency, now):
    code = _code(currency)
    if code in ("GBP", "GBp"):
        return {"currency": code, "rate": 1 if code == "GBP" else .01, "estimated": False, "as_of": now, "expires_at": now + 300}
    if code not in ("USD","EUR","JPY","AUD","CAD","CHF","NZD","HKD","SGD","USC"):
        return {"currency": code, "rate": None, "estimated": False, "as_of": None, "expires_at": None}
    scale, base = (.01, "USD") if code == "USC" else (1, code)
    direct = _pair(sc, base, "GBP", now)
    if not direct and base != "USD":
        a,b = _pair(sc, base, "USD", now),_pair(sc, "USD", "GBP", now)
        if a and b: direct = (a[0]*b[0], min(a[1],b[1]),min(a[2],b[2]))
    return {"currency": code, "rate": direct[0]*scale if direct else None, "estimated": bool(direct),
            "as_of": direct[1] if direct else None, "expires_at": direct[2] if direct else None}

def amount(value, fx):
    if isinstance(value,bool) or not isinstance(value,(float,int)) or not math.isfinite(value): return None
    r = fx.get("rate") if fx else None
    if r is None: return None
    out = value*r
    return round(out, 2) if math.isfinite(out) else None

def from_view(view, currency, now=None):
    import time
    now = time.time() if now is None else now
    code = _code(currency)
    if code in ("GBP", "GBp"): return rate(None, code, now)
    fx = view.get("gbp_fx") or {}
    if (_code(fx.get("currency")) == code and isinstance(fx.get("expires_at"), (int, float))
            and now <= fx["expires_at"] and isinstance(fx.get("as_of"), (int,float)) and fx["as_of"] <= now+3):
        return fx
    return {"currency": code, "rate": None, "estimated": False}

def account_view(view, now=None):
    """For Q&A/display only, do not use this for broker actions or risk."""
    m = view.get("mt5")
    if not m: return None
    fx = from_view(view, m.get("currency"), now)
    display = lambda v: amount(v, fx)
    equity, day_start = m.get("equity"), m.get("day_start")
    pnl = equity-day_start if isinstance(equity,(int,float)) and isinstance(day_start,(int,float)) else None
    return {**m, "currency": "GBP", "gbp_estimated": bool(m.get("gbp_estimated") or fx.get("estimated")),
            "gbp_available": fx.get("rate") is not None,
            **{k:display(m.get(k)) for k in ("balance","equity","day_start")}, "today_pnl":display(m.get("today_pnl") if m.get("today_pnl") is not None else pnl),
            "positions":[{**p,"profit":display(p.get("profit"))} for p in m.get("positions",[])],
            "closed":[{**p,"net":display(p.get("net"))} for p in m.get("closed",[])],
            "bots":{k:{**b,**{key:display(b.get(key)) for key in ("pnl_today","pnl_week","pnl_30d")}} for k,b in (m.get("bots") or {}).items()}}
