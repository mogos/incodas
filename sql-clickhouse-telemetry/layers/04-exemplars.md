# Layer 4: Contrastive Exemplars and Pre-Flight Anchor (ClickHouse Telemetry)

## Exemplar A: per-row insert vs batched async insert
WRONG: POST each egress row the moment it is produced, no async parameters. At `150+ RPM` this creates a part per row and ends in `Too many parts`.
RIGHT: buffer rows, flush at `100` rows or `1.0s`, POST one NDJSON body to the encoded URL with `async_insert=1&wait_for_async_insert=0`, spill identical bytes to the JSONL WAL on HTTP failure (Layer 3 writer).

## Exemplar B: raw plus vs encoded query
WRONG:
```
http://127.0.0.1:8123/?query=SELECT a+b FROM t&async_insert=1
```
The server parses `a+b` as `a b`; the arithmetic is gone before SQL runs.
RIGHT: build the query value with `urllib.parse.urlencode` (or `curl -G --data-urlencode`), so `+` is percent-encoded and survives the round trip. Verify with `parse_qs(urlparse(url).query)`.

## Exemplar C: honest accounting on one worked call
Prompt `100000`, cached `95000`, output `10000`, reasoning `3000`:
- WRONG: billed `110000` (prompt plus output, cache reads billed), visible `13000` (output plus reasoning). Both numbers inflate cost and output.
- RIGHT: uncached `5000`, billed `15000`, visible `7000`, cache hit `95.0`, catalog USD `0.00385`. Reasoning stays inside output and is subtracted for visible; cached prompt reads stay out of billed.

## Exemplar D: NDJSON shape
WRONG: `json.dumps(rows, indent=2)` as one pretty document, or compact lines with no final newline. ClickHouse reads row boundaries, not intentions.
RIGHT: `b'{"a":1}\n{"b":2}\n'` for `[{'a': 1}, {'b': 2}]` via `separators=(',', ':')` and a trailing newline on every row.

## Exemplar E: projection with its denominator
RIGHT shape: hourly `10_000_000` projects to `out_24h=240_000_000`, `out_7d=1_680_000_000`, `pct_of_10b=16.08` against the fixed `10_450_000_000` budget. WRONG shape: report `1.68B/week` with no budget named; a percent without a denominator is not a capacity claim.

## Exemplar F: SQL aggregate with exact filters
```sql
SELECT
  sum(uncached_tokens) AS uncached,
  sum(output_tokens) AS out_tok,
  sum(greatest(0, output_tokens - reasoning_tokens)) AS visible_tok,
  sum(uncached_tokens + output_tokens) AS billed_tok,
  sum(upstream_429_retries) AS retries,
  (sum(uncached_tokens) * 0.07 + sum(output_tokens) * 0.35) / 1e6 AS catalog_usd
FROM dragons.egress_calls
WHERE route = '/meta-muse/ember-1.1' AND caller = 'emberfab:<campaign>'
```
WRONG variant: drop the `route`/`caller` filters, or select `star.call_records` columns (`input_uncached`, `cache_read`) from `dragons.egress_calls`. Both mix fleets or fail the column contract (Law 3).

## Exemplar G: retried batch under a deduping engine vs plain MergeTree
WRONG: `ENGINE = MergeTree`, `ORDER BY event_time`, no version column, retried writer. A replayed WAL batch lands as a second copy and every total counts it twice until someone notices.
RIGHT: `ENGINE = ReplacingMergeTree(ver)`, `ORDER BY (route, caller, <dedup_key>, event_time)`, `PARTITION BY toYYYYMM(event_time)`, `TTL event_time + INTERVAL <window> DELETE`, with `ver` monotonic per dedup key. The replay collapses to the highest-version row and expired months drop whole.

## Exemplar H: wide FINAL scan vs pushed-down rollup read
WRONG: `SELECT ... FROM dragons.egress_calls FINAL` over an unbounded range to force dedup before a billing sum. Every part is fully merged on every read and the query slows as history grows.
RIGHT: filter `route`/`caller` and the time window in `WHERE`, aggregate the merged state or a `GROUP BY` key with `argMax(..., ver)`, and for scheduled reads aggregate a rollup once and read the small rollup. `FINAL` stays for small point lookups only.

## Pre-Flight Anchor (check before emitting)
1. Flush rule present: `100` rows OR `1.0s`, `async_insert=1`, `wait_for_async_insert=0`, WAL spill on failure.
2. URL built with `urlencode` or `--data-urlencode`; no raw `+` in a bare query string; URL survives a `parse_qs` round trip.
3. Column names exact for the named table; `route='/meta-muse/ember-1.1'` and `caller='emberfab:<campaign>'` filters present where the contract requires them.
4. Visible = `greatest(0, output_tokens - reasoning_tokens)`; billed = `uncached_tokens + output_tokens`; USD uses `$0.07/M` in and `$0.35/M` out over `1e6`.
5. NDJSON compact, UTF-8, newline-terminated; projections state their budget denominator.
6. Exactly one fenced block when the prompt asks for one; zero em dashes, zero timestamps, zero host paths.
7. DDL named if the prompt touches schema: `ReplacingMergeTree(ver)` or a proven at-most-once `MergeTree`, dedup key in `ORDER BY`, `PARTITION BY toYYYYMM(...)`, TTL window stated, backoff retries counted in `upstream_429_retries`.
