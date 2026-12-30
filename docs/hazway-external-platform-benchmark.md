# External platform benchmark and causal signal audit

As requested, compare existing functionality and transparent, testable concepts rather than purchase or clone closed vendor systems. All additions must remain free, use existing infrastructure, and stay paper/demo; no paid APIs, trials, data subscriptions or new paid services. MT5 terminal is intentionally offline, so a real-tick vendor demo comparison is deferred; do not represent published listings or output of an independent baseline as actual commercial EA backtests.

## Public feature comparisons

| Source | Public capability or concept | Hazway comparison and action |
|---|---|---|
| [MetaTrader 5 Strategy Tester](https://www.metatrader5.com/en/terminal/help/algotrading/testing) | Broker real-tick modeling, forward segment, execution delays | M1 historical and observed quote-path paper research exist. Actual broker terminal and real tick archive are not available in this run; no fabricated tick simulation. Preserve explicit unknown paths and consider prospective cost/latency sensitivity. |
| [Freqtrade lookahead analysis](https://www.freqtrade.io/en/latest/lookahead-analysis/) and [recursive analysis](https://www.freqtrade.io/en/latest/recursive-analysis/) | Compare signals/indicator outputs with progressively withheld data and different startup windows | Strategy Direct already re-runs a closed prefix before publication, several strategy tests check causality. Add a broad report-only real-history timestamp/geometry and warm-up comparison, retaining unsupported/no-signal cases separately. |
| [QuantConnect reality modeling](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/key-concepts) and [fill models](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/key-concepts) | Separate fill, fee, spread/slippage and brokerage modeling | Existing Gold replay uses conservative modeled spread/slippage, stop-first, gaps and no-chase conditions; benchmark same assumptions rather than compare marketed returns with our paper results. Actual bid/ask/commission and continuous portfolio evidence remain open. |
| [Oryx Gold](https://www.mql5.com/en/market/product/210237), [Halberd Gold](https://www.mql5.com/en/market/product/207186) | Vendor descriptions of confirmed swing breakouts, session controls and volatility-aware trading | Compare open rolling-range baseline with generic causally confirmed swing breakout on same data and costs. Neither exact proprietary algorithm or seller backtest independently verified. See gold breakout comparison; no activation. |
| [Smart Gold Hunter](https://www.mql5.com/en/market/product/170050), [Gaus Gold X](https://www.mql5.com/en/market/product/207733) | Vendor descriptions of spread, calendar, market close, equity/daily protection and risk sizing | Hazway already has independent risk, session and spread guards plus GBP sizing; continue auditing enforcement and paper exit behavior instead of introducing a duplicate or unvalidated new gate. No grid/martingale/recovery sizing additions. |

## Executed causal and warm-up check

Command: `python -m tools.strategy_causal_audit /path/to/owner_m1.json`. Private owner data not included. This is a mechanical review of reused historical mid OHLC, not fill, profitability or independent validation. 126,096 ordered M1 records; 7,200 complete recent 5m bars from 2026-11-06T11:00:00+00:00 to 2026-12-14T19:55:00+00:00. Each variant compared full-sample entry geometry with historical prefix at 55%, 75%, 90%; independently compared recent 200 bars' signal geometry with 1,000 vs 3,000 warm-up bars at those cutoffs. No raw prices leave the private workspace.

- 25 strategy/mode combinations assessed, 24 generated signals on the sample. 75 prefix and 75 warm-up comparisons; zero timestamp/geometry disagreements on the sampled cutoffs.
- One dynamic tuned Donchian label absent from the static registration was explicitly marked not checked. One 1h ORB variant fired zero signals, so no meaningful trigger verification. These are not passes.
- A direct regression discovered a legacy Fib limit fill and stop on the same candle was labeled with the previous candle timestamp to force a loss. Fixed it to record the actual fill time and explicit conservative stopped-on-fill outcome, maintaining loss accounting. Does not arm Fib entries or change active market-entry logic.
- Finite cutoffs can miss rare defects, and the test does not prove full causal behavior, historical news availability or execution parity. Further tests should cover exact entry times and alternate regimes, especially Dappa own-exit outcome provenance and legacy daily/annual simulator gaps. Existing live verification remains independent of this descriptive audit.

## Readiness

No tested benchmark proved an improved gold trading edge. The next priorities are shared realistic cost and chronological settlement evidence, always-on prospective flow with cross-venue basis, and full parity tests across the 12 workstreams. The UI remains gated behind verified functional readiness.
