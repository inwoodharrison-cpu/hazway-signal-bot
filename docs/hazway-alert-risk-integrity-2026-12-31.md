# Alert delivery and risk-display integrity — Dec 31

After the deeper release and one-shot cleanup, the live platform returned 14/14 continuous app tasks running, 25 registered roles, 7/7 readiness checks, five due research strategies checked without errors, paper-only. The removed news briefing was a dated Dec 16 one-off; the current recurring Herald/calendar loops were not removed.

Further source/alert review found:
- The Auto scanner's two-sided quote validator accepted a future-dated REST tick and did not verify both finite, ordered bid and ask. It now rejects all such quotes in both stream and polled paths, including invalid clocks and booleans.
- The Gold-only watchdog incorrectly required a fresh Kraken crypto quote and treated scheduled OANDA closure as a live-prices outage; it now checks the actual OANDA Gold stream and skips scheduled closure alerts without claiming recovery. The multi-market desk retains its separate crypto/weekend logic.
- Open Auto paper R in the daily alert formerly treated missing marks as zero and counted stale marks. Daily text now distinguishes actual fresh recorded marks and excludes stale/unknown values; closed unknown results are excluded and counted. MT5 monetary summaries use the existing read-only GBP conversion or explicitly state GBP unavailable, never substitute another currency.
- The direct phone alert preflight previously ran before submitting work to the background thread and restarted the entire service TTL on retry. Preflight now runs at the actual transport boundary; expiry and remaining TTL are enforced per attempt. A queued or expired entry cannot be resent as fresh. First device receipt is idempotent, distinguishes delayed alert from timely display, and older clients without timing metadata are labelled unverified. A provider acknowledgement does not prove physical iPhone display.

No new orders, signal promotion, chart design changes, paid infrastructure, or test pushes sent to the actual user's device. Tests use a mocked Web Push transport; actual installed iPhone test still required.
