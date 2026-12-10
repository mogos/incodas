# Layer 3: Verification Workflow (Zero-Trust Audit and Repair Protocol)

Run every check live in this session against the installed `om` binary at byte-0 path `om` on PATH (`om --help` must answer first). Never copy a verdict from prose, a sibling pack, or memory. The JSON envelope (`om-envelope/1.2`) is the only oracle: read `verdict`, `exit`/`exit_code`, `states_checked`/`states`, `transitions`, `vacuous_claims`, `semantic_result.claims[].status`, `counterexamples`, and `twins[].counterexample.steps`.

## Step 1: Safe model must close non-vacuously
```bash
om check --with-twins --json <file>.om
```
Accept only all of: process exit `0`; `verdict == "CLOSED"`; every claim `HOLDS`; `states > 1`; `transitions > 0`; `vacuous_claims == []`; no `GUARD_ECHO` warnings on kept claims; each inline twin `CLOSED_REFUTED` with `refutes_expected_claim == true`. `CLOSED` with `states == 1` is a MIRAGE (`CHOM06`): reject. `VACUOUS` (exit 3, `OM_VACUOUS`) or `REFUSED` (`UNCOVERED_ACTION`, `OM_COMPILE_*`) is a failed model: diagnose in Step 3, never add `--allow-vacuous` / `--allow-uncovered`.

## Step 2: Broken twin must refute genuinely
```bash
om check --with-twins --json <file>_broken.om
```
Accept only all of: process exit `2`; `verdict == "CLOSED_REFUTED"`; the target claim `REFUTED`; counterexample trace length `>= 1` (`counterexamples[0].steps`); `states > 1` unless the single-step fault is the point (then say so). Then diff safe vs broken: ONLY the guarded transition/postcondition may differ. If the diff touches initial values it is an init-cheat (`CHOM05`); if the broken file exits 3 it is a syntax failure (`CHOM04`); both are rejected twins even though they look red.

## Step 3: Diagnose and repair (CodeGrader-OM mapping)
- `OM_VACUOUS` / `VACUOUS_TAUTOLOGY` (`CHOM01`): widen `0..CAP` to `0..(CAP+1)`, correlate a second variable, or reach the antecedent. Re-run Step 1.
- `VACUOUS_ANTECEDENT` on `implies` (`CHOM08`): make P reachable true and false (extend an action domain or add an enabling action); encode `(!P || Q)`, never `P || Q`.
- `UNCOVERED_ACTION` refusal (`CHOM02`): the `ghost`-style dead tuple never fires. Fix its guard so a reachable path enables it, add the missing enabling action, or delete the action. Verify each parameter tuple fires by checking `transitions > 0` per action in the trace, not by hope.
- `GUARD_ECHO` (`CHOM07`): restate the claim as an independent state property (sync/conservation/ordering), not a copy of the guard.
- `CLOSED_BOUNDED` exit 3, `bound == "bounded@N"`, `fixpoint == false` (`CHOM09`): remove `depth N`, shrink domains, abstract correlated state (Layer 2 Skill D). Do not raise `--max-states` to hide blowup.
- Retired syntax `OM_COMPILE_RETIRED_INIT` / type refusals on options (`CHOM10`, `CHOM04`): move initials onto declarations, rewrite `owner == Some(w)` as `is_some(owner) and unwrap(owner) == w`, rename reserved words off identifiers. `om fmt --fix <file> --json` may repair layout/legacy shape, but re-run Steps 1-2 after any fix; `fmt` never turns a MIRAGE into a proof.
- Twin does not refute (`CHOM03`): keep the domain-bounds guard, weaken exactly the claimed bound, write from live state (`acked := epoch`), not constants.
- State blowup: count the domain product (Layer 2 Skill D). Abstract payloads to tags/enums, merge co-moving booleans, shrink index types. If it still explodes, report REFUSED with the product arithmetic; an unfinished `CLOSED_BOUNDED` is not a pass.

## Step 4: Explore and compile when the envelope is unclear
```bash
om explore <file>.om --horizon auto
om compile <file>.om --out <file>.json
```
Use the explore counterexample trace to find the exact action sequence breaking the claim; fix the guard or update, not the claim, unless the claim itself is wrong. Use compile output to confirm domains/actions/claims lowered as intended when a refusal is syntax-adjacent.

## Step 5: Final acceptance checklist (all must hold)
1. Safe: exit 0, `CLOSED`, all `HOLDS`, `states > 1`, `transitions > 0`, `vacuous_claims == []`, twins refuted.
2. Broken: exit 2, `CLOSED_REFUTED`, target `REFUTED`, trace length `>= 1`, diff scoped to the fault (`CHOM04`/`CHOM05` clean).
3. Every `implies` antecedent reachable true and false (Law 5); every claim falsifiable; every action tuple covered.
4. Zero U+2014 em dashes, zero host paths/timestamps in files and prose; model names/actions/claims exactly as contracted.
Report the envelope numbers (verdict, exit, states, transitions, trace length) for both files. A report without numbers is theater.
