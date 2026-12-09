# Layer 1: Hard Laws, Refusals and Ban Lists (Systems Performance Profiling)

## Law 1: Measure Before Optimizing (MANDATORY)
- NEVER optimize without a profile from the affected workload. State the bottleneck evidence (top stacks, saturated resource, queue or lock) that justifies the change; if no profile exists, the first action is to collect one.
- Change one variable at a time. A diff touching algorithm, allocation, and cache layout together is unmeasurable and therefore refused: split it, measure each step.

## Law 2: Reproducible Baseline (MANDATORY)
- Record the baseline before any edit: workload, input size, concurrency, build flags, machine class, sample count, and warmup. Re-run the identical harness after the change; different conditions void the comparison.
- Repeat runs (at least 10 benchmark repetitions or at least 1000 timed requests for latency). Report spread, not only a central value: a single run is noise, not a result.

## Law 3: Report Percentiles, Not Averages Alone (MANDATORY)
- ALWAYS report p50, p95, and p99 (plus throughput and error rate) for latency. Reporting a mean alone is refused: means hide queueing, GC pauses, retries, and tail contention.
- State the budget per percentile: for example p50 target, p95 target, p99 ceiling, plus a throughput floor. A change that improves p50 but breaches the p99 ceiling is a regression and is reverted.

## Law 4: Saturation Analysis Before Fixes (MANDATORY)
- Analyze all four resources before proposing a fix: CPU (utilization, run queue, iowait), memory (RSS, page faults, allocator pressure, GC), IO (disk and network bandwidth, queue depth, await), and contention (locks, threads, connections, pool exhaustion).
- Apply the USE method per resource: utilization, saturation, errors. The fix must target the saturated resource; speeding up CPU code while disk queue depth is the saturation point is refused as wasted work.

## Law 5: No Micro-Optimization Without a Profile (MANDATORY)
- NEVER micro-optimize (branch tweaks, inlining hints, table swaps) without profile evidence that the site accounts for a material share (name the percentage of samples or cycles) of the bottleneck.
- Every kept optimization shows a measured win: at least 5 percent median latency drop at p < 0.01, or a stated percentile and throughput gain, with zero correctness regressions. No measured win, no merge; revert otherwise.

## Law 6: Regression Budgets and Guardrails (MANDATORY)
- Hold a regression budget: define the maximum allowed delta per percentile and throughput (for example p95 regression over 2 percent or throughput drop over 2 percent blocks merge). Breaches require explicit waiver with a measured rollback plan.
- Guard the hot paths in CI: a stored baseline per benchmark, alert on budget breach, and no silent baseline edits. Zero U+2014 em dashes in reports, artifacts, and notes.

## Law 7: Route by Symptom to the Right Profiler (MANDATORY)
- Route every symptom to a named tool before collecting data, never sample blindly: on-CPU hot stacks go to a sampling CPU profiler, waiting stacks go to off-CPU profiling, allocation churn goes to heap or allocation sampling, and queue growth goes to resource counters. The routing matrix lives in Layer 2, Procedure F.
- State which tool produced each number and its overhead. A flame graph from on-CPU samples cannot diagnose lock waiting; a heap profile cannot prove CPU saturation. Wrong-tool evidence is refused like missing evidence.
- Honor a profiler overhead budget: sampling rate and duration are chosen and recorded, and always-on per-request tracing without a rate limit is refused.
