# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (unic)

Every RIGHT block below passes `unic check`. Copy the shape, change only the constants the prompt fixes, and keep the bound and read discipline intact.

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

## Exemplar G: 1:2 verification twin split (safe exit 0, broken exit 2)
WRONG: ship the module with a copy-pasted test that only asserts the returned constant, and no `.om` model; the test passes on any wrong code.
RIGHT: keep one real falsifier test per law the module relies on, plus a safe `.om` model and a deliberately broken twin whose only change violates the invariant:
```bash
UNI_FEEDBACK=0 STARC_FEEDBACK=0 unic check prog.uni   # exit 0 required
om check prog.om; echo $?          # 0 (SAFE)
om check prog_broken.om; echo $?   # 2 (BROKEN)
```
If both twins exit the same code, the pair proves nothing: repair the broken twin until it fails for the named invariant reason, and re-run.

## Pre-Flight Anchor (check before emitting)
1. Bound is `.length` of a local literal or a literal `<= 1024` with an immediate break guard; no runtime bound, no named cap, no `10000`.
2. Every scalar read under a `.length` loop uses `const v: number = xs[i] ?? 0;`; no `!== undefined` test on any scalar or record.
3. No `===` on aggregates, no long string `||` chains, no `any`/`var`/`eval`, explicit types everywhere.
4. Result is computed from the input `n` on every run; mentally test low, middle, and miss inputs.
5. Exactly one fenced typescript block when the prompt asks for one; zero em dashes, zero timestamps, zero host paths.
6. Uni v1.0 lock held: 0 new global hard keywords, file `< 1,500 LOC`, `.unicache/`, `unispace`, `Uniland`, bare `Unizero`, `unikv`/`unibus`/`unidb`/`uni_val`/`uni_ctx`.
7. 1:2 law held: real unit, property, and falsifier tests plus `.om` twins with SAFE exit `0` and BROKEN exit `2`, and `UNI_FEEDBACK=0 STARC_FEEDBACK=0 unic check` exits `0` before commit.
