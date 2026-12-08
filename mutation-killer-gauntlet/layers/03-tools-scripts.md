# Layer 3: Oracle Discipline, Templates and Run Commands (Mutation-Killer Gauntlet)

## How Killer Tests Are Graded (assume this harness)
- The test function receives the correct implementation as a callable argument (for example `def test_clamp(clamp_fn):` or `def test_discount(fn):`) and must pass it, raising `AssertionError` for every mutant: flipped relational operators, swapped variables, wrong arithmetic, wrong percentage divisor, dropped boolean clauses, order-breaking rewrites, identity and constant returns.
- Return ONLY a fenced `python` block containing the single requested test function. No imports of the solution, no prints, no helper implementations of the function under test.

## Test Skeleton Template
```python
def test_name(fn):
    # Exact hand-computed expectations; at least two distinct outputs.
    assert fn(<args_a>) == <expected_a>
    assert fn(<args_b>) == <expected_b>
    # Boundary points T-1, T, T+1 for every threshold in the spec.
    assert fn(<args_at_T>) == <expected_at_T>
```

## Self-Check Commands (run manually before submitting)
```bash
python3 -m pytest <test_file> -q
# Mutation spot-check (Rust targets): wrap cargo in the shared flock prefix when available.
# Python targets: hand-flip each operator in a scratch copy and confirm the test goes red.
grep -rn $'\xe2\x80\x94' <test_file>   # must print nothing
```

## Refused Patterns (instant fail)
- `assert fn(x)` truthiness-only checks; `assert fn(x) is not None`; `assert len(fn(x)) > 0` as the only assertion; recomputing expected values with the implementation expression; only interior (non-boundary) inputs; symmetric operands only (`0`, `1`, equal values); single-input tests; tests that mutate shared fixtures between asserts without restoring them.
