# Layer 4: Contrastive Exemplars and Pre-Flight Anchor

## Exemplar 1: Naive recursive decoder versus bounded total decoder
WRONG: a recursive-descent list parser with no depth counter accepts a hand-crafted 10000-deep nesting and dies with `RecursionError`; a sibling bug reads the length prefix and slices `data[n:n+length]` without checking, leaking `IndexError` on truncation.
RIGHT: carry `depth` and reject above cap before descending; check `length <= len(remaining)` before every slice; wrap UTF-8 decode and integer parsing so the only escape is the documented error. The deep probe and every truncation prefix now raise the one documented error.

## Exemplar 2: Library-default JSON versus canonical JSON
WRONG: `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)` emits `1.0`, `-0.0`, `1e-07`, `\u00e9` escapes, code-point key order (so `"\ufffd"` precedes an astral key), and silently emits `NaN`, producing a different hash for semantically identical records and accepting non-JSON numbers.
RIGHT: hand-rolled emitter per Skill B: bool before int, `-0.0` to `0`, integral floats to integer decimal within the pinned bound, exponent normalized through `int()`, keys sorted by UTF-16BE bytes, controls short-escaped or `\u00xx` lowercase, non-ASCII raw, non-finite rejected. Two dicts differing only in insertion order hash identically; any nested mutation flips the digest.

## Exemplar 3: Unseeded one-shot test versus seeded property harness
WRONG: `for _ in range(100): x = random.choice(pool)` once, decode all-at-once, assert final state only. Run-to-run results differ, set-ordering leaks into expected outputs, and a streaming decoder that only works when each `feed` carries whole frames passes undetected.
RIGHT: `rng = random.Random(1234)` drives generators and chunk splits; assertions run after every operation; chunkings include byte-at-a-time; malformed sweeps assert the documented error is the only escape. Failures shrink via ddmin to a 1-minimal repro before reporting.

## Pre-flight anchor (verify before emitting any module)
1. Only the documented error escapes on malformed input; bool is never an int; depth, size, and count caps are checked before allocation or recursion.
2. Canonical spellings are enforced both directions: overlong, trailing, duplicate-key, unsorted, and non-finite forms are rejected, and re-encoding an accepted input reproduces it byte-for-byte.
3. Every random test is seeded with `random.Random(...)`, asserts after each step, and covers boundary, empty, singleton, cap, and cap+1 cases.
4. Streaming and stateful decoders are chunking-invariant and poisoned after error; returned structures never alias caller data.
5. Zero `eval`/`exec`/`pickle`, zero wall-clock or hash-order dependence, zero U+2014 em dashes, output is exactly one fenced `python` block when the task requests a module.
