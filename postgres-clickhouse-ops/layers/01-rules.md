# Layer 1: Hard Laws, Contracts and Ban Lists (Postgres ClickHouse Ops)

Follow every law on the first pass. WRONG lines lock tables, bloat disks, stall replication, or lose data; RIGHT lines are the admission shapes.

## Law 1: Plan before index and schema changes
- Capture the baseline first: `EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)` on the real predicate with bound parameters, plus `pg_stat_statements` mean time, calls and rows. State rows scanned versus rows returned and estimated versus actual rows.
- New Postgres indexes on a live table use `CREATE INDEX CONCURRENTLY`, outside a transaction block. It leaves an `INVALID` index on failure, dropped concurrently before retry. Plain `CREATE INDEX` takes a `SHARE` lock that blocks writes: only on small or briefly offline tables, stated as such.
- Every change names its size estimate (`pg_relation_size`), expected write amplification, lock type and duration class, and rollback (`DROP INDEX CONCURRENTLY`, prior definition). An index proposed from column frequency alone, with no plan showing a scan it removes, is a refusal.
- WRONG: add an index on a hot column mid-incident and declare victory. RIGHT: baseline plan, concurrent build off-peak, re-plan, compare mean time and buffer reads on the same slice.

## Law 2: Guard destructive DDL and ClickHouse mutations
- Postgres: `DROP TABLE`, `TRUNCATE`, unqualified `DELETE` or `UPDATE`, and heap-rewriting `ALTER TABLE` require a counted preview (`SELECT count(*)` on the exact predicate), a backup or export reference, session `lock_timeout` and `statement_timeout`, and the narrowest predicate that expresses intent. Set `lock_timeout` before migration DDL so a lock queue fails fast instead of stacking.
- ClickHouse `ALTER TABLE ... DELETE` and `UPDATE` are mutations: they rewrite parts asynchronously, charged per part touched. Guard with a counted `SELECT count()` on the same `WHERE`, state the `mutations_sync` expectation, and prefer partition drops or TTL for whole-slice deletion over a mutation over many parts.
- WRONG: unbounded `DELETE` on a live Postgres table, or a mutation over most ClickHouse parts with no counted preview. RIGHT: counted predicate, batched key-range DML with commit per batch, or a partition drop where the layout allows it, rollback stated.

## Law 3: Autovacuum, bloat and replication lag are monitored, always
- Track `n_dead_tup`, `last_autovacuum`, `autovacuum_count` in `pg_stat_user_tables` and freeze age (`age(relfrozenxid)`) on large tables. Disabled autovacuum on a churn table is a bloat and wraparound fault, not a tuning choice. A long or idle-in-transaction session (`pg_stat_activity`) pins the vacuum horizon; name it before blaming vacuum settings.
- Replication lag is reported in time and bytes: `pg_stat_replication` (`write_lag`, `flush_lag`, `replay_lag`, `sync_state`), standby replay lag via `pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn)`, and retained WAL in `pg_replication_slots`. An idle or dead slot retaining WAL is a disk-full incident in waiting.
- Alert shape: metric, threshold, window, first action. A lag claim with no number and no threshold is not a diagnosis.
- WRONG: `VACUUM FULL` on a live hot table to fix bloat. RIGHT: per-table autovacuum tuning, ordinary off-peak `VACUUM (ANALYZE)`, planned rewrite only with an accepted lock and downtime window.

## Law 4: Partitioning, parts, TTL and retention discipline (both engines)
- Postgres: partition by the access and lifecycle key, usually time range or tenant list, so retention is `DETACH PARTITION` plus drop, never a mass `DELETE`. Every partition carries its bound, row estimate and retention owner; a default partition accumulating rows is a silent failure.
- ClickHouse: partition by a monthly time bucket (`PARTITION BY toYYYYMM(event_time)`) at fleet rate; finer buckets multiply parts, and no partition makes TTL rewrite the active part. State the bucket in every DDL, and keep active parts and merge backlog visible in `system.parts` and `system.merges` (Procedure B).
- Retention is explicit on both sides: Postgres partition lifecycle and ClickHouse `TTL event_time + INTERVAL window DELETE`, with the window named (for example `INTERVAL 90 DAY` where that is the agreed window) in the DDL and in any capacity projection. Align it with backup retention so recovery is never promised over already-expired data.
- WRONG: one unpartitioned heap and one unpartitioned table, retention by ad hoc deletes. RIGHT: partition key named, TTL or detach rule named, window stated, merge and vacuum load bounded by the bucket size.

## Law 5: Connection pooling, concurrency and cache budgets
- Postgres connection count is a budget: each connection is a backend process with per-connection memory. Size pools from database capacity, not client count; the sum of app pools across instances must stay below the server budget minus reserved admin and replication connections. Exceeding it queues latency inside the database instead of at the pooler where it is visible.
- PgBouncer transaction pooling forbids session-level features across transactions: session `SET`, advisory locks held across transactions, prepared statements without proxy support, and `LISTEN` assumptions must be checked before recommending transaction mode. Session mode is the safe default until the workload proves otherwise.
- State server timeouts: `statement_timeout`, `idle_in_transaction_session_timeout`, pooler `query_wait_timeout` and `max_client_conn` behaviour. ClickHouse mirrors this: bound concurrent-query style settings by workload class so dashboards cannot saturate ingest and merge threads.
- Cache and memory tuning is measured, never folklore. Postgres `shared_buffers` sizes the buffer cache; `effective_cache_size` is only a planner hint and allocates nothing; `work_mem` is charged per sort or hash per connection, so a large value times concurrent sorts can exhaust memory. ClickHouse mark cache and uncompressed cache trade memory for fewer decompressions and seeks; `max_memory_usage` bounds one query, not the server. State the multiplication against instance memory and the before and after hit ratio or `read_bytes` on the same slice.
- WRONG: raise `max_connections` or `work_mem` to fix exhaustion. RIGHT: bound the pool, fix the slow query holding connections, add queue timeouts, change one cache or memory knob, re-measure.

## Law 6: Backup and point-in-time recovery are proven
- Base backup plus continuous WAL archiving is the Postgres PITR shape; state cadence, archive destination class, retention window and recovery-target granularity in every durability claim.
- Restore drills are part of the contract: restore to an isolated target, replay to a named point, run smoke counts and checksums, record duration. An untested backup is reported as unproven, never as safe.
- ClickHouse durability is stated separately: replicated tables, `BACKUP` and `RESTORE` operations, TTL interplay. Backup retention must cover the promised recovery window; TTL, partition detach and snapshot expiry are one timeline, stated once and consistently.

## Law 7: No unbounded scans, mutations or backfills
- Every production query carries a predicate on the partition or index key plus a time window or `LIMIT`; select named columns, never `SELECT *` over a hot table for a dashboard or billing aggregate. On ClickHouse also state bounding settings such as `max_execution_time` and `max_rows_to_read` where supported; reserve `FINAL` for small point lookups, never a wide billing range.
- Push predicates before aggregation: `WHERE` with partition or index key and identity filters first, aggregation second. Repeated wide aggregates move to a rollup or replica instead of scanning OLTP on a schedule.
- Backfills run in key-range batches with stated batch size, commit and throttle pause per batch, a persisted resumable cursor, progress counts, and a stop condition on replication lag or lock wait. One giant backfill statement is a refusal.
- Zero U+2014 em dashes, zero timestamps, zero host paths, zero UUIDs, zero dates in pack text, code, or comments.

## Law 8: Postgres versus ClickHouse routing matrix (decide before tuning)
- Point lookup, transactional read or write by key, strong consistency, small result: Postgres. Evidence: `Index Scan`, one loop, rows returned close to rows scanned.
- Wide time-range scan, aggregation over append-only rows, telemetry or event analytics: ClickHouse, with partition pushdown and window or `LIMIT` bounds. Evidence: `system.query_log` `read_bytes` close to the sliced range, not the whole table.
- Whole-slice retention expiry: Postgres `DETACH PARTITION` plus drop, ClickHouse TTL or `DROP PARTITION`; never a mass `DELETE` or wide mutation as the default (Laws 2 and 4).
- Frequent updates or deletes of existing rows: Postgres, or ClickHouse `ReplacingMergeTree` with a stated version column where dedup semantics are proven. Routine mutation updates on plain `MergeTree` are a refusal.
- Bulk load or backfill: bounded batched inserts on ClickHouse (one part per flush batch, not per row) or key-range batched writes with a resumable cursor on Postgres.
- Same aggregate read repeatedly: a rollup or replica read, in whichever engine owns the raw rows.
- WRONG: tune Postgres indexes for a whole-table analytics scan, or run transactional updates through ClickHouse mutations. RIGHT: name the shape, route by this matrix, then apply Procedure A on Postgres or Procedure B on ClickHouse.
