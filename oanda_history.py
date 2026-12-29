"""12 months of OANDA XAU/USD 5-minute candles (read-only, same token as the gold feed), for the 1-year test.
Pages of 5,000 bars from a start time. Completed, sane bars only. Returns bot-shape candles or [] if OANDA is not usable."""
import datetime as dt, math


def gold_5m(days=365, getter=None, cfg=None):
    import intermarket as IM
    cfg = cfg or IM.oanda_cfg()
    if not cfg and getter is None:
        return []
    get = getter or (lambda path, params: IM._oanda_get(path, params, cfg))
    start = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    out = {}; t = start; end = dt.datetime.now(dt.timezone.utc)
    for _ in range(60):
        p = get("/instruments/XAU_USD/candles", {"price": "M", "granularity": "M5", "count": 5000,
                                                 "from": t.strftime("%Y-%m-%dT%H:%M:%S.000000000Z")})
        got = (p or {}).get("candles", [])
        if not got: break
        last = None
        for x in got:
            try:
                if x.get("complete") is not True: continue
                raw=dt.datetime.fromisoformat(x["time"].replace("Z", "+00:00")).timestamp()
                if not math.isfinite(raw) or raw%300 or raw<start.timestamp() or raw+300>end.timestamp(): continue
                ts=int(raw)
                last=ts if last is None else max(last,ts)
                o,h,l,c=(float(x["mid"][k]) for k in ("o","h","l","c"))
                if not all(math.isfinite(v) and v>0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h: continue
                row=dict(time=ts,open=o,high=h,low=l,close=c,volume=float(x.get("volume") or 0))
                prior=out.get(ts)
                if prior is not None and any(prior[k]!=row[k] for k in ("open","high","low","close")):
                    # Do not choose whichever page happened to arrive last.
                    raise RuntimeError("conflicting completed OANDA 5-minute candles")
                out[ts]=row
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        if last is None or last<t.timestamp() or dt.datetime.fromtimestamp(last, dt.timezone.utc) >= end - dt.timedelta(minutes=10): break
        t = dt.datetime.fromtimestamp(last + 300, dt.timezone.utc)
    return [out[k] for k in sorted(out)]

ANNUAL_INTEGRITY = "annual-raw-price-v2"

def closed_fives(rows, start, end):
    """Canonical fixed-window 5m history. Reject conflicting completed observations."""
    out, conflicts = {}, set()
    for x in rows or []:
        try:
            if not isinstance(x,dict) or x.get("complete") is False or isinstance(x["time"],bool): continue
            raw=float(x["time"])
            if not math.isfinite(raw) or raw%300 or not start<=raw<=end-300: continue
            t=int(raw)
            o,h,l,c=(float(x[k]) for k in ("open","high","low","close"))
            if not all(math.isfinite(v) and v>0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h: continue
            row=dict(time=t,open=o,high=h,low=l,close=c)
            if t in out and out[t]!=row: conflicts.add(t)
            out[t]=row
        except (TypeError,ValueError,KeyError,OverflowError): continue
    if conflicts:
        raise ValueError("conflicting completed 5-minute history")
    return [out[t] for t in sorted(out)]

def annual_windows(rows, as_of):
    """Coverage screen on real prices, anchored to a fixed UTC date, never the last returned price.

    Rates are conservative coarse weekday coverage estimates, not an assertion of
    a complete broker session calendar or full tick history.
    """
    import pandas as pd
    end=pd.Timestamp(as_of).tz_convert("UTC").normalize()
    start=end-pd.DateOffset(months=12)
    warm=start-pd.DateOffset(months=1)
    data=closed_fives(rows,int(warm.timestamp()),int(end.timestamp()))
    if not data: raise ValueError("no closed annual history")
    d=pd.DataFrame(data); d.index=pd.to_datetime(d.time,unit="s",utc=True)
    def coverage(a,b,floor):
        cut=d[(d.index>=a)&(d.index<b)]
        days=len(pd.date_range(a,b-pd.Timedelta(days=1),freq="B"))
        expected=days*276 # ~23 hours per weekday; holidays and maintenance reduce availability
        observed=int((cut.index.dayofweek<5).sum())
        ratio=observed/expected if expected else 0
        # The threshold alone must not hide a missing beginning/end or month.
        if cut.empty or ratio<floor or cut.index.min()-a>pd.Timedelta(days=4) or b-cut.index.max()>pd.Timedelta(days=4):
            raise ValueError(f"insufficient history {a:%Y-%m-%d} to {b:%Y-%m-%d}: {observed}/{expected} weekday bars")
        return {"weekday_bars":observed,"estimated_weekday_bars":expected,"coverage_ratio":round(ratio,4)}
    coverage(warm,start,.70)
    windows=[]
    for q in range(4):
        a=end-pd.DateOffset(months=12-3*q); b=end-pd.DateOffset(months=9-3*q)
        summary=coverage(a,b,.85)
        months={}
        for k in range(3):
            m=end-pd.DateOffset(months=12-3*q-k); n=end-pd.DateOffset(months=11-3*q-k)
            months[m.strftime("%Y-%m-%d")]=coverage(m,n,.75)
        part=d[(d.index>=a-pd.DateOffset(months=1))&(d.index<b)]
        cc=part[["time","open","high","low","close"]].to_dict("records")
        # Keep integer seconds even though pandas may infer numeric column types.
        for x in cc: x["time"]=int(x["time"])
        windows.append((f"Q{q+1} {a:%b %Y}",int(a.timestamp()),int(b.timestamp()),cc,{**summary,"months":months}))
    return start.isoformat(),end.isoformat(),windows
