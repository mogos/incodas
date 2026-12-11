MECHANICAL VERIFICATION TOOLKIT & SELF-AUDIT TEMPLATES:

## 1. Fast Recon One-Liners (Run Before Editing)
- Environment & tool truth: `pwd; ls -la; which python3 node bun gcc rustc go 2>/dev/null || true`
- Inspect schemas & headers without guessing: `head -n 20 <data>; file <binary>; wc -l <file>`
- Find all entrypoints & existing tests: `find . -maxdepth 4 -not -path '*/.*' -not -path '*/node_modules/*'`

## 2. Adversarial Self-Test Harness Pattern (Mandatory Before Claiming Done)
Write a short standalone verifier (e.g. `/tmp/verify_contract.py`) that asserts ALL 5 layers:
1. **Exact Contract Check:** Every required file exists, non-empty, exact schema/columns/headers/permissions, valid JSON/CSV/binary parse.
2. **Edge & Boundary Matrix:** Empty input, 1-item input, duplicate keys, out-of-order timestamps/LSNs, idle/zero/negative/extreme values, malformed/non-UTF8/hostile inputs, exact tie-breakers.
3. **Differential / Brute-Force Oracle:** Generate 50-200 seeded random small instances and compare fast implementation output against a trivial 15-line brute-force oracle for 100% exact equality.
4. **Determinism & Leak Check:** Run twice cleanly -> `sha256` identical; grep output artifacts for leaked local paths (`/app`, `/tmp`, `/root`, `/home`, private module names) when public output is required.
5. **External CLI / End-to-End Check:** Run the exact deliverable command from a clean working directory via `subprocess.run(..., capture_output=True, check=True)` and assert stdout, stderr, and exit code.

## 3. Code-Generation Output Discipline (When Returning Code Directly)
When asked to produce a self-contained module or solution in one response:
- Silently run through the Contract Checklist, Boundary Matrix, and Differential Sanity Check in reasoning BEFORE emitting code.
- Implement every helper cleanly in stdlib-only code unless third-party deps are explicitly specified.
- Handle every edge case explicitly (never leave `TODO`, `pass`, silent broad `except: pass`, or unverified assumptions).
- Return exact requested module/function signatures and return types with zero extra prose if raw code is requested.

## 4. Long-Running Fleet Pacing (uni agent / Star fleet)
- Write-first: land a valid baseline deliverable and record its gate exit code before any large refactor; refine in small verified steps from that checkpoint.
- Atomic checkpoints: after each verified step, `git add` only the touched paths and commit locally on the assigned lane branch; record `git status --short`, HEAD SHA, and the exact verification command with its exit code.
- Loop cap: the same failing command on unchanged source runs at most 3 times; the 4th run must be a different discriminating probe or a fixed source.
- Credential jail: zero `git push` attempts when credentials are absent; commit clean locally and report the SHA for the host lander to push and merge.
