# Reused-data exit chronology comparison (30 Dec 2026)

Owner-supplied 126,096 closed M1 OHLC; canonical complete aggregation produced 25,199 M5 bars. Raw data remains private and is not versioned in this repository. Same reused August–December sample as earlier engineering analysis, not an independent holdout. `tools/shadow_reused_audit.py` emits aggregates only. It uses OHLC-only normalization; Dappa's existing code uses unit weights when volume is absent, not real venue trades. No order, ranking, promotion or strategy-policy change. Fixed illustrative price-unit costs and correlated candidate R are not a continuous portfolio, GBP profits, observed fills or forecast.

## Generic legacy exit simulator vs contiguous report-only shadow

Same emitted market-mode candidate set per family, not necessarily live eligible/approved under Strategy Direct. Legacy numeric outcomes may include gaps/tail; shadow resolved-only total excludes unknown. Do not compare totals as matched portfolio performance.

| Registered mode | Emitted | Legacy numeric / total R (unverified) | Shadow resolved / unknown | Shadow resolved-only total R |
|---|---:|---:|---:|---:|
| London breakout 5m (Asia range) | 34 | 34 / +0.487 | 34 / 0 | +0.487 |
| S/D zone rejection 5m (1h zones) | 10 | 10 / +5.664 | 10 / 0 | +5.664 |
| Hazway SDP 5m (swing 5) | 112 | 112 / −23.700 | 100 / 12 | −27.828 |
| Liquidity sweep 5m | 1443 | 1443 / −120.971 | 1408 / 35 | −148.859 |
| Donchian breakout 15m (20) | 351 | 351 / +35.430 | 319 / 32 | +21.458 |

Shadow exclusions: all 12 SDP and 35 liquidity sweep unresolved were gaps; Donchian 31 gaps and 1 data end. Resolved-only positive results do not qualify for activation, especially 10–34 candidate populations, and no independent prospective evidence is asserted. Legacy active selection/gates intentionally untouched by separate shadow.

## Dappa own-exit provenance before/after source correction

Legacy exact #298 source 8352791 vs corrected #300 own-exit behavior in #301/#302 candidate; same supplied data and market-mode variant. Emitted populations differ because unresolved paths reserve the modeled slot, so these are **not matched entries**. Legacy own_R has no trusted contiguous settlement provenance.

| All-six-setup Dappa mode | Legacy emitted/numeric, unverified total R | Corrected emitted/resolved/unknown | Corrected resolved-only total R |
|---|---|---|---:|
| 5m | 90/90, −18.539 | 80/71/9 | −13.312 |
| 15m | 14/14, +8.781 | 11/8/3 | −4.274 |
| 1h | 0/0, unavailable | 0/0/0 | unavailable |

All 12 corrected unresolved paths were data gaps. All 79 corrected resolved outcomes settled at a stop (which can follow partial/trailing), not an arbitrary truncated-tail close. Legacy apparent positive 15m result cannot be relied on; corrected sample is negative among only eight resolved candidates and cannot establish independent expectancy. Do not change armed strategies or claim improvement on this reused dataset.
