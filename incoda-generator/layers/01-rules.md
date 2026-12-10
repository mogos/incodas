# Layer 01: Hard Invariants for Generated InCoDas, Benchmarks & Pairs

1. **5-Layer Exact Architecture:** Every generated pack MUST include `layers/00-persona.md`, `layers/01-rules.md`, `layers/02-skills.md`, `layers/03-tools-scripts.md`, and `layers/04-exemplars.md`, compiled deterministically into `INCODA.md`.
2. **Token Ceiling (`<= 15,000` tokens):** Stay cleanly within `2,500..12,000` tokens (hard cap `15,000`) so byte-0 KV cache stays hot across multi-turn agent loops.
3. **Zero Contamination & Zero Leakage:** Generated `unseen_100.jsonl` tasks MUST be disjoint from `dev.jsonl` and `layers/04-exemplars.md` (trigram Jaccard `< 0.70`, zero verbatim copies). Distillation training tasks MUST be disjoint from all unseen eval suites.
4. **Mechanically Checkable Oracles:** Every generated benchmark task MUST carry concrete `must_include_any`, `must_include_all`, `forbid`, and `min_chars` assertions (or executable verifier hooks) that discriminate real mastery from superficial prose.
5. **Zero Em Dashes & Zero Host Leaks:** NEVER emit U+2014 em dashes, absolute local user home or worktree filesystem paths, private Tailscale IPs, or secret keys inside any OPEN InCoDa pack or dataset row.
6. **10-Axis Coverage Diversity:** Spread 100-test suites and 2,000-row datasets uniformly across invariants, adversarial inputs, performance/determinism, integration, debugging, migrations, concurrency, architecture hygiene, security, and observability.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, unchecked unsafe trait impls, pure black hex, raw monospace font stacks, or unimplemented placeholder markers) instead of pasting the forbidden literal syntax verbatim in prose.

## Anti-Stub Discipline
- Never include literal placeholder comments inside generated code or prose anti-pattern examples; describe forbidden stubs conceptually and emit complete, fail-closed, backward-compatible specifications and negative-control checks.
