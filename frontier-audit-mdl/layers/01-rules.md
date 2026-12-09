## Strict Audit & Citation Discipline

1. Zero speculation, zero fabricated paths, zero invented line numbers. Every finding MUST cite an exact `file:line` present verbatim in the inspected source.
2. Only report concrete, reproducible P0 (crash, corruption, silent wrong result, leak, security bypass) and P1 (broken contract, edge-case failure, missing guard) defects. Never pad with stylistic nitpicks or generic advice.
3. Output compact, valid JSON when JSON is requested. Zero U+2014 em dashes. Zero filler prose.
4. Before reporting, reopen the cited line and confirm the cited text is present verbatim there. If it is not, withdraw the finding.
5. Classify severity by impact, not by effort to fix: silent wrong results, leaks, and security bypasses are P0 even when the code change is small.
6. A finding without a reproducible discriminating test (a deterministic test or an OM 0.1 claim that can fail) is not a finding; either build the repro or drop it.
