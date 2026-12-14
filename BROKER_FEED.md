# XAU/USD market data and failover

One provider drives the whole desk at a time (scanner, technical agents, trade tracker, City charts). The Doctor and `market_feed.py` pick the first healthy provider in `FEED_ORDER` (default `oanda,dukascopy,twelve_data`). Quote, minutes, five-minute and daily history always come from that same provider. Providers are never spliced.

A provider is healthy when its quote is at most 15 s old and its closed one-minute history is complete for the last hour and no more than 75 s behind.

| Provider | Needs | Notes |
|---|---|---|
| OANDA v20 | `OANDA_PRACTICE_TOKEN`, `OANDA_PRACTICE_ACCOUNT_ID` | Read-only GET pricing stream + candles. The adapter tries the practice host and then the live (fxTrade) host, so either kind of token works. No order endpoint is ever called. |
| Dukascopy | nothing | Free, keyless ticks and candles (mid of bid/ask). |
| Twelve Data | `TWELVEDATA_API_KEY` | Used last. After a "run out of API credits" reply it pauses until 00:00 UTC instead of retrying every cycle. |

Status: `/api/desk/feed` (no prices, tokens or account IDs). If OANDA shows `auth_hint`, follow it: a 401 on both hosts means the token itself is wrong or revoked.

## Paper mode

`HAZWAY_SIGNAL_MODE` defaults to `paper`: approved calls are logged in the paper ledger, tracked to TP1/TP2/stop and sent to `TELEGRAM_CHAT_ID` only, marked PAPER. Nothing is posted to the group. Set `HAZWAY_SIGNAL_MODE=live` in Railway to post to the group again. The 8/10 Quant floor, council, Risk Guard and timing gates are unchanged in both modes.

## Licensing

OANDA prices are only shown on the City chart to viewers signed in through `/broker-access` with `OANDA_CHART_DISPLAY=1`. Everyone else sees Dukascopy display prices. Respect each provider's data terms.

## Verification

Each deploy runs `paper_checks.py` inside production and records the result, feed status and Telegram reachability at `/api/desk/verification`. The Telegram delivery check goes to the owner's private chat at most once a day, never to the group.
