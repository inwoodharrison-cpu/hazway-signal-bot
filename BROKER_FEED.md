# Independent XAU/USD feed

The existing Twelve Data scanner, REST candles and strong-only publication gates remain authoritative. The optional OANDA adapter is observational only, uses the fixed practice streaming host and GET pricing endpoint, and cannot submit orders.

To enable: create an eligible OANDA v20 practice account with XAU_USD access, generate a practice API token and add `OANDA_PRACTICE_TOKEN` and `OANDA_PRACTICE_ACCOUNT_ID` as private Railway production variables. Never send tokens in chat or commit them to Git. See https://developer.oanda.com/rest-live-v20/introduction/ and https://developer.oanda.com/rest-live-v20/pricing-ep/.

Check `/api/desk/broker-feed` or `/api/desk/latency`. Confirm sustained timestamp freshness, valid bid/ask, reconnect frequency, and contemporaneous comparison with Twelve Data during multiple open sessions. The comparison measures price differences, not complete tick/candle parity. No automatic failover or publication is enabled. Different spot sources may quote different prices; do not splice candles or change tested entry levels without independent evaluation. Before enabling any broker feed for signal generation, validate broker-specific candles, entry timing and risk geometry in paper mode. Respect provider data usage and redistribution rights.

## City chart display

After confirming the account's XAU_USD real-time entitlement and permission to display its prices through the deployed site, set `OANDA_CHART_DISPLAY=1` in Railway. Default is off. The City chart uses the broker's own midpoint candle history and one-second display updates from fresh broker prices, with primary chart fallback when the broker stream is unavailable. The browser never receives the API token. Broker data is labelled display-only; cross-provider strategy overlays are suppressed to avoid misleading comparisons. Keep the dashboard access restricted as required by the provider's terms. The existing scanner and trade tracking remain unchanged and do not consume the alternative prices until separately validated. OANDA's pricing stream is sampled, not a complete tick tape.
