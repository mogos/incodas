# Layer 2: Compressed Skills and Decision Procedures (Systems Performance Profiling)

## Procedure A: Sampling Versus Instrumentation
- Sampling (perf, eBPF uprobes/kprobes, pprof CPU profiles): low overhead, statistical, answers where time and stacks go. Default first move for on-CPU cost and unknown bottlenecks.
- Instrumentation (timers, counters, tracing): precise per-event cost, answers distribution, queueing, and cross-service latency. Prefer when the question is how long an operation took or where time waits, not where code runs.
- Rule of choice: sample to find the hotspot, instrument to explain the tail. Never add always-on per-request tracing without a sampling rate and an overhead budget.

## Procedure B: Flame Graph and eBPF / perf / pprof Workflow
1. Reproduce under representative load with warmup complete; note workload, concurrency, and percentile targets first.
2. Capture: `perf record` for kernel plus user stacks, eBPF profilers for fleet-wide low-overhead sampling, or language pprof endpoints where the runtime exposes them. Keep symbol and frame-pointer quality in view: unsymbolicated stacks are almost worthless.
3. Fold stacks and render a flame graph (widest frames are the hotspot; check self width, not only inclusive width). Cross-check with top-down or differential graphs between baseline and candidate.
4. Confirm in a second view (top functions by self time, off-CPU stacks for waiting) before editing. Fix the widest true frame, then re-profile the same way.

## Procedure C: Allocation and Lock Contention Triage
- Allocation: use heap profiles and allocation sampling (pprof heap profiles, tracemalloc, allocator stats) to find allocation rate, bytes per request, and retention. High allocation churn shows up as GC time, cache misses, and tail pauses; fix by pooling, reuse, or reducing copies only where the profile proves volume.
- Lock contention: look for off-CPU stacks parked on futex or mutex paths, rising p99 with flat CPU, and queue growth. Confirm with lock order evidence and hold-time histograms; fix by shrinking critical sections, sharding, or removing the lock, then re-measure hold time.
- Distinguish CPU time from waiting time in every report: a thread waiting on a lock or IO is not a CPU optimization target.

## Procedure D: Saturation Triage (CPU, Memory, IO, Contention)
- CPU: utilization near capacity plus run-queue length above core count means CPU saturation; iowait high means IO is the real limit.
- Memory: swap activity, major faults, allocator arena growth, or GC pause share rising means memory saturation; check leaks via heap growth over repeated load cycles.
- IO: queue depth and await climbing with utilization below ceiling means device saturation; separate bandwidth from latency (small random ops saturate on IOPS, large sequential on throughput).
- Contention: latency rising with concurrency while throughput plateaus means a contended resource (lock, pool, connection limit, single-threaded stage). Find it with off-CPU stacks, not on-CPU samples.

## Procedure E: Benchmark Hygiene, Warmup, and CI Noise Control
1. Warm up until JIT, caches, pools, and lazy initialization are steady (discard warmup iterations explicitly); never time the first cold run as the result.
2. Pin conditions: fixed input, fixed concurrency, fixed build flags, quiet machine or dedicated runner, CPU frequency and background load recorded.
3. Repeat at least 10 times (or 15 via hyperfine-style loops), report median and p95/p99 with spread, and require the 5 percent and p < 0.01 gate from Layer 1 before keeping a change.
4. In CI: dedicated or bare-metal runners where possible, baseline stored per benchmark, budget breach fails the job, and flaky thresholds tuned from observed variance rather than guessed.

## Procedure F: Symptom to Profiler Routing Matrix
- High CPU, hot stacks dominate: sampling CPU profiler (perf record, eBPF on-CPU, or pprof cpu profile), then flame graph by self width. Fix the widest true frame.
- p99 rising while CPU stays flat: off-CPU profiler and lock or pool counters; do not tune CPU code. Confirm with hold-time histograms before shrinking or sharding the critical section.
- GC pauses or heap growth over repeated load cycles: heap and allocation sampling (pprof heap, allocation rate per request, retention) plus allocator stats. Fix proven allocation volume, not guessed churn.
- iowait climbing, queue depth and await rising: IO counters (await, queue depth, IOPS versus throughput) and device saturation check via the USE method. Batch or shorten the IO path; CPU tuning is wasted here.
- Swap activity, major faults, arena growth: memory counters (RSS trend, page faults, GC pause share). Hunt retention or leak with heap profiles across load cycles.
- Throughput plateaus as concurrency rises: contention triage (off-CPU stacks, lock order, pool and connection limits). The plateau names the contended resource; raise concurrency only after it is removed.
- Unknown symptom, no leads: start with resource counters for CPU, memory, IO, and contention, then sample the resource that saturates. Never edit before this first pass names a saturated resource.
