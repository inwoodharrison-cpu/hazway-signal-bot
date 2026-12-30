# TP1 and strategy-specific protective stops
## Observed fixed 200-pip benchmark
Independent replay on 126,096 owner-supplied M1 midpoint bars. All 35 static/known tuned strategy variants screened using complete bar aggregation and fixed-cutoff causal geometry checks; one non-overlapping position per strategy/cohort. Current protective stop policy replayed using confirmed reaction, zone/wick, ATR, adjacent liquidity and synthetic spread; 100-pip cap vs 200-pip research cap, with separate M15/H1/H4 alignment. 40% simulated partial when a net +200-pip TP1 is observed, remainder at cost-adjusted BE or +300-pip TP2. Gap/stop-first assumptions, horizon expiry and missing data counted explicitly. No verified historic calendar, broker bid/ask, or independent multiyear or forward result; this is not exact production admission or actual fills. Later sample starts 5 November 2026 03:55 UTC.

No variant demonstrated 75–80% TP1 with at least 30 later-sample entered trades. High percentages based on 1–3 entries are not credible validation. Examples (wide research cap, *without* automatic promotion):
- Hazway SDP 5m swing 5: 21/50 reached TP1 (42%), +8.36R on known partial/runner outcomes.
- Hazway SDP 5m swing 7: 14/37 (37.84%), +0.706R known.
- Donchian 15m (20): 7/16 (43.75%), +7.022R known; small sample.
- FVG retest 5m: 22/68 (32.35%), −1.147R known.
- Tuned Donchian 15m (50): 4/12 (33.33%), +2.898R known.
- 200-pip width with strict MTF alignment generated very few observations.

## Strategy-specific safety
The S/D rejection detector, key zone bounce and SDP V4 already anchor beyond the relevant distal edge/reaction with a buffer. Standard publication also moves stops outward for confirmed swing/recent wick and adjacent liquidity, using max(10 Hazway pips, 0.25 ATR, twice observed spread) clearance; a stop exceeding 100 pips is rejected, never clamped. As-tested paper paths retain strategy-specific geometry and run the independent gold guard. Corrected detector gaps:
- Sweep inside a supply/demand zone: use both the actual matching, still-active distal edge and swept wick; reject zones invalidated by an observed higher-timeframe close.
- Reaction zone: protect both the full zone and rejection wick; keep 60–100-pip filter.
- FVG retest: protect the farther of the FVG distal edge or rejection wick.

No automatic widening or TP change in production. The 200-pip cap is research only; the independent paper boundary is unchanged.

## Revised 100–130 pip TP1
Run `python -m tools.tp1_research OWNER_M1_JSON --adaptive`. The strategy-specific research tries 100/110/120/130-pip first targets and a 300-pip runner, with sessions ALL/Asia/London/overlap/New York and a 100-pip structural cap or a 200-pip research cap only with multi-timeframe trend agreement. Development selection requires 30+ entries, 75%+ TP1 lower bound, positive known return, at most 20% unknown; at most one locked later check per strategy. No tuning on later set, no automatic promotion. The Coach and recorded TP1 audit display the 100–130-pip band independently of all planned targets and exact 200-pip comparison.

## Completed 100–130-pip selection result
All 35 registered/known tuned variants ran. 56 development profiles had at least 30 entered trades. None met the predeclared 75% first-target rate and positive-return selection requirements; consequently no rule was promoted to a later-sample check. The highest sufficiently sampled development TP1 rate was London RSI(2) reversion at 100 pips: 34/65 (52.31%), +23.869R on known modeled outcomes. Next were Asia previous-day high/low sweep at 100 pips (15/32, 46.88%), Asia FVG 5m at 100 pips (18/39, 46.15%), and London 5m liquidity sweep at 100 pips (46/101, 45.54%). These are not independent or confirmed live edges. Keep the existing paper strategy selection and collect additional forward evidence.
