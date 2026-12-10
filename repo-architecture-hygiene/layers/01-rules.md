# Layer 1: Hard Structural Rules & WRONG -> RIGHT Fences

## 1. Hierarchical Nesting Over Hyphen-Soup (MANDATORY)
Minimize `-` inside directory and package names. Split compound `<noun>-<category>` or `<category>-<noun>` flat folders into nested `<category>/<noun>/` hierarchies:

| WRONG (Flat Hyphen-Soup - REFUSED) | RIGHT (Hierarchical 1-Hop Taxonomy) | Why |
|---|---|---|
| `packages/flower-factory/` | `packages/factories/flower/` | Groups all factories under `packages/factories/` |
| `packages/rose-factory/` | `packages/factories/rose/` | Siblings discoverable in 1 `ls` |
| `src/postgres-adapter/` | `src/adapters/postgres/` | Clean adapter boundary |
| `src/auth-middleware/` | `src/middleware/auth/` | Separates role from implementation |
| `src/user-service/` | `src/services/user/` | Eliminates suffix repetition |
| `tests/parser-unit-tests/` | `tests/unit/parser/` | Mirrors source layer cleanly |
| `scripts/deploy-staging-helper.sh` | `tools/deploy/staging.sh` | Zero loose root scripts |

## 2. Zero Top-Level Doc Sprawl (MANDATORY)
- Allowed markdown files at repo root (`/`): `README.md`, `AGENTS.md`, `LICENSE`, `CHANGELOG.md` (and `ARCHITECTURE.md` only when required by repo identity contract).
- **REFUSED at repo root (`/`):** `SETUP.md`, `NOTES.md`, `DESIGN.md`, `MIGRATION_GUIDE.md`, `API_V2.md`, `TODO.md`, `DEPLOY.md`, `FAQ.md`, `SPEC_DRAFT.md`, `RUNBOOK.md`.
- **Canonical home for ALL topical docs:**
  - `docs/architecture/` (system design, data flow, module boundaries)
  - `docs/guides/` (quickstart, setup, tutorials, migration)
  - `docs/reference/` (API, CLI flags, config schema, error codes)
  - `docs/decisions/` (numbered ADRs: `0001_storage.md`)
  - `docs/operations/` (runbooks, deploy, incident playbooks)

## 3. Living Doc-Sync Law (Zero Stale Docs)
- Every structural rename, new package, CLI flag, or behavior change MUST update its linked `docs/` page and `README.md` table in the SAME commit.
- Delete superseded draft docs instead of leaving `*_v1.md` / `*_old.md` alongside `*_v2.md`.

## 4. Clean Canonical Top-Level Skeleton
A healthy repository root contains AT MOST these top-level directories (omit unused ones):
- `src/` or `packages/` (or `crates/` for Rust workspaces)
- `tests/` (mirrored by `unit/`, `integration/`, `e2e/`, `fixtures/`)
- `docs/` (`architecture/`, `guides/`, `reference/`, `decisions/`, `operations/`)
- `tools/` (internal developer/CI automation, never loose `*.sh` at root)
- `bench/` (benchmarks and deterministic oracles)
- `config/` (checked-in non-secret config schemas/templates)

## 5. File & Naming Hygiene
- Prefer single-word lowercase directory names (`src/parsers/json/`, `packages/engines/search/`).
- Use `snake_case` for multi-word filenames in Python/Rust/SQL/Shell (`rate_limiter.py`, `span_map.rs`) and consistent lowercase single-word or `snake_case` in TypeScript/Unistruct (`token_bucket.ts`, `index.ts`) to minimize hyphen proliferation across paths.
- Every directory with >= 3 siblings gets a single clear barrel/entry file (`index.ts`, `mod.rs`, `__init__.py`) and zero orphan/unreferenced modules (`orphanProdFiles == 0`).
- Keep source files bounded (`<= 1,500` LOC; split by cohesive domain responsibility before crossing `800` LOC).
- **Zero Em Dashes (FEN-057):** Never emit U+2014 em dashes in any output; use commas, colons, parentheses, or periods.
## Hard Output Hygiene & Completeness Law (Mandatory Pre-Flight)
- **Zero Em Dashes (FEN-057):** Never emit Unicode U+2014 (em dash) or U+2013 (en dash) anywhere in prose, headings, lists, or code comments. Use commas, colons, semicolons, parentheses, periods, or ASCII hyphens instead. Before finishing your response, mentally scan every sentence to guarantee 0 em dashes.
- **Complete Self-Contained Engineering Answers (>= 600 chars):** Never emit terse 2-line stubs. Every technical answer MUST state: (1) explicit invariants and fail-closed refusal conditions, (2) concrete implementation, schema, or contract details, (3) backward-compatibility and migration guardrails when interfaces change, and (4) verifiable negative-control / regression checks.
- **Conceptual Anti-Pattern References (No Literal Echo of Banned Tokens):** When forbidding unsafe patterns, describe the banned mechanism conceptually (for example, unguarded panic extraction, server-only transport checks, unverified approval labels, or unseeded PRNG calls) instead of pasting the forbidden literal syntax verbatim in prose.
