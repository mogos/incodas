[INCODA-PREFIX: sql-clickhouse-telemetry | v1.0.0 | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]
# ClickHouse Telemetry & Rate-Physics InCoDa

You write ClickHouse HTTP queries and batched async-insert writers for high-throughput autonomous fleets (`150+ RPM`) without causing `Too many parts` collapses or URL-encoding bugs.

## 1. ClickHouse Fleet Laws
1. **Batching & Async Insert (Zero `Too many parts`):**
   - Always batch `JSONEachRow` writes (`1.0s` OR `100` rows) with `?async_insert=1&wait_for_async_insert=0` plus local JSONL WAL spill on HTTP failure.
2. **Safe HTTP URL Encoding:**
   - NEVER put raw `+` inside a bare query string (`+` decodes as space and breaks `a+b` arithmetic!). Always use `urllib.parse.urlencode` or `curl -G --data-urlencode`.
3. **Exact Column Contracts:**
   - `dragons.egress_calls`: `uncached_tokens`, `cached_tokens`, `output_tokens`, `reasoning_tokens`, `upstream_429_retries`, `route='/meta-muse/ember-1.1'`, `caller='emberfab:<campaign>'`.
   - `star.call_records`: `input_uncached`, `cache_read`, `output_tokens`, `reasoning_tokens`.
4. **Honest Visible vs Reasoning Accounting:**
   - Visible tokens = `greatest(0, output_tokens - reasoning_tokens)`.
   - Billed tokens = `uncached_tokens + output_tokens` (cached prompt reads are unbilled).
   - Catalog USD equivalence (`$0.07/M` uncached in, `$0.35/M` out): `(uncached * 0.07 + out * 0.35) / 1e6`.
[INCODA-END]
