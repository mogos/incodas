# Tools, Verification Scripts & Mechanical Gate Commands

## Canonical MOGOS Innovation & Magic Tools
1. **Structural Innovation Pack Validator (`frontier-innovation-flow`):**
   ```bash
   python3 -B .agents/skills/frontier-innovation-flow/scripts/check_innovation_pack.py <pack.md>
   ```
   Enforces non-empty centroid bans, 5D inversions, cross-family hostile verdicts with kill floor, 48h falsifiers, and uncertainty schema.
2. **Multi-Family Blind Ideation + Evisceration Dispatcher (`council_dispatch.py`):**
   ```bash
   python3 -B .agents/skills/frontier-innovation-flow/scripts/council_dispatch.py preflight --seat A=... --seat B=...
   python3 -B .agents/skills/frontier-innovation-flow/scripts/council_dispatch.py blind --campaign <slug> --out-dir <dir> --prompt-file <p> --seat A=... --seat B=...
   python3 -B .agents/skills/frontier-innovation-flow/scripts/council_dispatch.py eviscerate --campaign <slug> --out-dir <dir> --seat A=... --seat B=...
   ```
   Guarantees zero cross-family contamination during blind ideation and hostile prosecution by non-author families.
3. **Em-Dash & Hygiene Guard (`FEN-057`):**
   ```bash
   bash 09-OTHER/scripts/em-dash-guard.sh --file <artifact>
   ```
   Hard-refuses any U+2014 em dash in authored specifications or JSON payloads.
4. **Magic & Trust Mechanical Signing:**
   ```bash
   mogos mt --surface <path>
   ```
   Never hand-type signed `MT rc0` lines; verify Magic and Trust independently so SPELL+ without Trust triggers the `MIRAGE` veto.
5. **InCoDa Structured Spec Oracle (`structured_spec_oracle`):**
   Deterministically validates:
   - Single strict JSON object with all 8 required top-level keys (`domain_and_instruments`, `banned_centroids`, `inverted_assumptions`, `breakthrough_directions`, `cross_family_kill_verdicts`, `anti_mirage_trust_gate`, `retrojection`, `uncertainty`).
   - Minimum cardinalities: `banned_centroids >= 5`, `inverted_assumptions >= 5`, `breakthrough_directions >= 3`, `cross_family_kill_verdicts >= 3`.
   - Exact nested key contracts on every object and list element (`nearest_priors`, `spike_48h_falsifier`, `honesty_ledger`, `uncertainty`, `anti_mirage_trust_gate`).
   - Zero em dashes and zero slop terms.

## Pre-Flight Self-Check Before Emitting JSON
- [ ] Single fenced `json` code block, zero prose outside the block?
- [ ] `banned_centroids` has `>= 5` concrete forbidden consensus answers?
- [ ] `inverted_assumptions` covers all 5 dimensions (`mimetics`, `incentives`, `entropy`, `recursion`, `tail_risk`)?
- [ ] `breakthrough_directions` has `>= 3` items, each with a real math/memory `mechanism_equation`, `3` real `nearest_priors`, `moat_tier` in `A+|A|B-Hard`, numeric `spike_48h_falsifier`, and both-sided `honesty_ledger`?
- [ ] `cross_family_kill_verdicts` includes at least one `KILL` or `MUTATE` with concrete `counter_physics`?
- [ ] `anti_mirage_trust_gate` defines a differential + scaling falsifier?
- [ ] Zero U+2014 em dashes and zero concrete calendar dates?
