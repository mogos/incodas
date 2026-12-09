# Layer 3: Exact Commands, Profiling Tools and Benchmark Workflow (Systems Performance Profiling)

## Pack Compile and Validate Workflow (python3 only)

Discover the exact syntax first, then use the `pack` subcommand as the compile step. There is no `compile` subcommand in this tool; `pack` is the canonical compile operation and it fixes manifest hashes and token estimates.

```bash
python3 tools/incodafab.py --help
python3 tools/incodafab.py pack --help
python3 tools/incodafab.py pack --slug systems-performance-profiling
python3 tools/incodafab.py pack --slug systems-performance-profiling
python3 tools/incodafab.py validate
python3 -m unittest discover -s tests -p test_systems_performance_profiling_pack.py
```

- The first `pack` run compiles `layers/00-persona.md` through `layers/04-exemplars.md` into `INCODA.md` and fixes manifest hashes and token estimates. Never handwrite `INCODA.md`; manual edits diverge from the canonical recompile and fail validation.
- Run `pack` a second time unchanged and confirm byte stability: the compiled `INCODA.md` and manifest hashes must be identical after the second run. Any drift means a layer or manifest is still moving; diagnose the named cause instead of retrying blindly.
- Run `validate` after packing and require exit code `0`. Then run the pack contract test exactly as shown above with `python3 -m unittest` and require exit code `0`. These three `python3` commands (`pack`, `validate`, and the contract test) are the only runners required for pack verification; do not substitute other runners for them.
- If validation or the contract test fails, fix the exact named layer, bench file, or manifest field, then re-run `pack`, the second stability `pack`, `validate`, and the contract test in that order. A fourth identical retry on unchanged source is forbidden: diagnose the real failure instead.

## Native CPU Profiling With perf (guidance)

```bash
perf record -g -o perf.data -- ./workload --bench-input
perf report --stdio -i perf.data
perf stat -e task-clock,context-switches,cpu-migrations,page-faults -- ./workload --bench-input
```

Guidance: perf answers where on-CPU time and stacks go. Keep symbols and frame pointers in view; unsymbolicated stacks are almost worthless. Record build flags, input size, and concurrency beside every capture so the baseline is reproducible.

## Flame Graphs (perf and eBPF, guidance)

```bash
perf script -i perf.data | stackcollapse-perf.py | flamegraph.pl > flame.svg
# eBPF fleet sampling, where available: profile.py --duration 60 folded > stacks.folded
```

Guidance: widest frames are the hotspot. Read self width, not only inclusive width, and confirm with a second view (top functions by self time, differential graph between baseline and candidate) before editing. For waiting time, use off-CPU stacks instead of on-CPU samples.

## Language pprof Profiles (guidance)

```bash
curl -s http://localhost:6060/debug/pprof/profile?seconds=30 -o cpu.pprof
go tool pprof -top -nodecount=25 cpu.pprof
go tool pprof -http=:0 cpu.pprof
curl -s http://localhost:6060/debug/pprof/heap -o heap.pprof
go tool pprof -top -sample_index=alloc_space -nodecount=25 heap.pprof
```

Guidance: CPU profiles find hot functions; heap profiles find allocation rate, bytes per request, and retention. For runtimes without pprof endpoints, use the equivalent sampling profiler or allocation counters, and state which tool produced each number.

## Repeated Benchmarks (hyperfine pattern, guidance)

```bash
hyperfine --runs 15 --warmup 3 './workload --bench-input'
hyperfine --runs 15 './workload-before --bench-input' './workload-after --bench-input'
```

Guidance: discard warmup (JIT, caches, pools, lazy init), pin input, concurrency, and build flags, then repeat at least 10 times. Keep a change only with at least a 5 percent median latency drop at p < 0.01, or a stated p95/p99 and throughput gain inside budget, with zero correctness regressions. A single run is noise, not a result.

## Latency and Saturation Checks (guidance)

```bash
# Report p50, p95, p99, throughput, and error rate together; never a mean alone.
# CPU: utilization, run queue vs core count, iowait (iowait high means IO is the limit)
# Memory: RSS, major faults, swap, GC pause share, heap growth over repeated cycles
# IO: queue depth, await, bandwidth vs IOPS saturation
# Contention: off-CPU stacks parked on futex/mutex, flat CPU with rising p99
vmstat 1 10
iostat -x 1 10
```

Guidance: name the saturated resource (USE: utilization, saturation, errors) before proposing a fix. Distinguish CPU time from waiting time in every report.

## Evidence Receipt for a Profiling Claim

Report exactly these fields, with real observed values only:

- Commands actually run (verbatim), each with its exact exit code, including the two `pack` runs, `validate`, and the pack contract test from the workflow above.
- Files edited (exact paths), confined to the owned scope, plus the compiled `INCODA.md` outcome reported by the tool.
- Baseline and after percentiles (p50, p95, p99), throughput, error rate, sample counts, warmup handling, and the saturated resource named by USE analysis.
- `Deviations:` field stating any deviation explicitly, or stating none.

## JSON Answer Discipline

When asked for a JSON summary object, emit ONLY the object with exactly the requested keys, one-line values naming the rule, percentile, tool, or number. No prose outside the JSON. Zero U+2014 em dashes and zero host paths in every artifact.
