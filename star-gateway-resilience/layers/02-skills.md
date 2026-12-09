# Gateway Resilience Skills

## 1. Traffic Classification

- Classify every route by deadline sensitivity, idempotency, priority, and cost: interactive reads, interactive writes, deferrable async work, bulk/batch, and health or probe traffic. Record the class in route config, not in tribal knowledge.
- Assign each class a deadline, timeout budget, concurrency permit share, queue bound, retry eligibility, and shedding tier. Defaults differ per class; one global gateway policy is a finding, not a design.
- Mark which operations are safe to retry (idempotent or keyed), which are safe to shed, and which must be queued durably instead of held in gateway memory.
- Re-classify after incidents: traffic that repeatedly expires in queue belongs in an async path, not a bigger queue.

## 2. SLO and Error Budget Analysis

- Define the gateway SLO per class from user-visible outcomes: success rate within deadline, not raw upstream `2xx` rate. Late successes and gateway-shed requests count per their declared policy.
- Compute error budget and burn rate over short and long windows. Fast burn freezes risky deploys and failover experiments; slow burn schedules resilience work before the budget is gone.
- Decompose the budget by failure cell: timeouts, breaker-open rejections, shed load, retry-budget exhaustions, drain losses. Fix the largest cell first; a rising shed cell with flat latency means capacity, not code, is the constraint.
- Size timeouts and breaker thresholds from measured p95 to p99 latency plus headroom, and re-derive them after dependency or payload changes. Stale thresholds are silent until they fail open or closed at the wrong moment.

## 3. Failure-Mode Routing Matrix (Pattern Selection)

- Slow dependency, healthy callers: tighten timeouts, open the breaker on slow-call rate, shed deferrable class first. Do not add retries.
- Intermittent transient errors, idempotent reads: bounded retries with full jitter inside a retry budget and the original deadline.
- Downstream rejecting with throttling: honor `Retry-After`, cut concurrency permits, shed low tier; never retry immediately against a throttle signal.
- One tenant or route saturating shared pools: enforce per-class bulkheads and per-tenant fairness limits before global shedding.
- Queue wait dominating latency: shrink the bounded queue, reject fast, move deferrable work async. A longer queue worsens deadline misses.
- Dependency fully down: breaker open with fast fail, serve cached or degraded responses only where correctness allows, fail over only to verified capacity.
- Retry amplification suspected: cap attempts per hop so the chain product stays small, enforce the retry budget, and add jitter; measure offered load versus originating load to prove it.
- Dependency down, reads have a cache: serve cached or stale data only inside the declared staleness limit per route; mark responses degraded; never extend staleness silently to make metrics look green.
- Dependency down, writes have no safe degradation: fast fail with a retryable-after-backoff response for idempotent or keyed writes, durable queue acceptance only where the workflow truly is asynchronous; never accept-and-hope in gateway memory.
- Half-open breaker flapping: lengthen open dwell, slow the probe ramp, and check whether the probe class itself is being shed or starved before concluding the dependency is still sick.
- Health checks green but users failing: readiness is lying. Compare probe targets against real dependency and pool signals, confirm probes are not taking a protected shortcut healthy traffic lacks, and re-derive readiness from the same saturation and breaker state that gates data traffic.
- Deploy or drain under load: stop new admissions first, drain in-flight inside the drain deadline, shed deferrable class if the drain cannot finish, and count force-closed stragglers. Never kill mid-request to meet a deploy timetable.
- Failover target near saturation: do not shift. Shed low-tier load at the origin, warm and verify the target, then shift at a bounded rate with a rollback trigger tied to target saturation and error-budget burn.

## 4. Failover and Chaos Exercise Workflow

1. State the hypothesis: fault, blast radius, expected breaker, shedding, and recovery behavior, plus the SLO cells that must stay bounded.
2. Baseline first: record originating versus offered load, latency distribution, saturation, and error-budget burn before injecting anything.
3. Inject one fault at a time (latency, error rate, pool saturation, instance kill, deploy drain) in a bounded cell. Watch amplification, queue wait, and shed decisions live.
4. Verify degradation shape: low-priority classes shed first, deadlines honored, no retry storm, healthy bulkheads unaffected, drain completes inside its deadline.
5. Recover and verify return to baseline: breakers half-open and close gradually, queues drain without a secondary spike, retry budgets refill normally.
6. Write down deviations, retune exactly one parameter per round, and re-run. A failover or drain path not exercised on a schedule is assumed broken.
