# Layer 2: Compressed Skills and Decision Trees (Uni v1.0)

## Decision tree: pick the profile, then the loop shape
0. Which profile will grade this file? Kernel (`portable/v1-kernel/0.1`, the `unic check` default, bench oracle `unic_parity`) or app (`app/v1/0.1`)? Kernel bans record spread, mutable arrays, generics, dot-variants, function values, and native `.uni` loops (Layer 1 Law 7). If unsure, write kernel `.uni.ts`; it is the only surface that admits every bench task shape today.
1. Does the work scan a fixed local array? Use `for (let i = 0; i < xs.length; i++)` with `const v: number = xs[i] ?? 0;`. This covers sums, counts above a threshold, max/min scans, and presence checks.
2. Does the work iterate up to a runtime scalar `n` (sum to n, fibonacci, count steps)? Use a literal bound `for (let i = 0; i < 1024; i++)` with an immediate `if (i >= n)` or `if (k > n)` break. Never use `n` or a named constant in the header.
3. Does the work need binary search on a sorted local array? Use the peak/search shape in Layer 4 Exemplar D: `lo`/`hi` scalars, literal `step < 16` loop, `?? 0` reads, early return on hit.
4. Does the work need Euclidean GCD or repeated remainder? Use `for (let step = 0; step < 64; step++)` with `if (b === 0) { break; }` and `const r: number = a % b;`.
5. Does the work compare records? Compare scalar fields only (`a.id === b.id && a.score === b.score`). Never `===` on the records themselves.

## Template assembly (in order)
1. Signature line exactly as the prompt names it: `export function main(n: number): number` unless the prompt names other parameters.
2. Local data literals next, with flat types (`const xs: number[] = [...];`).
3. Scalar accumulators with explicit types (`let total: number = 0;`, `let lo: number = 0;`).
4. One flat loop (Law 1 bound shape). Body: break guard first, typed read second, accumulate third.
5. Single return at the end (or early returns only for search hits).

## Uni v1.0 idiom selection (default write, profile-gated)
Pick the first row whose profile the prompt targets; never stack a Wave-2 row into a live file.
- Early exit without nesting: kernel `.uni.ts` uses `if (guard) { return ...; }`; native `.uni` (kernel-admitted) uses `guard cond else { return ...; }`.
- Pipeline: native `.uni` only, `value |> f(_)`; in `.uni.ts` write the plain nested call. Inline `?` try-propagation on plain values is refused today (Layer 1 Law 7); use explicit Result handling or `try`/`catch` per Law 3.
- Contracts: put `requires`/`ensures` on helpers that index or loop, e.g. `pub fn f(n: number) -> number requires n >= 0 ensures true { ... }` in native `.uni`. In `.uni.ts` kernel code, state the same bound as an entry guard plus loop break (the proof the checker actually consumes).
- Sums and matching: declare `pub enum Phase { Idle, Run }` in native `.uni`; exhaustiveness via expression `match n { 0 => 0, _ => 1 }`. Construction of `.Variant` values is app-only today; kernel code compares `_tag` strings or scalar fields instead (Layer 4 Exemplar H).
- Tail returns: native `.uni` may end on the final expression; `.uni.ts` always writes explicit `return`.
- Cleanup: native `.uni` `defer log(x);` runs LIFO at scope exit and is kernel-admitted; in `.uni.ts` kernel code, order cleanup statements explicitly on every exit path.
- Units: native `.uni` literals `50ms`, `4MiB`, `100K` are kernel-admitted. Opaque typed units (distinct named types that refuse implicit mixing) are the app/Wave-2 direction; until admitted, keep unit-tagged values in explicitly typed locals and never mix raw counts with durations silently.
- Named arguments, `fn = expr`, `<<bitstring>>`, refined `where`, `machine`, `soa [T]`: Wave-2 spellings (Layer 1 Law 7). When a prompt asks for them, teach the shape, label it Wave-2, and emit the live-admitted equivalent for the build (enum plus `match` for state machines, scalar columns in parallel flat arrays for `soa`, entry guard plus `requires` for refined ranges). Never emit boolean-flag soup where an explicit state enum plus exhaustive `match` is admitted today.

## Edge checklist before emitting
- Bound: `.length` of a local literal, or a literal `<= 1024`. No runtime bound, no named bound, no `10000`.
- Reads: every `xs[i]` under a `.length` loop is `const v: number = xs[i] ?? 0;`. No `!== undefined` test on any scalar or record.
- No nested 1024 loops, no helper called in a loop that itself loops 1024 times.
- Result is computed from `n` every run. Test mentally with `n` at the low end, the middle, and a miss value; a hardcoded constant is always wrong.
- Empty and negative inputs: the break guard or `.length` loop handles `n <= 0` without a special case unless the prompt defines one.
- Profile: every idiom in the file is admitted under the target profile (Law 7). One `unic check` run before emitting beats a confident paragraph.

## Dual-syntax quick reference (.uni <-> .uni.ts), live-verified
Conversion is lossless and identifier preserving via `unic convert --to uni|uni.ts --verify`. The table gives the canonical semantic mapping; the live emitter caveats in Law 7 still apply, so re-check converted output.
- `import { a } from "./m.uni.ts";` becomes `use ./m::{a}` (strip extension in `.uni`).
- `export interface S { readonly x: number; y: string; }` becomes `pub struct S { x: num; mut y: str }` (fields immutable by default).
- `readonly T[]` / `T[]` becomes `[T]` / `mut [T]` (arrays immutable by default).
- `const x = 1; let y = 2;` becomes `let x = 1` / `let mut y = 2`.
- `export function f(a: number): number` becomes `pub fn f(a: num) -> num`. Never rename identifiers in conversion.
- `x === y` / `x !== y` / `x == null` becomes `x == y` / `x != y` / `x is null` (`.uni` `==` is always strict).
- `f<T>(x)` becomes `f::<T>(x)` (turbofish removes `<` ambiguity; app-only in kernel today).
- `f(a, b)?` / `a |> f(b)?` stays pipe form in `.uni`; `(x?).y` for try-then-member (Wave-2 on plain values today).
- Record state plus pure transitions (`om_auto`) becomes `pub model M { state ... transition ... invariant ... }` lowering to a verified `.om` model (Wave-2 spelling; live path is a separate `.om` file checked with `om check`, see `om-modelling`).

## Alien magic shapes: teach, label, downgrade for live builds
- Refined `where` (`type Port = u16 where it >= 1`): Wave-2. Live equivalent: entry guard `if (port < 1) { return ...; }` plus a `requires` clause where the profile admits it. The guard is what elides downstream bounds checks today.
- Verified `machine` FSMs: Wave-2 as a declaration. Live equivalent: `pub enum` states + exhaustive `match` in native `.uni`, `_tag` comparisons in `.uni.ts`, and a sibling `.om` model (`om check`) when proof is required. Never replace states with ad-hoc boolean flags when an enum shape is admitted.
- Columnar `soa [T]`: Wave-2 as a type. Live equivalent for hot loops: parallel flat scalar arrays (`xs`, `ys`, `hs` as separate `number[]` locals) scanned in one counted loop, zero per-row allocation, cache-hot by construction. Name the layout in a comment so a future lowering can find it.
