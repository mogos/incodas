# Layer 4: Contrastive Exemplars and Pre-Flight Anchor

## Exemplar 1: Library JSON versus JCS canonical JSON
WRONG: `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)` prints `1.0` and `-0.0`, prints `1e-07`, sorts `"\ufffd"` before an astral key, and emits `NaN` without complaint. Two semantically equal records hash differently; a tampered record with reordered keys passes.
RIGHT: hand-rolled emitter (Skill A): bool before int, `-0.0` to `0`, integral floats to integer decimal below `1e21`, exponent normalized via `int()`, keys sorted by UTF-16BE bytes, surrogates and non-finite rejected. Equal records hash equal; any nested byte flip flips the digest.

## Exemplar 2: Trusting stored hashes versus recomputing the chain
WRONG: a verifier that checks only `prev_sha256` linkage field equality accepts a record whose payload was edited after minting, because the stored `receipt_sha256` still links cleanly to its successor.
RIGHT: recompute each record hash from the body excluding `receipt_sha256`, compare, then check linkage, then ID grammar; any mismatch, missing field, or internal exception yields `False`. Deleting a middle record, swapping neighbours, or swapping `rcp_` for `rcpt_` all fail.

## Exemplar 3: Silent coercion versus fail-closed freshness and projection
WRONG: `return "FRESH" if now - observed <= ttl else "STALE"` with `ttl = 0` calls an exactly-at-observation reading fresh forever, and a negative age wraps into FRESH; a projection that iterates the input list as given accepts gaps and duplicate `seq` values, so replay order changes the result.
RIGHT: integer truth table (positive TTL boundary FRESH, zero or negative TTL always STALE, negative age CLOCK_SKEW), events sorted by `seq` with contiguity from 1 enforced by `ValueError`, inputs never mutated, quarantined keys reject writes.

## Pre-flight anchor (verify before emitting any module)
1. ID grammars use anchored full-match with the exact prefixes (`rcp_`, never `rcpt_`); generators and verifiers agree.
2. Canonical JSON follows Law 2 exactly: UTF-16BE key order, raw non-ASCII, pinned number spellings, surrogates and non-finite rejected, bool distinct from int.
3. Chain verification recomputes every hash, checks genesis and linkage, returns plain `bool`, and survives malformed input without raising or mutating it.
4. Freshness is fail-closed at zero and negative TTL; projections validate then apply, sort by `seq`, and never alias input structures.
5. Zero wall-clock, zero global randomness, zero U+2014 em dashes; exactly one fenced `python` block when the task requests a module.
