# Layer 3: Exact CLI Commands and Oracle Gates (OM 0.1)

## Check one model without twins
```bash
om check model.om --json
```
Pass requires exit 0 and `"verdict":"CLOSED"` in the JSON envelope. Read `operation_status` and the per-claim `status` fields under `semantic_result.claims`.

## Check one model with twins
```bash
om check model.om --with-twins --json
```
Pass requires exit 0, verdict `CLOSED`, base claims `HOLDS`, and each twin claim refuted by its counterexample (the twin verdict appears in the same envelope). A twin that escapes the domain or fails to refute refuses closure.

## Explore the state space when a claim is refuted
```bash
om explore model.om --horizon auto
```
Use the printed counterexample trace to find the exact action sequence that breaks the claim, then fix the guard or update, not the claim, unless the prompt claim itself is wrong.

## Format and migrate
```bash
om fmt --fix model.om --dry-run --json
om fmt --fix model.om --json
```
`om migrate <FILE|DIR> [--check]` is the alias for `fmt --fix` on older projects. Apply formatting before the final check so layout never masks a semantic refusal.

## Compile to canonical JSON for inspection
```bash
om compile model.om --out model.json
```
Useful to confirm domains, actions, and claims lowered as intended when a syntax-adjacent refusal is unclear.

## Reading failures quickly
- Exit 3 with `CLOSED_BOUNDED`: a `depth N` bound saturated without fixpoint; remove `depth` and re-check.
- `OM_VACUOUS` classes in the envelope: apply Procedure C (widen domain, correlate vars, reach the antecedent).
- `UNCOVERED_ACTION`: name the unreachable action tuple and fix its guard or add the enabling action.
- Twin not refuted: weaken the twin guard further or flip a coupled write, while keeping the domain-bounds guard from Law 6.
