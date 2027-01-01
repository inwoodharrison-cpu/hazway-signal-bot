"""
HAZWAY SDP BOT — webhook server
TradingView alert  ->  /webhook  ->  Quant analyst   ->  Telegram  ->  dashboard
"""
import os, json, sqlite3, asyncio, datetime as dt, math, hashlib, copy, sys
# Cap native numerical pools before importing any numerical/market modules.
# Child research processes use spawn and inherit the same limits.
for _native_threads in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
                        "BLIS_NUM_THREADS", "NUMEXPR_NUM_THREADS", "NUMBA_NUM_THREADS"):
    # Importing server inside a running test or embedded host must not
    # reconfigure Numba's already-initialized immutable thread pool.
    if _native_threads != "NUMBA_NUM_THREADS" or "numba" not in sys.modules:
        os.environ[_native_threads] = "1"
from collections import deque
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, StreamingResponse
import time as _time
import sdp
import agents
import strategy_direct as SD
from spot_stream import STREAM
from broker_feed import BROKER
import market_feed
FEED = market_feed.init(BROKER)
BUILD = os.getenv("RAILWAY_GIT_COMMIT_SHA", "")[:7] or "dev"
# Paper until the owner approves: set HAZWAY_SIGNAL_MODE=live in Railway to post calls to the group.
SIGNAL_MODE = "live" if os.getenv("HAZWAY_SIGNAL_MODE", "paper").strip().lower() == "live" else "paper"
from dotenv import load_dotenv

load_dotenv()

SECRET          = os.getenv("WEBHOOK_SECRET", "")
TG_TOKEN        = os.getenv("TELEGRAM_BOT_TOKEN", "")
TG_CHAT         = os.getenv("TELEGRAM_CHAT_ID", "")
DB_PATH         = os.getenv("DB_PATH", "signals.db")
_db_parent      = os.path.dirname(os.path.abspath(DB_PATH))
if _db_parent:
    os.makedirs(_db_parent, exist_ok=True)
HERE            = Path(__file__).parent
TD_KEY          = ""   # Twelve Data is switched off: every price comes from OANDA
CHART_SYMBOL    = os.getenv("CHART_SYMBOL", "XAU/USD")
CHART_REFRESH   = int(os.getenv("CHART_REFRESH", "300"))   # seconds; 120 keeps the free plan under its daily limit

app = FastAPI(title="Hazway SDP Bot")
ORDERFLOW_PROBE = {"source":"Binance USD-M XAUUSDT (separate venue, research only)","status":"disabled","collector_enabled":False,"execution_enabled":False}
TICK_PROBE = {"status":"not started","ticks":0,"distinct_prices":0,"max_delay_ms":None}
async def tick_probe():
    """One short, read-only provider entitlement test. No trade decisions or raw quote redistribution."""
    if not TD_KEY:
        TICK_PROBE["status"]="no API key"; return
    import logging
    log=logging.getLogger("uvicorn.error")
    try:
        import websockets
        from urllib.parse import urlencode
        TICK_PROBE.update(status="connecting",ticks=0,distinct_prices=0)
        url="wss://ws.twelvedata.com/v1/quotes/price?"+urlencode({"apikey":TD_KEY})
        distinct=set()
        async with websockets.connect(url,open_timeout=10,close_timeout=3,ping_interval=15) as ws:
            await ws.send(json.dumps({"action":"subscribe","params":{"symbols":CHART_SYMBOL}}))
            deadline=_time.monotonic()+40
            TICK_PROBE["status"]="awaiting ticks"
            while _time.monotonic()<deadline:
                try: raw=await asyncio.wait_for(ws.recv(),timeout=min(10,max(.1,deadline-_time.monotonic())))
                except asyncio.TimeoutError:
                    if _time.monotonic()<deadline: await ws.send(json.dumps({"action":"heartbeat"}))
                    continue
                e=json.loads(raw)
                if e.get("event")=="subscribe-status":
                    TICK_PROBE["subscription_status"]=str(e.get("status","unknown"))[:30]
                    if e.get("status") in ("error","failed"):
                        TICK_PROBE["status"]="subscription rejected"; break
                if e.get("event")!="price" or e.get("symbol")!=CHART_SYMBOL: continue
                try: px,ts=float(e["price"]),float(e["timestamp"])
                except (KeyError,ValueError,TypeError): continue
                lag=_time.time()-ts
                if not (math.isfinite(px) and px>0 and math.isfinite(ts) and -3<=lag<=15): continue
                distinct.add(px)
                TICK_PROBE["ticks"]+=1
                TICK_PROBE["distinct_prices"]=len(distinct)
                TICK_PROBE["max_delay_ms"]=max(TICK_PROBE["max_delay_ms"] or 0,round(max(0,lag)*1000))
            if TICK_PROBE["ticks"]:
                TICK_PROBE["status"]="tick stream verified"
            elif TICK_PROBE["status"]!="subscription rejected":
                TICK_PROBE["status"]="no fresh ticks in test"
    except Exception as exc:
        TICK_PROBE["status"]="connection failed: "+type(exc).__name__
    finally:
        TICK_PROBE["tested_at"]=now()
        log.info("HAZWAY TICK PROBE %s",json.dumps(TICK_PROBE))


# ── agent status board (what the dashboard shows) ─────────────
AGENTS = {
    "listener": {"name": "SCANNER · FINDS SETUPS", "status": "idle", "last": None, "note": "waiting for TradingView"},
    "analyst":  {"name": "SCORER · RATES SETUPS 0-10",   "status": "idle", "last": None,
                 "note": "rule-based Quant scores setups 0-10"},
    "notifier": {"name": "TELEGRAM · POSTS CALLS","status": "idle" if TG_TOKEN else "off", "last": None,
                 "note": ("ready · group linked" if os.getenv("TELEGRAM_GROUP_ID") else "ready") if TG_TOKEN else "no TELEGRAM_BOT_TOKEN"},
    "risk":     {"name": "RISK GUARD · BLOCKS BAD TRADES",       "status": "idle", "last": None, "note": "max stop 80 pips"},
    "researcher": {"name": "BACKTESTER · RANKS STRATEGIES", "status": "idle", "last": None, "note": "backtesting setups nonstop"},
    "news":     {"name": "NEWS WATCH · FOREX FACTORY + HEADLINES", "status": "idle", "last": None, "note": "reads Forex Factory + gold news every 5 min"},
    "macro":    {"name": "INVERSE WATCH · DOLLAR, YIELDS, JPY, CHF", "status": "idle", "last": None, "note": "dollar, yields, USD/JPY, USD/CHF: momentum + key levels"},
    "atlas":    {"name": "LEVEL MAPPER · SUPPORT + RESISTANCE", "status": "idle", "last": None, "note": "maps day/week highs-lows, opens, round numbers, 4h + daily trend"},
    "etf":      {"name": "ETF FLOWS · GLD + IAU", "status": "idle", "last": None, "note": "GLD + IAU buying or selling pressure, hourly"},
    "health":   {"name": "HEALTH · WATCHDOG", "status": "idle", "last": None, "note": "alerts you if anything stops; nightly backups"},
    "head":     {"name": "HEAD TRADER · FINAL CALL", "status": "idle", "last": None, "note": "weighs every agent's vote: TAKE, WAIT or SKIP"},
    "dappa":    {"name": "DAPPZWAY \u00b7 12H BREAK + RETEST DESK", "status": "idle", "last": None, "note": "Dappa XAU Prime: eight context checks, reads only until switched on"},
    "regime":   {"name": "REGIME DETECTOR · MARKET MODE", "status": "idle", "last": None, "note": "trending, ranging, volatile or quiet"},
    "optimizer":{"name": "OPTIMIZER · VECTORBT SWEEPS", "status": "idle", "last": None, "note": "tests thousands of parameter combos hourly"},
    "structure":{"name": "STRUCTURE · H4 / H1 / M15 / M5", "status": "idle", "last": None, "note": "market structure, BOS and CHoCH on four timeframes"},
    "liquidity":{"name": "LIQUIDITY · POOLS + SWEEPS", "status": "idle", "last": None, "note": "equal highs/lows, session highs/lows, sweeps"},
    "smc":      {"name": "SMC · ORDER BLOCKS + FVGs", "status": "idle", "last": None, "note": "unfilled fair value gaps and order blocks, M15 + H1"},
    "tide":     {"name": "FUND TRACKER · CFTC POSITIONING", "status": "idle", "last": None, "note": "reads the weekly CFTC report on big funds in gold"},
    "vault":    {"name": "VALIDATOR · 1-YEAR CHECK", "status": "idle", "last": None, "note": "checks setups over the last year"},
    "coach":    {"name": "WEEKLY REPORT · SUNDAY RESULTS", "status": "idle", "last": None, "note": "posts results every Sunday 18:00 UK"},
    "manager":  {"name": "TRADE MANAGER · LOOKS AFTER OPEN CALLS", "status": "idle", "last": None, "note": "breakeven, news, macro, opposite-setup and stall warnings"},
    "copy":     {"name": "COPY SCOUT · PROVEN TRADERS", "status": "idle", "last": None, "note": "follows top-ranked gold channels, verifies every call on real prices"},
    "crowd":    {"name": "CROWD · RETAIL POSITIONING", "status": "idle", "last": None, "note": "fades the retail crowd at the extremes (Myfxbook)"},
    "doctor":   {"name": "DOCTOR · FIXES PROBLEMS ITSELF", "status": "idle", "last": None, "note": "restarts frozen agents, refreshes prices, restores backups"},
    "archive":  {"name": "TRADE TRACKER · RESULTS + LEARNING",        "status": "idle", "last": None, "note": "trade journal ready"},
}
EVENTS = deque(maxlen=60)   # task feed for the dashboard
MAX_SL_PIPS = float(os.getenv("MAX_SL_PIPS", "80"))
# TradingView's published webhook senders (tradingview.com/support/solutions/43000529348)
TV_IPS = {"52.89.214.238", "34.212.75.30", "54.218.53.128", "52.32.178.7"}
TV_IP_ONLY = os.getenv("TV_IP_ONLY", "0") == "1"
SEEN = deque(maxlen=200)   # duplicate guard
TV = {"last_alert": None, "from_tradingview": None}

AGENT_LOG = {}   # per agent: its last 15 distinct actions, including routine ones

CHAT = deque(maxlen=150)   # what the agents "say" in the desk's chat room: every feed event plus every council vote

# Dedicated, bounded telemetry of actual evidence consumers, not synthetic animation.
DESK_TRANSFERS = deque(maxlen=240)
_DESK_TRANSFER_SEQ = 0

def record_transfer(sender, recipient, note, kind="analysis_input"):
    global _DESK_TRANSFER_SEQ
    if sender not in AGENTS or recipient not in AGENTS or sender == recipient:
        return
    _DESK_TRANSFER_SEQ += 1
    row = {"id": f"{_time.time_ns()}-{_DESK_TRANSFER_SEQ}", "t": now(), "agent": sender,
           "recipient": recipient, "kind": kind, "status": "ok", "note": str(note)[:200]}
    DESK_TRANSFERS.appendleft(row)
    print(f"DESK_TRANSFER {sender} -> {recipient} [{kind}] {row['note']}", flush=True)
    return row

@app.get("/training",response_class=HTMLResponse)
def training_page():
    return HTMLResponse(hazway_brand.page((HERE / "training_center.html").read_text(),"training"),headers={"Cache-Control":"no-store"})

@app.get("/api/training/city")
def training_city_api(request: Request):
    import training_center as TC
    return _desk_read_response(request,TC.city_view(sys.modules[__name__]))

@app.get("/api/training/status")
def training_status():
    import training_center as TC
    with db() as con:
        TC.schema(con)
        row=con.execute("SELECT day,state FROM training_attempts ORDER BY day DESC LIMIT 1").fetchone()
    return {"latest":dict(row) if row else None,"schedule":"23:30 UK","mode":"paper research only"}

@app.get("/api/training/centre")
def training_centre_api(request: Request):
    import training_center as TC
    return _desk_read_response(request, TC.stored(sys.modules[__name__]))

@app.get("/api/desk/paper-plan/{book}/{record_id}")
def paper_plan_export_api(request: Request, book: str, record_id: str):
    """Owner entitlement before selection or DB access. Strictly a dry-run export."""
    headers={"Cache-Control":"private, no-store","Vary":"Cookie","X-Content-Type-Options":"nosniff"}
    if not broker_authorized(request) or not broker_display_enabled():
        return JSONResponse({"detail":"Owner plan access required"},status_code=403,headers=headers)
    try:
        from scanner.plan_export import record_id as parse_id, preview
        from contextlib import closing
        identity=parse_id(record_id)
        if book not in ("signal","auto") or identity is None:
            return JSONResponse({"detail":"Invalid record selection"},status_code=400,headers=headers)
        with closing(db()) as con:
            con.execute("PRAGMA query_only=ON")
            con.execute("BEGIN")
            code,payload=preview(con,book,identity,now=_time.time(),
                be80_enabled=os.getenv("HAZWAY_BE80","0")=="1",paper_mode=SIGNAL_MODE=="paper")
    except Exception:
        return JSONResponse({"state":"unknown","plan":None,"activation":False,"reason":"read_only_export_unavailable"},status_code=409,headers=headers)
    if code==200:
        headers["Content-Disposition"]=f'attachment; filename="hazway-{book}-paper-plan-{identity}.json"'
    return JSONResponse(payload,status_code=code,headers=headers)

@app.get("/api/desk/readiness")
def readiness_api(request: Request):
    import training_center as TC
    return _desk_read_response(request, TC.readiness(sys.modules[__name__]))

@app.get("/api/desk/intelligence")
def intelligence_api(request: Request):
    import trading_intelligence as TI
    return _desk_read_response(request, TI.status(sys.modules[__name__]))

@app.get("/api/desk/intelligence/study")
def intelligence_study_api(request: Request):
    import trading_intelligence as TI
    return _desk_read_response(request, TI.study(sys.modules[__name__]))

@app.get("/api/desk/tracking")
def tracking_api():
    from signal_tracking import summary
    with db() as con:
        result=summary(con)
        from scanner.target_study import report as target_report
        try:
            research=target_report(con)
            result["prospective_target_study"]={k:v for k,v in research.items() if k not in ("groups","hold_groups")}
            if isinstance(research.get("entry_timing"),dict):
                result["prospective_target_study"]["entry_timing"]={k:v for k,v in research["entry_timing"].items() if k!="groups"}
            if isinstance(research.get("stop_path_study"),dict):
                result["prospective_target_study"]["stop_path_study"]={k:v for k,v in research["stop_path_study"].items() if k!="groups"}
        except Exception:
            result["prospective_target_study"]={"state":"unavailable","activation":False}
    from scanner.gold_candidate_challenge import report as candidate_report
    challenge=candidate_report(db)
    result["candidate_challenge"]={k:v for k,v in challenge.items() if k!="strategies"}
    from scanner.gold_candidate_coverage import report as coverage_report
    result["candidate_coverage"]={k:v for k,v in coverage_report(db).items() if k!="strategies"}
    from scanner.gold_candidate_registry import catalog as candidate_catalog
    result["candidate_registry"]=candidate_catalog(db)
    result["telegram_connection"]=dict(TG_HEALTH)
    return JSONResponse(result,headers={"Cache-Control":"no-store"})

@app.get("/api/desk/candidates")
def candidate_registry_api():
    from scanner.gold_candidate_registry import catalog
    return JSONResponse(catalog(db),headers={"Cache-Control":"no-store"})

@app.post("/api/desk/candidates/review")
async def candidate_registry_review(request: Request):
    from broker_access import valid_origin
    from scanner.gold_candidate_registry import approve
    if not broker_authorized(request):raise HTTPException(401,"Sign in as owner")
    origin=request.headers.get("origin")
    if (origin and origin!="null" and not valid_origin(origin)) or request.headers.get("x-hazway-request")!="1" or request.headers.get("sec-fetch-site") in ("cross-site","same-site"):raise HTTPException(403,"Open Hazway directly")
    if SIGNAL_MODE!="paper":raise HTTPException(403,"Paper review only")
    data=await request.json()
    if not isinstance(data,dict) or data.get("confirm")!="paper-forward-review" or not approve(db,data.get("id")):raise HTTPException(400,"Exact current candidate and explicit review required")
    return {"ok":True,"activation":False,"scope":"Owner approved for paper forward review only"}

@app.get("/api/desk/target-study")
def target_study_api():
    """Aggregate versioned research outcomes, no raw candidate geometry or execution."""
    from scanner.target_study import report
    try:
        with db() as con:
            con.execute("PRAGMA query_only=ON")
            out=report(con)
    except Exception:
        out={"state":"unavailable","activation":False}
    return JSONResponse(out,headers={"Cache-Control":"no-store"})

@app.get("/api/desk/latency")
def desk_latency():
    from oanda_shadow import pair_summary
    try:
        with db() as con:
            con.execute("PRAGMA query_only=ON")
            paired=pair_summary(con,_time.time())
    except Exception:
        paired={"state":"unavailable"}
    return {"server_time": now(), "scanner": agents.SCAN_TIMING,
            "stream_validation": STREAM.shadow_report(), "oanda_sampled_candles": BROKER.sample_shadow.report(), "stream_detector": agents.STREAM_SCAN,"oanda_pair_history":paired,
            "independent_broker": broker_public_status(),
            "publication_policy": ("Confirmed REST candles; Strategy Direct mandatory strategy and independent safety checks; council/score advisory"
                                   if SD.enabled(SIGNAL_MODE) else "Confirmed REST candles; configured non-direct approval and safety checks")}

@app.get("/api/desk/broker-feed")
def broker_feed_status():
    from agent_market_data import public_status
    return JSONResponse({"server_time": now(), "broker": broker_public_status(),
                         "primary": STREAM.shadow_report(),"agent_observation":public_status()},headers={"Cache-Control":"no-store"})

def record_city_event(kind,sig,**details):
    # Visualization failures must never interrupt the decision or notification path.
    try:
        import city_trade_events
        return city_trade_events.publish(kind,sig,SIGNAL_MODE,**details)
    except Exception as exc:
        print("HAZWAY_CITY_EVENT_ERROR",type(exc).__name__,flush=True)
        return None

def city_event_snapshot():
    import city_trade_events
    return city_trade_events.snapshot()

@app.get("/api/desk/transfers")
def desk_transfers(request: Request):
    # Same chat/events as the dashboard, without loading the heavier full state.
    out = {"server_time": now(), "transfers": list(DESK_TRANSFERS),
           "chat": list(CHAT)[:80], "events": list(EVENTS), "city_trade_events":city_event_snapshot(),
           "retention": "last 240 explicit transfers; same desk chat and event windows as /api/state"}
    return _desk_read_response(request, out)

@app.get("/api/desk/terminal")
def desk_terminal(request: Request):
    # Light workstation snapshot: only existing worker evidence, no new market requests.
    keys=("structure","liquidity","smc","atlas","macro","etf","tide","crowd","regime","dappa","strong_review","execution_review","timeframe_review","structure_gate")
    out = {"server_time":now(),"build":BUILD,"agents":{k:dict(v) for k,v in AGENTS.items()},
        "intel":{k:agents.INTEL[k] for k in keys if k in agents.INTEL},
        "agent_log":{k:list(v)[:4] for k,v in AGENT_LOG.items()},
        "scanner_status":dict(agents.SCAN_TIMING["last"]) if agents.SCAN_TIMING.get("last") else None,
        "councils":list(agents.COUNCILS)[:1],"leaderboard":_leaderboard(),
        "market":dict(zip(("open","note"),agents.market_status()))}
    return _desk_read_response(request, out)

def mark(agent, status, note, feed=True, chat=False, recipient=None):
    AGENTS[agent].update(status=status, note=note[:160], last=now())
    log = AGENT_LOG.setdefault(agent, deque(maxlen=15))
    if log and log[0]["note"] == note[:220]:
        log[0].update(t=now(), status=status, n=log[0].get("n", 1) + 1)   # same action again: just bump the time
    else:
        log.appendleft({"t": now(), "status": status, "note": note[:220], "n": 1})
    # Recipient is explicit only when a real downstream consumer is known.
    route = {"recipient": recipient, "kind": "council_evidence"} if recipient in AGENTS and recipient != agent else {}
    transfer = record_transfer(agent, recipient, note, "council_evidence") if route else None
    event_id = transfer["id"] if transfer else f"activity-{_time.time_ns()}"
    stamp = transfer["t"] if transfer else now()
    if feed:
        EVENTS.appendleft({"id": event_id, "t": stamp, "agent": agent, "status": status, "note": note[:160], **route})
    if feed or chat:
        CHAT.appendleft({"id": event_id, "t": stamp, "agent": agent, "status": status, "note": note[:200], **route})

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

# ── storage ───────────────────────────────────────────────────
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

with db() as con:
    con.execute("""CREATE TABLE IF NOT EXISTS signals(
        id INTEGER PRIMARY KEY AUTOINCREMENT, received TEXT, symbol TEXT, tf TEXT, side TEXT,
        entry REAL, sl REAL, tp1 REAL, tp2 REAL, risk_pips REAL, setup TEXT,
        score INTEGER, verdict TEXT, review TEXT, raw TEXT)""")
    con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
    con.execute("""CREATE TABLE IF NOT EXISTS research(
        id INTEGER PRIMARY KEY AUTOINCREMENT, date_tested TEXT, strategy TEXT, settings TEXT, source TEXT,
        market TEXT, sharpe_is REAL, sharpe_oos REAL, return_oos REAL, maxdd_oos REAL, trades INTEGER, verdict TEXT)""")
    import research_inbox as RI
    RI.schema(con)
    cols = {r[1] for r in con.execute("PRAGMA table_info(signals)")}
    if "status" not in cols: con.execute("ALTER TABLE signals ADD COLUMN status TEXT DEFAULT 'OPEN'")
    if "tg_msg_id" not in cols: con.execute("ALTER TABLE signals ADD COLUMN tg_msg_id INTEGER")
    if "upd_bar" not in cols: con.execute("ALTER TABLE signals ADD COLUMN upd_bar INTEGER")
    if "tracking_version" not in cols: con.execute("ALTER TABLE signals ADD COLUMN tracking_version TEXT")
    if "tracking_state" not in cols: con.execute("ALTER TABLE signals ADD COLUMN tracking_state TEXT")
    if "tg_private_id" not in cols: con.execute("ALTER TABLE signals ADD COLUMN tg_private_id INTEGER")
    if "be80_bar" not in cols: con.execute("ALTER TABLE signals ADD COLUMN be80_bar INTEGER")
    if "r_out" not in cols: con.execute("ALTER TABLE signals ADD COLUMN r_out REAL")
    con.execute("""CREATE TABLE IF NOT EXISTS paper_pending(case_id TEXT PRIMARY KEY, created REAL, ca INTEGER, sig TEXT,
        state TEXT DEFAULT 'pending', reason TEXT)""")

def recent(n=20):
    with db() as con:
        return [dict(r) for r in con.execute("SELECT * FROM signals ORDER BY id DESC LIMIT ?", (n,))]

# ── Rule-based analyst ─────────────────────────────────────
def quant_review(score, parts):
    """Keep the established Quant verdict thresholds; no external AI request."""
    return {"score": score, "verdict": "TAKE" if score >= 7 else "CAUTION",
            "review": "QUANT: " + ", ".join(f"{k} {v:+g}" for k, v in parts.items())}


def validate_signal(sig):
    """Validate the price geometry and recompute risk using the configured pip size."""
    if sig["side"] not in ("BUY", "SELL") or sig["symbol"] != "XAUUSD":
        raise ValueError("expected an XAUUSD BUY or SELL")
    entry, sl, tp1, tp2, risk = (float(sig[k]) for k in ("entry", "sl", "tp1", "tp2", "risk_pips"))
    if not all(math.isfinite(v) and v > 0 for v in (entry, sl, tp1, tp2, risk)):
        raise ValueError("invalid price or risk")
    if not (sl < entry < tp1 < tp2 if sig["side"] == "BUY" else tp2 < tp1 < entry < sl):
        raise ValueError("invalid stop or target direction")
    actual = round(abs(entry - sl) / PIP, 6)
    if abs(actual - risk) > 0.11:
        raise ValueError("risk does not match stop distance")
    sig.update(entry=entry, sl=sl, tp1=tp1, tp2=tp2, risk_pips=actual)


def webhook_review(sig):
    """Apply the existing Risk Guard and Quant to fresh spot candles only."""
    st = agents.get_settings(sys.modules[__name__])
    stamp = float(sig.get("time") or 0)
    if stamp > 1e12:  # Pine sends time_close in milliseconds
        stamp /= 1000
    age = _time.time() - stamp
    if not math.isfinite(age) or not -5 <= age <= 300:
        return None, "missing, future or stale signal timestamp"
    sig["time"] = int(stamp)
    block = agents.hedge(sys.modules[__name__], sig, st)
    if block:
        return None, block
    cache = agents.LAST
    if (cache.get("source")!="spot" and not TD_KEY) or cache.get("err") or _time.time() - cache.get("at", 0) > 600:
        return None, "fresh spot market data unavailable"
    candles = [c for c in (cache.get("c") or []) if c["time"] + 300 <= stamp]
    if len(candles) < 60 or stamp - (candles[-1]["time"] + 300) > 600:
        return None, "insufficient fresh closed spot candles"
    score, parts = agents.quant_score(sig, candles, None)
    if score < st["min_score"]:
        return None, f"Quant score {score}/10 below minimum {st['min_score']}"
    return quant_review(score, parts), None


# ── Telegram: private admin alert + public signals group ──────
TG_GROUP        = os.getenv("TELEGRAM_GROUP_ID", "")          # e.g. -1001234567890
GROUP_NAME      = os.getenv("GROUP_NAME", "HAZWAY GOLD SIGNALS VIP")
GROUP_SKIP      = {v.strip().upper() for v in os.getenv("GROUP_SKIP_VERDICTS", "SKIP").split(",") if v.strip()}
GROUP_SHOW_AI   = os.getenv("GROUP_SHOW_AI", "1") == "1"
PIP             = float(os.getenv("PIP_SIZE", "0.10"))
TG_API          = os.getenv("TELEGRAM_API", "https://api.telegram.org")
ZONE_PCT        = float(os.getenv("ENTRY_ZONE_PCT", "0.25"))   # entry zone = 25% of the stop distance, toward the stop

def entry_zone(sig):
    e, w = float(sig["entry"]), abs(float(sig["entry"]) - float(sig["sl"])) * ZONE_PCT
    return (e - w, e) if sig["side"] == "BUY" else (e, e + w)

TG_HEALTH = {"down_since": None, "last_ok": None, "fails": 0,
             "last_delivery_ok": None, "delivery_state": "unverified",
             "last_delivery_error": None, "recoveries": 0}
TG_RECOVERY_WAKE = asyncio.Event()
OUTBOX = deque(maxlen=50)   # Only definite pre-send failures of nonurgent messages.

async def tg_send(chat, text, reply_to=None, _queue=True, urgent=False, preflight=None, on_attempt=None):
    """Doctor-managed recovery. Recheck live entry gates before every attempt."""
    from telegram_recovery import recover_send
    safe_errors=(httpx.ConnectError,httpx.ConnectTimeout,httpx.PoolTimeout)
    delays=(0.5,1,2) if urgent else (2,5,10,20,30,45)
    if urgent: _queue=False
    def failed(exc,attempt,retrying):
        safe=isinstance(exc,safe_errors)
        TG_HEALTH["fails"]+=1
        if isinstance(exc,(httpx.TransportError,httpx.TimeoutException)):
            TG_HEALTH["down_since"]=TG_HEALTH["down_since"] or now()
        TG_HEALTH.update(delivery_state="retrying connection" if retrying else
                         "connection failed before send" if safe else "delivery failed or uncertain",
                         last_delivery_error=type(exc).__name__)
        TG_RECOVERY_WAKE.set()
        record_transfer("notifier","doctor",f"Telegram delivery attempt {attempt}: {type(exc).__name__}; "+("safe retry" if retrying else "no automatic replay"),"delivery_fault")
        print("DOCTOR_TELEGRAM_FAULT",json.dumps({"attempt":attempt,"error_type":type(exc).__name__,"safe_retry":retrying}),flush=True)
    def recovered(attempt):
        TG_HEALTH["recoveries"]+=1
        note=f"Telegram delivery recovered automatically on attempt {attempt}"
        DOCTOR["fixes"].appendleft({"t":now(),"note":note})
        mark("doctor","ok",note)
        record_transfer("doctor","notifier",note,"delivery_recovery")
        print("DOCTOR_TELEGRAM_RECOVERY",json.dumps({"attempt":attempt,"state":"telegram accepted"}),flush=True)
    try:
        mid=await recover_send(lambda:_tg_send_once(chat,text,reply_to),
            safe_errors=safe_errors,delays=delays,preflight=preflight,on_attempt=on_attempt,
            on_failure=failed,on_recovery=recovered)
    except safe_errors:
        if _queue:
            OUTBOX.append({"t":now(),"chat":chat,"text":text,"reply_to":reply_to})
            mark("notifier","failed","Telegram connection unavailable; nonurgent message queued for Doctor")
        raise
    TG_HEALTH.update(down_since=None,last_ok=now(),fails=0,last_delivery_ok=now(),
                     delivery_state="telegram accepted",last_delivery_error=None)
    return mid

async def _tg_send_once(chat, text, reply_to=None):
    global TG_GROUP
    body = {"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_to:
        body["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(f"{TG_API}/bot{TG_TOKEN}/sendMessage", json=body)
        j = r.json()
        new_id = (j.get("parameters") or {}).get("migrate_to_chat_id")
        if not j.get("ok") and new_id:          # group was upgraded to a supergroup: follow it
            if str(chat) == str(TG_GROUP):
                TG_GROUP = str(new_id)
                mark("notifier", "ok", f"group upgraded: new id {new_id} (update TELEGRAM_GROUP_ID)")
            body["chat_id"] = new_id
            r = await c.post(f"{TG_API}/bot{TG_TOKEN}/sendMessage", json=body)
            j = r.json()
    if not j.get("ok"):
        raise RuntimeError(j.get("description", "telegram error"))
    return j["result"]["message_id"]

def fmt(x):
    return f"{float(x):.2f}"

FX = {"at": 0, "v": 1.27}

def gbpusd():
    """GBP/USD, refreshed hourly from OANDA; falls back to the last known rate."""
    if _time.time() - FX["at"] > 3600:
        FX["at"] = _time.time()
        try:
            import oanda_data as OD
            FX["v"] = OD.candles("GBP_USD", 1440, _time.time() - 7 * 86400, _time.time())[-1]["close"]
        except Exception:
            pass
    return FX["v"]

def rating_lines(sig):
    n = sig.get("rating")
    if not n: return []
    from trade_rating import label
    dot = "🟢" if n >= 7 else "🟡" if n >= 5 else "🟠"
    return ["", f"{dot} <b>Trade strength: {n}/10</b> · {label(n)}"]

def signal_exit_lines(sig, *, html=False):
    """Describe stored target geometry and only enabled stop management."""
    from signal_tracking import be80_on
    plan=sig.get("paper_v2") or {}
    mode=plan.get("exit")
    single=mode in ("single","eod") and sig["tp1"]==sig["tp2"]
    def target(label,price):
        return f"<b>{label}:</b> <code>{fmt(price)}</code>" if html else f"{label} {fmt(price)}"
    if single:
        lines=[target("TP (full)",sig["tp2"])]
        if mode=="eod":lines.append("Timed exit: 21:00 UTC rule.")
    else:
        lines=[target("TP1",sig["tp1"]),target("TP2",sig["tp2"]),"After TP1: stop to entry."]
    if be80_on():lines.append("At +80 pips: stop to entry.")
    return lines

def group_msg(sig, ai, sid=None):
    """One compact alert; full analysis stays on the dashboard."""
    from html import escape
    buy = sig["side"] == "BUY"
    tf = {"1":"1m","5":"5m","15":"15m","60":"1h","240":"4h"}.get(str(sig["tf"]),str(sig["tf"])+"m")
    lo, hi = entry_zone(sig)
    w = sig.get("why") or {}
    ref = f" · #{sid}" if sid is not None else ""
    lines = [f"{'🟢 BUY' if buy else '🔴 SELL'} <b>{escape(str(sig['symbol']))}</b> · {escape(tf)}{ref}",
             *rating_lines(sig),
             "", f"<b>Entry:</b> <code>{fmt(lo)}–{fmt(hi)}</code>",
             f"<b>SL:</b> <code>{fmt(sig['sl'])}</code>",
             *signal_exit_lines(sig,html=True)]
    risk = sig.get("risk_pct")
    if risk is not None:
        lines.append(f"Risk: {float(risk):g}%")
    top = (w.get("for") or [])[:1]
    if top:
        lines.extend(["", "Reason: "+escape(str(top[0])[:100])])
    elif w.get("strategy"):
        lines.extend(["", "Setup: "+escape(str(w["strategy"])[:100])])
    if w.get("against"):
        lines.append("Caution: "+escape(str(w["against"][0])[:100]))
    if sig.get("strategy_direct",{}).get("verified") and SIGNAL_MODE=="paper":
        lines.extend(["", "<b>Strategy:</b> "+escape(str(sig.get("strat"))), "<b>Mandatory confirmations:</b> "+str(len(sig["strategy_direct"]["satisfied"]))+"/"+str(len(sig["strategy_direct"]["required"]))])
        lines.extend("• "+escape(str(x)) for x in sig["strategy_direct"]["satisfied"])
        mtf=sig["strategy_direct"].get("timeframe_review")
        if mtf:
            gate=sig["strategy_direct"].get("structure_gate") or {}
            prefix="Market structure: PASSED · " if gate.get("state")=="passed" else "MTF advisory: "
            lines.append(prefix+str(mtf["aligned"])+"/4 aligned · "+escape(" / ".join(mtf[k]["direction"] for k in ("4h_direction","1h_structure","15m_setup","5m_entry"))))
    q=sig.get("quality_policy") or {}
    if q.get("state")=="passed":
        lines.extend([f"Stop distance: {sig['risk_pips']:g} pips · R:R {q['rr1']:g} / {q['rr2']:g}","Stop basis: "+escape(q["reason"])])
    return "\n".join(lines)

def details_msg(sig, ai):
    """Posted as a reply under the call, for anyone who wants the full reasoning."""
    w = sig.get("why") or {}; lines = ["Here's why I'm in this one:"]
    if w.get("strategy"): lines += [f"The setup is {w['strategy']}" + (f". {w['how']}" if w.get("how") else ".")]
    for x in (w.get("for") or [])[:5]: lines.append(f"✅ {x}")
    if w.get("level"): lines.append(f"📍 Nearest {w['level']}")
    for x in (w.get("against") or [])[:2]: lines.append(f"⚠️ {x}")
    if w.get("stats"): lines.append(f"📊 {w['stats'].replace('Backtest, last 60 days:', 'Over the last 60 days this setup did')}")
    if w.get("mc"): lines.append(f"🎲 {w['mc']}")
    dist = abs(float(sig["entry"]) - float(sig["sl"]))
    if dist > 0:
        rp = float(sig.get("risk_pct") or 1); fx = FX["v"]; lot = lambda bal: max(0.01, round(bal * rp / 100 * fx / (dist * 100), 2))
        lines.append(f"📐 {rp:g}% risk: £1k {lot(1000)} · £5k {lot(5000)} · £10k {lot(10000)} · £25k {lot(25000)} lots")
    co = sig.get("council") or {}
    if co:
        n_for, n_against = len(co.get("for", [])), len(co.get("against", []))
        lines.append(f"🧠 The team's {co['support']}% behind it ({n_for} for, {n_against} against), and the market's {str(co.get('regime') or 'mixed').lower()} right now.")
    elif ai.get("score") is not None: lines.append(f"Quant score {ai['score']}/10")
    if not w and ai.get("review"): lines.append(ai["review"])
    return "\n".join(lines)

def admin_msg(sig, ai, posted):
    arrow = "🟢 BUY" if sig["side"] == "BUY" else "🔴 SELL"
    return (f"<b>{arrow} {sig['symbol']} · {sig['tf']}m</b>\n"
            f"Entry <code>{sig['entry']}</code> · zone <code>{fmt(entry_zone(sig)[0])}–{fmt(entry_zone(sig)[1])}</code>\nSL <code>{sig['sl']}</code> ({sig['risk_pips']} pips)\n"
            f"{chr(10).join(signal_exit_lines(sig,html=True))}\n\n"
            f"{''.join(x + chr(10) for x in rating_lines(sig)[1:])}"
            f"🤖 <b>{ai.get('verdict')}</b> · score {ai.get('score') if ai.get('score') is not None else 'unavailable'}/10\n{ai.get('review')}\n\n"
            f"Group: {posted}\n<i>Hazway SDP Bot</i>")

def published_alert_timing(sid, stamp, quote):
    from strong_policy import published_timing_block
    with db() as con:
        row=con.execute("SELECT status,received,raw FROM signals WHERE id=?",(sid,)).fetchone()
    return published_timing_block(dict(row) if row else None, agents.LAST.get("c1") or [],stamp,quote,ZONE_PCT)


async def timed_signal_send(sig, sid, channel, chat, message):
    from desk_accountability import calendar_block
    from desk_forward import delivery
    age=None; quote_age=None
    began=_time.monotonic()
    state="failed or unacknowledged"
    def preflight():
        nonlocal age,quote_age,state
        q=shared_quote()
        stamp=_time.time()
        timing,age=published_alert_timing(sid,stamp,q)
        quote_age=q.get("age_s") if q.get("streaming") else None
        block=calendar_block(agents.NEWS,stamp) or timing
        if agents.LAST.get("source")!="spot" or not agents.market_status()[0]:
            block="live spot market unavailable"
        if block:
            state="held before delivery: "+block
            raise RuntimeError(state)
    try:
        result=await tg_send(chat,message,urgent=True,preflight=preflight)
        state="Telegram acknowledged"
        return result
    finally:
        try:
            with db() as con:
                delivery(con,sid,channel,state,age,quote_age,round((_time.monotonic()-began)*1000,1))
        except Exception as e:
            mark("archive","failed","delivery metrics: "+str(e)[:90],feed=False)

async def push_signal(sig,ai,sid):
    import hazway_push as P
    from desk_accountability import calendar_block
    def preflight():
        stamp=_time.time()
        timing,_=published_alert_timing(sid,stamp,shared_quote())
        block=calendar_block(agents.NEWS,stamp) or timing
        if agents.LAST.get("source")!="spot" or not agents.market_status()[0] or block:
            raise RuntimeError("entry no longer valid")
    lo,hi=entry_zone(sig)
    title=("PAPER · " if SIGNAL_MODE!="live" else "")+f"XAUUSD {sig['side']} #{sid}"
    body=" | ".join([f"Entry {fmt(lo)}–{fmt(hi)}",f"SL {fmt(sig['sl'])}",*signal_exit_lines(sig)])+(f" | Strength {sig['rating']}/10" if sig.get("rating") else "")
    return await P.publish(db,f"signal:{sid}:entry",title,body,preflight=preflight,ttl=30)

async def send_signal_chart(sig, sid):
    """Picture of the call, replying under whichever alerts were actually delivered. Never blocks the text alert."""
    if not TG_TOKEN: return
    try:
        with db() as con:
            row = con.execute("SELECT tg_msg_id, tg_private_id FROM signals WHERE id=?", (sid,)).fetchone()
        targets = [(chat, mid) for chat, mid in ((TG_GROUP, row["tg_msg_id"]), (TG_CHAT, row["tg_private_id"])) if chat and mid] if row else []
        if not targets: return
        import signal_chart, httpx
        png = await asyncio.to_thread(signal_chart.render, sig, list(agents.LAST.get("c") or []))
        if not png: return
        async with httpx.AsyncClient(timeout=20) as c:
            for chat, mid in targets:
                r = await c.post(f"{TG_API}/bot{TG_TOKEN}/sendPhoto", data={"chat_id": str(chat), "reply_to_message_id": str(mid)},
                                 files={"photo": (f"hazway-{sid}.png", png, "image/png")})
                if r.status_code != 200:
                    mark("notifier", "failed", f"chart picture for #{sid} not accepted ({r.status_code})", feed=False)
    except Exception as exc:
        print("HAZWAY_CHART_ERROR", type(exc).__name__, flush=True)

def league_line(sig):
    try:
        import competition
        with db() as con: return competition.line(con, sig)
    except Exception:
        return ""

@app.get("/api/competition")
def api_competition(book: str = "auto"):
    if book == "gold":
        import competition
        with db() as con: return JSONResponse({"rows": competition.standings(con)})
    import mainframe
    return JSONResponse({"rows": mainframe.league(sys.modules[__name__])}, headers={"Cache-Control": "no-store"})

@app.get("/competition")
def competition_page():
    return HTMLResponse((Path(__file__).parent / "competition.html").read_text())

@app.get("/api/review")
def api_review(book: str = "auto"):
    import review
    if book == "gold":
        with db() as con: return JSONResponse(review.build(con))
    import mainframe
    return JSONResponse(mainframe.review(sys.modules[__name__]), headers={"Cache-Control": "no-store"})

@app.get("/review")
def review_page():
    return HTMLResponse((Path(__file__).parent / "review.html").read_text())

async def notify(sig: dict, ai: dict, sid: int):
    # Independent attempts: a Telegram outage must not block phone push.
    results=await asyncio.gather(_telegram_notify(sig,ai,sid),push_signal(sig,ai,sid),return_exceptions=True)
    for channel,result in zip(("Telegram","Web Push"),results):
        if isinstance(result,Exception):
            print("HAZWAY_NOTIFICATION_ERROR",json.dumps({"channel":channel,"signal":sid,"error":type(result).__name__}),flush=True)
    await send_signal_chart(sig, sid)

async def _telegram_notify(sig: dict, ai: dict, sid: int):
    if not TG_TOKEN:
        mark("notifier", "idle", f"would post {sig['side']} @ {sig['entry']} (add TELEGRAM_BOT_TOKEN to go live)")
        return
    posted = "not configured"
    spot_ok = agents.LAST.get("source")=="spot" and not agents.LAST.get("err") and agents.LAST.get("c") is not None
    if SIGNAL_MODE != "live":
        # Paper mode: the call is logged and tracked in the paper ledger and sent to you
        # privately; nothing goes to the group until HAZWAY_SIGNAL_MODE=live is set.
        paper_group=os.getenv("HAZWAY_PAPER_GROUP_ALERTS","0")=="1"
        mark("notifier","ok",f"PAPER call #{sid} logged · group alerts "+("enabled" if paper_group else "disabled"))
        paper_title="🧪 <b>STRATEGY DIRECT — PAPER SIGNAL</b>\n" if sig.get("strategy_direct",{}).get("verified") else "🧪 <b>PAPER SIGNAL — NOT A LIVE TRADE</b>\n"
        if paper_group and TG_GROUP:
            try:
                mid=await timed_signal_send(sig,sid,"group",TG_GROUP,paper_title+group_msg(sig,ai,sid)+league_line(sig))
                with db() as con:
                    con.execute("UPDATE signals SET tg_msg_id=? WHERE id=?",(mid,sid))
                mark("notifier","ok",f"paper group alert #{sid} accepted")
            except Exception as e:
                mark("notifier","failed",f"paper group alert failed: {type(e).__name__}")
        if TG_CHAT and str(TG_CHAT)!=str(TG_GROUP):
            try:
                pid=await timed_signal_send(sig,sid,"private",TG_CHAT,paper_title+group_msg(sig,ai,sid)+league_line(sig))
                with db() as con:
                    con.execute("UPDATE signals SET tg_private_id=? WHERE id=?",(pid,sid))
            except Exception as e:
                mark("notifier","failed",f"paper alert failed: {type(e).__name__}")
        return
    if TG_GROUP and not spot_ok and not sig.get("tv"):
        # Yahoo gives gold FUTURES prices, ~10 min late: levels can sit $10-30 away from members' XAUUSD charts
        mark("notifier", "failed", f"held back {sig['side']} @ {sig['entry']}: not on real-time spot prices yet (check the OANDA connection)")
        return
    if TG_GROUP:
        if (ai.get("verdict") or "").upper() in GROUP_SKIP:
            posted = f"held back (Quant said {ai.get('verdict')})"
            mark("notifier", "ok", f"held back from group: Quant {ai.get('verdict')}")
        else:
            try:
                mid = await timed_signal_send(sig,sid,"group",TG_GROUP,group_msg(sig,ai,sid))
                with db() as con:
                    con.execute("UPDATE signals SET tg_msg_id=? WHERE id=?", (mid, sid))
                posted = "posted ✅"
                mark("notifier", "ok", f"posted {sig['side']} to {GROUP_NAME.title()}")
            except Exception as e:
                posted = f"FAILED: {e}"
                mark("notifier", "failed", f"group post failed: {e}")
    if TG_CHAT and str(TG_CHAT) != str(TG_GROUP):
        try:
            await timed_signal_send(sig,sid,"private",TG_CHAT,group_msg(sig,ai,sid)+"\nGroup: "+("posted" if posted.startswith("posted") else "not posted"))
            if not TG_GROUP: mark("notifier", "ok", f"sent {sig['side']} {sig['symbol']} to you")
        except Exception as e:
            mark("notifier", "failed", f"private alert failed: {e}")

# ── pipeline ──────────────────────────────────────────────────
async def publish_strategy_candidate(candidate, st):
    """Only the authoritative internal scanner calls this. Verify again before granting the capability."""
    if not SD.enabled(SIGNAL_MODE):
        return False
    import strategies as SG
    sig={**candidate,"symbol":"XAUUSD","setup":f"STRATEGY DIRECT · {candidate['strat']}"}
    sig["why"]={"strategy":candidate["strat"],"how":SG.describe(candidate["strat"])}
    try:
        if agents.LAST.get("source")!="spot":
            SD.record(sys.modules[__name__],sig,"rejected","live spot market unavailable")
            return False
        proof=await asyncio.to_thread(SD.verify,candidate,SG.LINEUP,st.get("by_session") or {},
            st.get("entry_mode") or {},st.get("dropped") or {},list(agents.LAST.get("c1") or []),
            _time.time(),SG.signals,SG.session_of)
        sig["strategy_direct"]=proof
        if not proof["verified"]:
            SD.record(sys.modules[__name__],sig,"rejected",proof["reason"])
            return False
        # Structure is computed from the same confirmed snapshot inside the
        # common publication boundary after final SL/TP geometry is known.
        return await process(sig,json.dumps(sig),_direct_token=SD.TOKEN)
    except Exception as exc:
        SD.record(sys.modules[__name__],sig,"error",type(exc).__name__)
        return False

def daily_loss_block(side=None):
    """Reason to hold new calls if today's closed calls (UK day) have reached the daily loss limit."""
    import city_desk
    with db() as con:
        cols={r[1] for r in con.execute("PRAGMA table_info(signals)")}
        upd="upd_bar" if "upd_bar" in cols else "NULL AS upd_bar"
        rout="r_out" if "r_out" in cols else "NULL AS r_out"
        rows=[dict(r) for r in con.execute(f"SELECT id,received,status,setup,{upd},{rout} FROM signals WHERE status IN ('TP2','BE','BE0','SL','EOD')")]
    r=city_desk.risk(rows,dt.datetime.now(dt.timezone.utc))
    if r["today_r"] <= -r["limit_r"]:
        return f"daily loss limit: {r['today_r']:+g}R today (limit -{r['limit_r']:g}R), no new calls until midnight UK"
    if r["week_r"] <= -r["week_limit_r"]:
        return f"weekly loss limit: {r['week_r']:+g}R this week (limit -{r['week_limit_r']:g}R), no new calls until Monday UK"
    if side:
        with db() as con:
            row=con.execute("SELECT id FROM signals WHERE status IN ('OPEN','TP1') AND side=? LIMIT 1",(side,)).fetchone()
        if row:
            return f"one open trade per direction: {side} call #{row['id']} is still open"
    cap=city_desk.open_cap()
    with db() as con:
        n=con.execute("SELECT COUNT(*) FROM signals WHERE status IN ('OPEN','TP1')").fetchone()[0]
    if cap>0 and n>=cap:
        return f"open trade limit: {n} already open (max {cap}), waiting for one to close"
    return None

def queue_pending(sig):
    """Hold a limit-order entry until price pulls back to it. Nothing is logged as a trade until it fills."""
    from strong_policy import confirmed_at
    key=SD.case_key(sig)
    with db() as con:
        if con.execute("SELECT 1 FROM paper_pending WHERE case_id=?",(key,)).fetchone(): return True
        con.execute("INSERT INTO paper_pending(case_id,created,ca,sig) VALUES(?,?,?,?)",(key,_time.time(),confirmed_at(sig),json.dumps(sig)))
    SD.record(sys.modules[__name__],sig,"pending",reason="waiting for pullback to limit price")
    mark("archive","ok",f"limit order waiting: {sig['side']} {sig['symbol']} @ {sig['entry']} ({sig.get('strat')})")
    return True

def _skip_pending(con,key,sig,reason):
    con.execute("UPDATE paper_pending SET state='cancelled',reason=? WHERE case_id=?",(reason,key))
    try:
        import skipped
        skipped.reason(con,sig,reason)
    except Exception: pass

async def resolve_pending(minutes,stamp):
    import paper_v2 as V2
    from strong_policy import closed_minutes
    with db() as con:
        waiting=[dict(r) for r in con.execute("SELECT * FROM paper_pending WHERE state='pending'")]
    if not waiting: return
    closed=closed_minutes(minutes,stamp)
    for w in waiting:
        sig=json.loads(w["sig"]); ca=int(w["ca"])
        verdict,info=V2.scan_fill(closed,sig,ca,now=stamp)
        if verdict=="data_gap":
            issue=f"limit fill unverified: missing confirmed MID minute {info}"
            expired=stamp>ca+V2.PULLBACK_WINDOW+180
            with db() as con:
                con.execute("UPDATE paper_pending SET state=?,reason=? WHERE case_id=? AND state='pending'",
                            ("unresolved" if expired else "pending",issue,w["case_id"]))
            if expired:
                SD.record(sys.modules[__name__],sig,"unresolved",reason=issue)
                mark("archive","ok",f"limit order unresolved: {sig.get('strat')} · {issue}",feed=False)
            continue
        if verdict=="waiting":
            if str(w.get("reason") or "").startswith("limit fill unverified:"):
                with db() as con:
                    con.execute("UPDATE paper_pending SET reason=NULL WHERE case_id=? AND state='pending' AND reason=?",(w["case_id"],w["reason"]))
            continue
        if verdict=="cancel":
            with db() as con: _skip_pending(con,w["case_id"],sig,info)
            mark("archive","ok",f"limit order cancelled: {sig.get('strat')} · {info}",feed=False); continue
        reason=daily_loss_block(sig["side"])
        if not reason and SIGNAL_MODE == "paper":
            from scanner.gold_guard import signal_block
            reason=signal_block(globals().get("SCANNER"),sig,stamp)
        if not reason:
            from desk_accountability import calendar_block
            reason=calendar_block(agents.NEWS,stamp)
        if not reason:
            with db() as con:
                last=con.execute("SELECT id,side FROM signals WHERE symbol=? AND julianday(received)>julianday(?) ORDER BY id DESC LIMIT 1",
                                 (sig["symbol"],dt.datetime.fromtimestamp(stamp-7200,dt.timezone.utc).isoformat(timespec="seconds"))).fetchone()
            if last and last["side"]!=sig["side"]: reason=f"opposite direction to call #{last['id']} within 2 hours"
        if reason:
            with db() as con: _skip_pending(con,w["case_id"],sig,reason)
            mark("risk","ok","NO TRADE · "+reason,feed=False); continue
        sig["pending_fill_version"]=V2.FILL_VERSION
        await open_filled(w["case_id"],sig,int(info),verdict=="stopped")

async def open_filled(key,sig,fill_bar,stopped):
    """The pullback arrived: log the call as an ordinary open trade, timed to the minute it filled."""
    import trade_rating
    from strong_policy import confirmed_at
    ai={"score":None,"verdict":"STRATEGY DIRECT","review":"Limit entry filled after pullback; mandatory strategy checks passed at signal time"}
    rating=trade_rating.rate(sig,agents.LAST.get("c") or [],agents.LAST.get("c5_long"))
    sig.pop("rating",None)
    if rating: sig["rating"]=rating
    raw=json.dumps(sig)
    received=dt.datetime.fromtimestamp(fill_bar+59,dt.timezone.utc).isoformat(timespec="seconds")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        pending=con.execute("SELECT state FROM paper_pending WHERE case_id=?",(key,)).fetchone()
        if not pending or pending[0]!="pending": return False
        from scanner.book import paper_entry_block
        reason=paper_entry_block(con,sig["symbol"],_time.time())
        if reason:
            _skip_pending(con,key,sig,reason)
            return False
        SD.schema(con)
        cur=con.execute("""INSERT INTO signals(received,symbol,tf,side,entry,sl,tp1,tp2,risk_pips,setup,score,verdict,review,raw,status)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'OPEN')""",
                    (received,sig["symbol"],sig["tf"],sig["side"],sig["entry"],sig["sl"],sig["tp1"],sig["tp2"],sig["risk_pips"],
                     sig.get("setup",""),ai["score"],ai["verdict"],ai["review"],raw))
        sid=cur.lastrowid
        if stopped:
            from signal_tracking import transition_version
            con.execute("UPDATE signals SET status='SL',upd_bar=?,tracking_version=?,tracking_state='modelled_transition' WHERE id=?",
                        (fill_bar,transition_version({"raw":raw}),sid))
        evidence={"version":SD.VERSION,"signal":{k:sig.get(k) for k in ("strat","tf","side","time","entry","sl","tp1","tp2","risk_pips")},
                  "mandatory":sig["strategy_direct"],"state":"published","reason":None,"council":"pending","updated_at":_time.time()}
        con.execute("INSERT OR REPLACE INTO strategy_direct_cases VALUES(?,?,?,?)",(key,confirmed_at(sig),json.dumps(evidence),sid))
        con.execute("UPDATE paper_pending SET state='filled',reason=NULL WHERE case_id=?",(key,))
    SD.record(sys.modules[__name__],sig,"published",signal_id=sid,council="pending")
    mark("archive","ok",f"limit filled {sig['side']} {sig['symbol']} @ {sig['entry']}")
    record_city_event("trade_called",sig,signal_id=sid,score=None,support=(sig.get("council") or {}).get("support"),review_id=sig.get("city_review_id"),
                      state="limit order filled after pullback",strategy_direct=sig.get("strategy_direct"))
    if not stopped:
        try: await notify(sig,ai,sid)
        except Exception as exc: print("HAZWAY_NOTIFICATION_ERROR",type(exc).__name__,flush=True)

async def process(sig: dict, raw: str, quant=None, *, _direct_token=None):
    # Single publication route: external webhooks and copy signals are evidence,
    # never direct trade calls. The scanner must produce its own approved case.
    direct=SD.authorized(SIGNAL_MODE,_direct_token) and bool((sig.get("strategy_direct") or {}).get("verified"))
    tested=False
    def reject(reason):
        if direct: SD.record(sys.modules[__name__],sig,"rejected",reason)
        return False
    if not direct and (quant is None or not (sig.get("strong_review") or {}).get("approved") or (sig.get("council") or {}).get("verdict")!="TAKE"):
        mark("head","ok","NO TRADE · independent strong council approval required",feed=False)
        return False
    from strong_policy import timing_block
    from desk_accountability import calendar_block
    calendar_reason=calendar_block(agents.NEWS,_time.time())
    if calendar_reason:
        mark("risk","ok","NO TRADE · "+calendar_reason,feed=False)
        return reject(calendar_reason)
    import go_live
    if go_live.blocked(sys.modules[__name__]):
        mark("risk","ok","NO TRADE · kill switch is on",feed=False)
        return reject("kill switch is on")
    limit_reason=daily_loss_block(sig.get("side"))
    if limit_reason:
        if go_live.is_daily_kill(limit_reason):
            go_live.kill(sys.modules[__name__], limit_reason, "gold-daily")
            await go_live.flush(sys.modules[__name__])
        mark("risk","ok","NO TRADE · "+limit_reason,feed=False)
        return reject(limit_reason)
    if agents.LAST.get("source")!="spot" or not agents.market_status()[0]:
        mark("risk","ok","NO TRADE · live spot market unavailable",feed=False)
        return reject("live spot market unavailable")
    # Check original entry timing before widening; do not rescue an already invalidated setup.
    block=timing_block(sig,agents.LAST.get("c1") or [],_time.time(),shared_quote(),ZONE_PCT)
    if block:
        mark("risk","ok","NO TRADE · "+block,feed=False)
        return reject(block)
    # Do not re-import a pre-reset signal after the clean-start cutover.
    if LEDGER_RESET_AT is not None and sig.get("time") is not None:
        try:
            signal_time = float(sig["time"])
            if signal_time > 1e12:
                signal_time /= 1000
            if math.isfinite(signal_time) and signal_time < LEDGER_RESET_AT:
                mark("listener", "ok", "pre-reset signal ignored", feed=False)
                return reject("pre-reset signal ignored")
        except (ValueError, TypeError, OverflowError):
            pass
    try: validate_signal(sig)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        mark("risk","failed",f"invalid candidate: {exc}"); return reject(str(exc))
    import trade_quality as TQ
    if SIGNAL_MODE == "paper":
        from strong_policy import rebase_to_market
        from paper_lineup import as_tested
        sig.update(rebase_to_market(sig,shared_quote()))
        tested = direct and as_tested(sig,SIGNAL_MODE)
    if SIGNAL_MODE == "paper" and tested:
        block=timing_block(sig,agents.LAST.get("c1") or [],_time.time(),shared_quote(),ZONE_PCT)
        if block: return reject(block)
        sig["quality_policy"]={"state":"as tested","reason":"strategy's own stop and targets",
                               "standard_structural_planner_applied":False,"generic_structure_gate_applied":False}
        import paper_v2 as V2
        why=V2.apply(sig)
        if why: return reject("tested plan: "+why)
        raw=json.dumps(sig)
    elif SIGNAL_MODE == "paper":
        revised,quality=TQ.plan(sig,agents.LAST.get("c1") or [],shared_quote(include_spread=True),PIP)
        sig["quality_policy"]=quality
        if direct: sig["strategy_direct"]["quality_policy"]=quality
        if revised is None: return reject(quality["reason"])
        sig.update(revised)
        block=timing_block(sig,agents.LAST.get("c1") or [],_time.time(),shared_quote(),ZONE_PCT)
        if block: return reject(block)
        reason=TQ.boundary(sig)
        if reason: return reject(reason)
        raw=json.dumps(sig)
        mark("risk","ok",f"{TQ.VERSION}: {sig['risk_pips']}p structural stop")
    else:
        cap=MAX_SL_PIPS * (2.5 if str(sig.get("tf")) == "60" else 1)
        if float(sig["risk_pips"])>cap: return reject("stop exceeds configured cap")
    if direct:
        st=agents.get_settings(sys.modules[__name__])
        rb=agents.hedge(sys.modules[__name__],sig,st) or agents.hedge(sys.modules[__name__],{**sig,"setup":f"SNIPER · {sig['strat']}"},st)
        if rb: return reject(rb)
        sig["strategy_direct"]["risk_checks"]={"calendar":"clear","market":"open","spot":"fresh","timing":"clear",
            "geometry":"valid","stop_cap":"pending independent Gold guard" if tested else "standard structural boundary clear","hedge":"clear"}
        sig["strategy_direct"]["policy_path"]="strategy_specific_as_tested" if tested else "standard_structural"
        if tested:sig["strategy_direct"]["quality_policy"]=sig["quality_policy"]
        sig["strategy_direct"]["decision_at"]=_time.time()
    if SIGNAL_MODE == "paper" and not tested:
        import structure_gate as SGATE
        minutes=list(agents.LAST.get("c1") or [])
        history={tf:list(BROKER.history.get(tf) or []) for tf in (60,240)} if agents.LAST.get("provider")=="oanda" else {}
        try:
            gate=SGATE.evaluate(sig,minutes,history,shared_quote())
        except Exception as exc:
            gate={"version":SGATE.VERSION,"state":"held","reason":"structural evidence unavailable: "+type(exc).__name__}
        sig["structure_gate"]=gate
        agents.INTEL["structure_gate"]=gate
        if direct:
            sig["strategy_direct"]["structure_gate"]=gate
            if gate.get("context"):
                sig["strategy_direct"]["timeframe_review"]=gate["context"]
                print("HAZWAY_MTF_CANDIDATE",json.dumps({"strategy":sig.get("strat"),"side":sig["side"],"review":gate["context"]}),flush=True)
        if direct:
            import precision_engine as PE
            stamp=_time.time()
            precision=PE.evidence(sig,minutes,gate,shared_quote(include_spread=True),agents.INTEL.get("macro"),stamp)
            sig["strategy_direct"]["precision"]=precision
            agents.INTEL["precision_entry"]=precision
            print("HAZWAY_PRECISION",json.dumps({"strategy":sig.get("strat"),"execution":precision["execution"],
                "regime":precision["regime"],"entry_stage":precision["entry_stage"],"structure_state":gate["state"]}),flush=True)
            if precision["execution"]["state"]!="passed":
                return reject("precision execution: "+precision["execution"]["reason"])
            if (sig.get("precision_entry") or {}).get("state")=="retest confirmed":
                stage=PE.retest({**sig,**quality["original"]},minutes,stamp,shared_quote(),ZONE_PCT,True)
                if stage["state"]!="retest confirmed":
                    return reject("precision retest no longer valid: "+stage["reason"])
        print("HAZWAY_STRUCTURE_GATE",json.dumps({"strategy":sig.get("strat") or sig.get("setup"),
            "side":sig["side"],"state":gate["state"],"reason":gate["reason"],"checks":gate.get("checks",[])}),flush=True)
        record_transfer("risk","head","Mandatory market structure: "+gate["state"]+" · "+gate["reason"],"structure_gate")
        if gate["state"]!="passed":
            mark("risk","ok","NO TRADE · "+gate["reason"],feed=False)
            return reject("market structure: "+gate["reason"])
        if direct:
            final_quote=shared_quote(include_spread=True)
            final_stamp=_time.time()
            final_block=timing_block({**sig,**quality["original"]},agents.LAST.get("c1") or [],final_stamp,final_quote,ZONE_PCT)
            final_execution=PE.execution(sig,final_quote,final_stamp)
            precision["execution"]=final_execution
            if final_block or final_execution["state"]!="passed":
                return reject("precision final timing: "+(final_block or final_execution["reason"]))
        raw=json.dumps(sig)
    if direct:
        sig["strategy_direct"]["risk_checks"]["market_structure"]="pending independent Gold guard; generic structure gate not applied" if tested else "clear"
        ai={"score":None,"verdict":"STRATEGY DIRECT",
            "review":("Mandatory strategy and configured as-tested safety checks passed; generic structure gate not applied; council research pending"
                      if tested else "Mandatory strategy and market-structure checks passed; council research pending")}
        raw=json.dumps(sig)
    elif quant is not None:
        ai = quant_review(*quant)
    else:
        try:
            ai, block = webhook_review(sig)
        except Exception as exc:
            ai, block = None, f"Quant review unavailable ({type(exc).__name__})"
        if block:
            mark("analyst", "failed", f"TradingView held: {block}")
            # A rejected candidate is not a trade alert. Keep it on the dashboard only.
            return
    if not direct and (ai.get("verdict") or "").upper() in GROUP_SKIP:
        mark("analyst","ok","candidate held by Quant; no trade logged"); return
    mark("analyst", "ok", "STRATEGY DIRECT · council score advisory, pending" if direct else f"{ai['verdict']} · Quant score {ai['score']}/10")
    if SIGNAL_MODE == "paper":
        from scanner.gold_guard import signal_block
        gold_reason=signal_block(globals().get("SCANNER"),sig,_time.time())
        if gold_reason:
            if direct:sig["strategy_direct"]["risk_checks"]["gold_guard"]="held"
            return reject(gold_reason)
        if direct:
            checks=sig["strategy_direct"]["risk_checks"]
            checks["gold_guard"]="clear"
            checks["stop_cap"]="clear: independent Gold 60–100 pip guard"
            if tested:checks["market_structure"]="independent Gold guard clear; generic structure gate not applied"
            raw=json.dumps(sig)
    if SIGNAL_MODE == "paper" and direct and (sig.get("paper_v2") or {}).get("pending"):
        return queue_pending(sig)
    import trade_rating
    sig.pop("rating", None)
    rating = trade_rating.rate(sig, agents.LAST.get("c") or [], agents.LAST.get("c5_long"))
    if rating: sig["rating"] = rating
    raw = json.dumps(sig)
    with db() as con:
        # Global rolling one-minute call guard across scanner, copy and TradingView.
        # Lock before checking and inserting so simultaneous producers cannot race.
        # No delay for the first eligible call; no daily cap added here.
        con.execute("BEGIN IMMEDIATE")
        if SIGNAL_MODE == "paper":
            from scanner.book import paper_entry_block
            reason=paper_entry_block(con,sig["symbol"],_time.time())
            if reason:
                con.rollback()
                return reject(reason)
        if direct:
            SD.schema(con)
            prior=con.execute("SELECT signal_id FROM strategy_direct_cases WHERE case_id=? AND signal_id IS NOT NULL",(SD.case_key(sig),)).fetchone()
            if prior:
                con.rollback()
                return reject("duplicate confirmed strategy setup")
        received = now()
        cutoff = (dt.datetime.fromisoformat(received) - dt.timedelta(seconds=60)).isoformat(timespec="seconds")
        previous = con.execute("SELECT id, side, setup FROM signals WHERE symbol=? AND julianday(received) > julianday(?) ORDER BY id DESC LIMIT 1",
                               (sig["symbol"], cutoff)).fetchone()
        if previous:
            mark("listener", "ok", f"duplicate/overlap held: {sig['side']} {sig['symbol']} · call #{previous['id']} already logged within 60s", feed=False)
            if direct:
                con.rollback()
                return reject("duplicate/overlap: call within 60 seconds")
            return
        if SIGNAL_MODE == "paper":
            flip_cutoff = (dt.datetime.fromisoformat(received) - dt.timedelta(seconds=7200)).isoformat(timespec="seconds")
            last = con.execute("SELECT id, side FROM signals WHERE symbol=? AND julianday(received) > julianday(?) ORDER BY id DESC LIMIT 1",
                               (sig["symbol"], flip_cutoff)).fetchone()
            if last and last["side"] != sig["side"]:
                con.rollback()
                why = f"opposite direction to call #{last['id']} within 2 hours"
                mark("risk", "ok", "NO TRADE · " + why, feed=False)
                try:
                    import skipped
                    with db() as c2: skipped.reason(c2, sig, why)
                except Exception: pass
                return reject(why)
        cur = con.execute("""INSERT INTO signals(received,symbol,tf,side,entry,sl,tp1,tp2,risk_pips,setup,score,verdict,review,raw,status)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'OPEN')""",
                    (received, sig["symbol"], sig["tf"], sig["side"], sig["entry"], sig["sl"], sig["tp1"],
                     sig["tp2"], sig["risk_pips"], sig.get("setup", ""), ai.get("score"),
                     ai.get("verdict"), ai.get("review"), raw))
        sid = cur.lastrowid
        if direct:
            # Persist stable identity atomically with the trade, including across restart.
            evidence={"version":SD.VERSION,"signal":{k:sig.get(k) for k in ("strat","tf","side","time","entry","sl","tp1","tp2","risk_pips")},
                      "mandatory":sig["strategy_direct"],"state":"published","reason":None,"council":"pending","published_at":_time.time(),"updated_at":_time.time()}
            from strong_policy import confirmed_at
            con.execute("INSERT OR REPLACE INTO strategy_direct_cases VALUES(?,?,?,?)",
                        (SD.case_key(sig),confirmed_at(sig),json.dumps(evidence),sid))
    if direct:
        SD.record(sys.modules[__name__],sig,"published",signal_id=sid,council="pending")
    mark("archive", "ok", f"logged {sig['side']} {sig['symbol']} @ {sig['entry']}")
    record_city_event("trade_called",sig,signal_id=sid,score=ai.get("score"),
                      support=(sig.get("council") or {}).get("support"),review_id=sig.get("city_review_id"),
                      state="ledger accepted; notification delivery separate",strategy_direct=sig.get("strategy_direct") if direct else None)
    try:
        await notify(sig, ai, sid)
    except Exception as exc:
        print("HAZWAY_NOTIFICATION_ERROR",type(exc).__name__,flush=True)
    return sid if direct else True

# ── trade tracker: replies in the group when TP1 / TP2 / SL is hit ──
def log_spread():
    """Sample the broker's real bid/ask spread at most once a minute so live costs can be compared with the backtest."""
    try:
        q=shared_quote(include_spread=True)
        if not q.get("streaming") or "bid" not in q: return
        sp=round(float(q["ask"])-float(q["bid"]),3)
        if not (0<=sp<50): return
        now=_time.time()
        with db() as con:
            con.execute("CREATE TABLE IF NOT EXISTS spread_log(ts REAL PRIMARY KEY, spread REAL)")
            last=con.execute("SELECT MAX(ts) FROM spread_log").fetchone()[0]
            if last and now-last<60: return
            con.execute("INSERT OR REPLACE INTO spread_log(ts,spread) VALUES(?,?)",(now,sp))
            con.execute("DELETE FROM spread_log WHERE ts<?",(now-35*86400,))
    except Exception: pass

def spread_summary():
    try:
        with db() as con:
            rows=con.execute("SELECT ts,spread FROM spread_log WHERE ts>?",(_time.time()-7*86400,)).fetchall()
    except Exception: return None
    if not rows: return None
    v=sorted(r[1] for r in rows)
    by={}
    for ts,sp in rows:
        by.setdefault(dt.datetime.fromtimestamp(ts,dt.timezone.utc).hour,[]).append(sp)
    return {"samples":len(v),"median":round(v[len(v)//2],2),"p95":round(v[int(len(v)*.95)-1 if len(v)>1 else 0],2),"max":round(v[-1],2),
            "by_hour_utc":{h:round(sorted(x)[len(x)//2],2) for h,x in sorted(by.items())}}

async def check_trades(candles):
    # Only authoritative, closed spot minutes. Ignore the legacy five-minute argument.
    log_spread()
    from signal_tracking import evaluate, transition_version
    spot=_spot_snapshot()
    if not spot or spot.get("source")!="spot":
        _pause_gold_tracking(spot)
        return
    minutes=spot["c1"]; stamp=_time.time()
    import gap_fill as GF
    with db() as con:
        rows=[dict(r) for r in con.execute("SELECT * FROM signals WHERE status IN ('OPEN','TP1') ORDER BY id")]
    import trade_quality as TQ
    merged_minutes=GF.merged(minutes,stamp); settled_minutes=GF.settled()
    try:
        with db() as con:
            # Research uses the same corrected native MID repaired view
            # without requesting source history solely for an old result.
            TQ.advance(con,merged_minutes,stamp)
    except Exception as exc:
        print('QUALITY_RESEARCH_ERROR',type(exc).__name__,flush=True)
    try:
        import skipped
        with db() as con:
            if spot.get("provider")=="oanda":skipped.advance(con,merged_minutes,stamp)
    except Exception as exc:
        print('HAZWAY_SKIPPED_ERROR',type(exc).__name__,flush=True)
    try:
        await resolve_pending(merged_minutes,stamp)
    except Exception as exc:
        print("HAZWAY_PENDING_ERROR",type(exc).__name__,str(exc)[:200],flush=True)
    with db() as con:
        rows=[dict(r) for r in con.execute("SELECT * FROM signals WHERE status IN ('OPEN','TP1') ORDER BY id")]
    for row in rows:
        outcome=evaluate(row,merged_minutes,stamp,settled_minutes)
        if outcome["state"] in ("data_gap","missing_publication_minute") and await GF.fill(outcome["missing_minute"],stamp):
            merged_minutes=GF.merged(minutes,stamp); settled_minutes=GF.settled()
            outcome=evaluate(row,merged_minutes,stamp,settled_minutes)
        new=outcome.get("status")
        with db() as con:
            if new:
                changed=con.execute("UPDATE signals SET status=?, upd_bar=?, tracking_version=?, tracking_state=?, r_out=? WHERE id=? AND status=? AND upd_bar IS ?",
                    (new,outcome["bar"],transition_version(row),outcome["state"],outcome.get("r_out"),row["id"],row["status"],row["upd_bar"])).rowcount
            else:
                con.execute("UPDATE signals SET tracking_state=? WHERE id=? AND status=? AND upd_bar IS ?",
                    (outcome["state"],row["id"],row["status"],row["upd_bar"]))
                changed=0
                if row["status"]=="OPEN" and outcome.get("be80_bar") is not None and row.get("be80_bar") is None:
                    if con.execute("UPDATE signals SET be80_bar=?,tracking_version=? WHERE id=? AND status='OPEN' AND be80_bar IS NULL",
                                   (outcome["be80_bar"],transition_version(row),row["id"])).rowcount:
                        new="BE80"; changed=1
        if not changed:
            if outcome["state"] not in ("monitoring","waiting_for_closed_minute") and outcome["state"]!=row.get("tracking_state"):
                mark("archive","ok",f"Paper call #{row['id']} outcome unverified: {outcome['state']}",feed=False)
            continue
        if new=="BE80": note=f"+80 PIPS · Move stop to entry: {fmt(row['entry'])}."
        elif new=="BE0": note="BREAKEVEN · stopped at entry after +80 pips, before TP1. 0R. Paper price-level model."
        elif new=="BE": note="BREAKEVEN after TP1 · paper price-level model."
        elif new=="EOD": note=f"END OF DAY EXIT · closed at the 21:00 UTC close, {outcome['r_out']:+.1f}R. Paper price-level model."
        elif new=="SL": note=f"STOP LEVEL HIT · −{row['risk_pips']:.0f} pips from planned entry."
        elif new=="TP2": note=f"TP2 LEVEL HIT · +{abs(row['tp2']-row['entry'])/PIP:.0f} pips from planned entry."
        else: note=f"TP1 LEVEL HIT · +{abs(row['tp1']-row['entry'])/PIP:.0f} pips. Model stop to entry: {fmt(row['entry'])}."
        mark("archive","ok",f"Paper call #{row['id']} {row['side']} → {new} · closed spot minute")
        moved=outcome.get("bar") if new!="BE80" else outcome.get("be80_bar")
        if moved is not None and stamp-moved>30*60:
            continue   # caught up after a gap: record the result, don't alert anyone about old news
        import hazway_push as P
        async def push_update():
            try:
                await P.publish(db,f"signal:{row['id']}:{new}",f"PAPER #{row['id']} · {row['side']} XAUUSD · {new}",note,ttl=300)
            except Exception as e:
                print("HAZWAY_NOTIFICATION_ERROR",json.dumps({"channel":"Web Push","signal":row["id"],"error":type(e).__name__}),flush=True)
        push_task=asyncio.create_task(push_update())
        if TG_TOKEN and TG_CHAT and str(TG_CHAT)!=str(TG_GROUP) and row.get("tg_private_id"):
            try:
                await tg_send(TG_CHAT,f"🧪 <b>PAPER #{row['id']} · {row['side']} XAUUSD</b>\n{note}",reply_to=row.get("tg_private_id"),urgent=True)
                mark("notifier","ok",f"paper update: #{row['id']} {new}")
            except Exception as e:
                mark("notifier","failed",f"paper update failed: {type(e).__name__}")
        if TG_TOKEN and TG_GROUP and row.get("tg_msg_id"):
            try:
                await tg_send(TG_GROUP,f"🧪 <b>PAPER UPDATE #{row['id']} · {row['side']} XAUUSD · {new}</b>\n{note}\nConfirmed spot-minute paper model; not broker execution.",reply_to=row["tg_msg_id"],urgent=True)
                mark("notifier","ok",f"group update: #{row['id']} {new}")
            except Exception as e:
                mark("notifier","failed",f"group update failed: {type(e).__name__}")
        await push_task

def _pause_gold_tracking(spot=None):
    """Open gold calls must not stop updating in silence when the spot snapshot is gone."""
    if not agents.market_status()[0]: return                 # shut at the weekend: nothing to update, nothing wrong
    try:
        with db() as con:
            n = con.execute("SELECT COUNT(*) FROM signals WHERE status IN ('OPEN','TP1')").fetchone()[0]
    except Exception:
        n = 0
    if not n: return
    why = "no live spot snapshot" if not spot else f"snapshot source is {spot.get('source') or 'unknown'}"
    mark("archive", "failed", f"Gold tracking paused: {why}. {n} open call{'s' if n != 1 else ''} not updating.")

try:
    _tj = json.load(open(Path(__file__).with_name("training.json")))
    TRAINING = {"built": _tj["built"], "setups": _tj["setups"], "check": _tj["check"],
                "agents": {k: {"n": a["n"], "fair": a["fair"]} for k, a in _tj["accuracy"].items() if "@" not in k}}
except Exception:
    TRAINING = None
TASKS = {}   # loop name -> asyncio task, so the Doctor can restart any that die or freeze
FEED_TASKS = {}       # market-data provider tasks, supervised by the Doctor
FEED_FACTORIES = {}

def _spawn_feed(name):
    t = FEED_TASKS.get(name)
    if t and not t.done(): t.cancel()
    FEED_TASKS[name] = asyncio.create_task(FEED_FACTORIES[name]())

def _start_feeds():
    from broker_feed import clean_token, clean_account
    mopen = lambda: agents.market_status()[0]
    tok = clean_token(os.getenv("OANDA_PRACTICE_TOKEN") or os.getenv("OANDA_API_TOKEN") or "")
    acct = clean_account(os.getenv("OANDA_PRACTICE_ACCOUNT_ID") or os.getenv("OANDA_ACCOUNT_ID") or "")
    if tok and acct:
        FEED_FACTORIES["oanda_stream"] = lambda: BROKER.run(tok, acct, mopen, STREAM.snapshot)
        FEED_FACTORIES["oanda_history"] = lambda: BROKER.history_loop(tok, mopen)
    else:
        BROKER.state = "not configured"
    for name in FEED_FACTORIES:
        _spawn_feed(name)
    return bool(tok and acct)
# loop -> (agent whose updates prove it's alive, minutes of silence allowed while gold is open)
WATCH = {"run": ("listener", 10), "technical_loop": ("structure", 10), "intel_loop": ("macro", 20), "alpha_loop": ("researcher", 90)}
DOCTOR = {"fixes": deque(maxlen=30), "restarts": {}}

def _spawn(name):
    import sys, agents
    t = TASKS.get(name)
    if t and not t.done(): t.cancel()
    TASKS[name] = asyncio.create_task(getattr(agents, name)(sys.modules[__name__]))

async def doctor_loop():
    """Finds problems and fixes them on its own, then tells you what it did."""
    import agents, time as _t
    async def wait_or_fault(seconds):
        try: await asyncio.wait_for(TG_RECOVERY_WAKE.wait(),timeout=seconds)
        except asyncio.TimeoutError: pass
        TG_RECOVERY_WAKE.clear()
    await wait_or_fault(int(os.getenv('DOCTOR_DELAY','180')))
    def fixed(text, tell=True):
        DOCTOR["fixes"].appendleft({"t": now(), "note": text})
        mark("doctor", "ok", "fixed: " + text)
        told = DOCTOR.setdefault("told", {})
        # Same note at most once an hour on Telegram (it used to repeat every minute).
        if tell and TG_TOKEN and TG_CHAT and _t.time() - told.get(text, 0) > 3600:
            told[text] = _t.time()
            asyncio.create_task(tg_send(TG_CHAT, "🩺 Fixed on its own: " + text))
    while True:
        try:
            open_, _ = agents.market_status(); t_now = dt.datetime.now(dt.timezone.utc); hour = int(_t.time() // 3600)
            scanner = globals().get("SCANNER")
            if scanner is not None and scanner.recover_worker():
                fixed("Auto scanner worker restarted. Waiting for the next scan.")
            from scanner.worker_supervisor import recover as recover_continuous
            for worker in recover_continuous(sys.modules[__name__],_t.time()):
                message=worker.replace("_"," ")+" restarted; awaiting new evidence"
                DOCTOR["fixes"].appendleft({"t":now(),"note":message})
                mark("doctor","running",message,feed=False)
            # 1. any agent loop that crashed -> restart it
            for name, task in list(TASKS.items()):
                if name == "doctor_loop": continue
                if task.done():
                    err = task.exception() if not task.cancelled() else None
                    _spawn(name); fixed(f"{name.replace('_loop','')} agent had stopped ({str(err)[:60] if err else 'crashed'}), restarted it")
            pending = DOCTOR.setdefault("pending_recovery", {})
            for name, attempt in list(pending.items()):
                agent = AGENTS[attempt["agent"]]
                heartbeat = agent.get("last")
                if heartbeat and heartbeat != attempt["previous"] and agent.get("status") == "ok":
                    pending.pop(name)
                    fixed(f"{attempt['agent']} resumed reporting after restart")
                elif _t.time() - attempt["at"] > WATCH[name][1] * 60:
                    pending.pop(name)
                    mark("doctor", "failed", f"{attempt['agent']} recovery not verified; watchdog will recheck", feed=False)
            # 2. a loop that's frozen (alive but silent too long while gold is open) -> restart it
            if open_:
                for name, (ag, mins) in WATCH.items():
                    if name in pending: continue
                    last = AGENTS[ag].get("last")
                    if last and (t_now - dt.datetime.fromisoformat(last)).total_seconds() > mins * 60:
                        key = (name, hour); DOCTOR["restarts"][key] = DOCTOR["restarts"].get(key, 0) + 1
                        if DOCTOR["restarts"][key] > 3:
                            fixed(f"{AGENTS[ag]['name'].split(' ·')[0].title()} kept freezing, restarting the whole bot")
                            await asyncio.sleep(5); os._exit(1)   # Railway brings the service straight back up
                        _spawn(name)
                        pending[name] = {"at": _t.time(), "agent": ag, "previous": last}
                        mark("doctor", "running", f"{ag} restarted; awaiting fresh worker heartbeat", feed=False)
            # 2b. Telegram: test the connection, restart the listener if it errored, send anything that was queued
            if TG_TOKEN:
                try:
                    async with httpx.AsyncClient(timeout=15) as c:
                        ok = (await c.get(f"{TG_API}/bot{TG_TOKEN}/getMe")).json().get("ok")
                except Exception:
                    ok = False
                if ok:
                    was_down = TG_HEALTH["down_since"]
                    TG_HEALTH.update(down_since=None, last_ok=now(), fails=0)
                    if AGENTS["notifier"].get("status") in ("idle","ok"):
                        mark("notifier","ok","Telegram API connection verified; actual delivery checked separately",feed=False)
                    note = (AGENTS["notifier"].get("note") or "").lower()
                    if AGENTS["notifier"]["status"] == "failed" and "telegram updates error" in note:
                        _spawn("telegram_loop")
                        mark("doctor","running","Telegram API reachable; polling restarted, delivery not yet confirmed")
                    if was_down:
                        record_transfer("doctor","notifier","Telegram API reachable again; actual delivery requires sendMessage acknowledgement","connection_probe")
                    sent = 0
                    while OUTBOX:
                        m = OUTBOX[0]; age = (t_now - dt.datetime.fromisoformat(m["t"])).total_seconds() / 60
                        text = m["text"] if age < 3 else f"⏱ <i>Delayed {int(age)} min by a Telegram outage, check the price before acting.</i>\n\n" + m["text"]
                        try:
                            await tg_send(m["chat"], text, m["reply_to"], _queue=False); OUTBOX.popleft(); sent += 1
                        except (httpx.ConnectError,httpx.ConnectTimeout,httpx.PoolTimeout):
                            break
                        except Exception:
                            # Delivery may already have occurred. Never replay this message.
                            OUTBOX.popleft(); break
                    if sent:
                        fixed(f"sent {sent} message{'s' if sent > 1 else ''} that Telegram missed while it was down")
                else:
                    TG_HEALTH["down_since"] = TG_HEALTH["down_since"] or now()
                    mins = (t_now - dt.datetime.fromisoformat(TG_HEALTH["down_since"])).total_seconds() / 60
                    if mins >= 10:
                        mark("notifier", "failed", f"Telegram DOWN for {int(mins)} min · {len(OUTBOX)} message(s) waiting · the Doctor keeps retrying", feed=False)
            # 3. live prices failing -> drop the stale cache so the next check refetches (Yahoo backup kicks in if needed)
            if open_ and agents.LAST.get("err") and agents.LAST.get("at"):
                agents.LAST.update(c=None, c1=None, at=0, source="unavailable"); fixed("price cache invalidated; awaiting next successful spot fetch", tell=False)
            # 3b. market-data feeds: restart crashed or stalled providers, report failover
            for fname, task in list(FEED_TASKS.items()):
                if task.done():
                    err = task.exception() if not task.cancelled() else None
                    _spawn_feed(fname); fixed(f"{fname.replace('_',' ')} feed had stopped ({type(err).__name__ if err else 'ended'}), restarted it")
            if open_:
                stalls = DOCTOR.setdefault("feed_stall", {})
                checks = []
                if "oanda_stream" in FEED_TASKS and BROKER.environment: checks.append(("oanda", BROKER.snapshot()["fresh"], ("oanda_stream","oanda_history")))
                for prov, fresh, tasks in checks:
                    if fresh:
                        stalls.pop(prov, None); continue
                    since = stalls.setdefault(prov, _t.time())
                    if _t.time() - since > 180:
                        stalls[prov] = _t.time()
                        for tname in tasks: _spawn_feed(tname)
                        fixed(f"{prov} prices stalled for 3+ min, reconnected it")
                if FEED.active is None and not (agents.LAST.get("source") == "spot"):
                    DOCTOR["no_feed_since"] = DOCTOR.get("no_feed_since") or _t.time()
                    if _t.time() - DOCTOR["no_feed_since"] > 300:
                        mark("doctor", "failed", "no live XAUUSD provider for 5+ min · needs you: " + "; ".join(f"{k}: {v}" for k, v in FEED.status()["providers"].items())[:120])
                else:
                    DOCTOR["no_feed_since"] = None
            # Detect corruption but do not overwrite a live ledger with an old backup.
            try:
                con=sqlite3.connect(DB_PATH); ok=con.execute("PRAGMA quick_check").fetchone()[0]=="ok"; con.close()
            except Exception:
                ok=False
            if not ok:
                mark("doctor","failed","Database integrity check failed · needs you; automatic rollback disabled")
            # 5. a failed agent with an error -> give it a fresh start (once an hour each)
            for k, a in AGENTS.items():
                if a.get("status") == "failed" and "error" in (a.get("note") or "") and k not in ("doctor", "health", "notifier"):
                    loop = {"notifier": "telegram_loop", "structure": "technical_loop", "liquidity": "technical_loop", "smc": "technical_loop", "macro": "intel_loop", "atlas": "technical_loop",
                            "tide": "intel_loop", "etf": "intel_loop", "researcher": "alpha_loop", "optimizer": "alpha_loop", "manager": "manager_loop",
                            "copy": "copy_loop", "news": "herald_loop", "listener": "run", "vault": "vault_loop"}.get(k)
                    key = (k, hour)
                    if loop and key not in DOCTOR["restarts"]:
                        DOCTOR["restarts"][key] = 1; _spawn(loop); a["status"] = "idle"
                        fixed(f"{a['name'].split(' ·')[0].title()} hit an error, restarted it")
            for key in [k for k in DOCTOR["restarts"] if k[1] < hour - 2]: DOCTOR["restarts"].pop(key, None)
            recent = DOCTOR["fixes"] and (t_now - dt.datetime.fromisoformat(DOCTOR["fixes"][0]["t"])).total_seconds() < 600
            if pending:
                mark("doctor", "running", f"Awaiting verified recovery of {len(pending)} worker(s)", feed=False)
            if not pending and not recent and "needs you" not in (AGENTS["doctor"]["note"] or "").lower():
                if TG_HEALTH.get("down_since"):
                    mark("doctor","running","Telegram unreachable; recovery checks active",feed=False)
                elif TG_HEALTH.get("delivery_state") in ("connection failed before send","delivery failed or uncertain","retrying connection"):
                    mark("doctor","running","Telegram delivery fault; awaiting confirmed send",feed=False)
                else:
                    mark("doctor","ok",f"health checks completed · {len(DOCTOR['fixes'])} fixes so far",feed=False)
            # Read-only audit independent of the trading scanner. No message contents,
            # credentials, account identifiers or raw exception strings in the log.
            audit=desk_roster()
            fields=("worker","worker_state","heartbeat","heartbeat_age_s","reported_status","evidence")
            print("DESK_AGENT_AUDIT",json.dumps({"total":audit["total"],"roles":{
                k:{f:v.get(f) for f in fields} for k,v in audit["roles"].items()},
                "telegram_delivery_state":TG_HEALTH.get("delivery_state"),
                "telegram_recoveries":TG_HEALTH.get("recoveries",0)},default=str),flush=True)
        except Exception as e:
            mark("doctor", "failed", f"doctor error: {str(e)[:100]}")
        await wait_or_fault(int(os.getenv('DOCTOR_EVERY','60')))

# Owner-requested one-time clean paper ledger. Idempotent across restarts.
# No public reset endpoint; keep trade IDs monotonic and preserve historical research.
LEDGER_RESET_KEY = "ledger_reset_20261217_v3"
LEDGER_RESET_AT = None

def reset_paper_ledger_once():
    global LEDGER_RESET_AT
    import logging
    log = logging.getLogger("uvicorn.error")
    con = db()
    try:
        existing = con.execute("SELECT v FROM settings WHERE k=?", (LEDGER_RESET_KEY,)).fetchone()
        if existing:
            LEDGER_RESET_AT = dt.datetime.fromisoformat(json.loads(existing[0])).timestamp()
            log.info("HAZWAY LEDGER RESET already applied at %s", json.loads(existing[0]))
            return
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT v FROM settings WHERE k=?", (LEDGER_RESET_KEY,)).fetchone():
            con.rollback()
            return reset_paper_ledger_once()
        stamp = dt.datetime.now(dt.timezone.utc).isoformat()
        # Archive only the trade rows, in the same transaction. A whole-database copy at startup is too heavy.
        con.execute("CREATE TABLE IF NOT EXISTS signals_before_20261217 AS SELECT * FROM signals")
        cleared = con.execute("DELETE FROM signals").rowcount
        keys = ("reviewed", "dropped", "bench_since", "mgr_sent", "recent_setups",
                "agent_votes_raw", "agent_accuracy", "research_agent_accuracy")
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='skipped_setups'").fetchone():
            con.execute("DELETE FROM skipped_setups")
        con.executemany("DELETE FROM settings WHERE k=?", [(k,) for k in keys])
        con.execute("INSERT INTO settings(k,v) VALUES(?,?)", (LEDGER_RESET_KEY, json.dumps(stamp)))
        remaining = con.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
        if remaining:
            raise RuntimeError("ledger reset verification failed")
        con.commit()
        LEDGER_RESET_AT = dt.datetime.fromisoformat(stamp).timestamp()
        log.info("HAZWAY LEDGER RESET complete: removed=%s remaining=%s paper_start=10000 pnl=0 reset_at=%s", cleared, remaining, stamp)
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

# Owner-requested removal of the retired development calls only.
# Never infer adjacent message IDs: replies and unrelated messages may be interleaved.
async def clear_retired_telegram_calls():
    import logging
    log = logging.getLogger("uvicorn.error")
    key = "telegram_pre_reset_cleanup_20261214_v1"
    with db() as con:
        prior = con.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
    if prior:
        log.info("HAZWAY TELEGRAM CLEANUP already attempted: %s", prior[0])
        return
    if not TG_TOKEN or not TG_GROUP:
        log.warning("HAZWAY TELEGRAM CLEANUP blocked: Telegram not configured")
        return
    path = Path(DB_PATH).resolve().parent / "backups" / "pre_ledger_reset_20261214_v1.sqlite"
    if not path.is_file():
        log.warning("HAZWAY TELEGRAM CLEANUP blocked: pre-reset backup unavailable")
        return
    try:
        old = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)
        try:
            rows = old.execute("SELECT DISTINCT tg_msg_id FROM signals WHERE tg_msg_id IS NOT NULL").fetchall()
        finally:
            old.close()
        ids = sorted({int(r[0]) for r in rows if r[0] and int(r[0])>0})
        results = []
        async with httpx.AsyncClient(timeout=8) as client:
            for mid in ids:
                try:
                    response = await client.post(f"{TG_API}/bot{TG_TOKEN}/deleteMessage",
                        json={"chat_id":TG_GROUP,"message_id":mid})
                    data = response.json()
                    if data.get("ok") and data.get("result") is True:
                        result="deleted"
                    elif "message to delete not found" in str(data.get("description","")).lower():
                        result="not_found"
                    else:
                        result="rejected_"+str(data.get("error_code",response.status_code))
                except Exception as e:
                    result="unverified_"+type(e).__name__
                results.append({"id":mid,"result":result})
        counts = {k:sum(x["result"]==k for x in results) for k in ("deleted","not_found")}
        counts["failed"]=len(ids)-counts["deleted"]-counts["not_found"]
        summary={"recorded_calls":len(ids),**counts}
        with db() as con:
            con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)",(key,json.dumps(summary)))
        log.info("HAZWAY TELEGRAM CLEANUP %s",json.dumps(summary))
        mark("notifier","ok" if not counts["failed"] else "failed",
             f"development calls cleanup: {counts['deleted']} deleted, {counts['not_found']} absent, {counts['failed']} failed")
    except Exception as e:
        log.warning("HAZWAY TELEGRAM CLEANUP blocked: %s",type(e).__name__)

# One-time owner-requested group-history cleanup. Only the configured Hazway group,
# never members, permissions, other chats, or messages posted after the cutoff.
async def clear_hazway_group_history_once():
    import logging
    log=logging.getLogger("uvicorn.error")
    key="telegram_full_group_cleanup_20261214_v1"
    with db() as con:
        old=con.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
    if old:
        log.info("HAZWAY GROUP HISTORY CLEANUP already attempted: %s",old[0])
        return
    if not TG_TOKEN or not TG_GROUP:
        log.warning("HAZWAY GROUP HISTORY CLEANUP blocked: missing configuration")
        return
    chat=TG_GROUP
    result={"scope":"configured Hazway group","confirmed_batches":0,"failed_batches":0,"requested_ids":0,"complete_id_range":False}
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            async def call(method,body):
                resp=await client.post(f"{TG_API}/bot{TG_TOKEN}/{method}",json=body)
                return resp.json()
            info=await call("getChat",{"chat_id":chat})
            ch=info.get("result") or {}
            if not info.get("ok") or ch.get("type") not in ("supergroup","channel") or str(ch.get("title","")).strip().casefold()!=GROUP_NAME.strip().casefold():
                log.warning("HAZWAY GROUP HISTORY CLEANUP blocked: group title/type not verified")
                return
            me=await call("getMe",{})
            uid=(me.get("result") or {}).get("id")
            if not me.get("ok") or not uid:
                log.warning("HAZWAY GROUP HISTORY CLEANUP blocked: bot identity unavailable")
                return
            member=await call("getChatMember",{"chat_id":chat,"user_id":uid})
            m=member.get("result") or {}
            if not member.get("ok") or not (m.get("status")=="creator" or (m.get("status")=="administrator" and m.get("can_delete_messages") is True)):
                log.warning("HAZWAY GROUP HISTORY CLEANUP blocked: bot lacks delete-messages permission")
                return
            # A silent temporary marker establishes a real message-ID cutoff in this
            # supergroup's own ID sequence. It is included in the deletion.
            marker=await call("sendMessage",{"chat_id":chat,"text":"Hazway development history cleanup","disable_notification":True})
            mid=(marker.get("result") or {}).get("message_id")
            if not marker.get("ok") or not isinstance(mid,int) or mid<1:
                log.warning("HAZWAY GROUP HISTORY CLEANUP blocked: cutoff unavailable")
                return
            low=max(1,mid-4999)
            result.update(cutoff=mid,first_id=low,complete_id_range=low==1,state="attempting")
            with db() as con:
                con.execute("INSERT INTO settings(k,v) VALUES(?,?)",(key,json.dumps(result)))
            # Bot API only deletes eligible messages (normally under 48 hours).
            # A successful batch may skip nonexistent IDs; it is not a deletion count.
            for upper in range(mid,low-1,-100):
                ids=list(range(max(low,upper-99),upper+1))
                try:
                    data=await call("deleteMessages",{"chat_id":chat,"message_ids":ids})
                    if data.get("ok") and data.get("result") is True:
                        result["confirmed_batches"]+=1
                    else:
                        result["failed_batches"]+=1
                except Exception:
                    result["failed_batches"]+=1
                result["requested_ids"]+=len(ids)
                await asyncio.sleep(.15)
            # Ensure the temporary marker itself is gone even if its batch failed.
            try:
                marker_deleted=await call("deleteMessage",{"chat_id":chat,"message_id":mid})
                result["marker_absent"]=bool(marker_deleted.get("ok") or "message to delete not found" in str(marker_deleted.get("description","")).lower())
            except Exception:
                result["marker_absent"]=False
            result["state"]="finished"
    except Exception as e:
        result["state"]="interrupted"
        result["error_type"]=type(e).__name__
    if "cutoff" in result:
        with db() as con:
            con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)",(key,json.dumps(result)))
    log.info("HAZWAY GROUP HISTORY CLEANUP %s",json.dumps(result))
    mark("notifier","ok" if result.get("state")=="finished" and not result["failed_batches"] else "failed",
         f"Group history cleanup: {result['confirmed_batches']} accepted batches; {result['failed_batches']} failed; complete history not independently verified")

async def telegram_delivery_test():
    """Explicit one-shot operator request; never enters the signal or trade ledger."""
    request_id = os.getenv("HAZWAY_TELEGRAM_TEST_ID", "").strip()
    if not request_id:
        return
    # A persistent claim prevents duplicate messages across restarts.
    key = "telegram_delivery_test:" + request_id[:100]
    with db() as con:
        claimed = con.execute("INSERT OR IGNORE INTO settings(k,v) VALUES(?,?)",
                              (key,json.dumps({"state":"claimed","at":now()}))).rowcount
    if not claimed:
        return
    result = {"state":"unavailable","at":now(),"steps":[]}
    chat = TG_GROUP or TG_CHAT
    if TG_TOKEN and chat:
        mark("notifier","running","Operator-requested paper trade lifecycle test")
        prefix = "🧪 <b>HAZWAY • SIMULATION ONLY</b>\n<b>NOT A LIVE SIGNAL — DO NOT TRADE</b>\n\n"
        messages = [
            ("ENTRY", "📈 <b>XAUUSD BUY — SIMULATED ENTRY</b>\n"
             "Example entry: 2500.00\nStop-loss: 2499.00\n"
             "TP1: 2501.00\nTP2: 2502.00\nTP3: 2503.00\n"
             "Fictional prices, not current market levels. Simulated position opened."),
            ("TP1", "✅ <b>TP1 HIT — SIMULATED</b>\n"
             "Example price: 2501.00 (+1R)\n"
             "40% closed; remaining stop moved to simulated entry (2500.00)."),
            ("TP2", "✅ <b>TP2 HIT — SIMULATED</b>\n"
             "Example price: 2502.00 (+2R)\n"
             "Further 30% closed; 30% remaining."),
            ("TP3", "🏁 <b>TP3 HIT — SIMULATED</b>\n"
             "Example price: 2503.00 (+3R)\n"
             "Remaining 30% closed. Simulated trade complete.\n"
             "Weighted result: +1.9R before costs (illustrative only).\n"
             "No actual order, paper ledger entry or performance record was created.")
        ]
        root_mid = None
        for index,(stage,body) in enumerate(messages):
            if index:
                await asyncio.sleep(3)
            step = {"stage":stage,"state":"not sent"}
            result["steps"].append(step)
            try:
                mid = await tg_send(chat,prefix+body,reply_to=root_mid,urgent=True,
                                    on_attempt=lambda attempt:step.update(attempts=attempt))
                if root_mid is None:
                    root_mid = mid
                step.update(state="telegram accepted",message_id=mid,at=now())
            except (httpx.ConnectError,httpx.ConnectTimeout,httpx.PoolTimeout) as exc:
                step.update(state="connection failed before send",error_type=type(exc).__name__)
            except Exception as exc:
                step.update(state="failed or delivery uncertain",error_type=type(exc).__name__)
            # Persist each result, but never replay a stage after an uncertain send.
            with db() as con:
                con.execute("UPDATE settings SET v=? WHERE k=?",(json.dumps(result),key))
            print("HAZWAY_TELEGRAM_LIFECYCLE_STEP",json.dumps(step),flush=True)
            if step["state"]!="telegram accepted":
                result["state"]="lifecycle incomplete"
                break
        else:
            result["state"]="telegram accepted all four stages"
        result["at"]=now()
    with db() as con:
        con.execute("UPDATE settings SET v=? WHERE k=?",(json.dumps(result),key))
    mark("notifier","ok" if result["state"]=="telegram accepted all four stages" else "failed",
         "Paper-test delivery: "+result["state"])
    print("HAZWAY_TELEGRAM_DELIVERY_TEST",json.dumps(result),flush=True)

async def deploy_verification():
    """Once per deploy: paper-mode pipeline checks, feed status, Telegram reachability.
    The Telegram delivery check goes to the owner's private chat only (never the group),
    at most once a day. No prices, IDs or credentials are stored."""
    key="deploy_verification:"+BUILD
    await asyncio.sleep(int(os.getenv("VERIFY_DELAY","240")))
    result={"at":now(),"build":BUILD,"signal_mode":SIGNAL_MODE}
    try:
        import paper_checks
        result["paper_checks"]=await asyncio.to_thread(paper_checks.run)
    except Exception as e:
        result["paper_checks"]={"failed":type(e).__name__,"detail":str(e)[:120]}
    stamp=_time.time()
    result["feed"]={k:v for k,v in FEED.status(stamp).items() if k!="events"}
    result["scanner"]={"provider":agents.LAST.get("provider"),"source":agents.LAST.get("source"),
                       "candles_age_s":round(stamp-agents.LAST["at"]) if agents.LAST.get("at") else None,
                       "last_cycle":agents.SCAN_TIMING.get("last")}
    result["quote_status"]=shared_quote().get("status")
    tg={"configured":bool(TG_TOKEN)}
    if TG_TOKEN:
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                async def call(m,b):
                    return (await c.post(f"{TG_API}/bot{TG_TOKEN}/{m}",json=b)).json()
                me=await call("getMe",{}); tg["bot_ok"]=bool(me.get("ok"))
                uid=(me.get("result") or {}).get("id")
                if TG_GROUP and uid:
                    ch=await call("getChat",{"chat_id":TG_GROUP}); tg["group_reachable"]=bool(ch.get("ok"))
                    tg["group_type"]=(ch.get("result") or {}).get("type")
                    mem=(await call("getChatMember",{"chat_id":TG_GROUP,"user_id":uid})).get("result") or {}
                    st=mem.get("status")
                    tg["bot_status_in_group"]=st
                    tg["bot_can_post_in_group"]=bool(st=="creator" or (st=="administrator" and mem.get("can_post_messages",True) is not False)
                        or (st=="member" and ((ch.get("result") or {}).get("permissions") or {}).get("can_send_messages",True)))
        except Exception as e:
            tg["error"]=type(e).__name__
        day="telegram_delivery_check:"+dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        with db() as con:
            claimed=con.execute("INSERT OR IGNORE INTO settings(k,v) VALUES(?,?)",(day,json.dumps({"build":BUILD}))).rowcount
        if TG_CHAT and str(TG_CHAT)!=str(TG_GROUP) and claimed:
            try:
                mid=await tg_send(TG_CHAT,"🧪 Delivery check after an update. Paper mode, not a trade. "
                                  "If you can read this, call alerts reach you.",urgent=True)
                tg["private_signal_path"]="telegram accepted"
                await asyncio.sleep(2)
                await tg_send(TG_CHAT,"🧪 And this reply is how trade updates (TP1, TP2, stop) arrive under a call.",
                              reply_to=mid,urgent=True)
                tg["private_update_reply_path"]="telegram accepted"
            except Exception as e:
                tg["private_delivery"]="failed: "+type(e).__name__
        elif not claimed:
            tg["private_delivery"]="already checked today"
    result["telegram"]=tg
    with db() as con:
        con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)",(key,json.dumps(result,default=str)))
    print("HAZWAY_DEPLOY_VERIFICATION",json.dumps(result,default=str),flush=True)

@app.on_event("startup")
async def _start():
    import hazway_push as P
    P.init(db)
    try:
        reset_paper_ledger_once()
    except Exception as exc:   # a failed stats reset must never stop the bot from starting
        print("HAZWAY_LEDGER_RESET_FAILED", type(exc).__name__, str(exc)[:200], flush=True)
    try:
        import playbook_alerts as PA, quant_app as QA
        async def _pb_send(title, body, event):
            try: await P.publish(db, event, title, body, ttl=900)
            except Exception as exc: print("PLAYBOOK_PUSH_FAILED", type(exc).__name__, flush=True)
            if TG_TOKEN and TG_CHAT:
                try: await tg_send(TG_CHAT, f"{title}\n{body}")
                except Exception: pass
        asyncio.create_task(PA.loop(db, lambda: QA.series("XAUUSD", 60)["rows"], _pb_send))
    except Exception as exc:
        print("PLAYBOOK_ALERTS_NOT_STARTED", type(exc).__name__, str(exc)[:120], flush=True)
    asyncio.create_task(clear_retired_telegram_calls())
    asyncio.create_task(clear_hazway_group_history_once())
    from scanner.worker_supervisor import start as continuous_start
    S_=sys.modules[__name__]
    if _start_feeds():
        continuous_start(S_,"broker_health_task",broker_health_loop)
        from agent_market_data import loop as shared_market_loop
        continuous_start(S_,"shared_market_task",lambda:shared_market_loop(S_))
    for name in ("run", "stream_scan_loop", "alpha_loop", "herald_loop", "vault_loop", "coach_loop", "intel_loop", "technical_loop", "manager_loop", "copy_loop", "health_loop", "telegram_loop"):
        _spawn(name)
    TASKS["doctor_loop"] = asyncio.create_task(doctor_loop())
    import training_center as TC
    continuous_start(S_,"training_task",lambda:TC.loop(S_))
    # Isolated regression checks never send alerts or touch the production trade ledger.
    try:
        from completion_checks import run as completion_test
        checks=await asyncio.to_thread(completion_test)
        print("V18_COMPLETION_TESTS_PASS",json.dumps(checks),flush=True)
    except Exception as e:
        print("V18_COMPLETION_TESTS_FAIL",type(e).__name__,str(e)[:100],flush=True)
    import trading_intelligence as TI
    continuous_start(S_,"intelligence_task",lambda:TI.loop(S_))
    import asia_paper as AP
    continuous_start(S_,"asia_paper_task",lambda:AP.loop(S_))
    app.state.telegram_delivery_test_task=asyncio.create_task(telegram_delivery_test())
    app.state.verification_task=asyncio.create_task(deploy_verification())
    app.state.notification_test_task=asyncio.create_task(group_notification_test())
    import news_briefing as NB
    # One event-specific briefing from December 16, never supervise/retry it
    # as a continuous worker. The recurring Herald/news jobs stay registered.
    if NB.should_schedule(S_.SIGNAL_MODE,_time.time()):
        app.state.news_briefing_task=asyncio.create_task(NB.loop(S_))
    import go_live
    continuous_start(S_,"watch_task",lambda:go_live.watch_loop(S_))
    # One bounded native historical Gold candidate challenge (no publication).
    if SIGNAL_MODE=="paper":
        from scanner.gold_candidate_challenge import run_once as gold_candidate_once
        app.state.gold_candidate_challenge_task=asyncio.create_task(gold_candidate_once(db))
        from scanner.gold_candidate_coverage import run_once as coverage_once
        app.state.gold_candidate_coverage_task=asyncio.create_task(coverage_once(db))
    # Opt-in, one bounded public-data diagnostic; never a persistent collector.
    if os.getenv("HAZWAY_ORDERFLOW_PROBE_RUN") and SIGNAL_MODE == "paper":
        try:
            from scanner.orderflow_probe import run_once as orderflow_probe_once
            app.state.orderflow_probe_task=asyncio.create_task(orderflow_probe_once(db,os.getenv("HAZWAY_ORDERFLOW_PROBE_RUN"),ORDERFLOW_PROBE))
        except Exception:
            ORDERFLOW_PROBE["status"]="optional_probe_not_started"


def client_ip(req: Request) -> str:
    fwd = req.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else (req.client.host if req.client else "")

# Separate read-only TradingView indicator bridge; never routes to process().
SDP_SNAPSHOTS = {}
SDP_BRIDGE_TOKEN = os.getenv("SDP_BRIDGE_TOKEN", "")
def sdp_snapshots():
    stamp = _time.time()
    return {k:{**v,"fresh":-5<=stamp-v["bar_close"]<=int(k)*60+90,
               "age_s":max(0,round(stamp-v["bar_close"]))}
            for k,v in SDP_SNAPSHOTS.items()}

@app.post("/webhook/sdp-v4")
async def sdp_v4_webhook(req: Request):
    import hmac
    from sdp_bridge import parse_snapshot
    if not SDP_BRIDGE_TOKEN:
        raise HTTPException(503,"SDP bridge not configured")
    raw=bytearray()
    async for chunk in req.stream():
        if len(raw)+len(chunk)>16000:
            raise HTTPException(413,"snapshot too large")
        raw.extend(chunk)
    try:
        payload=json.loads(raw)
        if not isinstance(payload,dict): raise ValueError("invalid snapshot")
    except (ValueError,TypeError):
        raise HTTPException(400,"invalid snapshot")
    token=payload.pop("token",None)
    if not isinstance(token,str) or not hmac.compare_digest(token.encode(),SDP_BRIDGE_TOKEN.encode()):
        raise HTTPException(401,"invalid bridge token")
    try:
        row=parse_snapshot(payload)
    except (ValueError,TypeError,KeyError,OverflowError):
        raise HTTPException(400,"invalid or stale SDP snapshot")
    key=str(row["tf"])
    previous=SDP_SNAPSHOTS.get(key)
    if previous and row["bar_close"]<=previous["bar_close"]:
        return {"ok":True,"ignored":"duplicate or older snapshot"}
    SDP_SNAPSHOTS[key]=row
    agents.INTEL["sdp_v4"]=sdp_snapshots()
    return {"ok":True,"mode":"evidence only","tf":row["tf"],"bar_close":row["bar_close"]}

@app.get("/api/sdp-v4")
def sdp_v4_api(request: Request):
    from desk_market_projection import public_sdp
    private=broker_display_enabled() and broker_authorized(request)
    snapshots=sdp_snapshots()
    return JSONResponse({"configured":bool(SDP_BRIDGE_TOKEN),"snapshots":snapshots if private else public_sdp(snapshots),
                         "mode":"read-only indicator evidence","server_time":now(),"prices_private":not private},
                        headers={"Cache-Control":"private, no-store","Vary":"Cookie"})

@app.post("/webhook")
async def webhook(req: Request):
    import hmac
    # Never accept the example/default password, even if it was set explicitly.
    if not SECRET.strip() or SECRET.strip().lower() == "change-me":
        raise HTTPException(503, "TradingView webhook secret not configured")
    ip = client_ip(req)
    if TV_IP_ONLY and ip not in TV_IPS:
        mark("listener", "failed", f"blocked sender {ip} (not TradingView)")
        raise HTTPException(403, "not tradingview")
    raw = bytearray()  # TradingView may send text/plain or JSON; enforce a streaming limit.
    async for chunk in req.stream():
        if len(raw) + len(chunk) > 16000:
            raise HTTPException(413, "webhook payload too large")
        raw.extend(chunk)
    try:
        sig = json.loads(raw)
        if not isinstance(sig, dict):
            raise ValueError("webhook requires a JSON object")
    except (ValueError, RecursionError):
        mark("listener", "failed", "bad JSON from TradingView")
        raise HTTPException(400, "bad json")
    supplied = sig.pop("secret", None)
    if not isinstance(supplied, str) or not hmac.compare_digest(supplied.encode("utf-8", "surrogatepass"), SECRET.encode()):
        mark("listener", "failed", "wrong secret — check the indicator input")
        raise HTTPException(401, "bad secret")
    missing = [k for k in ("symbol", "tf", "side", "entry", "sl", "tp1", "tp2", "risk_pips") if k not in sig]
    if missing:
        raise HTTPException(400, f"missing {missing}")
    try:
        validate_signal(sig)
    except (ValueError, TypeError, OverflowError) as exc:
        raise HTTPException(400, str(exc)) from exc
    key = (sig["symbol"], sig["side"], sig.get("time"), sig["entry"])
    if key in SEEN:
        return {"ok": True, "duplicate": True}
    SEEN.append(key)
    TV.update(last_alert=now(), from_tradingview=ip in TV_IPS)
    mark("listener", "ok", f"got {sig['side']} {sig['symbol']} @ {sig['entry']}" + ("" if ip in TV_IPS else " (test)"))
    # Evidence only. Do not turn a standalone indicator alert into a call.
    stamp=_time.time()
    try:
        t=float(sig.get("time") or 0)
        if t>1e12:t/=1000
        if not -5<=stamp-t<=150: raise ValueError()
    except (ValueError,TypeError,OverflowError):
        return {"ok":True,"held":"stale or missing confirmation timestamp"}
    agents.INTEL["tradingview_candidate"]={k:sig[k] for k in ("symbol","tf","side","entry","sl","tp1","tp2","risk_pips")}
    agents.INTEL["tradingview_candidate"]["confirmed_at"]=t
    return {"ok": True,"mode":"evidence only; independent scanner approval required"}

@app.post("/api/research")
async def research(req: Request):
    """Authenticated research claims only; no independent validation or promotion."""
    import hmac
    import research_inbox as RI
    key = os.getenv("RESEARCH_KEY", "")
    if not key:
        raise HTTPException(403, "research inbox closed: set RESEARCH_KEY")
    raw=bytearray()
    async for chunk in req.stream():
        if len(raw)+len(chunk)>RI.MAX_BODY:
            raise HTTPException(413, "research input exceeds 64 KB")
        raw.extend(chunk)
    try:
        r=json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(400, "bad json")
    if not isinstance(r,dict):
        raise HTTPException(400, "expected a JSON object")
    supplied=r.pop("key",None)
    try:
        authorized=isinstance(supplied,str) and hmac.compare_digest(supplied.encode(),key.encode())
    except UnicodeError:
        authorized=False
    if not authorized:
        raise HTTPException(401, "bad key")
    received=dt.datetime.now(dt.timezone.utc)
    try:
        claim=RI.normalize(r,received.date())
    except (ValueError,TypeError,OverflowError,RecursionError):
        raise HTTPException(422,"invalid research fields")
    with db() as con:
        research_id,duplicate=RI.store(con,claim,received)
    if not duplicate:
        mark("researcher","ok",f"Received unverified research: {claim['strategy'][:100]}")
    return {"ok":True,"research_id":research_id,"duplicate":duplicate,"validation_state":"unverified"}


def SG_session():
    import strategies as SG, time as t
    return SG.session_of(t.time())

def _leaderboard():
    try:
        import strategies as SG
        from paper_lineup import effective_armed
        st=agents.get_settings(sys.modules[__name__])
        session=SG_session()
        armed=effective_armed(st,SG.LINEUP)
        lb=dict(st.get("leaderboard") or {})
        calling=armed.get(session,[])
        lb.update({"active":calling[0] if calling else None,"calling":calling,"by_session":armed,
                   "session":session,"total":len(SG.LINEUP),"armed_count":len(calling),
                   "signal_mode":SIGNAL_MODE,"paper_lineup":st.get("paper_lineup")})
        return lb
    except Exception as exc:
        print("HAZWAY_LINEUP_API_ERROR",type(exc).__name__,flush=True)
        return None

def research_rows(n=30):
    with db() as con:
        import research_inbox as RI
        return RI.recent(con,n)


def market_bias():
    """One read of the market for the page colours: price structure counts double, then dollar/yields, ETF flows,
    real yields and the retail crowd (read against). Green = bullish, red = bearish, neither = neutral."""
    it = agents.INTEL; parts = []
    def b(x): return 1 if x == "BULLISH" else -1 if x == "BEARISH" else 0
    for key, label, w in (("structure", "price structure", 2), ("macro", "dollar & yields", 1), ("etf", "ETF flows", 1),
                          ("real_yields", "real yields", 1), ("crowd", "retail crowd (faded)", 1)):
        x = (it.get(key) or {}).get("bias")
        if x: parts.append({"name": label, "bias": x, "w": w})
    score = sum(b(p["bias"]) * p["w"] for p in parts)
    bias = "BULLISH" if score >= 2 else "BEARISH" if score <= -2 else "NEUTRAL"
    return {"bias": bias, "score": score, "parts": parts,
            "why": ", ".join(f"{p['name']} {p['bias'].lower()}" for p in parts if p["bias"] in ("BULLISH", "BEARISH")) or "no clear lean"}

def broker_display_enabled():
    return os.getenv("OANDA_CHART_DISPLAY","0")=="1"

def broker_public_status():
    b=BROKER.snapshot()
    # Connection diagnostics only; no price, tick bars or cross-provider price
    # differences on publicly reachable endpoints.
    return {k:v for k,v in b.items() if k not in ("quote","bars","p95_price_difference")}

def broker_authorized(request):
    from broker_access import valid_session
    return valid_session(os.getenv("OANDA_CHART_ACCESS_PASSWORD",""),
                         request.cookies.get("hazway_broker_session",""),_time.time())

@app.get("/notifications/sign-in",response_class=HTMLResponse)
@app.get("/broker-access",response_class=HTMLResponse)
async def broker_access_page():
    from broker_access import form_token
    token=form_token(os.getenv("OANDA_CHART_ACCESS_PASSWORD",""),_time.time())
    response=HTMLResponse("""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sign in to Hazway</title></head><body style="background:#101923;color:#f0f7ff;font:18px system-ui;padding:24px;max-width:420px;margin:auto"><h2>Sign in to Hazway</h2><p>Use your Hazway chart password. This device then stays signed in for 90 days. Never enter your broker password or API key here.</p><form method="post"><input type="hidden" name="form_token" value="FORM_TOKEN"><label for="password">Hazway chart password</label><input type="password" id="password" name="password" required autocomplete="current-password" style="display:block;width:100%;box-sizing:border-box;padding:12px;margin:12px 0;font-size:17px"><button style="padding:14px;width:100%;font:600 17px system-ui;border:0;border-radius:8px;background:#ffad66;color:#160e00">Sign in</button></form><p><a style="color:#98caff" href="/city">Continue without signing in</a></p></body></html>""".replace("FORM_TOKEN",token),headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer","X-Frame-Options":"DENY"})
    response.set_cookie("hazway_login_form",token,max_age=600,secure=True,httponly=True,samesite="strict")
    return response

@app.post("/notifications/sign-in")
@app.post("/broker-access")
async def broker_access_login(request: Request):
    import hmac
    from urllib.parse import parse_qs
    from broker_access import issue_session,valid_origin,valid_form_token,TTL
    from fastapi.responses import RedirectResponse
    expected=os.getenv("OANDA_CHART_ACCESS_PASSWORD","")
    if not broker_display_enabled() or len(expected)<16:
        raise HTTPException(503,"Private chart access is not configured")
    # Bound request size and require same-origin browser form.
    origin=request.headers.get("origin")
    if origin and origin!="null" and not valid_origin(origin):
        raise HTTPException(403,"Invalid origin — open Hazway in Safari")
    if not request.headers.get("content-type","").startswith("application/x-www-form-urlencoded"):
        raise HTTPException(415,"Form required")
    body=await request.body()
    if len(body)>2048:
        raise HTTPException(413,"Form too large")
    fields=parse_qs(body.decode("utf-8","replace"))
    form=fields.get("form_token",[""])[0]
    if not valid_form_token(expected,form,_time.time()) or not hmac.compare_digest(form,request.cookies.get("hazway_login_form","")):
        raise HTTPException(403,"Login form expired — reopen the sign-in page")
    supplied=fields.get("password",[""])[0]
    if not hmac.compare_digest(expected.encode(),supplied.encode()):
        await asyncio.sleep(1)
        raise HTTPException(403,"Incorrect chart password")
    response=RedirectResponse("/quant" if request.query_params.get("next")=="quant" else "/scanner" if request.query_params.get("next")=="scanner" else "/notifications/" if request.url.path=="/notifications/sign-in" or parse_qs(body.decode("utf-8","replace")).get("next",[""])[0]=="notifications" or request.query_params.get("next")=="notifications" else "/city",status_code=303,headers={"Cache-Control":"no-store"})
    response.set_cookie("hazway_broker_session",issue_session(expected,_time.time()),
        max_age=TTL,secure=True,httponly=True,samesite="strict")
    response.delete_cookie("hazway_login_form",secure=True,httponly=True,samesite="strict")
    return response

async def group_notification_test():
    request_id=os.getenv("HAZWAY_GROUP_NOTIFICATION_TEST","").strip()
    if not request_id or not TG_TOKEN or not TG_GROUP: return
    key="group_notification_test:"+request_id[:100]
    with db() as con:
        claimed=con.execute("INSERT OR IGNORE INTO settings(k,v) VALUES(?,?)",(key,"claimed")).rowcount
    if not claimed: return
    try:
        mid=await tg_send(TG_GROUP,"🔔 <b>HAZWAY NOTIFICATION TEST</b>\nTest only — no trade. Approved paper signals and position updates will be posted here when valid setups occur.",urgent=True)
        result={"state":"telegram accepted","message_id":mid,"at":now()}
        mark("notifier","ok","Group notification test accepted by Telegram")
    except Exception as exc:
        result={"state":"failed or uncertain","error_type":type(exc).__name__,"at":now()}
        mark("notifier","failed","Group notification test failed: "+type(exc).__name__)
    with db() as con: con.execute("UPDATE settings SET v=? WHERE k=?",(json.dumps(result),key))
    print("HAZWAY_GROUP_NOTIFICATION_TEST",json.dumps(result),flush=True)

async def broker_health_loop():
    while True:
        print("HAZWAY_BROKER_HEALTH",json.dumps(broker_public_status()),flush=True)
        await asyncio.sleep(30)

@app.get("/api/disk")
def api_disk(request: Request):
    """Private aggregate storage diagnostic; never expose paths or walk files."""
    if not broker_authorized(request):
        raise HTTPException(401,"Sign in to Hazway to see storage diagnostics")
    import shutil
    du=shutil.disk_usage(os.path.dirname(os.path.abspath(DB_PATH)))
    mb=lambda n:round(n/2**20,1)
    return JSONResponse({"total_mb":mb(du.total),"used_mb":mb(du.used),"free_mb":mb(du.free),
        "scope":"aggregate volume utilization only"},headers={"Cache-Control":"no-store"})

@app.get("/api/live-quote")
async def live_quote(request: Request, display: bool = False, tf: int = 5):
    # Lightweight endpoint: no database work or provider request per browser poll.
    q=shared_quote()
    prov=q.get("provider") or "twelve_data"
    bars=(STREAM.snapshot()["bars"] if prov=="twelve_data" else FEED.bars(prov)) if q.get("streaming") else {}
    feed_id=("oanda_"+(BROKER.environment or "practice")) if prov=="oanda" else prov
    if not (broker_display_enabled() and broker_authorized(request)):
        # Licensed broker prices stay private: a signed-out viewer gets no price at all.
        q={"price":None,"status":"PRIVATE FEED","source":"OANDA","streaming":False}
        bars={}; feed_id="private"
    if display and broker_display_enabled() and broker_authorized(request) and agents.market_status()[0]:
        b=BROKER.snapshot()
        if b["fresh"] and BROKER.chart_snapshot(tf):
            row=b["quote"]
            q={**row,"source":b["source"],"status":"STREAMING","streaming":True,
               "age_s":b["age_s"],"display_only":True,"seq":b["valid"]}
            bars=b["bars"]
            feed_id="oanda_"+(BROKER.environment or "practice")
    return JSONResponse({"quote":q,"bars":bars,"feed_id":feed_id,
                         "display_only":feed_id.startswith("oanda_"),
                         "sdp_v4":{}},
                         headers={"Cache-Control":"no-store"})

def stream_quote(owner, sym="XAUUSD"):
    """Owner-only OANDA live prices. Gold must use the primary broker stream, never a substitute."""
    if not owner or not broker_display_enabled():
        return None
    now = _time.time()
    if sym == "XAUUSD":
        q = BROKER.quote
        if not q or BROKER.state != "connected":
            return None
        price_key, time_key = "price", "timestamp"
    else:
        sc = globals().get("SCANNER")
        m = sc.src.markets.get(sym) if sc else None
        q = (m.quote if m else None) or {}
        if not m or m.source != "oanda" or not q.get("streaming") or not q.get("tradeable"):
            return None
        price_key, time_key = "mid", "ts"
    try:
        price, timestamp, received = (float(q[k]) for k in (price_key, time_key, "received_at"))
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not all(map(math.isfinite, (price, timestamp, received))) or price <= 0:
        return None
    if not (-3 <= now - timestamp <= 15 and 0 <= now - received <= 15):
        return None
    return {"sym": sym, "price": price, "timestamp": timestamp, "source": "OANDA"}

@app.get("/api/live-stream")
async def live_stream(request: Request, syms: str = "XAUUSD"):
    """Every price change, pushed to the chart the moment it arrives (checked 25 times a second)."""
    want = [s for s in dict.fromkeys(syms.split(",")) if s in quant_app.SYMS][:8] or ["XAUUSD"]
    async def ticks():
        last, began, checked, beat, owner = {}, _time.time(), 0.0, 0.0, False
        yield "retry: 1000\n\n"
        while _time.time() - began < 600 and not await request.is_disconnected():   # the browser reconnects by itself
            now = _time.time()
            if now - checked > 30:
                checked, owner = now, bool(broker_authorized(request))
            for sym in want:
                q = stream_quote(owner, sym)
                if q and (q["price"], q["timestamp"]) != last.get(sym):
                    last[sym], beat = (q["price"], q["timestamp"]), now
                    yield "data: " + json.dumps(q) + "\n\n"
            if now - beat > 10:
                beat = now
                yield ": still here\n\n"
            await asyncio.sleep(0.04)
    return StreamingResponse(ticks(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Vary": "Cookie"})

def desk_roster():
    from desk_accountability import roster, age_of
    stamp=_time.time()
    workers={k:("stopped" if t.done() else "running") for k,t in TASKS.items()}
    age=age_of(TG_HEALTH.get("last_ok"),stamp)
    return roster(AGENTS,agents.EVIDENCE_STAMPS,workers,agents.NEWS,shared_quote(),
                  agents.market_status()[0],stamp,telegram_ok=age is not None and age<=420 and not TG_HEALTH.get("down_since"))

@app.get("/api/desk/forward")
def desk_forward_api(request: Request):
    from desk_forward import report
    with db() as con:
        result=dict(report(con))
    result["quote"]=shared_quote()
    result["head_comparison"]=agents.INTEL.get("head_comparison")
    return _desk_read_response(request, result)

@app.get("/api/desk/roles")
def desk_roles_api(request: Request):
    return _desk_read_response(request, desk_roster())

@app.get("/api/desk/strategy-direct")
def strategy_direct_api(request: Request):
    S=sys.modules[__name__]
    import trade_quality as TQ
    from structure_gate import config as structure_config
    from precision_engine import report as precision_report
    with db() as con:
        quality=TQ.report(con)
        precision=precision_report(con)
    return _desk_read_response(request,{"precision":precision,"enabled":SD.enabled(SIGNAL_MODE),"mode":SIGNAL_MODE,
        "recent":SD.recent(S),"comparison":SD.report(S),"quality":quality,"structure_policy":structure_config()},kind="direct")

@app.get("/static/timeframe-review.js")
def timeframe_review_script():
    return FileResponse(HERE / "static" / "timeframe-review.js",media_type="application/javascript",headers={"Cache-Control":"no-store"})

@app.get("/api/desk/timeframes")
def timeframe_api(request: Request):
    import timeframe_review as MTF
    with db() as con: comparison=MTF.report(con)
    from structure_gate import config as structure_config
    return _desk_read_response(request,{"current":agents.INTEL.get("timeframe_review"),"comparison":comparison,
        "structure_policy":structure_config(),"last_structure_gate":agents.INTEL.get("structure_gate")},kind="timeframes")

@app.get("/api/desk/precision")
def precision_api(request: Request):
    from precision_engine import report
    with db() as con: data=report(con)
    return _desk_read_response(request,{"current":agents.INTEL.get("precision_entry"),**data},kind="precision")

@app.get("/api/desk/quality")
def trade_quality_api(request: Request):
    import trade_quality as TQ
    with db() as con: return _desk_read_response(request,TQ.report(con),kind="quality")

@app.get("/api/chart-trades")
def chart_trades_api(request: Request, sym: str = "XAUUSD"):
    """Hazway Auto's paper trades for one market, for HazView. Prices of an open trade are for the owner only."""
    import mainframe
    keys = ("id", "side", "status", "setup", "entry", "sl", "tp1", "opened", "closed_at", "auto_r", "live_r", "trail_stop", "exit_plan", "mark_at", "mark_status", "mark_age_s", "mark_source", "quote_status", "quote_at", "quote_source", "quote_basis", "now", "open_realized_r")
    private = broker_authorized(request)
    market_rows = mainframe.chart_trades(sys.modules[__name__], private, symbol=sym)
    rows = [{k: r.get(k) for k in keys} for r in market_rows]
    if not private:
        for row in rows:
            for k in ("entry", "sl", "tp1", "trail_stop"):
                row[k] = None
    from scanner import book as B, history as H
    done = B.rows(db, "SELECT closed,r FROM scanner_paper WHERE sym=? AND status!='OPEN' AND r IS NOT NULL AND closed IS NOT NULL AND closed<=? AND (opened>=? OR closed>=?)", (sym, _time.time(), H.FRESH, H.FRESH))
    midnight = dt.datetime.now(B.UK).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    book = {"per": round(B.PAPER_BALANCE * B.rules()["risk_pct"] / 100, 2), "total_r": round(sum(t["r"] for t in done), 3), "today_r": round(sum(t["r"] for t in done if t["closed"] >= midnight), 3),
            "closed": len(done), "wins": sum(t["r"] > 0 for t in done)}
    from scanner import chart_positions
    broker = chart_positions.snapshot(globals().get("SCANNER"), sym, _time.time(), private)
    return JSONResponse({"trades": rows, "book": book, "positions_private": not private, "broker": broker}, headers={"Cache-Control": "no-store", "Vary": "Cookie"})

@app.get("/api/zone-watch-outcomes")
def zone_watch_outcomes_api(request: Request):
    """Private: how entering at each WATCH touch would have gone. Records only; never trades."""
    if not broker_authorized(request):
        return JSONResponse({"detail": "Sign in first"}, status_code=401,
                            headers={"Cache-Control": "no-store", "Vary": "Cookie"})
    from scanner import live_zone_watch
    return JSONResponse(live_zone_watch.outcome_summary(db), headers={"Cache-Control": "no-store", "Vary": "Cookie"})

@app.get("/api/chart-markers")
def chart_markers_api(request: Request, sym: str = "XAUUSD", since: float = 0, shared: bool = False):
    """Private historical and forward gold markers; never executes any trades."""
    if not broker_authorized(request):
        return JSONResponse({"detail": "Sign in first"}, status_code=401,
                            headers={"Cache-Control": "no-store", "Vary": "Cookie"})
    from scanner.hazview_markers import projection
    if not __import__("math").isfinite(since) or since < 0:
        return JSONResponse({"detail": "Invalid start time"}, status_code=400,
                            headers={"Cache-Control": "no-store", "Vary": "Cookie"})
    watch = getattr(getattr(globals().get("SCANNER"),"zone_watch",None),"zone_snapshot",{})
    snapshot = dict(watch) if sym=="XAUUSD" else {}
    plan=None
    if shared and sym=="XAUUSD" and broker_display_enabled():
        try:
            from trade_room import shared_snapshot
            p=shared_snapshot(sys.modules[__name__])["shared_plan"]
            plan={k:p.get(k) for k in ("snapshot_id","as_of","state","poi","verdict","reaction")}
        except Exception:pass
    return JSONResponse({"shared_plan":plan,"markers": projection(db, since) if sym == "XAUUSD" else [],
                         "scanner_zones": snapshot.get("zones",[]),
                         "zones_as_of": snapshot.get("as_of"),
                         "zones_checked_at": snapshot.get("checked_at"),
                         "note": "Recorded entries only; research and rejected observations are hypothetical, not fills."},
                        headers={"Cache-Control": "no-store", "Vary": "Cookie"})


@app.get("/api/state")
def state_api(request: Request, book: str = "auto"):
    """Everything the desks show. Trades and results are Hazway Auto's; ?book=gold is the gold signal bot's own ledger, for its own pages."""
    out = state()
    if book != "gold":
        import mainframe
        got = mainframe.state(sys.modules[__name__], broker_display_enabled() and broker_authorized(request)); log = got.pop("auto_log")
        out = {**out, **got, "strategy_direct": {**out["strategy_direct"], "recent": []}, "events": log + out["events"], "trade_source": "Hazway Auto"}
    from scanner.gold_candidate_registry import catalog as candidate_catalog
    out = {**out, "candidate_registry": candidate_catalog(db)}
    return _desk_read_response(request, out)

def _desk_read_response(request, out, *, kind=None):
    # Same entitlement as /api/live-quote and /api/desk/scanner-chart.
    from desk_market_projection import public_snapshot, public_desk_report
    from fastapi.encoders import jsonable_encoder
    private = broker_display_enabled() and broker_authorized(request)
    return JSONResponse(jsonable_encoder(out if private else public_desk_report(out,kind) if kind else public_snapshot(out)),
                        headers={"Cache-Control":"private, no-store","Vary":"Cookie"})

def state():
    sigs = recent(30)
    for x in sigs:   # attach the council's decision (from the stored call) for the desk
        try: x["raw_council"] = {k: v for k, v in (json.loads(x.get("raw") or "{}").get("council") or {}).items() if k != "votes"} or None
        except Exception: x["raw_council"] = None
    scored = [s for s in sigs if s["score"] is not None]
    return {"strategy_direct":{"enabled":SD.enabled(SIGNAL_MODE),"recent":SD.recent(sys.modules[__name__],20)}, "agents": AGENTS, "desk_roles":desk_roster(), "quote": shared_quote(), "sdp_v4": sdp_snapshots(), "tick_probe":dict(TICK_PROBE), "signals": sigs, "events": list(EVENTS), "transfers": list(DESK_TRANSFERS), "server_time": now(), "doctor": list(DOCTOR["fixes"]), "telegram": {**TG_HEALTH, "queued": len(OUTBOX)}, "training": TRAINING, "feeds": agents.INTEL.get("feeds") or {}, "chat": list(CHAT)[:80], "councils": list(agents.COUNCILS), "bias": market_bias(), "tradingview": TV, "research": research_rows(), "leaderboard": _leaderboard(), "scanner_status": dict(agents.SCAN_TIMING["last"]) if agents.SCAN_TIMING.get("last") else None, "news": agents.NEWS or None, "record": agents.track_record(sys.modules[__name__]), "paper": agents.paper_account(sys.modules[__name__], gbpusd()), "accuracy": agents.get_settings(sys.modules[__name__]).get("agent_accuracy") or {},
        "waiting": [{"side": w["sig"]["side"], "entry": w["sig"]["entry"], "strat": w["strat"], "until": w["until"]} for w in agents.WAITING.values()], "intel": agents.INTEL or None, "agent_log": {k: list(v) for k, v in AGENT_LOG.items()}, "market": dict(zip(("open", "note"), agents.market_status())), "server_time": now(), "copy_board": _settings_get("copy_board"),
            "stats": {"total": len(sigs),
                      "buys": sum(s["side"] == "BUY" for s in sigs),
                      "sells": sum(s["side"] == "SELL" for s in sigs),
                      "avg_score": round(sum(s["score"] for s in scored) / len(scored), 1) if scored else None}}

CHART_CACHE = {}
BASE_CACHE = {"at": 0, "c": None, "source": None, "quote_at": None}
ONE_MIN = {"at": 0, "c": None}
FOUR_H = {"at": 0, "c": None, "source": None}

async def fetch_candles(interval="5min", size=500):
    """Twelve Data is switched off. Kept so an old caller fails closed instead of crashing on a missing name."""
    raise RuntimeError("Twelve Data is switched off: prices come from OANDA")

def _settings_get(k):
    try:
        with db() as con:
            r = con.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else None
    except Exception:
        return None

def _bars(c, tf):
    """5-min candles -> tf-min candles for display (keeps the bar that is still forming)."""
    if tf == 5: return c
    out, cur = [], None
    for x in c:
        b = x["time"] - x["time"] % (tf * 60)
        if cur and cur["time"] == b:
            cur["high"] = max(cur["high"], x["high"]); cur["low"] = min(cur["low"], x["low"]); cur["close"] = x["close"]
        else:
            cur = {"time": b, "open": x["open"], "high": x["high"], "low": x["low"], "close": x["close"]}; out.append(cur)
    return out

def _bars_from_minutes(c, tf):
    out, cur = [], None
    for x in c:
        b = x["time"] - x["time"] % (tf * 60)
        if cur and cur["time"] == b:
            cur["high"] = max(cur["high"], x["high"]); cur["low"] = min(cur["low"], x["low"]); cur["close"] = x["close"]
        else:
            cur = {**x,"time":b}; out.append(cur)
    return out

def _spot_snapshot():
    cache = agents.LAST
    if cache.get("source")!="spot" or cache.get("err") or not cache.get("c") or not cache.get("c1"):
        return None
    if _time.time() - cache.get("at",0) > 180:
        return None
    return cache

def shared_quote(*, include_spread=False):
    """Latest scanner spot sample; never silently substitute futures or an older timeframe."""
    cache=agents.LAST
    stamp=_time.time()
    open_=agents.market_status()[0]
    prov=cache.get("provider")
    if getattr(FEED,"order",[])==["oanda"] and (prov!="oanda" or cache.get("source")!="spot"):
        return {"price":None,"status":"UNAVAILABLE" if open_ else "MARKET CLOSED","source":"OANDA XAU_USD","streaming":False,"provider":"oanda"}
    if prov=="oanda" and cache.get("source")=="spot":
        label=cache.get("provider_label") or prov
        q=FEED.quote(prov,stamp) if open_ else None
        if q:
            out={"price":q["price"],"status":"STREAMING","source":label,"streaming":True,"provider":prov,
                 "timestamp":q["timestamp"],"received_at":q["received_at"],"seq":q.get("seq",0),
                 "age_s":max(0,round(stamp-q["timestamp"],2))}
            # Internal stop planner only. Keep the public quote contract unchanged.
            if include_spread and "bid" in q and "ask" in q:
                out.update(bid=q["bid"],ask=q["ask"])
            return out
        # Never borrow another provider's quote for this provider's candles.
        return {"price":None,"status":"STALE" if open_ else "MARKET CLOSED","source":label,"streaming":False,"provider":prov}
    stream=STREAM.snapshot(stamp)
    if open_ and stream["fresh"]:
        q=stream["quote"]
        return {"price":q["price"],"status":"STREAMING","source":stream["source"],"streaming":True,"provider":"twelve_data",
                "timestamp":q["timestamp"],"received_at":q["received_at"],"seq":q["seq"],
                "age_s":max(0,round(stamp-q["timestamp"],2))}
    spot=_spot_snapshot()
    if not spot:
        return {"price":None,"status":"UNAVAILABLE" if open_ else "MARKET CLOSED","source":"Twelve Data spot","streaming":False}
    row=spot["c1"][-1]
    age=max(0,int(stamp-(row["time"]+60)))
    lag=max(0,int(stamp-(row["time"]+60)))
    if not math.isfinite(float(row["close"])) or row["close"]<=0:
        return {"price":None,"status":"INVALID PRICE","source":"Twelve Data spot","streaming":False}
    status="MARKET CLOSED" if not open_ else "STALE" if lag>120 else "POLLED SPOT"
    return {"price":row["close"],"status":status,"source":"Twelve Data spot","streaming":False,
            "fetched_at":dt.datetime.fromtimestamp(spot["at"],dt.timezone.utc).isoformat(),
            "bar_time":row["time"],"age_s":age,"bar_lag_s":lag,
            "confirmed_5m_close":spot["c"][-1]["close"]}

async def _base_candles():
    """Gold 5-minute candles for the desk chart: the scanner's own, else fetched from OANDA."""
    spot = _spot_snapshot()
    if spot:
        return spot["c"], spot.get("provider_label") or "OANDA XAU_USD", spot["at"], spot["c1"]
    if not (BASE_CACHE["c"] and _time.time() - BASE_CACHE["at"] < 60):
        c = agents.to_candles(await asyncio.to_thread(agents._yf, "1mo", "5m"))
        BASE_CACHE.update(at=_time.time(), c=c, source="OANDA XAU_USD")
    return BASE_CACHE["c"], BASE_CACHE["source"], BASE_CACHE["at"], None

def _chart_price_meta(source, fetched_at, last_bar, interval):
    # Bar time is not a tick timestamp; report both distinctly.
    now_s = _time.time()
    age = max(0, round(now_s-fetched_at))
    lag = max(0, round(now_s-(last_bar+interval*60)))
    market_open = agents.market_status()[0]
    status = "MARKET CLOSED" if not market_open else "STALE" if age>180 or lag>180 else "POLLED SPOT"
    return {"feed":source,"feed_status":status,"price_fetched_at":dt.datetime.fromtimestamp(fetched_at,dt.timezone.utc).isoformat(),
            "price_bar_time":last_bar,"price_bar_interval":interval,"fetch_age_s":age,"bar_lag_s":lag,"streaming":False}

@app.get("/api/chart")
async def chart(request: Request, tf: int = 5, display: bool = False):
    tf = tf if tf in (1, 5, 15, 60, 240) else 5
    if not (broker_display_enabled() and broker_authorized(request)):
        return JSONResponse({"ok":False,"error":"Sign in to see OANDA prices","sign_in":"/broker-access"},headers={"Cache-Control":"no-store","Vary":"Cookie"})
    if display and broker_display_enabled() and broker_authorized(request) and agents.market_status()[0] and BROKER.snapshot()["fresh"]:
        broker_chart=BROKER.chart_snapshot(tf)
        if broker_chart:
            return JSONResponse(broker_chart,headers={"Cache-Control":"private, no-store","Vary":"Cookie"})
    hit = CHART_CACHE.get(tf)
    if hit and _time.time() - hit["at"] < 10 and hit.get("scanner_at")==agents.LAST.get("at") and hit.get("scanner_error")==agents.LAST.get("err"):
        return hit["data"]
    try:
        import strategies as SG
        base, source, fetched_at, minutes = await _base_candles()
        display_base = base
        if minutes:
            # Forming display bar is separate from the strategy history.
            display_base = _bars_from_minutes(minutes, 5)
        price_bar, price_interval = (minutes[-1]["time"], 1) if minutes else (base[-1]["time"], 5)
        lb = _leaderboard() or {}
        calling = [n for n in (lb.get("by_session") or {}).get(lb.get("session"), []) if n in SG.LINEUP] or \
                  [n for n in (lb.get("calling") or []) if n in SG.LINEUP]
        long5 = agents.LAST.get("c5_long") if agents.LAST.get("provider")=="oanda" else None
        if tf == 240 and long5 and minutes:
            # Same-provider 4H bars: long five-minute history plus newer closed minutes.
            recent5 = [x for x in _bars_from_minutes(minutes, 5) if x["time"] > long5[-1]["time"]]
            bars = _bars(list(long5) + recent5, 240)
        elif tf == 240:   # 4-hour view: its own longer history (one request, cached 5 min)
            if not FOUR_H["c"] or _time.time() - FOUR_H["at"] > 300:
                c4 = _bars(agents.to_candles(await asyncio.to_thread(agents._yf, "6mo", "1h")), 240)
                FOUR_H.update(at=_time.time(), c=c4, source="OANDA XAU_USD")
            bars = FOUR_H["c"]
            if source==FOUR_H["source"] and minutes:
                # Replace only the current 4H bar with newer same-source minutes.
                recent = _bars_from_minutes(minutes, 240)
                if recent and recent[-1]["time"] >= bars[-1]["time"]:
                    bars = [x for x in bars if x["time"] < recent[-1]["time"]] + [recent[-1]]
            else:
                source, fetched_at, price_bar, price_interval = FOUR_H["source"], FOUR_H["at"], bars[-1]["time"], 240
        elif tf == 1:   # 1-minute view needs its own feed
            bars = minutes
            if not bars:
                if not ONE_MIN["c"] or _time.time()-ONE_MIN["at"]>60:
                    ONE_MIN.update(c=agents.to_candles(await asyncio.to_thread(agents._yf,"2d","1m")),at=_time.time(),source="OANDA XAU_USD")
                bars,source,fetched_at=ONE_MIN["c"],ONE_MIN["source"],ONE_MIN["at"]
                price_bar,price_interval=bars[-1]["time"],1
        else:
            bars = _bars(display_base, tf)
        keep = {1: 900, 5: 1400, 15: 700, 60: 400, 240: 300}[tf]
        bars = bars[-keep:]; t0 = bars[0]["time"]
        floor_t = lambda t: t - t % (tf * 60)
        sigs, markers = [], []
        for n in calling:
            short = n.split(" (")[0]
            mode = ((_settings_get("entry_mode")) or {}).get(n, "market")
            if mode != "market": short += " · Fib"
            for x in SG.signals(n, base, mode, agents.LAST.get("c1")):
                if x["time"] < t0: continue
                sigs.append({**x, "strategy": n})
                markers.append({"time": floor_t(x["time"]), "position": "belowBar" if x["side"] == "BUY" else "aboveBar",
                                "color": "#3dffa2" if x["side"] == "BUY" else "#ff4d6d",
                                "shape": "arrowUp" if x["side"] == "BUY" else "arrowDown", "text": f"{x['side']} · {short}"})
        sigs.sort(key=lambda x: x["time"])
        res = {"signals": sigs, "markers": [], "lines": [], "armed": None}   # chart arrows = only trades the team approved and called
        # trades the crew actually called: gold arrows + entry/SL/TP lines for the latest open one
        called = []
        with db() as con:
            for r in con.execute("SELECT side, entry, sl, tp1, tp2, setup, status, raw, r_out FROM signals ORDER BY id DESC LIMIT 50"):
                try: t = int(json.loads(r[7] or "{}").get("time") or 0)
                except Exception: t = 0
                if t >= t0:
                    called.append({"time": t, "side": r[0], "entry": r[1], "sl": r[2], "tp1": r[3], "tp2": r[4],
                                   "setup": r[5], "status": r[6] or "OPEN", "r_out": r[8]})
        R_OF = {"TP2": 2.5, "BE": 1.0, "BE0": 0.0, "SL": -1.0, "TP1": 1.0, "EOD": 0.0}
        for x in called:
            risk_p = abs(x["entry"] - x["sl"]) / PIP if x["entry"] and x["sl"] else 0
            import paper_lineup as PL
            r = PL.r_of(x["status"], x["setup"], x.get("r_out")) if x["status"] in R_OF else None
            txt = f"CALLED {x['side']}" if r is None else f"{x['status']} {r:+.1f}R ({r * risk_p:+.0f} pips)" + (" so far" if x["status"] == "TP1" else "")
            col = "#ffd166" if r is None else ("#3dffa2" if r > 0 else "#ff4d6d")
            res["markers"].append({"time": floor_t(x["time"]), "position": "belowBar" if x["side"] == "BUY" else "aboveBar",
                                   "color": col, "shape": "arrowUp" if x["side"] == "BUY" else "arrowDown", "text": txt})
        res["markers"] = sorted(res["markers"], key=lambda m: m["time"])
        live = next((x for x in called if x["status"] in ("OPEN", "TP1")), None)
        extra = [{"name": l["name"], "price": l["price"]} for l in ((agents.INTEL.get("liquidity") or {}).get("levels") or [])] + \
                [{"name": z["type"] + (" top" if k == "top" else " bottom"), "price": z[k]} for z in ((agents.INTEL.get("smc") or {}).get("zones") or [])[:3] for k in ("top", "bot")]
        res["levels"] = extra + [l for l in ((agents.INTEL.get("atlas") or {}).get("levels") or [])
                         if bars and min(x["low"] for x in bars[-200:]) - 30 < l["price"] < max(x["high"] for x in bars[-200:]) + 30]
        try:
            import smc as _smc
            res["zones"] = _smc.supply_demand(base) + _smc.key_zones(res["levels"], base)
        except Exception:
            res["zones"] = []
        prov = agents.LAST.get("provider")
        feed_id = "oanda_"+(BROKER.environment or "practice")
        data = {"ok": True, "symbol": "XAUUSD", "tf": tf, "candles": bars, "feed_id": feed_id, **res,
                "strategy": ", ".join(calling) if calling else "nothing calling this session",
                "called": called, "last_call": live, "updated": now(),
                **_chart_price_meta(source, fetched_at, price_bar, price_interval)}
        CHART_CACHE[tf] = {"at": _time.time(), "data": data, "scanner_at":agents.LAST.get("at"),"scanner_error":agents.LAST.get("err")}
        return data
    except Exception as e:
        if hit:
            return {**hit["data"],"feed_status":"STALE · chart refresh failed","error":"chart refresh failed"}
        return {"ok": False, "error": f"chart data: {e}"}

MKT_CACHE = {}

@app.get("/api/markets")
async def markets_api():
    """What Inverse Watch is looking at: 15-min charts + key levels for each market that moves against gold."""
    if MKT_CACHE.get("d") and _time.time() - MKT_CACHE["at"] < 300:
        return MKT_CACHE["d"]
    import intel
    def build():
        out = []
        for key, tick, name in intel.INVERSE:
            try:
                d = intel._yf(tick, "5d", "15m"); daily = intel._yf(tick, "3mo", "1d")
                lv = [{"name": n, "price": round(float(p_), 4), "side": sd} for n, p_, sd in intel._key_levels(daily, float(d.Close.iloc[-1]))]
                out.append({"key": key, "name": name, "candles": [{"time": int(t.timestamp()), "open": float(r.Open), "high": float(r.High),
                            "low": float(r.Low), "close": float(r.Close)} for t, r in d.iterrows()], "levels": lv})
            except Exception:
                continue
        return out
    res = {"markets": await asyncio.to_thread(build)}
    MKT_CACHE.update(at=_time.time(), d=res)
    return res

REPLAY_CACHE = {}

HISTORY_DAYS = 800   # how far back Replay and chart scroll-back can go (OANDA spot, cached by month)

def _history_dir():
    return os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "history")

async def _history(start, end, minutes=5):
    import feeds
    c = await asyncio.to_thread(feeds.spot_range, start, end, minutes, _history_dir())
    return [x for x in c if agents.trading_bar(x["time"])]


# External research is isolated from process(), signal DB and live agent decisions.
EXTERNAL_RESEARCH_LOCK = asyncio.Lock()
EXTERNAL_HISTORY_LAST = -1e9

@app.get("/research/external", response_class=HTMLResponse)
def external_research_page():
    return HTMLResponse(hazway_brand.page((HERE / "external_research.html").read_text(),"research"),
                        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})

@app.post("/api/research/external")
async def external_research_api(req: Request):
    import csv, io
    import external_research as ER
    global EXTERNAL_HISTORY_LAST
    raw = bytearray()
    async for chunk in req.stream():
        if len(raw)+len(chunk)>7_000_000:
            raise HTTPException(413,"Research input exceeds 7 MB")
        raw.extend(chunk)
    try:
        payload=json.loads(raw)
        if not isinstance(payload,dict) or payload.get("reviewed") is not True:
            raise ValueError("Confirm original-message review")
        csv_text=payload["csv"]
        if not isinstance(csv_text,str) or len(csv_text)>250_000:
            raise ValueError("CSV exceeds 250 KB")
        spread=float(payload.get("spread",.25))
        if not math.isfinite(spread) or not 0<=spread<=5:
            raise ValueError("Spread must be between 0 and 5 USD")
        reader=csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
        required={"channel","message_id","published_utc","side","entry","sl","tp1","order_type","evidence"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError("CSV missing required columns; use the template")
        rows=[]
        for row in reader:
            if len(rows)>=500:
                raise ValueError("Maximum 500 signal rows per batch")
            if None in row:
                raise ValueError("Malformed CSV row")
            rows.append({k:(v or "") for k,v in row.items()})
        valid,_=ER.load_rows(rows)
        now_t=int(_time.time())
        if valid:
            first=min(r["time"] for r in valid)
            last=max(r["time"] for r in valid)
            if first<946684800 or last>now_t or last-first>31*86400:
                raise ValueError("Use historical records within a 31-day batch")
            if any(not all(10<=r[k]<=100000 for k in ("entry","sl","tp1")) or abs(r["entry"]-r["sl"])<.01 for r in valid):
                raise ValueError("Check XAUUSD prices and stop distances")
        supplied=payload.get("candles")
        if supplied is not None:
            if not isinstance(supplied,list) or len(supplied)>50_000:
                raise ValueError("Candle JSON must be an array of at most 50,000 one-minute records")
            candles=[]; seen=set()
            for b in supplied:
                if not isinstance(b,dict): raise ValueError("Invalid candle record")
                t=int(b["time"])
                o,h,l,c=(float(b[k]) for k in ("open","high","low","close"))
                if t%60 or t in seen or not all(math.isfinite(x) and 10<=x<=100000 for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:
                    raise ValueError("Invalid or duplicate candle; expected UTC epoch-second one-minute BID OHLC")
                seen.add(t)
                if t+60<=now_t:candles.append(dict(time=t,open=o,high=h,low=l,close=c))
            source="User-supplied one-minute BID candles (unverified)"
        else:
            candles=[]
            source="OANDA one-minute BID history + fixed illustrative spread"
    except (ValueError,TypeError,KeyError,OverflowError,csv.Error) as e:
        raise HTTPException(400,str(e)[:180])
    if EXTERNAL_RESEARCH_LOCK.locked():
        raise HTTPException(429,"Research engine busy; try again after the current replay")
    async with EXTERNAL_RESEARCH_LOCK:
        if supplied is None and valid:
            if _time.monotonic()-EXTERNAL_HISTORY_LAST<120:
                raise HTTPException(429,"Historical data requests are limited to one per two minutes")
            EXTERNAL_HISTORY_LAST=_time.monotonic()
            try:
                start=dt.datetime.fromtimestamp(first,dt.timezone.utc)
                end=dt.datetime.fromtimestamp(min(now_t,last+91000),dt.timezone.utc)
                candles=await _history(start,end,1)
                candles=[b for b in candles if b["time"]+60<=now_t]
                if not candles: raise ValueError("No historical candles")
            except Exception:
                raise HTTPException(503,"Historical provider unavailable; supply your own closed 1-minute BID candle JSON")
        result=await asyncio.to_thread(ER.compare,rows,candles,spread)
        result["history_source"]=source
        result["original_message_evidence"]="User-attested; not independently authenticated by Hazway"
        return result


# Verified leaderboard of public gold signal channels (watch-only).
import group_board
group_board.install(sys.modules[__name__])
import trade_room
trade_room.install(sys.modules[__name__])
import workspace_manifest
workspace_manifest.install(sys.modules[__name__])

def _owner_prices(request):
    if not (broker_display_enabled() and broker_authorized(request)):
        raise HTTPException(401, "Sign in to see OANDA prices: /broker-access")

@app.get("/api/replay/days")
async def replay_days(request: Request):
    """Every trading day of roughly the last year can be replayed (real spot history), most recent first."""
    _owner_prices(request)
    import replay as RP
    from zoneinfo import ZoneInfo
    today = dt.datetime.now(ZoneInfo("Europe/London")).date()
    days = [(today - dt.timedelta(days=i)) for i in range(1, HISTORY_DAYS)]
    days = [d.isoformat() for d in days if d.weekday() < 5]
    try: recent = [d for d in RP.available_days(await _replay_candles()) if d<today.isoformat()]
    except Exception: recent = []
    return {"days": sorted(set(days) | set(recent))[::-1], "oldest": days[-1] if days else None,
            "source": "OANDA XAU/USD BID", "mode":"current_configuration_what_if","independent_validation":False}

REPLAY_CACHE_TTL=1800
REPLAY_RESULT_LIMIT=12

async def _replay_candles():
    import replay as RP
    stamp=_time.time()
    if REPLAY_CACHE.get("c") and 0<=stamp-REPLAY_CACHE["at"]<REPLAY_CACHE_TTL:
        return REPLAY_CACHE["c"]
    end=dt.datetime.fromtimestamp(stamp,dt.timezone.utc)
    # Use the same completed BID source as the older-day path; never splice
    # MID data from a different loader or lose the provider completion flag.
    c=RP.closed_bars(await _history(end-dt.timedelta(days=60),end),300,stamp)
    REPLAY_CACHE.update(at=stamp,c=c)
    return c

async def _replay_daily_bias(day_start):
    import replay as RP
    import feeds
    stamp=_time.time()
    if not REPLAY_CACHE.get("daily") or not 0<=stamp-REPLAY_CACHE.get("daily_at",0)<REPLAY_CACHE_TTL:
        end=dt.datetime.fromtimestamp(stamp,dt.timezone.utc)
        rows=await asyncio.to_thread(feeds._bars,1440,end-dt.timedelta(days=1096),end)
        REPLAY_CACHE.update(daily_at=stamp,daily=RP.closed_bars(rows,86400,stamp))
    dd=RP.closed_bars(REPLAY_CACHE["daily"],86400,day_start)
    if len(dd)<200: return None
    return dd[-1]["close"]>sum(x["close"] for x in dd[-200:])/200

def _replay_digest(value):
    try:
        return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    except (TypeError,ValueError):
        return None  # noncanonical inputs must never share a cached result

async def _replay_one(day, zones=True):
    import replay as RP
    from zoneinfo import ZoneInfo
    uk=ZoneInfo("Europe/London")
    d=dt.date.fromisoformat(day)
    d0=dt.datetime.combine(d,dt.time(),uk)
    d1=dt.datetime.combine(d+dt.timedelta(days=1),dt.time(),uk)
    current=_time.time()
    provenance={"mode":"current_configuration_what_if","independent_validation":False,"price_basis":"OANDA XAU/USD BID","zones":bool(zones)}
    if d1.timestamp()>current:
        return {"ok":False,"error":"Replay requires a completed historical day","note":RP.WHAT_IF_NOTE,"provenance":provenance}
    warm=d0-dt.timedelta(days=30)
    c=await _replay_candles()
    if day not in RP.available_days(c):
        c=await _history(warm,d1)
    c=RP.closed_bars(c,300,min(current,d1.timestamp()),warm.timestamp())
    st=agents.get_settings(sys.modules[__name__])
    daily_above=None
    try: daily_above=await _replay_daily_bias(d0.timestamp())
    except Exception: pass
    # Freeze every current advisory input consumed by this run. Do not pass
    # a live Vault function into the simulation while it rebuilds.
    st=copy.deepcopy(st)
    by_session=st.get("by_session") or {}
    entry_mode=st.get("entry_mode") or {}
    rows={r["strategy"]:r for r in ((st.get("leaderboard") or {}).get("rows") or [])}
    accuracy=st.get("agent_accuracy") or {}
    min_score=st.get("min_score",3)
    max_sl=MAX_SL_PIPS
    vault={n:bool(agents.vault_ok(n)) for lst in by_session.values() for n in lst}
    config={"by_session":by_session,"entry_mode":entry_mode,"min_score":min_score,"max_sl":max_sl,
            "daily_above":daily_above,"leaderboard":rows,"accuracy":accuracy,"vault_advisory":vault}
    cfg_key=_replay_digest(config); data_key=_replay_digest(c)
    key=(day,bool(zones),cfg_key,data_key) if cfg_key and data_key else None
    provenance.update(configuration_fingerprint=cfg_key,candle_fingerprint=data_key,
        last_closed_at=c[-1]["time"]+300 if c else None)
    cache=REPLAY_CACHE.setdefault("results",{})
    cached=cache.get(key) if key else None
    if cached and 0<=current-cached[0]<REPLAY_CACHE_TTL:
        cache.pop(key); cache[key]=cached  # bounded LRU
        return copy.deepcopy(cached[1])
    res=await asyncio.to_thread(RP.run,c,day,by_session,entry_mode,agents.quant_score,min_score,max_sl,daily_above,
                                rows,lambda n:vault.get(n,False),accuracy,bool(zones))
    res.update(note=RP.WHAT_IF_NOTE,provenance=provenance)
    if res.get("ok") and key:
        cache.pop(key,None)
        cache[key]=(_time.time(),copy.deepcopy(res))
        while len(cache)>REPLAY_RESULT_LIMIT: cache.pop(next(iter(cache)))
    return res

@app.get("/api/replay")
async def replay_api(request: Request, day: str):
    _owner_prices(request)
    try: dt.date.fromisoformat(day)
    except ValueError: raise HTTPException(400, "day must be YYYY-MM-DD")
    return await _replay_one(day)

@app.get("/api/replay/range")
async def replay_range(request: Request, start: str, end: str):
    """Replay every trading day between two dates (max 31) and add the results up: calls, wins, R and paper £."""
    _owner_prices(request)
    try: a, b = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    except ValueError: raise HTTPException(400, "dates must be YYYY-MM-DD")
    if b < a: a, b = b, a
    # Bound the loop before constructing a list, even for an accidental multi-year range.
    days=[]; d=a
    while d<=b and len(days)<31:
        if d.weekday()<5: days.append(d.isoformat())
        if d==b: break
        d+=dt.timedelta(days=1)
    out, trades = [], []
    for d in days:
        try: r = await _replay_one(d, zones=False)
        except Exception as e: r = {"ok": False, "error": str(e)[:80]}
        out.append({"day": d, "ok": r.get("ok", False), **(r.get("summary") or {}), "error": r.get("error")})
        for c_ in (r.get("calls") or []): trades.append({**c_, "day": d})
    ok = [x for x in out if x["ok"]]
    R = round(sum(x.get("R") or 0 for x in ok), 1); closed = sum(x.get("closed") or 0 for x in ok); wins = sum(x.get("wins") or 0 for x in ok)
    bal = 10000.0
    for t in sorted(trades, key=lambda t: t["time"]):      # the trade log: every approved trade, its result and the £ after it
        if t.get("R") is None: t["gbp"] = None; t["balance"] = round(bal, 2); continue
        g = bal * (t.get("risk_pct") or 1) / 100 * t["R"]; bal += g; t["gbp"] = round(g, 2); t["balance"] = round(bal, 2)
    return {"days": out, "total": {"days": len(ok), "calls": sum(x.get("calls") or 0 for x in ok), "closed": closed, "wins": wins,
            "win_rate": round(wins / closed, 3) if closed else None, "R": R, "paper_gbp": round(bal, 2)},
            "trades": sorted(trades, key=lambda t: t["time"]),
            "note": "Current-configuration what-if, not independent historical validation. Each day uses today's strategy selection, weights and advisory evidence; news and macro count as neutral. Paper GBP is illustrative.",
            "provenance":{"mode":"current_configuration_what_if","independent_validation":False,"price_basis":"OANDA XAU/USD BID","zones":False}}

@app.get("/api/history")
async def history(request: Request, tf: int = 5, before: int = 0, days: int = 10):
    """Older real spot candles for scrolling the chart back (OANDA). tf in minutes: 1, 5, 15, 60, 240."""
    _owner_prices(request)
    if tf not in (1, 5, 15, 60, 240): raise HTTPException(400, "tf must be 1, 5, 15, 60 or 240")
    end = dt.datetime.fromtimestamp(before or _time.time(), dt.timezone.utc)
    span = {1: 2, 5: 10, 15: 20, 60: 60, 240: 200}[tf]
    oldest = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=HISTORY_DAYS)
    start = max(end - dt.timedelta(days=span), oldest)
    if start >= end: return {"ok": True, "candles": [], "done": True}
    c = await _history(start, end, 1 if tf == 1 else 5)
    if tf not in (1, 5): c = _bars(c, tf)
    return {"ok": True, "candles": [x for x in c if x["time"] < int(end.timestamp())], "done": start <= oldest}


@app.get("/welcome/{who}", response_class=HTMLResponse)
@app.get("/welcome", response_class=HTMLResponse)
def welcome(who: str = "trader"):
    """Personal welcome + how-to page: /welcome/rap-enjoyer greets 'Rap Enjoyer'."""
    import html, re
    name = re.sub(r"[-_]+", " ", who).strip()[:40] or "trader"
    name = " ".join(w[:1].upper() + w[1:] for w in name.split())
    page = hazway_brand.page((HERE / "welcome.html").read_text(),"desk")
    return HTMLResponse(page.replace("{{NAME_UPPER}}", html.escape(name.upper())).replace("{{NAME}}", html.escape(name)),
                        headers={"Cache-Control": "no-store"})


# ── WALK-FORWARD: the honest backtest (runs in the background, results saved on the server) ──
WF = {"running": False, "progress": "", "started": None}

def _wf_path():
    return os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "walkforward.json")

async def _walkforward(weeks_n):
    import walkforward as W
    try:
        today = dt.date.today(); last_mon = today - dt.timedelta(days=today.weekday() + 7)
        weeks = [last_mon - dt.timedelta(days=7 * i) for i in range(weeks_n)][::-1]
        WF["progress"] = "loading real spot gold history (OANDA)…"
        c = await _history(dt.datetime.combine(weeks[0] - dt.timedelta(days=75), dt.time(), dt.timezone.utc),
                           dt.datetime.combine(weeks[-1] + dt.timedelta(days=8), dt.time(), dt.timezone.utc))
        st = agents.get_settings(sys.modules[__name__])
        def prog(m):
            WF["progress"] = m; mark("vault", "running", m, feed=False)
        res = await asyncio.to_thread(W.run, c, weeks, agents.quant_score, st.get("min_score", 3), MAX_SL_PIPS, prog)
        # the same weeks traded with TODAY's picks, to show how much hindsight flatters a normal backtest
        WF["progress"] = "comparing with a normal backtest (today's picks)…"
        cmpR, cmpCalls = 0.0, 0
        for wk in weeks:
            for d in range(5):
                try:
                    r = await _replay_one((wk + dt.timedelta(days=d)).isoformat(), zones=False)
                    if r.get("ok"): cmpR += (r.get("summary") or {}).get("R") or 0; cmpCalls += (r.get("summary") or {}).get("calls") or 0
                except Exception:
                    pass
        res["hindsight"] = {"R": round(cmpR, 1), "calls": cmpCalls}
        res["meta"] = {"built": now(), "weeks": weeks_n, "from": weeks[0].isoformat(), "to": (weeks[-1] + dt.timedelta(days=4)).isoformat(),
                       "data": "OANDA XAU/USD spot, 5-min", "rule": "each week traded only with strategies picked from the 60 days before it"}
        json.dump(res, open(_wf_path(), "w"))
        t = res["total"]
        mark("vault", "ok", f"walk-forward done: {t['weeks']} weeks, {t['calls']} calls, {t['R']:+.1f}R honest vs {cmpR:+.1f}R with hindsight")
    except Exception as e:
        mark("vault", "failed", f"walk-forward failed: {str(e)[:100]}")
    finally:
        WF.update(running=False, progress="")

def require_admin(req: Request):
    import hmac
    key = os.getenv("HAZWAY_ADMIN_KEY", "")
    if not key:
        raise HTTPException(403, "walk-forward is locked: set HAZWAY_ADMIN_KEY on the server")
    if not hmac.compare_digest(req.headers.get("x-hazway-key", "").encode(), key.encode()):
        raise HTTPException(401, "wrong admin key")

@app.post("/api/walkforward/run")
async def walkforward_run(req: Request, weeks: int = 12):
    require_admin(req)
    if WF["running"]: return {"ok": False, "msg": "already running", **WF}
    weeks = max(4, min(int(weeks), 26))
    WF.update(running=True, started=now(), progress="starting…")
    asyncio.create_task(_walkforward(weeks))
    return {"ok": True, "msg": f"walk-forward started for {weeks} weeks"}


def _wf_variant_path(v):
    return os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), f"wf_{v}.json")

async def _wf_compare(weeks_n, variants):
    """Run several rule changes through the same honest walk-forward, one after another, and save each result."""
    import walkforward as W
    try:
        today = dt.date.today(); last_mon = today - dt.timedelta(days=today.weekday() + 7)
        weeks = [last_mon - dt.timedelta(days=7 * i) for i in range(weeks_n)][::-1]
        WF["progress"] = "loading real spot gold history (OANDA)…"
        back = max(W.VARIANTS[v].get("train", 60) for v in variants) + 45
        c = await _history(dt.datetime.combine(weeks[0] - dt.timedelta(days=back), dt.time(), dt.timezone.utc),
                           dt.datetime.combine(weeks[-1] + dt.timedelta(days=8), dt.time(), dt.timezone.utc))
        st = agents.get_settings(sys.modules[__name__])
        for n, v in enumerate(variants):
            lab = W.VARIANTS[v]["label"]
            def prog(m, lab=lab, n=n):
                WF["progress"] = f"[{n + 1}/{len(variants)} {lab}] " + m.replace("walk-forward: ", ""); mark("vault", "running", WF["progress"], feed=False)
            res = await asyncio.to_thread(W.run, c, weeks, agents.quant_score, st.get("min_score", 3), MAX_SL_PIPS, prog, v)
            res["meta"] = {"built": now(), "variant": v, **W.VARIANTS[v], "weeks": weeks_n, "from": weeks[0].isoformat(),
                           "to": (weeks[-1] + dt.timedelta(days=4)).isoformat()}
            res["meta"].pop("tp", None); res["meta"].pop("th", None)
            json.dump(res, open(_wf_variant_path(v), "w"))
        mark("vault", "ok", f"walk-forward comparison done: {len(variants)} rule changes tested over {weeks_n} weeks")
    except Exception as e:
        mark("vault", "failed", f"walk-forward comparison failed: {str(e)[:100]}")
    finally:
        WF.update(running=False, progress="")

@app.post("/api/walkforward/compare")
async def walkforward_compare(req: Request, weeks: int = 26, only: str = ""):
    require_admin(req)
    import walkforward as W
    if WF["running"]: return {"ok": False, "msg": "already running"}
    variants = [v for v in (only.split(",") if only else W.VARIANTS) if v in W.VARIANTS and v != "baseline"]
    WF.update(running=True, started=now(), progress="starting…")
    asyncio.create_task(_wf_compare(max(4, min(int(weeks), 26)), variants))
    return {"ok": True, "msg": f"testing {len(variants)} rule changes over {weeks} weeks"}

@app.get("/api/walkforward/variants")
def walkforward_variants():
    import walkforward as W
    out = {}
    for v in W.VARIANTS:
        p = _wf_path() if v == "baseline" else _wf_variant_path(v)
        try: r = json.load(open(p))
        except Exception: continue
        out[v] = {"label": W.VARIANTS[v]["label"], "desc": W.VARIANTS[v]["desc"], "total": _public_walkforward(r)["total"], "built": (r.get("meta") or {}).get("built")}
    return {**WF, "variants": out}

def _public_walkforward(res):
    """Allowlisted research aggregates: no broker-level price or raw trade rows."""
    if not isinstance(res, dict):
        return None
    def subset(row, fields):
        return {k: row[k] for k in fields if isinstance(row,dict) and k in row
                and isinstance(row[k], (str, int, float, bool, type(None)))}
    totals=("weeks","weeks_requested","weeks_complete","calls","closed","wins","win_rate","R","weeks_up",
            "paper_gbp","max_dd_pct","days_requested","days_completed","days_partial","training_failures",
            "replay_evaluation_failures","unresolved_calls","evidence_version","independent_validation",
            "portfolio_simulated","scheduled_replays_complete","scope")
    weeks=("week","ok","complete","calls","closed","wins","R","days_completed","days_failed","days_partial")
    return {"total":subset(res.get("total"),totals),
            "weeks":[subset(w,weeks) for w in (res.get("weeks") or []) if isinstance(w,dict)],
            "hindsight":subset(res.get("hindsight"),("R","calls")),
            "meta":subset(res.get("meta"),("built","weeks","from","to","data","rule","variant")),
            "trades":[]}
@app.get("/api/walkforward")
def walkforward_get(request: Request):
    try:
        with open(_wf_path()) as fp: res = json.load(fp)
    except Exception: res = None
    authorized=broker_display_enabled() and broker_authorized(request)
    return JSONResponse({**WF, "result": res if authorized else _public_walkforward(res),
                         "details_access": bool(authorized)},headers={"Cache-Control":"no-store","Vary":"Cookie"})

@app.get("/api/pulse")
def pulse():
    return {"bias": market_bias(), "market": dict(zip(("open", "note"), agents.market_status()))}

@app.get("/static/hz.{ext}")
def hz_static(ext: str):
    if ext not in ("css", "js"): raise HTTPException(404)
    return FileResponse(HERE / "static" / f"hz.{ext}", media_type="text/css" if ext == "css" else "application/javascript", headers={"Cache-Control": "no-store"})

# Command page operators: 24 rigged GLB characters built in Blender (explicit names only).
_COMMAND_AGENTS = {"head","risk","manager","coach","vault","researcher","structure","liquidity","smc","atlas","analyst","regime","macro","optimizer","news","doctor","listener","copy","crowd","tide","etf","health","notifier","archive","dappa"}
@app.get("/static/agents/{lod}/{name}.glb")
def command_agent_model(lod: str, name: str):
    if lod not in {"desktop", "mobile"} or name not in _COMMAND_AGENTS:
        return JSONResponse({"error": "Asset not found"}, status_code=404)
    path = HERE / "hazway_agents" / lod / (name + ".glb")
    if not path.is_file():
        return JSONResponse({"error": "Asset not found"}, status_code=404)
    return FileResponse(path, media_type="model/gltf-binary", headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"})

# Visual asset delivery only: explicit names, no arbitrary file paths.
@app.get("/static/hazway-assets/{lod}/{name}.glb")
def hazway_visual_asset(lod: str, name: str):
    names = {"executive_hq", "trading_tower", "intelligence", "risk_command", "research_lab", "operations", "treasury", "city_vehicle", "treasury_interior"}
    if lod not in {"desktop", "mobile"} or name not in names:
        return JSONResponse({"error": "Asset not found"}, status_code=404)
    path = HERE / "hazway_assets" / lod / (name + ".glb")
    headers = {"Cache-Control": "no-store"}
    from zipfile import ZipFile, BadZipFile
    from fastapi.responses import Response
    # Prefer the verified V2 upload; keep original assets as a fallback.
    for filename in ("hazway_city_v2_assets (1).zip", "hazway_assets_github.zip"):
        if filename == "hazway_assets_github.zip" and path.is_file():
            return FileResponse(path, media_type="model/gltf-binary", headers=headers)
        try:
            with ZipFile(HERE / filename) as archive:
                entry = archive.getinfo(f"hazway_assets/{lod}/{name}.glb")
                if entry.file_size > 8 * 1024 * 1024:
                    continue
                data = archive.read(entry)
            if len(data) >= 12 and data[:4] == b"glTF" and int.from_bytes(data[4:8], "little") == 2 and int.from_bytes(data[8:12], "little") == len(data):
                return Response(data, media_type="model/gltf-binary", headers=headers)
        except (OSError, KeyError, BadZipFile, RuntimeError):
            continue
    return JSONResponse({"error": "Asset not found"}, status_code=404)


@app.get("/static/lwc.js")
def lwc():
    return FileResponse(HERE / "static" / "lightweight-charts.js", media_type="application/javascript")

@app.get("/city")
@app.get("/city/")
def city_latest():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/city-v10", status_code=307, headers={"Cache-Control":"no-store"})

@app.get("/city-desk", response_class=HTMLResponse)
@app.get("/", response_class=HTMLResponse)
def front_door():
    """Hazway Auto is the front page. The gold desk moved to /gold."""
    return SCANNER.page()

@app.get("/gold", response_class=HTMLResponse)
def dashboard():
    return HTMLResponse(hazway_brand.page((HERE / "desk.html").read_text(),"desk"), headers={"Cache-Control": "no-store"})   # HAZWAY DESK is the dashboard


@app.get("/api/lab")
def lab_api():
    """Real numbers for HAZWAY_OS: optimizer cloud, every backtest with its trade-by-trade results, the 1-year vault, live set-up."""
    import strategies as SG, sys, time, agents
    st = agents.get_settings(sys.modules[__name__])
    S_ = sys.modules[__name__]
    # ALPHA writes research_leaderboard; the old leaderboard is only a historical
    # migration fallback. Neither is the authority for enabled/paper-armed rules.
    current=st.get("research_leaderboard")
    current_ok=isinstance(current,dict) and isinstance(current.get("rows"),list)
    lb=current if current_ok else (st.get("leaderboard") or {})
    source="current research" if current_ok else "legacy historical snapshot"
    v = agents.VAULT.get("strategies", {})
    from paper_lineup import effective_armed
    armed=effective_armed(st,SG.LINEUP)
    from trade_quality import MAX_PIPS as PAPER_CAP, MIN_PIPS as PAPER_FLOOR
    cap=PAPER_CAP if SIGNAL_MODE=="paper" else MAX_SL_PIPS
    from scanner import book as B
    direct=SD.enabled(SIGNAL_MODE)
    signal_policy=("Strategy Direct: mandatory strategy and independent safety checks; council/score advisory"
                   if direct else "Configured signal approval and safety checks")
    auto_policy={"profile":B.GOLD_PARTIAL_PROFILE,"targets_r":[1,2,3,4],
                 "fractions":list(B.PARTIAL_FRACTIONS),"be_after_tp1":True,
                 "scope":"New Gold-origin Auto paper positions; existing overrides and grandfathered runners retain stored plans"}
    from scanner.gold_candidate_challenge import report as candidate_report
    review={}
    for row in lb.get("rows") or []:
        if not isinstance(row,dict): continue
        name=row.get("strategy")
        if name not in SG.LINEUP: continue
        fn, params, tf=SG.LINEUP[name]
        sessions=[ses for ses,names in armed.items() if name in names]
        review[name]={"detector":fn.__name__,"parameters":dict(params),"timeframe_minutes":tf,
                      "mandatory_conditions":SD.requirements(fn.__name__,params) or [],
                      "armed_sessions":sessions,"status":"existing paper rule" if sessions else "research only",
                      "owner_activation_required":not sessions,
                      "independent_validation":"not established by this exploratory ranking"}
    return {"lab": agents.lab_read(S_, "lab.json", {}), "cloud": agents.lab_read(S_, "sweep_cloud.json"),
            "curves": agents.lab_read(S_, "curves.json", {}), "rows": lb.get("rows") or [], "tested_at": lb.get("at"), "days": lb.get("days", 60),
            "research_source":source,"research_scope":lb.get("scope") or "Historical research only; not independent validation",
            "research_by_session":lb.get("by_session") or {}, "rule_review":review,
            "gold_rule_discovery":SCANNER.lab.gold_writing() if callable(getattr(getattr(SCANNER,"lab",None),"gold_writing",None)) else {"state":"unavailable","activation":False},
            "candidate_challenge":candidate_report(db),
            "candidate_coverage":__import__("scanner.gold_candidate_coverage",fromlist=["report"]).report(db),
            "candidate_registry":__import__("scanner.gold_candidate_registry",fromlist=["catalog"]).catalog(db),
            "vault": {n: {k: x.get(k) for k in ("trades", "total_R", "avg_R", "years_up", "years_active", "pass", "years", "sessions")} for n, x in v.items()},
            "vault_meta": agents.VAULT.get("meta"), "lineup": {n: SG.tf_of(n) for n in SG.LINEUP}, "by_session": armed,"paper_lineup":st.get("paper_lineup"),"signal_mode":SIGNAL_MODE,
            "session": SG.session_of(time.time()), "sessions": list(SG.SESSIONS), "entry_mode": st.get("entry_mode") or {},
            "rules": {"risk_pct": [0.5, 1.0], "min_stop_pips": PAPER_FLOOR if SIGNAL_MODE=="paper" else None, "max_stop_pips": cap, "max_stop_pips_1h": cap if SIGNAL_MODE=="paper" else cap * 2.5, "max_calls_day": st.get("max_per_day"),
                      "min_score": st.get("min_score"), "entry_zone_pct": ZONE_PCT, "pause_after_stops": 3, "pause_hours": 2, "news_before_min": 30, "news_after_min": 15,
                      "qualify": "Legacy 60-day research screen: 8+ trades, profitable overall and over the last 20 days; not independent validation",
                      "strategy_direct":direct,"signal_publication":signal_policy,"auto_gold_exit":auto_policy,
                      "stop_policy_scope":("Independent Gold 60–100 pip cap applies to all paper publications; standard structural planner or approved strategy-specific stop and target plans" if SIGNAL_MODE=="paper" else "Configured non-paper cap"),
                      "as_tested_focus_enabled":bool(direct and os.getenv("HAZWAY_FOCUS","1")=="1"),
                      "tp": "Signal Bot: strategy-specific stored targets/exit plans. Auto Gold origin: 25% at 1R/2R/3R/4R, BE after TP1; existing stored overrides/runners may differ."},
            "market": dict(zip(("open", "note"), agents.market_status()))}

@app.get("/api/skipped")
def api_skipped(request: Request, book: str = "auto"):
    from desk_market_projection import public_skipped
    if book == "gold":
        import skipped
        with db() as con: out=skipped.report(con)
    else:
        import mainframe
        out=mainframe.split(sys.modules[__name__])
    private=broker_display_enabled() and broker_authorized(request)
    return JSONResponse(out if private else public_skipped(out),
                        headers={"Cache-Control":"private, no-store","Vary":"Cookie"})

@app.get("/skipped", response_class=HTMLResponse)
def skipped_page():
    return HTMLResponse((HERE / "skipped.html").read_text(), headers={"Cache-Control": "no-store"})

@app.get("/os", response_class=HTMLResponse)
def hazway_os():
    return HTMLResponse(hazway_brand.page((HERE / "os.html").read_text(),"strategy"), headers={"Cache-Control": "no-store"})

@app.get("/classic", response_class=HTMLResponse)
def classic():
    return HTMLResponse(hazway_brand.page((HERE / "dashboard.html").read_text(),"station"), headers={"Cache-Control": "no-store"})

@app.get("/preview")
def preview():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/gold")




# Hazway V6: read-only city viewer, isolated from the trading dashboard.
@app.get("/city-v6")
def city_v6_redirect():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/city-v6/index.html?live=1")

@app.get("/city-v6/{filename}")
def city_v6_asset(filename: str):
    from zipfile import ZipFile, BadZipFile
    from fastapi.responses import Response
    allowed = {"index.html": "text/html", "viewer.js": "application/javascript",
               "manifest.json": "application/json"}
    allowed.update({name + ".glb": "model/gltf-binary" for name in
                    ("city", "trading", "executive", "signals", "research", "risk", "operations", "treasury")})
    if filename not in allowed:
        raise HTTPException(404)
    for package in ("Hazway_V6_Part_1.zip", "Hazway_V6_Part_2.zip"):
        try:
            with ZipFile(HERE / package) as archive:
                info = archive.getinfo(filename)
                if info.file_size > 10 * 1024 * 1024:
                    continue
                data = archive.read(info)
            if filename.endswith(".glb") and (len(data) < 12 or data[:4] != b"glTF" or int.from_bytes(data[4:8], "little") != 2 or int.from_bytes(data[8:12], "little") != len(data)):
                continue
            if filename == "city.glb":
                # Remove waterfront nodes from the served GLB scene graph, before loading.
                # Keep the original archives and all department/interior assets intact.
                import json
                import struct
                json_size, chunk_kind = struct.unpack_from("<II", data, 12)
                if chunk_kind == 0x4E4F534A and 20 + json_size <= len(data):
                    gltf = json.loads(data[20:20 + json_size])
                    excluded = ("webdistantskyline", "webmarina", "webpromenade",
                                "webseawall", "webwaterfrontland")
                    removed = {i for i, node in enumerate(gltf.get("nodes", []))
                               if "".join(ch for ch in node.get("name", "").lower()
                                          if ch.isalnum()).startswith(excluded)}
                    if removed:
                        for gltf_scene in gltf.get("scenes", []):
                            if "nodes" in gltf_scene:
                                gltf_scene["nodes"] = [i for i in gltf_scene["nodes"] if i not in removed]
                        for node in gltf.get("nodes", []):
                            if "children" in node:
                                node["children"] = [i for i in node["children"] if i not in removed]
                        payload = json.dumps(gltf, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
                        payload += b" " * (-len(payload) % 4)
                        tail = data[20 + json_size:]
                        data = (struct.pack("<4sII", b"glTF", 2, 20 + len(payload) + len(tail))
                                + struct.pack("<II", len(payload), chunk_kind) + payload + tail)
            if filename == "index.html":
                page = data.decode("utf-8")
                nav = """<nav aria-label="Hazway navigation" style="position:fixed;bottom:16px;left:16px;z-index:10000;display:flex;gap:6px;flex-wrap:wrap;font:600 13px system-ui;background:#101820ed;padding:8px;border:1px solid #61758a;border-radius:12px"><a style="color:white;padding:8px;text-decoration:none" href="/">Trading dashboard</a><a style="color:white;padding:8px;text-decoration:none" href="/os">Hazway OS</a><a style="color:white;padding:8px;text-decoration:none" href="/city-v6">City V6</a></nav>"""
                page = page.replace("</body>", nav + "</body>") if "</body>" in page else page + nav
                hud = """<aside id="hz-render-status" style="position:fixed;right:12px;bottom:14px;z-index:10001;background:#101820e8;color:#fff;padding:8px 12px;border-radius:8px;font:12px system-ui;max-width:220px"><span id="hz-render-fps">Measuring rendering...</span> <button id="hz-render-quality" style="margin-left:5px;background:#293b4a;color:white;border:1px solid #61758a;border-radius:5px;padding:5px">Quality: Auto</button></aside>"""
                page = page.replace("</body>", hud + "</body>") if "</body>" in page else page + hud
                data = page.encode("utf-8")
            if filename == "viewer.js":
                source = data.decode("utf-8")
                source = source.replace("function pose(key){", "\nconst hzOutline=new THREE.Group();scene.add(hzOutline);\nconst hzSelection=document.createElement('button');\nhzSelection.type='button';\nObject.assign(hzSelection.style,{position:'fixed',top:'78px',left:'50%',transform:'translateX(-50%)',zIndex:'10002',background:'#102b3a',color:'#e3fbff',border:'2px solid #35efff',boxShadow:'0 0 12px #35efff55',borderRadius:'12px',padding:'10px 20px',font:'700 15px system-ui',cursor:'pointer',maxWidth:'min(88vw,440px)',textAlign:'center'});\nhzSelection.hidden=true;\nhzSelection.setAttribute('aria-label','Enter selected building');\nhzSelection.onclick=()=>{if(hzReady&&!hzBusy&&current==='city')enter(pins[hzSelected].id)};\ndocument.body.append(hzSelection);\nconst hzDoors=new Map(),hzGroups=new Map(),hzOutlineCache=new Map();let hzActiveOutline=null;\nlet hzSelected=0,hzAngle=0,hzGoal=0,hzReady=false,hzBusy=false,hzSaved=null,hzLastWheel=0;\nlet hzDirty=true,hzLastPinDraw=0,hzRendered=0,hzLastMotion=0;controls.addEventListener('change',()=>{hzDirty=true});\nconst hzExit=document.createElement('button');hzExit.textContent='← Exit building';Object.assign(hzExit.style,{position:'fixed',top:'16px',right:'16px',zIndex:'10002',background:'#16232d',color:'#fff',border:'1px solid #6d9fb2',borderRadius:'8px',padding:'12px 18px',font:'600 14px system-ui',cursor:'pointer'});hzExit.hidden=true;hzExit.onclick=()=>enter('city');document.body.append(hzExit);\nconst hzCenter=new THREE.Vector3(0,3,0),hzRadius=170,hzHeight=82;\nconst hzClock=new THREE.Clock(),hzRay=new THREE.Raycaster();\nconst hzNormalize=s=>s.toLowerCase().replace(/[^a-z0-9]/g,'');\nconst hzVeil=document.createElement('div');\nObject.assign(hzVeil.style,{position:'fixed',inset:'0',background:'#07121c',opacity:'0',pointerEvents:'none',transition:'opacity 260ms',zIndex:'9999'});\ndocument.body.append(hzVeil);\nconst hzDelay=ms=>new Promise(resolve=>setTimeout(resolve,ms));\nfunction hzBuilding(o,p){return hzNormalize(o.name).startsWith('web'+hzNormalize(p.label))&&!hzNormalize(o.name).includes('entrance');}\nfunction hzSetup(){\n if(hzDoors.size)return;\n model.updateMatrixWorld(true);\n for(const p of pins){\n  const meshes=[];let marker;\n  model.traverse(o=>{if(!o.isMesh)return;const name=hzNormalize(o.name);if(name.startsWith('web'+hzNormalize(p.label)+'entrance'))marker=o;else if(hzBuilding(o,p))meshes.push(o)});\n  hzGroups.set(p.id,meshes);\n  if(!marker){console.warn('Entrance marker missing',p.id);continue}\n  const pos=marker.getWorldPosition(new THREE.Vector3()),radial=new THREE.Vector3(pos.x,0,pos.z).normalize();\n  const door=new THREE.Group();door.position.set(pos.x,.55,pos.z);door.rotation.y=Math.atan2(-radial.x,-radial.z);door.updateMatrixWorld(true);\n  const frame=new THREE.MeshStandardMaterial({color:0x9f9073,metalness:.65,roughness:.35});\n  const glass=new THREE.MeshStandardMaterial({color:0x35566a,metalness:.4,roughness:.2});\n  function piece(w,h,d,x,y,z,mat){const mesh=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat);mesh.position.set(x,y,z);door.add(mesh);return mesh}\n  piece(.13,2.55,.16,-1.38,1.275,0,frame);piece(.13,2.55,.16,1.38,1.275,0,frame);piece(2.9,.13,.16,0,2.55,0,frame);\n  const left=piece(1.3,2.42,.09,-.66,1.21,0,glass),right=piece(1.3,2.42,.09,.66,1.21,0,glass);\n  scene.add(door);hzDoors.set(p.id,{door,left,right,radial,open:0,target:0});\n }\n for(const p of pins)if(!hzOutlineCache.has(p.id))hzOutlineCache.set(p.id,hzBuildOutline(p));\n}\nfunction hzBuildOutline(p){\n const coords=[],v=new THREE.Vector3();\n for(const m of hzGroups.get(p.id)||[]){\n  const e=new THREE.EdgesGeometry(m.geometry,35),a=e.attributes.position;\n  for(let i=0;i<a.count;i++){v.fromBufferAttribute(a,i).applyMatrix4(m.matrixWorld);coords.push(v.x,v.y,v.z)}\n  e.dispose();\n }\n const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(coords,3));g.computeBoundingSphere();\n const group=new THREE.Group();\n if(coords.length){const outline=new THREE.LineSegments(g,new THREE.LineBasicMaterial({color:0x00f0ff,toneMapped:false,depthWrite:false}));outline.renderOrder=5;group.add(outline)}else{g.dispose()}\n const bounds=new THREE.Box3();for(const mesh of hzGroups.get(p.id)||[])bounds.expandByObject(mesh);\n const center=bounds.isEmpty()?new THREE.Vector3(p.position[0],0,p.position[2]):bounds.getCenter(new THREE.Vector3());\n const size=bounds.isEmpty()?new THREE.Vector3(7,0,7):bounds.getSize(new THREE.Vector3());\n const radius=Math.max(3,Math.hypot(size.x,size.z)*.52+.4);\n const ring=new THREE.Mesh(new THREE.RingGeometry(Math.max(.1,radius-.65),radius,48),new THREE.MeshBasicMaterial({color:0x00f0ff,toneMapped:false,transparent:true,opacity:.9,side:THREE.DoubleSide,depthWrite:false,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-2}));\n ring.rotation.x=-Math.PI/2;ring.position.set(center.x,bounds.isEmpty()?.18:bounds.min.y+.18,center.z);ring.renderOrder=4;group.add(ring);\n return group;\n}\nfunction hzHighlight(){\n const p=pins[hzSelected];if(!p)return;\n hzSelection.textContent=p.label+' · Enter building';hzSelection.hidden=current!=='city'||hzBusy;\n if(hzActiveOutline===p.id)return;\n hzOutline.clear();let e=hzOutlineCache.get(p.id);if(!e){e=hzBuildOutline(p);hzOutlineCache.set(p.id,e)}\n hzOutline.add(e);hzActiveOutline=p.id;\n pins.forEach((q,i)=>{const active=i===hzSelected;q.b.style.borderColor=active?'#00f0ff':'';q.b.style.background=active?'#08d8ed':'';q.b.style.color=active?'#06212a':'';q.b.style.boxShadow=active?'0 0 0 3px #ffffffaa,0 0 16px #00f0ff99':'';q.b.style.fontWeight=active?'800':'';q.b.style.zIndex=active?'20':'';q.b.setAttribute('aria-current',active?'true':'false')});hzDirty=true;\n}\nfunction hzClosest(angle){\n let best=0,dist=Infinity;\n for(let i=0;i<pins.length;i++){const p=pins[i],a=Math.atan2(p.position[0],p.position[2]),d=Math.abs(Math.atan2(Math.sin(a-angle),Math.cos(a-angle)));if(d<dist){dist=d;best=i}}\n return best;\n}\nfunction hzSelect(index){\n hzSelected=(index+pins.length)%pins.length;\n const p=pins[hzSelected],a=Math.atan2(p.position[0],p.position[2]);\n hzGoal=hzAngle+Math.atan2(Math.sin(a-hzAngle),Math.cos(a-hzAngle));hzHighlight();hzDirty=true;\n}\nfunction hzOrbit(){camera.position.set(Math.sin(hzAngle)*hzRadius,hzHeight,Math.cos(hzAngle)*hzRadius);controls.target.copy(hzCenter);camera.lookAt(hzCenter);}\nrenderer.domElement.addEventListener('wheel',e=>{\n if(current!=='city')return;e.preventDefault();\n if(!hzReady||hzBusy||!e.deltaY)return;\n const pixels=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?innerHeight:1);\n hzGoal+=Math.max(-.38,Math.min(.38,pixels*.0028));hzLastMotion=performance.now();hzDirty=true;\n},{passive:false});\nlet hzTouch=null,hzTapAt=0;\nrenderer.domElement.addEventListener('touchstart',e=>{hzTouch=e.touches[0]?.clientX??null},{passive:true});\nrenderer.domElement.addEventListener('touchend',e=>{if(current==='city'&&hzReady&&!hzBusy&&hzTouch!==null){const dx=e.changedTouches[0].clientX-hzTouch;if(Math.abs(dx)>35){hzSelect(hzSelected+Math.sign(-dx));hzTapAt=performance.now()}}hzTouch=null},{passive:true});\nrenderer.domElement.addEventListener('click',e=>{\n if(current!=='city'||!hzReady||hzBusy||performance.now()-hzTapAt<400)return;\n hzRay.setFromCamera(new THREE.Vector2(e.clientX/innerWidth*2-1,1-e.clientY/innerHeight*2),camera);\n const meshes=[...hzGroups.values()].flat(),hit=hzRay.intersectObjects(meshes,false)[0];if(!hit)return;\n const p=pins.find(p=>(hzGroups.get(p.id)||[]).includes(hit.object));if(p)enter(p.id);\n});\nfunction hzMove(to,targetTo,duration){return new Promise(resolve=>{transition={start:performance.now(),duration,from:camera.position.clone(),targetFrom:controls.target.clone(),to,targetTo,resolve};controls.enabled=false;hzDirty=true})}\nfunction hzPortal(d){\n const center=d.door.position.clone().add(new THREE.Vector3(0,1.5,0));\n return {center,near:center.clone().addScaledVector(d.radial,-4.8),threshold:center.clone().addScaledVector(d.radial,-.28),look:center.clone().addScaledVector(d.radial,1.8)};\n}\nasync function hzOpen(d){\n d.target=1;\n const started=performance.now();\n while(d.open<.985&&performance.now()-started<2200)await hzDelay(32);\n if(d.open<.985){d.open=1;d.left.position.x=-1.99;d.right.position.x=1.99;hzDirty=true}\n}\nasync function hzApproach(p){\n const d=hzDoors.get(p.id);\n if(!d){hzVeil.style.opacity='1';await hzDelay(280);return}\n const {center,near,threshold,look}=hzPortal(d);\n const overhead=new THREE.Vector3(0,65,0);\n const courtyard=near.clone().addScaledVector(d.radial,-6);courtyard.y=8;\n await hzMove(overhead,center,850);\n await hzMove(courtyard,center,950);\n await hzMove(near,center,850);\n await hzOpen(d);await hzDelay(180);\n await hzMove(threshold,look,850);\n // The exterior and interior are separate GLBs. Never cross the solid facade.\n hzVeil.style.opacity='1';await hzDelay(280);d.target=0;\n}\nasync function hzDepart(d){\n const {center,near,threshold}=hzPortal(d);\n d.open=d.target=1;d.left.position.x=-1.99;d.right.position.x=1.99;\n camera.position.copy(threshold);controls.target.copy(center.clone().addScaledVector(d.radial,-8));camera.lookAt(controls.target);hzDirty=true;\n hzVeil.style.opacity='0';await hzDelay(300);\n await hzMove(near,center.clone().addScaledVector(d.radial,-3),850);\n d.target=0;\n const courtyard=near.clone().addScaledVector(d.radial,-6);courtyard.y=10;\n await hzMove(courtyard,center,750);\n await hzMove(new THREE.Vector3(0,65,0),hzCenter,850);\n const destination=new THREE.Vector3(Math.sin(hzAngle)*hzRadius,hzHeight,Math.cos(hzAngle)*hzRadius);\n await hzMove(destination,hzCenter,1000);\n}\nasync function hzEnter(key){\n if(hzBusy||key===current)return;\n hzBusy=true;hzReady=false;controls.enabled=false;hzOutline.visible=false;hzSelection.hidden=true;\n const previous=current,wasCity=current==='city';if(wasCity&&key!=='city')hzSaved={angle:hzAngle,goal:hzGoal,selected:hzSelected};\n status.hidden=false;status.textContent='Loading '+(key==='city'?'city':pins.find(p=>p.id===key).label)+'…';\n document.querySelectorAll('nav button,#pins button').forEach(b=>b.disabled=true);\n try{\n  const next=await load(key);\n  if(wasCity&&key!=='city')await hzApproach(pins.find(p=>p.id===key));\n  else if(current&&key!==current){hzVeil.style.opacity='1';await hzDelay(280)}\n  if(model)scene.remove(model);model=next;scene.add(model);current=key;pose(key);\n  if(key==='city'){\n   hzSetup();for(const d of hzDoors.values()){d.door.visible=true;d.open=d.target=0}\n   if(hzSaved){({angle:hzAngle,goal:hzGoal,selected:hzSelected}=hzSaved);hzSaved=null}\n   else{hzAngle=Math.atan2(camera.position.x,camera.position.z);hzGoal=hzAngle;hzSelected=pins.reduce((best,p,i)=>Math.abs(Math.atan2(Math.sin(Math.atan2(p.position[0],p.position[2])-hzAngle),Math.cos(Math.atan2(p.position[0],p.position[2])-hzAngle)))<Math.abs(Math.atan2(Math.sin(Math.atan2(pins[best].position[0],pins[best].position[2])-hzAngle),Math.cos(Math.atan2(pins[best].position[0],pins[best].position[2])-hzAngle)))?i:best,0)}\n   if(previous&&previous!=='city'&&hzDoors.has(previous))await hzDepart(hzDoors.get(previous));else hzOrbit();hzOutline.visible=true;hzHighlight();hzReady=true;\n  }else{for(const d of hzDoors.values())d.door.visible=false;controls.enabled=true}\n  $('pins').hidden=key!=='city';$('orb').hidden=key!=='city';$('agents').hidden=key==='city';renderAgents();status.hidden=true;hzExit.hidden=key==='city';hzDirty=true;\n }catch(e){status.textContent='Could not load model: '+e.message;console.error(e);if(current==='city'){hzReady=true;hzOutline.visible=true;hzHighlight()}}\n finally{hzExit.hidden=current==='city';hzBusy=false;hzSelection.hidden=current!=='city'||!hzReady;hzDirty=true;controls.enabled=current!=='city';hzVeil.style.opacity='0';document.querySelectorAll('nav button,#pins button').forEach(b=>b.disabled=false)}\n}\nfunction hzFrame(){\n const dt=Math.min(.1,hzClock.getDelta());\n for(const d of hzDoors.values()){d.open+=(d.target-d.open)*(1-Math.exp(-9*dt));d.left.position.x=-.66-d.open*1.33;d.right.position.x=.66+d.open*1.33}\n if(current==='city'&&hzReady&&!transition&&Math.abs(hzGoal-hzAngle)>.0001){hzAngle+=(hzGoal-hzAngle)*(1-Math.exp(-8*dt));hzOrbit();const i=hzClosest(hzAngle);if(i!==hzSelected){hzSelected=i;hzHighlight()}hzLastMotion=performance.now();hzDirty=true}if(hzBusy||transition||[...hzDoors.values()].some(d=>Math.abs(d.target-d.open)>.001))hzDirty=true;\n}\n\n\n// Small shared procedural colour maps replace only missing base-colour maps.\n// Existing GLB materials with actual colour textures remain untouched.\nconst hzMaterialMaps=new Map();\nfunction hzFinish(root,key){\n if(key==='city'){const skyline=[];root.traverse(o=>{if(o.isMesh&&/distant\\s*skyline/i.test(o.name))skyline.push(o)});for(const o of skyline)o.removeFromParent();console.info('Hazway: removed decorative skyline meshes',skyline.length);}\n root.traverse(o=>{\n if(!o.isMesh)return;\n for(const m of (Array.isArray(o.material)?o.material:[o.material])){\n if(!m||m.map||!m.color)continue;\n const n=m.name.toLowerCase();\n const specs=[\n [/asphalt|tarmac/, 'asphalt',0x35383c,.92,0],\n [/walnut|wood/, 'walnut',0x63412a,.56,0],\n [/travertine|limestone/, 'stone',0xb7aa91,.78,0],\n [/anodised champagne/, 'metal',0xa99060,.34,.75],\n [/palm leaves/, 'leaf',0x426e3d,.8,0]\n ];\n const s=specs.find(x=>x[0].test(n));if(!s)continue;\n let t=hzMaterialMaps.get(s[1]);\n if(!t){\n  const c=document.createElement('canvas');c.width=c.height=128;const ctx=c.getContext('2d');\n  const col=new THREE.Color(s[2]);const rgb=col.getHex(THREE.SRGBColorSpace);\n  const r=rgb>>16&255,g=rgb>>8&255,b=rgb&255;let seed=421;\n  const rand=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);\n  const img=ctx.createImageData(128,128);\n  for(let y=0;y<128;y++)for(let x=0;x<128;x++){\n   const noise=(rand()-.5)*(s[1]==='asphalt'?35:17);\n   const grain=s[1]==='walnut'?12*Math.sin(x*.65+4*Math.sin(y*.045))+5*Math.sin(x*2.4):s[1]==='stone'?7*Math.sin(y*.19+Math.sin(x*.07)*2):0;\n   const i=(y*128+x)*4;img.data[i]=r+noise+grain;img.data[i+1]=g+noise+grain;img.data[i+2]=b+noise+grain;img.data[i+3]=255;\n  }ctx.putImageData(img,0,0);\n  t=new THREE.CanvasTexture(c);t.colorSpace=THREE.SRGBColorSpace;t.wrapS=t.wrapT=THREE.RepeatWrapping;t.flipY=false;t.anisotropy=Math.min(4,renderer.capabilities.getMaxAnisotropy());hzMaterialMaps.set(s[1],t);\n }\n // Meshes without UVs get the corresponding solid base colour rather than white.\n m.color.set(o.geometry.attributes.uv?0xffffff:s[2]);if(o.geometry.attributes.uv)m.map=t;\n m.roughness=s[3];m.metalness=s[4];m.needsUpdate=true;\n }\n });return root;\n}\n\nfunction pose(key){", 1)
                source = source.replace("async function enter(key){", "async function enter(key){return hzEnter(key)}\nasync function hzLegacyEnter(key){", 1)
                source = source.replace("(performance.now()-transition.start)/650", "(performance.now()-transition.start)/(transition.duration||650)", 1)
                source = source.replace("controls.update();if(current==='city'){pins.forEach", "hzFrame();if(controls.enabled||transition)controls.update();else camera.lookAt(controls.target);if(current==='city'&&hzDirty&&performance.now()-hzLastPinDraw>=40){hzLastPinDraw=performance.now();pins.forEach", 1)
                source = source.replace(".then(g=>g.scene)", ".then(g=>hzFinish(g.scene,key))", 1)
                source = source.replace("renderer.setSize(innerWidth,innerHeight)});renderer.setAnimationLoop", "renderer.setSize(innerWidth,innerHeight);hzDirty=true});renderer.setAnimationLoop", 1)
                source = source.replace("renderer.render(scene,camera)});", "if(hzDirty||transition||hzBusy){renderer.render(scene,camera);hzRendered++;hzDirty=false}});", 1)
                source = source.replace("el.style.left=(v.x*.5+.5)*innerWidth+'px';el.style.top=(-v.y*.5+.5)*innerHeight+'px'", "el.style.left='0';el.style.top='0';el.style.transform='translate3d('+Math.round((v.x*.5+.5)*innerWidth)+'px,'+Math.round((-v.y*.5+.5)*innerHeight)+'px,0) translate(-50%,-50%)'", 1)
                source = source.replace("controls.enableDamping=true;controls.maxDistance=500;", "controls.enableDamping=true;controls.dampingFactor=.09;controls.maxDistance=500;", 1)
                source = source.replace("loader.loadAsync('./'+manifest.assets[key].file)", "loader.loadAsync('./'+manifest.assets[key].file+(key==='city'?'?scene=compact-1':''))", 1)
                # Retain the original exported lighting, materials and antialiasing.
                # Avoid speculative geometry merging and avoid a fixed frame-rate cap.
                source = source.replace("if(key==='city'){const warm=()=>load('trading').catch(()=>{});if('requestIdleCallback' in window)requestIdleCallback(warm,{timeout:5000});else setTimeout(warm,1500)}", "")
                source += """
// Non-destructive adaptive resolution and frame pacing measurement.
const hzQualityButton=document.getElementById('hz-render-quality');
const hzFpsText=document.getElementById('hz-render-fps');
let hzMode=0,hzFrames=0,hzTime=performance.now(),hzSlow=0,hzFast=0,hzRenderedPrev=0;
const hzMax=Math.min(window.devicePixelRatio||1,1.5);
function hzRatio(value){if(Math.abs(renderer.getPixelRatio()-value)>.04){renderer.setPixelRatio(value);hzDirty=true;}}
hzQualityButton?.addEventListener('click',()=>{
  hzMode=(hzMode+1)%3;hzSlow=hzFast=0;
  hzQualityButton.textContent='Quality: '+['Auto','High','Smooth'][hzMode];
  hzRatio(hzMode===2?0.8:hzMax);
});
function hzMeasure(t){
  requestAnimationFrame(hzMeasure);
  if(document.hidden){hzFrames=0;hzTime=t;return;}
  hzFrames++;
  if(t-hzTime<2000)return;
  const fps=hzFrames*1000/(t-hzTime),draws=hzRendered-hzRenderedPrev;hzRenderedPrev=hzRendered;hzFrames=0;hzTime=t;
  const moving=hzBusy||!!transition||(t-hzLastMotion<1200)||draws>8;
  if(hzFpsText)hzFpsText.textContent=(moving?Math.round(fps)+' FPS':'Idle')+' | '+renderer.getPixelRatio().toFixed(2)+'x | '+renderer.info.render.calls+' draws';
  if(hzMode!==0||!moving){hzSlow=hzFast=0;return;}
  hzSlow=fps<28?hzSlow+1:0;hzFast=fps>54?hzFast+1:0;
  const ratio=renderer.getPixelRatio();
  if(hzSlow>=2){hzRatio(Math.max(.6,ratio-.15));hzSlow=0;}
  if(hzFast>=5){hzRatio(Math.min(1,hzMax,ratio+.1));hzFast=0;}
}
hzRatio(Math.min(hzMax,.8));
requestAnimationFrame(hzMeasure);
"""
                data = source.encode("utf-8")
            return Response(data, media_type=allowed[filename], headers={"Cache-Control": "public, max-age=3600" if filename.endswith(".glb") and filename != "city.glb" else "no-store", "X-Content-Type-Options": "nosniff"})
        except (OSError, KeyError, BadZipFile, RuntimeError):
            continue
    raise HTTPException(404)

# Isolated V7 preview. Existing city routes and trading endpoints are unchanged.
@app.get("/city-v7")
@app.get("/city-v7/")
def city_v7_preview():
    from fastapi.responses import FileResponse
    return HTMLResponse(hazway_brand.page((HERE / "city_v7.html").read_text(),"city"),
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

# HAZWAY COMMAND: premium 3D front end with every city feature; reads the same read-only APIs.
@app.get("/dappa")
@app.get("/dappa/")
@app.get("/command")
@app.get("/command/")
def command_page():
    return HTMLResponse(hazway_brand.page((HERE / "command.html").read_text(),"city"),
                        headers={"Cache-Control": "no-store"})

# Isolated V8 preview; it consumes the existing read-only state endpoint.
@app.get("/city-v10")
@app.get("/city-v10/")
@app.get("/city-v9")
@app.get("/city-v9/")
@app.get("/city-v8")
@app.get("/city-v8/")
def city_v8_preview():
    from fastapi.responses import FileResponse
    return HTMLResponse(hazway_brand.page((HERE / "city_v8.html").read_text(),"city"),
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff","X-Hazway-City-Build":BUILD})

@app.get("/city-v8/command.js")
def city_v8_command():
    from fastapi.responses import FileResponse
    return FileResponse(HERE / "city_v8_command.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

@app.get("/city-v8/interiors.js")
def city_v8_interiors():
    from fastapi.responses import FileResponse
    return FileResponse(HERE / "city_v8_interiors.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

@app.get("/city-v8/replay.js")
def city_v8_replay():
    from fastapi.responses import FileResponse
    return FileResponse(HERE / "city_v8_replay.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

@app.get("/city-v8/desk.js")
def city_v8_desk():
    from fastapi.responses import FileResponse
    return FileResponse(HERE / "city_v8_desk.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

@app.get("/city-v8/brain.js")
def city_v8_brain():
    from fastapi.responses import FileResponse
    return FileResponse(HERE / "city_v8_brain.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

@app.get("/city-v8/game.js")
def city_v8_game():
    return FileResponse(HERE / "city_v8_game.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

@app.get("/api/city/desk")
def city_desk_summary(request: Request):
    import mainframe
    open_=agents.market_status()[0]; snap=_spot_snapshot(); age=_time.time()-(agents.LAST.get("at") or 0)
    waiting=0
    health={"spread":spread_summary(),"state":"closed" if not open_ else "ok" if snap else "stale","age_s":int(age) if agents.LAST.get("at") else None,"waiting":waiting}
    return JSONResponse(mainframe.desk(sys.modules[__name__], agents.NEWS, broker_authorized(request), health=health), headers={"Cache-Control":"no-store","Vary":"Cookie"})

@app.get("/city-v9/agents.js")
def city_v9_agents():
    return FileResponse(HERE / "city_v9_agents.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

# Only the user's already validated V9 agent pack may be published by the browser.
# Persist it in the existing Railway volume, isolated from the trading database.
_V9_PACK_SHA = "24349b1a51ae4f305e55e483432efc04116c30f69acd9b1538d5048a751573be"
_V9_PACK_SIZE = 2219423
_V9_PACK_PATH = Path("/data") / "hazway_city_assets" / "agents-v9-24349b1a.zip"

def _v9_pack_file():
    for path in (HERE / "Hazway_Agents_V9_GLB_FIXED.zip", _V9_PACK_PATH):
        if path.is_file() and path.stat().st_size == _V9_PACK_SIZE:
            return path
    return None

@app.get("/city-v9/agents.zip")
def city_v9_agent_pack():
    path = _v9_pack_file()
    if path is None:
        raise HTTPException(404, "The verified character pack has not been published")
    return FileResponse(path, media_type="application/zip",
                        headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})

@app.post("/city-v9/agents.zip")
async def publish_v9_agent_pack(request: Request):
    import hashlib, tempfile
    if _v9_pack_file() is not None:
        return {"ok": True, "already_hosted": True}
    length = request.headers.get("content-length")
    if length is not None and length != str(_V9_PACK_SIZE):
        raise HTTPException(400, "Expected the exact validated V9 pack")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > _V9_PACK_SIZE:
            raise HTTPException(413, "Pack exceeds the validated size")
        data.extend(chunk)
    if len(data) != _V9_PACK_SIZE or hashlib.sha256(data).hexdigest() != _V9_PACK_SHA:
        raise HTTPException(400, "Pack does not match the validated V9 asset")
    if not Path("/data").is_dir():
        raise HTTPException(503, "Persistent storage is unavailable")
    _V9_PACK_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=_V9_PACK_PATH.parent, prefix=".agents-", delete=False) as out:
            tmp = Path(out.name)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, _V9_PACK_PATH)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return {"ok": True, "already_hosted": False, "sha256": _V9_PACK_SHA}


# One verified user-supplied BMW asset, shared across devices.
_BMW_SIZE=19962404
_BMW_SHA="582316b26fcc14bddebd4b23b278726b106546dd7401f40705fa45f7910dae17"
_BMW_FILE=Path("/data/hazway_city_assets/bmw-m340i-582316b2.glb")

@app.api_route("/city-v9/radio/{station}.wav", methods=["GET","HEAD"])
def city_radio(station: str):
    from city_radio import radio_file, PROFILES
    if station not in PROFILES:
        raise HTTPException(status_code=404, detail="Unknown radio station")
    return FileResponse(radio_file(station), media_type="audio/wav",
                        headers={"Cache-Control": "public, max-age=604800"})

@app.get("/city-v9/bmw.glb")
def city_bmw():
    if not _BMW_FILE.is_file() or _BMW_FILE.stat().st_size!=_BMW_SIZE:
        raise HTTPException(404,"BMW not published yet")
    return FileResponse(_BMW_FILE,media_type="model/gltf-binary",headers={"Cache-Control":"public, max-age=86400"})

@app.post("/city-v9/bmw.glb")
async def publish_city_bmw(request: Request):
    import hashlib,tempfile
    if _BMW_FILE.is_file() and _BMW_FILE.stat().st_size==_BMW_SIZE:
        return {"ok":True,"already_hosted":True}
    if not Path("/data").is_dir():
        raise HTTPException(503,"Persistent storage unavailable")
    length=request.headers.get("content-length")
    if length is not None and length!=str(_BMW_SIZE):
        raise HTTPException(400,"Expected exact verified BMW file")
    _BMW_FILE.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        digest=hashlib.sha256(); size=0
        with tempfile.NamedTemporaryFile(dir=_BMW_FILE.parent,prefix=".bmw-",delete=False) as out:
            tmp=Path(out.name)
            async for chunk in request.stream():
                size+=len(chunk)
                if size>_BMW_SIZE: raise HTTPException(413,"BMW exceeds verified size")
                digest.update(chunk);out.write(chunk)
            if size!=_BMW_SIZE or digest.hexdigest()!=_BMW_SHA:
                raise HTTPException(400,"BMW asset does not match verified model")
            out.flush();os.fsync(out.fileno())
        os.replace(tmp,_BMW_FILE)
    finally:
        if tmp is not None: tmp.unlink(missing_ok=True)
    return {"ok":True,"sha256":_BMW_SHA}

def db_health():
    """Whether SQLite sits on a persistent volume, and whether the kill token is set. Never returns the token."""
    path = os.path.abspath(DB_PATH)
    mount = os.path.abspath(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "/data"))
    persistent = path == mount or path.startswith(mount.rstrip(os.sep) + os.sep)
    token = os.getenv("HAZWAY_KILL_TOKEN", "")
    return {"path": DB_PATH, "persistent": persistent, "kill_token_set": len(token) >= 24}


@app.get("/health")
def health(request: Request):
    import go_live
    gl = go_live.public_status(sys.modules[__name__])
    db = db_health()
    return JSONResponse({"ok": True, "build": BUILD, "signal_mode": SIGNAL_MODE,"strategy_direct":SD.enabled(SIGNAL_MODE),
                         "go_live": gl, "feed": gl.get("feed"), "faults": gl.get("faults"), "orderflow_source_probe": dict(ORDERFLOW_PROBE),
                         "db_path": db["path"] if broker_authorized(request) else None, "db_persistent": db["persistent"], "kill_token_set": db["kill_token_set"]},
                        headers={"Cache-Control":"private, no-store","Vary":"Cookie"})

@app.get("/api/desk/scan-funnel")
def scan_funnel_status():
    """Aggregate current and legacy recorded scan-stage coverage; read-only."""
    from scanner.scan_funnel import cached_summary
    return JSONResponse(cached_summary(DB_PATH),headers={"Cache-Control":"no-store"})

@app.get("/api/desk/orderflow-status")
def desk_orderflow_status():
    """Aggregate retained evidence only; read-only, no raw records or network."""
    from scanner.orderflow_status import cached_summary
    from scanner.quote_activity import cached_summary as quote_activity
    stamp=_time.time()
    data=cached_summary(DB_PATH,int(stamp*1000))
    # Independent free read of the existing private sampled quote archive;
    # never use the proxy as venue trade volume or as a signal input.
    data["oanda_quote_activity_proxy"]=quote_activity(DB_PATH+".oanda-quote-audit.sqlite3",stamp)
    data["oanda_quoted_liquidity"]=BROKER.liquidity_status(stamp)
    return JSONResponse(data,headers={"Cache-Control":"no-store"})


@app.get("/api/chart-quoted-liquidity")
def chart_quoted_liquidity(request: Request):
    """Owner-only OANDA account-specific quote buckets already received by the stream."""
    headers={"Cache-Control":"private, no-store","Vary":"Cookie"}
    if not (broker_display_enabled() and broker_authorized(request)):
        return JSONResponse({"error":"Private broker chart access required"},status_code=403,headers=headers)
    import math
    after=None
    try:
        v=float(request.query_params.get("after",""))
        if math.isfinite(v) and v>0: after=v
    except (ValueError,TypeError,OverflowError): pass
    return JSONResponse(BROKER.liquidity_snapshot(after=after,expected_epoch=request.query_params.get("epoch")),headers=headers)


@app.get("/api/desk/feed")
async def desk_feed():
    """Failover status. No prices, credentials or account identifiers."""
    stamp=_time.time()
    return JSONResponse({"server_time":now(),"build":BUILD,"signal_mode":SIGNAL_MODE,
        "feed":FEED.status(stamp),
        "scanner":{"provider":agents.LAST.get("provider"),"source":agents.LAST.get("source"),
                   "candles_age_s":round(stamp-agents.LAST["at"]) if agents.LAST.get("at") else None,
                   "last_cycle":agents.SCAN_TIMING.get("last")},
        "quote_status":shared_quote().get("status"),
        "oanda":broker_public_status(),
        "twelve_data_stream":STREAM.snapshot(stamp)["status"],
        "tasks":{k:("running" if not t.done() else "stopped") for k,t in FEED_TASKS.items()}},
        headers={"Cache-Control":"no-store"})

@app.get("/api/desk/verification")
async def desk_verification():
    with db() as con:
        r=con.execute("SELECT v FROM settings WHERE k=?",("deploy_verification:"+BUILD,)).fetchone()
    return JSONResponse({"build":BUILD,"signal_mode":SIGNAL_MODE,"result":json.loads(r[0]) if r else None},
                        headers={"Cache-Control":"no-store"})


import hazway_notifications
hazway_notifications.install(sys.modules[__name__])


import hazway_brand, city_scanner_chart
hazway_brand.install(sys.modules[__name__])
city_scanner_chart.install(sys.modules[__name__])

import execution_review
execution_review.install(sys.modules[__name__])

import data_reliability, agent_evidence
data_reliability.install(sys.modules[__name__])
agent_evidence.install(sys.modules[__name__])

import official_calendar
official_calendar.install(sys.modules[__name__])

# Market scanner: ranks many markets, paper-tests setups and queues ideas for the owner's yes.
import scanner.service
scanner.service.install(sys.modules[__name__])

# Anywhere kill, daily-loss latch, independent watch. Does not set SCANNER_LIVE.
import go_live
go_live.install(sys.modules[__name__])

# Hazway Quant: the chart app at /quant.
import quant_app
quant_app.install(app, lambda request: broker_display_enabled() and broker_authorized(request))
