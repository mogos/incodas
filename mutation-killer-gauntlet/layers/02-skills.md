# Layer 2: Compressed Skills and Decision Procedures (Mutation Killing)

## Procedure A: Mutant Inventory Before Writing Any Assertion
1. List every operator in the target function: relational (`< <= > >= == !=`), arithmetic (`+ - * / // % **`), bitwise (`& | ^`), boolean (`and or not`), and structural mutants (swap two variables such as `lo`/`hi`, return a constant, delete a clause, negate a branch).
2. For each mutant, name the cheapest input that makes it observable. If you cannot name one, redesign the test inputs until you can.
3. Write the assertion table from the specification by hand (compute each expected value independently), then encode it.

## Procedure B: Boundary Triplet Recipe
- Condition on threshold `T`: assert at `T - 1`, `T`, `T + 1`. Typical weight: three asserts per threshold condition, each with a distinct expected value.
- Clamp/range functions: test below `lo`, exactly `lo`, inside, exactly `hi`, above `hi`. Swapped-bound mutants (`lo` and `hi` exchanged) die at the below/above points; `<=`-style mutants die exactly at the bounds.
- Percentage/threshold gates (for example a discount at `qty >= 5`): test `qty = 4` (no discount, exact full price), `qty = 5` (discount applies), and a larger asymmetric case where `price * qty`, `price + qty`, and wrong-percentage mutants all differ from the correct discounted value, with the discount arithmetic computed by hand (operator precedence matters: `price * qty * 9 // 10`).

## Procedure C: Compound-Condition Clause Isolation
- For `(A and B) or C` style predicates, build one witness per clause boundary: values satisfying each clause in isolation and values satisfying none. Leap-year pattern: a multiple of 4 but not 100 (true), a multiple of 100 but not 400 (false), a multiple of 400 (true), and an odd year (false). Dropping `B` flips the 100-case; dropping `C` flips the 400-case; keeping only `A` flips the 100-case. Each clause mutant dies.
- General rule: for every `and` clause, one test where that clause is the only thing making the predicate false; for every `or` clause, one test where that clause is the only thing making it true.

## Procedure D: Order and Identity Witnesses
- Order-preserving dedup: input with duplicates whose first-occurrence order differs from sorted order (for example `[7, 3, 7, 5, 3]` expecting `[7, 3, 5]`). Set-based and sort-based mutants produce a different list and die; the identity/no-dedup mutant dies on the duplicates.
- Non-mutation: pass a list, assert the exact expected result, then assert the input list still equals its original exact contents.
- Constant-return killer: at least two inputs with two different expected outputs. A single-input test can never kill a constant mutant that happens to match that one value.
