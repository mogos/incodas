# Routing Matrix Reference

Scope: operational reference for the Star Fleet Captain `incoda-router` pack in this repository. Use this table to route a worker by file domain to one exact specialist slug, one set of disjoint owned paths, and one runner-backed verification command.

## Binding Rules

| Rule | Requirement |
|---|---|
| Catalog-bound slugs only | Every assigned worker slug MUST appear verbatim in the live `AVAILABLE INCODAS` list for the current run. Never invent, pluralize, abbreviate, or recall a slug from memory. If a slug named in this document is absent from the live list, do not assign it. |
| Fallback | If no specialist slug fits and the fallback slug is present in the live catalog, assign `elite-swe-systems-architect`. If that slug is also absent, stop and report the missing catalog entry instead of inventing a replacement. |
| Pairwise disjoint owned paths | Owned paths are strictly pairwise disjoint across all workers in one wave: no shared file path, and no parent/child directory prefix between any two workers. The wave overlap count must be zero. Segment-wise comparison applies, so sibling names with a common string prefix are not a collision, while a directory owned by one worker and a file beneath that directory owned by another worker always collide. |
| Clean relative paths only | Every owned path must be a clean relative path inside the workspace root: no leading slash, no parent traversal segment, no current-directory segment, no empty segment, and never a path inside `.git`. |
| Runner truth | Every `verify_cmd` must use only runners proven present in `AVAILABLE RUNNERS` for the current run, and must exercise the worker actual edits. For Python suites in this repository use `python3 -m unittest`; never emit a runner that the live list does not prove present. |
| Shared catalog deferral | Defer shared `CATALOG.json` regeneration to a single later worker in a follow-up wave, after leaf pack files settle. Never assign `CATALOG.json`, root lockfiles, or shared barrel exports to two workers in the same wave. |
| Router slug restriction | Do not assign `incoda-router` itself as a worker slug unless the available catalog lists it verbatim, and then only for routing artifacts such as a Captain plan or routing documentation. It is never the fallback for unrelated engineering work. |

## Dynamic Discovery

Pack discovery is dynamic via top-level `manifest.json` directories: a top-level directory containing a `manifest.json` file is a discovered pack, subject to the validator skip list in `tools/incodafab.py`. Derive the live slug allowlist from `AVAILABLE INCODAS`, `CATALOG.json`, or manifest discovery at plan time.

Any pack count stated in this document or in sibling documents is a dated snapshot of the repository at writing time, not a test invariant. Never hardcode an exact pack count in routing logic, tests, or verification commands; derive any count from the discovered set at runtime. For the snapshot table of discovered packs, see `docs/28-PACK-CATALOG.md`; for the Captain workflow narrative, see `docs/STAR-FLEET-CAPTAIN.md`.

## Routing Matrix

Each row gives one domain, its path patterns, the exact specialist slug, an example assignment, and a runner-backed `verify_cmd` for that example. Example owned paths across rows are mutually disjoint files: no example path equals another, and none is a directory prefix of another.

| Domain | Path patterns | Specialist slug | Example disjoint owned_paths | verify_cmd |
|---|---|---|---|---|
| Starscript / compiler / language | `*.ss.ts`, `*.uni.ts`, `unic`, `starc`, parser, IR, codegen | `unistruct-starscript` | `src/core/policy.ss.ts` | `test -s src/core/policy.ss.ts && python3 tools/incodafab.py validate --root . --min-packs 10` |
| Rust compiler crates | Rust compiler crates, compiler hardening, zero-panic code | `rust-compiler-hardening` | `crates/compiler/src/lib.rs` | `test -s crates/compiler/src/lib.rs` |
| C17 / freestanding / WASM size diet | C17 runtime code, freestanding targets, binary size work | `c17-freestanding-diet` | `runtime/freestanding/main.c` | `test -s runtime/freestanding/main.c` |
| OCaml / formal specs / OM modelling | `*.ml`, `*.mli`, `dune`, formal specs, state machines | `om-modelling` | `specs/om/state_machine.ml` | `test -s specs/om/state_machine.ml && python3 tools/incodafab.py validate --root . --min-packs 10` |
| GRANDOS / RELOS / OSMOS protocol specs | OS protocol specifications, conformance specs | `grandos-relos-osmos-specs` | `specs/grandos/protocol.md` | `test -s specs/grandos/protocol.md` |
| UI / design / interactive app interfaces | Dashboards, app UI, interactive UX, accessibility, motion | `interface-ux-delight` | `src/ui/dashboard.tsx` | `test -s src/ui/dashboard.tsx` |
| Unified visual design systems | Design systems, visual language, shared UI tokens | `star-unified-design` | `design/star/tokens.css` | `test -s design/star/tokens.css` |
| Minimalist landing pages | Marketing pages, minimalist websites, landing pages | `minimalist-web-landing-design` | `site/landing/index.html` | `test -s site/landing/index.html` |
| Brand concept and philosophy | Brand systems, visual philosophy, identity concepts | `brand-concept-philosophy` | `brand/concept.md` | `test -s brand/concept.md` |
| Testing / fuzzing / property tests | Property tests, fuzz harnesses, adversarial inputs, `tests/` suites | `property-fuzz-fortress` | `tests/test_policy_fuzz.py` | `python3 -m unittest tests/test_policy_fuzz.py` |
| Mutation testing | Mutation killing, coverage ratchets, surviving mutants | `mutation-killer-gauntlet` | `tests/test_mutation_ratchet.py` | `python3 -m unittest tests/test_mutation_ratchet.py` |
| Discriminative graders and oracles | Executable graders, 3-way discriminative oracles, repair arcs | `discriminative-grader-forge` | `evals/graders/discriminative.py` | `python3 -m py_compile evals/graders/discriminative.py` |
| SQL / telemetry (ClickHouse) | ClickHouse schemas, SQL analytics, ingestion pipelines | `sql-clickhouse-telemetry` | `telemetry/clickhouse/schema.sql` | `test -s telemetry/clickhouse/schema.sql` |
| LOC census and telemetry audit | Repo metrics, LOC census, complexity telemetry, migration audits | `libssloc-telemetry-audit` | `telemetry/loc/census.py` | `python3 -m py_compile telemetry/loc/census.py` |
| Docs / ADRs / READMEs (documentation hygiene) | `docs/`, `README.md`, `ARCHITECTURE.md`, ADRs, runbooks | `documentation-packs-adrs` | `docs/ROUTING-MATRIX.md` | `python3 -c "import pathlib; p=pathlib.Path('docs/ROUTING-MATRIX.md'); t=p.read_text(); assert p.stat().st_size>1500 and 'incoda-router' in t and 'elite-swe-systems-architect' in t and 'disjoint' in t.lower()"` |
| Manifest hygiene / repo structure | `manifest.json`, folder taxonomy, packaging, pack schema repair | `repo-architecture-hygiene` | `repo-hygiene/check_manifests.py` | `python3 tools/incodafab.py validate --root . --min-packs 10` |
| Security / MDL / leakage audit | Security audits, MDL qualification, leakage fencing | `frontier-audit-mdl` | `audits/frontier/leakage_notes.md` | `test -s audits/frontier/leakage_notes.md` |
| ML/RL SiDoRA training (sidora) | Training scripts, LoRA/DoRA, corpus determinism, in `sidora/` | `deep-ml-rl-rsi-models` | `sidora/train_and_eval_1v1.py` | `python3 -m py_compile sidora/train_and_eval_1v1.py sidora/build_sft_corpus.py` |
| ML/RL evaluation harnesses (evals) | Eval harnesses, RSI evals, scoring runners, in `evals/` | `deep-ml-rl-rsi-models` | `evals/design_and_rsi_evals.py` | `python3 -m py_compile evals/design_and_rsi_evals.py` |
| Agent tool recovery | Tool-use recovery, retry and state-machine resilience | `agent-tool-recovery` | `recovery/tool_retry.py` | `python3 -m py_compile recovery/tool_retry.py` |
| Kernel / OS / microkernel | Kernel architecture, isolation, ring-0 floors | `kernel-unizero-staros-mindos` | `kernel/isolation/notes.md` | `test -s kernel/isolation/notes.md` |
| VC diligence and demo criticism | VC decks, demo grading, technical diligence verdicts | `deep-vc-tech-diligence` | `diligence/verdict.md` | `test -s diligence/verdict.md` |
| VC demo critic (live demo grading) | Pitch demo critique, live demo telemetry review | `vc-demo-critic` | `diligence/demo_critique.md` | `test -s diligence/demo_critique.md` |
| Generalist fallback | General Python/TS/Go/Rust systems work with no narrower specialist | `elite-swe-systems-architect` | `src/general/engine.py` | `python3 -m py_compile src/general/engine.py` |

## Wave Assembly Notes

- Fix red gates first: assign dedicated workers to failing checks before speculative polish.
- Split by independent leaf unit: one module plus its dedicated test file, or one self-contained pack directory, per worker.
- Grouping workers onto a small set of specialist slugs in one wave preserves byte-0 prefix reuse; grouping never overrides disjointness or specialist precision.
- The Captain self-check before emitting a plan: every slug is in the live catalog, every owned-path pair is disjoint, every path is a clean relative path, and every `verify_cmd` uses a proven runner against the worker actual edits.

## Verification

| Command | Expected result |
|---|---|
| `python3 -c "import pathlib; p=pathlib.Path('docs/ROUTING-MATRIX.md'); t=p.read_text(); assert p.stat().st_size>1500 and 'incoda-router' in t and 'elite-swe-systems-architect' in t and 'disjoint' in t.lower()"` | Exit `0` |
| `python3 tools/incodafab.py validate --root . --min-packs 10 --check-catalog` | Exit `0`; output contains `VALIDATED` |
| `python3 -m unittest tests/test_validate_packs.py` | Exit `0` (unittest OK) |
| `bash gate.sh` | Exit `0`; final line `INCODAS_GATE_PASS` |

Recovery: if a row slug is absent from the live catalog, drop that row and re-derive the allowlist from `AVAILABLE INCODAS` or manifest discovery; if an example path collides with another assignment, re-partition to leaf files with no parent/child prefix relation; if a `verify_cmd` runner is not proven present, replace it with a proven runner such as `python3 -m unittest` or `python3 -m py_compile` against the actual edited files.
