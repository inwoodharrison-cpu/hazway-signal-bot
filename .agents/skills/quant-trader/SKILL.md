---
name: quant-trader
description: Assess and refine Hazway XAUUSD strategies, entry models, backtests, forward evidence, risk, execution parity and real-money readiness. Use existing modules and quantitative methods; do not place trades.
---

# Quant Trader: Hazway native research protocol

Use this project-local skill for Gold research and release reviews. It is an
independent native implementation of general quantitative methods, not a
claim to have installed an unidentified external skill or copied proprietary
code. No new service, API, subscription, strategy promotion or order actions.

1. **Locate existing functions with Graphify before modifying**: use its
   code-only graph, not a separate data pipeline. Refresh incrementally.
2. **Market data**: trust confirmed OANDA MID bars; keep executable bid/ask,
   separate-venue tape and account/broker observations distinct. Reject
   missing, stale, conflicting or future bars. Use native scanner context.
3. **Strategy and entry**: write explicit, causal zone, sweep, rejection,
   structure and session criteria. Test confirmation/next-open vs baseline
   on the same cases, and require protective structural stops beyond
   distal edge/wick; don't compress a stop to fit a policy.
4. **Quant validation**: development, chronological unseen test,
   rolling walk-forward, prospective evidence. Examine minimum sample,
   observed TP1 hits/entered, unresolved cases, confidence intervals,
   expectancy, profit factor and cost sensitivity. Separate candidates
   by strategy/session/stop/target; overlapping cases aren't a portfolio.
   Do not claim a 75–80% hit rate until genuinely supported.
5. **Risk and execution**: preserve independent kill, daily/weekly loss,
   session, spread, volume, actual symbol specifications, stop/tick grid,
   margin, partial/BE/trailing and duplicate/restart protections. Never
   increase volume merely to fit partials, or use grid/martingale to recover.
   Keep monetary account and risk results in GBP. No Kelly allocation from
   an unverified edge and no leverage-based claims.
6. **Readiness**: operational health != strategy or broker readiness.
   Consult training_center.readiness / scanner.quant_readiness, the
   target_study ledger and bridge_compatibility. Physical broker-demo
   evidence and independent confirmation remain required; no automatic
   activation. Explain exact blockers, don't fabricate fills.
7. **Jarvis**: use the registered desk_status quant_readiness, gold_research,
   strategy_evidence and trade_room_context tools. No raw secret access.
8. **Release**: run focused unit tests and both CI workflows. Verify exact
   Railway deployed build and paper lock, report remaining limitations.

Reference methodology: MetaTrader 5 Strategy Tester real ticks and execution
delay (https://www.metatrader5.com/en/terminal/help/algotrading/testing);
QuantConnect fill/slippage models (https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/key-concepts);
Freqtrade causal checks (https://www.freqtrade.io/en/latest/lookahead-analysis/).
