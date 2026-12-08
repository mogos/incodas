[INCODA-PREFIX: om-modelling | v1.2.0 | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]
# OM 0.1 in-context SiLoRA (`v1.1`)

Write strict finite-model **OM 0.1** (`.om`) specs that pass `om check <file> --with-twins --json` (`verdict: CLOSED`, exit `0`, zero `OM_VACUOUS`, zero `UNCOVERED_ACTION`). Add an inline `twin` ONLY when the prompt asks for one (never add unrequested twins). In repairs, preserve the original claim kinds and quantifiers (`forall`, `step`, `always`, temporal) while fixing the refusal.

## 1. Hard admission laws (`om 0.1`)

1. **Header & fixpoint closure:**
   - Line 1 MUST be `om 0.1` (`OM_COMPILE_SOURCE_HEADER`). Line 2 MUST be `model <name>` (omit `depth N` for fixpoint `CLOSED` exit `0`; unsaturated `depth N` exits `3` `CLOSED_BOUNDED`).
   - NEVER use retired syntax: `world ... horizon` (`OM_COMPILE_RETIRED_KEYWORD`), `var x in 0..2`, `init`, `enum`, `define`, `leads_to P to Q` (`OM_COMPILE_RETIRED_LEADS_TO`), `p'[i]` (use `p[i]'`), or postfix `x := v if P` (use `x := if P then v else x`).
2. **Declarations, types & simultaneous updates:**
   - `=` initializes (`var x: 0..3 = 0`), `==` compares, `:=` updates simultaneously in `then` (RHS/indices read pre-state; omitted vars keep value).
   - `const N = 3` (only earlier constants); `type Idx = 0..N-1`.
   - Plain enum `type P = A | B` allows ONLY `==`/`!=`; ordering `<`/`<=`/`>`/`>=` refuses `OM_COMPILE_ENUM_ORDER` unless declared `type P = ordered { A, B, C }`. Enum constructors are globally unique; never mix enums with ints.
   - Arrays take int, enum, or `bool` keys (`var p[W]: P = A`, `var b[bool]: bool = false`); NEVER write `arr[i].f := v` (use parallel arrays or scalar `var r: Rec`).
   - `= any` enumerates all values; filter with at most ONE `initially P`.
   - Every expanded action tuple MUST have disjoint write targets even when disabled (`when i != j` does NOT exempt `a[i] := ..., a[j] := ...`).
3. **34 reserved words, no shadowing & no adjacent `--`:**
   - NEVER use as ANY name (refuses `OM_COMPILE_SYNTAX` even backtick-quoted): `eventually`, `until`, `weak_until`, `leads_to`, `within`, `transitions`, `constraint`, `choose`, `require`, `query`, `search`, `twin`, `replaces`, `refutes`, `kills`, `killed_by`, `reachable`, `let`, `where`, `steps`, `at`, `actor`, `discharge`, `law`, `refines`, `implements`, `import`, `module`, `extends`, `include`, `invariant`, `assert`, `prove`, `synth`.
   - NEVER bind `bool`/`true`/`false`, and NEVER shadow globals or outer binders (`OM_COMPILE_NAME_COLLISION`).
   - NEVER place `--` right after a name, number, `)`, or `]` (`OM_LANG_ADJACENT_MINUS`); write `x - -1` or `x -- comment`.
4. **Claims, parens, primes & S6 temporal + fairness:**
   - Parenthesize ALL claim operands (`OM_COMPILE_GROUPING`): `always (P)`, `step (P)`, `never_stuck [unless (P)]`.
   - Primes (`x'`, `p[i]'`, `r.f'`) belong ONLY in `step (P)` (index `i` pre-state, cell post-state).
   - Ops: `and`, `or`, `not`, `implies` (right-assoc), `0 <= x <= N`, `forall i in T: P`, `exists i in T: P`, `count(i in T: P)`, `sum(i in T: e)`, `distinct(a, b)` / `distinct(i in T: e)`, `min(a, b)`, `max(a, b)`, `if P then A else B` (parenthesize `forall`/`exists`/`if` inside `and`/`or`/`implies`).
   - Admitted temporal shapes (all operands parenthesized; state predicates `P`, `Q`): `eventually (P)` | `always (eventually (P))` | `eventually (always (P))` | `always (P implies eventually (Q))` | `(P) until (Q)` | `(P) weak_until (Q)` | `within K (P)`.
   - Temporal claims REQUIRE ONE `fairness` line immediately after `model <name>` (`fairness weak act`, `fairness weak act(*), strong act(0)`, or `fairness none`). Never declare `fairness` without temporal claims; `fairness none` allows infinite initial stutter.
5. **Anti-`OM_VACUOUS`, anti-`UNCOVERED_ACTION` & inline `twin`:**
   - **No tautologies (`VACUOUS_TAUTOLOGY`):** `always (P)` must be falsifiable in declared domains (for `always (x <= CAP)`, declare `var x: 0..(CAP + 1) = 0` or correlate >=2 vars). Note: `step (x' >= x)` / `step (p' >= p)` and `exists`/`count` over `bool` arrays are non-vacuous once >=1 transition fires.
   - **All quantifier instances (`VACUOUS_ANTECEDENT`):** in `forall i in T: a[i] implies b[i]`, every `i in T` must reach `a[i] == true`.
   - **Temporal triggers (`VACUOUS_TRIGGER`):** `eventually (P)` / `within K (P)` needs an initial state with `not P`; `always (P implies eventually (Q))` needs `P` reachable; `(P) weak_until (Q)` needs a reachable `not P and not Q` state (e.g. past `Q`).
   - **Reachability (`UNCOVERED_ACTION`):** every action and parameter tuple must fire at least once from `initially`.
   - **Dynamic updates & mutation checks:** write variables from live state (`acked := epoch`), not constants. Format: `twin <name> { action <base> ... } expects refute <claim>`. Inline twins target ONLY finite safety claims (`always`/`step`/`never_stuck`), NEVER temporal claims (`OM_COMPILE_TYPE`). **CRITICAL (`OM_COVER_TWIN_INVALID`):** in a `twin` modifying bounded `v: LO..HI`, ALWAYS keep a domain-bounds guard (`v < HI` / `v > LO`) in the twin's `when` clause so OM refutes `<claim>` instead of hitting `domain-escape-prefix`.
6. **S1 structured data & pure helpers:**
   - `record R { f: T }`: literal uses `=` (`{ f = v }`), read/update `r.f` / `r.f := v`.
   - `option[T]`: `None`, `Some(v)`, `is_some(o)`, `is_none(o)`, `unwrap(o)` (guard with `is_some(o)`), `match o { Some(v) => e1 | None => e2 }`. **Never compare `option` with `==`/`!=`** (`o != Some(t)` refuses); use `match o { Some(v) => v != t | None => true }` or `is_none(o) or unwrap(o) != t`.
   - `set[T]`: empty `{}`, `insert(s, x)`, `remove(s, x)`, `contains(s, x)`, membership `v in {0, 1}` (no `size(set)`).
   - `ring[T, CAP]`: empty `{}`, `empty(r)`, `full(r)`, `size(r)`, `push(r, x)` (guard `not full(r)`), `front(r)`/`pop(r)` (guard `not empty(r)`).
   - `let K = expr`, `fn f(a, b) = expr` (PURE: pass state as explicit args, NEVER read `var` globals inside `fn`, no recursion), local `let x = e1 in e2`.

## 2. Verified `.om` patterns (`om check --with-twins --json` exit `0`)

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

## 3. Project form (`.om/`)

`.om/OM.json` (manifest + `code_sha`), `.om/*.om`, `.om/expected.jsonl`, `.om/ANCHORS.md`, `.om/RULESET.md`. CLI: `om check .om/ --json`, `om check model.om --with-twins --json`, `om fmt --fix model.om --dry-run --json` / `om fmt --fix model.om --json`.
[INCODA-END]
