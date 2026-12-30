# Standalone MT5 DEMO plan volume preflight v1

**Source-only arithmetic check, not a bridge upgrade, an order sender, a risk calculator or approval to trade.** The existing `Hazway_Bridge_EA.mq5` v1.28 is unchanged and does not load this script. Do not attach the bridge or this script to a real account as part of this check. The new MQL script immediately refuses any account whose terminal mode is not DEMO. It has no real-account opt-in, order or position function, CTrade import, network call or file write.

## What it checks

Take an explicitly described, fresh `gold-paper-plan-v1` and an **already specified hypothetical total** with the actual broker-symbol minimum, maximum and step supplied as exact decimal strings. This is not a suggestion of how many lots to trade or to deposit more funds. The standalone script accepts ordered CSV leg kinds (`target` or `runner`) and decimal fractions copied from the supplied plan. The Python mirror `mt5/plan_preflight.py` also provides `preflight_plan`, which accepts current described Signal and stored Auto 25x4 or 40/40/20 source versions only, requires exact profile fractions and unfilled target legs with internally coherent stored geometry, the recorded stop still equal to initial stop, early BE none/disabled and no profit lock, rejects unknown/unsupported/uncapped/activated/partially settled plans, and copies exact target strings (up to 16 fractional digits, separately from eight-digit lot precision) unchanged into its volume-only result. Price-grid validity is not checked. This validates the supplied description, not source authenticity. It does not send this result anywhere.

The preflight represents decimals using fixed 10^8 units, requires all supplied specs and total to be aligned, and requires all exact leg fractions to sum to one. For each fraction it reduces the ratio by GCD before multiplying integer broker step counts. If any fraction is nonintegral on the actual grid, any leg is below the minimum or above the maximum, or any input is invalid/missing, it rejects the whole allocation. It does **not** round a leg, redistribute residual steps, substitute a one-ticket exit, change the fractions or change a runner to a finite target. A runner, if declared in the generic standalone arithmetic, must be the only runner and last. The actual source adapter rejects the currently unsupported uncapped runner profile; the runner row below is purely synthetic arithmetic, never a preflight pass for a current source runner. The conservative total guard also refuses totals greater than the supplied maximum. Limits of this source: up to eight legs/eight decimal places, positive values at most 1,000,000 (a parser/overflow bound, not a volume recommendation); no signs, scientific notation, float inputs or whitespace within decimal tokens.

Proof is only that a hypothetical partition can be represented exactly by the **supplied** grid. It does not establish that the supplied grid matches a broker, sufficient margin exists, a target or stop is valid, slippage or partial fills are handled, or that price/BE/trailing/deadline/profit-lock management matches the paper strategy. All those remain in the original plan. `activation: false`, `wire_version: not_implemented`. No current or future live trade eligibility claim.

## Synthetic acceptance cases (arithmetic only)

Assume a purely illustrative 0.01 minimum and 0.01 step, with a hypothetical maximum sufficiently large for the input.

| Given hypothetical total | Declared fractions | Result |
|---:|---|---|
| 0.01 | 25/25/25/25 | Reject: exact fractions cannot be represented |
| 0.04 | 25/25/25/25 | Mathematically exact four one-step legs |
| 0.05 | 25/25/25/25 | Reject: fractional steps, no rounding |
| 0.10 | 40/40/20 | Mathematically exact 4 / 4 / 2 step legs |
| 0.10 | 40/60, final leg runner | Mathematically exact 4 / 6; runner remains uncapped |

These values are synthetic tests, **not suggested lot sizes**. Never raise volume merely to make partials possible.

## Deferred physical-terminal acceptance (demo only)

1. When the owner's computer is available, manually compile the standalone `mt5/Hazway_Demo_Plan_Preflight_v1.mq5` source in MetaEditor under Scripts, not as an EA. Review compiler output; the repository/Python source tests do not prove MQL compilation. **Do not replace or update the attached bridge.**
2. Verify the terminal is logged in to the separate demo account. Read the actual relevant broker-symbol volume min/max/step from its symbol specification and supply those values as exact decimal text; do not guess.
3. Supply a hypothetical total already established independently of this preflight and exact plan fractions/kinds. The script's default input fields are all empty. It reports a rejection or exact step allocation in the terminal journal only. No price, order, account risk or strategy changes occur.
4. Compare the dry-run journal with the Python mirror for both representable and rejected synthetic cases. Keep unverified or malformed inputs blocked. Verify a non-DEMO login would fail closed using an isolated simulated source/test harness; never attach to a real terminal to exercise this.
5. Actual MQL compilation, demo terminal and broker-specific behavior remain open. A separate explicit future implementation and validation would be needed to serialize/manage approved partials, BE, trailing stops, deadlines and fills. Neither this script nor a successful preflight automatically enables anything.
