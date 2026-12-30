# Hazway research integrity audit — 2026-12-29

## Standards

- Existing production repository and existing strategy/scanner/footprint/quote archive; no competing engine.
- Paper XAUUSD only. OANDA is the only authoritative gold quote source. Binance XAUUSDT is supplemental venue order flow, not OANDA or COMEX execution. No Dukascopy.
- Every research result must identify its data, model, decision timestamp, known coverage and execution assumptions. Missing observations are unknown, not simulated hits.
- Mandatory strategy predicates and safety gates remain in force; descriptive research does not promote or veto a strategy. Only corrected, versioned prospective results can affect same-side ordering, subject to the existing minimum sample.
- Never combine observational candidate P&L into independent portfolio returns.

## Verified exploratory replay

Input: owner's previously supplied OANDA practice mid-only XAUUSD M1, 126,096 observations, 2026-08-06 19:57 UTC through 2026-12-14 19:56 UTC. Source download script requested completed OANDA mid candles. There are 92 non-contiguous minute transitions, including normal market closures; until a verified session-aware bid/ask history is available they do not establish what occurred in between. Assumptions: $0.35 spread, $0.05 adverse slippage per side, no verified historical news calendar.

The previous and corrected existing gold replay were rerun against the identical input. 102 of 256 configurations changed resolved trade count and net R; 497 gap outcomes across configurations (not 497 unique trades). For legacy retest, structural stop, 2R, previous 74 resolved / +6.486R versus corrected 63 resolved / -3.432R, eight unknown. Different eligible counts also reflect rejection of retests spanning missing 15-minute observations. Old reports are not reliable promotion evidence.

The existing tool now supports a paired candidate exit comparison:

`python -m tools.gold_entry_replay /path/to/owner_m1.json --paired-exits`

Five diagnostic policies; same fully classifiable candidates for each in a cohort: fixed 2R, fixed 3R, 40/40/20 at 1/2/3R with BE after TP1, existing four-quarter 1–4R ladder, and proposed 40/30/20/10 small runner (1R trail after TP3). These are research assumptions, not a change to official trade plans.

128 entry/stop cohorts; 2,035 paired candidates summed across overlapping variants, not distinct trades. Only 25 cohorts have at least 30 paired results. Example structural legacy retest cohort: 86 eligible, 74 common resolved, 12 unknown:

| Model | Mean R per paired candidate | Positive R |
|---|---:|---:|
| Fixed 2R | -0.0339 | 32.43% |
| Fixed 3R | 0.0742 | 27.03% |
| 40/40/20 BE | 0.0201 | 51.35% |
| Scanner 25x4 BE | 0.0607 | 51.35% |
| 40/30/20/10 runner | 0.0330 | 51.35% |

The last-quarter subset for this cohort has only six common candidates and negative expectancy under every policy; the dataset was previously used for research, so it is not genuinely unseen. No policy has qualified for universal use.

## Existing live evidence and limits

- The private OANDA archive is bounded at 100,000 samples and 24 hours, whichever comes first. Actual OANDA API supplies at most four price samples per second, not complete exchange ticks: https://developer.oanda.com/rest-live-v20/pricing-ep/
- The sampled market-entry research reuses that archive and is isolated from the official signal ledger. It models first received executable bid/ask after decision, sample-observed stop gaps, partial at original TP1 then BE and TP2, without extra latency/commission/slippage model. Missing sequences, restarts, retention or coverage limits remain unknown. This is not the separately tested five-model exit experiment.
- Footprint observations require actual price-level data, complete source-minute coverage, prospective levels, and a frozen prior-volatility threshold. Retrospective observations remain legacy rather than win evidence.
- Existing strategy-specific exits differ from the scanner's four-target ladder. Do not rewrite open positions or unify live order management until exact execution parity on the tested paper models is demonstrated.

## Remaining engineering sequence

1. Session-aware historical bid/ask data and archive coverage metrics; replay the same entry/stop/exit state machine without assuming complete tick history.
2. Exact point-in-time order-flow strategy specification (daily/overnight balance, prior-session value area, meaningful levels, absorption/exhaustion/trapped participants, opposing aggression); calibrate on the accessible gold venue, verify cross-venue basis, freeze before testing. Existing candle-based or proxy-volume profiles must not be described as venue traded-volume profiles.
3. Replay every armed strategy independently, then assess overlapping trades, account exposure, spread, sessions, costs, robustness and later truly unseen data; use existing Strategy Direct, precision and Lab infrastructure.
4. HazView overlays should show the shared evidence and why criteria passed or failed. Auto must consume the same confirmed decision and management contract in paper mode only.
5. Validate all agents by measurable contribution, latency, failure and actual evidence; remove redundant decision votes only if the ablation supports removal.
6. Continue hosted regression gates, mobile/desktop real-browser checks, database/reconnect/notification checks, and Railway public health verification. No new strategies auto-promoted.

## 30 December: matched stop width and trailing exit extension

Reran the existing research tool on the same authorized owner-provided 126,096 historical M1 observations. No raw candles are included here. Added the scanner 25% x 4 R-target model with a 100-pip trail that updates only from a previously completed bar, and a paired fixed-150 widening experiment. For the stop-width comparison, 731 candidate entries were eligible and 587 were fully classifiable in every one of the six cells; 144 unresolved candidates were excluded from every cell.

| Stop model | 40/40/20 at 1/2/3R + BE | 25% x 4 at 1/2/3/4R + 100-pip trail |
|---|---:|---:|
| Structural (60–100 pips) | −51.42R | −96.81R |
| Fixed 100 pips | −39.34R | −83.82R |
| Fixed 150 pips | −2.07R | −56.74R |

These are sums across correlated, overlapping candidate variants, not an independent portfolio. The same already-screened historical sample was reused; assumed spread/slippage, bar-ordering and missing-data limitations remain. The 150-pip test only widens already eligible <=100-pip candidates; it does not validate allowing new deep structural stops or clipping wider necessary stops. All six aggregate cells are negative. No policy has been promoted, and the standalone MT5 EA still needs broker-specific demo verification.

The historical desktop replay is explicitly a current-configuration what-if, not the recorded-configuration chronological Training Centre. Cache results are isolated by date, mode, data and actual config fingerprints; missing outcome paths are not scored as wins.

OANDA's published regular XAU/USD reopening is 18:05 New York (https://www.oanda.com/uk-en/trading/hours-of-operation/). The 29 December training report's four missing minutes were the 18:00–18:04 opening interval (before the 18:05 session). The actual backup request returned no eligible candles. The shared gold/research schedule is aligned to 18:05; no previous report is rewritten and no nonexistent candles are synthesized.
