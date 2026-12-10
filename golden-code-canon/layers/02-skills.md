# Layer 02: Skills and Architecture: The Closed RSI Loop (02-architecture)

## Composition map (one loop, six stations)
1. **Author in pure Uni kernel spelling first.** Write the `.uni.ts` portable kernel (literal-bounded loop, `??` read under a `.length` bound, single return) and check it before any host code exists: `unic check <file>.uni.ts` must print `1/1 admitted`. Host-side state machines use the `machine` FSM shape with named phases and `soa [T]` column slabs; the kernel never allocates per-step garbage.
2. **Emit the OM twin from the same transitions.** Each kernel transition becomes an `om 0.1` action with the same guard; each kernel invariant becomes an `always` claim widened by one domain value. Run `om check --with-twins --json`; a twin that does not refute is a missing test, not a passing proof. The `libuni` runtime library carries the shared `unic`/`om` receipts (checker versions, floor lines, benchmark raw files) that stations 3 to 6 grade against, so any tool upgrade lands as one `libuni` version pin every worker and grader reads identically.
3. **Grade with CodeGrader-Uni / CodeGrader-OM.** The Uni grader runs exact-stdout vectors on `ts,c` parity (`all-targets identical 1/1`); the OM grader requires `CLOSED` with twins refuted and `states >= 6`. Both graders are fail-closed: missing binary, missing vector, or ceiling-saturated baseline refuses promotion.
4. **Benchmark honestly or not at all.** Link the real `module.o`, confirm `nm` `uni_` symbols, run symmetric multi-worker arms, frame the full body, divide by measured wall time, and read `VmHWM` RSS. A mirage (`FC-MIRAGE-01..07`) blocks publish until the independent zero-trust audit re-reads the raw receipts.
5. **Mutate and fuzz mechanically.** Copy `src/` to scratch, flip operators and boundaries, run the real suite per mutant, enforce the `>= 85%` kill floor, then run `>= 1,000` seeded fuzz inputs. Every surviving mutant becomes a new test case before the fix ships.
6. **Ratchet the floor.** Append the new metric line to `FLOORS.jsonl`, run `floor-ratchet-guard.sh` (including its planted failing falsifier), and `benchmark-honesty-guard.sh`. The defect that entered this loop leaves as a permanent fence plus a floor increment; nothing regresses silently.

## Data flow invariants
- One transition table is the single source of truth: kernel guards, OM actions, and grader vectors are generated from it, never hand-copied in three places.
- Every receipt carries the exact command, exit code, and program version (`om_version`, `unic` profile string); a receipt without a command line is not evidence.
- Floors are append-only lines keyed by `metric`; the guard compares the last line per metric against the previous line and refuses any decrease, any missing metric, and any falsifier that passes.
- Sealed `unseen` bench prompts never enter `INCODA.md`, layer prose with distinctive 48-char prefixes, or distillation rows; holdout leakage refuses validation before any grader runs.

## Failure routing
- `unic` refusal (SSCxxxx): read `unic explain <code>`, patch only the refused construct, keep the rest of the kernel byte-identical.
- `om` refusal (`OM_VACUOUS`, `OM_COVER_TWIN_INVALID`, uncovered action): widen the domain, fix the guard, or aim the twin at the claim it falsifies; never weaken the claim to force closure.
- Guard refusal: stop the lane, record the exact receipt, and fix the metric or the guard; never edit the floor downward to silence the guard.
