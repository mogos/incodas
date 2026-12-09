# Layer 3: Exact CLI Commands and Oracle Gates (unic)

## Check one program
```bash
unic check prog.uni.ts
```
Admission prints `check: 1/1 admitted, 0 refused, 0 infrastructure` and exits 0. Any `error[SSCxxxx]` line is a refusal to fix before emitting: SSC7007 loop bound, SSC1203 unqualified operation, SSC7005 kernel type, SSC7006 nullish outside kernel, SSC7008 aggregate equality, SSC7011 instruction bound.

## Parity test across targets (the bench oracle)
```bash
unic test --all-targets --targets ts,c --input-file in.json --require-exit-zero prog.uni.ts
```
Pass requires exit 0 and the line `all-targets identical 1/1`. The input file holds one JSON value per run (for example `7`).

## Run and print the output for one input
```bash
unic run --input in.json prog.uni.ts
unic test --targets c --print-output --input-file in.json --require-exit-zero prog.uni.ts
```
The second form prints the program output after the header line when the C target is available and shows `-1` style results verbatim for manual comparison.

## Compile to TypeScript when run is unavailable
```bash
unic compile --target ts -o out.ts prog.uni.ts
```
Then execute `main` from `out.ts` with the same JSON input under the available TS runner and compare the printed line exactly (trimmed) with the expected stdout.

## Multi-input verification habit
For every bench task, run the candidate against at least three distinct inputs (low, middle, miss or boundary) and compare each printed line exactly. A candidate that passes one input by returning a constant fails the other vectors; re-derive from `n` instead of patching the constant.

## Explain a refusal code
```bash
unic explain SSC7007
unic explain SSC1203
```
Read the note line; it names the admitted shape (literal bound with break, or the `??` read under a `.length` loop). Patch only the refused construct, keep the rest of the program.

## Mandatory CodeGrader-Uni pre-commit gate (run after `unic check` passes)
In any tree that contains `libs/libunigrade/`, no Uni change is commit-ready until this exact command passes on the changed path:
```bash
bash libs/libunigrade/bin/codegrader.sh --profile uni <path>
```
Pass bar: score `>= 95/100 PERFECT` and `0` P0 vetoes across `CH01..CH08` (core), `CHU1..CHU6` (Uni), and `CH13..CH17` (Anti-Spoof Veto Supremacy). Fix P0 vetoes first, then the lowest-scoring channel; re-run `unic check` after every grader-driven patch because a quality fix can re-break admission (SSC7007, SSC1203, SSC7210).
Live pitfalls the grader catches repeatedly: two spellings of one module in a single directory (SSC1109; keep one canonical spelling or put `.uni` contracts in `native/`), statements inside `while` / `for` bodies missing their explicit `;` terminator, inline untyped object literals inside `.push(...)` instead of `let item: T = { ... }; out.push(item);` (SSC7210), C17 builds missing zero-UB flags (`-fno-strict-aliasing -fwrapv -fstack-protector-strong`) or ASan/UBSan, unpaired `.om` proof models (safe `exit 0 CLOSED`, broken `exit 2 CLOSED_REFUTED`), and strict-environment child processes (`unic build --target wasm`, `cargo`) spawned without `MOGOS_POOL_LOCAL_OK=1` preserved.
