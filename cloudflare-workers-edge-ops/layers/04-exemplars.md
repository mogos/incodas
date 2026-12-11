# Exemplar Patterns: Wrong -> Right

## Pattern 1: Rate limiting counters

### BAD: module-global counter in the Worker isolate

A handler keeps `let count = 0` at module scope and increments it per request, rejecting once a threshold is passed. Walkthrough of the failure: the isolate is one of many edge isolates serving the same zone, any isolate can be evicted and replaced at any time, and concurrent requests interleave between increments. Three independent defects follow. First, the counter is per-isolate, so a client spraying across colos gets the threshold multiplied by the isolate count. Second, eviction resets the counter to zero, so a restart silently grants a fresh budget. Third, the read-check-increment sequence races under concurrency, so simultaneous requests all observe the pre-increment value. The limit looks correct in a single-isolate local test and enforces almost nothing in production.

### GOOD: Durable Object actor owns the counter

Route the rate-limit key (for example client identity plus route class) to a single Durable Object instance via its deterministic identifier, and let that actor hold the window state in its own storage. Walkthrough: every request for one key lands on the same single-threaded actor, so increments serialize in arrival order with no race; the actor either accepts and increments atomically within one handler invocation or rejects with a retry-after hint; state persists in the actor's storage across evictions because the actor is re-instantiated from stored state, not from a module variable. The throughput cost is real (one actor per key serializes that key's checks), so keys are kept fine-grained and the check stays inside the request's latency budget; hot global keys are sharded by a documented key suffix rather than by hoping isolates agree.

## Pattern 2: Shared mutable state through KV

### BAD: KV read-modify-write as a counter or lock

A handler reads a KV value, adds one, writes it back, and treats the result as a counter, a stock level, or a uniqueness lock. Walkthrough: KV is eventually consistent and offers no compare-and-swap on the read-modify-write cycle, so two concurrent handlers read the same value, both write value-plus-one, and one increment is lost (lost update). Reads can also observe a stale value after another writer's write has been acknowledged. Used as a lock, the pattern admits two holders at once; used as a counter, it undercounts exactly under the load it was meant to measure. The bug is silent: no error is thrown, the stored value is simply wrong.

### GOOD: strong-consistency owner for the mutation, KV for readable facts

Put the mutation behind its single owner: a Durable Object actor for counters, inventory, or leases, with the new value returned from the same serialized handler that performed it. KV keeps the role it is suited for: serving already-computed, immutable or versioned facts (rendered fragments, resolved config snapshots) keyed with an explicit version, where a slightly stale read is harmless and the writer overwrites rather than increments. Walkthrough: the actor accepts the mutation, persists it in its storage transactionally within the handler, and returns the authoritative result; downstream readers may cache that result in KV with a version key, and staleness is bounded by the documented TTL rather than by hope. If a design cannot name the single owner of a mutation, the design is not ready.

## Pattern 3: Background work with ctx.waitUntil

### BAD: critical work hidden in an unawaited waitUntil

A handler returns a success response while the real work (an audit write, a queue send, a downstream charge) is parked in `ctx.waitUntil` with no error handling. Walkthrough: the caller sees success before the effect exists; if the isolate is evicted or the background promise rejects, the error surfaces nowhere the caller or the logs can act on, the work is simply lost, and a client retry cannot distinguish "never happened" from "happened twice". Teams then add blind retries, converting lost work into duplicated work. The response lied about completion, which is worse than a slow honest response.

### GOOD: awaited critical path, waitUntil only for best-effort work

The handler awaits every effect the response claims: the database write, the queue send, the owner call. Only genuinely best-effort telemetry (sampled counters, debug traces) rides `ctx.waitUntil`, and each such promise carries its own catch that logs a classified failure without altering the response. Walkthrough: a failed critical effect becomes a failed response the caller can retry safely because idempotency (Pattern 4) makes the retry converge; a failed telemetry promise becomes a log line and a missing sample, never a missing business effect. The rule for classifying work is simple: if losing it would change what the caller may safely do next, it is awaited; if losing it only loses observability, it may be deferred, and that loss must be acceptable in writing.

## Pattern 4: Queue consumption under at-least-once delivery

### BAD: consumer assumes exactly-once delivery

A queue consumer applies each message's effect directly (append a ledger row, send a notice, decrement stock) with no deduplication. Walkthrough: queue delivery is at-least-once, so a message whose processing crashed after the effect but before acknowledgement is redelivered, and the effect runs twice; a producer retry after an ambiguous timeout creates a second message for one logical operation, also handled twice. Neither failure throws an error at the duplicate site: the second run looks identical to the first, and the damage (double charge, double send) is discovered by users.

### GOOD: idempotent consumer with dedup keys

Every logical operation carries a stable dedup key (chosen by the producer per logical operation, not per send attempt). The consumer, before applying any effect, checks a dedup record keyed by that identifier in strong storage it owns; the effect and the dedup record are written so that a crash between them is detectable and reconcilable (for example an intent record first, then effect plus completion marker, with redelivery resuming from the recorded stage). A redelivered message with an existing completion marker is acknowledged without re-applying the effect and counted as a duplicate-suppressed metric. Walkthrough: at-least-once delivery now degrades to at-least-once transport with effectively-once effect, duplicates become observable counts rather than silent corruptions, and poison messages still escalate to a dead-letter path after bounded redeliveries instead of retrying forever.

## Pattern 5: Cache keys and response correctness

### BAD: cache key ignores a varying dimension

A route caches by URL path alone while the response actually varies by Authorization header, tenant header, query parameter, or locale. Walkthrough: the first tenant's personalized response is stored under the shared key; the next tenant receives it verbatim, which is both a correctness bug and a cross-tenant data leak; or the expensive variant's response poisons the cheap variant's key so the cache actively harms. The failure scales with cache hit rate: the better the cache works, the more wrong answers it serves confidently.

### GOOD: key enumerates every varying dimension, or the response is not shared-cached

The cache key is built from every input that changes the response body or status: path, relevant query dimensions, tenant or audience partition, and locale where applicable; personalized or authorized responses are marked private or excluded from shared caching entirely. Walkthrough: a key-construction test matrix varies one dimension at a time and asserts a different key (or a private/no-store directive), so a future handler change that starts varying on a new header fails the matrix until the key learns about it. Cache correctness is treated as an explicit contract per route, with the staleness limit and the purge or version-bump mechanism named before launch.

## Pattern 6: Config and deploy evidence

### BAD: deploy from memory, smoke by dashboard glance

A change is deployed with remembered flags, the dashboard is glanced for green status, and a single homepage request is eyeballed. Walkthrough: preview and production identifiers can drift silently (the pattern in layer 03), the one eyeballed route may be served from cache or from a neighbour's isolate, and no assertion was ever recorded, so a regression discovered later cannot be tied to a version, a config state, or a reproducible check. The deploy is unreproducible and the rollback target is unknown.

### GOOD: preview first, diff, smoke with assertions, then promote

Walkthrough: deploy to preview with the pinned tooling; diff preview against production effective config and explain every hunk; run the smoke patterns (health/version, happy path, validation, auth boundary, cache behaviour) against preview with recorded assertions; promote with the same command shape; re-run smoke against production and watch Workers Logs for the new version, stating rollback trigger and target version in advance. Each step produces an artefact (diff, status codes, log counts) that a reviewer can re-check, so "it works" becomes a claim with evidence attached.
