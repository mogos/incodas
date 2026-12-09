# Layer 3: Exact CLI Commands and Oracle Gates (unic)

## Check one program (kernel profile, the default)
```bash
unic check prog.uni.ts
```
Admission prints `check: 1/1 admitted, 0 refused, 0 infrastructure (portable/v1-kernel/0.1)` and exits 0. Any `error[SSCxxxx]` line is a refusal to fix before emitting: SSC7007 loop bound, SSC1203 unqualified operation, SSC7005 kernel type, SSC7006 nullish outside kernel, SSC7008 aggregate equality, SSC7011 instruction bound, SSC1700 core-subset tail marker (fix the primary diagnostic above it).

## Check under the app profile (when a shape is app-only)
```bash
unic check --profile app/v1/0.1 prog.uni
```
Use this only when the prompt targets `app/v1/0.1`. A file admitted here can still be refused in kernel; never report app admission as kernel admission.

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

## Convert between .uni and .uni.ts (lossless, verify, then re-check)
```bash
unic convert prog.uni.ts --to uni --verify
unic convert prog.uni --to uni.ts --verify
```
Conversion preserves identifiers and must be lossless. Current emitter caveat: converted native loops and record literals can be refused by a follow-up `unic check` in kernel (Layer 1 Law 7). After every conversion, re-run `unic check` on the output file alone (no sibling twin spelling, SSC1109) and ship the verified form.

## Strict-TS twin checks (run only tools present on the host)
```bash
unic compile --target ts -o out.ts prog.uni.ts
tsc --strict --noEmit out.ts
tsgo --strict --noEmit out.ts
bun out.ts
```
Honesty rule: probe availability first (`which tsc tsgo bun scriptc`). If a tool is absent, say so and rely on `unic check` plus `unic test --all-targets`; never claim a strict-TS or `scriptc` pass that did not run.

## Multi-input verification habit
For every bench task, run the candidate against at least three distinct inputs (low, middle, miss or boundary) and compare each printed line exactly. A candidate that passes one input by returning a constant fails the other vectors; re-derive from `n` instead of patching the constant.

## Explain a refusal code
```bash
unic explain SSC7007
unic explain SSC1203
```
Read the note line; it names the admitted shape (literal bound with break, or the `??` read under a `.length` loop). Patch only the refused construct, keep the rest of the program.

## Audit state machines and invariants (live equivalent of Wave-2 `machine`)
```bash
unic audit machines prog.uni.ts --json
unic audit invariants prog.uni.ts --json
unic om-emit prog.uni.ts --out om-out --check
```
Use these to inspect explicit state enums and to emit a checkable OM twin instead of asserting a `machine` declaration the live parser refuses.
