# Gold paired entry timing — 31 December 2026

The 13:16 production target study contained 281 recorded candidate observations, 133 entered models, 49 next-open chase holds, 25 next-open risk-cap holds, 54 structural stops over the standard cap without wider alignment, and 18 invalidated/out-of-zone holds. Only 23/133 modeled entries had reached 100-pip TP1 (89 resolved model outcomes). These are overlapping strategy observations and target variants, not a portfolio, and no cohort passed the independent readiness screen. Liquidity sweep London had encouraging but tiny evidence (2/3 first-target hits), not proven profitability.

## Implemented comparison

The existing all-session paper research worker now compares the same newly captured and already risk-planned, 100-pip-capped opportunity on two paths:

- Next open (the existing approximation).
- Wait at most five complete M1 candles for the first directional candle which touches the original entry level and closes inside both the original and decision-quote chase zones; then enter on the next open only if the original chase and 60–100-pip risk policy still passes. A protective-stop touch before entry or expiration cancels; missing candles remain unknown. No retries after a confirmation is selected.

Both paths use the same frozen prospective stop, decision spread, 0.05 modeled adverse slippage, 100-pip TP1 with 40% partial and cost-adjusted BE, and 300-pip runner. This is intentionally a research comparison, not a new entry policy or a promise that waiting improves profit. Registry aliases and their exact generic detector copies are deduplicated by normalized strategy, confirmation, direction, timeframe and geometry. Distinct strategy opportunities can still overlap.

The existing target-study API and Scanner home research summary show matched opportunity counts, both known paths, and signed modeled R difference when known; detailed strategy/session cohorts are available through the read-only aggregate endpoint. No-entry receives zero only when known, and unknown/unfinished paths are excluded from the paired comparison. Individual R uses the respective entry-adjusted risk; the sum is not account return. No historical backfill, quote requests, additional worker, live-order changes, or automatic promotion. Existing historical target evidence is unchanged. The five registry watches and all publication rules remain as before.

Only later prospective data can establish whether the retest rule improves expectancy, first-target rate, or avoided bad entries. A frozen rule, stressed costs, enough independent days and a separate confirmation sample are required before changing publication rules.
