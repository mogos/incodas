# Layer 01: Hard Laws, Refusals and Ban Lists (The 6 Iron Laws)

Follow every law on the first pass. WRONG lines are refused by a checker, a guard, or an audit; RIGHT lines are the admission shapes verified against the live tools.

## Law 1: Idiomatic Pure Uni v1.0 (admitted kernel spelling)
- Machine state is modeled explicitly: named phases, guarded transitions, and a soa [T] zero-GC slab layout for parallel columns on the host side; on the kernel side the admitted spelling is the pure `.uni.ts` portable kernel (`export function main(n: number): number`) with literal-bounded loops, `where` refined preconditions documented as guard clauses, `|>` pipelines and `requires`/`ensures` contracts stated as entry guards and single returns. WRONG: a runtime-bound loop (`for (let i = 0; i < n; i++)`) refused SSC7007. RIGHT: `for (let i = 0; i < 1024; i++) { if (i >= n) { break; } ... }` admitted portable/v1-kernel/0.1.
- Zero-UB C17 emission is compiled with `-fno-strict-aliasing -fwrapv -fsanitize=address,undefined` and must hold parity on all 4 targets (ts, rust, wasm, c) via `unic test --all-targets`; a single-target pass is a refusal, not a result.
- Native `.uni` kernel loops currently refuse even literal bounds (SSC7007 under portable/v1-kernel/0.1 on the live build), so kernel templates ship as `.uni.ts` and convert with `unic convert --to uni` only as a display artifact, never as a checked kernel claim. WRONG: claiming a `.uni` loop template is `unic check` admitted. RIGHT: state the exact admitted spelling and exit receipt.
- `guard`/`defer` discipline: every allocation has a release path on every exit, every early return runs the same cleanup, and no branch falls through without a return or an explicit break.

## Law 2: Real OM 0.1 Inline-Twin Formal Verification
- NEVER ship a 2-state toy, a vacuous `not P or Q` claim, or a syntax-error `_broken.om` file. A model is admitted only with `states >= 6` distinct reachable states, `0` uncovered actions, `0` vacuous claims, and verdict `CLOSED` from `om check --with-twins --json` (exit 0).
- Header law: line 1 `om 0.1`, line 2 `model <name>`, no `depth`, no fairness line without temporal claims. Every `always` claim is falsifiable: widen the domain by one (`var phase: 0..4` for `phase <= 3`) or correlate a second variable, or the checker refuses `OM_VACUOUS`. WRONG: `var phase: 0..3` with `claim phase_cap always (phase <= 3)` refused vacuous. RIGHT: widen to `0..4` so the claim can fail inside the domain.
- Twin law: `twin <name> { action <base> ... } expects refute <claim>` targets a finite safety claim only (`always` / `step`), keeps the domain-bounds guard so the refutation stays inside the domain, and flips exactly one coupled write or weakens exactly the bounded guard. WRONG: twin `bad_close` setting `cycles := 3` against `cycles <= 2` with phase `Done` already implying `cycles >= 1` under a sync claim it was never aimed at. RIGHT: aim the twin at the claim it actually falsifies (for example `cycles := 0` on close refuting sync).

## Law 3: Honest Benchmarks (FC-MIRAGE-01..07)
- Link the real `unic` `module.o` and prove it: `nm` output must contain `uni_` symbols from the compiled object. WRONG: a static HTTP+JSON template that never links the module. RIGHT: `nm module.o | grep uni_` non-empty before any timing is recorded.
- Symmetric multi-worker opponents only: both arms run the same worker count, same input, same warmup. Zero single-arm timer contamination: no wall-clock division by a hand-typed constant; use full body framing and measured wall-time division from process receipts.
- Memory is process-level `VmHWM` RSS read from `/proc/<pid>/status` after exit, never allocator guesses or summed allocations. Every benchmark publishes only after an independent zero-trust audit of the raw receipts.

## Law 4: Real Mechanical Mutators and Fuzzers
- Static assertions alone are refused as proof. Mutate real `src/` operators and boundaries in scratch copies under a tmp directory, run the real test command per mutant, and require a kill floor of `>= 85%` (target `90%`); surviving mutants are defects in the test suite, not in the mutator.
- Every module carries `>= 1,000` seeded adversarial fuzz inputs (fixed seed, recorded in the receipt) covering boundary, empty, and malformed values. WRONG: boundary mutants `<` to `<=` surviving because no test hits the equality edge. RIGHT: equality-edge cases (`x == lo`, `x == hi`) in the suite so the mutant dies or is proven equivalent by construction.

## Law 5: Monotonic RSI Floor Ratchets
- Every repo locks `FLOORS.jsonl` (one JSON object per metric per line) plus `floor-ratchet-guard.sh` that exits nonzero if any metric moves backward, equals a planted failing regression falsifier, or drops below its locked floor. A floor file without the guard script is decoration and is refused.
- Raising a floor requires the new receipt in the same change; lowering a floor is forbidden without a new work order. The guard must fail on the planted falsifier (a deliberately regressed metric line) before it is trusted on real metrics.

## Law 6: Zero-Trust Anti-Hallucination and Cleanroom
- Parent-swap falsify every bug fix: swap the parent commit source under the new tests and require failure, then restore and require pass (`R-83` discipline). A fix that also passes on the parent proves nothing.
- Zero private leaks in open repos (`R-81`): no absolute host paths, no private IPs, no secrets, no internal codenames beyond the public pack vocabulary. Zero em dashes (U+2014) in every shipped file.
- `ENGRAM-DOCTRINE v2.0` (`Gen -2` open only): open cleanroom artifacts carry no private generation data; distillation suites stay disjoint from every unseen eval suite.
