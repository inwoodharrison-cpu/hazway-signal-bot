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
    from agent_market_data import OANDA_GOLD_OPEN
    day=local.replace(hour=OANDA_GOLD_OPEN.hour,minute=OANDA_GOLD_OPEN.minute,second=0,microsecond=0)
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
        con.execute("""CREATE TABLE IF NOT EXISTS gold_entry_research(
            rule TEXT, setup_bar INTEGER, variant TEXT, stop_model TEXT, target_model TEXT, side TEXT, setup_at REAL,
            confirmation_at REAL, zone REAL, zone_far REAL, confirmation_price REAL, opened REAL,
            entry REAL, stop REAL, target REAL, spread REAL, close_by REAL,
            trail REAL, best REAL, last_bar REAL, live_r REAL, status TEXT, r REAL,
            closed REAL, exit REAL, mae_r REAL DEFAULT 0, mfe_r REAL DEFAULT 0,
            PRIMARY KEY(rule,setup_bar,variant,stop_model,target_model))""")
        cols={r[1] for r in con.execute("PRAGMA table_info(gold_entry_research)")}
        for col in ("quote_at","quote_mid"):
            if col not in cols:
                con.execute(f"ALTER TABLE gold_entry_research ADD COLUMN {col} REAL")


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


def observe_entry_candidates(db, m, candidates, now):
    """Record separate non-executing shadow entries from actual OANDA bid/ask.
    They never enter scanner_paper, scanner_ideas, MT5 or Telegram. Same setup
    and variant cannot be recorded twice, including after a restart."""
    from . import goldrules
    if not candidates or feed(m, now):
        return 0
    q = m.quote
    spread = q["ask"]-q["bid"]
    count = 0
    with db() as con:
        for g in candidates:
            # A zone confirmation must precede an actual executable stream quote.
            if g["variant"].startswith("sdp_live_") and not (g["confirmation_at"]<=q["ts"]<=now+2):
                continue
            s = 1 if g["side"]=="BUY" else -1
            entry, stop = (q["ask"] if s>0 else q["bid"]), g["structural_stop"]
            risk = s*(entry-stop)
            if not math.isfinite(risk) or risk<=0 or spread>.12*risk or risk<.25*g["risk"]:
                continue
            rule = goldrules.RULES.get(g["rule"], {})
            close_by = B.cap_close_by(now+(g.get("hold") or rule["seconds"]), now, False, SYM)
            # Compare wider stops only, never squeeze inside the known swing.
            # Swing strategies keep their originally tested stop; the fixed
            # alternatives only exist when the structural invalidation fits.
            stops = {"structural":risk}
            for n in (60,80,100):
                if risk<=n/10:
                    stops[f"fixed_{n}"]=n/10
            if g.get("invalidation") is not None:
                buffer=max(.5,.15*g.get("atr10",0),1.5*spread)
                needed=max(6.,risk,s*(entry-g["invalidation"])+buffer)
                if needed<=10:stops["zone_atr_spread"]=needed
            for stop_model,new_risk in stops.items():
                for target_model in ("rule_exit","300_pips") if g["rule"]=="hazway-sdp-levels-zones" else ("rule_exit",):
                    target=entry+s*(30 if target_model=="300_pips" else new_risk*g["rr"])
                    trail=g["trail"] if stop_model=="structural" else g["trail"]*new_risk/risk
                    cur = con.execute("""INSERT OR IGNORE INTO gold_entry_research
                        (rule,setup_bar,variant,stop_model,target_model,side,setup_at,confirmation_at,zone,zone_far,confirmation_price,
                         opened,entry,stop,target,spread,close_by,trail,best,last_bar,quote_at,quote_mid,live_r,status)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,'OPEN')""",
                        (g["rule"],g["bar"],g["variant"],stop_model,target_model,g["side"],g["setup_at"],g["confirmation_at"],
                         g["zone"],g.get("zone_far"),g["confirmation_price"],now,entry,entry-s*new_risk,target,spread,
                         close_by,trail,entry,now,q["ts"],(q["bid"]+q["ask"])/2))
                    count += cur.rowcount
    return count


def advance_entry_candidates(db, m, now):
    """Mark research trades using completed OANDA candles and live executable
    quotes. The existing conservative stop-first paper model is reused.
    MAE/MFE are explicitly observed/estimated from the same spread model."""
    if feed(m, now):
        return
    candles = [row for row in m.bars.get(15,[]) if row[0]+900<=now]
    with db() as con:
        for t in B.rows(db, "SELECT * FROM gold_entry_research WHERE status='OPEN'"):
            s = 1 if t["side"]=="BUY" else -1
            risk = abs(t["entry"]-t["stop"])
            start = t["last_bar"]
            status, px, r, last, live = B.paper_step(t, candles, m.quote, now)
            mae, mfe = t["mae_r"], t["mfe_r"]
            # Do not attribute movement after the exit. A candle that hits an
            # exit is ambiguous, so only the known fill is included for it.
            for b in candles:
                if b[0]<start or b[0]<t["opened"] or b[0]+900>last:
                    continue
                if status!="OPEN" and b[0]+900>=last:
                    break
                prices = (b[2]-s*t["spread"]/2,b[3]-s*t["spread"]/2)
                rs = [s*(p-t["entry"])/risk for p in prices]
                mae,mfe=min(mae,*rs),max(mfe,*rs)
            value = live if status=="OPEN" else r
            if value is not None:
                mae,mfe=min(mae,value),max(mfe,value)
            con.execute("""UPDATE gold_entry_research SET status=?,r=?,exit=?,closed=?,last_bar=?,
                best=?,live_r=?,mae_r=?,mfe_r=? WHERE rule=? AND setup_bar=? AND variant=? AND stop_model=? AND target_model=? AND status='OPEN'""",
                (status,r,px,now if status!="OPEN" else None,last,t.get("best"),live,mae,mfe,
                 t["rule"],t["setup_bar"],t["variant"],t["stop_model"],t["target_model"]))


def entry_research_view(db):
    """Research only: never present an overlapping shadow portfolio as P&L."""
    from . import goldrules, sdp_entry_research
    grouped = B.rows(db, """SELECT variant,stop_model,target_model,COUNT(*) observed,
        SUM(CASE WHEN status='OPEN' THEN 1 ELSE 0 END) n_open,
        COUNT(r) n_closed, AVG(r) average_r,
        AVG(CASE WHEN r IS NOT NULL THEN CASE WHEN r>0 THEN 1.0 ELSE 0.0 END END) win_rate,
        AVG(CASE WHEN r IS NOT NULL THEN mae_r END) mean_mae_r
        FROM gold_entry_research GROUP BY variant,stop_model,target_model""")
    by = {(r["variant"],r["stop_model"],r["target_model"]):r for r in grouped}
    result = {}
    for variant in goldrules.ENTRY_VARIANTS+sdp_entry_research.VARIANTS:
        for stop_model in ("structural","fixed_60","fixed_80","fixed_100","zone_atr_spread") if variant.startswith("sdp_") else ("structural","fixed_60","fixed_80","fixed_100"):
            for target_model in ("rule_exit","300_pips") if variant.startswith("sdp_") else ("rule_exit",):
                r=by.get((variant,stop_model,target_model),{})
                rounded=lambda k: round(r[k],3) if r.get(k) is not None else None
                result[f"{variant}|{stop_model}|{target_model}"] = {"observed":r.get("observed",0),"open":r.get("n_open",0),"closed":r.get("n_closed",0),
                                   "average_r":rounded("average_r"),"win_rate":rounded("win_rate"),
                                   "mean_mae_r":rounded("mean_mae_r")}
    return {"mode":"research only; overlapping hypothetical trades, no promotion",
            "variants":result,"recent":B.rows(db,"SELECT * FROM gold_entry_research ORDER BY opened DESC LIMIT 100")}
