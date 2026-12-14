"""
Hazway Gold Signals, free edition.
Runs on GitHub Actions every 10 minutes: fetches XAU/USD 5-minute candles from Twelve Data (free),
finds new Hazway SDP signals with sdp.py, posts them to the Telegram group, and replies when TP1/TP2/SL is hit.
State (last signal posted, open trades) is kept in state.json, committed back by the workflow.
"""
import calendar, json, os, sys, time
from pathlib import Path
import httpx
import sdp

TOKEN   = os.environ["TELEGRAM_BOT_TOKEN"]
GROUP   = os.environ.get("TELEGRAM_GROUP_ID", "-5442864088")
TD_KEY  = os.environ["TWELVEDATA_API_KEY"]
NAME    = os.environ.get("GROUP_NAME", "HAZWAY GOLD SIGNALS VIP")
ZONE    = float(os.environ.get("ENTRY_ZONE_PCT", "0.25"))
MAX_SL  = float(os.environ.get("MAX_SL_PIPS", "80"))
PIP     = 0.10
FRESH   = 20 * 60          # only post signals from candles that closed in the last 20 minutes
STATE   = Path(__file__).with_name("state.json")

def load_state():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"last_signal_time": 0, "open": []}

def candles():
    r = httpx.get("https://api.twelvedata.com/time_series", timeout=30, params={
        "symbol": "XAU/USD", "interval": "5min", "outputsize": 500, "timezone": "UTC", "apikey": TD_KEY})
    j = r.json()
    if j.get("status") != "ok":
        sys.exit(f"Twelve Data error: {j.get('message')}")
    out = []
    for v in reversed(j["values"]):
        t = calendar.timegm(time.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S"))
        out.append({"time": t, "open": float(v["open"]), "high": float(v["high"]),
                    "low": float(v["low"]), "close": float(v["close"])})
    return out[:-1]   # drop the candle that is still forming

def send(text, reply_to=None):
    body = {"chat_id": GROUP, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_to:
        body["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
    j = httpx.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json=body, timeout=20).json()
    if not j.get("ok"):
        print("Telegram error:", j.get("description")); return None
    return j["result"]["message_id"]

f2 = lambda x: f"{x:.2f}"

def signal_msg(s):
    buy = s["side"] == "BUY"
    w = abs(s["entry"] - s["sl"]) * ZONE
    lo, hi = (s["entry"] - w, s["entry"]) if buy else (s["entry"], s["entry"] + w)
    return "\n".join([
        f"🟡 <b>{NAME}</b>", "",
        ("🟢 <b>BUY GOLD NOW</b>" if buy else "🔴 <b>SELL GOLD NOW</b>") + "  ·  XAUUSD · M5", "",
        f"📍 Entry zone:  <code>{f2(lo)} – {f2(hi)}</code>",
        f"🛑 Stop loss:  <code>{f2(s['sl'])}</code>  ({s['risk_pips']:.0f} pips)",
        f"🎯 TP1:  <code>{f2(s['tp1'])}</code>  (1:2)",
        f"🎯 TP2:  <code>{f2(s['tp2'])}</code>  (1:3)", "",
        "Move SL to entry at TP1. Risk 1–2% per trade.",
        "<i>Hazway SDP · not financial advice</i>"])

def track(st, c):
    still = []
    for t in st["open"]:
        buy = t["side"] == "BUY"
        bars = [b for b in c if b["time"] > t["checked"]]
        stop = t["entry"] if t["tp1_hit"] else t["sl"]
        done = None
        for b in bars:
            t["checked"] = b["time"]
            if (b["low"] <= stop) if buy else (b["high"] >= stop):
                done = ("🔒 Back to entry. TP1 banked, rest closed at breakeven." if t["tp1_hit"]
                        else f"❌ Stop loss hit (−{t['risk_pips']:.0f} pips). On to the next one."); break
            if (b["high"] >= t["tp2"]) if buy else (b["low"] <= t["tp2"]):
                done = f"🎯🎯 <b>TP2 HIT</b>  +{abs(t['tp2'] - t['entry']) / PIP:.0f} pips 💰"; break
            if not t["tp1_hit"] and ((b["high"] >= t["tp1"]) if buy else (b["low"] <= t["tp1"])):
                t["tp1_hit"] = True; stop = t["entry"]
                send(f"✅ <b>TP1 HIT</b>  +{abs(t['tp1'] - t['entry']) / PIP:.0f} pips. Move SL to entry 🔒", t["msg_id"])
        if done:
            send(done + f"\n<i>{t['side']} XAUUSD @ {f2(t['entry'])}</i>", t["msg_id"])
        elif time.time() - t["time"] < 2 * 86400:   # stop tracking after 2 days
            still.append(t)
    st["open"] = still

def main():
    st = load_state(); c = candles()
    track(st, c)
    res = sdp.compute(c, max_sl=MAX_SL)
    now = time.time()
    for s in res["signals"]:
        if s["time"] <= st["last_signal_time"]:
            continue
        st["last_signal_time"] = s["time"]
        if now - (s["time"] + 300) > FRESH:
            continue                       # too old to post (e.g. first run)
        mid = send(signal_msg(s))
        print("posted", s["side"], s["entry"], "msg", mid)
        if mid:
            st["open"].append({**s, "msg_id": mid, "tp1_hit": False, "checked": s["time"]})
    STATE.write_text(json.dumps(st, indent=1))
    print(f"ok: {len(c)} candles, {len(res['signals'])} signals in window, {len(st['open'])} open")

if __name__ == "__main__":
    # Retired publisher: Railway council is the only authorised call source.
    # Keep this scheduled workflow harmless, including old trade follow-ups.
    print("Legacy direct publisher disabled: strong-only Railway council owns all calls.")
