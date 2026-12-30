# Runtime headroom observation

Read-only Railway telemetry, main Hazway service, production, 30 Dec 2026 00:00–01:15 UTC, 5-minute grid (15 numeric samples each; no new service or deployment triggered). This is a short observation across releases, not a load/stress test, a guarantee of capacity, or evidence of free billing headroom.

| Measurement | Observed maximum | Configured maximum |
|---|---:|---:|
| Memory usage | 1.026 GB decimal (approx 12.83%) | 8 GB |
| CPU rate | 0.235 cores (approx 2.94%) | 8 cores |

HTTP count had 0–7 requests per bucket and HTTP 5xx count was zero across these buckets. This is a low-traffic snapshot; it does not test concurrent user/browser bursts. No persistent collector or external feed can be justified merely because this sample shows spare configured CPU/memory. Railway bills actual usage and this is not a spend forecast or an authorization to add costs. Source reachability, entitlement (especially separate Binance venue on US-region deployment), and any additional egress remain independent open conditions. Keep source probe off, no new paid service or activation. Repeat only as needed for an actual change or observed issue. Retain aggregate metrics only.
