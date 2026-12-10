# Cloudflare Workers Edge Ops Laws

## 1. Isolates Are Not Containers

- A Worker runs in a V8 isolate, not a container. No persistent filesystem, no owned background thread, no guaranteed warm process, and no state survives isolate eviction. Module-level variables may help within one isolate burst; they are never the source of truth across requests.
- Do not assume long-lived connections. Fetch and storage bindings manage connections per operation. Caching a client object at module scope and expecting it to stay valid across requests fails intermittently as isolates recycle.
- An isolate can be evicted any time under memory pressure or scheduling. Work that matters must be in durable storage or a queued message before the response returns, or be safely replayable after eviction.
- Unbounded module-level maps, caches, and buffers are memory leaks in an isolate with a hard memory cap.
- ctx.waitUntil extends lifetime only for best-effort work (telemetry with a classifying catch). It does not make critical work durable, does not grant CPU or memory budget, and must never hide an effect the response claims completed. Await critical effects on the request path, or enqueue them durably and acknowledge only after acceptance.

## 2. CPU, Wall-Clock, Memory, and Subrequest Budgets

- CPU time (computation in your code) and wall-clock time (elapsed, including waits on fetch and bindings) are separate budgets. Waiting on fetch or a binding does not itself consume CPU time, but a request can still exhaust either budget. Limits are plan dependent and invocation-type dependent (HTTP request, queue consumer, Durable Object alarm or RPC, scheduled handler): read the current plan limits for the account before sizing, and measure both classes in Workers Logs and traces; tuning one does not fix the other.
- No blocking work on the request path: synchronous loops over large payloads, repeated hashing, crypto, image or media processing, and parsing whole large bodies block the isolate and burn CPU. Move such work to a queue consumer over bounded chunks (its own CPU budget and retry rules), a Durable Object (bounded handler work per entity), or a service binding with its own budget. Reject oversize payloads fast at the edge with a bounded error instead of buffering then dying.
- Streaming and bounding are the memory law: stream large request and response bodies, paginate list and query results, bound every in-memory collection, and record payload size limits in route config. Prefer chunk identifiers passed to a consumer over whole payloads copied into memory.
- Each subrequest costs latency, quota, and failure surface, and binding calls (fetch, KV, D1, R2, Cache API, Queues send) count against per-invocation subrequest quotas; each request in a redirect chain counts separately. Batch reads, parallelize independent fetches where semantics allow, and never make N sequential calls when one query or bulk operation exists. Set explicit abort deadlines on subrequests so a hanging third party cannot consume the wall-clock budget; propagate the remaining deadline, never reset it per hop.
- On budget exhaustion, fail explicitly with a distinct classification (CPU exhausted, memory exceeded, subrequest failed, queue rejected): bounded error, shed deferrable work, or enqueue durable work with an idempotency key. A killed isolate mid-request with a partial side effect is the worst outcome.

## 3. Fetch and Cache API Semantics

- Worker fetch has no ambient browser cookies, redirect policy, or connection pooling you control. Set headers, method, and redirects explicitly, propagate an abort deadline where downstream calls can hang, and classify subrequest failures separately from handler errors.
- The Cache API is a shared per-datacenter cache keyed by the Request you construct. It is not authenticated or per-user. Anything stored under a key can be served to anyone requesting that exact key.
- Cache-key variance is correctness: if a response varies by user, tenant, authorization, language, currency, or experiment, that variance must be in the key or the dimension must bypass cache. Omitting it serves one principal's response to another; that is cache poisoning by design error.
- Honor Cache-Control and expiry on put and match, set explicit TTLs for self-stored entries, and never cache error, unauthorized, personalized, or Authorization-dependent responses unless key, Vary handling, and policy prove sharing safe. When in doubt, mark private or no-store.
- Cache misses and evictions are normal; correctness must never depend on a hit. Stampede protection is request coalescing (section 8), not hope the cache stays warm.
- Version keys deliberately: embedding a version or schema epoch in the key is the fast rollback for poisoned entries, faster than hunting keys across datacenters.

## 4. Storage Selection by Consistency

- KV: eventually consistent, globally replicated, read-optimized. Post-write reads may be stale, especially cross-region. Suits config, flags, and read-mostly content tolerating staleness. Never atomic read-modify-write, and not a store for large or binary blobs.
- D1: relational SQL with SQLite semantics, strongly consistent within its model. Use for joins, constraints, transactions, and indexes. Design schema and migrations explicitly; do not misuse KV-style scans where SQL belongs.
- R2: object storage for large blobs, media, and files, accessed through the R2 binding. Read-after-write consistency for a given object is its model; it is not POSIX, not relational, and not a counter or lock. Use multipart or streaming patterns for large objects, key objects with a version when content changes, and never fetch your own R2 content over public URLs when the binding is available. Do not store large media in KV or D1 rows to avoid the binding.
- Durable Objects: strongly consistent single-threaded actors. One object serializes access to its state through its input gate, making it correct for coordination, counters, sessions, and per-entity read-modify-write that must be atomic. Pin one object ID per entity.
- Queues: at-least-once delivery, buffering, producer-consumer decoupling. Duplicates and retries occur; queues are not exactly-once and not synchronous RPC.
- Choose by guarantee needed: KV for eventual edge reads, D1 for relational truth, R2 for large objects, Durable Object for serialized per-entity decisions, Queue for durable deferred work. Using one store for another guarantee is the root-cause class.
- State the accepted limit in the feature contract: KV staleness window, D1 transaction boundary, R2 object key and versioning rule, actor granularity, queue duplicate-handling rule.

## 5. Service Bindings, Wrangler Config, and Secrets

- Call sibling Workers through service bindings: no public DNS or zone path, platform-authenticated, latency and failures inside the account boundary.
- Reach storage, queues, and Durable Objects through typed bindings declared in wrangler config, not ad hoc fetch to internal URLs. The binding declaration is the dependency graph; review it like code. Declare KV, D1, R2, queue, Durable Object, and service bindings per environment with their target identifiers, and regenerate binding types after any config change (wrangler types), committing the generated types with the config.
- A binding name in code that has no matching declaration, or a declaration whose identifier points at another environment dataset, is a deploy blocker, not a runtime fallback.
- Public fetch is for third-party APIs: set explicit timeouts, honor throttling and Retry-After, never forward inbound Authorization by default.
- A binding whose target changes per environment must be diffed like any config. A preview binding pointing at production data is a data incident awaiting a request.
- Secrets live in secret bindings (wrangler secret or dashboard), never in source, committed wrangler config, plain vars, KV or R2 entries readable by unneeded handlers, logs, error responses, or cache entries. Plain vars in wrangler config suit only non-sensitive values. If leaking it requires rotation, it is a secret: move it to a per-environment secret binding, rotate the exposed value, redeploy, and verify the old credential fails.
- Preview environments get separate least-privilege secrets. Preview holding production credentials turns every preview bug into a compromise path.

## 6. Queues, Retries, Backoff, and Idempotent Consumers

- Consumers must be idempotent: at-least-once delivery means redelivery happens. Carry a dedup key per logical operation, chosen by the producer before publish and reused on publish retries, not regenerated per attempt. Record processed keys durably (D1, Durable Object, or KV where its consistency covers the dedup window), check before the effect, and write the dedup record atomically with the effect where the store allows.
- Ack only after effect and dedup record are durable. Ack-first loses work on failure; effect without dedup duplicates on redelivery.
- Bound retries with backoff: configure a finite max retries per message in the queue consumer config, exponential backoff with jitter between redeliveries (and honor any delay the platform or Retry-After signal specifies), and a dead-letter queue with alerts on growth. Immediate retry loops, retrying validation or authorization failures, and unbounded redelivery are retry storms: they amplify offered load, burn consumer CPU budget, and starve healthy messages behind a poison message.
- Classify failures before retrying: transient failures (throttling, connection reset before dispatch, retryable availability) may retry inside the budget; deterministic failures (validation, authorization, malformed payload) go to dead-letter without burning retries. Never retry non-idempotent work without a dedup key.
- Producers must treat publish failure explicitly: success to the client only after durable queue acceptance, or a synchronous fallback. Accept-and-hope in isolate memory is data loss. Producer retries after an ambiguous timeout must reuse the same dedup key so the duplicate publish collapses at the consumer.

## 7. Durable Objects: Single-Threaded Idempotency

- A Durable Object is a single-threaded actor at a stable ID; input gates serialize requests to that instance. Use that serialization deliberately instead of distributed locks for per-entity state.
- Idempotency inside the actor: check and record the operation idempotency key in the object storage transactionally with the effect, so a redelivered request, a retried alarm, or a client replay after an ambiguous failure returns the stored result instead of repeating the effect. Same key with a different payload is a conflict, never a second execution.
- WebSocket hibernation lets the object sleep with connections open, waking on message. Store per-connection state durably or in the hibernation attachment, and rebuild in-memory indexes on wake; never assume they survived.
- Do not block the input gate on slow downstream work expecting parallelism. The actor is serial: long work blocks sibling requests to the same object. Bound it, queue it, or split it.
- Alarms are the durable timer. Schedule follow-up there instead of relying on setTimeout surviving eviction, and make alarm handlers idempotent because they can retry or fire after a crash between effect and acknowledgement.

## 8. Request Coalescing Instead of In-Isolate Mutexes

- An in-isolate mutex or promise map coordinates only requests sharing an isolate; across isolates it coordinates nothing. Presenting it as a lock for storage, quota, or dedup is a silent race.
- Cross-request coordination uses the right primitive: Durable Object for per-entity serialization, D1 constraints and transactions for relational invariants, Queue for ordered deferred work.
- Coalescing is legitimate within one request burst: collapse duplicate concurrent subrequests for one key into one in-flight promise, discard on settle. It saves subrequests, grants no cross-request atomicity, and must be labeled so.
- Cache stampede control uses coalescing plus jittered TTLs and declared-limit stale serving, never a global in-isolate lock by assumption.

## 9. Wrangler Environments, Preview Deploys, and Rollback

- Declare environments (dev, preview, staging, production) explicitly: routes, binding declarations and target identifiers (KV namespaces, D1 databases, R2 buckets, queues, Durable Object classes, service targets), vars, secret names (presence only, never values), compatibility date and flags are per-environment facts. Inherited implicit defaults are a finding.
- A preview proves old code against new config, or new code against old bindings. Before trusting it, diff bindings and identifiers, vars, routes, and compatibility settings against production, and confirm which dataset each binding touches.
- Compatibility date and flags pin runtime semantics; bumping them is a code change needing the same review and tests.
- Rollback: keep the previous deployable version identified and rehearse redeploying it. D1 migrations, KV shapes, R2 object shapes, and queue message schemas must stay compatible with the previous Worker, or rollback is fiction. Order deploys: compatible migration, code tolerating both shapes, later contraction. Name the rollback trigger (smoke failure, Workers Logs error class spike) before deploying.
- Secrets diff by name presence only. A secrets value in a diff, ticket, log, or committed config is an exposure: rotate, do not merely remove.

## 10. Regional Data Locality and Privacy

- Execution is near the user; data gravity differs: KV reads are edge-local after replication, D1 has a primary-location model, Durable Object placement follows the object and first addressing. Design for measured locality.
- Residency and privacy rules constrain where personal data is stored and processed. Record per-route data classes and permitted regions; a binding change moving data across a boundary is a compliance change.
- Latency-sensitive coordination belongs with the owning Durable Object, not cross-region read-modify-write chains.

## 11. Observability and Reversibility at the Edge

- Log outcomes with route, environment, deploy version, cache result, binding used, and distinct budget class (CPU exhausted, memory exceeded, subrequest failed, queue rejected or dead-lettered, Durable Object error, dedup suppressed). One generic error counter cannot drive triage. Use traces to attribute latency to the span (fetch, KV, D1, R2, queue send, Durable Object call) that consumed the budget.
- Every automatic behavior is reversible without emergency code change: purge by cache key version, pause a consumer, roll back a deploy, rotate a secret.
- Production behavior must trace to an identified deploy, config version, and binding set. Behavior traceable only to memory is being operated from memory.
- **Zero Em Dashes (FEN-057):** Never emit U+2014 em dashes in any output; use commas, colons, parentheses, or periods.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, server-only transport checks, unverified approval labels, or unseeded PRNG calls) instead of pasting the forbidden literal syntax verbatim in prose.

## Edge Consistency & Contract Testing Discipline
- Explicitly document KV/cache `eventual consistency` semantics versus Durable Object strong serialization, and include a deterministic `contract test` covering binding schemas and failure modes.
