"""
HERALD: the news desk. Every 5 minutes it reads the Forex Factory calendar and gold headlines
(Google News, FXStreet, Kitco RSS), scores each item bullish / bearish for gold, and keeps
a running bias that QUANT uses for scoring and HEDGE uses to stand aside around big releases.
"""
import re, json, asyncio, datetime as dt, html
import xml.etree.ElementTree as ET
import httpx
import logging

FF_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
FEEDS = {
    "Google News": "https://news.google.com/rss/search?q=gold+price+OR+XAUUSD+when:1d&hl=en-GB&gl=GB&ceid=GB:en",
    "FXStreet": "https://www.fxstreet.com/rss/news",
    "Kitco": "https://www.kitco.com/rss/KitcoNews.xml",
}
UA = {"User-Agent": "Mozilla/5.0 (HazwayBot news desk)"}

BULL = ["rate cut", "cuts rates", "dovish", "safe haven", "safe-haven", "geopolitic", "war", "conflict", "tension",
        "attack", "missile", "sanction", "weaker dollar", "dollar falls", "dollar slips", "dollar weakens", "yields fall",
        "yields drop", "recession", "slowdown", "inflation fears", "central bank buying", "record high", "all-time high",
        "rallies", "surges", "jumps", "soars", "climbs", "gains", "uncertainty", "crisis", "tariff", "risk-off", "rises"]
BEAR = ["rate hike", "hikes rates", "hawkish", "stronger dollar", "dollar rises", "dollar gains", "dollar strengthens",
        "yields rise", "yields climb", "risk-on", "ceasefire", "truce", "peace", "profit-taking", "profit taking",
        "strong jobs", "beats expectations", "falls", "slips", "drops", "tumbles", "slides", "declines", "retreats",
        "sell-off", "selloff", "pressure"]

# For these USD releases a HIGHER actual than forecast is bad for gold (stronger dollar / hawkish Fed)...
USD_UP_BEARISH = ["non-farm", "nfp", "employment change", "cpi", "ppi", "pce", "retail sales", "gdp", "ism", "pmi",
                  "average hourly", "jolts", "consumer confidence", "durable", "federal funds", "interest rate"]
# ...and for these a HIGHER actual is good for gold (weaker economy)
USD_UP_BULLISH = ["unemployment rate", "unemployment claims", "jobless claims", "continuing claims"]

def _num(x):
    if x in (None, ""): return None
    m = re.search(r"-?\d+(\.\d+)?", str(x).replace(",", ""))
    if not m: return None
    v = float(m.group()); s = str(x).upper()
    return v * (1e3 if s.endswith("K") else 1e6 if s.endswith("M") else 1e9 if s.endswith("B") else 1)

def headline_score(t):
    t = t.lower(); g = "gold" in t or "xau" in t or "bullion" in t
    b = sum(w in t for w in BULL); s = sum(w in t for w in BEAR)
    # price-move verbs only count when the headline is about gold itself
    if not g:
        b -= sum(w in t for w in ("rallies", "surges", "jumps", "soars", "climbs", "gains", "rises"))
        s -= sum(w in t for w in ("falls", "slips", "drops", "tumbles", "slides", "declines", "retreats"))
    # moves described for the dollar or yields flip the reading for gold
    return max(-2, min(2, b - s))

IMPACT = {"High": "🔴 HIGH · red folder", "Medium": "🟠 MEDIUM", "Low": "🟡 LOW", "Holiday": "⚪ HOLIDAY"}

def expectation(ev):
    """What the forecast implies for gold if the number lands as expected (forecast vs previous)."""
    f, p = _num(ev.get("forecast")), _num(ev.get("previous"))
    name = ev.get("title", "").lower()
    if ev.get("country") != "USD": return "moves gold only through the dollar"
    if f is None or p is None or f == p:
        return "no change expected: the surprise vs forecast will decide the move"
    up = f > p
    if any(k in name for k in USD_UP_BULLISH): bull = up
    elif any(k in name for k in USD_UP_BEARISH): bull = not up
    else: return "direction unclear for gold"
    return ("leans BULLISH for gold if it prints as forecast" if bull else "leans BEARISH for gold if it prints as forecast") + \
           "; a bigger surprise the other way flips it"

CITY_LOOKBACK = dt.timedelta(minutes=60)


def city_calendar_events(cal, now):
    """Calendar rows for the city and NewsGuard. Past events stay for 60 minutes so a restart still sees the post-release window."""
    out = []
    cutoff = now - CITY_LOOKBACK
    for event in sorted(cal, key=lambda e: e["time"]):
        try:
            at = dt.datetime.fromisoformat(event["time"])
        except (TypeError, ValueError, KeyError):
            continue
        if at < cutoff:
            continue
        e = dict(event)
        e["expect"] = expectation(e)
        name = e.get("title", "").lower()
        above = None
        if e.get("country") == "USD":
            if any(k in name for k in USD_UP_BULLISH):
                above = "BULLISH"
            elif any(k in name for k in USD_UP_BEARISH):
                above = "BEARISH"
        e["above_forecast"] = above
        e["below_forecast"] = ("BEARISH" if above == "BULLISH" else "BULLISH") if above else None
        out.append(e)
    return out


def calendar_bias(ev):
    """+1 bullish gold / -1 bearish / 0 for a released USD event with an actual and forecast."""
    a, f = _num(ev.get("actual")), _num(ev.get("forecast"))
    if a is None or f is None or a == f or ev.get("country") != "USD": return 0
    name = ev.get("title", "").lower(); up = a > f
    if any(k in name for k in USD_UP_BULLISH): return 1 if up else -1
    if any(k in name for k in USD_UP_BEARISH): return -1 if up else 1
    return 0

async def fetch_calendar(client):
    for attempt in range(3):
        try:
            return await _fetch_calendar_once(client)
        except (httpx.HTTPError, ValueError) as exc:
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            retryable = status is None or status in (408, 429) or status >= 500
            logging.getLogger(__name__).warning(
                "HAZWAY_CALENDAR_FAILURE attempt=%s status=%s error=%s",
                attempt + 1, status, type(exc).__name__)
            if not retryable or attempt == 2:
                raise
            await asyncio.sleep(2 ** attempt)

async def _fetch_calendar_once(client):
    r = await client.get(FF_URL, headers=UA, timeout=10, follow_redirects=True); r.raise_for_status()
    out = []
    for e in r.json():
        try: t = dt.datetime.fromisoformat(e["date"]).astimezone(dt.timezone.utc)
        except Exception: continue
        out.append({"title": e.get("title", ""), "country": e.get("country", ""), "impact": e.get("impact", ""),
                    "time": t.isoformat(timespec="minutes"), "forecast": e.get("forecast", ""),
                    "previous": e.get("previous", ""), "actual": e.get("actual", "")})
    return out

async def fetch_feed(client, name, url):
    r = await client.get(url, headers=UA, timeout=20, follow_redirects=True); r.raise_for_status()
    root = ET.fromstring(r.content); items = []
    for it in root.iter("item"):
        title = html.unescape((it.findtext("title") or "").strip())
        if not title: continue
        if name != "Google News" and not re.search(r"gold|xau|bullion|fed|dollar|yield|inflation|powell", title, re.I): continue
        items.append({"source": name, "title": title[:160], "link": (it.findtext("link") or "").strip(),
                      "published": (it.findtext("pubDate") or "").strip()})
    return items[:15]

async def claude_read(S, items, events):
    """Optional: let Claude give the overall call when an Anthropic key is set."""
    if not getattr(S, "ANTHROPIC_KEY", None): return None
    lines = "\n".join(f"- {i['title']}" for i in items[:25])
    cal = "\n".join(f"- {e['time']} {e['country']} {e['title']} ({e['impact']}) actual {e['actual'] or '—'} vs forecast {e['forecast'] or '—'}" for e in events[:15])
    prompt = ("You are a gold (XAUUSD) news analyst. From these headlines and calendar events, is the news flow "
              "bullish, bearish or neutral for gold over the next few hours? Reply with JSON only: "
              '{"bias":"BULLISH|BEARISH|NEUTRAL","confidence":1-10,"why":"one sentence"}\n\nHeadlines:\n' + lines + "\n\nCalendar:\n" + cal)
    try:
        async with httpx.AsyncClient(timeout=40) as c:
            r = await c.post("https://api.anthropic.com/v1/messages",
                             headers={"x-api-key": S.ANTHROPIC_KEY, "anthropic-version": "2023-06-01"},
                             json={"model": S.CLAUDE_MODEL, "max_tokens": 200, "messages": [{"role": "user", "content": prompt}]})
            txt = r.json()["content"][0]["text"]
            return json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
    except Exception:
        return None

async def scan(S):
    now = dt.datetime.now(dt.timezone.utc)
    from calendar_reliability import previous_news
    prior=previous_news(S,now)
    # A quick redeployment must not immediately request a recently verified feed again.
    if prior and (now-dt.datetime.fromisoformat(prior["calendar_at"])).total_seconds()<300:
        return prior
    async with httpx.AsyncClient() as client:
        from calendar_reliability import fetch
        res = await asyncio.gather(fetch(S,client,FF_URL,UA,now), *[fetch_feed(client, n, u) for n, u in FEEDS.items()],
                                   return_exceptions=True)
    cal,calendar_source,calendar_at,calendar_health = res[0] if not isinstance(res[0], Exception) else ([],None,None,{"state":"unavailable"})
    if not calendar_source and prior:
        return {**prior,"calendar_health":calendar_health}
    sources_ok = ([calendar_source] if calendar_source else []) + \
                 [n for n, r in zip(FEEDS, res[1:]) if not isinstance(r, Exception)]
    heads, seen = [], set()
    for r in res[1:]:
        if isinstance(r, Exception): continue
        for i in r:
            k = i["title"].lower()[:70]
            if k in seen: continue
            seen.add(k); i["score"] = headline_score(i["title"]); heads.append(i)

    usd = [e for e in cal if e["country"] == "USD" and e["impact"] in ("High", "Medium")]
    released = [e for e in usd if e["actual"] and dt.datetime.fromisoformat(e["time"]) > now - dt.timedelta(hours=24)]
    for e in released: e["score"] = calendar_bias(e) * (2 if e["impact"] == "High" else 1)
    # everything still to come this week: all USD events plus any other currency's red folder
    ahead = [e for e in cal if dt.datetime.fromisoformat(e["time"]) > now - dt.timedelta(minutes=5)
             and (e["country"] == "USD" or e["impact"] == "High")]
    for e in ahead:
        e["impact_label"] = IMPACT.get(e["impact"], e["impact"]); e["expect"] = expectation(e)
    upcoming = sorted([e for e in ahead if e["impact"] in ("High", "Medium") or e["country"] == "USD"],
                      key=lambda e: (e["time"], e["impact"] != "High"))[:20]
    red = [e for e in upcoming if e["impact"] == "High"]
    nxt = next((e for e in upcoming if e["impact"] == "High"), None)
    mins_to_next = (dt.datetime.fromisoformat(nxt["time"]) - now).total_seconds() / 60 if nxt else None
    last_high = max((dt.datetime.fromisoformat(e["time"]) for e in usd if e["impact"] == "High"
                     and dt.datetime.fromisoformat(e["time"]) <= now), default=None)
    mins_since = (now - last_high).total_seconds() / 60 if last_high else None

    raw = sum(i["score"] for i in heads) * 0.5 + sum(e.get("score", 0) for e in released) * 1.5
    bias = "BULLISH" if raw >= 2 else "BEARISH" if raw <= -2 else "NEUTRAL"
    why = f"{sum(i['score'] > 0 for i in heads)} bullish vs {sum(i['score'] < 0 for i in heads)} bearish headlines"
    if released: why += f" · {len(released)} USD releases scored"
    ai = await claude_read(S, heads, released + upcoming)
    if ai and ai.get("bias") in ("BULLISH", "BEARISH", "NEUTRAL"):
        bias, why = ai["bias"], f"Claude ({ai.get('confidence', '?')}/10): {ai.get('why', '')}"

    blackout = (mins_to_next is not None and 0 <= mins_to_next <= 30) or (mins_since is not None and mins_since <= 15)
    # Read-only city calendar: expose the full available feed horizon without changing
    # upcoming/red_folder, the news score, or any trading/risk decisions.
    # Keep the last 60 minutes so NewsGuard's 15-minute post-release cooldown
    # (USD and other high-impact) survives a Railway restart.
    city_calendar = city_calendar_events(cal, now)
    calendar_valid = bool(calendar_source and cal and any(
        abs((dt.datetime.fromisoformat(e["time"])-now).total_seconds()) <= 7*86400 for e in cal))
    return {"at": now.isoformat(timespec="seconds"), "bias": bias, "score": round(raw, 1), "why": why,
            "calendar_valid":calendar_valid, "calendar_source":calendar_source, "calendar_at":calendar_at, "calendar_health":calendar_health,
            "risk_calendar":[{"time":e["time"],"title":e["title"],"country":e["country"],"impact":e["impact"]}
                             for e in cal if e["country"]=="USD" and e["impact"]=="High"],
            "city_calendar": city_calendar, "calendar_horizon": (calendar_source or "Unavailable")+" validated calendar",
            "sources": sources_ok, "headlines": sorted(heads, key=lambda i: -abs(i["score"]))[:12],
            "released": released[:8], "upcoming": upcoming, "red_folder": red[:10],
            "next_high": nxt, "mins_to_next": round(mins_to_next) if mins_to_next is not None else None,
            "blackout": blackout,
            "blackout_why": (f"{nxt['title']} in {round(mins_to_next)} min" if mins_to_next is not None and 0 <= mins_to_next <= 30
                             else "15 min after a high-impact USD release" if blackout else "")}
