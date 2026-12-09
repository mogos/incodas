## Layer 3: Mechanical Verification Gates & Commands

Every Unizero / StarOS-floor / MindOS-floor kernel change MUST pass all 4 deterministic gates before acceptance:

1. **Zero-Legacy & Em-Dash Fence (OPEN `Unizero`):**
   ```bash
   python3 scripts/check-zero-star.py --strict-all
   ```
2. **Uni Compiler Admission (`app/v1/0.1` or freestanding `s0-v1/0.1`):**
   ```bash
   unic check --profile app/v1/0.1 src/**/*.uni.ts
   ```
   - Zero `SSC4376` unproven array reads; zero `any`; zero untyped/forbidden constructs.
3. **Cross-Target Byte-Identical Parity (`TS == C`, Exit 0):**
   ```bash
   unic test --all-targets --targets ts,c --require-all --require-exit-zero tests/<pack>.test.uni.ts
   ```
   - Standalone oracle check: `unic test --all-targets --targets ts,c --input-file input.json --require-exit-zero prog.uni.ts` MUST print `all-targets identical 1/1`.
4. **Formal OM 0.1 Verification + Refuted Twin Falsifier:**
   ```bash
   om check formal/<model>.om --with-twins --json          # MUST exit 0 (CLOSED)
   om check formal/<model>-unfair.om --live --json         # MUST exit 2 (CLOSED_REFUTED)
   ```
   - Every safety invariant gets a positive proof AND a negative control twin that breaks when the guard is removed.
