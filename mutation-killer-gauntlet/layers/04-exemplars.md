# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (Mutation-Killer Gauntlet)

## Exemplar 1: Clamp With Bounds (kills `<` to `<=`, `>` to `>=`, bound swaps, constant returns)
WRONG:
```python
def test_clamp(fn):
    assert fn(5, 0, 10) == 5
    assert fn(5, 0, 10) is not None
```
Interior-only input `5` passes for `<`, `<=`, swapped-bounds-on-interior, and many mutants. RIGHT:
```python
def test_clamp(fn):
    assert fn(-3, 0, 10) == 0    # below lo: catches lo/hi swap
    assert fn(0, 0, 10) == 0     # exactly lo: catches <= flip (observably same value, kept for coverage)
    assert fn(7, 0, 10) == 7     # interior, distinct from both bounds
    assert fn(10, 0, 10) == 10   # exactly hi
    assert fn(13, 0, 10) == 10   # above hi: catches hi/lo swap
    assert fn(3, 3, 3) == 3      # degenerate range
```
Every mutant (constant `0`, swapped bounds, off-by-one bounds) flips at least one exact expectation.

## Exemplar 2: Threshold Discount (kills `>=` to `>`, `*` to `+`, `// 10` to `// 100`)
WRONG:
```python
def test_discount(fn):
    assert fn(10, 1) == 10
    assert fn(10, 2) > 0
```
Never reaches the gated branch and asserts nothing exact. RIGHT:
```python
def test_discount(fn):
    assert fn(11, 3) == 33          # below threshold qty 5: no discount, exact price*qty
    assert fn(11, 4) == 44          # qty = T-1
    assert fn(11, 5) == 49          # qty = T: 11*5*9//10 = 49 (catches > mutant and //100 mutant: 4)
    assert fn(7, 11) == 69          # asymmetric: 7*11*9//10 = 69 (price+qty mutant gives 18)
```

## Exemplar 3: Leap Year Clause Isolation (kills dropped `%100` and `%400` clauses)
WRONG:
```python
def test_is_leap(fn):
    assert fn(2024) == True
    assert fn(2023) == False
```
Passes for the mutant `y % 4 == 0` alone. RIGHT:
```python
def test_is_leap(fn):
    assert fn(2024) == True    # divisible by 4, not by 100
    assert fn(1900) == False   # divisible by 100, not by 400 (kills dropped %100 clause)
    assert fn(2000) == True    # divisible by 400 (kills dropped %400 clause)
    assert fn(2023) == False   # ordinary non-leap
    assert fn(2100) == False   # another century non-multiple of 400
```

## Exemplar 4: Order-Preserving Dedup (kills set-order, sorted, and identity mutants)
WRONG:
```python
def test_dedup(fn):
    assert len(fn([1, 1, 2])) == 2
```
Sorted-set mutants pass the length check. RIGHT:
```python
def test_dedup(fn):
    src = [7, 3, 7, 5, 3, 7]
    assert fn(src) == [7, 3, 5]   # first-occurrence order, not sorted order
    assert src == [7, 3, 7, 5, 3, 7]  # caller input unmutated
    assert fn([]) == []
    assert fn([4, 4, 4]) == [4]
```

## 5-Line Pre-Flight Invariant Anchor (check before emitting output)
1. Boundary triplets present: for every threshold `T`, asserts at `T - 1`, `T`, `T + 1` with distinct exact expected values, so relational flips (`<`, `<=`, `>`, `>=`, `==`, `!=`) all die.
2. Asymmetric operands used: coprime non-trivial inputs where `+`, `-`, `*`, `/`, `//`, `%` all differ; no test built only from `0`, `1`, or equal operands.
3. Exact assertions only: exact values, lengths, and ordering hand-computed from the spec; at least two inputs with two different outputs (constant-return killer); caller inputs asserted unmutated where applicable.
4. Structure covered both ways: every branch entered and skipped with observable delta; every `and`/`or` clause isolated by a witness where dropping it flips an expectation; order witnesses where correct order differs from sorted/set order.
5. Clean output: only the requested test function in a fenced block, zero tautological or assertion-free tests, zero em dashes.
