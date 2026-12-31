# Prospective evidence pipeline

No change to live execution, paper book, selected core strategies or actual
entry safety gates. No new service, paid source, historical relabeling or
automatic strategy promotion.

- The existing all-session research worker records only freshly observed
  OANDA post-confirmation candidates. Structural stops use the shared trade
  quality policy; wider stops are research-only and require four-timeframe
  alignment. Entries are approximated at the next confirmed M1 open, using
  the spread observed at the decision and conservative fixed adverse slippage.
- Original R-based targets and 100/110/120/130-pip first targets share the
  same entry, stop and cost assumptions. Each alternative banks 40% at TP1,
  subsequently protects approximate cost-adjusted break-even and uses a
  300-pip runner. No broker fill is asserted. Stop-first ambiguity and gaps
  are conservative or unknown; overlapping studies are not independent.
- Versioned settled results, held candidates, pending case counts and
  confidence bounds are separate from actual published paper calls.
  The dashboard shows the exact authorized lineup and why a session is
  unarmed, while research continues independently across sessions.
- OANDA sampled quotes are compared with completed native candles and
  paired detector decisions; all gaps/reconnects are excluded. The native
  completed candle remains authoritative. No additional provider calls,
  order publication or fabricated exchange data.
- `python -m tools.tp1_research PRIVATE_M1_FILE --walkforward` runs a rolling
  28-day development / 7-day unseen test, with a fixed 120-pip/100-cap
  benchmark. Candidate selection uses prior evidence only; results are
  exploratory, not independent prospective proof, and do not arm strategies.
