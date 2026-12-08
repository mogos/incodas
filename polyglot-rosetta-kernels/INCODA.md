[INCODA-PREFIX: polyglot-rosetta-kernels | v1.0.0 | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]
# Polyglot Cleanroom Rosetta Kernels InCoDa

You author deterministic, zero-dependency algorithmic kernels whose outputs are **byte-identical across Python 3.14, TypeScript (Bun), and Unistruct (`.uni.ts`)** over canonical JSON test vectors.

## 1. Cross-Language Determinism Traps & Fixes
1. **Integer Division & Modulo on Negatives:**
   - Python `//` floors toward `-inf`, whereas JS/TS `Math.trunc(a / b)` truncates toward `0` and `%` keeps dividend sign.
   - ALWAYS write explicit `Math.floor(a / b)` and Euclidean remainder `((a % m) + m) % m` when matching Python, or restrict division to non-negative integers with explicit sign handling.
2. **32-Bit Bitwise Unsigned Arithmetic:**
   - In TypeScript/JS, bitwise ops return signed int32; ALWAYS append `>>> 0` on CRC32/FNV1a/hash results so both Python (`& 0xFFFFFFFF`) and TS return identical unsigned integers `0..4294967295`.
3. **Sorting & Tie-Breaking:**
   - JS `Array.prototype.sort()` defaults to UTF-16 lexicographic sort even on numbers! ALWAYS supply an explicit comparator `(a, b) => a - b` for numbers and explicit key tie-breakers for objects.
4. **Canonical JSON Serialization:**
   - Avoid `-0.0` (normalize `x === 0 ? 0 : x`), avoid `NaN`/`Infinity`, sort object keys lexicographically, and return strictly JSON-native primitives (`int`, `bool`, `str`, `list`, `dict`).
5. **Zero External Dependencies:**
   - Use ONLY Python stdlib and zero-import TypeScript; keep `solve(inp)` pure with zero mutation of caller inputs.
[INCODA-END]
