"""
FEEDS: the outside data the agents use, each one fetched from its official source.

  spot candles   OANDA (real XAU/USD spot)  → Backtester, Validator
  real yields    FRED DFII10 (10y TIPS), T10YIE (breakeven), DGS10 (nominal)         → Inverse Watch
  gold vol       FRED GVZCLS (CBOE gold volatility index)                            → Regime, Risk Guard
  GLD tonnes     SPDR Gold Trust official daily archive                              → ETF Flows
  crowd          Myfxbook community outlook (needs MYFXBOOK_EMAIL / MYFXBOOK_PASSWORD) → Crowd

Every function returns plain data plus the date it describes, so the dashboard can say how fresh it is.
"""
import os, io, csv, json, time, datetime as dt
import httpx

UA = {"User-Agent": "Mozilla/5.0 (HazwayBot; +https://hazway-signal-bot-production.up.railway.app)"}
STATUS = {}   # feed -> {"ok": bool, "at": iso, "note": str}

def _ok(name, note=""):
    STATUS[name] = {"ok": True, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "note": note}

def _bad(name, err):
    STATUS[name] = {"ok": False, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "note": str(err)[:160]}

# ── FRED ─────────────────────────────────────────────────────
def fred(series, keep=400):
    r = httpx.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}", headers=UA, timeout=20, follow_redirects=True)
    r.raise_for_status()
    rows = list(csv.reader(io.StringIO(r.text)))[1:]
    out = [(d, float(v)) for d, v in rows if v not in (".", "")]
    return out[-keep:]

def real_yields():
    """Gold's strongest macro driver is the real (inflation-adjusted) 10-year yield. Falling real yields = tailwind."""
    try:
        ry, be, nom = fred("DFII10"), fred("T10YIE"), fred("DGS10")
        last, d5, d20 = ry[-1][1], ry[-1][1] - ry[-6][1], ry[-1][1] - ry[-21][1]
        be5 = be[-1][1] - be[-6][1]
        bp5 = round(d5 * 100)                                     # basis points over 5 sessions
        bias = "BULLISH" if bp5 <= -5 else "BEARISH" if bp5 >= 5 else "NEUTRAL"
        story = ("real-rate move" if abs(d5) >= abs(be5) else "inflation-expectations move")
        out = {"date": ry[-1][0], "real_10y": last, "chg_5d_bp": bp5, "chg_20d_bp": round(d20 * 100),
               "breakeven_10y": be[-1][1], "breakeven_chg_5d_bp": round(be5 * 100), "nominal_10y": nom[-1][1],
               "story": story, "bias": bias,
               "why": f"10y real yield {last:.2f}% ({bp5:+d}bp in 5 days, {story})"}
        _ok("real_yields", out["why"]); return out
    except Exception as e:
        _bad("real_yields", e); return None

def gold_vol():
    """CBOE GVZ: expected 30-day gold volatility from options. A spike = wider swings, so stops need room or we sit out."""
    try:
        g = fred("GVZCLS", keep=300)
        vals = [v for _, v in g]; last = vals[-1]; avg20 = sum(vals[-20:]) / 20
        pct = round(sum(v <= last for v in vals[-252:]) / min(252, len(vals)) * 100)
        state = "SPIKE" if last >= avg20 * 1.25 else "HIGH" if pct >= 80 else "LOW" if pct <= 20 else "NORMAL"
        out = {"date": g[-1][0], "gvz": last, "avg_20d": round(avg20, 2), "pct_1y": pct, "state": state,
               "why": f"GVZ {last:.1f} ({pct}th percentile of the year, 20-day avg {avg20:.1f}) · {state.lower()}"}
        _ok("gold_vol", out["why"]); return out
    except Exception as e:
        _bad("gold_vol", e); return None

# ── SPDR GLD official holdings ───────────────────────────────
GLD_URL = "https://api.spdrgoldshares.com/api/v1/historical-archive?product=gld&exchange=NYSE&lang=en"

def gld_holdings():
    """Tonnes of gold held by GLD, from the trust's own daily archive. Rising = investors buying gold, falling = selling."""
    try:
        import openpyxl
        r = httpx.get(GLD_URL, headers=UA, timeout=40, follow_redirects=True); r.raise_for_status()
        wb = openpyxl.load_workbook(io.BytesIO(r.content), read_only=True, data_only=True)
        ws = next(wb[n] for n in wb.sheetnames if "Archive" in n)
        rows = [x for x in ws.iter_rows(values_only=True) if x and x[0] and x[0] != "Date"]
        hdr = next(x for x in ws.iter_rows(values_only=True) if x and x[0] == "Date")
        ti = list(hdr).index("Tonnes of Gold")
        pts = []
        for x in rows[-60:]:
            try: pts.append((str(x[0]), float(x[ti])))
            except (TypeError, ValueError): pass
        last = pts[-1][1]; c1, c5, c20 = last - pts[-2][1], last - pts[-6][1], last - pts[-21][1]
        bias = "BULLISH" if c5 >= 3 else "BEARISH" if c5 <= -3 else "NEUTRAL"
        out = {"date": pts[-1][0], "tonnes": last, "chg_1d_t": round(c1, 2), "chg_5d_t": round(c5, 2), "chg_20d_t": round(c20, 2),
               "bias": bias, "why": f"GLD holds {last:,.1f}t · {c5:+.1f}t this week, {c20:+.1f}t this month"}
        _ok("gld_holdings", out["why"]); return out
    except Exception as e:
        _bad("gld_holdings", e); return None

# ── Myfxbook crowd ───────────────────────────────────────────
_MFX = {"session": None, "at": 0}

def crowd():
    """Retail positioning on XAUUSD from Myfxbook's live connected accounts. Read as contrarian at the extremes."""
    em, pw = os.getenv("MYFXBOOK_EMAIL"), os.getenv("MYFXBOOK_PASSWORD")
    if not em or not pw:
        STATUS["crowd"] = {"ok": False, "at": None, "note": "add MYFXBOOK_EMAIL and MYFXBOOK_PASSWORD in Railway to switch this on"}
        return None
    try:
        base = "https://www.myfxbook.com/api/"
        if not _MFX["session"] or time.time() - _MFX["at"] > 6 * 3600:
            j = httpx.get(base + "login.json", params={"email": em, "password": pw}, headers=UA, timeout=20).json()
            if j.get("error"): raise RuntimeError("Myfxbook login: " + str(j.get("message")))
            _MFX.update(session=j["session"], at=time.time())
        j = httpx.get(base + "get-community-outlook.json", params={"session": _MFX["session"]}, headers=UA, timeout=20).json()
        if j.get("error"):
            _MFX["session"] = None; raise RuntimeError(str(j.get("message")))
        s = next(x for x in j.get("symbols", []) if x.get("name", "").upper() == "XAUUSD")
        lp, sp = float(s["longPercentage"]), float(s["shortPercentage"])
        lean = "LONG" if lp >= 70 else "SHORT" if sp >= 70 else "BALANCED"
        out = {"long_pct": lp, "short_pct": sp, "long_positions": s.get("longPositions"), "short_positions": s.get("shortPositions"),
               "avg_long_price": s.get("avgLongPrice"), "avg_short_price": s.get("avgShortPrice"), "crowd": lean,
               "bias": "BEARISH" if lean == "LONG" else "BULLISH" if lean == "SHORT" else "NEUTRAL",
               "why": f"retail {lp:.0f}% long / {sp:.0f}% short" + (" · crowded, so we lean the other way" if lean != "BALANCED" else " · no extreme")}
        _ok("crowd", out["why"]); return out
    except Exception as e:
        _bad("crowd", e); return None

# ── OANDA spot candles (bid side, so a spread can be added honestly) ──
def spot_candles(minutes=5, days=60):
    """Real XAU/USD spot bars, oldest first, as {time, open, high, low, close}."""
    try:
        out = _bars(minutes, dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days), dt.datetime.now(dt.timezone.utc))
        if len(out) < 100: raise RuntimeError(f"only {len(out)} bars came back")
        _ok(f"spot_{minutes}m", f"{len(out):,} OANDA {minutes}m bars, {days} days, last close {out[-1]['close']:.2f}")
        return out
    except Exception as e:
        _bad(f"spot_{minutes}m", e); return None

def _bars(minutes, start, end):
    import oanda_data as OD
    return [{k: c[k] for k in ("time", "open", "high", "low", "close")}
            for c in OD.candles("XAU_USD", minutes, start, end, price="B") if c["complete"]]

def training_bid_gap(start, end):
    """Small exact uncached OANDA BID request for closed training minutes only."""
    import oanda_data as OD
    if not isinstance(start,int) or not isinstance(end,int) or start%60 or end%60 or not 0<end-start<=3600 or end>int(time.time()):
        raise ValueError("invalid historical gap window")
    result=OD._get("/instruments/XAU_USD/candles",{
        "price":"B","granularity":"M1","from":start,"to":end,"includeFirst":"true"})
    if not isinstance(result,dict) or result.get("instrument")!="XAU_USD" or result.get("granularity")!="M1":
        raise ValueError("unexpected historical gap response")
    rows=result.get("candles")
    if not isinstance(rows,list) or len(rows)>61:
        raise ValueError("invalid historical gap rows")
    out=[]
    for x in rows:
        try:
            if x.get("complete") is not True: continue
            b=x["bid"]
            out.append({"time":x["time"],"open":b["o"],"high":b["h"],"low":b["l"],"close":b["c"],"complete":True})
        except (AttributeError,KeyError,TypeError):
            continue
    return out


# ── history by month (cached on the server's disk) ─
def spot_month(year, month, minutes=5, cache_dir=None):
    """One calendar month of real XAU/USD spot bars. Past months are cached forever; the current month for an hour."""
    p = os.path.join(cache_dir, f"oanda_xau_{minutes}m_{year:04d}-{month:02d}.json") if cache_dir else None
    now = dt.datetime.now(dt.timezone.utc); current = (year, month) == (now.year, now.month)
    if p and os.path.exists(p) and (not current or time.time() - os.path.getmtime(p) < 3600):
        try: return json.load(open(p))
        except Exception: pass
    start = dt.datetime(year, month, 1, tzinfo=dt.timezone.utc)
    end = dt.datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=dt.timezone.utc)
    out = _bars(minutes, start, min(end, now.replace(second=0, microsecond=0)))
    if p and out:
        os.makedirs(cache_dir, exist_ok=True)
        with open(p + ".tmp", "w") as f: json.dump(out, f, separators=(",", ":"))
        os.replace(p + ".tmp", p)
    return out

def spot_range(start, end, minutes=5, cache_dir=None):
    """Real spot bars between two UTC datetimes, stitched from cached months."""
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out += spot_month(y, m, minutes, cache_dir)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    a, b = int(start.timestamp()), int(end.timestamp())
    return [c for c in out if a <= c["time"] < b]
