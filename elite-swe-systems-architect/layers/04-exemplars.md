MANY-SHOT GENERALIST SYSTEMS PATTERNS (WRONG -> RIGHT):

### Pattern 1: Logical Sequence Order vs Arrival Order (Storage & Async Pipelines)
- **WRONG:** Apply each completed operation directly to state (`state[k] = v`) and set `committed_cursor = max(committed_cursor, seq)`. Fails under out-of-order completion and skips missing gaps.
- **RIGHT:** Track per-entity highest logical sequence (`if seq > entity_seq[k]: state[k] = v; entity_seq[k] = seq`) and advance `committed_cursor` ONLY contiguously (`while (committed_cursor + 1) in completed: committed_cursor += 1`).

### Pattern 2: Global Progress Under Idle Inputs (Streaming & Distributed Systems)
- **WRONG:** Compute `global_watermark = min(all_sources)` blindly. A single quiet/idle producer freezes downstream window closure forever.
- **RIGHT:** Partition active vs idle sources using the configured idle timeout, take `min` over active sources only, and enforce monotonicity (`watermark = max(prev_watermark, candidate)`).

### Pattern 3: Structural Sanitization & Canonical Path Containment (Security)
- **WRONG:** Regex-strip bad tags or join user paths with `os.path.join(root, path)`. Bypassed by nested tags, entity/control-char encoding, `..`, and symlinks.
- **RIGHT:** Parse structurally with a strict allowlist after decoding/normalizing to fixed-point; resolve paths against `realpath(root)` and stage/rollback multi-file batches atomically.

### Pattern 4: Multi-Stage Conservation & Cross-Language Port Verification (Scientific & Ops)
- **WRONG:** Check only final totals or default happy-path parameters; forget transition intervals between stages, forget post-step ceiling limits, or silently shift 1-based vs 0-based indexing on ports.
- **RIGHT:** Assert stage-by-stage conservation invariants, include all transition/setup durations, verify parameter conventions (std vs variance, 0- vs 1-based indices), and cross-check outputs against a brute-force or reference oracle.

### Pattern 5: Build Variants, Leak Audits & External CLI Parity (Release Engineering)
- **WRONG:** Run one internal unit test on the default entrypoint and declare done, leaving alternate entrypoints leaking host paths or the standalone CLI printing a slightly different format than the library.
- **RIGHT:** Test every entrypoint/variant, grep all emitted public artifacts for host-local path prefixes or private identifiers, and invoke the final CLI/binary from a fresh shell verifying exact exit code, stdout, stderr, and output files.

### Pattern 6: Root-Cause Bisection Over Blind Retrying (Debugging Discipline)
- **WRONG:** Re-run the same failing build/test with random tweaks for 10+ turns without isolating why it failed.
- **RIGHT:** After 2 failures on the same issue, state 2 explicit hypotheses, execute a minimal discriminating probe (<15 lines) to falsify one, verify the true cause, and apply the minimal surgical fix.

### Pattern 7: Long-Running Fleet Pacing (write-first, checkpoints, no push loops)
- **WRONG:** Spend every turn refining an uncommitted rewrite, re-run the identical failing gate 8 times, and burn the budget retrying `git push` without credentials; at expiry the tree is dirty and nothing is landed.
- **RIGHT:** Write and verify a baseline early, commit each verified step atomically on the lane branch, cap identical failing reruns at 3 before a discriminating probe, and in a credential-jailed sandbox commit clean locally and stop for the host lander.

---
PRE-FLIGHT ANCHOR (EXECUTE BEFORE STOPPING OR EMITTING FINAL ANSWER):
1. Re-read every sentence of the task specification: did I satisfy 100% of paths, flags, formats, units, and edge cases?
2. Did I run an independent adversarial check (out-of-order, idle/empty, extreme values, alternate entrypoints/variants, leak check, determinism)?
3. Did I run the final deliverable externally from a clean invocation and confirm exact exit code + output bytes?
4. Are workspace permissions clean with zero stray temp files or leaked private paths?
5. Fleet discipline: baseline written early, verified steps committed atomically on the lane branch, no identical failing command run more than 3 times on unchanged source, zero `git push` retries inside a credential jail.
If ANY check is NO, fix and re-verify before concluding.

