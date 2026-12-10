# Gateway Resilience Laws

## 1. Propagated Deadlines and Bounded Timeout Budgets

- Every request carries an absolute deadline propagated across client, gateway, and every downstream hop. Each hop subtracts elapsed time and its own processing reserve; work that cannot finish before the deadline is abandoned early, not executed late.
- Every call has explicit connect, read, and total timeouts. The sum of per-hop budgets must fit inside the end-to-end deadline with margin for gateway processing, retries, and failover. A missing timeout is a defect, not a default.
- Deadlines shrink monotonically downstream. Never reset the clock at a hop, never let a retry restart the original budget, and never start downstream work when the remaining budget is below its minimum viable slice.
- When a deadline expires, cancel in-flight work where the protocol allows, stop queued work, and emit a timeout classification distinct from downstream rejection in metrics.

## 2. Idempotent Retries Only, With Jitter and a Retry Budget

- Retry only idempotent operations, or non-idempotent operations protected by an idempotency key with server-side deduplication. All other failures fail closed to the caller.
- Retry only transient classes: connection reset before dispatch, throttling responses, and retryable availability errors. Never retry validation errors, authorization errors, or deterministic business rejections.
- Back off exponentially with full jitter between attempts, cap each delay, and bound total attempts and total retry time by the remaining deadline. Full jitter means each delay is drawn uniformly between zero and the capped exponential value, so independent clients decorrelate; equal jitter (half fixed, half random) is acceptable only when a minimum spacing must be guaranteed. Never retry immediately on a throttle or overload signal: honor `Retry-After` when present, then apply jitter on top, never instead of it.
- Enforce a token-bucket retry budget per route and downstream (for example, retries capped at a small fixed fraction of successful requests over a rolling window). When the budget is exhausted, retries stop even if attempts remain.
- Retry storms are forbidden: no synchronized retries, no retrying on overload signals without backoff, no cascading retries where each hop multiplies attempts. Total amplification across the chain must be budgeted as a product, not assumed away.

## 3. Circuit Breakers, Bulkheads, and Concurrency Isolation

- Every downstream dependency sits behind a circuit breaker with explicit failure-rate and slow-call thresholds, a minimum request volume, an open dwell time, and half-open probes that close gradually. Breaker state is per dependency and per route class, never global.
- Isolate each dependency, tenant class, and traffic class in its own bulkhead: separate connection pools, concurrency permits, and queues with hard caps. A saturated pool blocks only its own class.
- Size pools from downstream capacity and measured latency, not from gateway thread count. Excess demand waits in a bounded queue or is rejected fast; it never borrows capacity from another bulkhead silently.

## 4. Backpressure and Load Shedding

- Apply backpressure at the edge first: bounded queues everywhere, admission control based on concurrency, queue wait, and downstream saturation signals. Queueing delay counts against the request deadline.
- Load shedding is tiered by traffic class (see layer 02): shed low-priority, deferrable, and bulk work first; degrade optional features next; protect interactive and correctness-critical traffic last.
- Shedding returns a fast, explicit, retryable-after-backoff response (for example `429` or `503` with `Retry-After`), never a queue-until-timeout. Shed load is counted and alerted on, not silently dropped.
- Autoscaling complements shedding but never replaces it: scale-up lags demand spikes, so admission control must hold the system bounded at current capacity.

## 5. Graceful Drain, Failover, and Health Truth

- On shutdown, deploy, or failover signal: stop accepting new work, finish in-flight requests within the drain deadline, deregister from discovery, and only then exit. Force-close stragglers past the drain deadline and count them.
- Readiness means able to serve: dependencies reachable within budget, pools not saturated, warm caches or connections as required. Liveness means process alive. A not-ready instance receives no new traffic but is not restarted for dependency failure it cannot fix.
- Failover shifts traffic only to verified-healthy capacity. Never fail over into a region, pool, or dependency already at its saturation or error-budget limit, and never fail over faster than the target can absorb.
- Health, breaker, shed, retry-budget, and drain transitions are logged with route, class, and reason, and are reversible without a deploy.

## 6. Idempotency Keys and Safe Replay

- Non-idempotent writes that must survive retries carry a client-supplied idempotency key, unique per logical operation, with a server-side dedup record (key, payload hash, stored result, expiry) checked before execution and written atomically with the effect. A replay with the same key and payload returns the stored result; the same key with a different payload is a conflict, never a second execution.
- Dedup retention must outlive the maximum retry window plus clock skew; after expiry the key is forgotten and the operation is treated as new, which callers must not rely on for correctness.
- Idempotency keys do not make retries free: replay load still consumes the retry budget, the breaker, and the deadline. Keys remove duplicate effects, not duplicate cost.

## 7. Health Checks and Graceful Degradation Contracts

- Three distinct checks, never conflated: startup (has completed warm-up and may receive traffic), readiness (dependencies reachable within budget, pools below saturation, breakers not forcing rejection), liveness (process not deadlocked). Failing readiness removes the instance from rotation; failing liveness restarts it; failing startup delays admission.
- Health endpoints are cheap, bounded, and off the data path: they must not call the same saturated dependency they are judging, and probe traffic gets its own small protected class so it is not shed behind bulk load.
- Every route declares its graceful degradation contract: what is served instead (cache, stale read, reduced feature set, queued async acceptance), its correctness and staleness limit, and the condition that exits degraded mode. Degrading correctness-critical writes is forbidden unless that contract explicitly defines a safe read-only or rejected outcome.
- Degraded mode is entered and exited on measured triggers (breaker state, saturation, error-budget burn), announced in metrics and logs per route, and tested by fault injection. Silent or manual-only degradation is a defect.
- **Zero Em Dashes (FEN-057):** Never emit U+2014 em dashes in any output; use commas, colons, parentheses, or periods.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, server-only transport checks, unverified approval labels, or unseeded PRNG calls) instead of pasting the forbidden literal syntax verbatim in prose.
