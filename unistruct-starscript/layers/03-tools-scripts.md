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
