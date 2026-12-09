# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (Polyglot Kernels)

## Exemplar 1: CRC-32 Unsigned Kernel
WRONG:
```typescript
export function crc32(text: string): number {
  let crc = 0xffffffff;
  for (const ch of text) { crc ^= ch.charCodeAt(0) & 0xff; crc = (crc >>> 8) ^ TABLE[crc & 0xff]; }
  return crc ^ 0xffffffff;
}
```
Defects: iterates UTF-16 code units instead of UTF-8 bytes; returns signed int32 so most results are negative. RIGHT:
```typescript
const TABLE: number[] = buildCrcTable(); // standard reflected IEEE polynomial 0xedb88320
export function crc32(text: string): number {
  const bytes = new TextEncoder().encode(text);
  let crc = 0xffffffff;
  for (const b of bytes) { crc = (crc >>> 8) ^ TABLE[(crc ^ b) & 0xff]; }
  return ((crc ^ 0xffffffff) >>> 0);
}
```
Check values: empty text gives `0`; `123456789` gives `0xcbf43926`.

## Exemplar 2: FNV-1a 32-Bit Kernel
WRONG:
```typescript
export function fnv1a32(text: string): number {
  let h = 2166136261;
  for (const ch of text) { h ^= ch.charCodeAt(0); h *= 16777619; }
  return h;
}
```
Defects: `h *= prime` uses float64 multiplication and loses low bits; signed return; code units not bytes. RIGHT:
```typescript
export function fnv1a32(text: string): number {
  let h = 2166136261;
  for (const b of new TextEncoder().encode(text)) {
    h ^= b;
    h = Math.imul(h, 16777619) >>> 0;
  }
  return h >>> 0;
}
```
Check values: empty text gives `2166136261`; `foobar` gives `0xbf9cf968`.

## Exemplar 3: Numeric Sort Without Mutation
WRONG: `return xs.sort();` sorts as strings (`[10, 9, 80]` becomes `[10, 80, 9]`) and mutates the caller array in place. RIGHT:
```typescript
export function ascending(xs: readonly number[]): number[] {
  const out = [...xs];
  out.sort((a, b) => a - b);
  return out;
}
```
Input `[10, -2, 3, 2, 100]` yields `[-2, 2, 3, 10, 100]` and the caller array is untouched.

## Exemplar 4: Euclidean Remainder for Negative Dividends
WRONG: `return a % m;` gives `-1` for `a = -1, m = 5` in TypeScript/Python `%` semantics differ by language. RIGHT:
```typescript
export function euclidRem(a: number, m: number): number {
  return ((a % m) + m) % m;
}
```
`(-1, 5)` gives `4`, `(-10, 5)` gives `0`, `(7, 5)` gives `2`. Python: `a % m` with positive `m` already matches.

## Exemplar 5: Division Semantics
WRONG: bare `a / b` truncates toward zero in TypeScript but floors in Python `//`; `-7 / 2` diverges (`-3` vs `-4`). RIGHT: state the intent, then `Math.floor(a / b)` for floor semantics, or normalize signs explicitly for truncation semantics, and negative-test both.

## 5-Line Pre-Flight Invariant Anchor (check before emitting output)## Exemplar 6: Uni Columnar Kernel Ported Byte-Identically (soa live equivalent)
WRONG: per-row objects allocated inside the loop in one language and flat arrays in another; results match by luck until a hostile vector (empty column, tie weights) exposes allocator or ordering drift.
RIGHT: parallel flat columns, one counted loop, identical semantics in every language (Uni `.uni.ts` RIGHT form; Python/TypeScript ports keep the same two `??`/default reads and tie order):
```typescript
export function weightedSum(xs: readonly number[], hs: readonly number[]): number {
  let total: number = 0;
  for (let i = 0; i < xs.length; i++) {
    const x: number = xs[i] ?? 0;
    const h: number = hs[i] ?? 0;
    total += x * h;
  }
  return total;
}
```
Wave-2 target: `soa [Row]` columns under one typed layout; until admitted, the parallel-array form above is the portable contract. Verify with `unic test --all-targets` where Uni is in the loop.


1. Division/remainder semantics pinned: `Math.floor` for Python-style floor division; `((a % m) + m) % m` for non-negative Euclidean remainder; never a bare `/` or `%` on possibly negative operands.
2. U32 results unsigned everywhere: `>>> 0` (and `Math.imul`) in TypeScript, `& 0xFFFFFFFF` in Python; byte input is UTF-8; check values verified (`123456789`, empty string, `foobar`).
3. Sorting explicit and pure: numeric comparator `(a, b) => a - b`, deterministic tie-breakers for objects, copy before sorting, caller input never mutated.
4. Canonical output: no `-0` (normalize `x === 0 ? 0 : x`), no `NaN`/`Infinity`, object keys sorted lexicographically, JSON-native values only.
5. Zero dependencies and purity: Python stdlib only, TypeScript zero external imports, zero mutation, zero em dashes, only the requested block or JSON emitted.
