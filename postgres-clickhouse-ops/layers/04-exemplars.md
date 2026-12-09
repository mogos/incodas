# Layer 4: Contrastive Exemplars and Pre-Flight Anchor (Postgres ClickHouse Ops)

## Exemplar A: GOOD indexed pooled lookup vs BAD guess-and-add-index
- GOOD: PK point lookup via bounded pool shows `Index Scan` in `EXPLAIN (ANALYZE, BUFFERS)`, estimated matches actual rows, healthy cache ratio; `pg_stat_statements` confirms stability, no new index, pool unchanged.
- BAD: lookup called slow on app latency alone, second index added on hot column, pool raised. No baseline, so write amplification rises and connection holder stays hidden.

## Exemplar B: BAD unbounded scan vs GOOD pushed-down aggregate
- BAD: `SELECT *` over hot Postgres table, or unbounded ClickHouse aggregate with no partition predicate, sort/limit in client. Scanned dwarfs returned; buffers and `read_bytes` explode.
- GOOD: access-key predicate and time window in `WHERE`, named columns, `LIMIT`; compare rows scanned vs returned before claiming structural win.

## Exemplar C: BAD unbounded mutation vs GOOD counted lifecycle
- BAD: `ALTER TABLE t DELETE WHERE event_time < cutoff` over most parts with no counted preview, or unqualified Postgres `DELETE` under load. Backlog/lock queue found after start; rollback unstated.
- GOOD: `SELECT count()` on exact predicate first, partition drop/TTL for whole-slice expiry, remaining DML in key-range batches with `lock_timeout`, `statement_timeout`, resumable cursor, lag stop condition.

## Exemplar D: BAD blocking index build vs GOOD concurrent build
- BAD: plain `CREATE INDEX` mid-incident on live hot table in transaction block queues writers; success claimed on return, not re-plan.
- GOOD: baseline proves scan removed, `CREATE INDEX CONCURRENTLY` outside transaction off-peak, `pg_index.indisvalid` checked, same plan/slice re-run. Failed build: drop invalid index concurrently, retry.

## Exemplar E: GOOD vacuum/replication diagnosis vs BAD full rewrite
- GOOD: dead-tuple ratio trended at two times, pinning `idle in transaction` named, per-table autovacuum tuned, lag checked in time and WAL bytes on primary and standby.
- BAD: `VACUUM FULL` on live hot table for bloat (strongest lock, least evidence) while inactive slot retains WAL toward disk-full.

## Exemplar F: BAD pool fix vs GOOD bounded pool
- BAD: raise `max_connections`, grow app pools to client count. Latency queues in database, per-connection memory multiplies, slow holder never named.
- GOOD: pool sized to stated capacity with queue/statement timeouts, holder found in `pg_stat_statements`/`pg_stat_activity`, PgBouncer transaction mode only after checking `SET`, advisory locks, `LISTEN`.

## Exemplar G: GOOD proven recovery vs BAD untested backup
- GOOD: base backup cadence, WAL archiving, retention, recovery granularity named, backed by isolated restore drill with smoke counts and duration. ClickHouse TTL and backup retention on one timeline.
- BAD: backup called safe on job success, never restored, TTL shorter than promised recovery window silently caps PITR.

## Exemplar H: BAD merge pressure ignored vs GOOD bounded ingest and TTL
- BAD: tiny-flush inserts into daily partitions, no TTL; `system.parts` climbs, merges stall, wide `FINAL` hides duplicates.
- GOOD: batched flush, monthly `toYYYYMM(event_time)`, `TTL ... INTERVAL <window> DELETE`, read `system.parts`/`system.merges` first; `GROUP BY` with `argMax(..., ver)` for dedup reads.

## Pre-Flight Anchor (check before emitting)
1. Baseline: plan shape, rows scanned vs returned, buffer reads, ranking query named offender.
2. Destructive guarded: counted predicate, narrow bound, `lock_timeout`/`statement_timeout`, partition/TTL preferred, rollback stated.
3. Index safety: `CREATE INDEX CONCURRENTLY` outside transaction on live tables, validity checked, invalid cleanup named.
4. Vacuum/replication: dead-tuple trend, pinning transaction, lag time and bytes, inactive slots, each with threshold and first action.
5. Partition/TTL named: bucket/bound stated, retention aligned with backup retention, default partition not silently accumulating.
6. Pool bounded: size, timeouts, queue behaviour stated; slow holder fixed before capacity raise.
7. Recovery proven: restore drill evidence or explicit unproven label; regenerated with `pack --slug postgres-clickhouse-ops`, validated exit `0`, contract test exit `0`, zero em dashes, zero host paths.
