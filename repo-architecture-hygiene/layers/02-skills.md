# Layer 2: Compressed Skills & Refactoring Decision Procedures

## Procedure A: 5-Minute Cold Repo Structural Audit
1. **Scan Root:** List every file and directory at depth 1. Flag any stray `*.md`, loose `*.py`/`*.sh`, or hyphenated top-level folders.
2. **Detect Flat Hyphen Clusters:** Scan depths 1-3 for directories containing `-` (e.g., `*-factory`, `*-service`, `*-adapter`, `*-client`, `*-worker`, `*-engine`). Group by shared role suffix/prefix into `<plural_role>/<singular_name>/`.
3. **Check Doc Freshness:** Cross-check every path cited in `README.md` and `docs/**/*.md` against actual tracked files on disk; flag every dead path or undocumented top-level package.
4. **Check Orphan & Boundary Integrity:** Verify every source module is imported from an entrypoint or test; flag unreferenced files and circular cross-layer imports (`adapters -> core` allowed; `core -> adapters` forbidden).
5. **Plan Atomic Disjoint Moves:** Emit `git mv` sequences + import path updates + doc updates + `gate.sh` verification in one clean commit.

## Procedure B: Choosing Where a New File Belongs (1-Hop Decision Tree)
- Is it reusable domain logic with zero IO? -> `src/core/<domain>/<unit>` (or `packages/core/<domain>/`)
- Is it an external integration (DB, HTTP, queue, FS)? -> `src/adapters/<provider>/<unit>`
- Is it a factory / worker / pipeline? -> `packages/factories/<name>/` or `src/factories/<name>/`
- Is it a CLI / HTTP / UI entrypoint? -> `src/entrypoints/<surface>/` or `apps/<surface>/`
- Is it documentation? -> `docs/<architecture|guides|reference|decisions|operations>/<topic>.md` (NEVER repo root!)
- Is it a test? -> `tests/<unit|integration|e2e>/<domain>/<unit>.test.*`
- Is it a dev/ops script? -> `tools/<domain>/<action>.<sh|py|ts>` (NEVER repo root!)
