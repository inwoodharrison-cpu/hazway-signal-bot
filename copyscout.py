"""
COPY SCOUT: follows gold signal channels that rank as profitable on Telegram-to-MetaTrader, reads their
public posts (t.me/s/<channel>), and checks every call against real prices itself.

  · A channel is PROVEN only after OUR check: 10+ verified calls and profit factor >= 1.1.
  · Calls from proven channels go through the crew (Risk Guard + Scorer). If the crew agrees, the call
    is posted as "Confirmed: proven trader + Hazway crew agree"; if our Scanner called the same side
    in the last 30 min it's a "Double confirmation".
"""
import re, html, time, hashlib, datetime as dt
import httpx

RANKINGS = "https://telegramtometatrader.com/explore/rankings/gold"
UA = {"User-Agent": "Mozilla/5.0 (HazwayBot Copy Scout)"}
SKIP = {"SignalByTTMT", "ttmtapp"}
NUM = r"(\d{3,5}(?:\.\d+)?)"

def discover():
    h = httpx.get(RANKINGS, headers=UA, timeout=30).text
    return sorted({m for m in re.findall(r"t\.me/([A-Za-z0-9_]{4,})", h) if m not in SKIP})

def read_channel(name):
    h = httpx.get(f"https://t.me/s/{name}", headers=UA, timeout=30, follow_redirects=True).text
    out = []
    for post, body, when in re.findall(r'data-post="([^"]+)".*?<div class="tgme_widget_message_text[^>]*>(.*?)</div>.*?<time datetime="([^"]+)"', h, re.S):
        txt = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>", "\n", body)))
        out.append({"post": post, "time": int(dt.datetime.fromisoformat(when).timestamp()), "text": txt})
    return out

def parse(text):
    """'Buy Gold 3680 - 3688  Stop Loss 3676  TP1 3690 ...' -> signal, or None."""
    t = re.sub(r"\s+", " ", text)
    if not re.search(r"gold|xau", t, re.I): return None
    m = re.search(r"\b(buy|sell)\b(?:\s+(?:limit|stop|now))?\s*(?:gold|xau\s*/?\s*usd|xauusd)?\s*(?:@|at|now|zone|:)?\s*" + NUM + r"(?:\s*[-–/]\s*" + NUM + ")?", t, re.I)
    sl = re.search(r"\b(?:sl|stop\s*loss|stop)\b\s*[:@]?\s*" + NUM, t, re.I)
    tp = re.search(r"\btp\s*1?\b\s*[:@]?\s*" + NUM, t, re.I)
    if not (m and sl and tp): return None
    side = m.group(1).upper(); a = float(m.group(2)); b = float(m.group(3)) if m.group(3) else a
    sl, tp1 = float(sl.group(1)), float(tp.group(1))
    entry = max(a, b) if side == "BUY" else min(a, b)          # first price the zone offers
    if side == "BUY" and not (sl < entry < tp1): return None
    if side == "SELL" and not (tp1 < entry < sl): return None
    if abs(entry - sl) < 0.5 or abs(entry - sl) > 40: return None
    return {"side": side, "entry": round(entry, 2), "sl": sl, "tp1": tp1}

def outcome(sig, candles):
    """First touch after the call, stop checked first in a candle (conservative). R measured to TP1."""
    buy = sig["side"] == "BUY"; risk = abs(sig["entry"] - sig["sl"])
    for x in candles:
        if x["time"] < sig["time"]: continue
        if (x["low"] <= sig["sl"]) if buy else (x["high"] >= sig["sl"]): return "SL", -1.0
        if (x["high"] >= sig["tp1"]) if buy else (x["low"] <= sig["tp1"]): return "TP1", round(abs(sig["tp1"] - sig["entry"]) / risk, 2)
    return None, None

def key(ch, s):
    return hashlib.md5(f"{ch}|{s['side']}|{s['entry']}|{s['sl']}|{s['tp1']}".encode()).hexdigest()[:12]
