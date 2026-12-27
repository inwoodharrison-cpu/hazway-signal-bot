# XAU/USD market data and failover

OANDA is the only price source for the whole project (scanner, agents, trade tracker, HazView, City charts, backtests). There is no stand-in: if OANDA is not usable, the desk makes no calls.

OANDA prices are only shown on the City chart to viewers signed in through `/broker-access` with `OANDA_CHART_DISPLAY=1`. Everyone else sees no prices. Respect OANDA's data terms.

## Verification

Each deploy runs `paper_checks.py` inside production and records the result, feed status and Telegram reachability at `/api/desk/verification`. The Telegram delivery check goes to the owner's private chat at most once a day, never to the group.
