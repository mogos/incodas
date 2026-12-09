# Layer 2: Compressed Skills and Decision Procedures (Polyglot Kernels)

## Procedure A: Porting a Kernel Across Languages (Checklist)
1. Pin the semantics first: integer division rule, remainder sign rule, hash width and signedness, sort order and tie-breakers, byte encoding, number formatting. Write them as a table before writing code.
2. Implement the reference in one language with the pinned semantics spelled out (explicit floor, explicit mask, explicit comparator).
3. Port line by line, translating each pinned semantic to the target idiom (`Math.floor`, `((a % m) + m) % m`, `Math.imul(...) >>> 0`, `& 0xFFFFFFFF`, numeric comparator, key-sorted serialization).
4. Run canonical vectors in every language: empty input, zero, negatives, boundary values (`0`, `2^31 - 1`, `2^32 - 1`), tie cases, and already-sorted/reverse-sorted inputs. Outputs must be byte-identical, not merely close.

## Procedure B: Hash and CRC Kernel Recipe (U32)
- Initialize the standard offset/basis (FNV-1a: `2166136261`; CRC-32 IEEE: start `0xFFFFFFFF`, final XOR `0xFFFFFFFF`).
- Per byte: fold then multiply (order matters: FNV-1a is xor-then-multiply; CRC processes the byte through the reflected polynomial table).
- Keep width exact: `Math.imul` plus `>>> 0` in TypeScript, `& 0xFFFFFFFF` after each step in Python. Validate against known check values: CRC32 of `123456789` is `0xcbf43926`, CRC32 of empty text is `0`, FNV-1a32 of empty text is the offset basis, FNV-1a32 of `foobar` is `0xbf9cf968`.

## Procedure C: Numeric Sort and Euclidean Remainder Recipes
- Numeric ascending sort without mutation: copy the input, sort the copy with comparator `(a, b) => a - b`, return the copy. Python equivalent: `sorted(xs)` (never `xs.sort()` on caller data).
- Euclidean remainder for positive modulus `m`: `((a % m) + m) % m` in TypeScript; `a % m` in Python already yields a non-negative result for positive `m`. Test negative dividends and exact multiples (remainder `0`).

## Procedure D: Divergence Hunt## Procedure E: Porting a Uni Kernel (four-target parity)
1. Pin the Uni contract first: `requires` bounds, loop shapes (`.length` with `?? 0` reads, or literal bound with break), state enum, column layout. Write the semantics table (Procedure A) against the Uni source.
2. Port to Python and TypeScript with the same pinned semantics; keep Uni as the parity oracle (`unic test --all-targets --targets ts,c --require-exit-zero`).
3. Run the canonical vectors in every language including boundary and tie cases; outputs must be byte-identical. Profile honesty: app-only Uni shapes (record spread, mutable arrays, generics, dot-variants) downgrade to kernel forms before porting (see `unistruct-starscript` Law 7).


- If outputs differ, bisect by value class: sign (negatives, `-0`), magnitude (32-bit overflow, large ints), ordering (ties, string-vs-numeric sort), formatting (float repr, key order). Fix the semantic, not the test vector. Re-run the full vector set in all languages after every fix.
