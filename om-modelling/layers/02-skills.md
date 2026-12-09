# Layer 2: Compressed Skills and Decision Procedures (OM 0.1)

## Procedure A: assemble a safety model (always / step / never_stuck)
1. Header: `om 0.1` then `model <name>`. No fairness line, no `depth`.
2. Constants and types next (`const MAX = 1`, `type W = 0..1`, `type Phase = ordered { Idle, Run, Done }`). Ordered enums only when a claim orders them.
3. Vars with initial values inside their domains. Widen any cap domain by one (`0..(CAP + 1)`) so the safety claim is falsifiable.
4. Actions in lifecycle order. Each guard names the pre-state it requires; each `then` writes disjoint targets. Every parameter tuple must be reachable.
5. Claims parenthesized. Add `never_stuck unless (...)` only with the exact terminal predicate the prompt names.
6. Twin only if asked: copy the base action, weaken exactly the guard the claim bounds, keep the domain-bounds guard, set `expects refute <claim>`.

## Procedure B: assemble a temporal model (eventually / until / within)
1. Header plus ONE fairness line immediately after `model <name>`, listing weak fairness for every progressing action (`fairness weak advance(*), weak archive`) or `strong` where the prompt requires it.
2. Vars and actions as in Procedure A. Temporal triggers need a reachable `not P` initial state and a reachable terminal `Q` state.
3. Claims in admitted shapes only (Law 4). `eventually (always (P))` needs `P` stable once reached (no action leaves `P`).
4. Verify by hand: from the initial state, repeatedly enabling the fair actions reaches `P` within the bound, and `P` can hold forever after.

## Procedure C: anti-vacuity sweep (run before emitting)
For each claim ask: can I name a reachable state or step where the operand is false, or an initial state where the trigger is false? If not:
- Widen the domain by one value, or
- correlate a second variable so the predicate can fail, or
- add an action that reaches the falsifying region without breaking the claim.
For `forall`: list every index and name a reachable state where its antecedent is true. For `eventually`: name the initial `not P` state. For `weak_until`: name a reachable `not P and not Q` state.

## Procedure D: option / set / ring record models
1. Declare the record first (`record Lease { holder: option[0..1], active: bool }`), then one scalar var of that record type with a literal initializer (`{ holder = None, active = false }`).
2. Grab/acquire actions guard on `is_none(...)` and write both fields together; release/drop actions guard on `is_some(...)` and clear both.
3. State the sync claim as a `match` over the option (never `==` on the option).
4. Twin (only if asked): copy the grab action, flip exactly one coupled field write, keep the `is_none` guard, `expects refute` the sync claim.
5. Sets/rings: guard `push` with `not full(r)` and `front`/`pop` with `not empty(r)`; read membership with `contains` / `v in {...}`.

## Project form (.om/)## Procedure E: Uni Contract / Machine to OM Extraction
1. Collect every `requires` (precondition) and `ensures` (postcondition) from the Uni signatures; list the variables, bounds, and state enums they mention.
2. Declare bounded domains (`0..HI`, ordered state enums) wide enough to falsify each claim by one value; write actions for each Uni transition/event with disjoint simultaneous writes.
3. Emit claims: `requires` bounds as `always`, `ensures` as `step` (prime = post-state) or `always` over the postcondition predicate, FSM invariants as `always`. Parenthesize all operands (Law 4).
4. Add a twin only when asked: weaken exactly the guard the claim bounds, keep the domain-bounds guard (Law 6). Run `om check --with-twins --json` until CLOSED with zero vacuous claims.


A project directory holds `.om/OM.json` (manifest plus `code_sha`), `.om/*.om`, `.om/expected.jsonl`, `.om/ANCHORS.md`, `.om/RULESET.md`. Check it with `om check .om/ --json`.
