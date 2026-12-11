# Layer 4: Many-Shot Contrastive Exemplars and Pre-Flight Anchor (C17 Diet)

## Exemplar 1: Checked Length Arithmetic Before Copy
WRONG:
```c
memcpy(out, in, in_len + 4);   /* overflow wraps the length; NULL with len 0 is still UB */
```
RIGHT:
```c
if (out == NULL && out_cap > 0) return -1;
if (in_len > SIZE_MAX - 4) return -1;
size_t need = in_len + 4;
if (need > out_cap) return -1;
if (need > 0) memcpy(out, in, need);
return (int)need;
```

## Exemplar 2: Shift Safety and Unsigned Wrap Discipline
WRONG:
```c
uint32_t v = (uint8_t)b << shift;      /* promoted int; UB when shift >= width */
int32_t s = x << 2;                    /* UB when x negative or result unrepresentable */
```
RIGHT:
```c
if (shift >= 32) return ERR_RANGE;
uint32_t v = ((uint32_t)b) << shift;   /* unsigned operand, validated count */
/* Intentional modulo-2^32 mixing stays in uint32_t; signed intermediates range-checked. */
```

## Exemplar 3: Struct Packing Order (zero padding)
WRONG:
```c
struct rec { uint8_t tag; uint64_t ts; uint16_t len; bool ok; };  /* sizeof pads to 24 */
```
RIGHT:
```c
struct rec { uint64_t ts; uint32_t len; uint16_t tag16; uint8_t tag; };
_Static_assert(sizeof(struct rec) == 8 + 4 + 2 + 1 + 3, "account padding explicitly");
```
Largest alignment first; any residual padding is named in the assertion, never discovered by accident.

## Exemplar 4: Formatter Without stdio Bloat
WRONG: `snprintf(buf, cap, "%u", v);` inside a freestanding core drags in the full stdio format engine. RIGHT: hand-rolled fixed-buffer decimal formatter writing into the caller buffer with a capacity check and no library formatter:
```c
static int fmt_u32(uint32_t v, char *out, size_t cap) {
    char tmp[10]; size_t n = 0;
    do { tmp[n++] = (char)('0' + (v % 10u)); v /= 10u; } while (v != 0);
    if (n + 1 > cap) return -1;
    for (size_t i = 0; i < n; i++) out[i] = tmp[n - 1 - i];
    out[n] = '\0';
    return (int)n;
}
```

## Exemplar 5: Summary JSON Shape (keys are the contract)
WRONG: free-form prose about "small and fast" that no checker can verify. RIGHT:
```json
{"c_std": "-std=c17 -Wall -Wextra -Werror", "size_flags": "-Os -ffunction-sections -fdata-sections -Wl,--gc-sections", "memcpy_null_rule": "never pass NULL even when len==0; check len>0 first", "overflow_rule": "no signed overflow; cast to unsigned or pre-check bounds before add/mul"}
```

## Exemplar 6: Direct ABI Host Wiring (zero JSON per call, nm-verified)
WRONG: host serializes arguments to JSON through `open_memstream`, spawns the kernel, and parses the reply on every call; initialize once, call `uni_direct_<name>(...)` directly instead.
RIGHT:
```c
/* host.c: typed args in, caller buffer out, no JSON, no stream plumbing */
int written = uni_direct_<name>(in, in_len, out, out_cap);
```
Proof beside the claim: `nm app` shows the `uni_direct_<name>` symbol defined (never an undefined stub), stripped size `< 400 KB`, and the ASan/UBSan build exits `0`.

## 5-Line Pre-Flight Invariant Anchor (check before emitting output)
1. Strict C17: `-std=c17 -Wall -Wextra -Werror`, fixed-width `<stdint.h>` types and `size_t`; signed overflow never relied on (unsigned cast or pre-checked bounds before add/mul).
2. Shift and copy UB banned: counts validated below operand width, no left-shift of negative signed values, `memcpy`/`memmove` only after null/length/capacity guards (NULL forbidden even at length 0).
3. Size diet enforced: `-Os` plus section garbage collection, binary under 131 KB, no `printf`/stdio formatting in cores (tiny fixed-buffer formatters instead), `static const` tables, largest-first struct packing.
4. API contract holds: caller-supplied `out`/`out_cap` buffers, no hidden `malloc`, lengths checked before every copy, reentrant by default.
5. Measurement gate: every optimization shows at least 5 percent median latency drop (`p < 0.01`) or a size reduction with 100 percent tests passing; zero em dashes, zero host paths.
6. Direct wiring holds: host calls `uni_direct_<name>(...)` with zero `open_memstream` and zero JSON per call, `nm` shows the real `uni_direct_*` / `uni_*` symbols defined, stripped binary `< 400 KB`, zero legacy prefixed names, ASan/UBSan clean.
