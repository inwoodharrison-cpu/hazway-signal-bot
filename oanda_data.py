"""Every price the project reads comes from here or from the OANDA streams: one source, no stand-ins.

Read-only candle requests with the same token as the gold feed. OANDA prices are licensed for the account
holder, so anything built from them is only ever shown to the signed-in owner.
"""
import datetime as dt
import math
import os

import broker_feed as BF

INSTRUMENTS = {"XAUUSD": "XAU_USD", "XAGUSD": "XAG_USD", "NAS100": "NAS100_USD", "SPX500": "SPX500_USD",
               "US30": "US30_USD", "US2000": "US2000_USD", "GER40": "DE30_EUR", "UK100": "UK100_GBP",
               "USOIL": "WTICO_USD", "EURUSD": "EUR_USD", "GBPUSD": "GBP_USD", "USDJPY": "USD_JPY",
               "BTCUSD": "BTC_USD", "ETHUSD": "ETH_USD"}
GRANULARITY = {1: "M1", 5: "M5", 15: "M15", 60: "H1", 240: "H4", 1440: "D"}
PAGE = 5000


class Unavailable(RuntimeError):
    pass


def config():
    """(host, token) from the gold feed's own settings."""
    practice = BF.clean_token(os.getenv("OANDA_PRACTICE_TOKEN") or "")
    token = practice or BF.clean_token(os.getenv("OANDA_API_TOKEN") or "")
    if not token:
        raise Unavailable("OANDA is not set up")
    env = BF.BROKER.environment or ("practice" if practice else os.getenv("OANDA_ENV", "practice"))
    return BF.HOSTS.get(env, BF.HOSTS["practice"])[0], token


def _get(path, params):
    import httpx
    host, token = config()
    r = httpx.get(host + path, params=params, timeout=20,
                  headers={"Authorization": "Bearer " + token, "Accept-Datetime-Format": "UNIX"})
    r.raise_for_status()
    return r.json()


def _unix(t):
    return int(t.timestamp()) if isinstance(t, dt.datetime) else int(t)


def raw(instrument, granularity, start, end, price="M", get=None):
    """OANDA candle objects with start <= time < end, oldest first, fetched page by page."""
    get = get or _get
    start, end = _unix(start), _unix(end)
    at, out = start, []
    while at < end:
        params = {"price": price, "granularity": granularity, "from": at, "count": PAGE}
        if granularity == "D":
            params.update(alignmentTimezone="UTC", dailyAlignment=0)
        got = get(f"/instruments/{instrument}/candles", params).get("candles") or []
        fresh = [x for x in got if int(float(x["time"])) >= at]
        out += [x for x in fresh if int(float(x["time"])) < end]
        if len(got) < PAGE or not fresh:
            break
        at = int(float(fresh[-1]["time"])) + 1
    return out


def candles(instrument, minutes, start, end, price="M", get=None):
    """[{time, open, high, low, close, volume, complete}] for one instrument and candle size. price: M mid, B bid, A ask."""
    side = {"M": "mid", "B": "bid", "A": "ask"}[price]
    out = []
    for x in raw(instrument, GRANULARITY[minutes], start, end, price, get):
        try:
            o, h, l, c = (float(x[side][k]) for k in "ohlc")
            if not all(math.isfinite(v) and v > 0 for v in (o, h, l, c)) or not l <= min(o, c) <= max(o, c) <= h:
                continue
            out.append({"time": int(float(x["time"])), "open": o, "high": h, "low": l, "close": c,
                        "volume": float(x.get("volume") or 0), "complete": x.get("complete") is True})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def frame(instrument, minutes, days=None, start=None, end=None):
    """The same candles as a pandas table (Open High Low Close Volume, UTC index) for the research code."""
    import pandas as pd
    end = end or dt.datetime.now(dt.timezone.utc)
    start = start or end - dt.timedelta(days=days)
    rows = candles(instrument, minutes, start, end)
    if not rows:
        raise Unavailable("OANDA returned no candles")
    return pd.DataFrame({k.title(): [r[k] for r in rows] for k in ("open", "high", "low", "close", "volume")},
                        index=pd.to_datetime([r["time"] for r in rows], unit="s", utc=True))
