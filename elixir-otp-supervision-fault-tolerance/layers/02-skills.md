# OTP Fault-Tolerance Skills: Diagnose, Contain, Recover

## 1. Diagnose Restart Storms

- Confirm the storm before tuning anything: read the supervisor log lines (`child terminated`, restart reports) and telemetry for restart counts per child id. A storm is restarts per unit time for the same child, not a single crash.
- Find why the restarted child crashes again immediately: the fault is usually in `init/1` (bad config, dependency down, missing table, failed registration conflict) or in state rehydrated identically each boot. Fix the boot path; raising `:max_restarts` only delays the intensity trip.
- Check downstream amplification: reconnect and rehydration loops with no backoff or jitter turn one dependency outage into a self-inflicted denial of service. Add capped exponential backoff with jitter, stagger reconnects, and trip a circuit breaker after N consecutive boot failures.
- Verify the restart type and strategy are not the storm's engine: `:permanent` on a one-shot child, or `one_for_all` where siblings are independent, manufactures restarts. Correct the classification before raising budgets.
- If intensity trips, read the escalation: the supervisor terminated all children and exited. Treat that as the design working; fix the repeated root cause and check the parent supervisor's behaviour instead of suppressing the trip.

## 2. Diagnose Cascading Crashes

- Map the blast radius from the first crash: which processes were linked, which supervisors restarted which subtrees, and which shared resources (named singleton, ETS owner, single connection holder) every victim depended on.
- Look for hidden coupling: a shared singleton `GenServer` crashing kills or stalls every caller blocked in `handle_call` on it; a shared ETS owner dying takes the table and every reader; `one_for_all` on independent children imports a crash into healthy processes.
- Break the cascade at the boundary: monitor instead of link for observers, isolate tenants or keys into separate supervised workers, give shared tables a dedicated owner, and move coupled children under their own inner supervisor so the outer tree stays `one_for_one`.
- Reproduce with a targeted kill: terminate the suspected shared process in a test or staging environment and observe exactly which processes restart, stall, or lose data. The observed blast radius, not the diagram, is the evidence.

## 3. Diagnose Mailbox Buildup

- Identify the hot mailbox: inspect per-process message queue length (observer, `:sys.get_state/1` tooling, telemetry samples) and sort processes by queue length. One deep mailbox with a busy consumer is a backpressure failure; many deep mailboxes usually mean a shared producer is flooding.
- Classify the messages before acting: legitimate queued work means the consumer is slower than producers (add capacity, partition by key, shed load); stale or duplicated messages mean a retry or broadcast bug; unhandled `info` messages mean trapping exits or `DOWN` handling is missing and messages accumulate as garbage.
- Fix at the producer: bound the queue, apply `GenStage` demand correctly (`max_demand`/`min_demand`, no demand beyond capacity), batch or coalesce if only the latest value matters, and shed with a counter when the bound is hit. Restarting the consumer drains its mailbox once and teaches nothing.
- Audit message classes against clauses: list every message the process can receive (monitors `{:DOWN, ...}`, trapped exits, `:"ETS-TRANSFER"` if heir, subscription notifications, `handle_info(:timeout)` timers) and confirm each has a deliberate clause. A wildcard swallow clause is the classic discriminator: with it, a dead dependency's `DOWN` or a stale duplicate notification never surfaces and queue length climbs while the process looks healthy. Replace the wildcard with handling or a loud stop, and fix the producer emitting stale traffic.
- Audit call versus cast on the hot path: calls queued behind slow work time out and retry, so count call timeouts separately from mailbox depth; casts carrying assumed results show up as missing side effects, not errors. Move assumed results to a bounded `call` or an explicit async result channel, and move throughput notifications to `cast` only when loss is provably acceptable.
- Mind the call path: synchronous calls queued behind a slow `handle_call` time out at the caller while the work still executes later, compounding load. Shorten calls, move slow work out, and give callers a fast rejection when depth exceeds a threshold.

## 4. Diagnose ETS Data Loss on Owner Crash

- Confirm ownership: identify which process owns each table (`:ets.info(table, :owner)`) and whether an `:heir` was configured. If the owner is a worker that can crash for its own reasons, the table's lifetime was never actually designed.
- Decide the table's class from evidence: a cache loses entries and rebuilds lazily (acceptable, but expect a cold-cache thundering herd on rebuild); a derived index must be rebuilt eagerly in the owner's `init/1` before readiness; authoritative state stored only in ETS is a defect, move it to durable storage or make it continuously rederivable.
- Apply the fix: dedicated supervised table-owner process, or an heir that is itself supervised and handles `:'ETS-TRANSFER'` by taking ownership, signalling readiness, and only then serving traffic. Verify read/write concurrency modes match the new owner's access pattern under the transfer.
- Test the loss: kill the owner in staging and verify lookups degrade as designed (error, rebuild, or transparent heir takeover) rather than crashing readers with `ArgumentError` on a dead table.

## 5. Diagnose Thundering-Herd Rejoins

- Recognise the signature: many processes restart, reconnect, or re-subscribe simultaneously after a node restart, supervisor trip, or partition heal, and a shared dependency saturates in the first seconds.
- Sources to check: reconnect loops with identical timers, cache rebuilds hitting one store, `Registry` re-registrations colliding, and cluster peers all connecting to every node at boot with no staggering.
- Spread the herd: jittered backoff on every reconnect and retry, staggered startup order in the tree (essential children first, warmers later), request coalescing for cache rebuilds (one process rebuilds, others wait on its result), and admission control at the dependency (bounded concurrent rehydrations).
- In clusters, make rejoin explicit: bounded simultaneous peer connections, gradual membership application, and a defined merge rule per datum so partition heals do not replay the same conflicts at full rate.

## 6. Contain and Recover: Standing Procedure

1. Stabilise: stop the amplification first (shed load, pause reconnects, trip the breaker). Diagnosis under a live storm produces misleading samples.
2. Isolate: identify the smallest supervisor subtree that owns the fault and restart or stop only that subtree. Prefer `Supervisor.restart_child/2` or a targeted subtree restart over restarting the application.
3. Read evidence in order: first crash reason and stacktrace, supervisor reports, restart counts and intensity, mailbox depths, ETS ownership, registration conflicts (`{:error, {:already_started, _}}` on restart usually means the old process or a name holder still lives).
4. Patch the root cause in the boot, boundary, or structure (strategy, restart type, bound, owner, naming), not the budget that merely hid it. Check shutdown budgets too: a `:shutdown` timeout shorter than real flush or listener-drain work turns every deploy into a `:brutal_kill` mid-write, while an unbounded shutdown stalls deploys; size it to measured cleanup and verify `terminate/2` is idempotent. Re-run the kill test that reproduced the fault.
5. Verify recovery: child reaches readiness, state invariants hold after restart (spot-check rehydrated data against the source), restarts stop, queues drain, telemetry shows the event and its resolution. Report commands run, exit codes, and any deviations explicitly.
