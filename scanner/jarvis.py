"""Jarvis / Talk to Hazway: wake-word detection, intent parsing and safe action plans.

Read-only. Voice can open screens, charts and status. It cannot turn on real-money
trading, place orders, or flip SCANNER_LIVE / SCANNER_AUTO_LIVE.
"""
import re

WAKE = (
    "hey jarvis", "hey hazway", "hey hasway", "hey has way", "hey haz way", "hey jarvish",
    "ok jarvis", "ok hazway", "okay jarvis", "okay hazway",
    "jarvis", "jarvish", "hazway", "hasway", "has way", "haz way",
)
WAKE_RE = re.compile(
    r"\b(?:hey |ok |okay )?(?:jarvis|jarvish|hazway|hasway|has way|haz way)\b",
    re.I,
)

NAMES = {
    "XAUUSD": "gold|xau|xauusd",
    "XAGUSD": "silver|xag|xagusd",
    "USOIL": "oil|crude|wti|us oil|usoil",
    "UKOIL": "brent|uk oil|ukoil",
    "NATGAS": "natural gas|nat gas|natgas",
    "COPPER": "copper",
    "NAS100": "nasdaq|nas|nas100|us100|ustec",
    "US30": "dow|dow jones|us30|wall street",
    "SPX500": "s&p|s and p|sp500|spx|us500|s&p 500|spx500",
    "US2000": "russell|us2000",
    "GER40": "dax|germany|ger40|de40",
    "UK100": "ftse|uk100",
    "BTCUSD": "bitcoin|btc|btcusd",
    "ETHUSD": "ethereum|eth|ether|ethusd",
    "SOLUSD": "solana|sol",
    "XRPUSD": "ripple|xrp",
    "GBPUSD": "cable|pound|pound dollar|sterling|gbpusd",
    "EURUSD": "euro|euro dollar|eurusd",
    "USDJPY": "yen|dollar yen|usdjpy",
    "GBPJPY": "pound yen|gbpjpy",
    "AUDUSD": "aussie|audusd",
    "NZDUSD": "kiwi|nzdusd",
    "USDCAD": "loonie|usdcad",
}

# Chart minutes the page can actually draw. 5 is XAU Map gold; 30 is resampled from 15.
TF_WORDS = (
    (1, r"\b(?:1|one)[ -]?(?:m|min|mins|minute|minutes)\b"),
    (5, r"\b(?:5|five)[ -]?(?:m|min|mins|minute|minutes)\b"),
    (15, r"\b(?:15|fifteen)[ -]?(?:m|min|mins|minute|minutes)\b"),
    (30, r"\b(?:30|thirty)[ -]?(?:m|min|mins|minute|minutes)\b"),
    (60, r"\b(?:1|one)[ -]?(?:h|hr|hour|hours)\b|\bhourly\b|\b1h\b"),
    (240, r"\b(?:4|four)[ -]?(?:h|hr|hour|hours)\b|\b4h\b"),
    (1440, r"\b(?:1|one)[ -]?(?:d|day|daily)\b|\bdaily\b|\b1d\b"),
)

LIVE_BLOCK = re.compile(
    r"\b(?:go live|enable live|turn on live|real money|real account|"
    r"scanner[ _]?live|scanner[ _]?auto[ _]?live|auto live|live trading on|"
    r"enable real|switch live on)\b",
    re.I,
)
ORDER_BLOCK = re.compile(
    r"\b(?:buy|sell|close|place|open)\b.{0,24}\b(?:trade|order|position|gold|bitcoin|eurusd)\b|"
    r"\b(?:buy|sell) (?:gold|bitcoin|btc|eurusd|nasdaq)\b",
    re.I,
)


def clean(text):
    q = str(text or "").lower().replace("'", "").replace("'", "")
    q = q.replace("&", " and ")
    q = re.sub(r"[^a-z0-9+/ ]+", " ", q)
    return re.sub(r"\s+", " ", q).strip()


def wake(text):
    """Return {hit, rest, name} for a wake word, including common mishearings."""
    raw = str(text or "")
    q = clean(raw)
    m = WAKE_RE.search(q)
    if not m:
        return {"hit": False, "rest": q, "name": None, "only": False}
    name = re.sub(r"^(?:hey|ok|okay) ", "", m.group(0)).strip()
    rest = (q[: m.start()] + " " + q[m.end() :]).strip()
    rest = re.sub(r"\s+", " ", rest)
    return {"hit": True, "rest": rest, "name": name, "only": not rest}


def market(q, symbols=None):
    q = clean(q)
    symbols = [s.upper() for s in (symbols or [])]
    flat = re.sub(r"\b([a-z]{3}) ?/ ?([a-z]{3})\b", r"\1\2", q)
    two = re.sub(r"\b([a-z]{3}) ([a-z]{3})\b", r"\1\2", flat)
    pool = symbols or list(NAMES)
    for s in pool:
        if re.search(rf"\b{s.lower()}\b", flat) or re.search(rf"\b{s.lower()}\b", two):
            return s
    hit, best = None, 0
    for sym, aliases in NAMES.items():
        if symbols and sym not in symbols and sym != "XAUUSD":
            continue
        for w in aliases.split("|"):
            if len(w) > best and re.search(rf"\b{re.escape(w)}\b", q):
                hit, best = sym, len(w)
    return hit


def timeframe(q):
    q = clean(q)
    for minutes, pat in TF_WORDS:
        if re.search(pat, q):
            return minutes
    return None


def chart_tf(sym, asked):
    """Map a requested candle size onto one the chart can draw."""
    asked = int(asked or 0) or None
    gold = (sym or "").upper() == "XAUUSD"
    if asked == 1:
        return (5 if gold else 15), asked
    if asked == 5:
        return (5 if gold else 15), asked
    if asked in (15, 30, 60, 240, 1440):
        return asked, asked
    if asked:
        return 60, asked
    return (5 if gold else 60), None


def parse(text, symbols=None):
    """Turn a spoken phrase into a safe UI intent. Wake words are stripped first."""
    heard = wake(text)
    q = heard["rest"] if heard["hit"] else clean(text)
    out = {
        "q": q,
        "raw": clean(text),
        "wake": heard["hit"],
        "wake_only": heard["only"],
        "do": "unknown",
        "say": "",
    }
    if heard["only"]:
        out.update(do="greet", say="Welcome, Haz. Listening.")
        return out
    if not q:
        out.update(do="unknown", say="I didn't catch that.")
        return out
    if LIVE_BLOCK.search(q):
        out.update(do="block", say="Real-money trading stays locked. I won't turn that on by voice.")
        return out
    chart_open = bool(re.search(r"\b(?:show|open|display|pull up|switch to|chart)\b", q) and not re.search(r"\b(?:trade|order|position|buy|sell)\b", q))
    nav_open = bool(re.search(r"\b(?:open|show|go to|take me to)\b.{0,18}\b(?:trades|news|auto|markets|settings|strategy|strategies|lab|bots|brain|ideas|results|live)\b", q))
    if ORDER_BLOCK.search(q) and not chart_open and not nav_open and not re.search(r"\b(?:show|chart|what|whats|how)\b", q):
        out.update(do="block", say="I can't place trades by voice. I can show the chart, Auto, or today's results.")
        return out
    if re.search(r"\b(?:kill switch|killswitch|emergency stop)\b", q):
        out.update(do="kill", go="settings", say="Opening the kill switch. Confirm it on the screen.")
        return out
    if re.search(r"\b(?:pause trading|pause the (?:bot|scanner)|pause new trades)\b", q) or q in ("pause", "pause trading"):
        out.update(do="pause", go="settings", say="Opening Settings so you can pause new trades.")
        return out
    if re.search(r"\b(?:resume trading|unpause|resume the (?:bot|scanner))\b", q):
        out.update(do="resume", go="settings", say="Opening Settings so you can resume new trades.")
        return out
    draw = draw_intent(q)
    if draw:
        out.update(draw)
        return out
    if is_question(q) and not re.search(r"\b(?:show|open|go to|take me to)\b.{0,18}\b(?:chart|gold|bitcoin|news|trades|auto|markets|settings|strategy|lab|bots|brain)\b", q):
        out.update(do="ask", say="")
        return out

    tf = timeframe(q)
    sym = market(q, symbols)
    if tf and not sym and len(q.split()) <= 6 and not re.search(r"\b(?:news|trade|trades)\b", q):
        use, asked = chart_tf("XAUUSD", tf)
        out.update(do="timeframe", tf=use, asked_tf=asked, say=_tf_name(use).replace(" minute", "-minute") + ".")
        return out
    wants_chart = bool(re.search(r"\b(?:chart|charts|candle|candles|graph)\b", q) or (sym and tf) or (sym and re.search(r"\b(?:show|open|display|pull up|switch to)\b", q)))
    if wants_chart or (sym and tf):
        use, asked = chart_tf(sym or "XAUUSD", tf)
        name = (sym or "XAUUSD")
        note = ""
        if asked and use != asked:
            note = f" This chart's closest size is { _tf_name(use) }."
        label = "Gold" if name == "XAUUSD" else _nice(name)
        spoken = f"{label}."
        out.update(do="chart", sym=name, tf=use, asked_tf=asked, say=spoken + note)
        return out

    if re.search(r"\b(?:news|headlines|high impact|calendar)\b", q) and not re.search(r"\bwhy\b", q):
        high = bool(re.search(r"\bhigh impact\b", q))
        out.update(do="news", go="markets", mk="news", high=high, say="Showing today's news.")
        return out
    if re.search(r"\b(?:p and l|pnl|p l|profit and loss|whats my p)\b", q) or q in ("trades", "open trades") or (
        re.search(r"\b(?:trade|trades|traded|trading)\b", q) and re.search(r"\b(?:today|so far|any|show|been|open|go)\b", q)
    ):
        out.update(do="trades", go="auto", say="Opening today's trades.")
        return out
    if re.search(r"\b(?:settings|kill)\b", q) and re.search(r"\b(?:show|open|go|take me)\b", q):
        out.update(do="nav", go="settings", say="Settings.")
        return out
    if re.search(r"\b(?:show|open|go to|goto|take me to)\b.{0,18}\b(?:auto|ideas)\b|\bauto trader\b|\bideas\b", q) or q in ("auto", "show auto", "ideas"):
        out.update(do="nav", go="auto", say="Auto.")
        return out
    if re.search(r"\b(?:show|open|go to|take me to)\b.{0,18}\b(?:markets|market)\b", q) or q in ("markets", "show markets"):
        out.update(do="nav", go="markets", say="Markets.")
        return out
    if re.search(r"\b(?:show|open|go to|take me to)\b.{0,18}\b(?:results|result)\b", q):
        out.update(do="nav", go="results", say="Results.")
        return out
    if re.search(r"\b(?:strategy page|strategies|strategy lab|open strategy|open lab|take me to the strategy|take me to strategy)\b", q) or re.search(r"\b(?:show|open|go to|take me to)\b.{0,18}\b(?:lab|strategy|strategies)\b", q) or q in ("lab", "strategy", "strategies"):
        out.update(do="nav", go="lab", say="Strategy.")
        return out
    if re.search(r"\b(?:show|open|go to|take me to)\b.{0,22}\b(?:hazway city|the city|city)\b", q) or q in ("city", "hazway city", "open city"):
        out.update(do="city", go="/city", say="City.")
        return out
    if re.search(r"\b(?:show|open|go to|take me to)\b.{0,18}\bbots\b", q) or q == "bots":
        out.update(do="nav", go="bots", say="Bots.")
        return out
    if re.search(r"\b(?:show|open|go to|take me to)\b.{0,18}\b(?:brain|live|board|home)\b", q) or q in ("brain", "show brain"):
        out.update(do="nav", go="live", say="Brain.")
        return out
    if re.search(r"\b(?:status|what.?s the status|whats the status|are you (?:there|online)|system status)\b", q):
        out.update(do="status", go="auto", say="Checking status.")
        return out
    if re.search(r"\b(?:mute|unmute|voice off|voice on|silence)\b", q):
        out.update(do="mute", say="Toggling spoken replies.")
        return out
    if re.search(r"\b(?:stop listening|thats all|goodbye|hang up|end call)\b", q):
        out.update(do="standby", say="Standing by.")
        return out
    out.update(do="ask", say="")
    return out


def is_question(q):
    q = clean(q)
    return bool(re.search(r"^(?:what|whats|why|how|when|where|who|is|are|am|does|did|do|has|have|any|can you tell)\b", q) or re.search(r"\b(?:bullish|bearish|overbought|oversold|the trend|key levels)\b", q))


def draw_intent(q):
    q = clean(q)
    if re.search(r"\b(?:clear|remove)\b.{0,18}\b(?:levels|drawings|lines|marks)\b", q) or q in ("clear levels", "clear drawings", "remove lines", "clear lines", "remove drawings"):
        return {"do": "draw", "mode": "clear", "say": "Cleared the levels."}
    if not re.search(r"\b(?:draw|mark|plot)\b", q):
        return None
    support, resist = bool(re.search(r"\bsupport\b", q)), bool(re.search(r"\bresistance\b", q))
    if support and not resist:
        return {"do": "draw", "mode": "support", "say": "Drawing support."}
    if resist and not support:
        return {"do": "draw", "mode": "resistance", "say": "Drawing resistance."}
    if support or resist or re.search(r"\b(?:key levels|highs and lows|support and resistance|the levels|levels)\b", q):
        return {"do": "draw", "mode": "both", "say": "Marking key levels."}
    return None


def _tf_name(tf):
    return {1: "1 minute", 5: "5 minute", 15: "15 minute", 30: "30 minute", 60: "1 hour", 240: "4 hour", 1440: "1 day"}.get(int(tf or 0), "chart")


def _nice(sym):
    return {"XAUUSD": "gold", "BTCUSD": "Bitcoin", "ETHUSD": "Ethereum", "NAS100": "Nasdaq", "US30": "Dow", "SPX500": "S and P", "USOIL": "oil"}.get(sym, sym)


def snapshot(state, intent):
    """Live spoken summary from scanner state. Prefers MT5 trades and P&L when the account is connected."""
    d = state or {}
    do = (intent or {}).get("do")
    if do == "news":
        news = d.get("news") or {}
        nxt = news.get("next") or {}
        if nxt.get("title"):
            mins = nxt.get("in_min")
            when = f" in {int(mins)} minutes" if isinstance(mins, (int, float)) and mins < 90 else ""
            lead = "High-impact news: " if intent.get("high") else "Showing today's news. "
            return f"{lead}{nxt['title']}{when}."
        if news.get("ok"):
            return "Showing today's news. Nothing big is coming up."
        return "Showing today's news. The calendar is not confirmed."
    if do == "trades":
        from . import gbp_display
        mt5 = gbp_display.account_view(d)
        if mt5:
            pos = mt5.get("positions") or []
            pnl = mt5.get("today_pnl")
            kind = "demo" if mt5.get("demo") else "real"
            opened = ", ".join(f"{p.get('sym')} {str(p.get('side') or '').lower()}" for p in pos[:3]) or "none"
            approx = "approximately " if mt5.get("gbp_estimated") else ""
            cash = "GBP unavailable" if pnl is None else f"{approx}{'+' if pnl>=0 else '-'}£{abs(pnl):.2f}"
            return f"Opening today's trades. MT5 {kind}: {len(pos)} open ({opened}). P and L {cash}."
        opened = d.get("paper_open") or []
        r = d.get("today_r")
        pnl = f" Paper today {r:+.2f} R." if isinstance(r, (int, float)) else ""
        return f"Opening today's trades. MT5 isn't connected. {len(opened)} paper trade{'s' if len(opened) != 1 else ''} open.{pnl}"
    if do == "status":
        auto = "paused" if d.get("paused") else "on" if d.get("auto") else "off"
        mt5 = d.get("mt5")
        link = "MT5 connected" if mt5 and mt5.get("live") else "MT5 not connected"
        return f"Auto is {auto}. {link}."
    return intent.get("say") or ""


# ── neural TTS: ElevenLabs, else OpenAI, else Edge Ryan. Cached in memory. ──
import asyncio
import os
import time
from collections import OrderedDict

DEFAULT_VOICE = "en-GB-RyanNeural"
EDGE_VOICES = {
    "en-GB-RyanNeural": "en-GB-RyanNeural",
    "ryan": "en-GB-RyanNeural",
    "en-GB-ThomasNeural": "en-GB-ThomasNeural",
    "thomas": "en-GB-ThomasNeural",
    "en-GB-SoniaNeural": "en-GB-SoniaNeural",
    "sonia": "en-GB-SoniaNeural",
}
PREWARM = (
    "Welcome, Haz. Listening.",
    "Gold.",
    "Bitcoin.",
    "Strategy.",
    "News.",
    "Trades.",
    "Auto.",
    "Settings.",
    "Brain.",
    "Standing by.",
)
_CACHE = OrderedDict()
_CACHE_MAX = 80
_LOCKS = {}
_RATE = {}


def tts_provider():
    if os.getenv("ELEVENLABS_API_KEY", "").strip(): return "elevenlabs"
    if os.getenv("OPENAI_API_KEY", "").strip(): return "openai"
    return "edge"


def tts_voice(requested=None):
    """One locked voice for the active provider. The page cannot switch it."""
    if tts_provider() == "elevenlabs":
        return os.getenv("ELEVENLABS_VOICE_ID", "onwK4e9ZLuTAKqWW03F9").strip() or "onwK4e9ZLuTAKqWW03F9"
    if tts_provider() == "openai":
        return "onyx"
    return DEFAULT_VOICE


def cache_key(text, voice=None):
    return (tts_provider(), tts_voice(voice), re.sub(r"\s+", " ", str(text or "")).strip()[:400])


def cache_get(text, voice=None):
    key = cache_key(text, voice)
    hit = _CACHE.get(key)
    if hit is None: return None
    _CACHE.move_to_end(key)
    return hit


def cache_put(text, audio, voice=None):
    if not audio: return
    key = cache_key(text, voice)
    _CACHE[key] = audio
    _CACHE.move_to_end(key)
    while len(_CACHE) > _CACHE_MAX: _CACHE.popitem(last=False)


def cache_clear():
    _CACHE.clear()


def allow_tts(ip, now=None, limit=40, window=60):
    now = now or time.time()
    bucket = [t for t in _RATE.get(ip, []) if now - t < window]
    if len(bucket) >= limit:
        _RATE[ip] = bucket
        return False
    bucket.append(now)
    _RATE[ip] = bucket
    return True


async def _edge(text, voice):
    import edge_tts
    communicate = edge_tts.Communicate(text, voice, rate="+6%")
    audio = bytearray()
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio": audio.extend(chunk.get("data") or b"")
    return bytes(audio)


async def _elevenlabs(text, voice):
    import httpx
    key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice}/stream"
    headers = {"xi-api-key": key, "accept": "audio/mpeg", "content-type": "application/json"}
    payload = {"text": text, "model_id": os.getenv("ELEVENLABS_MODEL", "eleven_turbo_v2_5"), "voice_settings": {"stability": 0.45, "similarity_boost": 0.8}}
    async with httpx.AsyncClient(timeout=12) as client:
        r = await client.post(url, headers=headers, json=payload)
        r.raise_for_status()
        return r.content


async def _openai(text, voice):
    import httpx
    key = os.getenv("OPENAI_API_KEY", "").strip()
    headers = {"authorization": f"Bearer {key}", "content-type": "application/json"}
    payload = {"model": os.getenv("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"), "voice": voice, "input": text, "format": "mp3"}
    async with httpx.AsyncClient(timeout=12) as client:
        r = await client.post("https://api.openai.com/v1/audio/speech", headers=headers, json=payload)
        if r.status_code >= 400 and payload["model"] != "tts-1":
            payload["model"] = "tts-1"
            r = await client.post("https://api.openai.com/v1/audio/speech", headers=headers, json=payload)
        r.raise_for_status()
        return r.content


async def speak_mp3(text, voice=None):
    """Return MP3 bytes for one short Jarvis line. Uses the in-memory cache first."""
    text = re.sub(r"\s+", " ", str(text or "")).strip()[:400]
    if not text: return b""
    hit = cache_get(text, voice)
    if hit is not None: return hit
    key = cache_key(text, voice)
    lock = _LOCKS.setdefault(key, asyncio.Lock())
    async with lock:
        hit = cache_get(text, voice)
        if hit is not None: return hit
        provider, chosen = tts_provider(), tts_voice(voice)
        if provider == "elevenlabs": audio = await _elevenlabs(text, chosen)
        elif provider == "openai": audio = await _openai(text, chosen)
        else: audio = await _edge(text, chosen)
        if not audio: raise RuntimeError("empty tts")
        cache_put(text, audio, voice)
        return audio


async def prewarm(lines=None):
    for line in lines or PREWARM:
        try: await speak_mp3(line)
        except Exception: pass
    return len(_CACHE)
