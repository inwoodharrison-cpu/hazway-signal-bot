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
                ts = int(dt.datetime.fromisoformat(x["time"].replace("Z", "+00:00")).timestamp())
                o, h, l, c = (float(x["mid"][k]) for k in ("o", "h", "l", "c"))
                last = ts
                if ts % 300 or not all(math.isfinite(v) and v > 0 for v in (o, h, l, c)) or not l <= min(o, c) <= max(o, c) <= h: continue
                out[ts] = dict(time=ts, open=o, high=h, low=l, close=c, volume=float(x.get("volume") or 0))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        if last is None or dt.datetime.fromtimestamp(last, dt.timezone.utc) >= end - dt.timedelta(minutes=10): break
        t = dt.datetime.fromtimestamp(last + 300, dt.timezone.utc)
    return [out[k] for k in sorted(out)]
