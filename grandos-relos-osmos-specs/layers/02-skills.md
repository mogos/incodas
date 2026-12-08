# Layer 2: Skills (Canonicalization, Chaining, Projection)

## Skill A: JCS serializer construction
1. Recursive emitter `emit(v) -> str` with type dispatch in this order: `None`, `bool`, `int` (reject `bool` implicitly by ordering), `float`, `str`, `list`, `dict`. Reject everything else with `ValueError`.
2. `emit_string(s)`: reject surrogates first; then build chars: `"` as `\"`, backslash as `\\`, the five short escapes, other controls as `\u00` plus two lowercase hex digits, all else raw.
3. `emit_float(x)`: reject non-finite; map `-0.0` to `0` (`x == 0` covers both zeros); if `x == int(x)` and `abs(x) < 1e21`, emit `str(int(x))`; else use `repr(x)`, strip trailing `.0` in the mantissa, reformat exponent as `e` plus signed `str(int(exp))` with `+` for nonnegative. Care: `repr(1e16)` is `1e+16` while the value is integral below `1e21`, so the integral branch fires first and yields `10000000000000000`.
4. `emit_dict(d)`: validate all keys are `str` without surrogates; sort keys by `k.encode("utf-16-be")`; join `emit_string(k) + ":" + emit(v)`.
5. `jcs(obj) -> str` returns the text; `jcs_sha256(obj) -> str` hashes `jcs(obj).encode("utf-8")`. Test vector (assert in every harness): keys `"\ufffd"` and `"\U0001F600"` order astral-first; `{"a": 1.0}` hashes as `{"a":1}`; `True` inside a list emits `true` not `1`.

## Skill B: RELOS receipt minting and verification
- Mint: build body `{receipt_id, prev_sha256, payload}` (plus pinned extras), compute `receipt_sha256 = jcs_sha256(body)`, return body plus the hash field. Deterministic test ids: derive from the payload hash prefix (32 hex chars, first half of `jcs_sha256({prev, payload})` is a fine test vector) so chains are reproducible; production entropy is out of scope for the oracle.
- Verify: structural pre-checks (list of dicts, required fields present, ID grammar via `re.fullmatch`, `prev_sha256` is 64 lowercase hex) then per-record recomputation `jcs_sha256({k: v for k, v in rec.items() if k != "receipt_sha256"}) == rec["receipt_sha256"]` and linkage `rec["prev_sha256"] == prev_hash`. Any exception inside verification (bad types, surrogates, non-finite floats in payload) becomes `False`, never propagates. Return type is exactly `bool`.

## Skill C: OSMOS projection with quarantine
- Sort events by `seq`; validate `seq == 1..n` contiguously (gaps, duplicates, start-at-2 all raise `ValueError`); validate each event shape before applying any (validate-then-apply so a bad tail cannot half-mutate a returned structure; build a fresh dict, never mutate inputs).
- Apply ops in order: `set` writes `key`, `del` removes (missing key on delete: follow the pinned rule, default raise `ValueError`), `quarantine` freezes the entity key, `clear_quarantine` releases it. Pinned error type for mutations while quarantined.
- Freshness helper is pure integer arithmetic per Law 4; test the full truth table: age 0, age == ttl, age == ttl+1, negative age, ttl 0, negative ttl.

## Skill D: Hash-chain tamper matrix (test design)
For a 4-record chain assert False for each single mutation: payload value flip in record 2 and 4, key rename, `receipt_id` prefix swap to `rcpt_`, uppercase hex in `prev_sha256`, swapping records 2 and 3, deleting record 3, altering genesis `prev_sha256`, appending a correctly hashed record with a wrong `prev_sha256`, and deep-nested payload mutation (`payload["items"][0]["x"]`). Assert True for the pristine chain and for a chain rebuilt through minting. Also assert the verifier does not mutate its input (deepcopy before, compare after).

## Skill E: GRANDOS lifecycle projection
- Model the lifecycle as an explicit transition table keyed by `(current_state, event_type)`. Unknown event types and illegal transitions raise `ValueError`. Projection folds events in `seq` order and returns `{state, checkpoints, ...}` in a fresh dict. Test legal full runs, each illegal jump, duplicate `seq`, and out-of-order delivery that sorts back to legal.
