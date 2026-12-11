# Layer 3: Exact Build Commands and Verification Scripts (Rust Async)

## Rule: Serialized Cargo Discipline (MANDATORY)
Wrap every cargo invocation in the shared 4-slot build lock, slot index 0 to 3, jobs 4, incremental off, debug zeroed, so parallel agents never thunder one target directory:

```bash
flock -o "$EMBERFAB_LOCK_DIR/cargo-slot-0.lock" env CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 cargo check -p <crate>
```

Order is fixed: `cargo check` first, then clippy with warnings denied, then targeted tests, then Miri and Loom. Never rerun one identical failing command more than 3 times on unchanged source; fix the root cause or stop labeled DRAFT with the last exit code stated.

## Gate Ladder (every step must exit 0)
```bash
flock -o "$EMBERFAB_LOCK_DIR/cargo-slot-0.lock" env CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 cargo check -p <crate>
flock -o "$EMBERFAB_LOCK_DIR/cargo-slot-0.lock" env CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 cargo clippy -p <crate> --all-targets -- -D warnings
flock -o "$EMBERFAB_LOCK_DIR/cargo-slot-0.lock" env CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 cargo test -p <crate>
```

Clippy is a correctness gate here, not style advice: `await_holding_lock`, `await_holding_refcell_ref`, `mutex_integer`, and the `async` lints must stay clean under `-D warnings`. A suppressed lint needs a written justification tied to a reviewed safety argument, never a blanket `allow` to silence a real hold-across-await.

## Miri (UB and aliasing checks)
```bash
flock -o "$EMBERFAB_LOCK_DIR/cargo-slot-0.lock" env CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 cargo +nightly miri test -p <crate>
```
Run Miri on the unsafe-adjacent and shared-state tests. Miri proves memory-model legality for the code it executes; it does not prove scheduling correctness, so a green Miri run never substitutes for Loom or a deterministic race reproduction.

## Loom Model Tests (concurrency primitives)
Gate loom-only models behind `#[cfg(loom)]` and swap `std` synchronization for the loom-checked equivalents in test builds (loom `Mutex`, `RwLock`, `mpsc`, atomics and thread spawn). For `tokio` primitives, model the same protocol with loom primitives or a loom-aware tokio shim where one is available for the pinned dependency set; never claim a plain `tokio::sync` type is exhaustively loom-checked when it was not:

```bash
RUSTFLAGS="--cfg loom" flock -o "$EMBERFAB_LOCK_DIR/cargo-slot-0.lock" env CARGO_BUILD_JOBS=4 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 cargo test -p <crate> --test loom_models
```
Keep each model tiny: 2 to 3 threads or tasks, bounded iterations, one claimed invariant (`sent == received`, counter equals sum, no lost wakeup). Explore the full interleaving space on that small model instead of running a huge stress test that samples interleavings randomly. A loom counterexample is a deterministic schedule: replay it verbatim before changing code.

## Tracing and tokio-console Diagnostics
- Subscriber: `tracing_subscriber::fmt` with `EnvFilter`, e.g. `RUST_LOG=crate=debug,tokio=trace` at runtime only, never baked log filters into shipped defaults.
- Span task lifecycles at spawn, channel send and receive, lock acquisition, and every cancellation point, with stable fields (`task`, `op`, `permit`, `outcome`), never embedding secrets or payloads.
- tokio-console: enable the console subscriber behind an explicit opt-in flag so a hung runtime can be inspected (pending tasks, timers, blocking pools). Record the list of unterminated tasks at shutdown; a task still pending after the shutdown deadline is the bug report, not a mystery.
- Prefer structured `tracing` events over `println!` in producers and consumers; interleaved stdout from many tasks destroys happens-before evidence.

## Deterministic Reproduction Recipes
### Race
1. Replace sleeps with `tokio::sync::Barrier` or `Notify` so both tasks reach the critical interleaving together.
2. Run under loom for exhaustive schedules; in integration tests use `#[tokio::test(start_paused = true)]` so time-based interleavings are controlled, not wall-clock luck.
3. Assert the invariant, not the output order: order legitimately varies, counts and set membership must not.

### Deadlock
1. Capture goroutine-style evidence locally: list pending tasks (tokio-console or `JoinSet` handles not yet resolved), last completed span per lock, and lock acquisition order per task.
2. Reduce to two tasks acquiring the same two locks in opposite orders, then prove the fix by a single global lock order plus a loom or barrier-synchronized test that would have deadlocked before.
3. A test that only passes because it timed out is not a reproduction; the reduced schedule must fail deterministically (test harness timeout counts as the failure signal, stated explicitly).

### Cancellation
1. Drive the future with `tokio::time::timeout` or a `CancellationToken`, and cancel at each `.await` boundary in turn (before send, during send via `reserve`, during receive, mid-transaction).
2. Assert cleanup: permits returned, locks released, partial writes rolled back or completed atomically, child tasks in a `JoinSet` aborted and joined, no detached survivor mutating state after cancellation.
3. Repeat the cancel-at-each-point matrix as separate named tests so the failing boundary is identifiable from the test name alone.

## Ban Scan (must print nothing in production paths)
```bash
grep -rnE 'tokio::spawn\(' crates --include='*.rs' | grep -v '#\[cfg(test)\]'
grep -rnE 'unbounded_channel|std::sync::Mutex' crates --include='*.rs' | grep -v '#\[cfg(test)\]'
grep -rn $'\xe2\x80\x94' crates
wc -l crates/*/src/*.rs | sort -nr | head -5
```
Each grep hit is allowed only with a documented reason in the same module (for example a named, reviewed detached daemon task with supervision, or a `std` mutex provably never held across `.await`). Unexplained hits fail the gate.

## Pre-Commit Exit Checklist
1. `cargo check`, clippy `-D warnings`, and targeted `cargo test` each exit 0 under the flock wrapper; Miri and Loom results recorded for the primitives they cover.
2. Race, deadlock, and cancellation reproducers are deterministic (barriers, paused time, loom schedules), not sleep-based.
3. Ban scan prints nothing unexplained; no lock held across `.await`; no unbounded queue without a stated bound; no detached spawn without supervision.
4. Diff re-read end to end; zero em dashes; files at or under 1,500 LOC; `git status --short` clean; report HEAD SHA, exact commands, and exit codes.
