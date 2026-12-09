# Layer 1: Hard Laws, Refusals and Ban Lists (unic / Uni v1.0)

Follow every law on the first pass. WRONG lines are refused or fail parity; RIGHT lines are the admission shapes verified against `unic check`. Law 7 is the Uni v1.0 idiom law: it states exactly which modern spellings the live binary admits today, under which profile, and which are Wave-2 only.

## Canonical naming (applies everywhere)
- Compiler command is `unic` (canonical). The binary still answers to its legacy name in help text; never write the legacy name in new code, prompts, or commands where `unic` is canonical.
- Runtime symbols are `uni_*`. Never invent or emit `ss_*` runtime symbols in Uni or `.uni.ts` source, docs, or bench prompts. The `.ss.ts` file suffix is a legacy input spelling only; new work uses `.uni` (primary) or `.uni.ts` (lossless strict-TS twin).
- One module, one spelling: never keep `x.uni` and `x.uni.ts` side by side (SSC1109). Pick one spelling per module; rename or convert the other away.

## Law 1: Counted loop heads (SSC7007, SSC7011)
- NEVER annotate the induction variable in a `.uni.ts` `for` header. WRONG: `for (let i: number = 0; i < n; i++)`.
- Use ONLY two admitted bound shapes in `.uni.ts` kernel code:
  - Array bound: `for (let i = 0; i < xs.length; i++)` where `xs` is a local `number[]` literal array. The `.length` of a local literal is statically admitted.
  - Literal bound with break: `for (let i = 0; i < 1024; i++) { if (i >= n) { break; } ... }` or `for (let step = 0; step < 64; step++) { if (b === 0) { break; } ... }`. The literal must satisfy `0 <= B <= 1024`.
- WRONG (refused SSC7007): `for (let i = 0; i < n; i++)` with runtime `n`; `for (let i = 0; i < MAX_STEPS; i++)` with a `const` name instead of a literal; `for (let i = 0; i < 10000; i++)` above the 1024 cap.
- RIGHT: inline the literal (`1024` for general scans, `64` for Euclidean steps, `16` for short binary search). Never declare a named cap constant for the bound.
- Keep the total static instruction bound sane: do not nest two 1024 loops, and do not call a helper with a 1024 loop from `main` repeatedly (SSC7011). Prefer one flat loop in `main`.
- Reverse iteration: count UP from 0 and derive the reverse index (`const idx: number = xs.length - 1 - k;`). Never mutate or capture the induction variable in a closure.
- `while` loops: keep strictly terminating with monotonic progress on an integer binding, or replace with the counted literal loop above when progress looks ambiguous to the proof.
- Native `.uni` kernel loops: the checker parses `for (let mut i = 0; i < 1024; i = i + 1)` but the kernel profile currently refuses even that converted form with SSC7007 (unproven loop fact, SSC1700 tail). The admitted kernel loop today is the `.uni.ts` counted form above. Native `.uni` loops are admitted under `app/v1/0.1`. Never teach the `.uni` loop header as a kernel default; check the profile first (Layer 3).

## Law 2: Index reads and undefined (SSC1203, SSC7006, SSC7008)
- Array indexing yields `T | undefined` in the type system, but the kernel checker refuses most explicit `!== undefined` / `=== undefined` tests on scalar reads (SSC1203, unqualified operation). The verified scalar shape is nullish coalescing at the read site:
  - RIGHT (scalar array): `const v: number = xs[i] ?? 0;`
  - WRONG (refused SSC1203): `const v = xs[i]; if (v !== undefined) { total += v; }` and `if (item !== undefined && item >= n) { ... }`.
  - WRONG (refused SSC1203): `const cur = xs[mid]; if (cur === undefined || next === undefined) { return -1; }`.
- The `??` shape is admitted only when the loop bound is `xs.length` (Law 1 array bound). Inside a literal-bound loop with an `if (i >= xs.length) { break; }` guard, the same `??` read is refused (SSC7006, raw arithmetic and nullish operators are outside the kernel). Match bound shape to read shape: `.length` loops use `??`; literal loops break on the runtime value and avoid `??` on that array.
- Record reads differ from scalar reads (SSC7008): comparing any record value with `!== undefined` or `=== undefined` is refused as aggregate strict equality. Never test a record element for undefined. For records, count or compare scalar fields inside a `.length` loop only after confirming the element type admits the read, and prefer scalar arrays when the prompt allows them.
- `charCodeAt` reads: guard with a NaN self-check (`code !== code`) or prove `0 <= i < s.length` inside an `s.length` loop. Never trust an unchecked index into a runtime string.

## Law 3: Branches, returns and loop bodies (SSC1203, SSC1700)
- Every branch ends cleanly: assign `let result: T = ...` across `if` / `else if` / `else` and finish with one explicit `return result;`, or make every branch end directly in `return`. Never fall through after a nested `if` without a return.
- Prefer flat bodies. Core `for...of` admits only flat `if`, blocks, local declarations, expressions, `return`, `break`, `continue`. NEVER place `try/catch`, an inner loop, or an `if` chain with `&&` guards inside a `for...of` body. Use a counted `for (let i = 0; i < xs.length; i++)` whenever the body needs a nested loop or a try/catch.
- Throwing calls: a call that may throw must live in leading straight-line statements, be directly returned, or be caught in `try { ... } catch (err) { ... }`. If a helper throws and you do not catch it, the caller error union must match the callee. Prefer explicit Result objects (`{ ok: true; value: T } | { ok: false; error: E }`) over `throw` when the API allows it.

## Law 4: Equality and boolean chains (SSC7008)
- NEVER use `===` / `!==` on aggregates (records, arrays). WRONG: `if (a === b)` for records or arrays. RIGHT: compare scalar fields (`a.id === b.id && a.score === b.score`) or write a counted element-comparison loop.
- NEVER write long `||` / `&&` string chains. WRONG: `if (ch === "8" || ch === "9" || ch === "a" || ch === "b")`. RIGHT: separate `if` statements, or a `match` in native `.uni` (Layer 7). A `switch` statement as a kernel body is refused (SSC1203 core-body shape); do not copy switch idioms from plain TypeScript into kernel code.
- Loose equality `==` / `!=` is banned in `.uni.ts` except `x == null` / `x != null`. In native `.uni`, `==` / `!=` are always strict and `is null` replaces the null test.

## Law 5: Types and the kernel subset (SSC7005, SSC7006, SSC7011)
- Always give explicit types to parameters, return types, exported interfaces, and empty arrays (`const out: number[] = [];`, `export function main(n: number): number`).
- Kernel types are immutable scalar / record / array / tuple / Map / tagged-union only. WRONG (refused SSC7005): mutable nested arrays as a parameter type (`number[][]`, `readonly (readonly number[])[]`), `Item[]` as a mutable return, and `readonly Item[]` parameters fed by a literal `Item[]` local. RIGHT: keep array types flat (`number[]`), return scalars or counts from `main`, and keep records as plain `interface` declarations with `readonly` fields.
- Raw arithmetic and nullish operators are outside the kernel except in the verified `xs[i] ?? 0` shape under a `.length` bound (SSC7006). Do not combine `??` with literal-bound loops.
- Deterministic math: `Math.floor((lo + hi) / 2)` for midpoints. Check empty inputs at function entry (`if (xs.length === 0) { return ...; }`).

## Law 6: Zero dynamic footguns
- Never use `any`, `var`, `eval`, `Function`, `class` inheritance, prototype mutation, `delete`, `with`, `arguments`, dynamic `new RegExp(var)`, or loose equality (Law 4 exception only).
- Never mutate readonly inputs; allocate a fresh output array or object when transforming data.
- Never use U+2014 em dashes, timestamps, dates, UUIDs, or absolute host paths in code or prose.
- Zero-Python law for new Uni tooling (R-45/R-46): any new grader, verifier, or library around Uni is written in pure Uni (`.uni` / `.uni.ts`), never as a new `.py` helper. Existing repo gates stay as they are; do not add Python tooling for Uni tasks.
- Pure-Uni separation (R-25): Uni source is pure systems/app code. Never write Liria `world` / `agent` syntax inside a Uni file; model multi-agent worlds in their own layer and import plain data/code into Uni.

## Law 7: Uni v1.0 idioms, profile-gated (live binary verified)
Teach agents WHAT to write by default, but only within the profile that admits it. Status below was verified against the live `unic` binary (`unic check`, kernel default vs `--profile app/v1/0.1`). When in doubt, run the check in Layer 3 before emitting; never guess.

- ADMITTED in kernel today (write by default): implicit tail return in native `.uni` (`pub fn main(n: number) -> number { n }`); `guard cond else { return ...; }` early exit in native `.uni`; `defer call(...)` LIFO cleanup in native `.uni`; unit literals `50ms`, `4MiB`, `100K` in native `.uni`; expression `match` without leading pipe (`match n { 0 => 0, _ => 1 }`) in native `.uni`; `requires` / `ensures` clauses after the return type (`pub fn f(n: number) -> number requires n >= 0 ensures true { ... }`); pipeline `x |> f(_)` in native `.uni` only (refused SSC2124 in `.uni.ts`); typed array spelling `[number]` in native `.uni`; `pub enum Phase { Idle, Run }` declaration in native `.uni`.
- APP-ONLY today (admitted under `app/v1/0.1`, refused in kernel; label them app-only or downgrade): record spread `{ id: n, ...hdr }` (`record.spread_closed`, SSC7001 in kernel); mutable arrays `mut [number]` (SSC7005 in kernel); generics and turbofish `f::<T>(x)` (SSC7010 in kernel); `.Variant` dot-shorthand construction `let p: Phase = .Idle` (SSC7005 in kernel); function values as call targets (SSC7009 in kernel); native `.uni` counted loops `for (let mut i = 0; i < 1024; i = i + 1)` (SSC7007 in kernel).
- WAVE-2 / NOT YET ADMITTED (never emit into a live build; describe as future lowering only): `.Variant` construction with payloads, `{ id, ..hdr }` punning/spread in native `.uni` (parse refused SSC1001), `<<bitstring>>` framing (kernel parses `<<` as a block arrow, SSC4355; app profile parse-refuses it), union payload syntax `| Ok(number)` (SSC2150, expects a variant name), `soa [T]` columnar arrays (SSC1001), refined `where` types `type Port = u16 where it >= 1` (SSC1001), verified `machine` FSM declarations (SSC1001, expected declaration), named call arguments `f(b = 2, a = n)` (SSC3002/SSC4004), `fn = expr` local function syntax (SSC1001), `let x = f() else { ... }` / `else |err| { ... }` recovery on plain values (SSC4012 in kernel, parse refused in app), inline try `f(n)?` on plain values (SSC4012), struct literal field syntax `S { x = n }` and `{ x: n }` record literals in native `.uni` (SSC1001; the converter currently emits this spelling, so convert-then-check by hand and prefer `.uni.ts` record literals), `pub model M { ... }` OM lowering inside `.uni` (SSC1001; use a real `.om` file and `om check` instead).
- `is` predicates: `x is null` in native `.uni` lowers to an undefined test that the kernel refuses (SSC1203); use it only where the profile admits it. Variant narrowing with `is` is likewise refused in kernel (SSC4017). Prefer `match` and scalar comparisons in kernel code.
- Contracts pay off: `requires` bounds on loop entry and on indexed helpers are the documented path to C17 bounds-check elision and to OM proof extraction (cross-refs in `c17-freestanding-diet` and `om-modelling`). Write the bound as a contract, then still write the break guard the kernel proof needs.
- Conversion caveat: `unic convert --to uni` output is a starting point, not a guarantee. Its current emitter produces native loops and record literals that `unic check` then refuses in kernel (graph above). Always re-check converted output; when conversion fails verification, ship the verified `.uni.ts` form and note the fallback. Conversion must be lossless and identifier preserving: `unic convert --to uni|uni.ts --verify` (Layer 3).
- Strict-TS twin: `.uni.ts` must pass `tsc --strict` / `tsgo --strict` and run under Bun/`scriptc` where those tools exist on the host; check availability first and never claim a tool ran when it is absent (Layer 3 honesty rule).

## Performance and safety idioms for 1.0x native C speed (R-15/R-38)
- Counted loops with `requires` bounds: state the bound, break on it, allocate nothing per iteration. Zero hidden heap allocations in hot loops; unboxed structs/sums where the kernel admits them; no closure capture of the induction variable.
- Zero UB discipline carries into generated C17: `-fno-strict-aliasing -fwrapv` assumptions are never relied on for correctness; signed overflow is checked before wrapping arithmetic, shifts are width-validated, pointers are never passed null with nonzero length (see `c17-freestanding-diet`).
- Four-target parity (`ts`/`c`/`rust`/`wasm`) is byte-identical or it did not happen: `unic test --all-targets` with `--require-exit-zero` (Layer 3). A target that refuses is a failing verdict, not a footnote.
