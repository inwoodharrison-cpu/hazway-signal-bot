# HayZ-style fixed-risk and H1 POI: independent evaluation
The observed demo uses a fixed-lot risk budget, a maximum gold price-distance stop and 1R–10R balance scenarios. Its displayed example is 10,000 USD balance, 5% risk, a 20 USD move and 100 oz per lot, giving 0.25 lots and 500 USD at 1R before costs. Hazway reproduces that arithmetic in GBP with explicit FX, costs and verified volume rules. It saves the maximum stop, initial 1R and 10R review goal; there is no automatic lot increase or broker execution.

The observed H1 FVG / swing-break POI uses a 100 Hazway-pip width. The independent research implementation anchors this at the distal FVG edge, tests only completed prices and tracks M15 close invalidation. It is demonstrably **not** the private original strategy. A 100-pip zone plus distal buffer and confirmation beyond the proximal edge generally cannot fit the existing universal 100-pip cap.

Replay command: `python -m tools.hayz_h1_replay /path/to/owner/m1.json`.
Input: 126,096 owner-supplied M1 midpoint observations, 2,012 complete H1 bars, 75 causally identified zones. The first 70% of observed minutes is development (54 zones); the later period starts 5 November 2026 03:55 UTC (21 zones). Midpoint-only spread 0.35 and adverse slippage 0.05 per side are assumptions, not measured broker fills. Six-hour retest, 12-hour maximum hold, stop-first ambiguity; exits at observed open on gaps. Each candidate is evaluated independently; overlaps are not a portfolio. No verified historic news/calendar, no independent multi-year or forward validation.

| Entry variant | 100-pip cap / 300-pip target, later sample | 200-pip cap / 300-pip target, later sample | 200-pip cap, aligned M15/H1/H4, later sample |
|---|---:|---:|---:|
| First retest, next open | 4 trades, -4.00R | 9 trades, -2.05R | 0 trades |
| Proximal reclaim | 0 trades | 8 trades, -1.88R | 0 trades |
| Inside-zone rejection | 5 trades, -0.84R | 7 trades, -0.95R | 0 trades |

The later sample is small, and widening the stop did not establish a positive edge. Aligned variants lack any later-sample fills. **Keep 200-pip variants research-only; do not change live/paper strategy selection or the existing 60–100-pip constraint on this evidence.** No raw owner prices are included.
