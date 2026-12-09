# Layer 2: Compressed Skills and Decision Procedures (ClickHouse Telemetry)

## Procedure A: compute Ember token metrics (pure helper)
1. `uncached_tok = max(0, prompt_tok - cached_tok)`; a cache count above the prompt count clamps to zero uncached, never negative.
2. `billed_tok = uncached_tok + out_tok` (Law 4: cached reads unbilled).
3. `vis_tok = max(0, out_tok - reas_tok)`.
4. `cache_hit_pct = round(100 * cached_tok / prompt_tok, 2)` if `prompt_tok > 0` else `0.0`.
5. `catalog_usd = round((uncached_tok * 0.07 + out_tok * 0.35) / 1e6, 6)`.
Check: prompt `100000`, cached `95000`, out `10000`, reasoning `3000` gives uncached `5000`, billed `15000`, visible `7000`, hit `95.0`, USD `0.00385`. The reasoning split moves visible only; it never changes billed.

## Procedure B: build a safe async-insert URL
1. Form the statement once: `INSERT INTO <table> FORMAT JSONEachRow`.
2. Encode all three parameters together with `urllib.parse.urlencode`: `query`, `async_insert=1`, `wait_for_async_insert=0`.
3. Join to the base with exactly one `?` (strip a trailing slash from the base first if needed).
4. Verify by parsing: `parse_qs(urlparse(url).query)` returns `async_insert == ['1']`, `wait_for_async_insert == ['0']`, and the statement inside `query[0]`. A raw-concatenated URL fails this parse check whenever the statement contains `+`, spaces, or `=`.

## Procedure C: format a JSONEachRow batch
1. Serialize each row with `json.dumps(row, separators=(',', ':'), ensure_ascii=False)`.
2. Join with `\n` and add a trailing newline; encode UTF-8. Empty list returns empty bytes `b''`.
Check: `[{'a': 1}, {'b': 2}]` becomes `b'{"a":1}\n{"b":2}\n'`. Pretty-printed or newline-missing bodies corrupt part boundaries downstream.

## Procedure D: project an hourly rate to a week
1. `out_24h = out_tok_1h * 24`; `out_7d = out_tok_1h * 168`.
2. `pct_of_10b = round(100 * out_7d / 10_450_000_000, 2)` (percent of the fixed `10.45B` budget; name the budget whenever the percent is reported).
Check: `10_000_000`/h gives `240_000_000`/24h, `1_680_000_000`/7d, `16.08` percent.

## Procedure E: SQL analytics over the two contracts
1. Egress aggregate (per campaign): filter `route='/meta-muse/ember-1.1'` and `caller='emberfab:<campaign>'`, then `sum(uncached_tokens)`, `sum(output_tokens)`, `sum(greatest(0, output_tokens - reasoning_tokens))` as visible, billed `sum(uncached_tokens + output_tokens)`, retries `sum(upstream_429_retries)`, USD `(sum(uncached_tokens) * 0.07 + sum(output_tokens) * 0.35) / 1e6`.
2. Call-record aggregate: same shape over `input_uncached` and `cache_read` on `star.call_records`; join to egress on the shared output and reasoning columns only.
3. Always bound scans with an explicit time or limit clause in production queries; a billing aggregate over an unbounded table is a refusal, not a shortcut.

## Procedure F: ingestion writer loop
1. Buffer rows; flush when the buffer reaches `100` rows or `1.0s` has elapsed since the first buffered row.
2. POST the NDJSON body to the Procedure B URL. On success, clear the buffer.
3. On HTTP failure, append the identical bytes to the local JSONL WAL, keep retrying with backoff, and count `429` responses into `upstream_429_retries`. Drain the WAL before newer batches so order is preserved.
4. Back off exponentially on `429` and honour `Retry-After` when present; stop only when the count bound is reached, then keep the spilled WAL bytes queued, never dropped. Delete WAL bytes only after the server accepts the replay.

## Procedure G: choose engine, dedup key, partition and TTL before first insert
1. If the writer can retry (it always can, per Procedure F), duplicates are possible: emit `ReplacingMergeTree(<ver_col>)` with `<ver_col>` strictly increasing per dedup key. Emit plain `MergeTree` only when the source proves at-most-once delivery.
2. Prefix `ORDER BY` with the dedup key (identity columns named by the source contract plus any request identity), then the event time column. Time alone is never a dedup key: two distinct calls in one second must both survive.
3. Partition with `PARTITION BY toYYYYMM(<event_time>)` at fleet rate; choose a coarser bucket if a finer one would create more partitions than merges can retire.
4. Close the DDL with `TTL <event_time> + INTERVAL <window> DELETE` and state `<window>` in the reply; align contract, retention and projection horizon so a percent of budget is never computed over data the TTL has already dropped.
Check: a retried batch under this DDL collapses to one surviving row per key at the highest version, and expired monthly partitions drop whole, never by rewriting the active part.

## Procedure H: tune a billing query before shipping it
1. Push the Law 3 filters and the time bound into `WHERE` first; aggregate only the surviving rows.
2. If the read needs the deduped survivor, prefer a single `GROUP BY` key with `argMax` over the version column; reserve `FINAL` for small point lookups, never for wide billing ranges.
3. If the same aggregate is read on a schedule, materialize it: write a rollup (summing or `AggregatingMergeTree` with `-Merge` states) at ingestion cadence and read the rollup.
4. Sanity-check the result against Procedure A arithmetic on a known slice; a tuned query that changes the number is a bug, not an optimization.
