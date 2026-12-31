# Quant Trader and gold bot follow-up audit

Existing features were checked before additions. Graphify 0.9.129 code-only
graph: 527 source files, 8,939 nodes, 21,145 edges. No LLM, external source
upload or new paid provider used; graph output excluded from source control.
Refresh with `graphify update . --no-cluster`. The graph is not a proof of
complete runtime coverage, so confirm affected call sites with source/tests.

Public feature inspiration (no vendor return claims or proprietary code):

- [Gold Multi Timeframe EA](https://www.mql5.com/en/market/product/190273):
  liquidity/displacement/FVG, staged timeframe confirmation, news/spread/risk.
  Already represented in Hazway's structure/quality gates, S/D and FVG
  detectors, four-stage timeframe review, macro/calendar and safety policies.
- [Gold Scalper Pro](https://www.mql5.com/en/market/product/200745):
  higher-timeframe trend, closed price confirmation, partial and BE.
  Existing scalp coach and paper exit models are retained. No vendor claim
  is used as independent performance evidence.
- [Smart Gold Hunter](https://www.mql5.com/en/market/product/170050):
  daily loss, equity, spread, news, market-close protection. Existing
  kill/daily/weekly/market protection preserved; actual terminal proof open.
- [Gold Entry MT5](https://www.mql5.com/en/market/product/209327):
  broker-minimum risk guard and strategy testing. Existing GBP calculator
  and exact-step paper-plan preflight retained. No lot increase to enable
  partials, recovery sizing, grid or martingale.
- [MT5 Strategy Tester](https://www.metatrader5.com/en/terminal/help/algotrading/testing),
  [QuantConnect fill models](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/key-concepts)
  and [Freqtrade causal checks](https://www.freqtrade.io/en/latest/lookahead-analysis/)
  support real-tick/broker delay, cost realism and causal backtest review.
  Actual MT5 demo installation, symbol specs, order lifecycle and fills remain
  prerequisites, not claimed verified.

New native project Quant Trader skill and Jarvis read-only tool use current
evidence. The readiness scorecard distinguishes operational scanner checks
from forward target evidence, independent confirmation, broker specs and
actual paper-to-demo execution parity. It is not an order gate and never
enables real money; no isolated bot, paid package or changed paper lineup.

HayZ-style H1 zone research already existed as a shared advisory zone and
offline replay. Now first retest, proximal reclaim and inside rejection
use that *same* known-before-confirmation H1 FVG/swing-break model, only on
complete minutes within six hours. The actual strategy roster is unchanged.
These are independent interpretations, not Hazy's private code; no
retroactive candidate or actual published signal is created. Existing
prospective target study compares the same modeled fill/stop/cost at
100/110/120/130p. Added day counts, conservative hit-rate bounds, expectancy,
profit factor, regime groups and additional explicit cost haircut. Haircut is
not a second executed-fill path or chronological portfolio drawdown result.

Current historical replay: 126,096 M1 owner-provided bars, 2026-08-06 to
2026-12-14 UTC; 35 registered/zone candidates, 14 chronological weekly
test periods (490 strategy-weeks), rolling preceding 28-day training windows.
Zero profiles met 30+ development trades, >=75% conservative TP1 rate,
positive modeled R and <=20% unknown under the predefined selection rules.
This reused historical sample is not independent forward proof. No strategy
promoted. No private data included in repository.
