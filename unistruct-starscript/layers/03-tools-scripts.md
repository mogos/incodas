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

## Top Trace-Grader SSC Fast-Fix Cheat Sheet (1-turn fixes)

Fix the named construct, re-run `unic check`, expect exit `0`; never patch around a code by disabling checks.

| Code | Cause in one line | 1-turn fix |
|---|---|---|
| SSC7010 | Recursive or deep kernel call graph (acyclic, depth `<= 32` required) | Delete recursion; inline the callee or rewrite as one flat counted loop in `main` |
| SSC7005 | Type or shape outside the kernel profile (growable array, regex, sparse Map, reserved key) | Use a dense literal array or scalar return; drop `push`-grown collections and regex literals |
| SSC7007 | Loop bound not statically provable (runtime `n`, named cap, or literal `> 1024`) | Literal bound `<= 1024` with immediate break guard, or `.length` bound on a local literal |
| SSC7101 | Runtime budget exhausted (instructions, allocations, output, or heap past the declared limit) | Shrink the work or output, or raise only the exhausted resource in the leading `budget({...})` marker within its ceiling |
| SSC7211 | Kernel library export not qualified (library with `main`, `*` re-export, ambient export without body, missing or overlapping trait impl) | Export ordinary bodied functions, enumerate re-exports explicitly, give exactly one compatible impl per receiver |
| SSC1103 | Import edge leaves the declared module closure (missing file, ambiguous or cyclic edge) | Point at an existing in-closure module or inline the helper as a local function |
| SSC4009 | Type mismatch: assigned or returned value does not satisfy the declared type | Annotate the variable with the actual primitive type; make every return arm match the declared return type |
| SSC4010 | Operation cannot consume the operand type (no implicit boolean-to-number coercion) | Write `n + (flag ? 1 : 0)` style explicit conversions, never `n + true` |
| SSC4348 | `infer` binding inside a type needs conditional type evaluation | Replace with explicit type parameters and concrete supported types |
| SSC3001 | Duplicate top-level declaration, or more than one default export per module | Rename or remove one declaration; keep at most one default export |
| SSC3003 | Unresolved type name with no declaration in the type namespace | Import the type or declare it closed (for example `type Input = number;`) before use |

## 1:2 Verification Gate (before any commit)

```bash
UNI_FEEDBACK=0 STARC_FEEDBACK=0 unic check prog.uni; echo "check_exit=$?"
om check model.om; echo "safe_exit=$?"      # must be 0
om check model_broken.om; echo "broken_exit=$?"  # must be 2
```

Every module also ships executable unit, property, and falsifier tests that can each fail on a wrong implementation; zero synthetic padding.
