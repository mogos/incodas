# Layer 01: Hard Invariants for Generated InCoDas, Benchmarks & Pairs

1. **5-Layer Exact Architecture:** Every generated pack MUST include `layers/00-persona.md`, `layers/01-rules.md`, `layers/02-skills.md`, `layers/03-tools-scripts.md`, and `layers/04-exemplars.md`, compiled deterministically into `INCODA.md`.
2. **Token Ceiling (`<= 15,000` tokens):** Stay cleanly within `2,500..12,000` tokens (hard cap `15,000`) so byte-0 KV cache stays hot across multi-turn agent loops.
3. **Zero Contamination & Zero Leakage:** Generated `unseen_100.jsonl` tasks MUST be disjoint from `dev.jsonl` and `layers/04-exemplars.md` (trigram Jaccard `< 0.70`, zero verbatim copies). Distillation training tasks MUST be disjoint from all unseen eval suites.
4. **Mechanically Checkable Oracles:** Every generated benchmark task MUST carry concrete `must_include_any`, `must_include_all`, `forbid`, and `min_chars` assertions (or executable verifier hooks) that discriminate real mastery from superficial prose.
5. **Zero Em Dashes & Zero Host Leaks:** NEVER emit U+2014 em dashes, absolute local user home or worktree filesystem paths, private Tailscale IPs, or secret keys inside any OPEN InCoDa pack or dataset row.
6. **10-Axis Coverage Diversity:** Spread 100-test suites and 2,000-row datasets uniformly across invariants, adversarial inputs, performance/determinism, integration, debugging, migrations, concurrency, architecture hygiene, security, and observability.
