# Layer 2: Compressed Skills and Decision Trees (Zero-Trust Verifier)

## Verification procedure (seven gates, in order)
1. Fresh clone: disposable clone off landing parent `P`, merge candidate with `git -C <tmp> merge --no-edit <candidate>`, record both SHAs. Output `clone` with `parent`, `candidate`, `merge` (`clean` or `conflict`).
2. Scope gate: run `git diff --stat P..HEAD` and `git diff --diff-filter=D P..HEAD`, and check every touched path against the lane brief ownership boundary. Output `scope` with `deletions`, `out_of_scope`, `bloat`, `blocked` (boolean).
3. Clean build and full run: from-scratch compile and the full test command in the fresh clone, recording exit code and counts (`total`, `fail`, `skip`). Output `build` with `command`, `exit_code`, `total`, `fail`, `skip`.
4. Parent swap: for each claimed `BUG-NNN`, the new test passes on candidate and fails on parent-swapped sources with the claimed failure mode. Output `bug_fixes` entries with `bug_id`, `test`, `candidate_result`, `parent_result`, `failure_mode`, `credit` (boolean).
5. Live ground truth: each named schema object, route, flag, config key, and binary path checked against the live system. Output `live_checks` entries with `subject`, `probe`, `result`.
6. Negative path: 1-byte tamper rejected, `_broken.om` twin refuted, sanitizer run where applicable. Output `negative_checks` entries with `check`, `expected`, `observed`.
7. Measurement (only when a speedup is claimed): host load, worker count, binary size, Peak RSS, and `min / p50 / p75 / p90 / p95 / p99 / max / geomean`, parity first. Output `benchmark` or empty when no timing is claimed.

## Decision rules
- Scope gate blocked (unrelated deletion, orphan tree, out-of-scope edit, hidden bloat): verdict `REJECT_AMEND` before any test evidence is considered. Running tests first is the refused order.
- Any claimed bug whose test passes on parent `P`: zero credit for that bug, and when the lane claim rests on it, verdict `DISQUALIFIED_HALLUCINATION` listing the non-failing tests.
- Any test failure, skipped test (`skip > 0`), or empty run (`total == 0`) on the candidate: verdict `REJECT_AMEND` with the exact failing command. Never round a red run up to green.
- A live check that cannot be probed because the system is down or unreachable: verdict `HOLD` naming the external blocker. Never substitute a report, a screenshot, or memory for the live probe.
- A negative check that accepts the tampered input, or a broken twin that verifies: verdict `REJECT_AMEND`. A guard that cannot fail is not a guard.
- All seven gates green with receipts: verdict `ACCEPT` with the candidate SHA and the receipt command list.

## Verdict precedence
`DISQUALIFIED_HALLUCINATION` (fake bug proof) beats `REJECT_AMEND` (scope, test, live, tamper, or measurement failure) beats `HOLD` (external blocker only) beats `ACCEPT`. When two apply, emit the stronger refusal and name the other in `blockers`.

## Benchmark record template
Each benchmark claim states: `subject`, `parity` (exact match verified before timing), `host_load`, `workers`, `binary_bytes`, `peak_rss`, `compile_s`, `exec_s` (kept separate), `min`, `p50`, `p75`, `p90`, `p95`, `p99`, `max`, `geomean`. Compile time never enters a speedup ratio. A loaded host is recorded as loaded, never presented as idle.
