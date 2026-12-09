# Layer 2: Compressed Skills and Decision Procedures (Postgres ClickHouse Ops)

## Procedure A: EXPLAIN ANALYZE and pg_stat_statements workflow (Postgres)
1. Rank offenders by `mean_exec_time * calls` and separately by total time in `pg_stat_statements`; record calls, rows, `shared_blks_hit`, `shared_blks_read`. A rare slow call and a constant moderate call need different fixes.
2. Reproduce with `EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)` on the exact predicate and parameters. Compare estimated with actual rows and node loop counts; an estimate off by orders of magnitude points at statistics (`ANALYZE`, extended stats) before indexes.
3. Read node by node: `Seq Scan` with a selective predicate suggests a missing or unusable index; nested loop with many loops makes per-loop cost dominate; sort spills point at `work_mem` or a better access path, evidenced by the `Sort Method` line. Cache ratio `shared_blks_hit / greatest(1, shared_blks_hit + shared_blks_read)` near `0.99` warm is healthy; a low ratio is an I/O or working-set problem, not a planner tweak.
4. Change one variable, rerun the same plan and the same `pg_stat_statements` slice, report before and after mean time, buffer reads and plan shape. A win on different parameters is no win.

## Procedure B: ClickHouse query_log, parts and merges analysis
1. Query `system.query_log` bounded by a time window, selecting `query_duration_ms`, `read_rows`, `read_bytes`, `result_rows`, `memory_usage`, `exception_code` and the query fingerprint. Always bound the log scan itself.
2. Split by shape: long duration with huge `read_bytes` and few `result_rows` means over-reading (missing partition pushdown); long duration with small reads means merge contention, mutations, or remote cost; many fast exceptions mean timeouts or memory limits, read `exception_code` first.
3. Check pressure: active part count and bytes per table in `system.parts`, progress in `system.merges`, mutation state in `system.mutations` (`is_done`, `parts_to_do`). Rising active parts with stalled merges is an insert-rate or partition-count fault, not a query fault.
4. Pushdown audit: `WHERE` carries the partition-key range and identity filters before aggregation, plus `LIMIT` and bounding settings. Prefer merged state or a keyed `GROUP BY` with `argMax` over the version column; reserve `FINAL` for small point lookups. Check: `read_rows` orders above `result_rows` with no partition predicate is fixed by the predicate first, tuning second.

## Procedure C: slow query triage (either engine)
1. Classify before tuning: wait-bound (locks, pool queue, replication), I/O-bound (buffer reads, `read_bytes`, cache ratio), CPU-bound (sort, hash, per-row expression cost), or plan-bound (wrong join order, missing index, stale statistics), evidenced by one number from Procedure A or B.
2. Wait first: check `pg_stat_activity` wait events and lock tree, or ClickHouse queue, merge and mutation state. Tuning a query that is waiting behind a long transaction wastes the change window.
3. Bound the blast radius: add or tighten the time window, key predicate and `LIMIT`, re-measure. Many incidents end here because the unbounded variant was the bug.
4. Propose exactly one structural fix with its cost (index build and write amplification, rollup build, partition change), its Layer 1 guard, and the re-measurement slice. Two simultaneous changes are unattributable.

## Procedure D: vacuum and replication diagnosis (Postgres)
1. Bloat per table from `pg_stat_user_tables`: `n_dead_tup`, `n_live_tup`, `last_autovacuum`, `last_autoanalyze`; dead ratio `n_dead_tup / greatest(1, n_live_tup + n_dead_tup)` above roughly `0.2` on a churn table with no recent autovacuum is actionable. Check freeze age on large tables.
2. Blocker check: oldest open transaction and any `idle in transaction` session in `pg_stat_activity`; one long transaction pins the horizon regardless of scale factors.
3. Fix: per-table autovacuum thresholds for hot tables, off-peak `VACUUM (ANALYZE)` for ordinary bloat, terminate or bound the blocker per policy. `VACUUM FULL` only in a planned rewrite window (Law 3).
4. Replication: primary `pg_stat_replication` lag streams and `sync_state`; standby replay lag against the primary LSN; primary `pg_replication_slots` for inactive slots and retained WAL. An inactive slot is stopped now, not after disk alerts. State the trend at two times, not one snapshot.

## Procedure E: safe schema change and backfill runbook
1. Preflight: baseline plan and counts (Law 1), valid backup reference (Law 6), `lock_timeout` and `statement_timeout` set, table size and lock class stated.
2. DDL: `CREATE INDEX CONCURRENTLY` outside a transaction block on live tables; validate `pg_index.indisvalid`; a failed build leaves an invalid index to drop concurrently before retry.
3. Backfill: key-range batches with stated size, commit per batch, throttle pause, persisted resumable cursor, progress count and lag check between batches; stop conditions named before starting.
4. Verify: per-range row counts, sample values, constraint validation, plan re-check. Rollback stated alongside: drop index concurrently or restore the prior definition, replay-safe under the stated version or key rule on ClickHouse.

## Procedure F: capacity checks (both engines)
1. Postgres growth: `pg_database_size`, largest tables and indexes by `pg_relation_size`, dead-tuple trend, WAL generation rate, connection count against the pool budget (Law 5), cache hit ratio trend. Project days to disk full from the growth slope, not current size alone.
2. ClickHouse growth: `system.parts` bytes and active parts per table and partition, merge backlog in `system.merges`, mutation backlog in `system.mutations`, TTL drop schedule versus ingest rate, `system.query_log` read-bytes trend for top shapes.
3. Retention arithmetic: ingest rate times retention window equals steady-state bytes; state the window and check the projection against provisioned disk with headroom for merge temporary space. No window or denominator, no capacity claim.
4. Headroom verdict: one line per resource (disk, connections, parts, lag, vacuum horizon) with current value, threshold, and time to threshold at the measured slope. No slope means labelled unprojected, not safe.

## Procedure G: route the task to Postgres or ClickHouse first
1. Name the access shape: point lookup, transactional write, wide scan, aggregation, retention expiry, backfill, or repeated scheduled aggregate.
2. Apply the Law 8 matrix: transactional shapes to Postgres; scan, aggregation and TTL shapes to ClickHouse; repeated aggregates to a rollup.
3. If a shape fits neither (routine updates on ClickHouse is the classic case), state the cost and the alternative instead of forcing the fit.
4. Only then run Procedure A or B on the routed engine.

## Procedure H: connection and cache tuning check
1. Pool arithmetic: total app pool size across instances against the server budget minus reserved admin and replication connections; an over-sum is fixed with bounded pools and queue timeouts, not a larger `max_connections`.
2. Cache check: Postgres hit ratio over a stated window; ClickHouse `read_bytes`, marks read and duration for the same shape before and after any mark cache, uncompressed cache or `max_memory_usage` change.
3. Memory multiplication: `work_mem` times expected concurrent sorts or hashes, and per-query ClickHouse memory times concurrent queries, checked against instance memory. A knob raised without this multiplication is an outage-sized guess.
4. Change one knob, hold the workload slice constant, report both numbers, revert shape (the prior value) named before the change.
