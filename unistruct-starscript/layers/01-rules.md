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
## Law 7: Uni v1.0 Canonical Naming and Syntax Lock (Mandatory)
- Uni v1.0 adds 0 new global hard keywords. Admitted forms are attributes `#[...]`, the existing `trait`, contextual `uses`, `type once`, `machine`, `soa`, `where`, and `<<bitstring>>`. Any construct outside that set needs a versioned proposal, never an invented keyword in module code.
- File budget: every `.uni` file stays `< 1,500 LOC`; split by cohesive responsibility well before the ceiling.
- Cache directory is exactly `.unicache/`; no hyphenated cache variant is admitted.
- Canonical product names: `unispace` is the compositor and spatial shell, `Uniland` is the VCS semantic merge system, and `Unizero` is always the bare name with no suffixed variant.
- Canonical library prefixes are `unikv`, `unibus`, `unidb`, `uni_val`, and `uni_ctx`; legacy prefixed spellings are refused. Emit only the canonical `uni_` forms in identifiers, symbols, and paths.

## Law 8: The 1:2 Verification and Zero-Padding Law (Mandatory)
- Ratio 1:2 means one production `.uni` module ships with two independent verification surfaces: (a) real executable tests (unit, property, and falsifier cases) and (b) formal `.om` models with broken twins. One surface alone satisfies only half the law.
- Formal twin rule: the safe `.om` model must pass `om check` with exit `0` (SAFE=`0`) and its broken twin must fail with exit `2` (BROKEN=`2`). A twin pair where both pass, or both fail, proves nothing: fix the model or the code until the exits split exactly that way.
- Zero synthetic padding: no filler tests that only assert constants, no CRAP (comments, repeated, or auto-generated filler), and no copy-pasted cases that cannot fail. Every test must be able to fail on a wrong implementation; name, per test, the wrong code it would catch.
- Admission gate before commit: `UNI_FEEDBACK=0 STARC_FEEDBACK=0 unic check <file.uni>` must exit `0`, and the `om check` split exits (`0` safe, `2` broken) must be recorded. No commit on a refusal, a skipped check, or an unrecorded exit code.

## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, unchecked unsafe trait impls, pure black hex, raw monospace font stacks, or unimplemented placeholder markers) instead of pasting the forbidden literal syntax verbatim in prose.
