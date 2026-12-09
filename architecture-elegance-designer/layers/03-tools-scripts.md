# Layer 3: Exact Commands, Validation Gates and Templates (Architecture Elegance Designer)

## Validate one design mechanically before emitting
```bash
python3 -c "import json; d=json.load(open('design.json')); print(d['verdict'], len(d['moves']), len(d['seams']))"
```
A design fails validation when any friction lacks a move, any invariant has zero or two owners, any seam names a pipe-delimited pair without both module spellings, or any frozen contract lacks an owner. Fix the design, not the checker.

## Required JSON schema (architecture-elegance/1)
Emit one JSON object with exactly these top-level keys:
- `schema`: the literal string `"architecture-elegance/1"`.
- `system`: the system name as given in the brief.
- `inventory`: list of objects with keys `module`, `surface`, `callers`, `owner`.
- `frictions`: list of objects with keys `id`, `change_that_hurts`, `touched_paths`.
- `moves`: list of objects with keys `friction_id`, `move` (`freeze`, `seam`, `merge`, or `split`), `cheapens`, `seam`.
- `contracts`: list of objects with keys `boundary`, `version`, `inputs`, `outputs`, `errors`, `ordering`, `owner`.
- `invariant_owners`: object mapping each invariant name to its single owning module.
- `seams`: list of objects with keys `default_module`, `pro_module`, `contract`, `selection`, `status`.
- `deferred_seams`: list of objects with keys `pair`, `trigger`, `status`.
- `verdict`: exactly one of `FREEZE_FIRST`, `RESTRUCTURE`, `READY`.
- `proof_gaps`: list of objects with keys `gap`, `probe`, where a probe names the concrete check that would close the gap.

## Verdict rules
- Any unfrozen contract that three or more callers depend on: `FREEZE_FIRST`. Freeze those contracts before any restructure ships.
- Any seam needed for a scheduled variant, or any merge/split move with an owner and a frozen boundary: `RESTRUCTURE`.
- All boundaries frozen, every invariant singly owned, seams ready or explicitly deferred with triggers: `READY`.

## Seam spelling law
Pairs are written `default_module` = `moduleX` and `pro_module` = `moduleX-pro` (suffix `-pro` on the full default name). Example: `renderer <-> renderer-pro`. A pair whose pro side does not exist yet is `status: "PROOF_GAP"` with the trigger recorded in `deferred_seams`; an invented pro module with no trigger is refused.
