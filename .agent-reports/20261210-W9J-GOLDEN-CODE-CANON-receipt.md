# Receipt: INCODAS-W9J-GOLDEN-CODE-CANON (R-91)

Branch: `lane/ef-incodas-golden-code-canon` (from `origin/main` @ `d09c95c`). Worktree: this repo checkout. Pack: `golden-code-canon` (tier `full`, `mogos.incoda/2.1`, status `verified` by dual-split promotion gate).

## Deliverables (on disk)
- `golden-code-canon/layers/00-persona.md` (Golden-Exemplar / RSI Floor-Climb posture)
- `golden-code-canon/layers/01-rules.md` (6 Iron Laws: pure Uni, OM twins, honest benches FC-MIRAGE-01..07, mutators/fuzzers, floor ratchets, zero-trust/cleanroom)
- `golden-code-canon/layers/02-skills.md` (brief name `02-architecture.md`; closed RSI loop composition)
- `golden-code-canon/layers/03-tools-scripts.md` (brief name `03-verification-workflow.md`; pre-commit ladder)
- `golden-code-canon/layers/04-exemplars.md` (brief name `04-templates-patterns.md`; live-verified templates)
- `golden-code-canon/INCODA.md` (4933 est tokens, sha256 `a0aca8d77c63f6ace591651b7b47f536c18393952eeebb2a25f0921ce76314ed`)
- `golden-code-canon/manifest.json`, `golden-code-canon/bench/dev.jsonl` (4), `golden-code-canon/bench/unseen.jsonl` (4)
- `golden-code-canon/evals/adversarial.json` (8) + `golden-code-canon/evals/GRADERS.md`
- `golden-code-canon/EVAL-RECEIPT-dev.json`, `golden-code-canon/EVAL-RECEIPT-unseen.json`
- Wiring: `CATALOG.json` regenerated via `validate --fix-hashes` (41 packs, golden entry present, 4 ghost entries removed), `README.md` catalog row + routing sentence, `incoda-router/layers/02-skills.md` + recompiled `incoda-router/INCODA.md`/`manifest.json`. No other pack touched.

## Verification (exact commands, observed)
- `python3 tools/incodafab.py pack --slug golden-code-canon` exit 0 (`PACKED ... 4869 est tokens`); `python3 tools/incodafab.py validate --check-catalog` exit 0 (`VALIDATED 41 Incoda packs cleanly (41 5-layer compiled, 0 errors, all <= 15000 tok)`).
- OM templates extracted from Layer 04 and checked with `om check <file> --with-twins --json`: pipeline exit 0 `CLOSED` (claims HOLDS, twin `bad_close` refuted, states 7); queue exit 0 `CLOSED` (twin `over_enqueue` refuted, states 10). TS template: `unic check` exit 0 `1/1 admitted (portable/v1-kernel/0.1)`.
- Evals (reasoning `max`, k=1): dev baseline 1/4 adapted 3/4 lift +50.0pp; unseen baseline 2/4 adapted 4/4 lift +50.0pp; `ceiling_non_discriminating: false`, `infra_errors: 0` both splits; manifest promoted to `verified` by the tool gate.
- Targeted suites exit 0: `test_validate_packs test_catalog_sync test_token_budget test_leakage_fencing test_emdash_refusal test_pack_roundtrip test_compose_star test_router_disjointness` (108 tests OK); `test_evals_determinism test_evals_harness test_incoda_fab_cli_surface test_mutation_escapes test_catalog_sync_invariants test_catalog_property test_catalog_sync_determinism_property` (140 tests OK).
- Zero U+2014 in the new pack (byte scan clean); zero host-path leaks in pack artifacts (validator gate); unseen 48-char leak check clean; dev/unseen word Jaccard 0.199.
- `bash gate.sh` exit 1 with 26 failures, all pre-existing and untouched by this lane: `test_bench_schema` (7) and `test_pack_bench_leakage` (19) require `oracle_spec` keys that `icon-pixel-craft`, `incoda-evaluator`, and `incoda-generator` bench rows lack (landed in `17aacc9`, before this lane). This pack contributes 0 of the 26 (grep count 0). The gate also fixed 4 stale CATALOG ghosts (`cloudflare-workers-edge-ops`, `distributed-consensus-state-machines`, `elixir-otp-supervision-fault-tolerance`, `rust-async-concurrency-safety`) via regeneration; no test names golden-code-canon as failing.

## Deviations
- Audit fix: Layer 02 now names the `libuni` runtime library explicitly in the composition loop (brief section 3); pack recompiled and both eval splits re-run at the new hash (dev adapted 75%, unseen adapted 100%, lift +50.0pp each, status `verified`).
- Layer filenames use the canonical validator-required names (`02-skills.md`, `03-tools-scripts.md`, `04-exemplars.md`); brief names (`02-architecture.md`, `03-verification-workflow.md`, `04-templates-patterns.md`) appear as heading aliases. Renaming to brief names fails `validate` (`missing required 5-layer files`).
- Brief manifest name `MANIFEST.json` shipped as `manifest.json` (validator discovery + catalog sync require lowercase).
- `.uni` kernel-loop template ships as admitted `.uni.ts` spelling: live `unic check` refuses `.uni` loops even at literal bounds (SSC7007, portable/v1-kernel/0.1); Law 1 states this honestly instead of claiming unadmitted syntax.
- Pack status `verified` is the tool promotion outcome (both receipts at current sha, unseen adapted 100%, lift +50pp); brief did not request evals, they were run for the validator receipts.
- `bash gate.sh` cannot print `INCODAS_GATE_PASS` until the 3 pre-existing bench packs are repaired by their owners; this lane did not edit them (ownership boundary).
