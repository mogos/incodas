# Layer 1: Hard Laws, Refusals and Ban Lists (OM 0.1)

Follow every law on the first pass. WRONG lines are refused or fail closure; RIGHT lines are the admission shapes verified against `om check --with-twins --json`.

## Law 1: Header and fixpoint closure
- Line 1 MUST be `om 0.1`. Line 2 MUST be `model <name>`. Omit `depth N` for fixpoint `CLOSED` exit 0; an unsaturated `depth N` exits 3 as `CLOSED_BOUNDED`.
- NEVER use retired syntax: `world ... horizon`, `var x in 0..2`, `init`, `enum`, `define`, `leads_to P to Q`, `p'[i]` (use `p[i]'`), or postfix `x := v if P`. RIGHT: `x := if P then v else x`.

## Law 2: Declarations, types and simultaneous updates
- `=` initializes (`var x: 0..3 = 0`), `==` compares, `:=` updates simultaneously in `then`. RHS and indices read the pre-state; omitted variables keep their value.
- `const N = 3` may reference only earlier constants. `type Idx = 0..N-1` for bounded index types.
- Plain enum `type P = A | B` allows ONLY `==` / `!=`; ordering `<` / `<=` / `>` / `>=` refuses unless declared `type P = ordered { A, B, C }`. Enum constructors are globally unique; never mix enums with ints.
- Arrays take int, enum, or `bool` keys (`var p[W]: P = A`, `var b[bool]: bool = false`). NEVER write `arr[i].f := v`; use parallel arrays or a scalar `var r: Rec`.
- `= any` enumerates all values; filter with at most ONE `initially P` clause.
- Every expanded action tuple MUST have disjoint write targets even when disabled. `when i != j` does NOT exempt `a[i] := ..., a[j] := ...` from the disjointness check; add an explicit guard or split the action.

## Law 3: Reserved words, shadowing and adjacent minus
- NEVER use any of these 34 words as a name, even backtick-quoted: `eventually`, `until`, `weak_until`, `leads_to`, `within`, `transitions`, `constraint`, `choose`, `require`, `query`, `search`, `twin`, `replaces`, `refutes`, `kills`, `killed_by`, `reachable`, `let`, `where`, `steps`, `at`, `actor`, `discharge`, `law`, `refines`, `implements`, `import`, `module`, `extends`, `include`, `invariant`, `assert`, `prove`, `synth`.
- NEVER bind `bool` / `true` / `false`, and NEVER shadow globals or outer binders.
- NEVER place `--` right after a name, number, `)`, or `]`. RIGHT: `x - -1` or `x -- comment` with a space after the name form the grammar accepts.

## Law 4: Claims, parentheses, primes and temporal fairness
- Parenthesize ALL claim operands: `always (P)`, `step (P)`, `never_stuck [unless (P)]`. Unparenthesized operands refuse.
- Primes (`x'`, `p[i]'`, `r.f'`) belong ONLY in `step (P)` claims. In a step claim the index `i` reads the pre-state and the cell reads post-state.
- Operators: `and`, `or`, `not`, `implies` (right-associative), chained `0 <= x <= N`, `forall i in T: P`, `exists i in T: P`, `count(i in T: P)`, `sum(i in T: e)`, `distinct(a, b)` / `distinct(i in T: e)`, `min(a, b)`, `max(a, b)`, `if P then A else B`. Parenthesize `forall` / `exists` / `if` expressions inside `and` / `or` / `implies`.
- Admitted temporal shapes (all operands parenthesized): `eventually (P)`, `always (eventually (P))`, `eventually (always (P))`, `always (P implies eventually (Q))`, `(P) until (Q)`, `(P) weak_until (Q)`, `within K (P)`.
- Temporal claims REQUIRE one `fairness` line immediately after `model <name>`: `fairness weak act`, `fairness weak act(*), strong act(0)`, or `fairness none`. NEVER declare `fairness` without temporal claims. `fairness none` allows infinite initial stutter, so use weak fairness on the progressing actions when liveness must hold.

## Law 5: Anti-vacuity and anti-uncovered laws
- No tautologies: `always (P)` must be falsifiable in the declared domains. For `always (x <= CAP)`, declare `var x: 0..(CAP + 1) = 0` or correlate at least two variables. Note: `step (x' >= x)` / `step (p' >= p)` and `exists` / `count` over `bool` arrays are non-vacuous once at least one transition fires.
- All quantifier instances: in `forall i in T: a[i] implies b[i]`, every `i in T` must reach `a[i] == true` at some reachable state, or the claim is vacuous.
- Temporal triggers: `eventually (P)` / `within K (P)` needs an initial state with `not P`; `always (P implies eventually (Q))` needs `P` reachable; `(P) weak_until (Q)` needs a reachable `not P and not Q` state (for example past `Q`).
- Reachability: every action and every parameter tuple must fire at least once from `initially`. If an action can never fire, fix its guard or remove it; uncovered actions refuse closure.

## Law 6: Twins, records, options, sets, rings and pure helpers
- Format: `twin <name> { action <base> ... } expects refute <claim>`. Inline twins target ONLY finite safety claims (`always` / `step` / `never_stuck`), NEVER temporal claims.
- CRITICAL twin guard law: in a `twin` that modifies a bounded `v: LO..HI`, ALWAYS keep a domain-bounds guard (`v < HI` / `v > LO`) in the twin `when` clause so the checker refutes the claim instead of hitting a domain escape. WRONG: twin `inc` with guard `c < 4` removed entirely. RIGHT: keep `c < 4` (the domain max) so `c` reaches 4 and refutes `c <= 3` inside the domain.
- Dynamic updates: write variables from live state (`acked := epoch`), not constants, so the twin actually diverges from the base model.
- Records: `record R { f: T }`; literal uses `=` (`{ f = v }`); read and update via `r.f` / `r.f := v`.
- Options: `option[T]` with `None`, `Some(v)`, `is_some(o)`, `is_none(o)`, `unwrap(o)` (guard with `is_some(o)`), and `match o { Some(v) => e1 | None => e2 }`. NEVER compare an option with `==` / `!=` (`o != Some(t)` refuses); use `match o { Some(v) => v != t | None => true }` or `is_none(o) or unwrap(o) != t`.
- Sets: `set[T]` with empty `{}`, `insert(s, x)`, `remove(s, x)`, `contains(s, x)`, membership `v in {0, 1}`. There is no `size(set)`.
- Rings: `ring[T, CAP]` with empty `{}`, `empty(r)`, `full(r)`, `size(r)`, `push(r, x)` (guard `not full(r)`), `front(r)` / `pop(r)` (guard `not empty(r)`).
- Pure helpers: `let K = expr`, `fn f(a, b) = expr` (pass state as explicit arguments; NEVER read `var` globals inside `fn`; no recursion), local `let x = e1 in e2`.
- Zero U+2014 em dashes, zero timestamps, zero host paths in model text or prose.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, unchecked unsafe trait impls, pure black hex, raw monospace font stacks, or unimplemented placeholder markers) instead of pasting the forbidden literal syntax verbatim in prose.

## Mandatory OM Verification Command
- Every OM model change, schema addition, or invariant repair MUST cite and pass `om check` (plus deterministic replay / negative-control verification) before claiming validity. Never treat an unchecked model as valid.
