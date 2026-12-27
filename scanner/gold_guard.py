"""OANDA XAUUSD paper observations only. Never constructs an order or an approval."""
import datetime as dt
import math
from zoneinfo import ZoneInfo
from . import book as B, engine as E
from .sources import quote_live

NY = ZoneInfo("America/New_York")
SYM = "XAUUSD"


def opening(now):
    local = dt.datetime.fromtimestamp(now, NY)
    day = local.replace(hour=18, minute=5, second=0, microsecond=0)
    if local < day:
        day -= dt.timedelta(days=1)
    if day.weekday() in (4, 5) or local >= day.replace(hour=16, minute=59) + dt.timedelta(days=1):
        return None
    uk = B.london(now)
    if uk.weekday() == 4 and uk.hour >= B.FRIDAY_ENTRY_HOUR:
        return None
    return day.timestamp()


def feed(m, now):
    if not m or m.source != "oanda":
        return "OANDA gold unavailable"
    q = m.quote
    if not quote_live(q, now, 30) or not -2 <= now - float(q["ts"]) <= 30:
        return "stale or closed gold quote"
    if not 0 < q["bid"] < (q.get("ask") or 0) < math.inf:
        return "invalid gold spread"
    return None


def init(db):
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS gold_review(
            at REAL, candle INTEGER, setup TEXT, side TEXT, reason TEXT, entry REAL,
            stop REAL, target REAL, spread REAL, close_by REAL, last_bar REAL,
            status TEXT, r REAL, PRIMARY KEY(candle,setup,side,reason))""")
        con.execute("CREATE TABLE IF NOT EXISTS gold_opens(ts INTEGER PRIMARY KEY, first_tick REAL, mid REAL, gap REAL)")


def observe(db, m, now):
    start = opening(now)
    why = feed(m, now)
    info = dict(session=start, feed=why or "fresh", hold=why or "outside gold session")
    if not start or why:
        return info
    q = m.quote
    rows = m.bars.get(15, [])
    if q["ts"] < start or not rows:
        return dict(info, hold="waiting for new session data")
    prior = next((r for r in reversed(rows) if r[0] < start - 900), None)
    first = next((r for r in rows if r[0] >= start - 300), None)
    mid = first[1] if first else (q["bid"] + q["ask"]) / 2
    with db() as con:
        con.execute("INSERT OR IGNORE INTO gold_opens VALUES(?,?,?,?)",
                    (start, q["ts"], mid, mid-prior[4] if prior else None))
        tick, gap = con.execute("SELECT first_tick,gap FROM gold_opens WHERE ts=?", (start,)).fetchone()
    info.update(gap=gap, first_tick=tick, hold=None)
    if now < max(start, tick) + 900:
        info["hold"] = "observing first 15 minutes of gold quotes"
    elif not start <= rows[-1][0] or not 900 <= now-rows[-1][0] <= 1920:
        info["hold"] = "waiting for fresh completed M15"
    elif gap is None:
        info["hold"] = "prior close unavailable"
    elif abs(gap) >= E.atr(rows) and now < start + 3600:
        info["hold"] = "opening gap at least one M15 ATR, wait one hour"
    return info


def protect(card, m, now, info):
    p = card["plan"]
    if info["hold"]: return info["hold"]
    if feed(m,now): return "gold price no longer fresh"
    if "LONDON" in p["tag"].upper() or "ORB" in p["tag"].upper():
        if not 8 <= B.london(now).hour < 17: return "London setup outside London"
    rows = m.bars[15]
    if len(rows) < 30: return "missing M15 structure"
    a = E.atr(rows)
    spread = max(card.get("spread") or 0, m.quote["ask"] - m.quote["bid"])
    if not 0 < spread <= min(.60, .15*a): return "abnormal gold spread"
    s = 1 if card["side"] == "BUY" else -1
    for tf in (60, 240):
        hist = m.bars.get(tf, [])
        if len(hist) < E.MIN_BARS: return "missing higher timeframe"
        if (now-hist[-1][0] > 2*tf*60+180 and hist[-1][0] < info["session"]
                and now < info["session"]+tf*60 and info["session"]-hist[-1][0] <= 5*86400):
            pass  # the last completed candle before the weekend
        elif not tf*60 <= now-hist[-1][0] <= 2*tf*60+180:
            return "stale higher timeframe"
        c = E.checks(hist)
        if not c or s*c["structure"] < 0 or s*c["trend"] < -.2:
            return f"{tf}m structure against entry"
    r = rows if s == 1 else E.flip(rows)
    _, o, h, l, close, _ = r[-1]
    floor = min(x[3] for x in r[-21:-1])
    ceiling = max(x[2] for x in r[-21:-1])
    entry = s*p["entry"]
    if not all(math.isfinite(x) for x in (entry,p["stop"],p["target"],a,floor,ceiling)):
        return "invalid gold plan"
    if h > ceiling and close <= ceiling: return "failed breakout against entry"
    if close <= o or close <= (h+l)/2: return "wait for directional M15 rejection"
    sweep = l < floor < close
    highs, lows = E.pivots(*E.arrays(r[-60:])[2:4])
    if not lows: return "no confirmed M15 swing"
    level = s*p["level"] if card["origin"] == "scanner" else lows[-1][1]
    zone = floor if sweep else level
    if not sweep and floor+.35*(ceiling-floor) < entry < floor+.65*(ceiling-floor):
        return "middle of M15 range"
    if not l <= zone+.25*a or not close > zone or not 0 < entry-zone <= .65*a:
        return "wait for fresh zone retest, no chase"
    if card["origin"] == "scanner" and "RETEST" in p["tag"] and m.bars[60][-1][0] < info["session"]-300:
        return "pre-open H1 retest expired"
    buffer = max(.5, .15*a, 1.5*spread)
    structural = min(l, zone, lows[-1][1])-buffer
    # H1 scanner stop is a generic ATR estimate. Rebuild from confirmed M15
    # structure, retaining the H1 invalidation swing for breakout plans.
    if card["origin"] == "scanner":
        h1 = m.bars[60] if s == 1 else E.flip(m.bars[60])
        st = E.setup(h1[-140:], m.bars[240] if s == 1 else E.flip(m.bars[240]), entry)
        structural = min(structural, st["swing"]-buffer)
    else:
        structural = min(structural, s*p["stop"])
    risk = max(6., entry-structural)
    if risk > 10.: return "structural stop beyond 100 gold pips"
    room = s*p["target"]-entry
    obstacles = [price-entry for _,price in highs if price > entry and price >= ceiling]
    if min([room]+obstacles) < 2*risk-1e-8: return "insufficient room to 2R"
    p.update(stop=s*(entry-risk), rr=round(room/risk, 2), gold_sweep=sweep,
             gold_buffer=buffer, gold_pips=round(10*risk, 2))
    return None


def review(db, card, m, now, reason):
    p = card["plan"]
    if not m or feed(m, now) or not m.bars.get(15) or not opening(now): return
    side = card["side"]
    s = 1 if side == "BUY" else -1
    if not s*p["stop"] < s*p["entry"] < s*p["target"]: return
    with db() as con:
        con.execute("INSERT OR IGNORE INTO gold_review VALUES(?,?,?,?,?,?,?,?,?,?,?,'OPEN',NULL)",
                    (now,m.bars[15][-1][0],p["tag"],side,reason,p["entry"],p["stop"],p["target"],
                     card["spread"],p.get("close_by") or now+B.PAPER_MAX_AGE,now))


def advance(db, m, now):
    if not m or feed(m, now): return
    with db() as con:
        rows = con.execute("SELECT rowid,*,at AS opened,NULL AS live_r FROM gold_review WHERE status='OPEN'").fetchall()
        for row in rows:
            status, _, result, last, _ = B.paper_step(dict(row), m.bars.get(15,[]), m.quote, now)
            if last != row["last_bar"] or status != "OPEN":
                con.execute("UPDATE gold_review SET status=?,r=?,last_bar=? WHERE rowid=?", (status,result,last,row["rowid"]))
        con.execute("DELETE FROM gold_review WHERE at<?", (now-30*86400,))


def decide(card, m, ctx, info, paper):
    now = ctx["now"]
    # Preserve all existing checks. A paper card may cross the Sunday
    # calendar gate only after opening() and a live OANDA observation.
    why = protect(card,m,now,info)
    if why: card["held"] = card.get("held") or why
    verdict = B.run_gates(card, ctx)
    if not card.pop("checked", False): return verdict
    rules = ctx["rules"]
    risk = B.risk_block(card, ctx, gold_observation=True)
    if ctx.get("gold_open") or any(t["sym"]==SYM for t in ctx["paper_open"]):
        risk = "gold already open"
    if len(ctx["paper_open"]) >= rules["max_open"]: risk = "paper position limit"
    if (paper["today_r"]+paper["open_r"])*rules["risk_pct"] <= -rules["daily_stop_pct"]:
        risk = "paper daily stop"
    if risk: return {"gate":3,"pass":False,"why":risk}
    card["checked"] = True
    return {"gate":4,"pass":False,"why":"paper only, broker queue disabled"}


def signal_block(scanner, sig, now):
    """Validate separate signal-bot paper plans without rewriting their tested fills."""
    if str(sig.get("symbol","")).upper().replace("/","") not in ("XAUUSD","GOLD"):
        return None
    try:
        entry, stop = float(sig["entry"]), float(sig["sl"])
        if sig["side"] not in ("BUY","SELL"): return "invalid gold side"
        s = 1 if sig["side"]=="BUY" else -1
        if not 6 <= s*(entry-stop) <= 10: return "gold SL outside 60-100 pips"
        start = opening(now)
        if not start or now < start+900: return "gold session unavailable"
        label = str(sig.get("strat",""))+" "+str(sig.get("setup",""))
        if any(word in label.upper() for word in ("LONDON","ORB")) and not 8 <= B.london(now).hour < 17:
            return "London setup outside London"
        # Strategy Direct has already recomputed stop geometry, structure,
        # live execution, timing and calendar on its own native feed.
        # Only accept that evidence outside the reopening window. Pending
        # fills and as-tested strategies still need independent validation.
        if (now >= start+3600 and (sig.get("structure_gate") or {}).get("state")=="passed"
                and (sig.get("quality_policy") or {}).get("state")!="as tested"
                and not (sig.get("paper_v2") or {}).get("pending")
                and (((sig.get("strategy_direct") or {}).get("precision") or {}).get("execution") or {}).get("state")=="passed"):
            return None
        if not scanner: return "waiting for scanner"
        m = scanner.src.markets.get(SYM)
        why = feed(m, now)
        if why: return why
        info = scanner.gold_status
        if not opening(now) or info.get("session") != opening(now): return "gold session unavailable"
        if info.get("hold"): return info["hold"]
        if now-scanner.scan_finished > 150: return "gold scan stale"
        rows = m.bars[15]
        if not 900 <= now-rows[-1][0] <= 1920: return "stale M15"
        a = E.atr(rows)
        spread = m.quote["ask"]-m.quote["bid"]
        if not 0 < spread <= min(.60,.15*a): return "abnormal gold spread"
        oriented = rows if s==1 else E.flip(rows)
        lows = E.pivots(*E.arrays(oriented[-60:])[2:4])[1]
        if not lows or s*stop > min(lows[-1][1],oriented[-1][3])-max(.5,.15*a,1.5*spread):
            return "stop inside confirmed gold structure"
    except (ValueError, IndexError, KeyError, TypeError, AttributeError):
        return "gold structure unavailable"
    return None
