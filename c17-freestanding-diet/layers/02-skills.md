# Layer 2: Compressed Skills and Decision Procedures (C17 Diet)

## Procedure A: Writing a Freestanding Kernel Function
1. Fix the contract first: input pointer plus length, output pointer plus capacity, return status or written length. Document which errors are reported (null out with nonzero capacity, length overflow, insufficient capacity).
2. Validate in order: nullability paired with nonzero lengths, arithmetic overflow on any `len` computation, capacity sufficiency. Only then touch bytes.
3. Compute with unsigned types where wrap-around is intended; with checked signed arithmetic where it is not. Cast explicitly at every width change.
4. Copy with `memcpy`/`memmove` only after the length and null guards; format numbers with hand-rolled fixed-buffer helpers, never `printf` family, inside the core.

## Procedure B: Struct Layout and Table Placement
- Order members largest alignment first (`uint64_t`, `uint32_t`, `uint16_t`, `uint8_t`, `bool`), then verify `sizeof` equals the sum of member sizes (zero padding) with a static assertion in a test build.
- Tables: `static const uint8_t TABLE[N] = {...};` at file scope. If a table would exceed a few KB, prefer a computed formula (polynomial CRC generated on the fly costs code bytes but zero table bytes; choose by measurement, state the tradeoff).

## Procedure C: Overflow and Shift Safety Checks
- Addition: `if (b > UINT32_MAX - a)` style pre-checks, or widen to `uint64_t` and range-check. Multiplication: divide-check (`if (a != 0 && b > MAX / a)`) or widen with a range check.
- Shifts: assert `count < width` at the API boundary; widen operands to at least the shift target width before shifting; never shift signed negatives left. Hostile-input tests: maximum lengths, counts at width-1/width/width+1, zero lengths, null-with-zero-length calls.

## Procedure D: Size and Performance Measurement## Procedure E: Uni Contract to C17 (generated kernels)
1. Read the Uni `requires`/`ensures` clauses as the C contract: precondition bounds, postcondition ranges. Port them verbatim into the C header comment and the entry guards.
2. Generate or write C17 with the same shape: caller buffers, validated lengths, unsigned wrap only where intended. Confirm no signed-overflow, shift-width, or strict-aliasing UB under `-fsanitize=address,undefined` test builds.
3. Verify `uni_*` symbol naming at the boundary (`nm` or header grep) and run the four-target parity discipline from `unistruct-starscript` (`unic test --all-targets --require-exit-zero`) when the kernel originates in Uni.
4. Measure size and latency (Procedure D). A contract that elides a check must show the size or latency win; otherwise keep the check.


1. Record baseline: binary size (`size`/`stat`) and median latency over repeated runs (at least 10, `hyperfine` or equivalent), tests green.
2. Apply one optimization (flag change, table removal, layout repack, formatter swap).
3. Re-measure: keep the change only with at least 5 percent median latency drop (`p < 0.01`) or a size reduction, and all tests passing. Revert otherwise; a slower or larger "optimization" is a regression.
