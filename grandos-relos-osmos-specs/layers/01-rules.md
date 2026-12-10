# Layer 1: Hard Laws (GRANDOS, RELOS, OSMOS Conformance)

## Law 1: ID grammar (exact, anchored, lowercase)
- Receipts: `rcp_` plus 32 lowercase hex chars (UUIDv7 compact form, no dashes). Goals: `goal_` plus 32 lowercase hex. Events: `ev_` plus 32 lowercase hex. Commands and runs follow their pinned prefix in the task.
- Verification uses anchored full-match patterns (`re.fullmatch`), never substring search. Uppercase hex, wrong length, dashes, wrong prefix (`rcpt_` is the classic defect), and non-hex characters are all invalid. Generators must emit ids that match their own verifier (test the round trip).

## Law 2: JCS canonical JSON (RFC 8785 subset pinned here)
- Keys sorted by UTF-16BE encoding of the key string. This equals code-point order except astral characters (whose first surrogate is in `0xD800..0xDBFF`) sort before BMP characters at or above `0xE000`. Surrogate code points in keys or string values are rejected (`ValueError`).
- Separators are `","` and `":"` with no whitespace. Strings escape only `"`, backslash, and controls: short escapes for `0x08 0x09 0x0A 0x0C 0x0D`, remaining controls as `\u00xx` lowercase hex; DEL and all non-ASCII are emitted raw.
- Numbers: `bool` is checked before `int` (`True` serializes as `true`, never `1`). `-0.0` serializes as `0`. Integral floats with magnitude strictly below `1e21` serialize as integer decimal. Other floats: take `repr`, remove a trailing `.0`, normalize the exponent through `int()` with an explicit sign for positive exponents (so `1e+21`, `1e-7`). NaN and infinities raise `ValueError`.
- Tuples, sets, and non-string keys are rejected. The output is `str`; encode UTF-8 only at the hashing boundary.

## Law 3: RELOS hash chain
- Genesis: `prev_sha256 == "0" * 64`. Each subsequent record links to the previous record's `receipt_sha256`. `receipt_sha256` is the SHA-256 hex of the canonical JSON of the record excluding the `receipt_sha256` field itself (every other field, including `prev_sha256` and `receipt_id`, is inside the hash).
- `verify_chain` is a total predicate returning `bool` (never raising on malformed records): empty list returns the pinned verdict (False unless the task says otherwise); every record rehashes correctly; linkage holds; IDs match the grammar; any single-field mutation, swap, deletion, truncation, or prefix defect flips the verdict to False. Verify by recomputation, never by trusting stored hashes.
- Hash-chain verification must be order-sensitive: the same records permuted fail (except a single-record chain). Suffix truncation is detected because the verifier checks the final record against expectations only when a head hash is supplied; without a head, truncation of the tail is undetectable by design, so tests assert detection only where the contract pins it (mutation, reorder, deletion of a middle record breaks linkage).

## Law 4: OSMOS freshness and authority algebra
- `FRESH` iff `0 <= now_ms - observed_ms <= ttl_ms` with `ttl_ms > 0`; `CLOCK_SKEW` iff `now_ms < observed_ms`; otherwise `STALE`. Fail closed: `ttl_ms <= 0` is always `STALE` (even at zero age); negative age is `CLOCK_SKEW` regardless of TTL. Comparisons are integer-exact; boundary equality is FRESH only when TTL is positive.
- Projections are pure functions of ordered Facts: same facts, same projection, every time. Event application checks `seq` strictly increasing from 1 with no gaps or duplicates (`ValueError` on violation) and applies in seq order regardless of input list order (sort, then validate contiguity).
- Quarantine: a quarantined entity rejects state mutations (`ValueError` or the pinned error) and its projection reports the quarantined marker; only the pinned recovery transition (for example a `clear_quarantine` op or a fresh qualifying fact) releases it. Policy decisions are recorded as facts about decisions, never as silent edits to Facts.

## Law 5: GRANDOS planes
- Goal, Plan, and Run are distinct types with distinct ID prefixes and a strict containment order (a Run belongs to exactly one Plan, a Plan to exactly one Goal). Commands are typed and carry their target; append-only events record every transition with monotonic `seq`.
- Projection of a Run's state derives solely from its ordered events: created, started, checkpointed, failed, completed are the pinned lifecycle spellings (use the task spellings exactly). Illegal transitions (complete before start, checkpoint after completion) raise `ValueError` or project to the pinned error marker; never silently coerce.
- **Zero Em Dashes (FEN-057):** Never emit U+2014 em dashes in any output; use commas, colons, parentheses, or periods.
