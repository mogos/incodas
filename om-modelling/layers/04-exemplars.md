# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (OM 0.1)

Every RIGHT block below passes `om check --with-twins --json` with verdict `CLOSED`. Copy the shape, change only the constants the prompt fixes, and keep the guard and claim discipline intact.

## Exemplar A: bounded counter with a refuting twin (single var)
WRONG (twin claim not refuted / domain escape):
```om
om 0.1
model bounded_counter
var c: 0..4 = 0
action inc when c < 3 then c := c + 1
action dec when c > 0 then c := c - 1
claim cap always (c <= 3)
twin over_inc {
  action inc then c := c + 1
} expects refute cap
```
RIGHT:
```om
om 0.1
model bounded_counter
var c: 0..4 = 0
action inc when c < 3 then c := c + 1
action dec when c > 0 then c := c - 1
claim cap always (c <= 3)
twin over_inc {
  action inc when c < 4 then c := c + 1
} expects refute cap
```
Why it works: the domain is widened to `0..4` so `always (c <= 3)` is falsifiable, and the twin keeps the `c < 4` domain guard so `c` reaches 4 inside the domain and refutes `cap`.

## Exemplar B: two-slot pool with ordered phases (step + never_stuck)
RIGHT:
```om
om 0.1
model two_slot_pool
type S = 0..1
type Phase = ordered { Free, Busy, Done }
var st[S]: Phase = Free
action take(s in S) when st[s] == Free then st[s] := Busy
action finish(s in S) when st[s] == Busy then st[s] := Done
claim mono step (forall s in S: st[s]' >= st[s])
claim done_live never_stuck unless (forall s in S: st[s] == Done)
```
Notes: the enum is `ordered` because the step claim orders phases; the prime reads `st[s]` pre-state and post-state per slot; no twin because none was requested.

## Exemplar C: job lifecycle with capacity, sync and liveness (multi-var)
RIGHT:
```om
om 0.1
model job_lifecycle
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

## Exemplar D: option lease with a broken-grab twin (record + match)
RIGHT:
```om
om 0.1
model lease_lock
record Lock { owner: option[1..2], held: bool }
var lock: Lock = { owner = None, held = false }
action acquire(w in 1..2) when is_none(lock.owner) then lock.owner := Some(w), lock.held := true
action release when is_some(lock.owner) then lock.owner := None, lock.held := false
claim synced always (match lock.owner { Some(w) => lock.held and w in {1, 2} | None => not lock.held })
twin dropped_flag {
  action acquire(w in 1..2) when is_none(lock.owner) then lock.owner := Some(w), lock.held := false
} expects refute synced
```
WRONG variant: `claim synced always (lock.owner != None)` refuses; options are never compared with `==` / `!=`. Use the `match` form above.

## Exemplar E: bounded inbox with set and ring helpers (pure fn)
RIGHT:
```om
om 0.1
model bounded_inbox
record Inbox { seen: set[0..1], q: ring[0..1, 2], last: 0..1 }
var box: Inbox = { seen = {}, q = {}, last = 0 }
let ZERO = 0
fn valid(v) = let x = v in x in {ZERO, 1}
action put(v in 0..1) when not full(box.q) and valid(v)
  then box.seen := insert(box.seen, v), box.q := push(box.q, v)
action take when not empty(box.q) then box.q := pop(box.q), box.last := front(box.q)
action clear(v in 0..1) when empty(box.q) then box.seen := remove(box.seen, v)
claim seen_ok always (not empty(box.q) implies contains(box.seen, front(box.q)))
```

## Exemplar F: staged pipeline with fairness and all temporal shapes
RIGHT:
```om
om 0.1
model staged_pipeline
fairness weak advance(*), weak archive
var st: 0..3 = 0
action advance(k in 0..1) when st == k then st := k + 1
action archive when st == 2 then st := 3
claim reaches eventually (st == 2)
claim stays eventually (always (st == 3))
claim before_arch (st < 2) until (st == 2)
claim weak_guard (st < 2) weak_until (st == 2)
claim deadline within 2 (st == 2)
```
Notes: one fairness line immediately after `model`; every temporal operand parenthesized; `st == 3` is stable because no action leaves it.

## Pre-Flight Anchor (check before emitting)## Exemplar G: Uni FSM Contract Extracted to OM (machine live equivalent)
RIGHT (model the Uni `machine` intent here; the Uni side keeps the enum plus exhaustive `match`):
```om
om 0.1
model conn_machine
type St = ordered { Idle, Open, Done }
var st: St = Idle
var n: 0..11 = 0
action go when st == Idle then st := Open
action finish when st == Open and n > 10 then st := Done, n := 11
claim never_skip always (st != Done or n > 10)
claim mono step (st' >= st)
```
Notes: ordered enum because claims order states; `n` domain widened to `0..11` so `never_skip` is falsifiable; Uni `requires n > 10` on the finish transition extracts to the guard plus claim above. Full Uni idiom law: `unistruct-starscript` Layer 1 Law 7.


1. Line 1 `om 0.1`, line 2 `model <name>`, no `depth`, no retired keywords, no reserved word used as a name.
2. Every `always` claim is falsifiable (widened domain or correlated vars); every action tuple fires from `initially`.
3. All claim operands parenthesized; primes only in `step`; temporal claims have exactly one fairness line and reachable triggers.
4. Twin only when asked, targeting a safety claim, keeping the domain-bounds guard so the refutation stays inside the domain.
5. Exactly one fenced `om` block when the prompt asks for one; zero em dashes, zero timestamps, zero host paths.
