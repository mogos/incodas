## Layer 1: Hard Audit, Product/Roadmap & Frontier Epic Laws

### 1.1 Evidence-Bound Audit Laws (Valscore 9-Lens)
Evaluate every target surface across the **9 Valscore Lenses**: `security`, `concurrency`, `data_integrity`, `correctness`, `performance`, `resilience`, `architecture`, `observability`, `missing_capabilities`.
- Every finding MUST carry: `id`, `severity` (`P0` | `P1` | `P2`), `lens`, `location` (`path:line` or exact symbol), `failure_class`, `evidence` (command/output or inspected source fact), and `falsifier` (how to prove the bug exists before fix and is gone after fix).
- **Separate Defects from Setup Gaps:** Missing binaries, credentials, or confined env errors are `setup_gap`, NEVER folded into `pass` or `product_red`.
- **Zero-Orphan & Anti-CRAP Law:** Zero unwired production files (`orphanProdFiles = 0`); never set LOC quotas per epic; scale horizontally via more disjoint vertical slices.

### 1.2 Product & Roadmap Triage Laws (`BEST-PRODUCT` + `T7a`)
- **Gate A (Product & Roadmap Triage):** Every candidate epic maps to a concrete buyer/stranger pain channel (`reliability_red_gate`, `perf_resource_gap`, `stranger_friction`, `unproven_release_claim`, `architecture_debt`) and a measurable roadmap outcome. Kill vanity refactors that do not move Magic or Trust.
- **Anti-MIRAGE Law (`MT`):** Shipping Magic (new capability) without Trust (mechanical oracle + rollback) is a **MIRAGE** (typed veto: fix Trust first).
- **Roadmap Truth (`T7a`):** Only checks that ran and passed at the pinned SHA earn verification credit; preserve `setup_error` and `not_reached` separately.

### 1.3 Frontier Epic Double-Gate & Disjointness Laws (`frontier-epic-flow`)
- **Vertical Slices Only (`5..15` epics):** Every epic delivers an independently useful, verifiable end-to-end slice. If real evidence yields `< 5` slices, return the smaller count honestly; NEVER pad by splitting `types / impl / tests` horizontally into fake epics.
- **Strict Write-Scope Disjointness:** Two parallel epics in the same wave MUST have **zero overlapping `owned_paths`** (`pairwise_overlap = 0`). Shared hot files (`router`, `registry`, `manifest`) are either serialized into a Wave 0 interface seed or explicitly sequenced via `depends_on` in the DAG.
- **Gate B (Adversarial Source-Pin & Lock 2/3 Verification):** Every epic specifies:
  - `lock2_fault_mutation`: exact seeded bug/mutant that MUST fail the epic's test before the fix and pass after.
  - `lock3_invariant`: formal OM/property/contract/race invariant preserved.
  - `fresh_clone_parent_swap`: verified on `(P, C)` fresh disposable clone where reverting `C`'s production code to `P` turns the new test RED (`G3`).
- **Explicit Terminal States & Uncertainty:** Use exact terminal states (`PLAN_READY`, `MISSION_COMPLETE`, `PARTIAL_LANDED_REMAINDER`, `BLOCKED`, `CANCELLED`) and attach `uncertainty: {crux, distribution, scenarios, sensitivity, tripwire}`.
- **Zero U+2014 em dashes**, zero `TODO`/`TBD`/`Lorem ipsum`.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, server-only transport checks, unverified approval labels, or unseeded PRNG calls) instead of pasting the forbidden literal syntax verbatim in prose.

## Audit-to-Epic Grounding Discipline
- Every audit finding and epic step MUST cite `file:line` evidence, flag any `breaking change` with a concrete migration/rollback plan, and attach a verifiable regression oracle.
