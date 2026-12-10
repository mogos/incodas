# Layer 2: Compressed Domain Skills & Conceptual Audit Playbook

## 10-Step Review Pipeline
0. **Tool-Turn Budget Discipline (Mandatory):** When executing inside a bounded agent loop (e.g. 20-32 turns), batch your read-only `git`, `find`, and `grep` checks into at most 6-8 turns, then immediately call `write_file` to persist your assigned `SLOP-REVIEW-*.md` artifact on disk BEFORE turn 12. Never exhaust your turn budget exploring without writing the report file. (Read-only applies to product code; writing your assigned `SLOP-REVIEW-*.md` report file is mandatory.)
1. **Bind:** Record repo, reviewed `HEAD` SHA, `git ls-remote origin <default-branch>` SHA + commit distance, clean/dirty flag, and exact split of `RAN` vs `READ ONLY`. If `REPO`, `HEAD`, or first-path docs cannot resolve, emit `INPUT_MISSING` and stop.
2. **Inventory (8 to 20 concepts):** Extract user-facing promises from README, VISION, FEATURES, BATTLECARD, QUICKSTART, and CLI help. A concept is a promised capability or guarantee, never a raw filename.
3. **Three-Question Interrogation:** For every concept, record Mechanism (`path:line` + symbol), Enforcement (write-site/gate), Falsifier (failing test + runner), Verdict (`REAL` / `PARTLY REAL` / `SLOP`), and `Missing, exactly:` where partial.
4. **Carried-Concept Audit:** Hunt orphan abstractions, duplicate names, dead frameworks, and paperwork-over-product; assign `DELETE` / `MERGE` / `RENAME` / `KEEP`.
5. **Overclaim & Underclaim Tables:** Pair every overclaimed sentence (`file:line`) with what code actually does; list hidden real mechanisms in the underclaim table.
6. **Upgrade Proposals:** For each fix, give exact change, slop class removed, concrete falsifier (a planted fault that MUST fail), size (`S`/`M`/`L`), and whether it blocks the next freeze.
7. **Slop Share per Area (Labelled Judgement):** Assign an explicit judged percentage per area with a 1-line rationale. Label it `judgement` (never pretend it is a measured score). `0%` means every claimed word has a mechanism, write-site enforcement, and an active falsifier.
8. **The Three Cuts + Uncomfortable Truth:** Name the 3 smallest cuts that raise honesty most, followed by the plain uncomfortable truth last.
9. **Proof Ledger:** Put a fenced proof ledger near the top listing every command, file, and SHA used.
10. **Spot-Check Handoff:** Emit `SPOTCHECK: PENDING` and `STATE: DRAFT` ready for 3-claim seat verification.

## Strict Skill Boundaries
- **vs `slop-index-engine`:** Static 7-probe proxy (`P1..P7`) without execution. Cite its JSON output as an input row; never fake its numbers by hand.
- **vs `deslop`:** Line/check-level code fixes. Hand it a `ROUTED: deslop` list of code issues met during conceptual review.
- **vs `stupidity-reduction-flow`:** Recurring bad decision classes. Route repeating architectural mistakes as seed rows.
- **vs `elegant-architecture-flow`:** Module ownership & cut lanes. Feed `DELETE` and `MERGE` rows as ADR reshape candidates.
- **vs `reality-gate-flow`:** Live deploy ship/block gate. Conceptual slop review audits repo-SHA honesty and issues no deploy verdict.
