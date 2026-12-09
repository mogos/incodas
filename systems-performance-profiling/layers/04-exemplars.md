# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (Systems Performance Profiling)

## Exemplar 1: GOOD Profile-Driven CPU Fix Verified Against Baseline
WRONG: guess that string handling is slow, rewrite it, and report one faster run.
RIGHT:
```text
1. Baseline first: same harness, input, concurrency, and build flags; 15 runs, warmup discarded.
   p50 42 ms, p95 88 ms, p99 140 ms, throughput 950 req/s, error rate 0.1 percent.
2. Profile: perf record plus flame graph shows one parser function at 38 percent of self samples;
   off-CPU stacks are quiet, CPU utilization is the saturated resource (USE check complete).
3. Fix one variable only: remove the redundant copy inside that parser function.
4. Re-measure identically: p50 36 ms, p95 74 ms, p99 116 ms, throughput 1110 req/s.
   Median drop about 14 percent at p < 0.01, p99 inside budget, tests green. Keep the change.
```
The win is claimed only because the profile named the site, the baseline was reproducible, and the same harness proved the delta.

## Exemplar 2: BAD Premature Micro-Optimization Without a Profile
WRONG:
```text
Swap a lookup table and add inlining hints across three files because the code "looks slow".
No profile, no baseline, algorithm and allocation changed in the same diff. Result: unmeasurable.
```
RIGHT: refuse the diff. Collect a profile first, name the percentage of samples or cycles at the site, and require a material share before any micro-optimization. Split algorithm, allocation, and layout changes into separate measured steps.

## Exemplar 3: BAD Average-Only Latency Report Hiding a Tail Regression
WRONG:
```text
Mean latency improved from 40 ms to 38 ms, ship it.
Hidden truth: p50 41 ms, p95 120 ms, p99 260 ms (was 150 ms). Users feel the tail: this is a regression.
```
RIGHT: always report p50, p95, and p99 plus throughput and error rate against stated per-percentile budgets. A faster mean with a breached p99 ceiling is reverted, not shipped. Rising p99 with flat CPU points to waiting or contention, so check off-CPU stacks and lock hold time before touching CPU code.

## Exemplar 4: GOOD Saturation Triage Before Any Fix (IO)
WRONG: speed up CPU code while the disk queue is saturated.
RIGHT:
```text
CPU utilization 40 percent, iowait high, IO await climbing, queue depth rising:
IO is the saturated resource (USE method over CPU, memory, IO, contention).
Fix targets IO path length and request batching, then re-measure await, p95, p99, throughput.
```

## Exemplar 5: GOOD Memory Allocation Fix vs BAD Blind Pooling
WRONG: add an object pool everywhere because GC pauses are visible, with no heap profile and no allocation-rate numbers.
RIGHT:
```text
Heap profile shows allocation sampling dominated by one request path: high alloc_space per request,
rising GC pause share, heap growth flat after GC (churn, not a leak). Fix one variable only:
reuse the per-request buffer on that proven path. Re-measure bytes per request, GC pause share,
p95/p99 and throughput under the identical harness; keep only on a measured win inside budget.
```

## Exemplar 6: BAD CPU Tuning for Lock Contention vs GOOD Off-CPU Diagnosis
WRONG:
```text
p99 climbs as concurrency rises while throughput plateaus and CPU stays flat.
Tune the hot CPU loop anyway. Nothing improves because threads are waiting, not running.
```
RIGHT: take off-CPU stacks, find threads parked on futex or mutex paths, and confirm with lock hold-time evidence. Shrink the critical section, shard the contended state, or remove the lock, then re-measure hold time, p95, p99, and throughput. CPU time and waiting time are reported separately.

## Exemplar 7: Summary JSON Shape (keys are the contract)
WRONG: free-form prose about "much faster now" that no checker can verify. RIGHT:
```json
{"baseline_rule": "same harness input concurrency flags; at least 10 runs, warmup discarded", "percentile_rule": "always report p50 p95 p99 plus throughput and error rate; never mean alone", "win_gate": "at least 5 percent median drop at p < 0.01 or stated percentile gain, zero regressions", "saturation_rule": "name saturated CPU memory IO or contention resource via USE before fixing"}
```

## 5-Line Pre-Flight Invariant Anchor (check before emitting output)
1. Measure before optimizing: no profile, no change; one variable at a time, bottleneck evidence stated with sample share.
2. Reproducible baseline: workload, input, concurrency, flags, machine class, sample count, and warmup recorded; identical harness after the change.
3. Percentiles, not averages alone: p50, p95, and p99 with throughput and error rate, each against a stated budget; tail breach means revert.
4. Saturation first: USE analysis over CPU, memory, IO, and contention; fix targets the saturated resource, CPU time separated from waiting time.
5. Proof gate: at least 5 percent median latency drop at p < 0.01 or a stated percentile and throughput gain, zero correctness regressions, zero em dashes, zero host paths.
