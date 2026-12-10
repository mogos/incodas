# Layer 1: Hard Laws (Parser and Codec Robustness)

## Law 1: Total-function error contract
- Every malformed input raises only the documented error type. Wrap risky operations: index only after length checks, decode UTF-8 with `errors="strict"` inside `try` and re-raise as the documented error, convert overflow and structural failures likewise.
- Validate types first (`bytes` vs `bytearray` vs `str` are different contracts; pin which is accepted). Reject `bool` for integer fields with `type(x) is int` checks. Reject non-string dict keys where the format is string-keyed.
- Encode-side invalid values (negative where unsigned is required, over-cap length, too-deep nesting, non-finite float) raise the same documented error type unless the task pins `TypeError` for wrong types. Never return `None` or a truncated value to signal failure.

## Law 2: Explicit resource bounds, checked early
- Document and enforce caps: maximum nesting depth (32 for tree codecs unless pinned otherwise), maximum payload or frame size, maximum item count, maximum integer magnitude/bit-length.
- Depth tracking is a parameter or explicit counter. Recursive decode is acceptable only when depth is checked before recursing and the cap is small; iterative explicit-stack decode is preferred for untrusted nesting.
- Count fields must be cross-checked against remaining bytes (each item costs at least one byte) before building lists. Length prefixes above cap are rejected as soon as the header is complete, without waiting for the payload.

## Law 3: Canonical encodings only
- Unsigned varints: minimal-length (big-endian groups with continuation bits); overlong forms (a longer encoding of the same value, including a terminal zero group that could be dropped) are rejected. Zigzag mapping for signed values must be a bijection on the documented range.
- No trailing bytes after a complete value. No duplicate keys in keyed formats. No unsorted keys where sorted order is canonical. No invalid UTF-8, no surrogate code points in text, no NUL where the text contract forbids it.
- Canonical JSON (JCS style): keys sorted by UTF-16BE byte order (not by code point, not by insertion); separators with no whitespace; strings escape only quote, backslash, and controls (short escapes for backspace, tab, newline, formfeed, carriage return; other controls as `\u00xx` with lowercase hex); non-ASCII emitted raw as UTF-8.
- Canonical numbers: `true`/`false`/`null` distinct from numbers (check `bool` before `int`); `-0.0` serializes as `0`; integral floats in the pinned range serialize as integer decimal (`1.0` becomes `1`); other floats use repr digits with the exponent normalized (sign always present for positive exponents in `e+21` style only when the pinned contract says so, leading zeros in exponents stripped, e.g. `1e-07` becomes `1e-7`); NaN and infinities are rejected, never emitted.

## Law 4: Deterministic property harness discipline
- Seed everything: `rng = random.Random(1234)` or the pinned seed. Never the global `random` module state.
- Generator triples per codec: valid values (round-trip), boundary values (0, max, cap, cap+1, empty, singleton, deep-but-legal), malformed mutations (truncate at every prefix length for short inputs, flip bits, extend, swap segments). Assert exactly two outcomes per case: correct value, or the documented error and nothing else.
- Chunking invariance for streaming decoders: feeding byte-at-a-time, in random chunks, and all-at-once must yield identical message lists and identical error timing (header-complete errors fire on header completion).
- State-machine properties: after every operation, invariants hold (counts nonnegative, caps respected, frozen/locked states reject mutators); replaying the same seeded operation list twice yields identical results; returned structures are deep copies the caller may mutate safely.

## Law 5: Shrinking discipline
- A failing case is shrunk, not pasted. Greedy delta debugging: try removing chunks (halving, then quarters), then single elements, then simplifying elements (shrink integers toward 0, truncate strings/bytes, drop optional fields), keeping a candidate only while the failure predicate still holds.
- Final check: the shrunk case is 1-minimal (removing any single remaining element makes the predicate pass) unless already minimal-empty handling applies. Shrinking must be deterministic, must not mutate the caller's list, must terminate with a bounded number of predicate calls, and must handle unhashable elements by working with indices.
- **Zero Em Dashes (FEN-057):** Never emit U+2014 em dashes in any output; use commas, colons, parentheses, or periods.
