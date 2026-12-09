# Layer 1: Hard Laws, Refusals and Ban Lists (unic / Starscript)

Follow every law on the first pass. WRONG lines are refused or fail parity; RIGHT lines are the admission shapes verified against `unic check`.

## Law 1: Counted loop heads (SSC7007, SSC7011)
- NEVER annotate the induction variable in a `for` header. WRONG: `for (let i: number = 0; i < n; i++)`.
- Use ONLY two admitted bound shapes in `.uni.ts` kernel code:
  - Array bound: `for (let i = 0; i < xs.length; i++)` where `xs` is a local `number[]` literal array. The `.length` of a local literal is statically admitted.
  - Literal bound with break: `for (let i = 0; i < 1024; i++) { if (i >= n) { break; } ... }` or `for (let step = 0; step < 64; step++) { if (b === 0) { break; } ... }`. The literal must satisfy `0 <= B <= 1024`.
- WRONG (refused SSC7007): `for (let i = 0; i < n; i++)` with runtime `n`; `for (let i = 0; i < MAX_STEPS; i++)` with a `const` name instead of a literal; `for (let i = 0; i < 10000; i++)` above the 1024 cap.
- RIGHT: inline the literal (`1024` for general scans, `64` for Euclidean steps, `16` for short binary search). Never declare a named cap constant for the bound.
- Keep the total static instruction bound sane: do not nest two 1024 loops, and do not call a helper with a 1024 loop from `main` repeatedly (SSC7011). Prefer one flat loop in `main`.
- Reverse iteration: count UP from 0 and derive the reverse index (`const idx: number = xs.length - 1 - k;`). Never mutate or capture the induction variable in a closure.
- `while` loops: keep strictly terminating with monotonic progress on an integer binding, or replace with the counted literal loop above when progress looks ambiguous to the proof.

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
- NEVER write long `||` / `&&` string chains. WRONG: `if (ch === "8" || ch === "9" || ch === "a" || ch === "b")`. RIGHT: `switch (ch) { case "8": case "9": case "a": case "b": ... }` or separate `if` statements.
- Loose equality `==` / `!=` is banned except `x == null` / `x != null`.

## Law 5: Types and the kernel subset (SSC7005, SSC7006, SSC7011)
- Always give explicit types to parameters, return types, exported interfaces, and empty arrays (`const out: number[] = [];`, `export function main(n: number): number`).
- Kernel types are immutable scalar / record / array / tuple / Map / tagged-union only. WRONG (refused SSC7005): mutable nested arrays as a parameter type (`number[][]`, `readonly (readonly number[])[]`), `Item[]` as a mutable return, and `readonly Item[]` parameters fed by a literal `Item[]` local. RIGHT: keep array types flat (`number[]`), return scalars or counts from `main`, and keep records as plain `interface` declarations with `readonly` fields.
- Raw arithmetic and nullish operators are outside the kernel except in the verified `xs[i] ?? 0` shape under a `.length` bound (SSC7006). Do not combine `??` with literal-bound loops.
- Deterministic math: `Math.floor((lo + hi) / 2)` for midpoints. Check empty inputs at function entry (`if (xs.length === 0) { return ...; }`).

## Law 6: Zero dynamic footguns
- Never use `any`, `var`, `eval`, `Function`, `class` inheritance, prototype mutation, `delete`, `with`, `arguments`, dynamic `new RegExp(var)`, or loose equality (Law 4 exception only).
- Never mutate readonly inputs; allocate a fresh output array or object when transforming data.
- Never use U+2014 em dashes, timestamps, dates, UUIDs, or absolute host paths in code or prose.

## Law 7: CodeGrader-Uni pre-commit gate (mandatory for Uni deliverables)
- Before committing any `.uni` / `.uni.ts` change in a tree that contains `libs/libunigrade/`, run the mandatory gate exactly: `bash libs/libunigrade/bin/codegrader.sh --profile uni <path>`. Target: `>= 95/100 PERFECT` with `0` P0 vetoes across `CH01..CH08` (core channels), `CHU1..CHU6` (Uni channels), and `CH13..CH17` (Anti-Spoof Veto Supremacy). `unic check` admission alone is not done; a P0 veto blocks commit even when parity passes.
- Single-spelling rule (SSC1109): never place `foo.uni` and `foo.uni.ts` in the same directory. Keep one canonical spelling per module, or move native `.uni` contracts under `native/`.
- Terminate every statement inside `while` / `for` bodies with an explicit `;`. A missing terminator can turn the following statement into an implicit return shape and fail admission far from the cause.
- Push typed values only (SSC7210): write `let item: T = { ... }; out.push(item);`. Never inline an untyped object literal inside `.push({ ... })`.
- C17 parity builds use zero-UB flags `-fno-strict-aliasing -fwrapv -fstack-protector-strong`, run ASan/UBSan where available, and ship paired safe/broken `.om` proof models (`exit 0 CLOSED` for the safe model, `exit 2 CLOSED_REFUTED` for the broken twin).
- Strict-environment tests that spawn child `unic build --target wasm` or `cargo` processes MUST preserve `MOGOS_POOL_LOCAL_OK=1` in the child environment; stripping it makes the child refuse to run and masquerades as a build failure.
