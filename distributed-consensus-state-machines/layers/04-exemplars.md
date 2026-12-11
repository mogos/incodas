# Layer 4: Contrastive Exemplars and Trace Walkthroughs (Distributed Consensus)

Each pair names the broken mechanism, shows the trace that refutes it, then shows the GOOD mechanism with the invariant and intersecting quorum that prevent the same trace. Copy the guard discipline, not the server names.

## Exemplar 1: Election safety

BAD: leadership by lease alone, two leaders in one term.
- Setup: five servers A, B, C, D, E. A holds a leader lease that B cannot observe because clocks are unsynchronized and no skew bound is stated. B campaigns in term 4, C campaigns in term 4.
- Trace: C and D grant B votes for term 4. A, still believing its lease is valid, grants itself a vote for term 4 from its local view and sends appends. C also votes for B, and a delayed vote response lets both A and B count a quorum of the same term. Two leaders in term 4 append conflicting entries at index 9.
- Why it fails: the lease was treated as a vote and as fencing, with no one-vote-per-term check persisted and no monotonic term guard at followers. A lease without a stated clock bound and follower timeout derived from the same bound fences nothing (Layer 1, Laws 4 and 9). Verdict: `UNSAFE`, finding `TWO_LEADERS_ONE_TERM`.

GOOD: persisted one vote per term with election restriction.
- Trace: B increments to term 4, persists `currentTerm = 4` and `votedFor = B` before requesting votes. C and D persist their term 4 votes, after checking B log freshness (last log term, then last log index) is at least their own, then respond. Any quorum for term 4 intersects any other quorum for term 4 at a server that already persisted its single term 4 vote, so a second candidate in term 4 cannot also collect a quorum.
- Invariant cited: at most one leader per term, enforced by quorum intersection (Layer 1, Laws 2 and 4). The intersecting server is named in the verdict, and its persisted vote is the durable fact.
- Fencing: when a follower or the old leader sees term 5, it steps down in that instant and performs no appends, commits, or reads in term 4.

## Exemplar 2: Replication and commit

BAD: ack before persist, then commit on a rumor.
- Trace: leader A appends entry `(index 12, term 3)` to B and C. B acks after buffering the entry in memory, before fsync. C crashes before the entry reaches disk. A counts A, B, and C as a quorum, advances commit index to 12, applies the entry, and acks the client. B crashes and restarts without index 12. No quorum durably holds the committed entry, and the next leader legitimately lacks it.
- Why it fails: persist-before-ack violated (Law 5). The commit quorum never existed on durable storage, so leader completeness cannot be enforced by intersecting votes. Verdict: `UNSAFE`, lost committed write.

GOOD: quorum-checked commit with append consistency.
- Walkthrough: A sends AppendEntries with `prevLogIndex = 11`, `prevLogTerm = 3`, entry `(12, 3)`. B checks its log matches at `(11, 3)`, appends, fsyncs, then acks. C does the same. A advances commit index to 12 only after a majority acked durably, and only because entry 12 is from A's current term; older entries commit indirectly through it. Any future election quorum intersects {A, B, C} at a server holding entry 12, and the election restriction forbids voting for a candidate missing it.
- Conflict walkthrough: if B instead has a different entry 12 from term 2, the `prevLog` check at index 12 fails on the next append, B truncates the conflicting suffix from the mismatch point, and the leader retries. Logs are never merged and a single entry is never patched in place (Law 3).

## Exemplar 3: Deterministic application and retries

BAD: apply on arrival, out of log order, twice on retry.
- Trace: leader commits entries 20 (`debit account x`) and 21 (`credit account y`) as one transfer pair. A follower apply thread finishes entry 21 before entry 20 because arrival and thread completion order differ from log order, so the intermediate state violates the transfer invariant. The client retries entry 20 after a timeout; without a session record the follower executes the debit a second time. Two servers with the same committed log now show different balances.
- Why it fails: application order must be log index order, exactly once, deterministically, with client id plus per-client sequence deduplication recorded in the state machine and snapshots (Law 6). Verdict: `UNSAFE`, findings `INDEX_SKIP` risk and re-executed retry.

GOOD: ordered, deduplicated apply.
- Walkthrough: the follower applies only `lastApplied + 1` while `lastApplied < commitIndex`, advances `lastApplied` only after application completes, and records `(clientId, seq)` with the result before replying. A retry of seq 7 returns the recorded result without re-executing. Every server with prefix through index 21 reaches the same state, because the same commands in the same order were applied to the same initial state.

## Exemplar 4: Snapshots and compaction

BAD: ack then discard, stale snapshot over newer state.
- Trace: follower F acks entries 30 to 34, then installs an older snapshot with `lastIncludedIndex = 28` that discards entries after 28, including acked entries the leader counted toward a quorum. F later votes using the freshness of the replaced log. Separately, a snapshot without per-client session state causes a retried command to re-execute after install.
- Why it fails: `ACK_THEN_DISCARD`, `STALE_SNAPSHOT_OVERWRITE`, and `SNAPSHOT_WITHOUT_SESSION_STATE` (Law 7, Layer 2 Playbook E). Verdict: `UNSAFE` until install is boundary-checked and monotonic.

GOOD: boundary-checked install.
- Walkthrough: leader sends snapshot with `lastIncludedIndex = 34`, `lastIncludedTerm = 3`. F retains a suffix only if its log matches at `(34, 3)`, otherwise discards the suffix. F sets commit index and last applied to at least 34, installs the state produced by exactly that prefix including session records, fsyncs the snapshot before compacting entries at or below 34, and re-validates the next `prevLogIndex` and `prevLogTerm` against the installed boundary before acking further appends.

## Exemplar 5: Joint consensus membership change

BAD: config push without a joint stage.
- Trace: old config {A, B, C} is replaced out of band by {D, E, F} while A is mid-election. A collects votes from {A, B} under the old config and commits config entry X. D and E collect votes from {D, E, F} under the new config and commit a conflicting entry. Two disjoint quorums each believe they are authoritative.
- Why it fails: reconfiguration skipped the joint `(Cold,new)` stage, so quorums do not intersect across configurations (Laws 2 and 8). Verdict: `UNSAFE` split-brain by construction.

GOOD: joint consensus walkthrough.
- Step 1: leader appends the joint `(Cold,new)` config entry and commits it with a quorum of Cold and a quorum of Cnew. Until both quorums hold the joint entry, no election or commit in the transition is final, and voters use the newest committed config in their log.
- Step 2: the leader replicates the joint entry to all of Cold union Cnew, catches up new servers by log or snapshot before counting them, and only then appends the final Cnew entry.
- Step 3: Cnew commits with a joint quorum, then departed servers are removed from the joint entry, step down on learning of removal, and stop forcing elections. An election racing step 1 or 2 is judged under the joint dual-quorum rule, with log freshness checked first (Layer 2, Playbook D).

## Exemplar 6: Partition verdicts stated plainly

BAD verdict: "Both sides kept accepting writes, so availability and consistency both held under the partition." Two sides committing conflicting entries is split-brain; the sentence is refused (Law 10).

GOOD verdict shape: "Five servers partitioned 2 versus 3. The 2 side could not elect (no quorum intersects a majority election), so its writes stalled: verdict `STALLED` for liveness, `SAFE` for safety. The 3 side elected in a higher term and committed through a quorum of 3. On heal the minority uncommitted suffix truncated at the first `(index, term)` mismatch. Linearizability was preserved because no side without a quorum acked a write or served a direct read."

## Exemplar 7: Paxos ballots, promises, and dueling proposers

BAD: fresh value proposed over a reported accepted value, plus dueling ballots.
- Setup: three acceptors A, B, C for one slot. Proposer P1 runs Prepare(5); A and B promise ballot 5; B reports it previously accepted (3, X). P1 instead proposes its own fresh value Y with Accept(5, Y). Meanwhile P2, unaware of the promise quorum, runs Prepare(6) and collects promises from B and C, and P1's Accept(5, Y) reaches B only after B has promised 6.
- Trace outcomes: B must refuse Accept(5, Y) because 5 is below its promise of 6; if B accepts it anyway the promise discipline is broken. Even if B refuses, P1 proposing Y after hearing (3, X) already violated the forced value rule, so P1's ballot 5 path is unsafe by construction, and a later learner treating A plus P1's own count as chosen has no quorum at all.
- Why it fails: `FORCED_VALUE_SKIPPED` and, on the lenient acceptor, `PROMISE_VIOLATION` (Layer 1, Law 11). Verdict: `UNSAFE`. The dueling ballots themselves only stall progress; the safety failures are the skipped forced value and any accept below a promise.

GOOD: forced value with promise discipline.
- Walkthrough: P1 runs Prepare(5); A and B promise 5, and B reports accepted (3, X). The forced value rule binds P1: the only legal Accept is Accept(5, X), which A and B accept and persist before replying. X is now chosen for the slot by the quorum {A, B} at ballot 5. P2 later runs Prepare(6), intersects {A, B} at an acceptor holding (5, X), is forced to propose X again, and X remains the only value any learner may report for the slot at any higher ballot.
- Stall walkthrough, for contrast: P1 and P2 alternate Prepare(5), Prepare(6), Prepare(7) with no accept quorum ever forming. Verdict: `STALLED` (`DUELING_PROPOSERS`), safety intact, liveness awaiting a stable proposer or timeout discipline. Never repair a duel by letting an acceptor accept below its promise.

## Pre-flight checklist before emitting a verdict

1. Persistent versus volatile state reconstructed; persist-before named for every vote, ack, commit report, and read.
2. Invariant named first; intersecting quorum or missing clock bound named second; action and guard named third.
3. Safety verdicts separated from liveness stalls; partition and CAP statement present.
4. Zero em dashes, zero host paths, relative paths only.
