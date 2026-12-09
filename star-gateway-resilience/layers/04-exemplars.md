# Exemplar Patterns: Wrong -> Right

## Pattern 1: Bounded retry with breaker (GOOD) vs retry storm (BAD)

- GOOD: An idempotent read retries at most twice, with full jitter, inside the original deadline and a per-route retry budget capped at a small fraction of successes. After repeated failures the per-dependency breaker opens, calls fail fast, and half-open probes close it gradually.
- BAD: Every hop retries five times with no jitter and a fresh timeout each attempt. One slow dependency turns into a synchronized retry storm, offered load multiplies across the chain, and the gateway collapses from its own retries.

## Pattern 2: Propagated deadline (GOOD) vs per-hop timeout reset (BAD)

- GOOD: The client deadline is propagated unchanged; each hop subtracts elapsed time and its reserve, refuses work below a minimum viable slice, and cancels queued work when the budget expires. Timeouts are classified distinctly from downstream rejections.
- BAD: Each hop applies its own full timeout and starts the clock again. A request can legally burn several times the caller deadline in queues and hops, then deliver a late success nobody is waiting for.

## Pattern 3: Tiered shedding under overload (GOOD) vs unbounded queue (BAD)

- GOOD: Admission control sheds deferrable and bulk classes first with a fast `429` or `503` plus `Retry-After`, degrades optional features next, and protects interactive traffic. Queue wait counts against the deadline and shed load is counted and alerted on.
- BAD: All classes share one large queue and wait until they expire. Deadline misses rise, useful work starves behind worthless queued work, and autoscaling arrives after the damage is done.

## Pattern 4: Bulkhead isolation (GOOD) vs shared pool cascade (BAD)

- GOOD: Each dependency and traffic class has its own connection pool, concurrency permits, and bounded queue. One saturating tenant or slow dependency blocks only its own bulkhead while healthy classes keep serving.
- BAD: One shared pool serves every route. A single slow downstream exhausts all permits, unrelated routes time out, and a local fault becomes a global outage.

## Pattern 5: Verified failover and drain (GOOD) vs failover into saturation (BAD)

- GOOD: Failover shifts traffic only to verified-healthy capacity that can absorb the load, at a bounded rate. Shutdown stops new work, drains in-flight requests inside the drain deadline, and force-closes stragglers with a count.
- BAD: Traffic fails over instantly to a target already near saturation, or instances are killed mid-request. The receiving cell tips over, in-flight work is lost silently, and readiness signals meant nothing.

## Pattern 6: Evidence-sized thresholds (GOOD) vs copied round numbers (BAD)

- GOOD: Timeouts and breaker thresholds are derived from measured p95 to p99 latency plus headroom, re-derived after dependency changes, and proven with synthetic load or chaos evidence showing bounded latency and amplification.
- BAD: Example timeouts and thresholds are copied from a tutorial and declared resilient from configuration review alone. Nobody has measured offered load, watched a breaker open, or confirmed recovery after the fault clears.
