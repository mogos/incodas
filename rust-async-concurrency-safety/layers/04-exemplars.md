# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (Rust Async)

## Exemplar 1: Lock Held Across Await
WRONG:
```rust
let mut state = shared.lock().await; // tokio Mutex, or worse std MutexGuard
let row = db.fetch(key).await;       // guard held across the await point
state.insert(key, row);
```
Walkthrough: every other task needing the lock stalls behind the database round trip, head-of-line blocking one slow query into a global convoy, and a std guard held across `.await` can also deadlock a single-threaded runtime outright. If the awaited work panics or is cancelled, the guard drops late and the lock ordering becomes invisible in traces.
RIGHT:
```rust
let row = db.fetch(key).await;       // await first, lock second
{
    let mut state = shared.lock().await;
    state.insert(key, row);          // short critical section, no await inside
}                                    // guard dropped before any further await
```
Rule: never hold any guard, lock, or borrow across an `.await` unless the type is designed for it and the hold is the documented protocol. Copy or clone the small value out, drop the guard, await, then re-acquire.

## Exemplar 2: Unbounded Channel (No Backpressure)
WRONG:
```rust
let (tx, mut rx) = tokio::sync::mpsc::unbounded_channel::<Job>();
for job in source { let _ = tx.send(job); } // fast producer, unbounded growth
```
Walkthrough: a producer faster than the consumer grows memory without limit; there is no signal to slow down, shed load, or fail, so a downstream stall becomes an OOM instead of backpressure. Errors from a closed receiver are also easy to swallow with `let _ =`.
RIGHT:
```rust
let (tx, mut rx) = tokio::sync::mpsc::channel::<Job>(64);
tx.reserve().await.map_err(|_| Diag::closed())?; // permit first, then fill
```
Rule: channels are bounded by default; the bound is a chosen number with a reason (burst size the consumer can drain within its deadline). `reserve().await` waits for capacity before constructing the value, so cancellation while waiting reserves nothing and loses nothing.

## Exemplar 3: Detached Spawn vs Structured Concurrency
WRONG:
```rust
tokio::spawn(async move { worker.run().await }); // handle dropped
```
Walkthrough: the task is detached: its panic, error, and completion are invisible, it can outlive the scope that owns the state it mutates, and shutdown cannot join or abort it deterministically. Failures vanish and leaked tasks keep consuming permits after their owner believes they stopped.
RIGHT:
```rust
let mut set: JoinSet<Result<_, Diag>> = JoinSet::new();
set.spawn(async move { worker.run().await });
while let Some(res) = set.join_next().await {
    let out = res.map_err(|e| Diag::task_panicked(e))??; // panics surface here
    record(out)?;
}
```
Rule: every spawn has an owner. Use `JoinSet` (or a scoped task group, where the scope joins all children before returning) so completion, panic, and error propagate to a single joining point, and `set.abort_all()` plus a final join drains children on cancellation. A plain `tokio::spawn` capture must be owned `'static + Send` data; borrowed state belongs in a scoped construct whose join point precedes the borrow's end.

## Exemplar 4: Unfair Shutdown Select
WRONG:
```rust
tokio::select! {
    item = rx.recv() => handle(item),
    _ = token.cancelled() => break,
}
```
Walkthrough: `select!` picks randomly among ready branches, so under steady load the work branch keeps winning and shutdown is starved indefinitely; the task never observes cancellation while messages keep arriving.
RIGHT:
```rust
tokio::select! {
    biased;
    _ = token.cancelled() => break,
    maybe = rx.recv() => { let Some(item) = maybe else { break }; handle(item); }
}
```
Rule: shutdown and cancellation branches go first under `biased;` so they win whenever ready. Also handle channel closure (`None`) explicitly instead of looping forever on a dead receiver.

## Exemplar 5: Cancellation Safety at a Send/Take Boundary
WRONG:
```rust
tokio::select! {
    _ = timeout(remaining, tx.send(value)) => return Err(Diag::timeout()),
    _ = token.cancelled() => return Err(Diag::cancelled()),
}
```
Walkthrough: if the timeout or cancellation branch wins after `send` has already enqueued the value, the caller believes delivery failed while the receiver still got it (or the reverse), corrupting exactly-once accounting. A send future dropped mid-poll must leave an outcome the caller can reason about.
RIGHT:
```rust
let permit = tokio::select! {
    biased;
    _ = token.cancelled() => return Err(Diag::cancelled()),
    p = tx.reserve() => p.map_err(|_| Diag::closed())?,
};
permit.send(value); // infallible once the permit is held
```
Rule: do the fallible, cancellable step first (`reserve`), the locally infallible step second, and treat each `.await` as a point where the future may be dropped with no cleanup unless you wrote a drop guard.

## Exemplar 6: !Send State and Starvation Hygiene
WRONG: `Rc`/`RefCell` state captured by a task later spawned on a multi-thread runtime (compile error at best, forced `unsafe` workaround at worst), and a tight compute loop with no yield point starving every task sharing the worker.
RIGHT: shared mutable state uses `Arc<Mutex<_>>`/`Arc<RwLock<_>>` with short sections, or stays on a `current_thread` runtime by explicit design; CPU-heavy or blocking work goes to `spawn_blocking`, and long loops poll a cancellation token and `tokio::task::yield_now().await` cooperatively. Never silence a `!Send` error with `unsafe impl Send`; change the ownership.

## Case Walkthroughs (brief)
- Case A, the convoy: lock-across-await (Exemplar 1) showed p99 latency tracking the slowest database call; fixing the hold dropped contention to microseconds per acquire because the critical section became a hash insert.
- Case B, the silent leak: a detached worker (Exemplar 3) kept writing after its parent returned an error; moving to `JoinSet` made the first child panic abort and join the rest, turning a phantom mutation into a named diagnostic.
- Case C, the immortal server: an unbiased `select!` (Exemplar 4) let a busy receiver ignore shutdown for minutes; `biased;` with cancellation first made shutdown deterministic and testable with a pre-cancelled token.
- Case D, the double count: cancel-after-send (Exemplar 5) credited a job that the caller had already retried; reserving the permit first made timeout mean provably-not-enqueued.

## Summary JSON Shape (keys are the contract, values are one line each)
WRONG: prose claiming the code is "async-safe" with no checkable invariants.
RIGHT:
```json
{"lock_rule": "no guard held across await; short critical sections", "channel_rule": "bounded mpsc with reserve backpressure", "spawn_rule": "JoinSet structured concurrency, no detached spawn", "shutdown_rule": "biased select, cancellation branch first"}
```

## 5-Line Pre-Flight Invariant Anchor (check before emitting output)
1. No `MutexGuard`, `RwLock` guard, or `RefCell` borrow is alive across any `.await`; critical sections are short and await-free.
2. Every channel is bounded with a stated capacity and `reserve().await` backpressure; no unbounded queue can grow memory silently.
3. Every spawned task is owned by a `JoinSet` or equivalent scope that propagates panic, error, and cancellation; zero detached spawns.
4. `select!` shutdown branches are `biased;` and first; cancellation at each await boundary leaves permits, locks, and partial writes in a stated clean state.
5. Verification is mechanical and deterministic: flock-wrapped `cargo check`, clippy `-D warnings`, `cargo test`, Miri for UB, Loom for primitive interleavings, barrier or paused-time reproducers for race, deadlock, and cancellation; zero em dashes; clean tree reported with exact exit codes.
