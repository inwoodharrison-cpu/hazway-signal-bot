# Hazway SDP Bot

TradingView spots the setup → sends it to your server → Quant rates it → you get a Telegram alert → everything shows on a live dashboard. **It never places trades.** You decide and you place them.

```
TradingView (hazway_sdp_bot.pine)
   │  alert() JSON webhook
   ▼
server.py  ──►  Quant + Risk Guard (score 0-10, TAKE / CAUTION / SKIP)
   │        ──►  Telegram message
   ▼
dashboard  (agents panel, XAUUSD M5 chart, signal log)
```

## The strategy (Hazway SDP rules)
1. Draws trendlines through the last two swing lows and the last two swing highs.
2. **Liquidity sweep:** price trades through a trendline (takes the stops resting there). The chart tints green or red while a sweep is armed.
3. **Structure flip:** within 30 bars, a candle *closes* above the last swing high (buy) or below the last swing low (sell).
4. Stop goes beyond the sweep's extreme plus a 5-pip buffer. **If the stop would be more than 80 pips, the trade is skipped** (grey "skip" label).
5. TP1 = 2R, TP2 = 3R.

Every number is an input on the indicator so you can tune it. Gold pip size is set to 0.10 ($0.10 move). If your broker counts pips differently, change "Pip size".

## 1. Run the server
Any always-on machine works: a VPS, Railway or Render. TradingView only sends webhooks to port 80/443 (https).

```bash
pip install -r requirements.txt
cp .env.example .env        # fill in your keys
uvicorn server:app --host 0.0.0.0 --port 8000
```
- Telegram: message **@BotFather** → `/newbot` → copy the token. Send your bot a message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your `chat.id`.
- Dashboard: open `https://your-server/`

## Hazway Gold Signals group (Telegram)
Every signal is posted to your group as a clean branded call: an entry zone, stop, TP1 (1:2) and TP2 (1:3), plus the Quant rating. You still get the full private alert with the rule-based Quant review. It also tells you whether the call went to the group.

**Setup**
1. In Telegram, create a group (or channel) called **Hazway Gold Signals**.
2. Add your bot to it and make it an **admin** with "Post messages".
3. Send any message in the group, then open `https://api.telegram.org/bot<TOKEN>/getUpdates`. Find `"chat":{"id":-...}` and copy that number. Normal groups start with `-`, and upgraded or large groups start with `-100`. Your Hazway Gold Signals VIP group is `-5442864088`. If Telegram ever upgrades the group, the bot follows the new ID automatically and tells you in the dashboard feed.
4. Put it in `.env` as `TELEGRAM_GROUP_ID` and restart the server.

**Entry zone:** it runs from the signal price toward the stop, and its width is 25% of the stop distance (`ENTRY_ZONE_PCT`). A 40-pip stop gives a 10-pip zone. Members never pay more than the signal price, and filling lower only improves the trade. SL and TPs stay fixed from the signal price.

**Filters:** if Quant rates a call **SKIP**, it is held back from the group and only you see it. To post only TAKE calls, set `GROUP_SKIP_VERDICTS=SKIP,CAUTION`.

**Live trade updates** (needs `TWELVEDATA_API_KEY`): the bot watches each open call. It replies under the original post with ✅ TP1 hit (and tells members to move SL to entry), 🎯 TP2 hit, ❌ stop hit, or 🔒 breakeven. Results also show in the dashboard **JOURNAL**. If TP and SL hit inside the same 5-minute candle, it counts the stop, to stay on the safe side.

## 2. Chart with the indicator inside the dashboard
TradingView's embeddable chart can't load your own scripts, so the dashboard draws its own gold chart (TradingView's open-source Lightweight Charts) and runs the same SDP logic on the server (`sdp.py`). You see the same trendlines, sweeps, BUY/SELL arrows and SL/TP lines as on TradingView.
- Get a free API key at twelvedata.com and put it in `.env` as `TWELVEDATA_API_KEY`.
- Dashboard → **CHART** → **HAZWAY SDP CHART**. It refreshes every 2 minutes, which stays inside the free plan's daily limit.
- **TRADINGVIEW LIVE** shows TradingView's plain live chart. It has no custom indicator, because their embed doesn't allow it.

Spot prices can differ slightly between data feeds, so a signal may sit a bar or two apart from TradingView's. The alerts that actually fire always come from TradingView.

## 3. Add the indicator
1. In TradingView, open the Pine Editor, paste `hazway_sdp_bot.pine` and click **Add to chart** on XAUUSD M5.
2. Open the indicator settings and set **Webhook secret** to the same private value as `WEBHOOK_SECRET` in `.env`. Use a unique random value; the webhook is disabled when the secret is unset, blank, or the example `change-me`.

## 4. Create the alert
1. Alerts → **Create alert** → Condition: *Hazway SDP Bot* → **Any alert() function call**.
2. Notifications → tick **Webhook URL** → `https://your-server/webhook`.
3. Expiration: open-ended. Save.

TradingView webhooks need a paid plan and 2-factor login turned on. TradingView only sends to port 80/443 and gives up after 3 seconds; the server answers instantly and does the Claude/Telegram work afterwards.

**Lock it to TradingView:** once it's working, set `TV_IP_ONLY=1` in `.env`. Only TradingView's four official alert servers (52.89.214.238, 34.212.75.30, 54.218.53.128, 52.32.178.7) can then send signals. If you're behind a proxy like Railway/Render, it reads the real sender from `X-Forwarded-For`. Duplicate alerts are ignored automatically. The webhook requires a fresh signal timestamp, valid XAUUSD price geometry, a passing Risk Guard check and fresh closed spot candles from Twelve Data. If these are unavailable, or the score is below the configured minimum, the alert is held back. Quant scores of 7 or higher are TAKE; other passing scores are CAUTION. The autonomous scanner's existing council and Quant decisions are unchanged. No Anthropic key is required.

The top bar shows **TRADINGVIEW LINKED** once a real alert from TradingView arrives (**TEST OK** for your own curl tests).

## Test without TradingView
Replace `REPLACE_WITH_CURRENT_UNIX_SECONDS` with the current Unix timestamp before testing. A test may be held by normal risk or data gates.

```bash
curl -X POST https://your-server/webhook -d '{"secret":"REPLACE_WITH_YOUR_PRIVATE_WEBHOOK_SECRET","symbol":"XAUUSD","tf":"5","side":"BUY","entry":2650.4,"sl":2645.1,"tp1":2661.0,"tp2":2666.3,"risk_pips":53,"time":REPLACE_WITH_CURRENT_UNIX_SECONDS}'
```

## Notes
- Backtest on older history before trusting it. Scroll back on the chart to see where the labels land.
- Signals only, not financial advice.

## Market scanner
`/scanner` ranks up to 120 markets every minute, paper-tests setups and sends ideas to MT5 only after the owner's yes. Everything about it is in [SCANNER.md](SCANNER.md).
