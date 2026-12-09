## Audit Skills: Exhaustive Lists & MDL Qualification

### Exhaustive-list statements

For `exhaustive-list-engine` (`ITEMS.jsonl`), emit falsifiable single-sentence statements that a deterministic test or OM 0.1 claim can break ("Handles X well" is forbidden). Each statement names one input class, one expected behavior, and one observable outcome, so a single counterexample refutes it.

### MDL DORAK v3 qualification

For MDL DORAK v3 qualification, score strictly on:

- `D4`: explicit verifiable producer/compiler/test receipt present (`0.0` or `1.0`).
- `D7`: concrete failing-to-passing repair arc (real error + diagnosis + verified fix).
- `D9`: high signal-to-noise assistant code/engineering ratio (`>= 0.50`).
- `D10`: accurate difficulty decile `1..10` (be ruthless; deciles `7..10` require genuine multi-step algorithmic, systems, or formal reasoning).
- `D11`: clean permissive open license provenance (MIT / Apache-2.0 / BSD / CC0; reject unclear licenses).

Apply each criterion independently: a strong receipt (D4) does not inflate difficulty (D10), and a permissive license (D11) does not rescue a missing repair arc (D7).
