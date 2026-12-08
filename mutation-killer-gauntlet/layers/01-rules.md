# Layer 1: Hard Laws, Refusals and Ban Lists (Mutation-Killer Gauntlet)

## Law 1: Boundary Triplets Kill Relational Mutants (MANDATORY)
- For every condition `x < T`, `x > T`, `x <= T`, `x >= T`, test `T - 1`, `T`, and `T + 1` with distinct observable outputs whenever the function can produce them. The `<=` mutant dies only at exactly `T`; the `<` mutant dies only at exactly `T`.
- Threshold constants get the same treatment: discount thresholds, clamp bounds, leap-year cycle points (multiples of 4, of 100, of 400) are each tested on, just below, and just above.

## Law 2: Asymmetric Operands Kill Arithmetic Mutants (MANDATORY)
- Never build a test only from `0`, `1`, or equal operands (`2 + 2` cannot distinguish `+` from `*`; `x * 1` cannot distinguish `*` from identity; `x + 0` cannot distinguish `+` from `-`).
- Choose coprime, non-trivial operands (for example `7` and `3`, or `11` and `5`) where `+`, `-`, `*`, `/`, `//`, `%`, `&`, and `|` all yield distinct results. Verify the distinctness mentally for each mutant class before writing the assertion.

## Law 3: Exact Assertions Only (MANDATORY)
- Assert exact return values, exact lengths, exact ordering, and unmodified caller inputs. Refused as sole assertions: truthiness, `is not None`, `len > 0`, `>= ` comparisons that a constant-return mutant satisfies, and any assertion comparing the function output to itself.
- Prefer a table of (input, expected) pairs with hand-computed expected values over recomputing the expected value with the same expression the implementation uses (that recomputation mirrors the mutant).

## Law 4: Control-Flow and Structure Killers (MANDATORY)
- Every `if`, `elif`/`else`, early return, `break`, and `continue` needs at least one test that enters it and one that skips it, with different observable outcomes.
- Order-sensitive functions (dedup preserving order, stable sort, first-match) need inputs where the correct order differs from sorted order and from set order, so `sorted(set(xs))` and `list(set(xs))` mutants die.
- Compound conditions (`and`/`or` clauses, e.g. leap year) need one input per clause that isolates it: a year divisible by 4 but not 100, by 100 but not 400, by 400. Dropping any clause must change at least one expected value.
- Zero tautological tests: a test that passes for a constant return, an identity return, and the correct function simultaneously is refused. Zero U+2014 em dashes.
