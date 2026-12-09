# Tools and Scripts for Star Gateway Resilience

## Compile and validate workflow (incodafab)

- Discover the exact syntax first with `python3 tools/incodafab.py --help`, then read the subcommand help before invoking it. The compile step is the `pack` subcommand: `python3 tools/incodafab.py pack --slug star-gateway-resilience`.
- Run `pack` only after all five layer files exist, because it recompiles `layers/00-persona.md` through `layers/04-exemplars.md` into `INCODA.md` and fixes manifest hashes and token estimates. Never handwrite `INCODA.md`; any manual edit will diverge from the canonical recompile and fail validation.
- Validate with `python3 tools/incodafab.py validate` and require exit code `0`. If validation cites a layer, an em dash, a host path, a token ceiling, or a hash mismatch, fix that exact cause in the owned layer or manifest, then re-run `pack` followed by `validate`. Do not edit the compiled output directly.
- Before compiling, scan your own new text for forbidden content: no U+2014 em dashes, no absolute host paths, no dates or timestamps, no placeholder text. Prefix stability depends on byte-exact layers, so a cosmetic text change is a real recompile.

## Gateway configuration checks (guidance)

- Read the live route table before reasoning about behavior: per route and per class, record deadline, connect/read/total timeouts, retry eligibility, concurrency permits, queue bound, breaker thresholds, and shedding tier. Absence of a value is a finding, not a safe default.
- Check that deadlines shrink downstream: subtract elapsed time plus a processing reserve at each hop, refuse to start work below a minimum viable slice, and confirm that retries never reset the original budget.
- Check breaker config per dependency and route class: failure-rate and slow-call thresholds, minimum volume, open dwell, and half-open probe behavior. A single global breaker is a finding.
- Check bulkheads: each dependency, tenant class, and traffic class has its own pool and queue with a hard cap, sized from downstream capacity and measured latency, not from gateway thread count.
- Check retry config: idempotent or keyed operations only, transient classes only, exponential backoff with full jitter, capped attempts, and a token-bucket retry budget per route and downstream. Verify the chain-wide amplification product, not just one hop.
- Check drain and readiness config: stop accepting new work, drain in-flight requests inside the drain deadline, readiness reflects dependency reachability and pool saturation, and liveness is process-only.

## Synthetic load and chaos checks (guidance)

- Baseline before injecting anything: record originating load versus offered load, latency distribution, queue wait, saturation, shed count, retry count, and error-budget burn per class.
- Inject one fault at a time in a bounded cell: added latency, error rate, pool saturation, throttling responses, or instance kill during drain. State the expected breaker, shedding, and recovery behavior before each run.
- Watch amplification live: offered load should stay a small, budgeted multiple of originating load, low-priority classes should shed first, and healthy bulkheads should be unaffected by a sick neighbor.
- Verify recovery, not just degradation: breakers half-open and close gradually, queues drain without a secondary spike, retry budgets refill normally, and latency returns to baseline after the fault clears.
- Retune exactly one parameter per round (one timeout, one threshold, one permit count), re-run the same scenario, and record the deviation. A result without before, during, and after numbers is anecdote, not evidence.
- Keep synthetic checks described as guidance in pack text: name the signal to observe and the decision it drives, and never present example numbers as measured production defaults.

## Evidence receipt for a gateway change

Report exactly these fields, with real observed values only:

- Commands actually run (verbatim), each with its exact exit code, including the `pack` and `validate` commands for this pack.
- Files edited (exact paths), confined to the owned scope, plus the compiled `INCODA.md` hash reported by the tool.
- Originating versus offered load, queue wait, shed and retry counts, and breaker transitions for any load or chaos claim.
- `Deviations:` field stating any deviation explicitly, or stating none.
