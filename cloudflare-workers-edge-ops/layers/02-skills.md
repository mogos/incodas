# Cloudflare Workers Edge Ops Skills

## 1. Traffic and Binding Classification

- Classify every route by cacheability and key variance, data sensitivity and residency, consistency need (KV eventual, D1 relational, R2 large objects, Durable Object serialized, Queue deferred), CPU, memory, and subrequest budget, and idempotency requirement. Record classes in route and wrangler config.
- Inventory bindings per environment: type (KV, D1, R2, Queue, Durable Object, service, secret), binding name, target dataset, namespace, bucket, queue, or service, environment, and least-privilege scope. An unlisted binding is an unreviewed dependency; a code reference with no declaration is a deploy blocker.
- Map each write path to its atomicity owner: D1 transaction, single Durable Object, or dedup record plus idempotent consumer. A write path with no named owner is a race awaiting traffic.
- Mark which work is blocking CPU work. If a handler does large synchronous computation, that route class is misassigned until the work moves to a queue consumer over chunks, a Durable Object, or a service binding.

## 2. Failure-Mode Routing Matrix

- Slow or CPU-heavy handler, healthy data: split work to a queue consumer or Durable Object, stream bodies. Do not retry the same heavy computation.
- CPU exhausted errors on one route: blocking work on the request path hit the plan CPU limit. Chunk the work, move it to a consumer with its own budget, and reject oversize payloads fast. Do not raise the payload and hope, and do not hide the work in ctx.waitUntil, which grants no budget.
- Cache serving another principal or poisoned bodies: roll key version, purge, audit variance. Do not mask a variance bug with a short TTL.
- KV inconsistent after concurrent writes: structural read-modify-write race. Move the invariant to a Durable Object or D1 transaction. Do not add retries or sleeps to an eventually consistent store.
- Large media or blobs slow, stale, or failing in KV: wrong store. Move objects to R2 through the R2 binding with versioned keys and streaming or multipart handling. Do not fetch R2 content over a public URL when the binding exists, and do not treat R2 as a relational store or lock.
- Duplicate side effects from queue redelivery: consumer not idempotent or dedup checked after the effect. Fix dedup and ack ordering. Do not claim exactly-once.
- Queue retry storm, consumer saturating, poison message looping: immediate or unbounded retries without backoff. Set finite max retries, exponential backoff with jitter, dead-letter with alerts, and classify deterministic failures out of the retry path. Do not retry on a throttle signal without honoring its delay.
- Isolate memory errors under load: find the unbounded collection or buffered body, bound or stream it. Do not plan around a platform cap you cannot change.
- Preview works, production fails: diff wrangler environments first (binding identifiers, vars, secret presence, routes, compatibility date), then code.
- Secret found in wrangler config, plain vars, source, logs, or a cache entry: treat as exposed. Move it to a per-environment secret binding, rotate the old value, redeploy, verify the old credential fails. Deleting the line without rotation does not close the exposure.
- One Durable Object entity slow, others fine: serialized actor plus long work in the gate. Bound handler work, move slow work out, check alarm and hibernation wake. Do not shard one entity across actors and call it one state.
- Durable Object alarm or handler repeats an effect after a crash or redelivery: missing idempotency record inside the actor. Check and write the dedup key transactionally with the effect in object storage, return the stored result on replay. Do not rely on the input gate alone across crashes and retries.
- WebSocket clients drop on idle: hibernation wake lost in-memory connection state. Rebuild from attachment or durable storage on wake; test real idle gaps.
- Health checks green but users failing: readiness is lying. Compare probe targets against real binding, pool, and saturation signals; confirm probes are not taking a protected shortcut healthy traffic lacks.

## 3. Triage Playbook: Cache Poisoning

1. Confirm scope: which key, which variance dimension (user, tenant, authorization, locale, currency), which datacenters, and whether your Worker stored the body via the Cache API or a subrequest response was cached.
2. Stop the bleed: roll the cache key version for the route, purge known poisoned keys, bypass cache for the route until variance is fixed. Record this as an operator action, not a deploy.
3. Find the leak: compare two principals' requests against the constructed key and cached headers. The defect is a dimension in the response but absent from the key, or a personalized body stored under a shared key.
4. Enforce do-not-cache for error, unauthorized, and Authorization-dependent responses unless key and policy prove sharing safe. Add tests replaying one principal's key as another.
5. Verify recovery: request as each affected principal, confirm distinct correct bodies and expected hit behavior, confirm only the rolled key version is written.

## 4. Triage Playbook: KV Read-Modify-Write Races

1. Prove the shape: two writers read the same KV value, both compute from it, the later put overwrites the earlier update. Silent lost updates with no errors are the signature.
2. Assign the correct owner: per-entity serialization to one Durable Object; relational invariants to D1 transactions and constraints; read-mostly config stays in KV but loses read-modify-write.
3. Migrate writers and readers together behind a compatible shape: write the new authoritative store, cut over by key version, retire KV writes. Writing both stores with no single owner recreates the race.
4. Remove retry-and-sleep over KV puts and any in-isolate mutex claiming to fix this. State the residual KV staleness window in the feature contract.
5. Verify under concurrency: parallel writers on one entity, assert the final state follows the new owner's serialization rule, assert no lost-update path remains.

## 5. Triage Playbook: Duplicate Queue Deliveries and Retry Storms

1. Establish evidence: group consumer logs by dedup or message ID and show one logical operation executed twice, or show offered load multiplying after redeliveries. Distinguish producer duplicates (published twice) from delivery duplicates (one publish, two deliveries) and from retry amplification (immediate redelivery of a failing message).
2. Fix the consumer: check dedup before the effect, write dedup atomically with the effect where the store allows, ack only after both are durable. Carry the idempotency key into external systems whose effects cannot share the dedup store.
3. Fix the producer: one stable dedup key per logical operation, generated before publish and reused on publish retries. Regenerating per attempt defeats dedup.
4. Bound retries: confirm finite max retries, exponential backoff with jitter honoring throttle delays, dead-letter handling, and alerting. A poison message must not burn budget for healthy messages indefinitely, and deterministic failures must not consume the retry budget.
5. Verify by replay: redeliver a captured batch including a poison message, assert one logical effect per dedup key, bounded retry count with backoff, ack only after durable records, and correct dead-letter behavior.

## 6. Triage Playbook: Isolate CPU and Memory Limits

1. Localize growth: separate CPU exhausted from memory exceeded and from wall-clock waits, and correlate each with route, payload size, and subrequest fan-out in Workers Logs and traces.
2. Remove blocking work from the request path: chunk heavy computation into a queue consumer, a Durable Object, or a service binding; stream bodies instead of buffering; reject oversize payloads fast at the edge.
3. Bound and paginate: bound in-memory collections, paginate list and query results, keep per-request structures request-scoped, and audit module-level maps and caches for caps or eviction.
4. Rebalance what does not fit: pass chunk identifiers to consumers instead of whole payloads, so each invocation stays inside its plan CPU and memory budget.
5. Verify with load evidence: replay peak payload and concurrency in preview, record CPU versus memory versus wall-clock exhaustion separately, confirm the redesigned route reduced the failing budget class, and confirm no partial side effect occurred on rejection.

## 7. Triage Playbook: Stale Preview Config and Hardcoded Secrets

1. Freeze and diff: effective wrangler config for preview and production (binding names and target identifiers for KV, D1, R2, queues, Durable Objects, and services, vars, secret presence without values, routes, compatibility date and flags), field by field. The differing field is the first suspect.
2. Check identity confusion: preview bindings on production datasets, preview deploys capturing production routes, missing preview secrets triggering fallbacks, one-environment-only compatibility flags. Each mimics an application bug.
3. Audit secrets: search committed wrangler config, plain vars, source, KV and R2 entries, logs, and cache entries for credential-shaped values. Any hit is an exposure: move it to a per-environment secret binding, rotate it, redeploy, verify the old value fails, and give preview its own least-privilege secret.
4. Align explicitly: per-environment values in reviewed config, not defaults or unreviewed dashboard state; preview identities denied production data unless a stated read-only need exists.
5. Redeploy preview from corrected config and rerun the unchanged scenario. Still failing means config was not the cause; resume code debugging with evidence. Prevent recurrence with the environment diff and secret-presence check in the deploy checklist.

## 8. Deploy, Rollback, and Exercise Workflow

1. State the hypothesis: bindings touched, secret names touched (presence only), data shapes changed, cache key versions, queue schemas and retry settings, rollback trigger.
2. Baseline preview against production-matched config; exercise cache hit and miss, duplicate delivery, poison message dead-lettering, and relevant isolate CPU and memory limits; promote the identical artifact and config.
3. Name rollback targets in advance: previous Worker version, cache key version, wrangler config. Rehearse rollback, including D1, KV, and R2 shapes staying compatible during the window.
4. Watch distinct signals after deploy: cache mix per route, CPU and wall-clock exhaustion, memory errors, queue depth, retry counts and dead-letter growth, Durable Object errors and alarm retries. One blended error rate hides which budget or binding failed.
5. Retune one parameter per round (one TTL, bound, batch size, retry cap, or compatibility change) and record before, during, and after numbers. Without them, the result is anecdote.
