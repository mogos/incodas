# Carbon High Independent Audit of MOGOS InCoDas (2026-12-09)

Audited by: Carbon High (`claude -p --effort high`, read-only audit on `/data/.worktrees/incodas-main @ 3604a77`, blocked from direct writes by expired host `FEN-280` waiver; every finding below was then implemented and mechanically verified in `mogos.incoda/2.1`).

## Findings Fixed in `mogos.incoda/2.1`

1. **`validate` default `--root`:** defaulted to `00-CORE/incodas` (missing inside `mogos/incodas`); fixed to default to repo root (`Path(__file__).resolve().parent.parent`).
2. **Exact stdout matching + multi-input vectors:** `unic_parity` matched stdout by substring (`"3"` matched `"13"`). Fixed to exact equality plus multi-input `inputs: [{input_json, expected_stdout}]` support.
3. **`unic_parity` profile consistency:** removed redundant conflicting `unic run` invocation when `unic test` output already prints exact target stdout or runs under the exact same target profile.
4. **Gateway outages vs model failures:** network/HTTP errors previously counted as `0%` model failures (creating fake lift). Fixed to mark `infra_error=true` and abort scoring cleanly (exit 3) so infra failures never corrupt receipts.
5. **`repo_tree_hygiene` path normalization:** replaced `lstrip("./")` (which mangled `.github/`) with `removeprefix("./")`, added input-file survival check (`preserve_basenames`), and made `forbid_root_paths` match root-level paths cleanly without false-failing `docs/ONBOARDING.md`.
6. **Dual-split promotion & ceiling-task detection:** `cmd_eval` previously promoted to `verified` from a single split or `100%` baseline (`lift=0`). Fixed to require BOTH `dev` AND `unseen`, flag `ceiling_non_discriminating=true` whenever `baseline >= 100.0%`, and enforce SPEC Law 7 (`unseen_adapted >= 93.0%` OR `unseen_lift >= +5.0pp` with `baseline_unseen < 100%`).
7. **Separate per-split receipts:** replaced overwriting single `EVAL-RECEIPT.json` with `EVAL-RECEIPT-dev.json` and `EVAL-RECEIPT-unseen.json`, plus separate `dev_lift_pp` and `unseen_lift_pp` in `manifest.json`.
8. **Eval provenance in receipts:** every receipt now records `reasoning_effort`, `max_tokens: null`, `timeout_s: null`, `prefix_sha256`, `infra_errors`, and `ceiling_non_discriminating` (enforcing `R-06` and `R-07`).
9. **Multi-sample (`--k`) support & Wilson CI:** added `--k` trials per task with 95% Wilson confidence intervals in receipts.
10. **Stronger discriminative graders:** `grader_discriminative` supports hidden `oracle_spec` reference/mutants in addition to self-contained generation, and checks `len(buggy)` + AST diff distance so trivial `raise Exception` mutants fail.
11. **`json_schema` value & invariant checks:** extended with `forbid_substrings`, `require_substrings`, and optional `python_validator` snippet.
12. **`climb` aligned to `mogos.incoda/2.1`:** fixed stale `<= 2,400` prompt cap -> tier budget up to `15,000`, refuse U+2014 em dashes instead of silently rewriting, keep `unseen` sealed until final best-candidate check, and warn if `layers/` exists so edits stay synchronized.
13. **Strict `validate` & `gate.sh` checks:** added byte-level prefix checks (UTF-8, LF-only, no BOM, NFC, single trailing `\n`), 5-layer recompile parity check when `layers/` exists (`INCODA.md` must match exact recompile), `layers_sha256` check, full em-dash scan across `layers/` + `manifest.json` + `bench/`, extended cache-busting regex (hostnames, ISO dates, `/home/`), supported `oracle_kind` validation, unseen-prompt leakage scan, and `CATALOG.json` drift check.
14. **Upgraded `SPEC.md` (`mogos.incoda/2.1`) & `README.md`:** documented byte-level prefix rules, `byte0_sha256` + `layers_sha256`, ceiling rule, R-06/R-07 receipt schema, and aligned `93%` promotion bar.
15. **Hygiene note (Finding #20):** kept `<slug>/` directories at repo root for live backward compatibility with running `00-CORE/incodas/<slug>/INCODA.md` daemons; documented optional future migration to `packs/<slug>/`.
