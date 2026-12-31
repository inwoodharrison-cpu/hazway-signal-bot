"""One-off ALPHA + HERALD paper-research briefing, 16 December 2026.

Uses the existing Telegram notifier and database; does not publish a trade,
change risk gates, submit orders, use a model API, or alter the scanner.
"""
import asyncio
import datetime as dt
import html
import json
import math
import re
import time
from zoneinfo import ZoneInfo

UK = ZoneInfo("Europe/London")
RELEASE = dt.datetime(2026, 12, 16, 13, 30, tzinfo=UK).timestamp()
SEND_AT = RELEASE - 15 * 60
# Allow a short restart/connection recovery, but never a late/post-release call.
DEADLINE = SEND_AT + 120
KEY = "usd-retail-sales-2026-12-16T13:30Z"
SNAPSHOT_AT = "12:52 UK, 16 Dec"
CENSUS = "https://www.census.gov/economic-indicators/calendar-listview-2026.html"
CONSENSUS = "https://www.investing.com/economiccalendar/retail-sales-256"
CORE = "https://lemontrades.app/economic-calendar/2026-12-16"
PPI = "https://www.bls.gov/news.release/archives/ppi_12152026.htm"
TD = "https://economics.td.com/domains/economics.td.com/documents/reports/bottom-line/BottomLine_20261211.pdf#page=5"
# Today's externally cross-checked pre-release snapshot, never treated as live.
BASE = {"headline": ("0.0%", "0.2%"), "core": ("-0.1%", "0.6%")}
# Jul–Nov release dates, headline published actual vs consensus, in percentage points.
PRIOR_SURPRISES = ((0.2,0.2),(-0.6,0.1),(1.2,0.8),(0.8,0.3),(0.2,0.1))

def number(x):
    if not isinstance(x, str) or not re.fullmatch(r"[-+]?\d+(?:\.\d+)?\s*%", x.strip()):
        return None
    return float(x.rstrip("% ").strip())

def event_time(x):
    try:
        t = dt.datetime.fromisoformat(str(x).replace("Z","+00:00"))
        return t.timestamp() if t.tzinfo is not None else None
    except (TypeError, ValueError, OverflowError):
        return None

def forecast_inputs(news, now):
    """Prefer a current validated calendar for this release, not general headline bias."""
    values = {k: (*v, "snapshot") for k,v in BASE.items()}
    at = event_time(news.get("calendar_at"))
    source = news.get("calendar_source")
    fresh = (news.get("calendar_valid") is True and source in ("Forex Factory","Trading Economics")
             and at is not None and 0 <= now-at <= 900)
    if not fresh:
        return values, "Live calendar not verified; using the labelled pre-release snapshot.", False
    matching = {}
    for e in news.get("city_calendar", []) + news.get("upcoming", []):
        if e.get("official_crosscheck") or e.get("country") != "USD":
            continue
        if event_time(e.get("time")) != RELEASE:
            continue
        title = re.sub(r"[^a-z ]", " ", str(e.get("title","")).lower())
        if "retail sales" not in title:
            continue
        if any(w in title for w in ("y y","yoy","control","gas")):
            continue
        key = "core" if ("core" in title or "ex auto" in title or "excluding auto" in title) else "headline"
        if str(e.get("actual") or "").strip() not in ("", "—", "-", "None"):
            return values, "Actual data already present; no pre-release forecast.", True
        if number(e.get("forecast")) is not None and number(e.get("previous")) is not None:
            matching[key] = (e["forecast"], e["previous"], source)
    values.update(matching)
    note = ("Current validated "+source+" forecast where available; missing figures use snapshot."
            if matching else "Live calendar does not confirm these figures; using the labelled pre-release snapshot.")
    return values, note, False

def alpha_research(intel, stamps, now):
    beats = sum(a > f for a,f in PRIOR_SURPRISES)
    misses = sum(a < f for a,f in PRIOR_SURPRISES)
    equal = len(PRIOR_SURPRISES) - beats - misses
    rationale = (f"Recent retail-sales sample: {beats} beats, {misses} miss, {equal} in line "
                 f"(last {len(PRIOR_SURPRISES)} headline releases; too small for probabilities). "
                 "Yesterday's BLS PPI was -0.1% m/m, with goods down 1.4% but services up 0.5%. "
                 "Cheaper goods can depress nominal sales without a collapse in real demand; "
                 "TD's Dec 11 consensus for sales excluding autos AND gas was +0.4%. "
                 "Thus an upside surprise or resilient underlying demand remains a meaningful risk.")
    macro = intel.get("macro") or {}
    stamp = (stamps.get("macro") or {}).get("at")
    if (isinstance(stamp,(int,float)) and math.isfinite(stamp) and 0 <= now-stamp <= 900
            and macro.get("bias") in ("BULLISH","BEARISH","NEUTRAL")
            and isinstance(macro.get("why"),str) and macro["why"].strip()):
        context = f"Fresh inverse-watch context: {macro['bias']} for gold; {macro['why'][:300]}."
        return rationale, context, macro["bias"]
    return rationale, "Fresh dollar/yield context unavailable; not assumed.", "NEUTRAL"

def build(news, intel, stamps, now):
    values, note, already_released = forecast_inputs(news, now)
    if already_released:
        return None
    rationale, context, macro = alpha_research(intel, stamps, now)
    signs = [number(f)-number(p) for f,p,_ in values.values()]
    lean = ("CAUTIOUS BULLISH" if all(x <= 0 for x in signs) and any(x < 0 for x in signs)
            else "CAUTIOUS BEARISH" if all(x >= 0 for x in signs) and any(x > 0 for x in signs)
            else "NEUTRAL")
    why = ("Both forecasts indicate cooling spending; if the release surprises lower the dollar "
           "and yields may weaken, supporting non-yielding gold. Weakness is already expected."
           if lean == "CAUTIOUS BULLISH" else
           "Forecasts imply firmer spending; a broad upside surprise may support USD and yields, pressuring gold."
           if lean == "CAUTIOUS BEARISH" else
           "Forecasts diverge or show no change; the surprise and revisions matter more than the headline.")
    if ("BULLISH" in lean and macro == "BEARISH") or ("BEARISH" in lean and macro == "BULLISH"):
        lean = "NEUTRAL / CONFLICTING EVIDENCE"
        why += " Fresh macro context disagrees, so no directional conviction."
    esc = lambda x: html.escape(str(x))
    lines = [
        "🧠 <b>HAZWAY • HERALD + ALPHA</b>",
        "<b>13:15 UK | 13:30 US RETAIL SALES (NOVEMBER)</b>",
        "PAPER RESEARCH ONLY — not a BUY/SELL call.",
        "",
        "<b>HERALD • calendar prediction</b>",
        f"Headline: {esc(values['headline'][0])} forecast vs {esc(values['headline'][1])} previous ({esc(values['headline'][2])})",
        f"Core (ex autos): {esc(values['core'][0])} forecast vs {esc(values['core'][1])} previous ({esc(values['core'][2])})",
        esc(note) + " Snapshot checked " + SNAPSHOT_AT + ".",
        "",
        "<b>ALPHA • research and counterargument</b>",
        esc(rationale),
        esc(context),
        "",
        f"<b>XAUUSD OUTLOOK: {esc(lean)} • LOW CONVICTION</b>",
        esc(why),
        "• Below both forecasts: gold may rise if USD and Treasury yields fall.",
        "• Above both forecasts: gold may fall if USD and yields rise.",
        "• Mixed / in line: whipsaw or muted reaction possible; check revisions and ex-auto/gas figures.",
        "No pre-news paper entry implied. Existing independent safety gates remain unchanged.",
        "",
        f'Sources: <a href="{CENSUS}">Census schedule</a> | <a href="{CONSENSUS}">Headline/history</a> | <a href="{CORE}">Core</a> | <a href="{PPI}">BLS PPI</a> | <a href="{TD}">TD research</a>',
    ]
    return {"bias":lean,"forecast":values,"message":"\n".join(lines),"research":rationale,
            "macro":context,"calendar_note":note,"at":now}

def _init(con):
    con.execute("""CREATE TABLE IF NOT EXISTS news_briefings(
      id TEXT PRIMARY KEY, status TEXT NOT NULL, payload TEXT NOT NULL,
      message_id INTEGER, updated REAL NOT NULL)""")

def claim(S, report, now):
    # Atomic durable reservation before any Telegram request, including restarts.
    with S.db() as con:
        _init(con)
        cur = con.execute("INSERT OR IGNORE INTO news_briefings VALUES(?, ?, ?, NULL, ?)",
                          (KEY, "reserved", json.dumps(report,allow_nan=False), now))
        return cur.rowcount == 1

def finish(S, status, message_id=None):
    with S.db() as con:
        con.execute("UPDATE news_briefings SET status=?, message_id=?, updated=? WHERE id=?",
                    (status,message_id,time.time(),KEY))

def in_window(now):
    return SEND_AT <= now < DEADLINE

async def dispatch(S, clock=time.time):
    now = clock()
    if S.SIGNAL_MODE != "paper" or not in_window(now):
        return "outside window"
    if not (S.TG_TOKEN and S.TG_GROUP):
        print("HAZWAY_NEWS_BRIEFING_UNAVAILABLE Telegram not configured",flush=True)
        return "telegram unavailable"
    A = S.agents
    report = build(dict(A.NEWS),dict(A.INTEL),dict(A.EVIDENCE_STAMPS),now)
    if report is None:
        print("HAZWAY_NEWS_BRIEFING_SUPPRESSED already released",flush=True)
        return "already released"
    if not claim(S, report, now):
        return "already reserved"
    def preflight():
        if not in_window(clock()) or S.SIGNAL_MODE != "paper":
            raise RuntimeError("briefing window expired")
    try:
        S.record_transfer("news","researcher","HERALD supplied retail-sales consensus and calendar provenance", "news_briefing_input")
        S.record_transfer("researcher","news","ALPHA assessed prior release surprises, PPI and current macro availability", "news_briefing_research")
        S.record_transfer("news","notifier","Joint HERALD/ALPHA paper outlook prepared for Telegram", "news_briefing_delivery")
        S.record_transfer("researcher","notifier","Research counterargument and scenario analysis included in briefing", "news_briefing_delivery")
        mid = await S.tg_send(S.TG_GROUP, report["message"], urgent=True, _queue=False, preflight=preflight)
        if not isinstance(mid,int) or mid <= 0:
            raise RuntimeError("invalid Telegram receipt")
        finish(S,"telegram accepted",mid)
        S.mark("news","ok","Joint retail-sales outlook delivered to Telegram",chat=True)
        print("HAZWAY_NEWS_BRIEFING_DELIVERED "+json.dumps({"key":KEY,"message_id":mid,"bias":report["bias"],"forecast":report["forecast"]}),flush=True)
        return "telegram accepted"
    except Exception as exc:
        # A timeout may be post-send. Do not replay automatically and risk duplicates.
        finish(S,"failed or uncertain")
        print("HAZWAY_NEWS_BRIEFING_FAILED "+type(exc).__name__,flush=True)
        return "failed or uncertain"

def should_schedule(mode, now):
    """This expired one-off is not an ongoing worker or a retryable task."""
    return mode=="paper" and now<DEADLINE

async def loop(S):
    if not should_schedule(S.SIGNAL_MODE,time.time()):
        return
    print("HAZWAY_NEWS_BRIEFING_ARMED "+KEY+" 13:15 Europe/London",flush=True)
    while time.time() < SEND_AT:
        await asyncio.sleep(min(30,max(.1,SEND_AT-time.time())))
    try:
        result = await dispatch(S)
        print("HAZWAY_NEWS_BRIEFING_RESULT "+result,flush=True)
    except Exception as exc:
        print("HAZWAY_NEWS_BRIEFING_FAILED "+type(exc).__name__,flush=True)
