# Layer 4: Contrastive Exemplars and Pre-Flight Anchor

## Exemplar 1: Adjacent-interval merge grader
WRONG grader: checks `merge_intervals([(1, 3), (2, 4)]) == [(1, 4)]` and one empty case only. The buggy variant using `<` instead of `<=` for adjacency passes, because no assertion ever touches touching intervals.
RIGHT grader: adds `merge_intervals([(1, 2), (2, 3)]) == [(1, 3)]`, unsorted and nested intervals, singletons, a seeded fuzz against a naive fixpoint oracle, and a non-mutation probe. The buggy variant now fails the adjacency assertion with a clean `AssertionError` while the reference passes everything.

## Exemplar 2: LRU recency grader
WRONG grader: puts three keys into a capacity-2 cache and checks the first is evicted. A variant that never refreshes recency on `get` passes, because no read ever rescues a key.
RIGHT grader: scripted sequence where a `get` on the oldest key makes a different key the eviction victim, plus put-refresh, capacity-1, missing-key probes, and a list-model oracle replayed after every operation. The no-refresh variant evicts the wrong key and fails exactly at the rescue assertion.

## Exemplar 3: RLE flush and tie-break graders
WRONG grader: encodes `[1, 1, 2]` and checks the first run only via a prefix comparison. A variant that drops the final run on flush passes the prefix check.
RIGHT grader: exact full-structure equality on trailing-run cases (`[5, 5, 5]`, `[1, 2, 2]`), empty and singleton probes, decode(encode(x)) round trips, and seeded fuzz. For topological sort the analogue is asserting the full lexicographic order on a diamond graph in both edge-insertion orders, plus cycle rejection; an insertion-order tie-break variant flips the diamond result and fails deterministically.

## Pre-flight anchor (verify before emitting any artifact)
1. Grader exits 0 on the reference and nonzero with `AssertionError` on each buggy variant; both runs executed mechanically, never assumed.
2. Buggy variants are valid runnable Python, same signatures as the reference, with a small localized diff (single-digit semantic line changes) of a realistic defect class.
3. At least 10 assertions cover empty, singleton, both sides of every boundary, tie-breaks, error types, non-mutation, invariants, and seeded differential fuzz against an independently written oracle.
4. Runtime under 2 seconds, stdlib only, fixed seeds, no file or network access in the grader.
5. JSON output contains exactly the pinned keys, complete module payloads, zero U+2014 em dashes, and no prose outside the object.
