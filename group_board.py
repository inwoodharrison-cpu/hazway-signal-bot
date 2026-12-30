"""Verified leaderboard for public Telegram gold signal channels. Watch-only.

Never posts, never trades, never feeds the agents. What "verified" means here:
  * We saw the post ourselves within LIVE_WINDOW seconds of it going up. Posts that were
    already there when we started watching a channel are never scored.
  * The text is frozen at first sight. Later edits and deletions are flagged; the original
    call is still scored.
  * The trade has to fill AFTER capture. Entry, illustrative spread, stop and TP1 are replayed on OANDA 1-minute bids.
  * If stop and target share a minute (or order is unknowable), it counts as a loss.
  * Still running after 24h: closed at market and scored, so floating losers can't hide.
"""
import asyncio, datetime as dt, html, math, os, re, time
from pathlib import Path
import httpx
import copyscout as CS

LIVE_WINDOW = 600
SPREAD = 0.25
EXPIRY_MIN = 60
HOLD_MIN = 1440
MIN_RANKED = 30
MAX_GAP = 5
UA = {"User-Agent": "Mozilla/5.0 (HazwayBot Group Board)"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS gb_channels(name TEXT PRIMARY KEY, since REAL);
CREATE TABLE IF NOT EXISTS gb_posts(
  channel TEXT, msg_id INTEGER, published INTEGER, first_seen REAL, text TEXT,
  live INTEGER, edited INTEGER DEFAULT 0, missing INTEGER DEFAULT 0,
  side TEXT, kind TEXT, entry REAL, sl REAL, tp1 REAL, status TEXT, r REAL,
  PRIMARY KEY(channel, msg_id));
CREATE TABLE IF NOT EXISTS gb_evaluation(
  channel TEXT, msg_id INTEGER, status TEXT, r REAL, evaluated_at REAL,
  PRIMARY KEY(channel,msg_id));
CREATE TABLE IF NOT EXISTS gb_poll(
  channel TEXT PRIMARY KEY, checked_at REAL, successful_at REAL, status TEXT);
"""

def parse_page(page):
    out = []
    for block in re.split(r'(?=data-post=")', page)[1:]:
        head = re.match(r'data-post="[^"/]+/(\d+)"', block)
        when = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        if not head or not when:
            continue
        # js-message_text is the post itself; js-message_reply_text is a quote of an older post.
        body = re.search(r'<div class="tgme_widget_message_text js-message_text[^"]*"[^>]*>(.*?)</div>', block, re.S)
        text = ""
        if body:
            text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>", "\n", body.group(1)))).strip()
        out.append({"id": int(head.group(1)), "text": text,
                    "time": int(dt.datetime.fromisoformat(when.group(1)).timestamp())})
    return out

def advertised_range(text):
    """Range in a frozen original call, never a recap. The general CopyScout
    parser is untouched because it has other consumers and execution logic."""
    pattern=r"\b(?:buy|sell)\b(?:\s+(?:limit|stop|now))?\s*(?:gold|xau\s*/?\s*usd|xauusd)?\s*(?:@|at|now|zone|:)?\s*"+CS.NUM+r"\s*[-–/]\s*"+CS.NUM
    m=re.search(pattern,re.sub(r"\s+"," ",str(text)),re.I)
    if not m:return None
    try:
        a,b=float(m.group(1)),float(m.group(2))
        if math.isfinite(a) and math.isfinite(b) and 0<min(a,b)<max(a,b):return (min(a,b),max(a,b))
    except (ValueError,TypeError,OverflowError):pass
    return None

def order_kind(text):
    m = re.search(r"\b(?:buy|sell)\s+(limit|stop)\b(?!\s*loss)", text, re.I)
    return m.group(1).lower() if m else "market"

def recap(text):
    """Result announcements are not independent new calls."""
    return bool(re.search(r"\b(?:tp\s*\d*|target\s*\d*|sl|stop\s*loss)\s*(?:has\s+been\s+|was\s+)?(?:hit|reached|smashed|done)\b|\b(?:pips?\s+(?:profit|gained|secured)|closed\s+(?:in|at)\s+profit)\b", text, re.I))

def poll_status(con, channel, now, ok):
    con.executescript(SCHEMA)
    con.execute("""INSERT INTO gb_poll VALUES(?,?,?,?)
      ON CONFLICT(channel) DO UPDATE SET checked_at=excluded.checked_at,
      successful_at=COALESCE(excluded.successful_at,gb_poll.successful_at),
      status=excluded.status""", (channel,now,now if ok else None,"ok" if ok else "unavailable"))

def ingest(con, channel, posts, now):
    """Record one poll of one channel."""
    con.executescript(SCHEMA)
    poll_status(con,channel,now,bool(posts))
    if not posts:
        return
    row = con.execute("SELECT since FROM gb_channels WHERE name=?", (channel,)).fetchone()
    if row is None:
        con.execute("INSERT INTO gb_channels VALUES(?,?)", (channel, now))
    since = row[0] if row else math.inf
    for p in posts:
        old = con.execute("SELECT text FROM gb_posts WHERE channel=? AND msg_id=?", (channel, p["id"])).fetchone()
        if old:
            con.execute("UPDATE gb_posts SET missing=0, edited=MAX(edited,?) WHERE channel=? AND msg_id=?",
                        (int(old[0] != p["text"]), channel, p["id"]))
            continue
        live = int(p["time"] >= since and 0 <= now - p["time"] <= LIVE_WINDOW)
        s = {} if recap(p["text"]) else (CS.parse(p["text"]) or {})
        con.execute("INSERT INTO gb_posts(channel,msg_id,published,first_seen,text,live,side,kind,entry,sl,tp1) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (channel, p["id"], p["time"], now, p["text"], live, s.get("side"),
                     order_kind(p["text"]) if s else None, s.get("entry"), s.get("sl"), s.get("tp1")))
    ids = {p["id"] for p in posts}
    for (i,) in con.execute("SELECT msg_id FROM gb_posts WHERE channel=? AND msg_id>? AND msg_id<?", (channel, min(ids), max(ids))).fetchall():
        if i not in ids:
            con.execute("UPDATE gb_posts SET missing=missing+1 WHERE channel=? AND msg_id=?", (channel, i))

def replay(sig, candles, trading, now):
    """(status, R). status None = not decided yet. R None = no trade to score."""
    strict = sig.get("first_seen") is not None
    # A trader could not follow a call until we actually saw it. No retrospective fills.
    start = (int(max(sig["published"], sig.get("first_seen") or 0)) // 60 + 1) * 60
    buy = sig["side"] == "BUY"; entry, stop, target = sig["entry"], sig["sl"], sig["tp1"]
    kind = sig["kind"]; fill = fill_t = last = None
    zone=advertised_range(sig.get("text","")) if strict and kind=="market" else None
    if zone and not (stop<zone[0]<=zone[1]<target if buy else target<zone[0]<=zone[1]<stop):return "invalid advertised range",None
    for b in candles:
        t = b["time"]
        if t < start or not trading(t):
            continue
        prev = start - 60 if last is None else last
        if sum(1 for m in range(prev + 60, t, 60) if trading(m)) > (0 if strict else MAX_GAP):
            return "no data", None
        last = t
        o, h, l = b["open"], b["high"], b["low"]
        if strict and (not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in (o,h,l)) or not 0 < l <= o <= h):
            return "no data", None
        new = at_open = False
        if fill is None:
            if t >= start + EXPIRY_MIN * 60:
                return "never filled", None
            eo, eh, el = (o + SPREAD, h + SPREAD, l + SPREAD) if buy else (o, h, l)
            if kind == "market":
                # Do not chase a stated zone. Conservative eligibility requires
                # a later executable opening quote inside the actual range.
                if zone and not zone[0]<=eo<=zone[1]:continue
                fill, at_open = eo, True
            elif (kind == "limit") == buy:
                if eo <= entry: fill, at_open = eo, True
                elif el <= entry: fill = entry
            else:
                if eo >= entry: fill, at_open = eo, True
                elif eh >= entry: fill = entry
            if fill is None:
                continue
            if not (stop < fill < target if buy else target < fill < stop):
                return "missed entry", None
            fill_t, new = t, True
        risk = abs(fill - stop); sign = 1 if buy else -1
        xo, xh, xl = (o, h, l) if buy else (o + SPREAD, h + SPREAD, l + SPREAD)
        if t >= fill_t + HOLD_MIN * 60:
            return "24h close", round(sign * (xo - fill) / risk, 2)
        hit_sl = xl <= stop if buy else xh >= stop
        hit_tp = xh >= target if buy else xl <= target
        if hit_sl:
            px = stop if new else (min(xo, stop) if buy else max(xo, stop))
            return "SL", round(sign * (px - fill) / risk, 2)
        if hit_tp:
            if new and not at_open:
                if strict: return "ambiguous fill", None
                continue  # can't know the target came after the fill
            return "TP1", round(abs(target - fill) / risk, 2)
    if strict and now - start >= 3 * 86400:
        return "no data", None
    return None, None

async def score(S, trading, now):
    with S.db() as con:
        con.executescript(SCHEMA)
        rows = con.execute("""SELECT p.channel,p.msg_id,p.published,p.side,p.kind,p.entry,p.sl,p.tp1,p.first_seen,p.text
          FROM gb_posts p LEFT JOIN gb_evaluation e USING(channel,msg_id)
          WHERE p.live=1 AND p.side IS NOT NULL AND e.msg_id IS NULL
          ORDER BY p.published LIMIT 500""").fetchall()
    if not rows:
        return
    keys = ("channel", "msg_id", "published", "side", "kind", "entry", "sl", "tp1", "first_seen","text")
    sigs = [dict(zip(keys, tuple(r))) for r in rows]
    utc = dt.timezone.utc
    candles = await S._history(dt.datetime.fromtimestamp(min(s["first_seen"] for s in sigs), utc),
                               dt.datetime.fromtimestamp(now, utc), 1)
    candles = sorted((c for c in candles if c["time"] + 60 <= now), key=lambda c: c["time"])
    done = []
    for s in sigs:
        status,r = ("recap excluded",None) if recap(s["text"]) else await asyncio.to_thread(replay,s,candles,trading,now)
        if status == "no data" and now - s["first_seen"] < 3 * 86400:
            continue
        if status:
            done.append((s["channel"],s["msg_id"],status,r,now))
    with S.db() as con:
        con.executemany("INSERT OR IGNORE INTO gb_evaluation VALUES(?,?,?,?,?)",done)


def board(con, days=0, now=None):
    con.executescript(SCHEMA)
    now = time.time() if now is None else now
    cutoff = now-days*86400 if days else 0
    out = []
    channels=con.execute("""SELECT c.name,c.since,p.checked_at,p.successful_at,p.status FROM gb_channels c
      LEFT JOIN gb_poll p ON c.name=p.channel""").fetchall()
    for name,since,checked,successful,poll in channels:
        calls=con.execute("""SELECT p.msg_id,p.published,p.side,p.entry,p.sl,p.tp1,e.status,e.r,p.edited,p.missing,p.first_seen,
          p.status,p.r,e.evaluated_at FROM gb_posts p LEFT JOIN gb_evaluation e USING(channel,msg_id)
          WHERE p.channel=? AND p.live=1 AND p.side IS NOT NULL AND p.published>=? ORDER BY p.published,p.msg_id""",(name,cutoff)).fetchall()
        rs=[c[7] for c in calls if c[7] is not None]
        legacy=[c[12] for c in calls if c[12] is not None]
        won=sum(r for r in rs if r>0);lost=-sum(r for r in rs if r<0)
        wins=sum(r>0 for r in rs); losses=sum(r<0 for r in rs); zeros=len(rs)-wins-losses
        coverage=sum(c[6] is not None and c[6] not in ("no data","ambiguous fill","recap excluded","invalid advertised range") for c in calls)
        # Drawdown in publication order is not an actual portfolio equity curve.
        eq=peak=dd=0.0
        for r in rs:
            eq+=r;peak=max(peak,eq);dd=max(dd,peak-eq)
        outcomes={}
        for c in calls:
            key=c[6] or "awaiting replay"
            outcomes[key]=outcomes.get(key,0)+1
        ranked=len(rs)>=MIN_RANKED and coverage>=.9*len(calls)
        out.append({"channel":name,"since":since,"calls":len(calls),"closed":len(rs),"wins":wins,"losses":losses,"break_even":zeros,
            "win_rate":round(100*wins/len(rs),1) if rs else None,"net_r":round(sum(rs),2),
            "avg_r":round(sum(rs)/len(rs),3) if rs else None,"profit_factor":round(won/lost,2) if lost else None,
            "max_dd_r":round(dd,2),"edited":sum(bool(c[8]) for c in calls),"deleted":sum(c[9]>=2 for c in calls),
            "ranked":ranked,"coverage":round(100*coverage/len(calls),1) if calls else None,"outcomes":outcomes,
            "legacy_closed":len(legacy),"legacy_net_r":round(sum(legacy),2) if legacy else None,
            "last_checked":checked,"last_success":successful,"feed_status":("unavailable" if poll=="unavailable" else "unknown" if successful is None else "fresh" if now-successful<=900 else "stale"),
            "trades":[{"link":f"https://t.me/{name}/{c[0]}","time":c[1],"side":c[2],"entry":c[3],"sl":c[4],"tp1":c[5],
                       "status":c[6] or "awaiting replay","r":c[7],"edited":bool(c[8]),"deleted":c[9]>=2,
                       "first_seen":c[10],"legacy_status":c[11],"legacy_r":c[12],"evaluated_at":c[13]} for c in calls[::-1][:100]]})
    # Use per-trade expectancy, not raw number of calls. Sample gates still apply.
    return sorted(out,key=lambda b:(b["ranked"],b["avg_r"] if b["avg_r"] is not None else -math.inf,b["closed"],b["calls"]),reverse=True)

def _extra():
    return [x.strip().lstrip("@") for x in os.getenv("HAZWAY_GROUPS", "").split(",") if re.fullmatch(r"@?\w{4,}", x.strip())]

async def loop(S, agents):
    found, found_at, scored_at = [], 0, 0
    while True:
        if time.time() - found_at > 6 * 3600:
            try:
                found = await asyncio.to_thread(CS.discover); found_at = time.time()
            except Exception as e:
                print("GROUP_BOARD discover failed", type(e).__name__, flush=True)
        for ch in sorted(set(found) | set(_extra())):
            try:
                async with httpx.AsyncClient(headers=UA, timeout=20, follow_redirects=True) as c:
                    res = await c.get(f"https://t.me/s/{ch}"); res.raise_for_status()
                posts = parse_page(res.text)
                with S.db() as con:
                    ingest(con, ch, posts, time.time())
            except Exception as e:
                print("GROUP_BOARD poll failed", ch, type(e).__name__, flush=True)
                try:
                    with S.db() as con: poll_status(con,ch,time.time(),False)
                except Exception: pass
            await asyncio.sleep(2)
        if time.time() - scored_at > 900:
            scored_at = time.time()
            try:
                await score(S, agents.trading_bar, time.time())
            except Exception as e:
                print("GROUP_BOARD scoring failed", type(e).__name__, flush=True)
        await agents.market_aware_sleep(120 if agents.market_status()[0] else 1800)

def install(S):
    from fastapi.responses import HTMLResponse, JSONResponse

    @S.app.get("/groups", response_class=HTMLResponse)
    def groups_page():
        return HTMLResponse((Path(__file__).with_name("groups.html")).read_text(), headers={"Cache-Control": "no-store"})

    @S.app.get("/api/groups")
    def groups_api(days: int = 0):
        from fastapi import HTTPException
        if days not in (0,1,7,30,90):
            raise HTTPException(400,"Choose 1, 7, 30, 90 days or 0 for all history")
        now=time.time()
        with S.db() as con:
            return JSONResponse({"min_ranked": MIN_RANKED, "groups": board(con,days,now), "days":days,
                "generated_at":now,"method":"capture-time-v2", "price_source":"OANDA closed M1 BID; illustrative 0.25 USD spread; post-capture range eligibility; TP1-only replay",
                "rank_rule":"30 resolved trades and 90% usable outcome coverage; sorted by average R per resolved trade; not verified broker fills"}, headers={"Cache-Control": "no-store"})

    @S.app.on_event("startup")
    async def _start_board():
        if os.getenv("HAZWAY_GROUP_BOARD", "1") == "1":
            import agents
            S.app.state.group_board_task = asyncio.create_task(loop(S, agents))
