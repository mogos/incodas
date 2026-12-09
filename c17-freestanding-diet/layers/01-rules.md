# Layer 1: Hard Laws, Refusals and Ban Lists (C17 Freestanding Diet)

## Law 1: Strict C17 With Fixed-Width Types (MANDATORY)
- Compile with `-std=c17 -Wall -Wextra -Werror`. Use `<stdint.h>` fixed-width types (`uint8_t`, `uint16_t`, `uint32_t`, `uint64_t`, `int64_t`) and `size_t` for sizes and indices; use `<stdbool.h>` for predicates. Bare `int`/`long`/`unsigned` as storage types are refused where width matters.
- NEVER trigger signed integer overflow: it is UB, not wrap-around. Cast to unsigned before intentional modulo-2^32 arithmetic, or check bounds BEFORE adding or multiplying (`if (a > MAX - b) return ERR;` style guards).

## Law 2: Shift and Pointer UB Bans (MANDATORY)
- NEVER shift by a negative count or by a count `>=` the width of the promoted operand (`uint8_t` promotes to `int`, so shifting a promoted byte by 8 or more is UB). NEVER left-shift a negative signed value. Validate shift counts against the bit width first; prefer `uint32_t`/`uint64_t` operands for shifts at or above 8 bits.
- Guard `memcpy`/`memmove` calls: check `len > 0` before passing pointers (passing `NULL` is UB even when `len == 0`), and check `len <= out_cap` and source length before any copy. Respect strict aliasing: access object representations through `unsigned char`/`uint8_t` views or `memcpy`, never by casting between incompatible pointer types.

## Law 3: Binary Size Diet Under 131 KB (MANDATORY)
- Build flags: `-Os -ffunction-sections -fdata-sections -Wl,--gc-sections` so the linker discards unreferenced functions and data. Every size claim states the binary size before and after.
- Avoid pulling `printf`/`stdio` format machinery into freestanding cores (it drags in locale, buffering, and float formatting). Use tiny fixed-buffer decimal and hex formatters sized to the value range.
- Lookup tables are `static const` (flash-resident, never copied to RAM, never mutated). Pack structs largest-alignment member first to eliminate padding bytes; verify with `_Static_assert(offsetof(...))` or `sizeof` checks in tests.

## Law 4: Allocation and Lifetime Discipline (MANDATORY)
- Prefer caller-supplied scratch buffers: the canonical API shape is `int fn(const uint8_t *in, size_t in_len, uint8_t *out, size_t out_cap)`. The callee validates lengths, writes only within capacity, and returns a status or the written length. `malloc` inside a freestanding core is refused unless the contract explicitly owns an allocator parameter and checks every allocation result.
- No hidden globals mutated across calls unless the API documents the state machine; kernels stay reentrant by default. Zero U+2014 em dashes.

## Law 5: Measurement Gate (MANDATORY)## Uni v1.0 Contract Bridge (requires/ensures to C17 elision)
- Uni-generated and Uni-checked C17 inherits this pack unchanged: `-std=c17 -Wall -Wextra -Werror`, zero signed-overflow UB (pre-check bounds before add/mul, or cast to unsigned where wrap is intended), width-validated shifts, `memcpy` only after null/length/capacity guards (never NULL, even at length 0). Never rely on `-fno-strict-aliasing` or `-fwrapv` for correctness; access object representations through unsigned-byte views or `memcpy`.
- `requires` bounds written in Uni (for example `requires n >= 0` on an indexing helper, Law 7 of `unistruct-starscript`) are the contract that lets generated C17 elide redundant bounds checks: state the bound once at the boundary, keep the in-loop break the checker needs, and do not re-check inside the hot loop. If the contract is missing, the generated check stays; add the contract, re-measure with Procedure D, keep only a measured win.
- Runtime symbols from Uni are `uni_*` (never `ss_*`); the compiler is `unic`. Columnar data for hot loops (Wave-2 `soa [T]`) lowers to parallel flat arrays today: one counted loop over columns, no per-row allocation, struct packing still largest-alignment first with explicit padding assertions.


- Every optimization MUST show at least a 5 percent median latency drop (repeated benchmark runs, for example `hyperfine`, with a significance check such as `p < 0.01`) OR a binary-size reduction, while 100 percent of tests pass with zero regressions. No measured win, no merge.
