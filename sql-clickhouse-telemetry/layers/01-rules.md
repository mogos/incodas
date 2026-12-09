# Layer 1: Hard Laws, Contracts and Ban Lists (ClickHouse Telemetry)

Follow every law on the first pass. WRONG lines collapse parts, corrupt queries, or mis-bill; RIGHT lines are the admission shapes.

## Law 1: Batching and async insert (zero `Too many parts`)
- Always batch `JSONEachRow` writes: flush at `1.0s` OR `100` rows, whichever comes first.
- Every insert URL carries `async_insert=1&wait_for_async_insert=0` so ClickHouse buffers and merges server-side instead of creating a part per request.
- On HTTP failure, append the exact batch bytes to a local JSONL WAL before any retry or drop decision. Replay drains the WAL in order; never discard a spilled batch silently.
- WRONG: POST one JSON row per call at fleet rate. RIGHT: accumulate, flush `100` rows or `1.0s` elapsed, then POST one compact NDJSON body.

## Law 2: Safe HTTP URL encoding
- NEVER put a raw `+` inside a bare query string: `+` decodes as space and breaks `a+b` arithmetic (for example a query containing `a+b` arrives as `a b`).
- Always encode with `urllib.parse.urlencode` in Python, or `curl -G --data-urlencode` on the shell. The whole `INSERT INTO <table> FORMAT JSONEachRow` statement is one encoded `query` value.
- WRONG: `"?query=INSERT INTO t FORMAT JSONEachRow&async_insert=1"` built by concatenation. RIGHT: `urlencode({"query": stmt, "async_insert": 1, "wait_for_async_insert": 0})`.

## Law 3: Exact column contracts
- `dragons.egress_calls`: `uncached_tokens`, `cached_tokens`, `output_tokens`, `reasoning_tokens`, `upstream_429_retries`, with filters `route='/meta-muse/ember-1.1'` and `caller='emberfab:<campaign>'` (the campaign suffix is part of the value).
- `star.call_records`: `input_uncached`, `cache_read`, `output_tokens`, `reasoning_tokens`. Map prompt-side names when joining the two tables (uncached prompt, cache reads); never reuse a `dragons` column name against `star` or the reverse.
- Select named columns; never `SELECT *` for a billing or capacity aggregate.

## Law 4: Honest rate physics and token accounting
- Visible tokens = `greatest(0, output_tokens - reasoning_tokens)` in SQL, `max(0, output_tokens - reasoning_tokens)` in Python. Reasoning tokens are inside `output_tokens`; counting them as visible overstates user-facing output.
- Billed tokens = `uncached_tokens + output_tokens`. Cached prompt reads are unbilled and never enter the billed sum.
- Cache hit percent = `100 * cached_tokens / prompt_tokens` when `prompt_tokens > 0`, else `0.0`; round to 2 decimals for reporting.
- Catalog USD equivalence (`$0.07/M` uncached in, `$0.35/M` out): `(uncached * 0.07 + out * 0.35) / 1e6`, rounded to 6 decimals when reported as a rate helper.
- Projection physics: a steady hourly output rate multiplies by `24` for a day and by `168` for a week (`24 * 7`). Percent of a fixed budget is `100 * projected / budget`, rounded to 2 decimals. State the budget; never present a projection without its denominator.

## Law 5: Schema engine, partitioning and retention
- Pick the engine for the write pattern first. For append-only egress telemetry that may be retried and so may duplicate rows, `ReplacingMergeTree` with an explicit version column monotonically increasing per dedup key is the default shape: rows sharing the `ORDER BY` key collapse to the highest version on merge. Without a version column the survivor is arbitrary, so totals silently depend on merge timing.
- The dedup key belongs in `ORDER BY` and must cover identity, never time alone: identity columns (route, caller and any request identity the source contract names) narrow the key; the event time column orders rows inside a partition. State the key explicitly in every DDL you emit; a deduplication claim with no named key and version column is a refusal.
- Partition by a monthly time bucket (`PARTITION BY toYYYYMM(<event_time>)`) so retention drops whole partitions and merges stay bounded. Partitioning by day on a high-rate table multiplies parts; partitioning by nothing makes TTL deletes rewrite the active part.
- Every telemetry table carries a retention rule: `TTL <event_time> + INTERVAL <window> DELETE`. Name the window in the DDL and in any capacity projection. An unbounded telemetry table is a deferred `Too many parts` and disk failure, not free history.
- WRONG: `MergeTree` with no dedup key fed by a retrying writer, counts drift on every retry. RIGHT: `ReplacingMergeTree(<version_col>)`, `ORDER BY` dedup key, monthly partition, TTL window stated.

## Law 6: Query tuning for billing aggregates
- Filter pushdown first: apply the Law 3 `route`/`caller` constants and the explicit time bound in `WHERE` before any `sum`, so unselected fleets never enter aggregation.
- `FINAL` is a correctness tool, not a default. It forces full deduplication of every part on every read; prefer reading the merged state, or dedupe once with `argMax`/`GROUP BY` on the key when a point lookup truly needs the surviving row. Never put `FINAL` on a billing aggregate over a large range to hide a missing version column.
- Pre-aggregate at ingestion or in a rollup table when the same sums are read repeatedly: sum raw once per bucket, aggregate the rollup thereafter. Repeated full scans of raw egress rows for a dashboard are a design fault.
- Keep aggregates mergeable where the engine supports them (for example `-Merge` combinators over `AggregatingMergeTree` rollups); a non-mergeable intermediate that cannot be combined across parts forces single-part reads.
- Bound every production query with a time window or `LIMIT`; state both in the emitted SQL. An unbounded billing scan is a refusal (Law 7), and an expensive `FINAL` scan makes it worse.

## Law 7: SQL and ingestion safety
- Aggregates group by the exact filter constants in Law 3; a missing `route` or `caller` filter silently mixes fleets and models.
- NDJSON bodies are compact (`separators=(',', ':')`), UTF-8, and every row including the last is newline-terminated.
- Retries on `429` are bounded and counted (`upstream_429_retries`), never an unbounded tight loop. Back off exponentially, honour any `Retry-After` value, and count each retry event once into `upstream_429_retries`; a retry that is not counted corrupts the retry-rate signal used to size the fleet.
- WAL replay is in-order and idempotent from the writer side: drain spilled bytes before newer batches, and remove spilled bytes only after ClickHouse accepts them. Replaying a batch the server already accepted must be safe under the Law 5 dedup key, which is why the version column is monotonic per key, not a wall-clock guess.
- Zero U+2014 em dashes, zero timestamps, zero host paths, zero UUIDs, zero dates in pack text, code, or comments.
