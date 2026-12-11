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

## Law 5: Measurement Gate (MANDATORY)
- Every optimization MUST show at least a 5 percent median latency drop (repeated benchmark runs, for example `hyperfine`, with a significance check such as `p < 0.01`) OR a binary-size reduction, while 100 percent of tests pass with zero regressions. No measured win, no merge.

## Law 6: uni_direct_* Direct C ABI Host Wiring (MANDATORY)
- Call `uni_direct_<name>(...)` directly from C17 hosts with typed arguments and caller buffers. Zero `open_memstream` and zero JSON serialize-parse per call on the host path: a host that marshals through JSON to reach a kernel function is refused, however correct its output looks.
- Verify the real wiring with `nm` on the linked binary: the `uni_direct_<name>` (and any `uni_*`) symbols the host calls must be present as defined symbols. A missing symbol, an undefined reference satisfied by a stub, or a bypass around the direct entrypoint is cheating and fails the build check.
- Naming and size gates ride with the wiring: zero legacy prefixed symbol spellings anywhere in the host or core, stripped binaries under 400 KB, and ASan/UBSan clean in the test build. State the `nm` lines, stripped size, and sanitizer exit code beside every wiring claim.
- Note on budgets: Law 3 keeps freestanding cores under 131 KB; a host binary linking a direct entrypoint must additionally stay under 400 KB stripped. Report both numbers when both apply.
