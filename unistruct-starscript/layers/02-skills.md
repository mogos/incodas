# Layer 2: Compressed Skills and Decision Trees (unic)

## Decision tree: pick the loop shape first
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

## Edge checklist before emitting
- Bound: `.length` of a local literal, or a literal `<= 1024`. No runtime bound, no named bound, no `10000`.
- Reads: every `xs[i]` under a `.length` loop is `const v: number = xs[i] ?? 0;`. No `!== undefined` test on a scalar or record read.
- No nested 1024 loops, no helper called in a loop that itself loops 1024 times.
- Result is computed from `n` every run. Test mentally with `n` at the low end, the middle, and a miss value; a hardcoded constant is always wrong.
- Empty and negative inputs: the break guard or `.length` loop handles `n <= 0` without a special case unless the prompt defines one.

## Dual-syntax quick reference (.uni <-> .uni.ts)
When authoring native `.uni` files (convertible losslessly via `unic convert --to uni|uni.ts --verify`):
- `import { a } from "./m.uni.ts";` becomes `use ./m::{a}` (strip extension in `.uni`).
- `export interface S { readonly x: number; y: string; }` becomes `pub struct S { x: num; mut y: str }` (fields immutable by default).
- `readonly T[]` / `T[]` becomes `[T]` / `mut [T]` (arrays immutable by default).
- `const x = 1; let y = 2;` becomes `let x = 1` / `let mut y = 2`.
- `export function f(a: number): number` becomes `pub fn f(a: num) -> num`. Never rename identifiers in conversion.
- `x === y` / `x !== y` / `x == null` becomes `x == y` / `x != y` / `x is null` (`.uni` `==` is always strict).
- `f<T>(x)` becomes `f::<T>(x)` (turbofish removes `<` ambiguity).
- `f(a, b)?` / `a |> f(b)?` stays pipe form in `.uni`; `(x?).y` for try-then-member.
- Record state plus pure transitions (`om_auto`) becomes `pub model M { state ... transition ... invariant ... }` lowering to a verified `.om` model.
- Uni v1.0 canonical names (Law 7): `.unicache/`, `unispace`, `Uniland`, bare `Unizero`, and `unikv` / `unibus` / `unidb` / `uni_val` / `uni_ctx`; 0 new global hard keywords, and every file stays `< 1,500 LOC`.
