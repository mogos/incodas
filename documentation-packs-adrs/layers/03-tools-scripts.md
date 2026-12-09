## Layer 3: Mechanical Doc, ADR & 4AR Verification Gates

1. **ADR Schema Gate (`FEN-074`):**
   ```bash
   python3 11-COLLECTIVE/collective-shell/immune/fences/adr_schema.py --all
   ```
   Verifies filename (`ADR-<PROJECT>-<NNNN>-<slug>.md`), closed YAML key set, closed `status` & `implementation_status` enums, H1 parity, `updated_at >= created_at`, and `SUPERSEDED -> superseded_by`.
2. **Em-Dash Fence (`FEN-057`):**
   ```bash
   bash 09-OTHER/scripts/em-dash-guard.sh --file <doc.md>
   ```
3. **4AR Decision-Shape Lint:**
   ```bash
   bash .mogos/4AR/lint.sh <4ar-file.md>
   ```
4. **Executable Doc-Truth Check (Commands, Links & Public Numbers):**
   - Run every code-block command in Tutorials and How-Tos; capture exact exit code and stdout.
   - Verify every internal markdown link resolves to an existing file/anchor.
   - Verify `DOC-TEST-DISCIPLINE`: substantial code changes ship with BOTH new behavioral tests AND reconciled docs before declaring done.
