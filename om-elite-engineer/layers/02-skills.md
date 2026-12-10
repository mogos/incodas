# Layer 2: Architecture Skills (Real System to Tight OM 0.1 Model)

## Skill A: Choose the abstraction before the syntax
1. Name the failure mode in one sentence (double-spend, smuggled body, double-acquire, out-of-bounds write, stale epoch). The claim must be the negation of that failure, falsifiable inside the domains.
2. Keep only state that decides that failure: collapse payloads to tags (`cl`/`te` booleans, phase enums), counters to `0..CAP+1`, queues to a `ring` or a seen-set. Drop bytes, pointers, heap shape, and timing unless the claim is about them.
3. Bound every domain. Product-of-domains is the state ceiling: two `0..1` slots and one `0..2` counter close where three wide arrays explode. If a value is unreachable by design, shrink the domain instead of leaving a dead region.
4. Give every tuple a firing path from `initially`: lifecycle order `Idle -> Run -> Done`, header-then-body order, acquire-then-release order. An action with no path is either dead code to delete or a missing enabling action to write.

## Skill B: System shapes and their faithful reductions
- **C17 reactors / event loops:** workers as an indexed phase array plus one `active` counter capped by `MAX`; claim `active == count(Run)` (sync) and `active <= MAX` (capacity); `never_stuck unless (all Done)` for progress. Abstract fd tables to slot phases; abstract payloads away.
- **HTTP/1.1 smuggling parsers:** `CL`/`TE` presence booleans, a stage enum `Start|Headers|Body|Done`, and a `reject` latch set when the second framing header arrives; claim `(cl and te) implies reject` (Law 5: both antecedent regions reachable) plus `never_stuck unless (Done)`. The fault is a parser arm that forgets the latch.
- **TLS 1.3 handshakes and PostgreSQL wire/tx FSMs:** message kinds become an ordered phase enum; auth/commit claims become `stage` ordering (`step` monotonicity) and `always (committed implies authenticated)` with both regions reachable. Model one connection/session, not the whole cluster; peer identity is a tag, not a key.
- **Lean 4 kernel DefEq / universe caches:** cache slots as a seen-set plus last-hit tag; claim membership consistency (`not empty(q) implies contains(seen, front(q))`). Model eviction as an explicit action; never model unification terms.
- **Compiler optimization passes:** reference counter and optimized counter side by side (`ref`, `opt`); claims `opt == ref` (equivalence) and `opt <= CAP` (bounds safety). The fault is an `opt` update (`+2`, early exit) that drifts from `ref`. Reset actions must be reachable from the top state or the model deadlocks into a MIRAGE.
- **Distributed leases/locks:** one record `{ owner: option[id], held: bool, epoch: 0..2 }`; acquire/clear both fields together, release through the `is_some + unwrap == w` guard (Law 2); claim the `match` sync invariant and epoch monotonicity as `step`. Never store owner and held in separate records that can desync silently.
- **Uni `machine` / `requires` / `ensures` contracts:** extract state variables from the machine, `requires` as action guards (preconditions), `ensures` as `always` claims (postconditions/invariants), and ticket/queue counters as bounded ints. A `requires` that is never true makes its action uncovered; an `ensures` that cannot fail is `CHOM01` theater. Keep the extracted model free of Uni-only names that collide with the 34 reserved words.

## Skill C: Claim design (make every claim earn its place)
- Capacity/bounds: widen the domain one past the cap so the claim can fail; twin weakens the guard to the domain max.
- Conservation: `x + y == total` with moves that preserve the pair; twin drops one coupled write.
- Sync: counter equals `count(...)` of the matching phase; twin flips one coupled field.
- Ordering/monotonicity: `step (forall i: p[i]' >= p[i])` needs an `ordered` enum; twin steps backward or skips a stage.
- Implication/protocol: `always ((P) implies (Q))` per Law 5; twin removes the Q-setting write so P true / Q false is reachable.
- Progress: `never_stuck unless (terminal)` with the exact terminal predicate; ensure the terminal state is reachable and no `step` claim forbids reaching it.

## Skill D: State-explosion control
1. Count the product before writing actions: `states = prod(|domain|)`. Target tens to low thousands of reachable states; if the product already exceeds budget, abstract first.
2. Replace correlated pairs with one counter plus a sync claim; replace `p[W]` per-worker payloads with phases; merge booleans that always move together into one enum.
3. Remove `depth` and let fixpoint saturate; `CLOSED_BOUNDED` means the bound, not the model, stopped the proof (`CHOM09`).
4. If symmetry is the blowup (identical slots), index actions over a small type (`0..1`) instead of unrolling named copies.

## Skill E: Uni extraction procedure
1. From the Uni `machine`: list state fields as `var`s with tight domains, transitions as actions, `requires` clauses as `when` guards, `ensures` clauses as `always`/`step` claims.
2. Rename anything in the 34 reserved words before writing `om` (a Uni field named `steps` or `law` refuses as an `om` name).
3. Instantiate, run Layer 3 safe+broken envelopes, and only then report the extraction faithful. An extraction that only closes vacuously is rejected, not shipped.
