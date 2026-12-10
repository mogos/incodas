# Layer 4: Contrastive Exemplars and Pre-Flight Anchor (OM 0.1 Elite)

Every RIGHT block below was live-tested in this lane with `om check --with-twins --json`: the safe model closes (`CLOSED`, exit 0) and each twin / broken variant refutes genuinely (`CLOSED_REFUTED`, exit 2, trace length >= 1). Copy the shape, change only the constants the prompt fixes. Binary path is `om` on PATH; never hardcode a host home path into a model or verdict.

## Exemplar A: FSM lifecycle (capacity + sync + progress, twin over-admit)
Fault exposed: admitting past `MAX`. Safe RIGHT:
```om
om 0.1
model lifecycle_reactor
const MAX = 1
type W = 0..1
type Phase = ordered { Idle, Run, Done }
var p[W]: Phase = Idle
var active: 0..2 = 0
var done: bool = false
action start(w in W) when not done and p[w] == Idle and active < MAX
  then p[w] := Run, active := active + 1
action finish(w in W) when p[w] == Run then p[w] := Done, active := active - 1
action close when not done and (forall w in W: p[w] == Done) then done := true
claim cap always (active <= MAX)
claim mono step (forall w in W: p[w]' >= p[w])
claim synced always (active == count(w in W: p[w] == Run))
claim live never_stuck unless (done)
twin over_admit {
  action start(w in W) when not done and p[w] == Idle and active < 2
    then p[w] := Run, active := active + 1
} expects refute cap
```
Broken twin (baked fault, no inline twin): copy the block, change only `active < MAX` in `start` to `active < 2`, delete the `twin` block. Live: `CLOSED_REFUTED`, `cap` REFUTED, other claims still HOLDS. WRONG twin: changing `var active = 0` to `var active = 2` (init-cheat, `CHOM05`) refutes `cap` at the initial state and proves nothing about `start`.

## Exemplar B: Protocol smuggling defense (CL+TE implies reject)
Fault exposed: second framing header parsed without setting `reject`. Safe RIGHT:
```om
om 0.1
model smuggle_guard
type Stage = ordered { Start, Headers, Body, Done }
var stage: Stage = Start
var cl: bool = false
var te: bool = false
var reject: bool = false
action begin when stage == Start then stage := Headers
action parse_cl when stage == Headers and not cl
  then cl := true, reject := if te then true else reject
action parse_te when stage == Headers and not te
  then te := true, reject := if cl then true else reject
action advance when stage == Headers and (cl or te) then stage := Body
action finish when stage == Body then stage := Done
claim guarded always ((cl and te) implies reject)
claim live never_stuck unless (stage == Done)
twin silent_te {
  action parse_te when stage == Headers and not te then te := true
} expects refute guarded
```
Why Law 5 holds: `cl and te` is reachable true (parse both) and false (initial state), so `guarded` is non-vacuous. Broken twin: bake the `silent_te` body into `parse_te`, delete the twin block; live `CLOSED_REFUTED` on `guarded`. WRONG encoding: `always ((cl and te) or reject)` asserts the antecedent; any `cl` only state refutes it (`CHOM08`).

## Exemplar C: Conservation invariant (coupled moves, skim twin)
Fault exposed: debit without credit. Safe RIGHT:
```om
om 0.1
model conserve_bank
var x: 0..3 = 1
var y: 0..3 = 1
var total: 0..4 = 2
action send_xy when x > 0 and y < 3 then x := x - 1, y := y + 1
action send_yx when y > 0 and x < 3 then y := y - 1, x := x + 1
claim conserved always (x + y == total)
twin skim_xy {
  action send_xy when x > 0 then x := x - 1
} expects refute conserved
```
Broken twin: bake `send_xy ... then x := x - 1` into the base, delete the twin block; live `CLOSED_REFUTED` in 1 step. WRONG safe model: `var x: 0..2`, `var y: 0..2`, `total = 2` with both moves guarded at the top still closes, but drop the `y < 3` domain guard in the twin and the twin escapes the domain instead of refuting (`CHOM03`).

## Exemplar D: Lock/lease mutual exclusion (record + option + epoch)
Fault exposed: acquire sets owner without setting `held`. Safe RIGHT:
```om
om 0.1
model lease_exclusion
record Lease { owner: option[1..2], held: bool, epoch: 0..2 }
var lease: Lease = { owner = None, held = false, epoch = 0 }
action acquire(w in 1..2) when is_none(lease.owner)
  then lease.owner := Some(w), lease.held := true
action release(w in 1..2) when is_some(lease.owner) and unwrap(lease.owner) == w
  then lease.owner := None, lease.held := false, lease.epoch := if lease.epoch < 2 then lease.epoch + 1 else lease.epoch
claim synced always (match lease.owner { Some(w) => lease.held and w in {1, 2} | None => not lease.held })
twin dropped_flag {
  action acquire(w in 1..2) when is_none(lease.owner)
    then lease.owner := Some(w), lease.held := false
} expects refute synced
```
Broken twin: bake `held := false` into `acquire`, delete the twin block; live `CLOSED_REFUTED` on `synced`. WRONG guard: `lease.owner == Some(w)` refuses with `OM_COMPILE_TYPE` (`CHOM04` if used as the broken twin): options are never compared with `==`; use the `is_some` + `unwrap` guard above.

## Exemplar E: Compiler pass equivalence and bounds (ref vs opt)
Fault exposed: optimized counter drifts from reference. Safe RIGHT:
```om
om 0.1
model opt_pass
var ref: 0..3 = 0
var opt: 0..4 = 0
action step when ref < 3 and opt < 3 then ref := ref + 1, opt := opt + 1
action reset when ref == 3 and opt == 3 then ref := 0, opt := 0
claim equiv always (opt == ref)
claim bounds always (opt <= 3)
twin fast_pass {
  action step when ref < 3 and opt < 3 then ref := ref + 1, opt := opt + 2
} expects refute equiv
```
Broken twin: bake `opt := opt + 2` into `step`, delete the twin block; live `CLOSED_REFUTED` on both `equiv` and `bounds`. WRONG safe model: dropping `reset` leaves the top state absorbing; `equiv`/`bounds` still close vacuously over a deadlined loop because no cycle returns, weakening the equivalence evidence (narrow trace, `CHOM06` risk).

## Exemplar F: Uni machine extraction (ticket gate from requires/ensures)
Fault exposed: `serve` forgetting its `ticket > served` precondition (`requires` dropped in extraction). Safe RIGHT:
```om
om 0.1
model uni_ticket_gate
var ticket: 0..3 = 0
var served: 0..3 = 0
action issue when ticket < 2 then ticket := ticket + 1
action serve when ticket > served then served := served + 1
claim capacity always (ticket <= 2)
claim ordered always (served <= ticket)
claim serve_step step ((served < ticket) implies (served' == served + 1 or served' == served))
twin serve_any {
  action serve when served < 3 then served := served + 1
} expects refute ordered
```
Mapping: Uni `machine` fields become `ticket`/`served`; `requires (ticket > served)` on serve becomes the `when` guard; `ensures (served <= ticket)` becomes `ordered`; `ensures (ticket <= 2)` becomes `capacity`. Broken twin: bake `serve when served < 2` into the base, delete the twin block; live `CLOSED_REFUTED` on `ordered` while `capacity`/`serve_step` still HOLD. WRONG extraction: enforcing `ordered` by initializing `served` negative-adjacent or by making `issue`/`serve` write both counters in lockstep hides the precondition fault (guard-echo, `CHOM07`).

## Rejected counter-exemplar (MIRAGE)
```om
om 0.1
model mirage
var c: 0..3 = 0
action inc when c < 3 then c := c + 1
claim taut always (c <= 3)
```
Why rejected: domain equals the claim bound, so `taut` is `VACUOUS_TAUTOLOGY` (exit 3, `CHOM01`); it cannot fail, therefore it proves nothing. The fix is widening to `0..4` plus a refuting twin, not `--allow-vacuous taut`.

## Pre-Flight Anchor (check before emitting)
1. Safe live: exit 0 `CLOSED`, all HOLDS, `states > 1`, `transitions > 0`, `vacuous_claims == []`; broken live: exit 2 `CLOSED_REFUTED`, trace length >= 1, diff = fault only.
2. Every `implies` is `(!P || Q)` with P reachable true AND false; every claim falsifiable; every action tuple fires; no guard-echo kept claims.
3. No retired syntax, no reserved-word names, options via `match`/`unwrap` guards, primes only in `step`, exactly one `fairness` line iff temporal claims exist.
4. Zero U+2014 em dashes, zero host paths/timestamps; emit exactly the contracted fenced `om` block(s) and the envelope numbers.
