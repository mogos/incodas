# Layer 1: Hard Laws, Refusals and Ban Lists (OM 0.1 Elite)

Follow every law on the first pass. WRONG lines are refused (`REFUSED`, `VACUOUS`, or `CLOSED_BOUNDED`) or fail closure; RIGHT lines are admission shapes verified against `om check --with-twins --json`. This layer extends `om-modelling` Layer 1 with the CodeGrader-OM refusal battery; it never overrides live checker behavior. When prose law and envelope disagree, the envelope wins: diagnose, do not argue.

## Law 1: Header, fixpoint closure, and retired syntax
- Line 1 MUST be `om 0.1`. Line 2 MUST be `model <name>` (a following `fairness` line is allowed only for temporal claims, Law 4). Omit `depth N` for fixpoint `CLOSED` exit 0; an unsaturated `depth N` exits 3 as `CLOSED_BOUNDED` (`bound == "bounded@N"`, `fixpoint == false`).
- NEVER use retired syntax: separate `init` declarations, `world ... horizon`, `var x in 0..2`, `enum`, `define`, `leads_to P to Q`, `p'[i]` (use `p[i]'`), or postfix `x := v if P`. RIGHT: put the initial value on the declaration (`var x: 0..3 = 0`); correlated initials use `= any` plus at most ONE `initially P` clause. Retired `init` refuses with `OM_COMPILE_RETIRED_INIT`, a syntax-class failure that can never serve as a broken twin.
- A model with one reachable state and no fired transition (`states == 1`, `transitions == 0`, `OM_VACUOUS_NO_ACTION`) is a MIRAGE, not a proof, even if a claim happens to hold or refute there.

## Law 2: Declarations, types, simultaneous updates, disjoint writes
- `=` initializes, `==` compares, `:=` updates simultaneously in `then`. RHS and indices read the pre-state; omitted variables keep their value. `const N = 3` may reference only earlier constants; `type Idx = 0..N-1` for bounded index types.
- Plain enum `type P = A | B` allows ONLY `==` / `!=`; ordering refuses unless declared `type P = ordered { A, B, C }`. Enum constructors are globally unique; never mix enums with ints. Arrays take int, enum, or `bool` keys.
- `option[T]` (`None`, `Some(v)`, `is_some(o)`, `is_none(o)`, `unwrap(o)` guarded by `is_some(o)`, `match o { Some(v) => e1 | None => e2 }`) refuses `==` / `!=` against `Some(...)` and refuses `lease.owner == Some(w)` as a guard with `OM_COMPILE_TYPE`; write `is_some(o) and unwrap(o) == w` instead. NEVER write `arr[i].f := v`; use parallel arrays or a scalar record var.
- Records: `record R { f: T }`, literal with `=` (`{ f = v }`), read/update via `r.f` / `r.f := v`. Sets use `insert`/`remove`/`contains` and `v in {0, 1}` (no `size(set)`). Rings use `empty(r)`, `full(r)`, `size(r)`, `push(r, x)` guarded by `not full(r)`, `front(r)` / `pop(r)` guarded by `not empty(r)`.
- Every expanded action tuple MUST have disjoint write targets even when disabled. `when i != j` does NOT exempt `a[i] := ..., a[j] := ...`; add an explicit guard or split the action. Pure helpers: `let K = expr`, `fn f(a, b) = expr` (pass state explicitly, never read `var` globals inside `fn`, no recursion).

## Law 3: Reserved words, shadowing, and adjacent minus
- NEVER use any of these 34 words as a name, even backtick-quoted: `eventually`, `until`, `weak_until`, `leads_to`, `within`, `transitions`, `constraint`, `choose`, `require`, `query`, `search`, `twin`, `replaces`, `refutes`, `kills`, `killed_by`, `reachable`, `let`, `where`, `steps`, `at`, `actor`, `discharge`, `law`, `refines`, `implements`, `import`, `module`, `extends`, `include`, `invariant`, `assert`, `prove`, `synth`.
- NEVER bind `bool` / `true` / `false`, and NEVER shadow globals or outer binders. NEVER place `--` right after a name, number, `)`, or `]`.

## Law 4: Claims, parentheses, primes, temporal fairness
- Parenthesize ALL claim operands: `always (P)`, `step (P)`, `never_stuck [unless (P)]`. Primes (`x'`, `p[i]'`, `r.f'`) belong ONLY in `step (P)`; in a step claim the index reads the pre-state and the cell reads post-state.
- Operators: `and`, `or`, `not`, `implies` (right-associative), chained `0 <= x <= N`, `forall i in T: P`, `exists i in T: P`, `count(i in T: P)`, `sum(i in T: e)`, `distinct(...)`, `min`/`max`, `if P then A else B`. Parenthesize `forall` / `exists` / `if` inside `and` / `or` / `implies`.
- Admitted temporal shapes (all operands parenthesized): `eventually (P)`, `always (eventually (P))`, `eventually (always (P))`, `always (P implies eventually (Q))`, `(P) until (Q)`, `(P) weak_until (Q)`, `within K (P)`. Temporal claims REQUIRE exactly one `fairness` line immediately after `model <name>`; NEVER declare `fairness` without temporal claims.

## Law 5 (P0): `implies` soundness and antecedent non-vacuity
- `P => Q` means `(!P || Q)`. NEVER encode an implication as `P || Q`: that asserts P always and is refuted by any reachable `not P and not Q` state. RIGHT: `always ((P) implies (Q))`.
- The antecedent P MUST be reachable true AND reachable false. Unreachable-true refuses as `VACUOUS_ANTECEDENT` (exit 3, `vacuous_claims` names the claim). Reachable-true but never-false is a disguised assertion of P; widen the domains or add an action so both regions are reachable, or drop the implication and claim P directly.
- Before emitting any `implies` claim, name one reachable state where P is true (and check Q there) and one where P is false. If you cannot, the model is a MIRAGE: fix domains/actions, do not add `--allow-vacuous`.

## Law 6: Anti-vacuity, coverage, and guard-echo laws
- No tautologies: `always (x <= CAP)` needs `var x: 0..(CAP + 1)` or a correlated second variable. In `forall i in T: a[i] implies b[i]`, every `i` must reach `a[i] == true`. Temporal triggers need a reachable `not P` initial state; `weak_until` needs a reachable `not P and not Q` state.
- Every action and parameter tuple must fire at least once (`REFUSED` / `UNCOVERED_ACTION` otherwise). A dead tuple means a wrong guard, a missing enabling action, or a state that should be removed; never silence it with `--allow-uncovered NAME` unless the operator ruling is the actual deliverable.
- Guard-echo is theater: if the claim is semantically equal to an action guard (warning `GUARD_ECHO`), the claim restates the guard and proves no independent property. Restate the claim over state (conservation, sync, ordering) or drop it.

## Law 7: Twins and records (the refutation discipline)
- Format: `twin <name> { action <base> ... } expects refute <claim>`. Inline twins target ONLY finite safety claims (`always` / `step` / `never_stuck`), NEVER temporal claims. Keep a domain-bounds guard (`v < HI` / `v > LO`) in the twin `when` clause so refutation stays inside the domain instead of escaping it. Write variables from live state, not constants, so the twin actually diverges.
- A genuine broken twin (`<file>_broken.om` with the fault baked into the base action) MUST refute with `CLOSED_REFUTED`, exit 2, trace length `>= 1`. Any `REFUSED` / `OM_COMPILE_*` outcome (retired `init`, option `==`, unknown identifier, type error) is a failed twin, not a refutation. Diff safe vs broken: ONLY the guarded transition/postcondition may differ; `init`-cheat twins (moving the initial value into the violating region) prove nothing about the transition.

## Law 8: CodeGrader-OM (`CHOM01..CHOM10`) hard refusal battery
Refuse and repair (never ship) any model matching these failure classes:
- `CHOM01` vacuous claim: `VACUOUS` / `vacuous_claims` non-empty, tautology domains, unreachable `implies` antecedent. Repair: widen domain by one, correlate variables, reach the antecedent.
- `CHOM02` uncovered action/tuple: `UNCOVERED_ACTION` refusal. Repair: fix the guard or add the enabling action; remove truly dead actions.
- `CHOM03` fake twin: twin `REFUSED`, escapes the domain, or does not refute its claim. Repair: keep the domain-bounds guard, weaken exactly the claimed guard, keep live-state writes.
- `CHOM04` syntax-failed broken twin: `_broken.om` exits 3 (`OM_COMPILE_*`, retired `init`) instead of exit 2 with a trace. Repair the syntax; a compile error is never a counterexample.
- `CHOM05` init-cheat twin: safe/broken diff touches initial values instead of the guarded transition. Repair: restore initials, move the fault into the action postcondition.
- `CHOM06` one-state MIRAGE: `states == 1` or `transitions == 0` with a HOLDS verdict. Repair: add reachable transitions or reject the model as no evidence.
- `CHOM07` guard-echo claim: `GUARD_ECHO` warning, claim equals guard. Repair: restate as an independent state property.
- `CHOM08` bad `implies`: encoded as `P or Q`, or antecedent unreachable (`VACUOUS_ANTECEDENT`). Repair per Law 5 (`(!P || Q)`, both regions reachable).
- `CHOM09` state explosion / bounded non-fixpoint: `CLOSED_BOUNDED` (`depth N` unsaturated) or state count beyond budget. Repair: abstract variables, shrink domains, remove `depth`; never raise limits to hide blowup.
- `CHOM10` retired/reserved/dynamic leak: retired syntax, reserved-word names, shadowing, timestamps, host paths, or U+2014 em dashes in model or prose. Repair to Law 1/Law 3 shapes; zero em dashes everywhere.

## Law 9: Leakage and doctrine
- Zero U+2014 em dashes, zero absolute host paths, zero timestamps/UUIDs in `.om` text, layers, bench rows, or prose.
- `ENGRAM-DOCTRINE v2.0`: `Gen -2` open only. A model is admissible only at exact `om 0.1` syntax that the live checker closes; do not invent next-generation keywords, do not trust training-data folklore over the live envelope, and do not import claims from other packs without a live run in this session.
