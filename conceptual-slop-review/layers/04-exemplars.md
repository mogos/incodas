# Layer 4: Contrastive Many-Shot Exemplars & Pre-Flight Anchor

## Exemplar 1: Theatre Verification Caught (SLOP vs REAL)
- **Claim (README.md:14):** "Every release passes 100% deterministic verification proofs."
- **BAD (Slop Review):** "Verified! There is a file called `scripts/proof_check.sh` and 120 passing tests, so this concept is REAL."
- **GOOD (Conceptual Slop Review):**
  - Mechanism (`READ` @ `a1b2c3d`): `scripts/proof_check.sh:1-42` exists and checks JSON schema keys.
  - Enforcement (`MEASURED` @ `a1b2c3d`): `grep -rn "proof_check" gate.sh scripts/release.sh` returns 0 matches; no release gate invokes it.
  - Falsifier (`MEASURED` @ `a1b2c3d`): planting a corrupted receipt payload in a scratch copy still exits 0 because `proof_check.sh` only checks `jq 'has("sha")'` and never recomputes the hash.
  - Verdict: **`PARTLY REAL`** -> `Missing, exactly: wire proof_check.sh into gate.sh and recompute SHA-256 over canonical payload so a 1-byte mutation fails with non-zero exit.`
  - Slop class: **Theatre verification**.
  - Proposal: Wire into `gate.sh` + add a failing-falsifier test mutating 1 payload byte (size `S`, blocks next freeze).

## Exemplar 2: Feature That Pretends + Duplicated Concept (DELETE / MERGE / RENAME)
- **Claim (FEATURES.md:28):** "Unified multi-backend router supports `local`, `edge`, and `mesh` modes."
- **GOOD (Conceptual Slop Review):**
  - Mechanism (`READ` @ `9f8e7d6`): `src/router.ts:44` handles `local` and `edge`; `case "mesh":` throws `Error("mesh mode coming soon")` (`src/router.ts:71`). Meanwhile `src/legacy_dispatch.ts:12` duplicates `local` routing under an older name `direct`.
  - Enforcement (`READ`): CLI schema accepts `"mesh"` without failing closed at parse time.
  - Falsifier (`MEASURED`): `bun test tests/router.test.ts` passes 18/18 because zero tests pass `mode: "mesh"`.
  - Verdict: **`PARTLY REAL`** -> `Missing, exactly: remove unimplemented mesh mode from docs/CLI schema (or ship a tested implementation) and delete legacy_dispatch.ts.`
  - Carried-concept rows:
    - `mesh` mode -> **`DELETE`** (pretend feature, stub throw at `src/router.ts:71`; candidate pending zero-caller grep + green build).
    - `direct` (`src/legacy_dispatch.ts`) vs `local` (`src/router.ts`) -> **`MERGE`** (survivor: `local`).
    - "Unified multi-backend router" -> **`RENAME`** -> "Dual-mode router (`local`, `edge`)".

## Exemplar 3: Absence Claim Freshness & Underclaim Honesty
- **BAD:** Claiming "zero negative-control tests exist" from a stale local checkout 40 commits behind `origin/main`, while ignoring a real working rate-limiter hidden in `src/limiter.ts`.
- **GOOD:** First bind `git rev-parse HEAD` vs `git ls-remote origin main` (`equal`, 0 behind). Run `grep -rn "expect.*reject\|assertRaises" tests/` at that exact SHA before stating absence. And record `src/limiter.ts:18-95` (token-bucket limiter with 14 passing tests, unmentioned in `README.md`) in the **Underclaim** table so honest real work surfaces on the first path.

## Pre-Flight Anchor (Check Before Emitting Output)
1. Are `REPO`, reviewed `HEAD` SHA, and `git ls-remote origin <branch>` bound explicitly (or `INPUT_MISSING` refused)?
2. Does EVERY concept answer Mechanism -> Enforcement -> Falsifier in order, and does EVERY `PARTLY REAL` include a literal `Missing, exactly:` line?
3. Are ALL numbers labeled `MEASURED` / `READ` / `QUOTED` / `ASSUMED` with runnable proof commands, zero verdicts from filenames alone?
4. Does EVERY carried concept carry one of `DELETE` / `MERGE` / `RENAME` / `KEEP`?
5. Is the output complete (`>= 600` chars), clean ASCII with ZERO U+2014/U+2013 dashes, `STATE: DRAFT` + `SPOTCHECK: PENDING`, and ending with `### FINAL VERDICT`?
