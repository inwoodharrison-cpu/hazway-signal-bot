"""One market's chart: candles already held by the scanner, supply and demand zones, key levels and any trade on it. Reads only."""
import datetime as dt

from . import book as B
from .sources import quote_live, strict_30m

TFS = (15, 30, 60, 240, 1440)
SHOW = 300


def zones(h1):
    """The gold desk's own zone finder on 1-hour and 4-hour candles. It rounds to two decimals, so prices are scaled first to suit any market."""
    import smc
    rows = h1[-900:]
    if len(rows) < 60: return []
    k = 10000 / rows[-1][4]; c = [{"time": r[0], "open": r[1] * k, "high": r[2] * k, "low": r[3] * k, "close": r[4] * k} for r in rows]
    return [{"kind": z["type"], "top": z["top"] / k, "bottom": z["bottom"] / k, "from": z["start"], "known_at":z.get("known_at"), "tf": z["tf"], "fresh": z["fresh"], "tests": z["tests"]} for z in smc.supply_demand(c, (60, 240), 3)]


def levels(d1, now):
    """Yesterday's and last week's highs and lows, from closed days only."""
    day = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).date(); today = day(now)
    past = [r for r in d1[-20:] if day(r[0]) < today and day(r[0]).weekday() < 5]
    if not past: return []
    out = [{"name": "Last day high", "price": past[-1][2]}, {"name": "Last day low", "price": past[-1][3]}]
    wk = today.isocalendar()[:2]; weeks = [day(r[0]).isocalendar()[:2] for r in past]; last = next((w for w in reversed(weeks) if w != wk), None)
    rows = [r for r, w in zip(past, weeks) if w == last]
    if rows: out += [{"name": "Last week high", "price": max(r[2] for r in rows)}, {"name": "Last week low", "price": min(r[3] for r in rows)}]
    return out


def vwap(m15, now):
    """Average price paid since midnight UTC, weighted by how busy each candle was. Empty where there is no activity count."""
    start = int(now // 86400) * 86400; pv = vol = 0.0; out = []
    for t, o, h, l, c, v in m15:
        if t < start: continue
        if not v or v <= 0: continue
        pv += (h + l + c) / 3 * v; vol += v; out.append([t, pv / vol])
    return out


def bars_for(m, tf, now):
    """Native scanner candles, or 30-minute bars built from the 15-minute history."""
    if tf == 30:return strict_30m(m.bars.get(15) or [],now)
    return m.bars.get(tf) or []


def build(sc, sym, tf, now):
    m = sc.src.markets.get(sym); tf = tf if tf in TFS else 60
    rows = bars_for(m, tf, now) if m else []
    if not m or not rows: return None
    dg = sc.digits(sym); r = lambda v: round(float(v), dg + 1); q = m.quote or {}
    trades = [{"kind": "paper", "side": x["side"], "setup": x["setup"], "entry": x["entry"], "stop": B.stop_now(x), "target": None if B.open_ended(x) else B.target_now(x), "opened": x["opened"], "r": round(x["live_r"] or 0, 2)} for x in B.rows(sc.S.db, "SELECT * FROM scanner_paper WHERE status='OPEN' AND sym=? ORDER BY id DESC LIMIT 3", (sym,))]
    b = sc.live_bridge(now)
    for p in (b or {}).get("positions", []):
        if p.get("sym") == sym: trades.insert(0, {"kind": "mt5", "side": p.get("side"), "setup": B.MAGIC.get(p.get("magic"), "Manual / other"), "entry": p.get("open"), "stop": p.get("sl") or None, "target": p.get("tp") or None, "opened": None, "r": None})
    plan = None
    for c in (sc.state or {}).get("cards", []):
        if c["sym"] == sym and c["origin"] == "scanner": p = c["plan"]; plan = {"side": c["side"], "ready": bool(p["ready"]), "why": c["verdict"]["why"], **{k: p[k] for k in ("entry", "stop", "target")}}
    return {"sym": sym, "name": m.name, "group": m.group, "tf": tf, "digits": dg, "bars": [[int(x[0]), *(r(v) for v in x[1:5])] for x in rows[-SHOW:]],
            "price": r(q["mid"]) if q.get("mid") else None, "price_at": q.get("ts"), "live": quote_live(q, now), "zones": zones(m.bars.get(60) or []), "levels": levels(m.bars.get(1440) or [], now),
            "vwap": [[t, r(v)] for t, v in vwap(m.bars.get(15) or [], now)] if tf == 15 else [], "trades": trades[:4], "plan": plan}


def gold(sc, now):
    """What tends to move gold, the headlines and the events ahead, from the feeds the gold desk already collects."""
    ag = sc.S.agents; I = getattr(ag, "INTEL", None) or {}; N = getattr(ag, "NEWS", None) or {}; g = lambda k: I.get(k) if isinstance(I.get(k), dict) else {}; out = []
    def nice(d):
        for f in ("%Y-%m-%d", "%d-%b-%Y"):
            try: x = dt.datetime.strptime(str(d)[:11].strip(), f); return f"{x.day} {x:%b}"
            except ValueError: pass
        return None
    add = lambda name, value, note, lean, day=None: out.append({"name": name, "value": value, "note": note, "lean": lean, "day": nice(day)})
    y = g("real_yields")
    if y.get("real_10y") is not None: d = y.get("chg_5d_bp") or 0; add("US interest rates after inflation", f"{y['real_10y']:.2f}%", f"{'Up' if d > 0 else 'Down' if d < 0 else 'Flat'} {abs(d) / 100:.2f} points in 5 days. Gold usually prefers them falling.", "bad" if d > 2 else "good" if d < -2 else "flat", y.get("date"))
    x = (sc.drivers.now or {}).get("dollar")
    if x: add("US dollar", f"{x['now']:.1f}", f"{'Lower' if x['falling'] else 'Higher'} than 60 trading days ago ({x['was']:.1f}). Gold usually prefers it falling.", "good" if x["falling"] else "bad", x["day"])
    e = g("gld")
    if e.get("tonnes"): d = e.get("chg_5d_t") or 0; add("Gold held by the biggest fund", f"{e['tonnes']:,.0f} tonnes", f"{'Up' if d > 0 else 'Down' if d < 0 else 'Unchanged'}{f' {abs(d):.0f} tonnes' if d else ''} this week. Rising means investors are buying.", "good" if d > 2 else "bad" if d < -2 else "flat", e.get("date"))
    t = g("tide")
    if t.get("percentile_3y") is not None: p = t["percentile_3y"]; add("Big funds' bets", f"{p:.0f} out of 100", "How bullish they are against the last 3 years. " + ("Very crowded, which can snap back." if p >= 85 else "Very low, which can turn." if p <= 15 else "Nothing extreme."), "flat", t.get("report_date"))
    c = g("crowd")
    if c.get("long_pct") is not None: add("Small traders", f"{c['long_pct']:.0f}% buying", "Gets interesting only when nearly everyone is on one side.", "flat")
    v = g("gold_vol")
    if v.get("gvz"): add("Expected gold swings", f"{v['gvz']:.0f}", f"Higher than {v.get('pct_1y', 0):.0f}% of the past year. Bigger swings mean wider stops.", "flat", v.get("date"))
    news = [{"title": str(h.get("title") or "")[:180], "link": h["link"] if str(h.get("link") or "").startswith("https://") else None, "at": str(h.get("published") or "")[:40]} for h in (N.get("headlines") or [])[:12] if h.get("title")]
    seen, ev = set(), []
    for x in list(N.get("risk_calendar") or []) + list(N.get("city_calendar") or []):
        try: at = dt.datetime.fromisoformat(str(x["time"])).timestamp()
        except (KeyError, ValueError, TypeError): continue
        k = (round(at), str(x.get("title")).lower()[:12])
        if now <= at < now + 14 * 86400 and k not in seen: seen.add(k); ev.append({"at": at, "title": str(x.get("title"))[:90], "ccy": str(x.get("country"))[:4]})
    return {"drivers": out, "news": news, "news_at": N.get("at"), "events": sorted(ev, key=lambda x: x["at"])[:12]}
