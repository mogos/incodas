# Layer 3: Exact Tools, TLC Oracles and Triage Scripts (Distributed Consensus)

Documentation only for the target system under review. Verification for this pack is the pack compile (`python3 tools/incodafab.py pack --slug distributed-consensus-state-machines`), not execution of any system described here. Never invent a TLC, Jepsen, or chaos result that was not run against a named spec and seed. Where a harness command shape is shown below, it describes the target system's own harness, which the reviewer must locate in that system and adapt; no synonym, flag spelling, or output filename from these blocks may be quoted back as a result of running anything.

## Rule 1: Model checking with TLA+ TLC for protocol specs

- Write the spec first, in explicit state and actions: persistent state (`currentTerm`, `votedFor`, `log`), volatile state (`commitIndex`, `lastApplied`, leader id), and message actions for vote, append, ack, commit, apply, snapshot install, and membership change. Every externally visible action names the persist-before step that precedes it (Layer 1, Law 5).
- State safety as invariants and liveness only with fairness and timing assumptions attached. Minimum invariant set for a Raft or Paxos style spec:
  - `AtMostOneLeaderPerTerm`: two servers are never leader in the same term.
  - `LeaderCompleteness`: a committed entry appears in every later leader log.
  - `LogMatching`: same `(index, term)` implies identical prefix and identical command.
  - `CommitMonotone`: `commitIndex` never decreases and never covers an entry not replicated to a quorum (or encompassed by a current-term quorum entry).
  - `AppliedBounded`: `lastApplied <= commitIndex` and application is strictly in log index order.
  - `StateMachineDeterminism`: same committed prefix from the same initial state yields the same state on every server.
  - `ChosenStability` (Paxos form): a value chosen for a slot equals every value chosen for that slot at a higher ballot.
  - `PromiseMonotone` (Paxos form): an acceptor's promised ballot never decreases, and it never accepts below its promise.
  - `ForcedValue`: a proposer's accepted value, when any promise reply reported an accepted value, equals the value at the highest reported ballot.
- Run TLC on a small configuration first (3 servers, short logs, bounded indices), then grow. A counterexample trace is the finding: name the server, term, index, and action guards that allowed it, then fix the guard or update in the spec, not the invariant.

```bash
# TLC on a small, bounded Raft-style spec (run in the spec directory of the target system)
java -jar tla2tools.jar -config Raft.cfg -workers auto Raft.tla
# Bounded simulation run for liveness shapes stated with fairness assumptions
java -jar tla2tools.jar -config Raft.cfg -simulate num=100000 Raft.tla
```

- TLC triage order: (1) check the violated invariant name first; (2) replay the printed trace step by step against Layer 1 Laws 2 to 8; (3) classify as `UNSAFE` (safety invariant) or `STALLED` (liveness only under a named partition or timing assumption); (4) shrink the config until the trace still fails, so the minimal execution is reviewable; (5) re-run after the guard fix and record exit code and invariant set. Exit 0 with no invariant violation on the bounded config is evidence for that config only, never a proof for unbounded logs.

## Rule 2: Deterministic simulation testing

- Simulate with a seeded pseudo-random generator, a virtual clock, and a network model that can reorder, duplicate, delay, and drop messages and can partition by named groups. Record the seed, the virtual-time schedule, every message with `(term, index)`, and every persist, vote, ack, commit, and apply event.
- Replay rule: same seed plus same schedule must reproduce the same trace byte for byte. A failure that cannot be replayed from its seed is not a finding; fix the harness determinism first (no wall-clock reads, no unordered map iteration leaking into apply order, no thread-scheduling-dependent apply).
- Deterministic application check inside the simulator: apply committed entries strictly by ascending log index, exactly once, through the session deduplication table (client id plus per-client sequence). Assert after each apply: `lastApplied` advanced by exactly the applied index, and two servers with the same committed prefix have equal state machine hashes.

```bash
# Deterministic simulation loop: illustrative shape for the target system's
# own harness. Locate that harness first; never run or quote these literal
# command names as evidence. The obligations are: explicit seed, virtual
# clock, named partition schedule, recorded trace, replay, byte diff.
TARGET-SIM run --seed SEED --virtual-clock --partition-schedule PATH --trace PATH
TARGET-SIM replay --seed SEED --trace PATH
diff REPLAYED-TRACE RECORDED-TRACE
```

- Fault injection inside simulation: crash-stop and crash-recovery with durable storage retained, restart that must recover only persisted `currentTerm`, `votedFor`, and log, leader pause (GC or scheduling stall) long enough for a higher term, and snapshot install racing appends. Each injection names the invariant it is trying to break.

## Rule 3: Jepsen-style partition and kill falsification

- Falsification, not reassurance: the nemesis exists to try to break Layer 1 Laws 2 to 7. Standard nemesis operations: partition the cluster into named groups (for example 2 versus 3 in a five server cluster), kill and restart servers, add clock skew, and drop or delay messages on chosen links.
- Checkers to run on every Jepsen-style history: linearizability of completed operations, no lost committed write (a write acked to a client must survive and be visible to later reads), session guarantees for deduplicated retries, and log-prefix consistency per server. A checker failure names the exact history operation pair and the server logs that refute it.
- Partition expectations written before the run: minority side must not elect, commit, or ack writes (correct result is `STALLED`); majority side may elect and commit; on heal, minority uncommitted divergent entries are truncated by log matching, never merged. Any trace where both sides commit is `UNSAFE` split-brain, regardless of which side the checker prefers.
- Kill expectations: kill between vote response and persist, between append ack and fsync, and between apply and `lastApplied` advance. Each kill point maps to one persist-before rule; a recovered server that violates the rule is the finding.

```bash
# Jepsen-style run shape: illustrative only. Use the target project's own
# Jepsen (or equivalent) harness and its real subcommands; keep the seed,
# nemesis plan, history, and checker output together under version control.
TARGET-JEPSEN test --nemesis partition,kill,clock-skew --seed SEED --quiesce
TARGET-JEPSEN analyze --history HISTORY-PATH --logs LOG-DIR
```

## Rule 4: Chaos network partitions in staging

- In staging only: apply partition, delay, loss, and kill schedules to named server groups for a bounded duration, with an automatic heal and a recorded abort condition. The schedule states the expected verdict per phase before it runs: which side may progress, which side must stall, and what truncation or catch-up must happen on heal.
- Never run partition or kill chaos against a production quorum without a named quorum that survives the fault, a rollback plan, and client-visible error budgets. A minority that stalls during the fault is the system working; a minority that commits is an abort-worthy safety event.
- After heal, verify in order: terms converge to the highest committed term, divergent minority suffixes truncate at the first `(index, term)` mismatch, commit index and last applied re-converge, snapshots installed during the fault still satisfy boundary matching, and no session sequence was executed twice.

## Rule 5: Commit-index and quorum latency metrics for triage

Collect these per server and per leader term, tagged with `(term, index)` where applicable. Absence of a metric is itself a finding when the matching trace event exists.

| Metric | Meaning | Triage reading |
|---|---|---|
| `commit_latency_ms` | client append start to leader commit index covering the entry | rising p99 with a healthy quorum means replication or fsync is slow; rising p99 with no quorum means `STALLED`, not a commit bug |
| `quorum_ack_latency_ms` | append sent to quorum of acks received | identify the slowest quorum member; a quorum that depends on one disk is a latency and durability risk |
| `election_latency_ms` | leader loss or term start to new leader accepted by quorum | repeated elections with fresh logs point at timeout or pre-vote disruption, not at safety |
| `apply_lag_entries` | `commitIndex - lastApplied` per server | small and draining is normal; growing or skipping an index is `APPLY_LAG` or `INDEX_SKIP` (Layer 2, Playbook B) |
| `log_gap_entries` | leader `lastLogIndex` minus follower `lastLogIndex` | persistent gap means append rejection, snapshot catch-up loop, or partition; check `prevLog` mismatch counts |
| `snapshot_install_lag_ms` | snapshot send start to follower boundary installed | growing lag with a boundary mismatch is a catch-up defect, not a commit defect |
| `stale_read_rejections` | reads refused or redirected for lack of current-term confirmation | nonzero for direct-read paths is expected protection; zero on a lease path with no stated skew bound is `UNVERIFIED` |

Triage procedure: (1) align metrics with the trace by term and index, never by wall-clock alone; (2) if commit latency rose while a quorum was reachable, inspect quorum ack latency and fsync duration first; (3) if commit stalled and no quorum was reachable, record `STALLED` with the partition named and stop; (4) if `apply_lag_entries` grows while commit advances, inspect apply order and determinism before blaming replication; (5) if elections repeat, separate disruption (stale candidate forcing step-down) from safety (one vote per term) before proposing a fix.

## Pre-exit checklist for any tools claim

1. Spec, seed, schedule, and checker named; results quoted only from runs that actually executed.
2. Every safety verdict cites an invariant and an intersecting quorum; every liveness verdict cites its partition, timing, and fairness assumptions.
3. Replay determinism demonstrated for simulation findings; chaos run in staging with heal verification recorded.
4. Zero em dashes, zero host paths, relative paths only in commands and prose.
