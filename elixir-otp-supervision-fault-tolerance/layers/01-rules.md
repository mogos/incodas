# OTP Supervision and Fault Tolerance Rules

## 1. Let It Crash, With Defensive Boundaries

- Crashing is the recovery mechanism: raise or exit in the failing child, let the supervisor restart it into known-good state. Do not swallow exceptions (`rescue`, `catch`) in a stateful process to keep a possibly corrupt process alive.
- Defensive behaviour belongs at boundaries, before state is mutated: validate input shape, enforce timeouts, bound payload size, and reject work the process cannot safely accept. Once a callback has begun mutating state, prefer failure over a guessed partial repair.
- A caller that cannot tolerate a callee crash must isolate the risk: use a task, a separate worker, or a monitored (not linked) call, and handle the failure explicitly. Never let one tenant's bad input crash the process serving every tenant.

## 2. Supervision Strategy Follows Coupling

- `one_for_one`: default. Siblings are independent; restart only the crashed child. Use it whenever children do not share mutable state or ordering assumptions.
- `one_for_all`: children are only valid as a set (shared derived state, a pipeline whose stages must be consistent). Restarting one forces restarting all; accept the extra cost only when partial restart would serve stale or mismatched state.
- `rest_for_one`: children have a start-order dependency chain (later children depend on earlier ones). A crash restarts that child and every child started after it; earlier, independent children keep running.
- Choose the strategy by asking what stale state a surviving sibling would hold after a peer restarts. If the honest answer is "none", the strategy is `one_for_one`. If in doubt between strategies, extract the coupled children behind their own inner supervisor so the outer tree can stay `one_for_one`.

## 3. Restart Intensity and Backoff Budgets

- Every supervisor has finite `:max_restarts` in `:max_seconds` (intensity and period). Tune them to the cost of a restart: cheap stateless workers tolerate a tighter budget; expensive rehydrating children need a wider period so a slow dependency does not trip the supervisor instantly on every boot. Size the period against legitimate rehydration time first: if one honest boot takes longer than `:max_seconds`, even a small restart count trips the supervisor on normal recovery, and raising only the count (for example 100 restarts in 5 seconds) masks the boot fault while hammering the dependency. Widen the period to the boot cost, keep the count finite and small, and fix the boot path; never set an effectively unbounded budget to make a storm pass.
- When intensity is exceeded the supervisor terminates all children and exits; design the parent to escalate (restart the subtree higher, fail the application clearly, let the release supervisor or orchestrator intervene) rather than silently looping.
- Restarts are not free against downstream dependencies: add backoff with jitter in rehydration and reconnection paths, cap reconnect attempts per window, and never let a restart loop hammer a database, peer, or queue at full rate.
- `:permanent` for essential children, `:transient` for children that should restart only on abnormal exit, `:temporary` for one-shot work (tasks, per-request workers). Misclassifying a child as `:permanent` turns completed work into a zombie respawn.

## 4. GenServer Callback and State Invariants

- `init/1` establishes invariants or fails fast: load config, open owned resources, rehydrate state. Long or fallible startup belongs behind an explicit readiness step, not hidden inside `init` while the supervisor blocks.
- Callbacks return new state only when invariants hold end to end. Validate before mutating; on invalid input, reply with an error or stop with a reason, never store a half-parsed value and hope a later call repairs it.
- `handle_call` must be fast and bounded: no unbounded remote calls, disk scans, or sleeps inside a call. Offload slow work, reply early where the protocol allows, and use timeouts on every nested call.
- Call versus cast discipline: `GenServer.call` is synchronous. The caller blocks up to its timeout (default 5000 ms), an exit from the callee crashes the caller if linked, and every message queued behind a slow call ages in the mailbox while callers time out and retry, compounding load. Use `call` only when the caller needs the reply or the error now, keep the work bounded well under the caller timeout, and pass an explicit timeout on every nested call from inside a callback. `GenServer.cast` is asynchronous and fire-and-forget: no reply, no error, no delivery guarantee the caller can act on. Use `cast` only for notifications whose loss is acceptable or that are idempotently re-derivable; never carry a write acknowledgement, a payment decision, or any result the caller assumes on a cast. For slow work that must report back, reply early from a `handle_call` and push the result later with a monitored task, or make the caller a subscriber to an asynchronous result, never by blocking the call. A wrong-substitution test discriminates the two: replacing a needed `call` with `cast` silently loses the result and any error, while replacing needed throughput work with `call` serialises callers behind one mailbox.
- `handle_info` is a real entry point: unexpected messages terminate the process by default redelivery rules; treat unknown info messages as bugs, not as silence to ignore forever. Log and stop, or handle deliberately. Mailbox hygiene is part of correctness: every message class the process can receive (`{:DOWN, ...}` from monitors, `{:EXIT, ...}` if trapping, `:"ETS-TRANSFER"` if it is an ETS heir, `:timeout`, and any subscribed notifications) needs an explicit clause. A swallow-all `handle_info(_msg, state), do: {:noreply, state}` clause converts dead dependencies and stale notifications into silent, unbounded mailbox growth that looks like load while being garbage. Remove producers of stale messages, bound legitimate queues at the producer, and let unknown messages fail loudly.
- `terminate/2` runs only when trapping exits or on supervisor shutdown: it is best-effort cleanup, never the place durable state is saved for the first time. If state must survive, persist continuously or make it rederivable.
- Timeout discipline: use `handle_info(:timeout, ...)` and call timeouts purposefully. A `GenServer.call` without a timeout from inside another callback creates invisible coupling and deadlock risk.

## 5. Links Versus Monitors, Trapping Exits

- `start_link` links caller and callee: an abnormal exit kills both and propagates up the spawn chain. Links are for supervisors owning children and for processes that truly share fate.
- `Process.monitor/1` is one-way notification: the watcher survives and receives `{:DOWN, ref, :process, pid, reason}`. Use monitors when the watcher must clean up or react without dying (registries of interest, worker pools, waiting on a task result).
- Trap exits (`Process.flag(:trap_exit, true)`) only deliberately: supervisors do, and processes that must translate child exits, do graceful shutdown, or distinguish `:normal` from abnormal linked exits. Trapping without handling every exit class turns crashes into silent mailbox growth.
- Never trap exits in a leaf worker merely to survive its dependencies; if the worker must outlive a callee, do not link, use a monitor, and code the `DOWN` path.

## 6. Naming: Registry and PartitionSupervisor

- Prefer `{:via, Registry, {registry, key}}` naming for processes addressed by key: lookup is local, race-free via the registry, and the name dies with the process. Avoid global atom creation from user input (`String.to_atom/1` on external data) which leaks atoms permanently.
- Use `Registry` with `:unique` keys for singleton-per-key workers (one session, one tenant worker) and `:duplicate` keys for subscribers to a key. Register termination guarantees: the registry removes entries on process death without manual bookkeeping.
- Use `PartitionSupervisor` when a named service must shard by key across schedulers (registries, ETS-backed lookups, per-key `GenServer` routing). Partition count should track scheduler count; sharding also removes a single-process routing bottleneck.
- A bare registered name is a singleton: document who may crash it, what its mailbox costs when busy, and why partitioning or replication was rejected.
- Child spec discipline: every child declares a unique `id` (unique among siblings; a module child spec defaults `id` to the module, which collides when one module runs legitimately reused workers), a restart type (`:permanent`, `:transient`, `:temporary`), and a `:shutdown` budget matched to cleanup work. Mirror production specs in tests so duplicate-id `already_started` faults and wrong restart types surface in CI. Dynamic children from `DynamicSupervisor` need the same spec template; a bare `start_link` from a request handler has no restart, no bound, and no shutdown.

## 7. ETS Ownership: Heir or Supervised Tables

- An ETS table dies with its owner. Either give the table a dedicated supervised owner process whose only job is holding tables, or name an `heir` that receives ownership on transfer.
- If an heir is used: set `:heir` at creation, handle the `:'ETS-TRANSFER'` message in the heir, and make the heir a supervisor child that rebuilds or takes over without a window where lookups crash. Heir and owner must agree on read/write concurrency (`:read_concurrency`, `:write_concurrency`) before the transfer, not after.
- Public tables (`:public`) let any process write; `:protected` is the safer default when only the owner writes and others read. Choose deliberately and record the choice.
- Table loss on owner crash is data loss unless the owner is supervised and rebuilds from source: decide per table whether it is a cache (loss acceptable, rebuild lazily), a derived index (rebuild eagerly at startup), or state that must never live only in ETS.

## 8. Bounded DynamicSupervisor Children

- Every `DynamicSupervisor` gets a hard bound: `:max_children` (and `:max_intensity` where relevant) sized to the resource it consumes (sockets, memory, downstream connections). Unbounded means the effective limit is node memory exhaustion or the downstream dependency's patience, whichever fails first.
- When at capacity, shedding must be explicit: reject with a backpressure error, queue with a bound, or spill to a slower path. Silently starting children past the bound is not elasticity.
- Children started dynamically still need a restart type, shutdown timeout, and a supervision path (`start_child` through the supervisor, templates via child specs). Processes spawned with bare `Task.async` outside a supervisor have no restart and no bound unless coded by hand.
- Reap idle children: per-session workers need idle timeouts and termination, or the bound fills with zombies and new work is refused.

## 9. Graceful Shutdown Timeouts

- Set `:shutdown` per child to the real cleanup budget: flush a bounded buffer, close a listener, finish an in-flight write. Default 5000 ms is a guess; stateful writers often need more, cheap workers need less so deploys do not stall.
- Shutdown runs in reverse start order under a supervisor: dependants stop before their dependencies. Code `terminate/2` to be idempotent and fast, and never perform unbounded network waits during shutdown; the supervisor escalates to `:brutal_kill` after the timeout.
- During application stop, stop accepting new work first (listener, queue consumer) and drain second. A process killed mid-write is worse than a process gracefully closed.

## 10. Backpressure for Queues and GenStage Pipelines

- A `GenServer` mailbox is an unbounded queue by default: assume any producer can outrun any consumer and put the bound where the producer is, with a defined shed or block behaviour.
- In `GenStage` pipelines, demand is the backpressure signal: consumers ask for exactly what they can process (`demand` events, `max_demand`, `min_demand`), producers (Broadway, Flow, a queue-backed producer) must only fetch ahead by the outstanding demand. Raising `max_demand` to hide slowness converts backpressure into mailbox and memory growth.
- Bound intermediate buffers (`:buffer_size`, queue `max`), measure depth in telemetry, and drop or dead-letter at the bound with a counter. An operator must be able to see shedding happen.

## 11. Telemetry Events

- Emit `:telemetry` events (or use `telemetry` spans for calls) at supervision and boundary points: child start and restart, supervisor intensity trips, call timeouts, queue depth, dropped shed work, ETS rebuilds, and partition skew.
- Details attached to events must be low-cardinality ids (child id, service name), never raw user payloads or unbounded keys, or metrics explode and leak data.
- A restart storm, a growing mailbox, or a saturated `DynamicSupervisor` must be visible from metrics alone, without reading per-process logs.

## 12. Release and Upgrade Discipline

- Ship as an OTP release (`mix release`) with a supervision tree that boots deterministically from configured environment; configuration read at boot must be validated before supervised children depend on it.
- Hot upgrades (`appup`, `:code_change`) are optional and risky: if used, every stateful callback implements `code_change/3` transforming old state explicitly, and the upgrade is tested in staging. Retiring this in favour of rolling restarts is acceptable when state is rederivable; silently assuming in-place upgrade works is not.
- Rollouts must respect restart budgets: restarting all children at once on every node during a deploy looks identical to a crash storm. Stagger, version, and guarantee the previous release's data remains readable by the new release (or the reverse) during the window.

## 13. No Singleton Bottlenecks, No Split-Brain Assumptions

- A single named `GenServer` routing all traffic, holding all sessions, or serialising all writes is a throughput ceiling and a single fault domain. Partition by key (`PartitionSupervisor`, sharded registries), pool stateless work, or shard writes before the singleton becomes load-bearing.
- Clustering: peer discovery, automatic connection, and conflict resolution are explicit design choices. Assume partitions happen; decide whether the system favours availability with divergence or consistency with refusal, per datum, and document what heals and what is lost on merge.
- Never assume a globally unique name across a cluster is safe by default: `Registry` is node-local unless a distributed registry is deliberately chosen, and the same name on two nodes is two different processes.
- Global registration (`:global`) serialises through a single lock service and has partition semantics that must be understood before use for leader election or singleton enforcement; prefer a store or consensus-backed lock with explicit fencing when correctness matters.

## 14. Hard Bans

- No `String.to_atom/1` or equivalent on user-controlled input.
- No unbounded `DynamicSupervisor`, queue, retry loop, or `Task.async` fan-out.
- No rescue-all in stateful callbacks that continues with possibly corrupt state.
- No linked call to a fallible dependency from inside a callback without a timeout and a failure path.
- No ETS table whose owner, heir, rebuild source, and loss semantics are undocumented.
- No global-name or cluster-wide assumption stated without its partition and merge semantics.
- **Zero Em Dashes (FEN-057):** Never emit U+2014 em dashes in any output; use commas, colons, parentheses, or periods.
