# Pack Catalog Reference

Scope: every top-level pack directory discovered from `manifest.json` at the repository root. This is a Reference document (lookup only): signatures, tiers, layer presence, and bench files. It is generated from repository truth, not from a hardcoded count in code. The pack count is validator output at this revision derived from manifest discovery (`python3 tools/incodafab.py validate`); derive any count from that discovery at runtime and never treat a snapshot number as an invariant in code, tests, or routing.

## Discovery Rule

| Item | Rule |
|---|---|
| Discovery root | Repository root, top-level directories only |
| Skip set | `.git`, `tools`, `__pycache__`, `.github`, `docs`, `_star`, `sidora`, `evals`, `tests`, and any dot directory |
| Pack marker | `manifest.json` present (the validator in `tools/incodafab.py` also accepts `INCODA.md` as a marker) |
| Sort order | Directory name, ascending |
| Regeneration | Re-derive from `*/manifest.json` plus `layers/` and `bench/` presence; do not edit a count constant to force a match |
| Machine catalog | `CATALOG.json`, checked by `python3 tools/incodafab.py validate --root . --min-packs 10 --check-catalog` |

## Packs

| Slug | Tier (manifest) | Status | Layers present | Bench files | Title |
|---|---|---|---|---|---|
| `agent-tool-recovery` | micro | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Bounded Multi-Step Agentic Tool Recovery (FAIL -> DIAGNOSE -> PATCH -> PASS) |
| `audit-to-next-steps-epic` | full | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Frontier Audit, Product/Roadmap Triage & Double-Gated Frontier Epic Planning |
| `brand-concept-philosophy` | standard | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Exploratory Brand Concept, Worldview & Philosophy CachePack |
| `c17-freestanding-diet` | full | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Freestanding C17 Binary-Size Diet (<131 KB) & Zero-UB Systems |
| `deep-ml-rl-rsi-models` | full | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Deep ML, RLVR/GRPO, SiDoRA Post-Training & Anti-Goodhart Model RSI |
| `deep-vc-tech-diligence` | full | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Deep-Tech VC Analyst, First-Principles Physics Diligence & IC Verdict Engine |
| `discriminative-grader-forge` | full | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Discriminative Executable Grader and D7 Repair-Arc Forge (5-Layer CachePack) |
| `documentation-packs-adrs` | full | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Documentation Packs, Diataxis IA & Machine-Parseable ADRs / 4ARs |
| `elite-swe-systems-architect` | standard | ceiling_needs_harder_bench | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Elite SWE & Systems Architect |
| `frontier-audit-mdl` | micro | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Frontier Security/Correctness Audit & MDL DORAK v3 Qualification |
| `frontier-innovation-magic` | full | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Frontier Innovation, Centroid Demolition, Change-of-Kind Alien Magic & Hostile Cross-Family Kill |
| `grandos-relos-osmos-specs` | full | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | GRANDOS / RELOS / OSMOS Open Spec Conformance (5-Layer CachePack) |
| `incoda-router` | standard | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Star Fleet Captain InCoDa Router |
| `interface-ux-delight` | standard | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Interface UX, Designess, Elevation & Earned Delight CachePack |
| `kernel-unizero-staros-mindos` | full | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Kernel Architecture & Ring-0 Floor (Unizero / StarOS / MindOS) |
| `libssloc-telemetry-audit` | micro | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | libssloc Code Census, Complexity & Migration Telemetry |
| `minimalist-web-landing-design` | standard | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Minimalist Modern Websites & Landing Pages Design CachePack |
| `mutation-killer-gauntlet` | full | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Mutation-Testing Killer Suite Engineering (>=90% Kill Floor) |
| `om-modelling` | full | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | OM 0.1 Formal State-Machine Modelling |
| `polyglot-rosetta-kernels` | full | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Polyglot Cleanroom Rosetta Kernels (Python / TS / .uni.ts) |
| `property-fuzz-fortress` | full | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Deterministic Property-Based Parser and Codec Robustness Testing (5-Layer CachePack) |
| `repo-architecture-hygiene` | full | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Repository Architecture, Folder Taxonomy & Living-Doc Hygiene |
| `rust-compiler-hardening` | full | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Rust 2024 Compiler Hardening & Zero-Panic Discipline |
| `sql-clickhouse-telemetry` | standard | candidate | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | ClickHouse ReplacingMergeTree Async-Insert Telemetry & Rate Physics |
| `star-unified-design` | standard | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Mainstar & Star* Unified Design System (star-unified) |
| `strategy-pattern-deep-think` | full | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Strategy, 5D Pattern Engine, Adversarial Attack Cards & Deep-Think Single Decisive Move |
| `unistruct-starscript` | full | verified | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Unistruct & Starscript (.uni / .uni.ts / .ss.ts) |
| `vc-demo-critic` | standard | live | yes (5-layer) | `bench/dev.jsonl`, `bench/unseen.jsonl` | Tier-1 VC Partner Live Demo, Telemetry Dashboard & Pitch Critic |

Notes on shape:

| Case | Detection | Handling |
|---|---|---|
| 5-layer compiled pack (every discovered pack at this revision, including `sql-clickhouse-telemetry` and `star-unified-design`) | `layers/` directory present with `00-persona.md`, `01-rules.md`, `02-skills.md`, `03-tools-scripts.md`, `04-exemplars.md`, compiled to `INCODA.md` | Layer compile parity is checked by the validator; `python3 tools/incodafab.py validate` reports every discovered pack as 5-layer compiled at this revision |
| Legacy monolithic pack | No `layers/` directory; content lives in `INCODA.md` only | No discovered pack matches this case at this revision; if one appears, list it from discovery with `no (legacy monolithic)` rather than forcing a match |
| Absent tier | `tier` key missing in `manifest.json` | Validator applies its default tier (`micro` for schema `mogos.incoda/1`, otherwise `full`); no discovered pack at this revision needs the fallback (`sql-clickhouse-telemetry` and `star-unified-design` both declare tier `standard` in their manifests) |
| Bench files | Files under `<pack>/bench/` | `dev.jsonl` and `unseen.jsonl` expected by `tests/test_validate_packs.py` |

## Star Fleet Captain Routing (`incoda-router`)

Pack: `incoda-router` (tier `standard`, status `candidate`, 5-layer, bench `dev.jsonl` and `unseen.jsonl`). Title in manifest: Star Fleet Captain InCoDa Router. Domain: `fleet-captain-incoda-routing-and-disjoint-planning`. Oracle: `python_exec`.

| Routing rule | Detail |
|---|---|
| Slug source | Every assigned `incoda` slug MUST exist in the discovered catalog above; never invent, pluralize, or abbreviate a slug |
| Fallback slug | `elite-swe-systems-architect` when no specialist fits (or the explicitly configured fallback) |
| Owned paths | Strictly pairwise-disjoint per wave: no shared file path and no parent/child directory collision between workers |
| Path fence | Clean relative paths inside the workspace root only; no leading slash, no `..`, no `.git` |
| KV-cache batching | Prefer grouping concurrent workers onto few specialist slugs (2 to 4 distinct InCoDas per wave where tasks naturally cluster) so byte-0 prefixes share KV cache |
| Captain self-check | Before emitting a plan: every slug is in the catalog, all `owned_paths` pairs are disjoint, and every verify command uses a proven runner |
| Output shape | One JSON plan object matching the Captain plan schema (see `incoda-router/layers/01-rules.md`) |

## Verification

| Command | Expected result |
|---|---|
| `python3 tools/incodafab.py validate --root . --min-packs 10 --check-catalog` | Exit `0`; output contains `VALIDATED`; the reported count is validator output at this revision derived from manifest discovery, not a hardcoded invariant |
| `python3 -m unittest tests/test_validate_packs.py` | Exit `0` (unittest OK) |
| `python3 -m unittest discover -s tests` | Exit `0` (unittest OK), as run by `bash gate.sh` |
| `bash gate.sh` | Exit `0`; final line `INCODAS_GATE_PASS` |
| `test -s docs/28-PACK-CATALOG.md && grep -q incoda-router docs/28-PACK-CATALOG.md` | Exit `0` |

## Regeneration (no hardcoded counts in code)

Discovery snippet (stdlib only, mirrors `discover_packs` in `tools/incodafab.py` minus the `INCODA.md`-only branch):

```bash
python3 -c "
import pathlib, json
skip = {'.git', 'tools', '__pycache__', '.github', 'docs', '_star', 'sidora', 'evals', 'tests'}
for p in sorted(pathlib.Path('.').iterdir()):
    if p.is_dir() and p.name not in skip and not p.name.startswith('.') and (p / 'manifest.json').exists():
        d = json.loads((p / 'manifest.json').read_text())
        print(d.get('slug') or p.name, d.get('tier') or 'unknown', 'layers' if (p / 'layers').is_dir() else 'legacy-monolithic')
"
```

Expected output: one line per discovered pack, in directory order, including `incoda-router standard layers`, `sql-clickhouse-telemetry standard layers`, and `star-unified-design standard layers`. The pack count is validator output at this revision derived from manifest discovery; derive any count from `len(rows)` at runtime and never hardcode an exact pack count in tests, tooling, or routing.
