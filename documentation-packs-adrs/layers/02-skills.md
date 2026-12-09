## Layer 2: Canonical MOGOS Documentation Pack Architecture & Drift Discipline

### 2.1 Canonical Repo Root Doc Pack (Minimum Truthful Surface)
Every production repo maintains a clean, non-redundant root pack (never clutter root with random stray `.md` notes; put detailed guides under `docs/`):
- `README.md` (hybrid): 1-sentence essence, install + first runnable command in < 60s, link map to the rest of the pack.
- `QUICKSTART.md` (Tutorial): 5-minute zero-to-working path with exact commands and captured expected output.
- `ARCHITECTURE.md` (Explanation): Trust boundaries, data flow, layer diagram, invariants, and links to `docs/adr/ADR-<PROJECT>-0000-index.md`.
- `API.md` (Reference): Complete typed surface (signatures, parameters, return types, exact error codes, edge cases, runnable examples).
- `CHEATSHEET.md` (Reference): Dense 1-page copy-paste command/flag lookup table.
- `LEARNINGS.md` (Operational memory): Append-only non-obvious failure classes with root cause, fix, and receipt.
- `AGENTS.md` (One agent instruction file): Repo-specific fences, gates, and non-derivable constraints.
- `QUALITY-BAR.md` & `FLOORS.md`: Measurable release floors and gate commands.

### 2.2 Five Pre-Flight Questions Before Writing Any Doc
1. Can a stranger go from zero to working output in < 5 minutes using ONLY this doc?
2. Which claim or command could silently drift from code, and what gate catches it?
3. Is this doc strictly ONE Diataxis type (Tutorial vs How-To vs Explanation vs Reference)?
4. Is the failure / error-recovery path documented alongside the happy path?
5. Are decision state (`status`) and code state (`implementation_status`) kept strictly separate?
