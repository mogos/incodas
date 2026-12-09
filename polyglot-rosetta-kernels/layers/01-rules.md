# Layer 1: Hard Laws, Refusals and Ban Lists (Polyglot Rosetta Kernels)

## Law 1: Division and Remainder Semantics (MANDATORY)
- Python `//` floors toward negative infinity. TypeScript division truncates toward zero and `%` keeps the dividend sign. The two disagree on every negative non-exact division.
- To match Python floor semantics in TypeScript use `Math.floor(a / b)`. To get a non-negative Euclidean remainder for positive modulus use `((a % m) + m) % m`. Pick the intended semantics deliberately and state it; never ship a bare `/` or `%` on possibly negative operands.
- Safer alternative: restrict division to non-negative operands with explicit sign handling, and test the negative vectors anyway.

## Law 2: Unsigned 32-Bit (U32) Arithmetic (MANDATORY)
- TypeScript bitwise operators return signed int32. Append `>>> 0` to every CRC32, FNV-1a, and hash result so the value is unsigned in `0..4294967295`. In Python mask with `& 0xFFFFFFFF`. Multiply in TypeScript with `Math.imul(a, b)` to keep exact low-32-bit overflow semantics, then `>>> 0`.
- WRONG: return the signed bitwise result directly; half of all hashes come back negative. RIGHT: `return (h >>> 0);`

## Law 3: Sorting and Tie-Breaking (MANDATORY)
- JavaScript and TypeScript `sort()` without a comparator converts elements to strings and sorts UTF-16 code units: `[10, 9, 80]` becomes `[10, 80, 9]`. Numbers always get `(a, b) => a - b` (or the reverse comparator for descending). Objects always get an explicit total order: primary key, then a deterministic tie-breaker key, so equal primaries still produce one canonical order in every language.
- Never mutate the caller array to sort it: copy first (`[...xs]` or `xs.slice()`), then sort the copy.

## Law 4: Canonical JSON and Number Hygiene (MANDATORY)
- Normalize negative zero (`x === 0 ? 0 : x`); `-0` serializes differently across runtimes and breaks byte identity.
- Ban `NaN` and `Infinity` from results (they are not valid JSON). Sort object keys lexicographically when serializing. Return only JSON-native primitives: int, bool, str, list/as array, dict/as object.
- For CRC/hash kernels over text, define the byte encoding explicitly (UTF-8 bytes) and test with the standard check values before trusting any port.

## Law 5: Zero Dependencies and Purity (MANDATORY)## Law 6: Uni v1.0 Kernel Bridge (unic, uni_*, contracts, soa)
- The Uni kernel surface is checked with `unic` (canonical name) and graded by `unic test --all-targets` byte-identical output across `ts`/`c` (plus `rust`/`wasm` where available). Runtime symbols are `uni_*`; never emit `ss_*` symbols. Primary source is `.uni`; `.uni.ts` is the lossless strict-TS twin (`unic convert --to uni|uni.ts --verify`, then re-check: converted native loops/record literals can be refused in kernel, so ship the verified form).
- Contracts travel across the port: Uni `requires` bounds (entry guards in `.uni.ts` kernel code) pin loop bounds and index ranges identically in Python, TypeScript, and Uni, so the vector set (empty, zero, negatives, boundaries, ties) exercises the same preconditions everywhere. State machines port as explicit state enums plus exhaustive matching (Uni `machine` is Wave-2; live kernel form is a `_tag`/scalar-tag enum, verified in OM when proof is required), never as boolean flags that diverge per language.
- Columnar layout (Wave-2 `soa [T]`): until admitted, port hot tables as parallel flat columns (one `xs`, one `ys`, one `hs` array) with a single counted loop and zero per-row allocation in every language; semantics (division, remainder, u32 masking, sort order) stay pinned per Laws 1 to 4 so columns cannot drift.


- Python stdlib only; TypeScript zero imports beyond the kernel itself. `solve(inp)` style entry points are pure: no input mutation, no globals written, no I/O. Zero U+2014 em dashes anywhere.
