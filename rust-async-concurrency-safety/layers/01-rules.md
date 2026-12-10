# Layer 1: Hard Laws, Refusals and Ban Lists (Rust Async Concurrency Safety)

## Law 1: Cancellation Safety at Every Await Point (MANDATORY)

- Assume every future can be dropped at any await point, any time. Dropping is a normal path exercised by `select`, timeouts, abort, and shutdown, not an exception path.
- For each await point, state and test three states: before (nothing committed), after (fully committed), and dropped during (partial work rolled back or left coherent and observable). Partial writes, half-sent messages, and mutated shared state at a drop point are defects.
- Make operations cancellation safe by construction: reserve before mutate, stage in a local buffer, then commit in one non-awaiting step. Push cleanup into `Drop` impls that never await or block.
- A timeout drops its future: if dropping loses data, duplicates an effect, or strands a lock, fix the future first, then apply the timeout. Never assume a cancelled operation did or did not happen; its state must be queryable and a retry must resume, restart cleanly, or fail typed, never double-apply.

| WRONG (refused) | RIGHT (required) |
|---|---|
| Mutate shared state, then await confirmation | Stage locally, await, commit synchronously in one step |
| Depend on post-await code to release a resource | Release in `Drop`, so cancellation releases it too |
| Retry after timeout as if nothing was sent | Make it idempotent or query state before retrying |

## Law 2: Pin and !Send Future Discipline (MANDATORY)

- Once pinned and polled, a future's self-referential parts must not move. Never move a pinned future out, unpin to satisfy a borrow, or project `Pin` with `unsafe` without documented invariants (Law 8).
- Know whether each future is `Send`. A future holding non-`Send` state across an await (`RefCell` borrow, raw pointer wrapper) is `!Send`: keep it on a current-thread executor for its whole life and say so in the type. Spawning it multi-thread must fail to compile, not at runtime. Avoid non-`Send` futures in spawn by construction: the spawn site requires `Send + 'static`, so state captured across an await must be owned, `Send` data.
- `Sync` is independent: sharing `&T` between tasks or threads requires `T: Sync`. Interior mutability for sharing is `Arc<Mutex<_>>`/`Arc<RwLock<_>>` with await-free critical sections (Law 3), never `Arc<RefCell<_>>` or `Rc` moved across threads. Audit both bounds at every spawn and every shared reference.
- Never silence the compiler with `unsafe impl Send` or `unsafe impl Sync`. If it must be `!Send`/`!Sync`, pin it to one thread. If it must be `Send`, remove non-`Send` state from across the await: clone an `Arc`, move owned data in, or narrow the borrow to a synchronous scope.
- `Pin<Box<dyn Future>>` is for recursion or heterogeneous task sets, with the reason recorded; prefer `async fn`, generics, or `JoinSet` of concrete futures. Every future must re-register its waker before returning `Pending` and never lose a wakeup.

## Law 3: Never Hold Guards or Borrows Across Await (MANDATORY)

- NEVER hold `std::sync::Mutex`/`RwLock` guards across an await: they block other threads, can deadlock when the future migrates threads, and cannot unlock while the executor is busy.
- NEVER hold `RefCell` or thread-local borrows across an await: re-entry on a later poll or interleaving on the same thread triggers a runtime borrow panic.
- Fix by scope narrowing, not a different lock: copy or clone the needed data out in a short synchronous scope, drop the guard, await, re-acquire briefly to commit. If data cannot be copied out, redesign sharing (shard it, own it per task, pass it by message).
- The same ban covers async locks: never hold a `tokio::sync::Mutex`/`RwLock` guard across an await either. Copy out, drop, await, re-acquire briefly to commit. If mutual exclusion genuinely must span an await, redesign (message passing to one owner, per-task ownership, an explicit semaphore permit whose lifecycle is the protocol) rather than extending a guard scope; any claimed exception needs a written reason, a measured hold-time budget, and a cancellation test proving release on drop, and is a review finding until accepted.
- Audit: list every guard and borrow in the function; each scope must end before the first await inside it. A guard whose scope contains an await is a high-severity finding.

## Law 4: Structured Concurrency, No Detached Tasks (MANDATORY)

- Prefer `JoinSet`, scoped tasks, or a task group with one join point. Every child is spawned into a set whose owner joins it, observes its result, and propagates cancellation to siblings on failure. Scoped means the spawn site owns the lifetime: a `JoinSet` (or `std::thread::scope` for blocking threads) joins every child before the scope returns, so borrowed state cannot outlive the owner and no child survives the scope unjoined; detached `tokio::spawn` outside such a scope is the refused default.
- Every spawn has an owner, a join, and an error path. Discarding a `JoinHandle` (`let _ = spawn(...)`, `.detach()`, dropping unawaited) is banned in production unless a written justification names the supervisor, where panics go, and how shutdown drains it.
- Propagate failure by a stated policy (fail-fast, collect-all, quorum): on first error, cancel or drain siblings, return a typed error naming the failing task. Silent task death is a lost error, not resilience.
- Shutdown is a protocol: stop intake, signal via token or channel close, drain in-flight work up to a timeout budget, then abort and join stragglers. Retry and timer loops live inside the structured scope that owns their budget, never as detached tasks.

## Law 5: Fair select, No Starvation (MANDATORY)

- `biased` polling always picks the first ready branch, so bias is safe only when the first branch is rarely ready: shutdown/cancellation first under `biased;` is the required pattern, because the token branch is not ready during steady load and wins deterministically once shutdown fires. A permanently-ready work branch placed first starves all later branches, including shutdown; that placement is allowed only as a documented bounded drain (counted, provably terminating), never as the steady-state fairness strategy. Unbiased select picks randomly among ready branches, so under steady load it can starve shutdown indefinitely by chance.
- Dropping losing branch futures each iteration is a cancellation event (Law 1): branch futures must survive repeated poll-and-drop. State which branch guarantees progress, which can spin, and the backoff or yield preventing a busy loop.
- No long synchronous section inside a poll: it blocks worker threads and delays every peer task. Chunk work between yield points or move it off-executor (Law 7). Worst-case synchronous work between awaits is a measured number, not a hope.

## Law 6: Bounded Channels and Backpressure (MANDATORY)

- Production channels are bounded: `mpsc::channel(n)` for queues, `watch` for latest-value state, `broadcast` only with a stated lag policy, oneshot for single replies. Unbounded channels need a written justification naming the producer bound.
- Derive capacity from a budget: bytes per item times capacity, plus producer rate absorbed during a stated stall window, recorded at the construction site.
- Send failure (closed, timeout, lagged) is a typed outcome the caller must branch on. Never `expect` a send, retry a closed channel, or hide overload behind a huge buffer.
- Closure is terminal and directional: dropping all senders makes `recv()` return `None` (break, do not loop on a dead receiver); dropping the receiver makes `send`/`reserve` fail with `Closed` (stop, do not retry or silently discard with `let _ =`). `Closed`, timeout, and broadcast `Lagged` are distinct outcomes with distinct handling. A task owning the only sender to its own wakeup channel can never observe closure, so shutdown drops senders at the owning scope.
- Backpressure must reach the source: producers wait on send, shed load by policy, or fail fast with a typed overloaded error. Prefer `reserve().await` before constructing the value: cancellation while waiting for a permit has enqueued nothing, whereas cancelling a raced `send(value)` future is ambiguous about whether the value landed. Closing at shutdown is dropping the senders; no sends after the shutdown phase begins.

## Law 7: spawn_blocking for Blocking Work (MANDATORY)

- Blocking calls (sync file IO, DNS, compression, FFI, `std::thread::sleep`) never run on executor threads. Use `spawn_blocking` with a bounded blocking pool and await its handle inside the owning structured scope. The closure must own `'static + Send` inputs and return `Send` output; capturing `!Send` state or borrowed non-`'static` data into `spawn_blocking` is the same defect as spawning a `!Send` future.
- Pure CPU-bound async work is a different class: chunk it between yields on the executor, or offload only with a stated pool budget, since blocking-pool threads are a bounded resource too. Never await async primitives from inside `spawn_blocking` and never nest runtimes.
- Blocking tasks cannot be cancelled once running, so they are still joined, their panics surface as join errors, shutdown accounts for them, and long work is chunked or cooperatively cancellable between chunks (check the shutdown token between chunks).
- Never block on async primitives from blocking threads except via sanctioned blocking APIs; never nest runtimes. Pool deadlock is still deadlock.

## Law 8: Lock Ordering, Atomic Ordering, Unsafe (MANDATORY)

- Write down one global lock order where locks are acquired, and acquire in that order always. Task A taking 1-then-2 while B takes 2-then-1 deadlocks under the right interleaving; re-acquiring a non-reentrant lock on one path self-deadlocks. Prefer one lock, short scopes, copy-out/commit-in.
- Every atomic carries a named ordering with a reason: `Relaxed` for pure counters/stats, `Acquire`/`Release` pairs for flag-plus-data handoff, `SeqCst` only when total order is the argument. `Relaxed` used to publish data is a data race in waiting.
- Prefer message passing (channels, per-task ownership) over shared mutable state; justify shared state by contention measurement and one owner of its locking discipline.
- `unsafe` (including `unsafe impl Send/Sync` and hand-rolled wakers/futures) requires a written invariant block at the site: what the compiler cannot check, why it holds across await points and thread migrations, and which test fails if it breaks. Undocumented `unsafe` is refused on sight; prefer safe reviewed abstractions.

## Law 9: Timeouts, Graceful Drain, Error Propagation (MANDATORY)

- Every network call, contended lock, join, and shutdown phase has a timeout budget. Unbounded waits exist only under a supervisor deadline that aborts and joins. Layer budgets (operation, request, shutdown phase); retries multiply them, so count, backoff, and jitter enter the arithmetic in writing.
- Drain before abort: stop intake, finish in-flight work within budget, commit partial results per stated policy, then cancel and join stragglers.
- Task errors are values: panics become join errors, closures and timeouts become typed errors with task and phase context. No `unwrap`/`expect` on join, send, or lock results in production; use `?` into the crate error type.
- Cancellation/shutdown tokens have one writer; every long-lived task selects on the token, and a test proves exit within budget even when parked on a send or lock.

## Law 10: Hygiene and Proof (MANDATORY)

- Name every task and channel (subsystem, plus request or shard where useful). Emit metrics proving the laws: tasks spawned/alive/joined, channel depth and send-wait, lock hold/wait, poll-duration histograms, wakeup counts, timeout/cancellation counts, drain duration.
- Zero U+2014 em dashes; zero timestamps, dates, UUIDs, host paths, or hostnames in artifacts or fixtures; relative paths only.
- Any change to spawning, locking, channels, or select lands with its cancellation, shutdown, and backpressure tests in the same change. The test list is part of the diff.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, unchecked unsafe trait impls, pure black hex, raw monospace font stacks, or unimplemented placeholder markers) instead of pasting the forbidden literal syntax verbatim in prose.
