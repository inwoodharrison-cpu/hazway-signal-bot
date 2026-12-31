"""Go-live safety: anywhere kill, hard daily-loss latch, independent watch, trade alerts.

Does not set SCANNER_LIVE, SCANNER_AUTO_LIVE or HAZWAY_SIGNAL_MODE.
"""
import asyncio
import datetime as dt
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import time
from collections import deque
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from scanner import book as B

UK = ZoneInfo("Europe/London")
KEY = "go_live"
WATCH = 15
STALE_SCAN = 10 * 60
STALE_MT5 = 5 * 60
PENDING = deque(maxlen=200)
HOST = None

PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hazway kill</title>
<style>body{background:#101923;color:#e8f0f7;font:18px system-ui;max-width:440px;margin:auto;padding:24px}
h1{font-size:1.4rem}p{line-height:1.45;color:#b7c6d4}b.k{color:#ff8b8b}b.ok{color:#8dffb0}
button{display:block;width:100%;padding:18px;margin:14px 0;border:0;border-radius:10px;font:inherit;font-weight:700}
.kill{background:#c62828;color:#fff}.resume{background:#203248;color:#e8f0f7;border:1px solid #597892}
.meta{font-size:.85rem;color:#8aa0b3}</style></head><body>
<h1>Hazway kill switch</h1>
<p>STATUS</p>
<form method="post" action="/kill"><input type="hidden" name="token" value="TOKEN">
<button class="kill" name="action" value="kill">KILL THE BOT</button>
<button class="resume" name="action" value="resume">Resume</button></form>
<p class="meta">Closes gold and SAR on MT5, pauses the scanner, turns Auto off. Stays off until Resume. Daily loss latches this too.</p>
</body></html>"""


def secret():
    for name in ("HAZWAY_KILL_TOKEN", "HAZWAY_ADMIN_KEY"):
        t = (os.getenv(name) or "").strip()
        if len(t) >= 24:
            return t
    return ""


def token_ok(got):
    want, got = secret(), (got or "").strip()
    if not want or not got or len(got) != len(want):
        return False
    return hmac.compare_digest(got.encode(), want.encode())


def load(db):
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        r = con.execute("SELECT v FROM settings WHERE k=?", (KEY,)).fetchone()
    try:
        st = json.loads(r[0] if r else "{}")
    except (TypeError, ValueError, IndexError):
        st = {}
    return st if isinstance(st, dict) else {}


def save(db, st):
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (KEY, json.dumps(st)))


def blocked(S):
    db = getattr(S, "db", None)
    return bool(db and load(db).get("killed"))


def is_daily_kill(reason):
    """True for gold daily_loss_block. Weekly, open-cap and 'one open trade' must not latch."""
    return str(reason or "").lower().startswith("daily loss")


def _sc(S):
    return getattr(S, "SCANNER", None)


def _ea(sc, cmd):
    """Queue gold/SAR close or resume for the next MT5 sync. Kill wins until it is acked."""
    if not sc:
        return
    now = time.time()
    others = [c for c in sc.cmds if c.get("bot") not in ("gold", "sar")]
    sc.cmds = others + [{"id": secrets.token_hex(5), "t": now, "bot": bot, "cmd": cmd} for bot in ("gold", "sar")]


def kill(S, reason, by, now=None):
    """Latch off. Safe to call again; the first reason sticks until resume."""
    now = now or time.time()
    st = load(S.db)
    if st.get("killed"):
        return st
    st.update(killed=True, reason=str(reason)[:240], by=str(by)[:80], at=now)
    save(S.db, st)
    sc = _sc(S)
    if sc:
        sc.set_paused(True)
        sc.set_auto(False)
        _ea(sc, "kill")
        try:
            B.note(S.db, "kill", f"kill switch on ({by}): {reason}", now)
        except Exception:
            pass
    note_trade("KILL SWITCH ON", f"{reason}\nby {by}", "kill")
    return st


def resume(S, by, now=None):
    now = now or time.time()
    st = load(S.db)
    st.update(killed=False, reason=None, by=str(by)[:80], at=now, resumed_at=now)
    save(S.db, st)
    sc = _sc(S)
    if sc:
        sc.set_paused(False)
        _ea(sc, "resume")
        try:
            B.note(S.db, "kill", f"kill switch cleared ({by})", now)
        except Exception:
            pass
    note_trade("KILL SWITCH OFF", f"Resumed by {by}. Auto stays off until you turn it on.", "resume")
    return st


def gold_daily(S, now):
    try:
        import city_desk
        rows = B.rows(S.db, "SELECT id,received,status,setup,upd_bar,r_out FROM signals WHERE status IN ('TP2','BE','BE0','SL','EOD')")
        r = city_desk.risk(rows, dt.datetime.fromtimestamp(now, dt.timezone.utc))
        if r["today_r"] <= -r["limit_r"]:
            return f"daily loss {r['today_r']:.1f}R (limit {r['limit_r']:.1f}R)"
    except Exception:
        return None
    return None


def paper_daily(db, now, R):
    day0 = dt.datetime.fromtimestamp(now, UK).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    try:
        prior = B.rows(db, "SELECT r FROM scanner_paper WHERE status!='OPEN' AND r IS NOT NULL AND closed<?", (day0,))
        acct = B.paper_account(db, R["risk_pct"])
    except Exception:
        return None
    start = B.PAPER_BALANCE + sum(t["r"] for t in prior) * acct["per_r"]
    if start <= 0:
        return None
    lost = (acct["equity"] - start) / start * 100
    if lost <= -R["daily_stop_pct"]:
        return f"paper daily loss {lost:.1f}% (limit {R['daily_stop_pct']:g}%)"
    return None


def daily_loss_reason(S, now=None):
    """Hard desk stop: MT5 2%, gold city day limit, or paper 2% when MT5 is away. None if inside limits."""
    now = now or time.time()
    sc, R = _sc(S), B.rules()
    b = sc.live_bridge(now) if sc else None
    if b:
        base = b.get("day_start") or 0
        if b.get("stop_latched"):
            return "MT5 daily stop latched"
        if base > 0 and (b["equity"] - base) / base * 100 <= -R["daily_stop_pct"]:
            lost = (b["equity"] - base) / base * 100
            return f"MT5 daily loss {lost:.1f}% (limit {R['daily_stop_pct']:g}%)"
    gold = gold_daily(S, now)
    if gold:
        return gold
    if not b:
        return paper_daily(S.db, now, R)
    return None


def paper_weekly(db, now, R):
    week0 = B.week_start(now)
    try:
        prior = B.rows(db, "SELECT r FROM scanner_paper WHERE status!='OPEN' AND r IS NOT NULL AND closed<?", (week0,))
        acct = B.paper_account(db, R["risk_pct"])
    except Exception:
        return None
    start = B.PAPER_BALANCE + sum(t["r"] for t in prior) * acct["per_r"]
    if start <= 0:
        return None
    lost = (acct["equity"] - start) / start * 100
    limit = R.get("weekly_stop_pct", 5)
    if lost <= -limit:
        return f"paper weekly loss {lost:.1f}% (limit {limit:g}%)"
    return None


def weekly_loss_reason(S, now=None):
    """5% weekly circuit-breaker. Latches until Monday 00:00 Europe/London. None if inside limits."""
    now = now or time.time()
    sc, R = _sc(S), B.rules()
    limit = R.get("weekly_stop_pct", 5)
    b = sc.live_bridge(now) if sc else None
    if b:
        if b.get("week_stop_latched"):
            return "MT5 weekly stop latched"
        base = b.get("week_start") or 0
        if base > 0 and (b["equity"] - base) / base * 100 <= -limit:
            lost = (b["equity"] - base) / base * 100
            return f"MT5 weekly loss {lost:.1f}% (limit {limit:g}%)"
        return None
    return paper_weekly(S.db, now, R) if getattr(S, "db", None) else None


def weekly_blocked(S, now=None):
    """True while the weekly latch is still in force. Clears itself at Monday 00:00 UK."""
    now = now or time.time()
    db = getattr(S, "db", None)
    if not db:
        return False
    st = load(db)
    until = st.get("weekly_until") or 0
    return bool(until and now < until)


def latch_weekly(S, reason, now=None):
    now = now or time.time()
    st = load(S.db)
    until = B.next_monday(now)
    if st.get("weekly_until") and now < st["weekly_until"]:
        return st
    st.update(weekly_until=until, weekly_reason=str(reason)[:240], weekly_at=now)
    save(S.db, st)
    sc = _sc(S)
    if sc:
        try:
            B.note(S.db, "risk", f"weekly stop latched until Monday 00:00 UK: {reason}", now)
        except Exception:
            pass
    note_trade("WEEKLY STOP", f"{reason}\nNo new trades until Monday 00:00 UK.", "health")
    return st


def enforce(S, now=None):
    now = now or time.time()
    if blocked(S):
        sc = _sc(S)
        if sc:
            if not sc.paused:
                sc.set_paused(True)
            if sc.auto:
                sc.set_auto(False)
            if sc.live_bridge(now) and not any(c.get("bot") in ("gold", "sar") and c.get("cmd") == "kill" for c in sc.cmds):
                _ea(sc, "kill")
        return load(S.db)
    why = daily_loss_reason(S, now)
    if why:
        return kill(S, why, "daily-loss", now)
    week = weekly_loss_reason(S, now)
    if week:
        latch_weekly(S, week, now)
    elif weekly_blocked(S, now) is False:
        st = load(S.db)
        if st.get("weekly_until") and now >= st["weekly_until"]:
            st.update(weekly_until=None, weekly_reason=None)
            save(S.db, st)
    return load(S.db)


def note_trade(title, body, kind="trade"):
    PENDING.append({"title": str(title)[:80], "body": str(body)[:400], "kind": kind, "t": time.time(),
                    "tag": kind + ":" + hashlib.sha256(f"{title}|{body}|{time.time()}".encode()).hexdigest()[:16]})


async def emit(S, ev):
    title, body = ev["title"], ev["body"]
    kind = ev.get("kind") or "trade"
    if kind == "trade" and os.getenv("SCANNER_TRADE_ALERTS", "1") == "0":
        return
    async def telegram():
        chat, send = getattr(S, "TG_CHAT", None), getattr(S, "tg_send", None)
        if send and chat:
            try:
                receipt = await send(chat, f"<b>{html.escape(title)}</b>\n{html.escape(body)}")
                if "XAUUSD" in title:
                    print("HAZWAY_GOLD_TELEGRAM", "accepted" if receipt else "unconfirmed", flush=True)
            except Exception as exc:
                print("HAZWAY_TRADE_ALERT", type(exc).__name__, flush=True)
    async def phone():
        if kind == "trade" or kind in ("kill", "resume", "health"):
            try:
                import hazway_push as P
                # Regenerate nothing: persistent schema/key initialization is idempotent.
                P.init(S.db)
                # Entry notices are time-sensitive. Old queued opens must never masquerade as new entries.
                limit=60 if title.startswith("Paper OPEN ") else 300 if kind=="trade" else 900
                ttl=int(limit-max(0,time.time()-ev.get("t",time.time())))
                if ttl>0:await P.publish(S.db, ev.get("tag") or secrets.token_hex(8), title, body, ttl=ttl)
            except Exception as exc:
                print("HAZWAY_TRADE_PUSH", type(exc).__name__, flush=True)
    await asyncio.gather(telegram(),phone())


async def flush(S):
    while PENDING:
        await emit(S, PENDING.popleft())


def _scan_age(S, now):
    try:
        row = B.rows(S.db, "SELECT MAX(ts) AS ts FROM scanner_scans")
        ts = row[0]["ts"] if row else None
        return None if ts is None else now - ts
    except Exception:
        return None


def signal_modes(S=None):
    """Process SIGNAL_MODE vs the current env. A Railway flip without a restart is stale, not live."""
    env = "live" if os.getenv("HAZWAY_SIGNAL_MODE", "paper").strip().lower() == "live" else "paper"
    proc = getattr(S, "SIGNAL_MODE", env) if S is not None else env
    if proc not in ("paper", "live"):
        proc = env
    return {"process": proc, "env": env, "stale": proc != env}


def feed_status(S, now=None):
    """What /health should show besides process-up. Never writes SCANNER_LIVE or SIGNAL_MODE."""
    now = now or time.time()
    modes = signal_modes(S)
    out = {"scanner_live": os.getenv("SCANNER_LIVE", "0") == "1", "auto_live": os.getenv("SCANNER_AUTO_LIVE", "0") == "1",
           "signal_mode": modes["process"], "signal_mode_env": modes["env"], "signal_mode_stale": modes["stale"],
           "ea_allow_real_default": False, "scanner": None, "gold": None, "gold_quote": None}
    sc = _sc(S)
    src = getattr(sc, "src", None) if sc else None
    if src is not None:
        st = getattr(src, "status", None) or {}
        if not isinstance(st, dict):
            st = {}
        out["scanner"] = {"mode": getattr(src, "mode", None), "oanda": st.get("oanda"),
                          "kraken": st.get("kraken"), "yahoo": st.get("yahoo")}
    feed = getattr(S, "FEED", None)
    if feed is not None and hasattr(feed, "status"):
        try:
            gs = feed.status(now)
            if isinstance(gs, dict):
                out["gold"] = {"active": gs.get("active"), "label": gs.get("active_label"),
                               "order": gs.get("order"), "providers": list(gs.get("providers") or [])}
        except Exception:
            pass
    qfn = getattr(S, "shared_quote", None)
    if callable(qfn):
        try:
            q = qfn()
            if isinstance(q, dict):
                out["gold_quote"] = {"status": q.get("status"), "streaming": q.get("streaming"),
                                     "age_s": q.get("age_s"), "provider": q.get("provider")}
        except Exception:
            pass
    return out


def health_faults(S, now):
    out = []
    sc = _sc(S)
    enabled = os.getenv("SCANNER_ENABLED", "1") != "0"
    task = getattr(getattr(S, "app", None), "state", None)
    t = getattr(task, "scanner_task", None) if task is not None else None
    if enabled and t is not None and t.done():
        out.append(("scanner_task", "Scanner loop has stopped."))
    from scanner.worker_supervisor import status as continuous_status
    other=[x for x in continuous_status(S)["faults"] if x!="scanner_task"]
    if other:out.append(("continuous_workers","Continuous app workers not running: "+", ".join(other)))
    age = _scan_age(S, now)
    try:
        from scanner.service import session
        open_sess = session(now)["open"]
    except Exception:
        open_sess = False
    if enabled and open_sess and age is not None and age > STALE_SCAN:
        out.append(("scan_stale", f"Last scan was {int(age)}s ago."))
    b = getattr(sc, "bridge", None) if sc else None
    if b and now - (b.get("at") or 0) > STALE_MT5:
        out.append(("mt5_stale", "MT5 has not reported in."))
    fs = feed_status(S, now)
    scn = fs.get("scanner") or {}
    if scn.get("mode") == "yahoo":
        out.append(("yahoo_mode", "Scanner is on delayed Yahoo prices."))
    gq = fs.get("gold_quote") or {}
    if gq.get("status") == "POLLED SPOT":
        out.append(("gold_polled", "Gold quote is polled, not streaming."))
    if fs.get("signal_mode_stale"):
        out.append(("signal_mode_stale", "HAZWAY_SIGNAL_MODE changed without a restart."))
    return out


def public_status(S, now=None):
    now = now or time.time()
    st = load(S.db) if getattr(S, "db", None) else {}
    watch = st.get("watch_at") or 0
    return {"killed": bool(st.get("killed")), "watch_age_s": round(now - watch) if watch else None,
            "daily_hit": bool(st.get("killed") and (st.get("by") == "daily-loss")),
            "weekly_hit": weekly_blocked(S, now), "weekly_until": st.get("weekly_until"),
            "token_set": bool(secret()), "feed": feed_status(S, now),
            "faults": [k for k, _ in health_faults(S, now)]}


def _recent_scan(S, now):
    sc = _sc(S)
    if sc and getattr(sc, "last_error", None):
        return False
    age = _scan_age(S, now)
    return age is not None and age < 90


def desk_alerts(S, now):
    """Desk Watch on the independent watch loop, so a dead scan loop still pages the owner."""
    sc = _sc(S)
    if not sc or getattr(sc, "src", None) is None:
        return []
    if not getattr(S, "TG_TOKEN", None) or not getattr(S, "TG_CHAT", None):
        return []
    if os.getenv("SCANNER_ALERTS", "1") == "0":
        return []
    from scanner.alerts import Watch
    w = getattr(sc, "desk_watch", None)
    if w is None:
        w = Watch(sc, now)
        sc.desk_watch = w
    return w.check(now, _recent_scan(S, now))


def tick(S, now=None):
    now = now or time.time()
    st = load(S.db)
    st["watch_at"] = now
    save(S.db, st)
    enforce(S, now)
    faults, sent = health_faults(S, now), st.get("faults") or {}
    keys = {k for k, _ in faults}
    for k, msg in faults:
        if not sent.get(k):
            sent[k] = now
            note_trade("HEALTH", msg, "health")
    for k in list(sent):
        if k not in keys:
            sent.pop(k, None)
            note_trade("HEALTH recovered", k.replace("_", " "), "health")
    for text in desk_alerts(S, now):
        note_trade("SCANNER ALERT", re.sub(r"<[^>]+>", "", text), "health")
    st = load(S.db)
    st["watch_at"] = now
    st["faults"] = sent
    save(S.db, st)
    return st


async def watch_loop(S):
    await asyncio.sleep(2)
    while True:
        try:
            tick(S)
            await flush(S)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print("HAZWAY_GO_LIVE", type(exc).__name__, flush=True)
        await asyncio.sleep(WATCH)


def telegram_cmd(S, cmd, now=None):
    cmd = (cmd or "").lstrip("/").split("@")[0].lower()
    if cmd in ("kill", "halt", "stopbot"):
        st = kill(S, "Telegram /kill", "telegram", now)
        return f"Kill switch is ON.\n{st.get('reason')}"
    if cmd == "resume":
        if not blocked(S):
            return "Kill switch is already off."
        resume(S, "telegram", now)
        return "Kill switch is OFF. Scanner is running. Auto stays off."
    if cmd in ("gostatus", "status"):
        st = load(S.db)
        why = daily_loss_reason(S, now or time.time())
        if st.get("killed"):
            return f"KILLED · {st.get('reason')} · by {st.get('by')}"
        return "Running." + ((" Daily pressure: " + why) if why else "")
    return None


async def _token(req: Request):
    got = (req.query_params.get("token") or req.headers.get("x-hazway-kill") or "")
    auth = req.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        got = got or auth[7:]
    if req.method == "POST":
        ct = (req.headers.get("content-type") or "")
        if "json" in ct:
            try:
                j = await req.json()
                got = got or str((j or {}).get("token") or "")
            except Exception:
                pass
        elif "form" in ct or "urlencoded" in ct:
            form = await req.form()
            got = got or str(form.get("token") or "")
    return got


def _page(S, token):
    st = load(S.db)
    if st.get("killed"):
        status = f"<b class='k'>KILLED</b> — {html.escape(str(st.get('reason') or ''))}"
    else:
        status = "<b class='ok'>RUNNING</b> — tap KILL to close trades and stop new ones."
    return PAGE.replace("STATUS", status).replace("TOKEN", html.escape(token))


def install(S):
    global HOST
    HOST = S
    app = S.app

    def need(got):
        if not secret():
            raise HTTPException(503, "Set HAZWAY_KILL_TOKEN (24+ characters) on the server")
        if not token_ok(got):
            raise HTTPException(401, "Wrong kill token")

    @app.get("/kill", response_class=HTMLResponse)
    async def kill_page(request: Request):
        got = request.query_params.get("token") or ""
        need(got)
        return HTMLResponse(_page(S, got), headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"})

    @app.post("/kill")
    async def kill_form(request: Request):
        form = await request.form()
        got = str(form.get("token") or "")
        need(got)
        action = str(form.get("action") or "kill")
        if action == "resume":
            resume(S, "kill-page")
        else:
            kill(S, "Kill page", "kill-page")
        await flush(S)
        return HTMLResponse(_page(S, got), headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"})

    @app.post("/api/kill")
    async def api_kill(request: Request):
        need(await _token(request))
        st = kill(S, "API /api/kill", "api")
        await flush(S)
        return JSONResponse({"ok": True, "killed": True, "reason": st.get("reason")}, headers={"Cache-Control": "no-store"})

    @app.post("/api/resume")
    async def api_resume(request: Request):
        need(await _token(request))
        resume(S, "api")
        await flush(S)
        return JSONResponse({"ok": True, "killed": False}, headers={"Cache-Control": "no-store"})

    @app.get("/api/go-live")
    async def api_status(request: Request):
        need(await _token(request))
        st = load(S.db)
        return JSONResponse({"ok": True, **public_status(S), "reason": st.get("reason"), "by": st.get("by")},
                            headers={"Cache-Control": "no-store"})
