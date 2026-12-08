# Layer 2: Skills (Bug Planting, Grader Writing, Validation)

## Skill A: Planting one killable bug per variant
1. Write the reference cleanly first, with the pinned boundary semantics stated in a comment (`[lo, hi)` is half-open; adjacency merges; recency refreshes on get and put).
2. Copy it. Change exactly one semantic decision per buggy variant: flip `<=` to `<` at the merge condition, delete the recency-refresh line in `get`, drop the post-loop flush in RLE encode, break ties by insertion order instead of lexicographic order, accept cycles by removing the indegree check.
3. Confirm by running your own examples: the buggy variant should pass the task's headline example and fail exactly one targeted probe. If it fails the headline example, the bug is too loud; shrink it.

## Skill B: Grader assertion checklist (write in this order)
1. Empty and singleton cases. 2. Headline example from the task. 3. Both sides of every boundary (value, value+1, value-1 relative to each comparison in the reference). 4. Tie-break probes with at least two equal-key competitors in both insertion orders. 5. Error paths: exact exception type via `try/except` with a fail-after (`raise AssertionError`) guard, never bare `except`. 6. Input non-mutation: deepcopy inputs before the call, compare after. 7. Round-trip or idempotence invariants where the contract defines them. 8. Seeded differential fuzz: `rng = random.Random(20240229)` (any fixed constant), small sizes, brute-force oracle, a few hundred cases maximum, assert per case.

## Skill C: Brute-force oracles per classic shape
- Interval merge: naive sort, then repeatedly scan for any overlapping or adjacent pair and merge by min/max until a full pass makes no change; independent reimplementation of the adjacency rule from the comment, not from the solution code.
- LRU cache: oracle is a plain list-based model (order list plus dict), updated with explicit remove-and-append on every access; compare `get` results and full eviction order via a `keys_mru_to_lru` style probe if the contract exposes one, else via eviction outcomes across a scripted access sequence.
- RLE: decode(encode(x)) == x for seeded lists including empty, singleton, all-equal, alternating, plus exact expected encodings for hand cases (the dropped-final-run bug fails the all-equal and trailing-run hand cases first).
- Topological sort: oracle enumerates all valid orders by backtracking permutations for tiny graphs (at most 7 nodes) and takes the lexicographic minimum; also assert every edge constraint holds and cycles raise the pinned error.

## Skill D: Mechanical three-way validation (run before submitting)
```bash
python3 - <<'PY'
import json, subprocess, sys, tempfile, pathlib
obj = json.loads(open("answer.json").read())
for name, code, want_zero in [("reference", obj["reference_py"], True), ("buggy_1", obj["buggy_1_py"], False)]:
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td)
        (p / "solution.py").write_text(code)
        (p / "test_grader.py").write_text(obj["grader_py"])
        r = subprocess.run([sys.executable, "test_grader.py"], cwd=td, capture_output=True, text=True, timeout=10)
        ok = (r.returncode == 0) == want_zero
        print(name, "rc=", r.returncode, "OK" if ok else "MISMATCH")
        assert ok, (name, r.stdout[-500:], r.stderr[-500:])
print("THREE_WAY_OK")
PY
```
Also run the diff-size guard: `difflib.unified_diff` line count between buggy and reference stays small (tens of lines including context, single-digit changed lines).

## Skill E: Writing graders that fail for the right reason
- Structure the grader as top-level sequential asserts (no framework): the first failing assertion is the diagnostic. Print nothing on success except optionally a single `OK`. Ensure the buggy variant fails by `AssertionError` in that stream and the reference completes it; capture both stderr tails during validation and confirm the buggy failure is an assertion about the planted behavior, not an `ImportError` or `NameError`.
- Keep `grader_py` self-contained: it imports only `solution`, `random`, `copy`, and other stdlib. It must not read files, must not import `answer.json`, and must not depend on the current working directory beyond the `solution` module import.
