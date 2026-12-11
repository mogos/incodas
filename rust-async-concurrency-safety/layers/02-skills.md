# Layer 2: Triage Playbooks (Rust Async Concurrency Safety)

## Procedure A: Triage First Pass (MANDATORY)

1. Freeze evidence: exact symptom (hang, panic, memory growth, latency spike, silent loss), executor type and threads, last change to spawning, locking, channels, or select.
2. Classify before fixing: lost wakeup, executor starvation, task leak, unhandled join result, data race versus logical race, and long poll times have disjoint fixes. Raising a channel bound for a lost wakeup hides the defect.
3. Reproduce on demand: minimal poll/wake script, load generator, cancellation drill, or task-count trace. No fix is accepted on a repro only one environment can trigger.
4. Patch one class, re-prove with the repro plus cancellation and shutdown drills, reporting commands and exit codes. Unchanged signature means return to triage with new evidence.

## Procedure B: Lost Wakeups

- Signature: a task never completes and never errors, CPU idle, peers waiting on the same future. Classic missed wakeup: `Pending` returned without a live waker, or the wake fired before registration existed.
- Check registration order: in hand-rolled futures the waker is stored and the source armed before returning `Pending`, on every poll including the first. Test: poll expecting `Pending`, fire the event, poll expecting progress.
- Check wake-before-poll: an event complete before first poll (closed channel, set flag) must be seen at poll time without needing a wake; readiness is a level check, not only a callback.
- Check waker identity: replace the stored waker when `cx.waker()` changes; waking a stale waker wakes nobody relevant.
- Prefer tested primitives (`Notify`, `watch`, executor timers) over hand-rolled wakers. If hand-rolled, test adversarially: wake before poll, during poll, after drop, double wake.
- Fix: correct ordering, re-arm on every `Pending`, level-triggered readiness, named poll-wake-poll regression test.

## Procedure C: Executor Starvation

- Signature: unrelated tasks stall, timers fire late, CPU pegged. A worker, or every worker, is monopolized.
- Find the long pole: measure per-poll durations; the offender is a synchronous stretch between awaits (big computation, blocking call, lock convoy) or a tight loop awaiting a ready branch.
- Biased select spin: a `biased` select whose first branch is always ready loops there forever, starving shutdown too. Bound the drain by count, drop the bias, or make the hot branch await real IO. Distinct from that: an unbiased select starving a ready shutdown token by repeated chance losses under steady load (fix: `biased;`, cancellation branch first); an always-ready work branch in first position under `biased;` starves every later branch, including shutdown.
- Busy loops: awaiting an always-ready future (drained channel poll, `yield_now` cycle) burns a worker with no progress. Await a timer, channel, or IO readiness, or back off. Count iterations during diagnosis to prove the spin.
- Blocking on workers: sync IO, compression, or `sleep` on executor threads. Move to `spawn_blocking` (bounded pool, structured join, `'static + Send` inputs owned by the closure, result joined and panics surfaced; no await inside the blocking closure); verify a fast task completes while a slow task runs. CPU-bound but non-blocking work is chunked with yields or offloaded deliberately, not silently parked on the blocking pool.
- Fix: chunk work between yields, bound biased drains, remove spin paths, offload blocking work. Regression test: hammer task plus latency-sensitive task, sensitive task completes within budget under load.

## Procedure D: Task Leaks

- Signature: task count, memory, or handles climb monotonically; only restart cures it. Spawns outrun joins, or spawned tasks never terminate.
- Attribute live tasks to spawn sites by name; the leak is the site whose live count grows without a matching join count. Detached spawns with dropped handles are suspects first.
- Check termination: retry loops without budget, receivers awaiting a channel whose sender is held by a leaked task (a cycle), tasks parked on a lock held by a dead task. Each needs a timeout, token await, or closure signal.
- Check sender cycles: a task owning the only sender to its own wakeup channel can never see closure. Shutdown must drop senders at the owning scope.
- Fix: spawn into a `JoinSet`/scoped group owned by a supervisor, join and observe, bound retries with backoff and total budget, wire the shutdown token into every long loop. Test: drive load, shut down, task count returns to baseline within drain budget.

## Procedure E: Unhandled JoinHandle Results

- Signature: a feature silently stops, errors vanish, a subsystem degrades after an unseen panic. The task failed and nobody listened.
- Audit every spawn in production: name its join site, error mapping (panic to join error to typed error), and failure policy (restart with budget, degrade, or fail supervisor). Any spawn missing one is a finding.
- Banned shapes: dropping a `JoinHandle` unawaited, `let _ = handle.await` without branching on `Result`, mapping join errors to `Ok(())`, `.detach()` in production. Each turns a loud failure into silent supervision loss.
- Fix shape: a supervisor owns a `JoinSet`, first error cancels siblings (fail-fast) or is collected with the task name (collect-all), and returns one typed error naming the failing task and phase. Test by injecting panicking and erroring children; assert both surface and siblings terminate within budget. Unhandled join-error metric stays zero.

## Procedure F: Data Races Versus Logical Races

- Data race: unsynchronized concurrent access with a write. In safe Rust, `Send`/`Sync` bounds prevent it, so suspect `unsafe` invariant breaks, raw pointer sharing, hand-rolled queues, or `Relaxed` publishing non-atomic data. Remember the split: `Send` is about moving ownership between threads, `Sync` is about sharing `&T` between threads; the correct fix restores the violated bound (owned `Send` data into spawn, `Arc<Mutex<_>>` for shared `Sync` state) and proves the replacement compiles with no new `unsafe`, using ordering (`Acquire`/`Release`) only where atomics publish data.
- Logical race: individually safe tasks interleave into a wrong outcome. Canonical shapes, each split by an await: read-modify-write (both read version 1, one update lost), check-then-act (both see capacity, bound exceeded), commit-then-confirm (state moved, confirmation fails).
- Distinguish by evidence: corruption or panic inside `unsafe` means hunt data races; a wrong-but-well-formed value, lost update, or duplicated effect under concurrency only means hunt logical races at await points. Do not add locks to an unlocated data race, and do not change atomic orderings to fix a logical race.
- Fix: close the gap with one synchronous commit section, reservation before awaiting, CAS loops, or single-writer message ownership; make retries idempotent. Test with a forced bad schedule (barriers or instrumented yields at the await points), not sleeps.

## Procedure G: Long Poll Times

- Signature: tail latency dominated by time inside one poll; timers and peers stall behind it. Too much synchronous work between awaits.
- Measure first: poll-duration histograms per future type, worst polls logged with task name and phase. Usual offenders: large computation, big serialization, lock held through hashing or large copies, accidental quadratic scans.
- Split or offload: chunk work so any synchronous stretch stays under a stated budget (single-digit milliseconds is a sane start; state it, enforce it), awaiting a yield between chunks; move irreducibly blocking stages to `spawn_blocking`.
- Shrink critical sections: copy out under lock, process unlocked, commit briefly (Law 3). Fix: poll-duration metric plus a worst-case-input test asserting p99 poll time in budget while a peer keeps progressing.

## Procedure H: Cancellation and Shutdown Drills (MANDATORY BEFORE DONE)

1. Drop-at-each-await: inject cancellation (timeout, abort, token, losing select branch) at every await point in turn; assert coherent state, released resources, no partial or duplicate effects.
2. Shutdown-under-load: start representative load, fire shutdown, assert intake stops, drain or cancel per policy within budget, all tasks joined, count back to baseline.
3. Backpressure: stall the consumer, drive producers at the stated rate; assert bounded memory, typed overloaded errors or waits, recovery on resume with no loss beyond the stated shed policy.
4. Failure injection: panic a child, error another, close a channel mid-send, overhold a lock; assert typed errors with task context and termination within budget.
5. Report commands actually run, exact exit codes, observed metrics (poll times, task counts, channel depths), and explicit deviations. A drill not run is a drill failed.
