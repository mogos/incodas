# Layer 2: Trace-Diagnosis Playbooks and Review Procedures (Distributed Consensus State Machines)

Each playbook: reconstruct explicit state first, name the invariant at risk, locate the exact action and guard involved, then give the verdict (SAFE, STALLED, or UNSAFE) with the intersecting quorum or the missing assumption. Do not diagnose from component names or elapsed time; diagnose from terms, logs, indices, and persisted state in the trace.

## Playbook A: Election logs and who could legitimately lead

1. Rebuild per server, in trace order: `currentTerm`, `votedFor`, leader id, and for every vote the candidate log freshness (last log term, last log index) versus the voter's own.
2. Check, per term: at most one server received a quorum of votes; every vote was persisted before the response (Law 5); no voter voted for a log less up to date than its own (Law 4 election restriction); a candidate that lost despite a fresh log lost on votes, not on a freshness guard.
3. Check step-down discipline: on discovering a higher term, the old leader stops appends, commit advancement, and reads in that same instant in the trace. Continued leader actions after a higher term response is an UNSAFE finding.
4. Common findings: `DISRUPTED_BY_STALE_CANDIDATE` (a partitioned server repeatedly raising its term and forcing a healthy leader to step down: liveness bug, fix with pre-vote), `TWO_LEADERS_ONE_TERM` (one-vote-per-term or persist-before-vote violated: safety bug), `STALE_LOG_ELECTED` (election restriction skipped: safety bug, committed entries can be lost).

## Playbook B: Commit index gaps

1. For each server list log entries with `(index, term)`, commit index, and last applied over time. A healthy follower satisfies `lastApplied <= commitIndex <= lastLogIndex` and commit index only covers entries replicated to a quorum (or encompassed by a current-term entry replicated to a quorum).
2. Classify the gap: `APPLY_LAG` (commit index ahead of last applied but advancing: check apply order is strictly by index and application is deterministic), `COMMIT_GAP` (commit index jumps over an index never replicated to a quorum: safety bug), `COMMIT_STALL` (leader cannot advance commit because a quorum is unreachable: STALLED, correct under partition), `INDEX_SKIP` (last applied skips an index: state machine diverged, UNSAFE until the skipped entry is applied in order).
3. Verify log matching at the gap: compare `(index, term)` pairs across logs; same index and term must mean identical prefix. A same-index different-command pair is a log matching violation and the trace must show truncation of the conflicting suffix, not a merge.
4. Cross-check client visibility: an entry must not be reported committed to a client before commit index covers it on the leader and it is persisted on a quorum. Early ack plus a crash is the textbook lost-committed-write execution; name the quorum that supposedly held it.

## Playbook C: Stale leader reads

1. Establish the read path from the trace: log-mediated read, ReadIndex, lease read, or direct volatile read. Direct volatile read from a leader that has not confirmed current-term leadership since its last failed heartbeat is a stale read by construction.
2. For lease reads, demand the written assumptions before accepting any verdict: clock skew bound, lease duration, renewal before expiry with margin greater than the bound, and follower election timeouts consistent with the same bound. Missing or mismatched numbers: verdict is `UNVERIFIED`, not `SAFE`.
3. Reconstruct the two canonical executions: (a) old leader partitioned from followers, new leader elected and commits write W, old leader serves pre-W state; (b) leader paused by GC or scheduling long enough for a new term, then resumes and serves or commits in the old term. Check which mechanism rules out each: term fencing at followers, ReadIndex heartbeat confirmation, or lease expiry before the new leader may commit.
4. Also check read-after-write on the same client through a follower or a removed server, and reads served during joint consensus from a config that is no longer the committed one.

## Playbook D: Membership change mid-election

1. Extract the committed configuration timeline from the log: entry index and term of the joint `(Cold,new)` entry, the final new-config entry, and which servers each server believed were members at each election, vote, and commit decision.
2. During joint consensus require dual quorums: a decision is committed only with a quorum of Cold and a quorum of Cnew. A commit with only one side's quorum, or an election won under a superseded config after the voter had committed the new config, is UNSAFE.
3. For an election racing the change, check freshness first (Law 4) and config second: the winning candidate must hold the committed joint or new entry in its log, voters use the newest committed config in their log, and a candidate campaigning under Cold while Cnew is committed on the voter must be evaluated under Cnew quorum rules (or rejected if not a member).
4. Check removal hygiene: removed servers stop disrupting the cluster after learning of removal (they step down, do not force elections, do not accept appends as members), and new servers are caught up (log replication or snapshot) before they are counted in a quorum that commits or elects.

## Playbook E: Snapshot install races

1. Record for every snapshot event: `lastIncludedIndex`, `lastIncludedTerm`, commit index and last applied before and after install, and whether entries after the snapshot base were retained, truncated, or are still in flight.
2. Legal install: snapshot boundary matches the log at that index (or the suffix is discarded), commit and applied advance to at least the snapshot index, state machine state equals applying the snapshot prefix, and the snapshot was durable before compaction discarded the covered entries.
3. Race findings to name precisely: `STALE_SNAPSHOT_OVERWRITE` (older snapshot installed over newer committed state), `ACK_THEN_DISCARD` (server acked entries that the subsequent install truncated, so a quorum never durably held them), `BOUNDARY_MISMATCH_IGNORED` (retained suffix whose `prevLogIndex` and `prevLogTerm` do not match the snapshot boundary), `SNAPSHOT_WITHOUT_SESSION_STATE` (install loses per-client deduplication records, so retried commands re-execute; Law 6), and `VOTE_FROM_REPLACED_LOG` (server voted using freshness of a log the install then replaced).
4. After any install finding, re-run Playbook B checks: commit index monotonicity, no applied-then-reverted entries, and log matching at the snapshot boundary must all still hold.

## Playbook E2: Paxos ballot traces and dueling proposers

1. Rebuild per acceptor and slot: highest promised ballot, highest-ballot accepted pair (n', v), and the ballot of every Prepare reply and Accept grant, in trace order. Rebuild per proposer: the promise quorum it collected, the accepted values those replies reported, and the value it then proposed.
2. Check the promise discipline: no acceptor accepts below its promise, no acceptor promises two ballots out of order (a promise only ever rises), and every accepted reply was persisted before it was sent (Law 5, Paxos analogue). An accept below a promise is `PROMISE_VIOLATION` and is UNSAFE no matter what value it carried.
3. Check the forced value rule: if any promise reply reported an accepted value, the proposer's Accept value must equal the value at the highest reported ballot. A proposer that proposes its own fresh value after hearing one is `FORCED_VALUE_SKIPPED`, UNSAFE; the repair is in the proposer guard, not in acceptor leniency.
4. Classify stalls separately from safety: two proposers repeatedly outbidding each other with higher ballots and no value ever reaching an accept quorum is `DUELING_PROPOSERS` (`STALLED`, liveness only). It becomes UNSAFE only if some participant breaks a promise, skips the forced value rule, or a learner treats a minority acceptance as chosen.
5. Close by naming the chosen fact and its quorum: value, slot, ballot, and the accept quorum, then show the intersection argument (Law 11) that every later chosen value for that slot must equal it.

## Playbook E3: Replay divergence and linearizability histories

1. Replay check: feed the same committed log prefix, in index order, to a fresh state machine on two servers (or to the recorded snapshots at successive indices). Equal prefixes from equal initial state must produce equal states and equal session tables at every index; a divergence names the first index where states differ and that index alone is the finding (`REPLAY_DIVERGENCE`). Suspects in order: apply order not by index, non-deterministic command execution (wall clock, unordered map iteration, thread scheduling), missing deduplication record, snapshot that does not match its prefix.
2. Snapshot replay spot check: restore a snapshot, apply indices after `lastIncludedIndex` in order, and compare against a server that applied the whole log; session records for commands at or below the snapshot index must be present and must suppress re-execution of retried commands.
3. Linearizability history check (Law 9 formal form): list each completed operation with invocation and response markers; build real-time precedence; search for a sequential ordering respecting precedence and the state machine specification that explains every response. Report either the ordering (history is linearizable under the named completion model) or a minimal refuting subhistory with the exact read, the writes it must and must not see, and their real-time relations. Checkers that only scan for spaced or stale reads are triage aids; they do not replace this ordering argument.
4. Common joint findings: `REPLAY_DIVERGENCE` plus a stale read means the read path and the apply path disagree about committed state; fix application determinism before debating read mechanisms, because no ReadIndex or lease can make a diverged state machine linearizable.

## Procedure F: General invariant-first review session

1. State the fault model in one breath: crash-stop or crash-recovery with durable storage, partitions allowed, messages may reorder, duplicate, and delay arbitrarily, clocks bounded only if a lease claim needs it (state the bound).
2. List persistent state per server and, for each externally visible action (vote, ack, commit report, read response, snapshot install), the persist-before rule that had to fire immediately before it. Missing persist-before on any such action stops the review: UNSAFE.
3. Enumerate the executions to rule out, in order: two leaders in one term; committed entry absent from a later leader (leader completeness); divergent commands at the same index and term (log matching); entry applied out of order, twice, or before commit; retried command re-executed; stale read after a completed write; two disjoint quorums during reconfiguration; snapshot install reverting applied state.
4. For each execution either exhibit the trace that realizes it (UNSAFE, with server, term, index, and action) or name the guard and intersecting quorum that prevents it (SAFE). "Tested" and "has not happened" are not guards.
5. Close with the partition and CAP statement (Law 10): what stalls, what stays safe, which assumption restores liveness, and what happens to minority uncommitted entries on heal. A review that ends without this statement is incomplete.
