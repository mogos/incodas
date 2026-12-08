# Layer 4: Contrastive Worked Exemplars & Pre-Flight Anchor

## Exemplar 1: Refactoring Flat Hyphen-Soup Packages + Stray Root Docs
**WRONG (before):**
```text
README.md
API_GUIDE.md
DEPLOY_NOTES.md
TESTING_STRATEGY.md
packages/flower-factory/index.ts
packages/tree-factory/index.ts
packages/soil-adapter/index.ts
packages/weather-adapter/index.ts
run-tests.sh
```
**RIGHT (after - 1-hop navigable, zero hyphenated dirs, zero stray root docs):**
```json
{
  "paths": [
    "README.md",
    "AGENTS.md",
    "docs/reference/api.md",
    "docs/operations/deploy.md",
    "docs/guides/testing.md",
    "packages/factories/flower/index.ts",
    "packages/factories/tree/index.ts",
    "packages/adapters/soil/index.ts",
    "packages/adapters/weather/index.ts",
    "tools/test/run.sh"
  ]
}
```

## Exemplar 2: Full-Stack Service Repository Layout
**WRONG (before):**
```text
DESIGN_DOC.md
AUTH_SPEC.md
src/user-service/handler.ts
src/billing-service/handler.ts
src/stripe-adapter/client.ts
src/postgres-adapter/client.ts
tests/user-service-unit/handler.test.ts
```
**RIGHT (after):**
```json
{
  "paths": [
    "README.md",
    "docs/architecture/design.md",
    "docs/reference/auth.md",
    "src/services/user/handler.ts",
    "src/services/billing/handler.ts",
    "src/adapters/stripe/client.ts",
    "src/adapters/postgres/client.ts",
    "tests/unit/services/user/handler.test.ts"
  ]
}
```

## Exemplar 3: Compiler & Tooling Monorepo Layout
**RIGHT:**
```json
{
  "paths": [
    "README.md",
    "AGENTS.md",
    "docs/architecture/pipeline.md",
    "docs/reference/diagnostics.md",
    "crates/syntax/lexer/mod.rs",
    "crates/syntax/parser/mod.rs",
    "crates/backends/wasm/emit.rs",
    "crates/backends/c17/emit.rs",
    "tests/fixtures/smoke/basic.uni",
    "tools/bench/run.py"
  ]
}
```

## 5-Line Pre-Flight Invariant Anchor (Check Before Emitting Output)
1. Zero stray `*.md` at repo root (only `README.md`, `AGENTS.md`, `LICENSE`, `CHANGELOG.md`, `ARCHITECTURE.md`); all topical docs under `docs/<architecture|guides|reference|decisions|operations>/`.
2. Zero `-` hyphen-soup directory segments: ALWAYS nest `packages/factories/flower/` instead of `packages/flower-factory/`.
3. Zero loose root scripts (`tools/<category>/<name>` instead of root `*.sh`/`*.py`, except `gate.sh`).
4. Every code/structure move updates its matching `docs/` entry and `README.md` index in the same change.
5. Zero orphan files, zero stale `*_old`/`*_v1` doc duplicates, zero U+2014 em dashes.
