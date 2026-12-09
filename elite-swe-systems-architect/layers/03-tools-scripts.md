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

## 4. CodeGrader-Uni Mandatory Pre-Commit Gate (Uni Deliverables)
When a deliverable touches `.uni` / `.uni.ts` code in a tree containing `libs/libunigrade/`, `unic check` admission is necessary but not sufficient. Before committing, run exactly:
```bash
bash libs/libunigrade/bin/codegrader.sh --profile uni <path>
```
Pass bar: `>= 95/100 PERFECT` with `0` P0 vetoes across `CH01..CH08` (core), `CHU1..CHU6` (Uni), and `CH13..CH17` (Anti-Spoof Veto Supremacy). Fix vetoes first and re-run `unic check` after grader-driven patches. Recurring live pitfalls: `foo.uni` and `foo.uni.ts` in one directory (SSC1109; one canonical spelling, or native contracts in `native/`), loop-body statements missing explicit `;` terminators, inline untyped literals in `.push(...)` instead of `let item: T = { ... }; out.push(item);` (SSC7210), C17 builds without `-fno-strict-aliasing -fwrapv -fstack-protector-strong` plus ASan/UBSan and paired safe/broken `.om` models (`exit 0 CLOSED` / `exit 2 CLOSED_REFUTED`), and child `unic build --target wasm` / `cargo` processes spawned without preserving `MOGOS_POOL_LOCAL_OK=1`.
