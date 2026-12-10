# Layer 03: Tools and Scripts: Verification Workflow, the Pre-Commit Ladder (03-verification-workflow)

Run every rung in order on a fresh copy. A red rung stops the ladder; fix the cause, restart from that rung, and never skip ahead to a later receipt.

## Rung 0: Fresh clone and tree truth
```bash
git status --short
test -f golden-code-canon/manifest.json && test -f golden-code-canon/INCODA.md
python3 tools/incodafab.py validate
```
Pass requires `VALIDATED ... 0 errors` and an empty `git status` before edits.

## Rung 1: unic check and 4-target parity
```bash
unic check prog.uni.ts
unic test --all-targets --targets ts,c --input-file in.json --require-exit-zero prog.uni.ts
```
Pass requires `1/1 admitted` and `all-targets identical 1/1` on every vector (low, middle, miss). Build the C17 object with `-fno-strict-aliasing -fwrapv -fsanitize=address,undefined` and require zero sanitizer reports; then `nm module.o | grep uni_` must be non-empty (Law 3).

## Rung 2: OM twins
```bash
om check model.om --with-twins --json
```
Pass requires exit `0`, top-level `verdict` `CLOSED`, every base claim `HOLDS`, every twin `CLOSED_REFUTED` with `refutes_expected_claim: true`, and `states >= 6`. Record the envelope fields verbatim in the receipt; a bare `CLOSED` without twin fields is insufficient.

## Rung 3: Mechanical mutator and fuzzer
```bash
python3 mutator.py --src src/ --test-cmd "<real suite command>" --min-kill 85 --scratch scratch-mutants
python3 fuzzer.py --seed 42 --cases 1000 --target <module>
```
Pass requires kill rate `>= 85%` with every survivor classified (equivalent-by-construction with a written proof, or killed by a new test) and `1000/1000` fuzz cases with zero crashes. Mutants run only on scratch copies; the shipped `src/` is never mutated in place.

## Rung 4: Benchmark honesty guard
```bash
bash benchmark-honesty-guard.sh
```
Pass requires: real linked `module.o` with `nm` `uni_` symbols, symmetric worker counts on both arms, full body framing, measured wall-time division, process-level `VmHWM` RSS, and an independent zero-trust audit line. Any `FC-MIRAGE-01..07` hit refuses publish.

## Rung 5: Floor ratchet guard
```bash
bash floor-ratchet-guard.sh
```
Pass requires: every metric in `FLOORS.jsonl` at or above its previous line, the planted failing regression falsifier correctly refused, and no metric deleted. Append the new receipt line before running the guard; never run the guard against an unedited floor file and call it a ratchet.

## Rung 6: Pack gate and commit
```bash
python3 tools/incodafab.py pack --slug golden-code-canon
python3 tools/incodafab.py validate --fix-hashes
bash gate.sh
```
Pass requires `INCODAS_GATE_PASS`, zero U+2014 bytes repo-wide, zero leaked host paths in public artifacts, and a clean `git status` after the local commit. Heavy Rust cargo work is wrapped with the lane flock prefix and `CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0` when a cargo rung applies.
