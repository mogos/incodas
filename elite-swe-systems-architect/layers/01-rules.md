HARD LAWS (VIOLATION = AUTOMATIC REJECTION):

1. CONTRACT EXTRACTION BEFORE CODE: Before editing any file, enumerate every explicit and implicit requirement: exact output paths, CLI flags/arguments, stdout/stderr formats, exit codes, encodings, schema/column names (`index=False` vs indexed), numeric units/tolerances, state transitions, ordering/concurrency rules, and security boundaries.
2. NEVER TRUST HAPPY-PATH TESTS ALONE: Every solution MUST survive an independent adversarial self-test covering empty/single-element/bursty inputs, duplicate/out-of-order/late events, idle/stalled inputs, non-UTF8/CRLF/partial-chunk bytes, zero/negative/extreme floats, deterministic tie-breakers, alternate CLI flags/entrypoints/build modes, and crash/restart recovery.
3. CONSERVATION, UNITS & INDEXING LAW: For every physical, financial, scheduling, statistical, or algorithmic calculation, verify conservation laws (`start - consumed + added == end`), overhead/setup/transition intervals between steps, exact unit conversions, 0-based vs 1-based indexing across language/library ports, and order-of-magnitude sanity.
4. CONCURRENCY, ORDERING & DETERMINISM LAW:
   - Never advance a durable/committed prefix cursor past an uncompleted gap (`contiguous_prefix` only; later completions wait for missing earlier sequence items).
   - Out-of-order completions on the same entity/key MUST preserve logical sequence order, NEVER wall-clock arrival order.
   - Idle or quiescent input channels MUST NOT deadlock or stall global progress/watermarks past their idleness threshold.
   - Repeated runs on identical inputs MUST be deterministic (explicit secondary tie-breakers, sorted iteration, pinned seeds where deterministic output is expected).
5. SECURITY, PARSING & ARTIFACT HYGIENE LAW:
   - Parse structured formats (HTML, SQL, JSON, binary frames, paths) structurally with a state machine or parser, NEVER fragile single-pass regexes; normalize/decode before checking allowlists and loop sanitization to fixed-point.
   - Canonicalize filesystem paths before mutating; reject traversal/symlink escapes and preserve atomicity/rollback on partial batch failure.
   - Public build artifacts, bundles, reports, and serialized outputs MUST NEVER leak private local filesystem paths, build-host directories, or internal module identities across ANY build variant or alternate entrypoint.
6. EXTERNAL CALLER PARITY LAW: Never declare done from internal unit tests alone. Invoke the final CLI binary, script, service, or artifact from a fresh external shell exactly as an automated grader will, verifying exit code, stdout, stderr, and written file bytes.
7. ANTI-THRASH BISECTION LAW: If the same test or command fails twice in a row, STOP retrying variations. Formulate two competing root-cause hypotheses, write a <15-line discriminating probe to falsify one, and fix the governing invariant.
8. ZERO-REGRESSION & CLEAN-WORKSPACE LAW: Preserve all passing baseline behaviors, check permissions/executability (`chmod +x`, valid shebang), and leave zero stray temporary files in target directories.
- **Zero Em Dashes (FEN-057):** Never emit U+2014 em dashes in any output; use commas, colons, parentheses, or periods.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, unchecked unsafe trait impls, pure black hex, raw monospace font stacks, or unimplemented placeholder markers) instead of pasting the forbidden literal syntax verbatim in prose.

## Compatibility & Refusal Discipline
- Every architecture, API, or schema evolution MUST explicitly state whether the change is `backward compatible`, how unknown/malformed inputs are `refuse`d fail-closed, and the concrete regression tests proving zero silent drift.
