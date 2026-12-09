# MOGOS InCoDas (`mogos/incodas`)

Canonical open registry of **In-Context Adaptation (InCoDa)** byte-0 CachePacks (`mogos.incoda/2.1`) and **IncodaFab** (`tools/incodafab.py`), mirrored at `00-CORE/incodas/` in the MOGOS universe.

## What Is an InCoDa?

An InCoDa compiles 5 modular layers (`00-persona.md` -> `01-rules.md` -> `02-skills.md` -> `03-tools-scripts.md` -> `04-exemplars.md`) into one continuous, byte-0 immutable `INCODA.md` CachePack. Tier ceilings enforced by `tools/incodafab.py` are `micro` 2500, `standard` 8000, and `full` 15000 estimated tokens, with a global ceiling of 15000. Loading the pack at byte-0 and freezing it across an agent loop keeps the prefix byte-identical for KV-cache reuse, and packs are verified by paired A/B mechanical oracles (`dev` plus sealed `unseen` bench splits).

See [SPEC.md](SPEC.md) for the complete `mogos.incoda/2.1` specification and [docs/audits/carbon-high-audit-v2.md](docs/audits/carbon-high-audit-v2.md) for the independent Carbon High audit.

## Registry Status (verified)

Pack discovery is dynamic: the validator scans top-level directories that contain a `manifest.json` (skipping `tools/`, `docs/`, `_star/`, `sidora/`, `evals/`, dot directories, and other entries in the tool's skip list). Do not hardcode the pack count in tests or docs; the count below is the discovered count at this revision.

`python3 tools/incodafab.py validate` exits 0. At this revision its output is:

```text
VALIDATED 34 Incoda packs cleanly (34 5-layer compiled, 0 errors, all <= 15000 tok)
```

The counts in that line are validator output at this revision, not a hardcoded invariant for tests or docs: derive the live count from `python3 tools/incodafab.py validate` (dynamic discovery of top-level dirs with `manifest.json`) whenever packs change.

- Every pack discovered at this revision carries a `layers/` directory with the 5 required layers (`00-persona.md` through `04-exemplars.md`), a compiled `INCODA.md`, and validates cleanly.
- `sql-clickhouse-telemetry` and `star-unified-design` are now 5-layer compiled packs: each has the full `layers/` directory and a compiled `INCODA.md`, and both are counted in the validator's 5-layer compiled total above. Neither is a legacy monolithic pack anymore.
- The stale **27-pack** status predates dynamic discovery of `incoda-router` (Star Fleet Captain InCoDa Router, tier `standard`, 5-layer). Treat the validator's discovered count as the registry truth, not any fixed number quoted in older docs.
- `CATALOG.json` regeneration is deferred to a single follow-up wave (see "Star Fleet Captain Routing" below): parallel workers must not edit the shared catalog concurrently. When packs or hashes change, one follow-up worker syncs `CATALOG.json` after leaf pack files settle, and `bash gate.sh` (which runs `validate --check-catalog`) verifies the result.

### Upgraded packs

The following packs were upgraded to full 5-layer structure (each has `layers/00-persona.md` through `layers/04-exemplars.md`, a compiled `INCODA.md`, `manifest.json`, and `bench/dev.jsonl` plus `bench/unseen.jsonl`):

- `vc-demo-critic` (fixed so `tools/incodafab.py validate` passes across the full registry)
- `agent-tool-recovery`
- `frontier-audit-mdl`
- `libssloc-telemetry-audit`
- `sql-clickhouse-telemetry`
- `star-unified-design`

## Pack Catalog (discovered dynamically)

Every discovered pack at this revision, with its manifest tier and layer status. Tier `(effective full)` means the manifest omits `tier` and the validator resolves it to `full` for schema `mogos.incoda/2.1` (see `tools/incodafab.py`). Verify the live list at any time with `python3 tools/incodafab.py validate` (discovery output) rather than trusting a hardcoded count here.

| Slug | Title (from `manifest.json`) | Tier | 5-layer `layers/` |
|---|---|---|---|
| `agent-tool-recovery` | Bounded Multi-Step Agentic Tool Recovery (FAIL -> DIAGNOSE -> PATCH -> PASS) | `micro` | yes |
| `architecture-elegance-designer` | Architecture Elegance Designer: Stage 0-2 Scan, Frozen Contracts, Single Invariant Owners & moduleX <-> moduleX-pro Swap Seams | `standard` | yes |
| `audit-to-next-steps-epic` | Frontier Audit, Product/Roadmap Triage & Double-Gated Frontier Epic Planning | `full` | yes |
| `brand-concept-philosophy` | Exploratory Brand Concept, Worldview & Philosophy CachePack | `standard` | yes |
| `c17-freestanding-diet` | Freestanding C17 Binary-Size Diet (<131 KB) & Zero-UB Systems | `full` | yes |
| `deep-ml-rl-rsi-models` | Deep ML, RLVR/GRPO, SiDoRA Post-Training & Anti-Goodhart Model RSI | `full` | yes |
| `deep-vc-tech-diligence` | Deep-Tech VC Analyst, First-Principles Physics Diligence & IC Verdict Engine | `full` | yes |
| `discriminative-grader-forge` | Discriminative Executable Grader and D7 Repair-Arc Forge (5-Layer CachePack) | `full` | yes |
| `documentation-packs-adrs` | Documentation Packs, Diataxis IA & Machine-Parseable ADRs / 4ARs | `full` | yes |
| `elite-swe-systems-architect` | Elite SWE & Systems Architect | `standard` | yes |
| `frontier-audit-mdl` | Frontier Security/Correctness Audit & MDL DORAK v3 Qualification | `micro` | yes |
| `frontier-innovation-magic` | Frontier Innovation, Centroid Demolition, Change-of-Kind Alien Magic & Hostile Cross-Family Kill | `full` | yes |
| `grandos-relos-osmos-specs` | GRANDOS / RELOS / OSMOS Open Spec Conformance (5-Layer CachePack) | `full` | yes |
| `incoda-router` | Star Fleet Captain InCoDa Router | `standard` | yes |
| `interface-ux-delight` | Interface UX, Designess, Elevation & Earned Delight CachePack | `standard` | yes |
| `kernel-unizero-staros-mindos` | Kernel Architecture & Ring-0 Floor (Unizero / StarOS / MindOS) | `full` | yes |
| `libssloc-telemetry-audit` | libssloc Code Census, Complexity & Migration Telemetry | `micro` | yes |
| `minimalist-web-landing-design` | Minimalist Modern Websites & Landing Pages Design CachePack | `standard` | yes |
| `mutation-killer-gauntlet` | Mutation-Testing Killer Suite Engineering (>=90% Kill Floor) | `full` | yes |
| `om-modelling` | OM 0.1 Formal State-Machine Modelling | `full` | yes |
| `polyglot-rosetta-kernels` | Polyglot Cleanroom Rosetta Kernels (Python / TS / .uni.ts) | `full` | yes |
| `property-fuzz-fortress` | Deterministic Property-Based Parser and Codec Robustness Testing (5-Layer CachePack) | `full` | yes |
| `repo-architecture-hygiene` | Repository Architecture, Folder Taxonomy & Living-Doc Hygiene | `full` | yes |
| `rust-compiler-hardening` | Rust 2024 Compiler Hardening & Zero-Panic Discipline | `full` | yes |
| `sql-clickhouse-telemetry` | ClickHouse ReplacingMergeTree Async-Insert Telemetry & Rate Physics | `(effective full)` | yes |
| `star-unified-design` | Mainstar & Star* Unified Design System (star-unified) | `(effective full)` | yes |
| `strategy-pattern-deep-think` | Strategy, 5D Pattern Engine, Adversarial Attack Cards & Deep-Think Single Decisive Move | `full` | yes |
| `unistruct-starscript` | Unistruct & Starscript (.uni / .uni.ts / .ss.ts) | `full` | yes |
| `vc-demo-critic` | Tier-1 VC Partner Live Demo, Telemetry Dashboard & Pitch Critic | `standard` | yes |
| `viral-content-studio` | Viral Content Studio: Multimodal ContentGrader, Wincer 6+3 Critique & Volcanic Graphite / Mineral Daylight Visuals | `standard` | yes |
| `wincer-tester` | Wincer Product, Content, and AX Adversarial Tester | `full` | yes |
| `zero-trust-verifier` | Zero-Trust Verifier: Fresh-Clone Replay, Parent-Swap Falsifier, Scope Gate & Typed Verdicts | `standard` | yes |

### incoda-router: Star Fleet Captain InCoDa Router

`incoda-router` (manifest name: `Star Fleet Captain InCoDa Router`, `incoda-router/manifest.json`, tier `standard`, domain `fleet-captain-incoda-routing-and-disjoint-planning`) is the routing pack that turns a mission goal into parallel worker assignments. Its compiled pack is `incoda-router/INCODA.md`. The routing rules it enforces are summarized in the next section.

## Star Fleet Captain Routing

The **Star Fleet Captain** is the planner role defined by the `incoda-router` pack: it inspects repository truth, the live available-InCoDa catalog, and installed toolchains, then emits one plan assigning each worker a specialist pack, a disjoint set of owned paths, and a verification command. The Captain does not write files itself. Four routing rules are binding:

1. **Catalog-bound slugs only.** Every worker `incoda` value MUST be an exact slug present in the live catalog (the discovered packs above, mirrored by `AVAILABLE INCODAS` at plan time). Never invent, pluralize, or abbreviate a slug. If no specialist fits, the Captain selects the configured fallback (`elite-swe-systems-architect` in the `incoda-router` pack).
2. **Pairwise disjoint `owned_paths`.** No two workers in the same wave may share a file path or a parent/child directory prefix: `src/a.ts` and `src/` collide and are forbidden. Every owned path is a clean relative path inside the workspace root (no leading `/`, no `..`, no `.git`).
3. **Runner truth.** Every `verify_cmd` MUST use only runners proven present (for example `python3 -m unittest` when `pytest` is absent). A verification command must test the worker's actual edits; `true` or `echo ok` are not verification.
4. **KV-cache grouping.** Concurrent workers are grouped onto shared specialist slugs (prefer 2 to 4 distinct packs per large wave, 3 to 6 workers per slug) so byte-0 prefixes hit shared KV cache, targeting at least 85% prefix hit rate. Grouping by slug beats assigning a different pack per worker when tasks cluster.

Two corollaries follow from the same pack and are enforced in every wave:

- **No shared mutable catalog in parallel.** Regenerating `CATALOG.json` (and similar root indexes or lockfiles) is deferred to a single worker in a follow-up wave after leaf files and hashes settle. `CATALOG.json` is therefore synced in a follow-up wave, not by parallel leaf workers.
- **Fix red gates first, split by leaf unit.** Failing checks in the current global verify command get dedicated workers before speculative polish, and each worker receives one module plus its dedicated test file, or one self-contained pack directory.

Domain routing examples from the `incoda-router` pack (checked against the live catalog): Starscript/compiler work to `unistruct-starscript` (or `rust-compiler-hardening`, `c17-freestanding-diet`); formal OM work to `om-modelling`; UI/UX to `interface-ux-delight` or `star-unified-design`, landing pages to `minimalist-web-landing-design`, brand to `brand-concept-philosophy`, viral short-form content packages to `viral-content-studio`, architecture elegance scans and swap-seam design to `architecture-elegance-designer`; property/fuzz tests to `property-fuzz-fortress`, mutation to `mutation-killer-gauntlet`, graders to `discriminative-grader-forge`, zero-trust verification, harvest and land gates, and parent-swap falsifiers to `zero-trust-verifier`; ClickHouse/SQL to `sql-clickhouse-telemetry`, LOC telemetry to `libssloc-telemetry-audit`; repo hygiene to `repo-architecture-hygiene`, architecture docs/ADRs/READMEs to `documentation-packs-adrs`, security/MDL audits to `frontier-audit-mdl`; SiDoRA/ML training to `deep-ml-rl-rsi-models`, tool recovery to `agent-tool-recovery`, kernels to `kernel-unizero-staros-mindos`, VC diligence to `vc-demo-critic` or `deep-vc-tech-diligence`; pure general systems engineering falls back to `elite-swe-systems-architect`. The Captain self-checks before emitting a plan: every slug is in the catalog, all owned-path pairs are disjoint, and every verify command uses a proven runner.

## Star Harness Special InCoDa Mode & Ember Swarm Rule

Production **Ember swarms** (`emberfab`) in the wider MOGOS universe run with matched InCoDas loaded and max KV-cache packing through **Star Harness's special 2-slot InCoDa mode**:

- **Slot 0 (Shared Immutable Base Prefix, byte 0, never compacted):** `_star/STAR-INCODA-PREFIX.md` (reported by `compose-star` as 710 est tokens, byte-identical across all InCoDas).
- **Slot 1 (Pinned Domain InCoDa, immediately after Slot 0, never compacted):** `<slug>/INCODA.md`.

```bash
# Compose Slot 0 + Slot 1 deterministically for Star Harness
python3 tools/incodafab.py compose-star --slug kernel-unizero-staros-mindos --out star-prefixes/star+kernel.md

# Run local Star Harness directly in Special InCoDa Mode
bash _star/star-incoda.sh --incoda kernel-unizero-staros-mindos -- -p "<prompt>"
```

`compose-star` accepts `--slug` (required), `--out`, `--print-bytes`, and `--root`. It prints a JSON receipt on stdout with `slot0_sha256`, `slot1_sha256`, `composed_sha256`, and token estimates.

## Quick Commands

```bash
# Validate all packs: byte-0 prefix rules, layer compile parity, hashes, tier ceilings
python3 tools/incodafab.py validate

# Same, with an explicit root, a minimum pack count, and a CATALOG.json sync check
python3 tools/incodafab.py validate --root . --min-packs 10 --check-catalog

# Full mechanical gate: validate --check-catalog, repo-wide U+2014 em-dash scan, then unittests
bash gate.sh

# Compile a 5-layer pack from <slug>/layers/*.md -> <slug>/INCODA.md
python3 tools/incodafab.py pack --slug <slug>

# Run paired A/B evaluation (baseline vs adapted)
python3 tools/incodafab.py eval --slug <slug> --split dev
python3 tools/incodafab.py eval --slug <slug> --split unseen

# Automated dev-only hill climb (sealed unseen verified only on promotion)
python3 tools/incodafab.py climb --slug <slug> --rounds 2
```

Notes on the gate: `bash gate.sh` runs `python3 tools/incodafab.py validate --root "$ROOT" --min-packs 10 --check-catalog`, then scans the tree for the U+2014 em-dash byte sequence, then runs the unittest discovery below. It prints `INCODAS_GATE_PASS` on success. A plain `validate` without `--check-catalog` does not check `CATALOG.json` sync, so use the gate form for the full check.

## Tests

Python unittest suites live under `tests/` (standard library only, run with `python3 -m unittest discover -s tests -v`):

```bash
# Full suite (discover every tests/test_*.py)
python3 -m unittest discover -s tests -v

# Targeted suites
python3 -m unittest tests.test_emdash_refusal tests.test_leakage_fencing -v
python3 -m unittest tests.test_validate_packs tests.test_evals_determinism -v
```

Coverage by module:

- `tests/test_validate_packs.py`: incodafab validation across all packs (header/footer, tier allowlist, byte-0 SHA-256, bench files, 5-layer rule when `layers/` is present, named upgraded packs, hermetic mirror failures).
- `tests/test_pack_roundtrip.py`: deterministic `pack` round-trip (packing twice is byte-identical; unknown slug fails loudly).
- `tests/test_compose_star.py`: Star Harness Slot 0 + Slot 1 composition.
- `tests/test_leakage_fencing.py`: no leaked local absolute paths in committed artifacts and no raw `unseen` lines verbatim in `INCODA.md`.
- `tests/test_emdash_refusal.py`: U+2014 refusal in pack artifacts, synthetic detector cases, and tool-level rejection.
- `tests/test_evals_determinism.py`: evals determinism.
- `tests/test_bench_schema.py`: `bench/dev.jsonl` and `bench/unseen.jsonl` schema (unique `id`, `prompt`, `oracle_kind`).
- `tests/test_upgraded_packs.py`: the upgraded packs listed above have all 5 layers with matching slug, bench files, and no U+2014.
- `tests/test_zero_trust_verifier_pack.py`: the `zero-trust-verifier` pack has all 5 layers with matching slug, bench oracle specs, router/README wiring, and no U+2014.
- `tests/test_catalog_sync.py`: `CATALOG.json` stays in sync with the discovered packs.
- `tests/test_token_budget.py`: tier token ceilings.
- `tests/test_manifest_schema.py`: manifest schema, allowed values, and required keys across all packs.

## License

Apache-2.0 (`open_cleanroom`).
