# Layer 2: Compressed Skills and Decision Trees (Architecture Elegance Designer)

## Scan procedure (Stage 0 to 2)
1. Stage 0 inventory: modules with surface and callers. Output `inventory` entries with `module`, `surface`, `callers`, `owner`.
2. Stage 1 friction map: one finding per painful change, each with the concrete change that hurts and the files it touches. Output `frictions` entries with `id`, `change_that_hurts`, `touched_paths`.
3. Stage 2 verdicts: one move per friction (`freeze`, `seam`, `merge`, `split`) with the future change it makes cheap. Output `moves` entries with `friction_id`, `move`, `cheapens`, `seam` (or empty string when no seam).

## Decision rules
- The same invariant enforced in two modules: `freeze` the contract at the enforcing module and make the second module a caller. Never merge just to fix ownership.
- Two modules that always change together and share one test file: `merge` candidate. Keep both names only if an external caller imports them separately.
- One file, two change reasons (for example parsing and rendering): `split`, with the seam at the data shape between them.
- A paid or accelerated variant is plausible within two release cycles: `seam` it as `moduleX <-> moduleX-pro` now, with the static selection point named. No plausible variant: no seam; record the trigger in `deferred_seams`.
- A contract three callers already depend on: `freeze` first, restructure second. Never move a boundary and redefine it in the same change.

## Frozen contract template (one per boundary)
Each contract states: `boundary`, `version`, `inputs`, `outputs`, `errors`, `ordering`, `owner`. The `ordering` field is required whenever sequence, priority, or timing is observable. A contract without an error shape is unfinished.

## Seam naming and selection
- Pair spelling is fixed: default `moduleX`, pro `moduleX-pro`, identical frozen contract on both sides.
- Selection points are static: build flag, config value read once at composition, or import alias. Runtime `if (mode === "pro")` inside callers is the refused shape.
- The `seams` output entries carry `default_module`, `pro_module`, `contract` (the boundary name), `selection`, `status` (`ready` when both sides exist, `PROOF_GAP` when the pro side is scheduled but unwritten).

## Elegance check before emitting
- Every friction has exactly one move; every move names the change it cheapens.
- Every invariant in `invariant_owners` maps to exactly one module; no module owns the same invariant twice.
- Every seam references a frozen contract by boundary name, and every contract has an owner.
