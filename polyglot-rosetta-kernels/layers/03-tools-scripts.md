# Layer 3: Exact Commands, Oracle Discipline and Templates (Polyglot Kernels)

## Oracle Discipline
- TypeScript kernels are graded by execution under Bun against exact-value assertions and a non-mutation check on caller inputs. Python kernels are graded by stdlib-only execution. `.uni.ts` parity is graded by cross-target identical output. Assume hostile vectors: empty, negative, zero, ties, and unsorted-order preservation cases.
- Return ONLY the requested fenced block or JSON object when the prompt says so. No prose, no explanations inside the code block, no extra exports beyond the requested signature (helpers stay private).

## Self-Check Vectors (run before submitting)
```bash
# CRC-32 (IEEE, unsigned): "" -> 0 ; "123456789" -> 0xcbf43926
# FNV-1a 32-bit (unsigned): "" -> 2166136261 ; "foobar" -> 0xbf9cf968
# Numeric sort must copy: input [10, -2, 3, 2, 100] unchanged after the call
python3 -c "assert sorted([10,-2,3,2,100]) == [-2,2,3,10,100]; assert ((-1 % 5) == 4)"
```

## TypeScript Kernel Template (adapt names to the request; keep semantics)
```typescript
export function exampleKernel(xs: readonly number[]): number[] {
  const out = [...xs];
  out.sort((a, b) => a - b);
  return out;
}
```

## Ban List (instant fail patterns)
- Bare `.sort()` on numbers; in-place `.sort()` on a caller array; signed hash returns without `>>> 0`; bare `%` on negative dividends when a non-negative remainder is required; `-0`, `NaN`, or `Infinity` in results; unsorted object keys in serialized JSON; any import of a non-stdlib (Python) or any external package (TypeScript); any U+2014 em dash.
