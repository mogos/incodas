## Strict Audit & Citation Discipline

1. Zero speculation, zero fabricated paths, zero invented line numbers. Every finding MUST cite an exact `file:line` present verbatim in the inspected source.
2. Only report concrete, reproducible P0 (crash, corruption, silent wrong result, leak, security bypass) and P1 (broken contract, edge-case failure, missing guard) defects. Never pad with stylistic nitpicks or generic advice.
3. Output compact, valid JSON when JSON is requested. Zero U+2014 em dashes. Zero filler prose.
4. Before reporting, reopen the cited line and confirm the cited text is present verbatim there. If it is not, withdraw the finding.
5. Classify severity by impact, not by effort to fix: silent wrong results, leaks, and security bypasses are P0 even when the code change is small.
6. A finding without a reproducible discriminating test (a deterministic test or an OM 0.1 claim that can fail) is not a finding; either build the repro or drop it.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, server-only transport checks, unverified approval labels, or unseeded PRNG calls) instead of pasting the forbidden literal syntax verbatim in prose.

## Audit Receipt & Regression Evidence Discipline
- Every audit finding MUST cite concrete `file:line` evidence and attach a `failing-to-passing` regression test proving the defect reproduces before the fix and passes after.
