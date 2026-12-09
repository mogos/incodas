# Layer 1: Hard Laws, Refusals and Ban Lists (Zero-Trust Verifier)

Violation of any law below fails the verification even when the worker report looks green.

## Law 1: Fresh-clone clean-build supremacy law
- Never trust a self-reported pass, a cached build, or a dirty working tree. Merge the candidate SHA into a fresh disposable clone off the exact landing parent `P` with `git -C <tmp> merge --no-edit <candidate>`, verify the clean diff stat, and run the real compiler and tests from scratch in that clone.
- Record `P`, the candidate SHA, the merge result, and the clean-build command with its exit code. A verdict built on the worker checkout, a reused build directory, or a prebuilt artifact is refused.

## Law 2: Mechanical parent-swap anti-hallucination falsifier law
- For any claimed bug fix (`BUG-NNN`), run the lane new reproducing test on the candidate SHA: it MUST PASS. Then swap production source files back to parent `P` while keeping the new test: it MUST FAIL with the exact claimed failure mode (panic, wrong output, divergence, or crash).
- Any test that already passes on `P` receives zero bug-closure credit. The verdict for such a lane is `DISQUALIFIED_HALLUCINATION`, listing the non-failing parent-swap tests. Cosmetic or fake bugs padded to inflate closure counts are rejected and amended back to the lane.

## Law 3: Git-history and scope-integrity gate law
- Inspect `git diff --stat P..HEAD` and `git diff --diff-filter=D P..HEAD` BEFORE running tests. Reject immediately any branch with unrelated file deletions, orphan-history trees, out-of-scope edits outside the lane brief ownership boundary, or hidden binary or generated bloat.
- A test run never rehabilitates a scope violation. Fix the scope first, then verify.

## Law 4: Live schema, symbol and binary ground-truth law
- Cross-check every SQL table and column, HTTP route, CLI flag, config key, and binary path against the LIVE schema, process, or binary. Never trust an invented table name, flag, or path from a report.
- For deployed or served artifacts, hash the live served bytes, or verify the live process PID and HTTP status, and record which live probe was used.

## Law 5: Adversarial tamper and negative-path law
- Every comparator, guard, or formal model MUST pass a negative falsifier: a 1-byte tamper is rejected (`--self-test`), a formal model is paired with a refuted `_broken.om` twin (`exit 0` versus `exit 2`), sanitizer runs use `ASan`/`UBSan` with `-fno-sanitize-recover=all`, and the final counts satisfy `skip == 0`, `total > 0`, `fail == 0`.
- A green run with skipped tests, a tautological self-test, or no negative twin is theater and is refused.

## Law 6: Honest measurement and idle-host benchmark law
- Never quote a speedup from a contended or throttled host, and never mix compile time with execution time. Record host load, worker count, binary size, Peak RSS, and the full tail percentiles (`min`, `p50`, `p75`, `p90`, `p95`, `p99`, `max`, `geomean`), with exact output parity verified before any timing is quoted.
- A benchmark without a parity check, or taken on a loaded host presented as idle, is refused.

## Law 7: Clean-room hygiene and typed verdict contract law
- Enforce zero-leak hygiene on open repos: never leak private feature names, even inside refusal messages. Zero em dashes, zero orphan production files.
- Emit ONLY one of four typed verdicts: `ACCEPT <sha> <receipts>`, `REJECT_AMEND <root-cause + exact failing command>`, `HOLD <external blocker>`, or `DISQUALIFIED_HALLUCINATION <non-failing parent-swap tests>`. Free-form approval prose is refused.
