import pandas as pd
"""
Free market-intelligence agents:

  MACRO  watches the US Dollar Index (DXY) and the US 10-year yield. Gold usually moves the other way:
         dollar and yields falling = tailwind for gold, rising = headwind.
  ATLAS  maps the levels traders watch: previous day / week high and low, daily and weekly open,
         round numbers every $25, plus the 4-hour and daily trend.
  TIDE   reads the weekly CFTC Commitments of Traders report: how big funds (managed money) are
         positioned in gold futures, versus the last 3 years. Extremes = crowded trade.
"""
import datetime as dt, math
import httpx, numpy as np, pandas as pd


def _yf(ticker, period, interval):
    """Candles for one market. Prices come from OANDA; only the US 10-year yield, which OANDA does not quote,
    still comes from Yahoo. (The name is historic.)"""
    pairs = {"GC=F": "XAU_USD", "SI=F": "XAG_USD", "USDJPY=X": "USD_JPY", "USDCHF=X": "USD_CHF"}
    minutes = {"15m": 15, "1h": 60, "1d": 1440}[interval]
    days = {"5d": 7, "1mo": 31, "3mo": 93, "2y": 731}[period]
    if ticker in pairs:
        import oanda_data as OD
        return OD.frame(pairs[ticker], minutes, days=days)
    if ticker == "DX-Y.NYB":
        return _dollar_index(minutes, days)
    import yfinance as yf
    d = yf.download(ticker, period=period, interval=interval, progress=False, auto_adjust=False)
    d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
    d = d[["Open", "High", "Low", "Close"]].dropna()
    d.index = pd.to_datetime(d.index, utc=True)
    return d


# ── MACRO ────────────────────────────────────────────────────
# markets that usually move opposite to gold
INVERSE = [("dxy", "DX-Y.NYB", "Dollar index"), ("us10y", "^TNX", "US 10-yr yield"),
           ("usdjpy", "USDJPY=X", "USD/JPY"), ("usdchf", "USDCHF=X", "USD/CHF")]


def _dollar_index(minutes, days):
    """The ICE dollar basket from OANDA's six pairs. High and low are not invented: they are the open/close span."""
    import oanda_data as OD
    from intermarket import DXY_PAIRS, dxy_value
    legs = {p: OD.frame(p, minutes, days=days) for p in DXY_PAIRS}
    index = None
    for d in legs.values():
        index = d.index if index is None else index.intersection(d.index)
    rows = []
    for t in index:
        o = dxy_value({p: legs[p].Open[t] for p in DXY_PAIRS}); c = dxy_value({p: legs[p].Close[t] for p in DXY_PAIRS})
        rows.append((o, max(o, c), min(o, c), c, 0.0))
    return pd.DataFrame(rows, columns=["Open", "High", "Low", "Close", "Volume"], index=index)

def _key_levels(daily, price):
    """Levels traders watch on that market: previous day/week high-low, 20-day high-low, round numbers."""
    lv = []
    if len(daily) > 2:
        lv += [("prev-day high", daily.High.iloc[-2], "R"), ("prev-day low", daily.Low.iloc[-2], "S")]
        wk = daily.resample("W-FRI").agg({"High": "max", "Low": "min"}).dropna()
        if len(wk) > 2:
            lv += [("prev-week high", wk.High.iloc[-2], "R"), ("prev-week low", wk.Low.iloc[-2], "S")]
        if len(daily) > 21:
            lv += [("20-day high", daily.High.iloc[-21:-1].max(), "R"), ("20-day low", daily.Low.iloc[-21:-1].min(), "S")]
    return lv

def macro_scan():
    out = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "markets": []}
    # Existing intermarket correlation is a futures proxy, not the authoritative spot feed.
    try: gold_h = _yf("GC=F", "1mo", "1h").Close.pct_change()
    except Exception: gold_h = pd.Series(dtype=float)
    out["correlation_reference"]="OANDA spot gold; advisory context only"
    score, notes = 0, []
    for key, tick, name in INVERSE:
        try:
            d = _yf(tick, "5d", "15m").Close; daily = _yf(tick, "3mo", "1d")
        except Exception:
            continue
        d=d[d.index+pd.Timedelta(minutes=15)<=pd.Timestamp.now(tz="UTC")]
        if len(d) < 17 or len(daily) < 10:
            continue
        closed_at=(d.index[-1]+pd.Timedelta(minutes=15)).timestamp()
        if (d.index[-1]-d.index[-17]).total_seconds()!=4*3600: continue
        if not 0<=dt.datetime.now(dt.timezone.utc).timestamp()-closed_at<=45*60: continue
        last = float(d.iloc[-1]); h4 = float(d.iloc[-17])
        ch4 = (last - h4) / h4 * 100
        # how inverse is it right now? hourly returns, last month
        try:
            mh = _yf(tick, "1mo", "1h").Close.pct_change()
            corr = float(pd.concat([gold_h, mh], axis=1).dropna().corr().iloc[0, 1])
        except Exception:
            corr = float("nan")
        # key level check: within a quarter of its daily range of a level = "at the level"
        atr = float((daily.High - daily.Low).tail(14).mean()); zone = 0.25 * atr
        at = [(n, float(p), side) for n, p, side in _key_levels(daily, last) if abs(last - p) <= zone]
        state = "mid-range"; lvl_txt = ""
        if at:
            n, p, side = min(at, key=lambda x: abs(x[1] - last))
            state = "AT RESISTANCE" if side == "R" else "AT SUPPORT"; lvl_txt = f"{n} {p:.3f}"
        thr = 0.08 if key in ("dxy", "usdjpy", "usdchf") else 0.4
        mom = -1 if ch4 < -thr else 1 if ch4 > thr else 0
        inverse = not math.isnan(corr) and corr < -0.3
        # for gold: an inverse market falling, or stuck at resistance, helps; rising or holding support hurts
        push = (-mom) + (1 if state == "AT RESISTANCE" else -1 if state == "AT SUPPORT" else 0)
        if inverse:
            score += max(-1, min(1, push))
            if push: notes.append(f"{name} {state.lower() if state != 'mid-range' else ('falling' if mom < 0 else 'rising')}")
        out["markets"].append({"key": key, "name": name, "source":"Yahoo Finance "+tick+"; closed 15m external context", "closed_at":closed_at, "last": round(last, 3), "chg_4h_pct": round(ch4, 2),
                               "corr_gold": None if math.isnan(corr) else round(corr, 2), "inverse_now": inverse,
                               "level_state": state, "level": lvl_txt,
                               "for_gold": "BULLISH" if push > 0 else "BEARISH" if push < 0 else "NEUTRAL"})
    # Silver is an explicit futures proxy for cross-market context only. It
    # does not modify the existing macro vote or authorize any gold entry.
    try:
        d=_yf("SI=F","5d","15m").Close
        d=d[d.index+pd.Timedelta(minutes=15)<=pd.Timestamp.now(tz="UTC")]
        if len(d)>=17 and (d.index[-1]-d.index[-17]).total_seconds()==4*3600:
            t=(d.index[-1]+pd.Timedelta(minutes=15)).timestamp()
            if 0<=dt.datetime.now(dt.timezone.utc).timestamp()-t<=45*60:
                change=(float(d.iloc[-1])/float(d.iloc[-17])-1)*100
                out["markets"].append({"key":"silver","name":"Silver","source":"OANDA XAG_USD; closed 15m context", "closed_at":t,
                    "last":round(float(d.iloc[-1]),3),"chg_4h_pct":round(change,3),"corr_gold":None,"inverse_now":False,"level_state":"context only","level":"","for_gold":"BULLISH" if change>.15 else "BEARISH" if change<-.15 else "NEUTRAL"})
    except Exception: pass
    out["score"] = score
    out["bias"] = "BULLISH" if score >= 1 else "BEARISH" if score <= -1 else "NEUTRAL"
    out["why"] = (" · ".join(notes) + (" → tailwind for gold" if score > 0 else " → headwind for gold" if score < 0 else " → mixed"))\
        if notes else "no verified directional inverse-market push; data may be unavailable"
    return out


# ── ATLAS ────────────────────────────────────────────────────
def atlas_scan(c5, daily_candles=None):
    """c5: recent 5-min candles. daily_candles: spot daily bars (Twelve Data) if available, else Yahoo futures."""
    d = pd.DataFrame(c5); d.index = pd.to_datetime(d.time, unit="s", utc=True)
    price = float(d.close.iloc[-1])
    if daily_candles:
        daily = pd.DataFrame(daily_candles); daily.index = pd.to_datetime(daily.time, unit="s", utc=True)
        daily = daily.rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close"})
    else:
        daily = _yf("GC=F", "2y", "1d")
    lv = []
    if len(daily) > 2:
        pdh, pdl = daily.High.iloc[-2], daily.Low.iloc[-2]
        lv += [("Prev-day high", pdh), ("Prev-day low", pdl), ("Daily open", daily.Open.iloc[-1])]
        wk = daily.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
        if len(wk) > 2:
            lv += [("Prev-week high", wk.High.iloc[-2]), ("Prev-week low", wk.Low.iloc[-2]), ("Weekly open", wk.Open.iloc[-1])]
    base = math.floor(price / 25) * 25
    lv += [(f"Round {int(x):,}", x) for x in (base - 25, base, base + 25, base + 50)]
    levels = sorted(({"name": n, "price": round(float(p), 2), "dist": round(float(p) - price, 2)} for n, p in lv),
                    key=lambda x: x["price"])
    # trend: 4h from 5-min bars, daily from daily bars
    h4 = d.close.resample("4h").last().dropna()
    t4 = "UP" if len(h4) > 20 and h4.iloc[-1] > h4.ewm(span=20).mean().iloc[-1] else "DOWN" if len(h4) > 20 else "?"
    dly = "UP" if len(daily) > 60 and daily.Close.iloc[-1] > daily.Close.rolling(50).mean().iloc[-1] else "DOWN" if len(daily) > 60 else "?"
    above = [x for x in levels if x["price"] > price]; below = [x for x in levels if x["price"] <= price]
    return {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "price": round(price, 2),
            "levels": levels, "trend_4h": t4, "trend_daily": dly,
            "resistance": above[0] if above else None, "support": below[-1] if below else None}


def atlas_score(sig, atlas):
    """+1 if the entry sits on a level in its favour (buy at support / sell at resistance),
    -1 if a level blocks the path to TP1 within the first 40% of the move. 0 otherwise."""
    if not atlas or not atlas.get("levels"):
        return 0, ""
    e, risk = sig["entry"], abs(sig["entry"] - sig["sl"]); buy = sig["side"] == "BUY"
    near = [l for l in atlas["levels"] if abs(l["price"] - e) <= 0.5 * risk and ((l["price"] <= e) if buy else (l["price"] >= e))]
    if near:
        return 1, f"entry on {near[0]['name']}"
    path = [l for l in atlas["levels"] if ((e < l["price"] < e + 0.8 * risk) if buy else (e - 0.8 * risk < l["price"] < e))]
    if path:
        return -1, f"{path[0]['name']} in the way"
    return 0, ""


# ── TIDE (CFTC Commitments of Traders) ───────────────────────
COT_URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"

def tide_scan():
    q = {"$where": "cftc_contract_market_code='088691'", "$order": "report_date_as_yyyy_mm_dd DESC", "$limit": "160",
         "$select": "report_date_as_yyyy_mm_dd,m_money_positions_long_all,m_money_positions_short_all,open_interest_all"}
    rows = httpx.get(COT_URL, params=q, timeout=30).json()
    net = [(r["report_date_as_yyyy_mm_dd"][:10],
            (int(r["m_money_positions_long_all"]) - int(r["m_money_positions_short_all"])) / int(r["open_interest_all"]) * 100)
           for r in rows if r.get("open_interest_all")]
    if len(net) < 20:
        raise RuntimeError("not enough COT history")
    now_date, now = net[0]; hist = np.array([v for _, v in net])
    pct = float((hist < now).mean() * 100); chg = now - net[1][1]
    crowd = "CROWDED LONG" if pct >= 90 else "CROWDED SHORT" if pct <= 10 else "BALANCED"
    return {"report_date": now_date, "net_pct_oi": round(now, 1), "percentile_3y": round(pct), "week_change": round(chg, 1),
            "crowd": crowd,
            "why": f"funds net {'long' if now > 0 else 'short'} {abs(now):.1f}% of open interest · {pct:.0f}th percentile of 3 years"
                   f" · {'+' if chg >= 0 else ''}{chg:.1f} pts on the week" +
                   (" → buyers are crowded, upside may be limited" if crowd == "CROWDED LONG" else
                    " → sellers are crowded, downside may be limited" if crowd == "CROWDED SHORT" else "")}


def tide_score(sig, tide):
    if not tide: return 0
    if tide["crowd"] == "CROWDED LONG" and sig["side"] == "BUY": return -1
    if tide["crowd"] == "CROWDED SHORT" and sig["side"] == "SELL": return -1
    return 0


# ── FLOW: gold ETF buying / selling pressure (GLD + IAU) ──
def etf_scan():
    """Official daily holdings aren't freely downloadable, so this measures how hard the two biggest gold ETFs
    are being bought or sold: 5-day Chaikin money flow and volume versus the 20-day average."""
    import yfinance as yf
    out = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "funds": []}
    tot = 0.0
    for t in ("GLD", "IAU"):
        d = yf.download(t, period="3mo", interval="1d", progress=False, auto_adjust=False)
        d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
        d = d.dropna()
        if len(d) < 25: continue
        mfm = ((d.Close - d.Low) - (d.High - d.Close)) / (d.High - d.Low).replace(0, np.nan)
        cmf = float((mfm * d.Volume).tail(5).sum() / d.Volume.tail(5).sum())
        vol = float(d.Volume.iloc[-1] / d.Volume.tail(21).iloc[:-1].mean())
        chg5 = float(d.Close.iloc[-1] / d.Close.iloc[-6] - 1) * 100
        out["funds"].append({"ticker": t, "money_flow_5d": round(cmf, 2), "volume_vs_avg": round(vol, 2), "chg_5d_pct": round(chg5, 2),
                             "read": "BUYING" if cmf > 0.1 else "SELLING" if cmf < -0.1 else "MIXED"})
        tot += cmf
    avg = tot / max(1, len(out["funds"]))
    out["bias"] = "BULLISH" if avg > 0.1 else "BEARISH" if avg < -0.1 else "NEUTRAL"
    out["why"] = " · ".join(f"{f['ticker']} {f['read'].lower()} (flow {f['money_flow_5d']:+.2f}, volume {f['volume_vs_avg']:.1f}x avg)" for f in out["funds"]) or "no ETF data"
    return out

