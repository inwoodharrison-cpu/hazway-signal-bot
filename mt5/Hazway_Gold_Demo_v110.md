# Hazway Gold v1.10 — standalone MT5 demo-validation candidate

This new source is separate from the existing Gold EA and bridge. It has a hard demo/tester lock, separate magic number and separate command/status files. The website's multi-strategy server is not the standalone EA: this is its existing M15 EMA / M5 pullback strategy with the new entry protection and exit rules, not a copy of every server strategy.

- M5 closed-candle liquidity guard: reject failed breakouts in the sweep direction and avoid chasing unconfirmed liquidity breaks. A confirmed opposite reclaim remains eligible only if the existing strategy confirms.
- Structure-based stop outside the recent three closed M5 candles, 60–100 Hazway pips ($6–$10 price distance). Never clamp a wider required stop inside structure.
- 40% at 1R, 40% at 2R, 20% at 3R if the broker volume increment represents these exactly; remaining stop goes to break-even after the first confirmed partial and retains the trailing rule.
- If the position cannot be split, use one broker TP at 3R with break-even at 1R and trailing. No increasing lots to enable partials. This is a distinct demo comparison, not the paper partial strategy.
- Equity sizing at a maximum 1% of current equity, broker minimum/step respected; never round up to minimum. If minimum volume would exceed risk cap or margin check fails, no entry.
- No guarantee of profit; actual fills can be affected by costs, slippage, gaps and market conditions.

## Validation steps

1. Use a separate hedging demo account. In MT5, inspect XAUUSD symbol specification (contract size, minimum volume, volume step, tick value, margin). Configure the demo balance to £50 or the account-currency equivalent.
2. Open this MQ5 source in Windows MetaEditor and compile. MetaEditor is not available in the cloud development environment; the source has not been compiled to EX5 yet.
3. In Strategy Tester, use XAUUSD M5, every tick based on real ticks, matching broker specifications, and default risk settings. Check journal for hard demo lock, broker minimum and invalid margin handling; test volume below minimum, exact 40/40/20 volumes, both sweep sides, and restart between partials. Compare realized R and drawdown against prior demo EA.
4. Run only on the demo chart after zero compiler errors and successful tester results. Do not attach the old and new Gold EAs together. No real account installation or operation is authorized by this candidate.

If your MT5 chart has only Hazway_Bridge_EA, it is a different bot: the bridge receives approved server trade plans, does not run this local strategy. The production server remains paper-only; this standalone demo file will not turn it into a live bridge.
