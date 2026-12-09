# Layer 3: Exact Snippets, Commands and Oracle Gates (Postgres ClickHouse Ops)

## IncodaFab compile, validate and test workflow
- Discover exact syntax first: `python3 tools/incodafab.py --help`, then the subcommand help. There is no `compile` subcommand: run `python3 tools/incodafab.py pack --slug postgres-clickhouse-ops` (exact compile command) only after all five layers and `manifest.json` exist. It recompiles canonical `INCODA.md` and fixes manifest hashes and token estimates. Never handwrite `INCODA.md`.
- Validate: `python3 tools/incodafab.py validate`, require exit code `0`. On any cited fault (layer, em dash, host path, ceiling, hash, bench schema), fix that cause in the owned layer, bench, or manifest, then re-run `pack` then `validate`. Never edit compiled output or `CATALOG.json`.
- Contract test (exact command, `python3` only): `python3 -m unittest discover -s tests -p test_postgres_clickhouse_ops_pack.py`, require exit code `0`.
- Re-run `pack` a second time and confirm `INCODA.md` and manifest are byte-stable. Keep `standard` tier within `8000` est tokens. Scan new text: no U+2014 em dashes, no absolute host paths, dates, timestamps, UUIDs, or placeholder text.

## Postgres diagnostics with psql (guidance)
- Baseline plan: `EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)` on the exact predicate and bound parameters. Compare estimated vs actual rows, loops, buffer hits/reads, sort method before proposing any index.
- Offender ranking: `pg_stat_statements` ordered by `mean_exec_time * calls DESC`; record calls, rows, `shared_blks_hit`, `shared_blks_read`. Constant moderate vs rare slow queries need different fixes.
- Bloat and blockers: `n_dead_tup`, `n_live_tup`, `last_autovacuum`, `last_autoanalyze` in `pg_stat_user_tables`; oldest transaction and `idle in transaction` in `pg_stat_activity`. Name the pinning transaction before tuning autovacuum.
- Replication and slots: lag in `pg_stat_replication`, retained WAL in `pg_replication_slots`, byte lag via `pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn)` on standby. Inactive slot retaining WAL is stopped now.
- Guards: `pg_relation_size`, `pg_index.indisvalid` after concurrent build; `lock_timeout`/`statement_timeout` before migration DDL. Cache ratio `shared_blks_hit / greatest(1, shared_blks_hit + shared_blks_read)` near `0.99` warm is healthy.

## ClickHouse diagnostics with clickhouse-client (guidance)
- Bounded log scan: `system.query_log` with explicit time window and `query_kind` filter, selecting `query_duration_ms`, `read_rows`, `read_bytes`, `result_rows`, `memory_usage`, `exception_code`.
- Over-read: `read_rows` far above `result_rows` with no partition predicate means missing pushdown is the fix first. Confirm `WHERE` carries partition range and identity filters before aggregation.
- Parts and merges: active parts and bytes in `system.parts`, progress in `system.merges`. Rising parts with stalled merges is insert-rate or partition fault, not query fault.
- Mutations: `is_done` and `parts_to_do` in `system.mutations`. Count the predicate first to state blast radius before any `ALTER TABLE ... DELETE` or `UPDATE`.
- Bounds: confirm `LIMIT`, and where supported `max_execution_time`, `max_rows_to_read`. Prefer merged state or keyed `GROUP BY` with `argMax(..., ver)` over wide `FINAL`.

## Reading failures quickly
- `Seq Scan` on large hot table, selective predicate: missing index or stale stats; capture baseline before building.
- Invalid index after concurrent build: drop concurrently, fix cause, retry outside transaction block.
- Bloat unmoved by autovacuum tuning: long transaction pins horizon; find it in `pg_stat_activity`.
- Disk growth, healthy ingest: inactive slot retaining WAL, or missing TTL; check slots and lifecycle.
- Mutation backlog growing: stop mutations; use partition drop or TTL for whole-slice deletion.
- Pool exhaustion: slow query holds connections; bound pool, set queue timeouts, fix holder, do not raise `max_connections`.

## Evidence receipt for an ops change
Report only observed values: verbatim commands run with exact exit codes (including `pack`, `validate`, contract test); exact edited paths and compiled `INCODA.md` hash; before/after plan shape, mean time, buffer reads, rows scanned vs returned, lag bytes, parts/mutation counts; `Deviations:` field or none.
