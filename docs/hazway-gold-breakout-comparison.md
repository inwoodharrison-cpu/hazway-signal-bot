# Gold breakout baseline comparison (exploratory)

This is an internal research experiment, not a commercial EA backtest, an independent holdout, or a change to Hazway's trading strategies. The exact entry and exit algorithms of commercial Gold EAs have not been provided. Public descriptions of swing/fractal breakout and volatility-aware stops motivate testing a simple causal breakout concept; vendor performance numbers must not be mixed with results from this owner dataset. Do not rank vendors on these results.

## Scope and reproducibility

- Owner-supplied 126,096 ordered XAUUSD M1 **mid** OHLC observations, 2026-08-06 19:57 to 2026-12-14 19:56 UTC. 8,337 complete M15 and 2,012 complete H1 candles. No missing minutes interpolated.
- Same elapsed-time 75% split as the existing exit research: 2026-11-12 07:56:15 UTC; early and later samples start flat, and exits at/after the cut are unknown in the early cohort. Prior candles can warm up indicators. The later sample has been reused repeatedly and is **not** a holdout.
- Run `python -m tools.gold_breakout_baselines /path/to/owner_m1.json`. The file is private and is not included.
- Compared generic confirmed swing break against the existing research's 20-bar high/low breakout seed. A swing is a strict high/low over two left and two right bars, with both confirming bars finished before the signal bar. The most recent confirmed levels must exist within the preceding 20 bars. Both use a 0.1 ATR close-through buffer, EMA50 direction, fresh closed-bar crossing, a complete preceding 20-bar window, structural stop buffer and the existing weekend rule.
- Both enter on the first **exactly timed** M1 open after confirmation, with bid/ask proxy and a no-chase limit of 0.25 initial R. Both use the identical fixed 100-pip risk, only where it does not tighten inside required structure; report a separate 150-pip sensitivity (the newer Gold cap), not a matched trade cohort across widths. One position at a time per test, fixed 2R target, 12-hour maximum hold and Friday flatten. Assumed spread $0.35 plus $0.05 slippage per fill. Stop first when both barriers touch one minute. Executable proxy uses adverse gaps at the open. No verified historical bid/ask, commissions, swaps or news/calendar filter.
- Missing M1 path or end-of-split gives **unresolved**, not a win/loss/zero-return; slot stays busy to the model's outer deadline. All metrics shown are resolved-only, incomplete evidence. Equal-weight R is not an account balance or cash profit.
- Existing M15 entry-direction seed parity, strict no-future swing confirmation, prefix invariance, gap handling and stop-first / split cutoff are covered by synthetic tests. This comparison does **not** replicate deployed multi-year H4/D1 Gold core/retest, partial/trail policy, or vendor systems. Even the full owner M1 file lacks the 220+ completed daily-bar warmup required by core rules.

## Results

| Signal / fixed stop | All resolved / unknown | Net R (resolved) | Win % (resolved) | Max drawdown R (resolved) | First 75% net R / resolved / unknown | Last 25% net R / resolved / unknown |
|---|---:|---:|---:|---:|---:|---:|
| M15 rolling high/low / 100 pips | 121 / 15 | -22.605 | 27.3 | 25.455 | -21.480 / 96 / 13 | -3.120 / 24 / 3 |
| M15 confirmed swing / 100 pips | 112 / 27 | -4.560 | 32.1 | 14.175 | -6.405 / 81 / 18 | -0.150 / 30 / 10 |
| M15 rolling high/low / 150 pips | 133 / 36 | -10.728 | 31.6 | 15.594 | -11.611 / 98 / 29 | -1.113 / 34 / 8 |
| M15 confirmed swing / 150 pips | 129 / 39 | -5.609 | 32.6 | 17.015 | -10.506 / 98 / 28 | +2.900 / 30 / 12 |
| H1 rolling high/low / 100 pips | 0 / 1 | — | — | — | — / 0 / 1 | — / 0 / 0 |
| H1 confirmed swing / 100 pips | 0 / 0 | — | — | — | — / 0 / 0 | — / 0 / 0 |
| H1 rolling high/low / 150 pips | 0 / 2 | — | — | — | — / 0 / 2 | — / 0 / 0 |
| H1 confirmed swing / 150 pips | 0 / 1 | — | — | — | — / 0 / 1 | — / 0 / 0 |

Independent split runs begin flat, so segment counts and outcomes need not add to all-period results. The M15 confirmed-swing idea reduced observed net loss at 100 pips and 150 pips but had more unknown outcomes; it did not produce a positive full-period result for either width. H1 yielded no resolved trials under these stop limits, no basis to claim a win rate. No tested strategy meets a promotion standard.

## Lessons worth investigating, not activating

- **Causal structure:** confirmed swings can be a useful alternative to a rolling extreme; keep separate research cohorts and verify retest/entry accuracy rather than chasing breakout candles. The direct-entry baseline loses on resolved observations.
- **Volatility-aware stop viability:** a fixed risk ceiling may simply be incompatible with H1 structure. Explicitly report blocked opportunities and unresolved outcomes rather than tighten stops artificially or claim H1 has passed.
- **Common evaluation:** compare every entrant on identical execution assumptions and unseen data with adequate warmup, forward paper evidence and realistic bid/ask, spread/slippage, commission and calendar. Report drawdown, trade counts, mean R, unknown paths, and worst periods; require no net-loss reliance on optimistic incomplete outcomes.
- **No commercial result claim:** published marketing pages may describe useful concepts, trade-management controls or backtesting details, but require a verifiable statement or an authorized runnable EA and broker data to make a direct performance comparison.
