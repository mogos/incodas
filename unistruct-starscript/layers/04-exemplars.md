# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (unic)

Every RIGHT block below passes `unic check` in kernel (`.uni.ts` exemplars) or in the stated native `.uni` form, as marked. Copy the shape, change only the constants the prompt fixes, and keep the bound and read discipline intact.

## Exemplar A: sum of odds up to n (literal bound with break)
WRONG (refused SSC7007):
```ts
export function main(n: number): number {
  let total: number = 0;
  for (let i = 0; i < n; i++) {
    if (i % 2 === 1) { total += i; }
  }
  return total;
}
```
RIGHT:
```ts
export function main(n: number): number {
  let total: number = 0;
  for (let i = 0; i < 1024; i++) {
    const k: number = i + 1;
    if (k > n) { break; }
    if (k % 2 === 1) { total += k; }
  }
  return total;
}
```

## Exemplar B: fibonacci iteratively (literal bound, two scalars)
WRONG (refused SSC7007 with a named cap):
```ts
export function main(n: number): number {
  let a: number = 0;
  let b: number = 1;
  const MAX_STEPS = 10000;
  for (let i = 0; i < MAX_STEPS; i++) {
    if (i >= n) { break; }
    const next: number = a + b;
    a = b;
    b = next;
  }
  return a;
}
```
RIGHT:
```ts
export function main(n: number): number {
  let a: number = 0;
  let b: number = 1;
  for (let i = 0; i < 1024; i++) {
    if (i >= n) { break; }
    const next: number = a + b;
    a = b;
    b = next;
  }
  return a;
}
```

## Exemplar C: sum and count over a local array (.length bound, ?? reads)
WRONG (refused SSC1203):
```ts
export function main(n: number): number {
  const xs: number[] = [2, 5, 8, 11, 14, 17];
  let total: number = 0;
  for (let i = 0; i < xs.length; i++) {
    const item = xs[i];
    if (item !== undefined && item >= n) { total += item; }
  }
  return total;
}
```
RIGHT (sum of elements at least n):
```ts
export function main(n: number): number {
  const xs: number[] = [2, 5, 8, 11, 14, 17];
  let total: number = 0;
  for (let i = 0; i < xs.length; i++) {
    const v: number = xs[i] ?? 0;
    if (v >= n) { total += v; }
  }
  return total;
}
```
Variant (count of elements at least n): replace `total += v;` with `total += 1;` and keep the same bound and read lines.

## Exemplar D: binary search and peak walk (short literal loop, ?? reads)
WRONG (refused SSC1203):
```ts
export function main(n: number): number {
  const xs: number[] = [1, 3, 5, 7, 9, 11, 13];
  let lo: number = 0;
  let hi: number = xs.length - 1;
  for (let step = 0; step < 16; step++) {
    if (lo > hi) { break; }
    const mid: number = Math.floor((lo + hi) / 2);
    const cur = xs[mid];
    if (cur === undefined) { return -1; }
    if (cur === n) { return mid; }
    if (cur < n) { lo = mid + 1; } else { hi = mid - 1; }
  }
  return -1;
}
```
RIGHT:
```ts
export function main(n: number): number {
  const xs: number[] = [1, 3, 5, 7, 9, 11, 13];
  let lo: number = 0;
  let hi: number = xs.length - 1;
  for (let step = 0; step < 16; step++) {
    if (lo > hi) { break; }
    const mid: number = Math.floor((lo + hi) / 2);
    const cur: number = xs[mid] ?? 0;
    if (cur === n) { return mid; }
    if (cur < n) { lo = mid + 1; } else { hi = mid - 1; }
  }
  return -1;
}
```
Peak-walk variant: drop the equality return, use `const nxt: number = xs[mid + 1] ?? 0;` with `if (cur < nxt) { lo = mid + 1; } else { hi = mid; }` inside `if (lo >= hi) { break; }`, then `return lo;`.

## Exemplar E: record scalar comparison (no aggregate equality)
WRONG (refused SSC7008):
```ts
export function sameItem(a: Item, b: Item): boolean {
  return a === b;
}
```
RIGHT:
```ts
export interface Item {
  readonly id: string;
  readonly score: number;
}
export function sameItem(a: Item, b: Item): boolean {
  return a.id === b.id && a.score === b.score;
}
```

## Exemplar F: GCD by bounded Euclidean loop
RIGHT:
```ts
export function main(n: number): number {
  let a: number = n * 12 + 18;
  let b: number = 42;
  for (let step = 0; step < 64; step++) {
    if (b === 0) { break; }
    const r: number = a % b;
    a = b;
    b = r;
  }
  return a;
}
```

## Exemplar G: native .uni kernel-admitted idioms (guard, defer, units, tail return, match, requires)
RIGHT (native `.uni`, kernel profile; mixes only Law 7 kernel-admitted forms, no loops):
```uni
pub fn classify(n: number) -> number requires n >= 0 ensures true {
  guard n >= 0 else { return 0; }
  defer log(n);
  let d = 50ms;
  let cap = 4MiB;
  let k = 100K;
  match n { 0 => 0, _ => 1 }
}
pub fn log(x: number) -> number { return x; }
pub fn main(n: number) -> number {
  classify(n)
}
```
Note: the counted loop stays in `.uni.ts` (Exemplars A to F); the native loop header is app-only today. Do not paste this file into kernel with spread, dot-variants, `soa`, `where`, or `machine` spellings (all Wave-2, Law 7).

## Exemplar H: explicit state enum instead of boolean flags (Wave-2 `machine` live equivalent)
WRONG (ad-hoc booleans; kernel `.uni.ts` has no state proof):
```ts
export function main(n: number): number {
  let started: boolean = false;
  let finished: boolean = false;
  if (n > 0) { started = true; }
  if (started) { finished = true; }
  if (finished) { return 2; }
  return 0;
}
```
RIGHT (kernel `.uni.ts`, explicit state tag as a scalar string (kernel `let` may hold only scalars, SSC7006; a tagged-union value in a mutable local is refused, and a unit-variant union trips a C emitter defect); add a sibling `.om` model when proof is required):
```ts
export function phaseOf(n: number): string {
  let tag: string = "Idle";
  if (n > 0) { tag = "Run"; }
  if (n > 10) { tag = "Done"; }
  return tag;
}
export function main(n: number): number {
  const tag: string = phaseOf(n);
  if (tag === "Done") { return 2; }
  if (tag === "Run") { return 1; }
  return 0;
}
```
Native `.uni` may declare the sum properly (`pub enum Phase { Idle, Run, Done }` is kernel-admitted as a declaration); construction and `is` narrowing stay app-only/Wave-2 today, so kernel builds keep the scalar tag.
Wave-2 target shape (teach the intent, never emit into a live build): `machine Conn { states Idle Open Done; events go finish; transitions Idle->Open on go, Open->Done on finish; invariant ... }` lowered to the enum plus exhaustive transitions above and verified with `unic audit machines` / `om check`.

## Exemplar I: columnar hot loop (Wave-2 `soa [T]` live equivalent)
RIGHT (kernel `.uni.ts`; parallel flat columns, one counted loop, zero per-row allocation):
```ts
export function main(n: number): number {
  const xs: number[] = [2, 5, 8, 11, 14, 17];
  const hs: number[] = [1, 1, 2, 2, 3, 3];
  let total: number = 0;
  for (let i = 0; i < xs.length; i++) {
    const x: number = xs[i] ?? 0;
    const h: number = hs[i] ?? 0;
    if (x >= n) { total += x * h; }
  }
  return total;
}
```
Wave-2 target shape: `let rows: soa [Row] = ...` with `Row { x, h }` columns; until admitted, keep the columns as parallel flat arrays and name the intended `soa` layout in a comment.

## Exemplar J: pipeline and contracts (native .uni admitted, .uni.ts downgrade)
RIGHT (native `.uni`, kernel-admitted pipeline):
```uni
pub fn dbl(x: number) -> number { return x * 2; }
pub fn main(n: number) -> number { return n |> dbl(_); }
```
WRONG (`.uni.ts` kernel refuses `|>` with SSC2124): write the downgrade `return dbl(n);` in `.uni.ts`. Contracts travel the same way: `requires`/`ensures` in native `.uni`, an entry guard plus break in `.uni.ts` (Exemplar G).

## Pre-Flight Anchor (check before emitting)
1. Bound is `.length` of a local literal or a literal `<= 1024` with an immediate break guard; no runtime bound, no named cap, no `10000`. Native `.uni` loops only under `app/v1/0.1`.
2. Every scalar read under a `.length` loop uses `const v: number = xs[i] ?? 0;`; no `!== undefined` test on any scalar or record.
3. No `===` on aggregates, no long string `||` chains, no `any`/`var`/`eval`, explicit types everywhere.
4. Result is computed from the input `n` on every run; mentally test low, middle, and miss inputs.
5. Profile check: every Uni v1.0 idiom used is kernel-admitted or labelled app-only/Wave-2 with a live downgrade emitted (Law 7). One `unic check` run done.
6. Exactly one fenced typescript block when the prompt asks for one; zero em dashes, zero timestamps, zero host paths.
