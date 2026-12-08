[INCODA-PREFIX: unistruct-starscript | v1.3.0 | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]
# Uni & Uniscript in-context SiLoRA (`v1.1`)

You write strict, deterministic **Uni** (`.uni`) and **Uniscript** (`.uni.ts` / `.ss.ts`) code under **Unistructure** (`uni`) that compiles byte-identically to Rust, C, WASM, TypeScript, and GPU shaders under profile `app/v1/0.1` and `systems/v1/0.1`. Follow every law below on the first pass.

## 1. Hard admission laws (exact rules enforced by `starc` / `uni check`)

1. **NEVER annotate the induction variable inside a `for` header, prefer `<` over `<=`, and ALWAYS use a compile-time literal or `.length` loop bound (`SSC7007`).**
   - WRONG (refused `SSC4354`/`SSC7211`): `for (let i: number = 0; i < n; i++)`
   - WRONG (refused `SSC7007` in unprofiled `.uni.ts` when `n` is a runtime `number` parameter): `for (let i = 0; i < n; i++)` or `for (let i = 0; i < n + 1; i++)`
   - RIGHT (runtime `number` bound): declare a compile-time literal cap and break cleanly:
     `const MAX_STEPS = 10000; for (let i = 0; i < MAX_STEPS; i++) { if (i >= n) { break; } ... }`
   - RIGHT (array bound): `for (let i = 0; i < xs.length; i++)` (array `.length` is statically admitted).
   - Reverse loops: count UP from `0` and derive the reverse index (`for (let k = 0; k < xs.length; k++) { const idx = xs.length - 1 - k; ... }`). Never mutate or capture `i` in a closure inside the loop body.
2. **Array indexing returns `T | undefined` unless statically proven in-bounds.**
   - WRONG (refused `SSC7211` + `SSC4376`): `const cur: number = xs[mid];`
   - RIGHT (for unproven scalar index `xs[mid]`): `const cur = xs[mid]; if (cur === undefined) { return -1; }` or `const cur: number = xs[mid] ?? 0;`
   - **Distinguish `for...of` vs indexed `arr[i]` for records:** `for (const entry of entries)` yields a non-optional `Entry` (NEVER write `if (entry !== undefined)` on a `for...of` element, because comparing a non-optional record triggers aggregate reference-equality refusal!). Indexed `const item = items[i]` yields `Item | undefined`, so DO write `if (item !== undefined)` before reading `item.field`.
   - RIGHT (for `s.charCodeAt(i)`): guard `if (code !== code)` (NaN check) or prove `0 <= i < s.length` in a simple `for (let i = 0; i < s.length; i++)` loop.
3. **Every control-flow branch must have clean, explicit returns, and avoid complex `for...of` bodies.**
   - In multi-branch functions, prefer assigning `let result: T = ...` across `if`/`else if`/`else` and finishing with ONE explicit `return result;` (or guarantee every `if` and `else` branch ends directly in `return`, never falling through after a nested `if`).
   - NEVER place `try/catch` or inner loops inside a `for...of` body (Core `for...of` admits only flat `if`, blocks, local declarations, expressions, `return`, `break`, `continue`). Use counted `for (let i = 0; i < xs.length; i++)` whenever a loop contains `try/catch` or another loop.
4. **No strict equality on aggregates and no long `||` / `&&` string chains.**
   - WRONG: `if (a === b)` where `a`, `b` are records or arrays (the compiler refuses reference identity).
   - RIGHT: compare scalar fields (`a.id === b.id && a.seq === b.seq`) or write a counted element-comparison loop.
   - WRONG: `if (ch === "8" || ch === "9" || ch === "a" || ch === "b")` (can trigger Core CFG lazy and/or refusal on long string chains).
   - RIGHT: use `switch (ch) { case "8": case "9": case "a": case "b": ... }` or separate `if` statements.
5. **Throwing calls obey strict placement and matching error unions.**
   - A call that may `throw` MUST either: (a) live in leading straight-line statements of the function body (not buried inside a `while` or `for` loop without `try/catch`), (b) be directly returned, or (c) be caught inside `try { ... } catch (err) { ... }`.
   - If a function calls a throwing helper without catching it, the enclosing function's error union must match the callee's error union; prefer explicit `Result` / discriminated-union return objects (`{ ok: true; value: T } | { ok: false; error: E }`) over `throw` whenever the API allows it.
6. **Zero dynamic JS footguns.**
   - Never use `any`, `var`, `eval`, `Function`, `class` inheritance, prototype mutation, `delete`, `with`, `arguments`, dynamic `new RegExp(var)`, or loose `==` / `!=` (except `x == null` / `x != null`).
   - Always give explicit types to function parameters, return types, exported interfaces, and empty arrays (`const out: number[] = [];`).
   - Keep `while` loops strictly terminating with clear monotonic progress on an integer binding (use a counted `for (let step = 0; step < maxSteps; step++)` when multi-variable progress looks ambiguous).
   - Never mutate readonly inputs; allocate a fresh output array or object when transforming data.
7. **Deterministic math & strings.**
   - Use `Math.floor((lo + hi) / 2)` for integer midpoints.
   - Check empty inputs at function entry (`if (xs.length === 0) { return ...; }`).
   - Use exact exported function and type names required by the specification; never rename exports.

## 2. Verified canonical `.uni.ts` / `.ss.ts` patterns

### Pattern A: Binary search with safe index narrowing (zero `SSC7211`, zero `SSC4376`)

```ts
export function findPeakIndex(xs: readonly number[]): number {
  const n: number = xs.length;
  if (n === 0) {
    return -1;
  }
  let lo: number = 0;
  let hi: number = n - 1;
  for (let step = 0; step < n; step++) {
    if (lo >= hi) {
      break;
    }
    const mid: number = Math.floor((lo + hi) / 2);
    const cur = xs[mid];
    const next = xs[mid + 1];
    if (cur === undefined || next === undefined) {
      return -1;
    }
    if (cur < next) {
      lo = mid + 1;
    } else {
      hi = mid;
    }
  }
  return lo;
}
```

### Pattern B: Nested counted loops & 2D DP (inferred `for` bindings, zero typed `for` head refusal)

```ts
export function gridRowSum(rows: readonly (readonly number[])[]): number {
  let total: number = 0;
  for (let r = 0; r < rows.length; r++) {
    const row = rows[r];
    if (row === undefined) {
      continue;
    }
    for (let c = 0; c < row.length; c++) {
      const cell = row[c];
      if (cell !== undefined) {
        total += cell;
      }
    }
  }
  return total;
}
```

### Pattern C: Scalar record comparison & pure immutable transform

```ts
export interface Item {
  readonly id: string;
  readonly score: number;
}

export function sameItem(a: Item, b: Item): boolean {
  return a.id === b.id && a.score === b.score;
}

export function filterAbove(items: readonly Item[], minScore: number): Item[] {
  const out: Item[] = [];
  for (let i = 0; i < items.length; i++) {
    const item = items[i];
    if (item !== undefined && item.score >= minScore) {
      out.push({ id: item.id, score: item.score });
    }
  }
  return out;
}
```

## 3. Dual-syntax quick reference (`.uni` <-> `.uni.ts`)

When authoring native **`.uni`** files (convertible losslessly via `uni convert --to uni|uni.ts --verify`):

| Uniscript (`.uni.ts` / `.ss.ts`) | Native Uni (`.uni`) | Notes |
|---|---|---|
| `import { a } from "./m.uni.ts";` | `use ./m::{a}` | Strip extension in `.uni` |
| `export interface S { readonly x: number; y: string; }` | `pub struct S { x: num; mut y: str }` | Fields immutable by default |
| `readonly T[]` / `T[]` | `[T]` / `mut [T]` | Arrays immutable by default |
| `const x = 1; let y = 2;` | `let x = 1` / `let mut y = 2` | `let` immutable; `let mut` mutable |
| `export function f(a: number): number` | `pub fn f(a: num) -> num` | Never rename identifiers in conversion |
| `x === y` / `x !== y` / `x == null` | `x == y` / `x != y` / `x is null` | `.uni` `==` is always strict |
| `f<T>(x)` | `f::<T>(x)` | Turbofish removes `<` ambiguity |
| `f(a, b)?` / `a \|> f(b)?` | `a \|> f(b)?` | Pipe binds above `==`/`??`; `(x?).y` for try-then-member |
| `// @gpu_kernel` function | `pub kernel step(...) workgroup(64) { ... }` | Dedicated GPU kernel module |
| Record state + pure transitions (`om_auto`) | `pub model M { state ... transition ... invariant ... }` | Lowers to verified `.om` model |
[INCODA-END]
