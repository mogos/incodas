# How to route a Star Fleet Captain wave

This guide explains how the Star Fleet Captain decomposes one mission goal into
parallel worker assignments. The Captain loads the `incoda-router` pack, inspects
real repository truth, and assigns each worker one specialist pack, one disjoint
set of owned paths, and one mechanical verification command.

## Prerequisites

- The live `AVAILABLE INCODAS` catalog for the current run. This is the only
  allowlist of worker slugs. A slug that is not in that list must not be assigned.
- The live `AVAILABLE RUNNERS` list for the current run. This is the only
  allowlist of commands that may appear in a worker `verify_cmd`.
- The current global verification result (`CURRENT GLOBAL VERIFY`), so failing
  gates are assigned before speculative polish.
- Read access to the real workspace. Inspect target files, tests, and gates
  before routing work that depends on them.

Derive the pack catalog from repository truth instead of hardcoding a count or
a slug list in routing logic:

```bash
python3 tools/incodafab.py validate --root . --min-packs 10 --check-catalog
python3 -c "import json,pathlib; d=json.load(open('CATALOG.json')); print(sorted(p['slug'] for p in d['packs']))"
```

Expected output: the validator exits 0, and the second command prints the
catalog slugs read from `CATALOG.json` at run time. If a slug is absent from
that output, it is absent from the catalog for routing purposes.

## Steps

### Step 1: Inspect repository truth and fix red gates first

Read the files the mission touches, check the current gate state, and list what
is actually broken. Assign dedicated workers to every failing check in
`CURRENT GLOBAL VERIFY` before assigning new-feature or polish work. Do not
route work against files, flags, or commands that inspection shows do not
exist; mark such values `UNKNOWN (verify via <cmd>)` instead of guessing.

### Step 2: Build the slug allowlist from AVAILABLE INCODAS

Every worker `incoda` field must be an exact slug present in `AVAILABLE
INCODAS`. Never invent, pluralize, abbreviate, or recall a slug from memory.
If no specialist slug fits the task, use `elite-swe-systems-architect` only
when that exact slug is present in `AVAILABLE INCODAS`; if the fallback is
also absent, stop and report the missing catalog entry rather than inventing
a replacement.

### Step 3: Partition the wave under pairwise disjointness

Pairwise disjointness is a hard law: for every pair of workers in the same
wave, no path in one worker `owned_paths` may equal a path in another worker
`owned_paths`, and no path may be a directory prefix of a path owned by
another worker. The overlap count across the wave must be zero
(`pairwiseOverlapCount == 0`).

Rejected example: worker A owns `src/` and worker B owns `src/ui/app.tsx`.
The second path sits under the first, so the assignment collides even though
the strings differ.

Accepted shape: worker A owns `src/ui/dashboard.tsx` and worker B owns
`src/core/policy.ts`. No path equals, contains, or is contained by a path in
the other assignment. Each assignment is also a clean relative path inside
the workspace root: no leading `/`, no `..` segment, and no `.git` path.

Split by independent leaf unit: one module plus its dedicated test file, or
one self-contained pack directory, per worker. Defer shared mutable files
such as `CATALOG.json`, root lockfiles, and shared barrel exports to a single
worker or to a later wave, after the leaf files settle. Two workers must
never edit `CATALOG.json` in the same wave.

### Step 4: Assign the sharpest specialist slug per worker

Match each worker `owned_paths` and objective against the catalog, and pick
the narrowest fitting slug. Generic assignments waste both precision and KV
cache density. The matrix below lists only slugs verified present in the
current catalog (`CATALOG.json` and top-level `manifest.json` directories):

| Task domain | Specialist slug |
|---|---|
| Starscript, compiler, parser, IR, codegen | `unistruct-starscript` |
| Rust compiler crates | `rust-compiler-hardening` |
| C17, freestanding, WASM size diet | `c17-freestanding-diet` |
| Formal methods, OCaml, OM modelling | `om-modelling` |
| GRANDOS, RELOS, OSMOS protocol specs | `grandos-relos-osmos-specs` |
| App UI, dashboards, interactive UX | `interface-ux-delight` |
| Minimalist marketing or landing pages | `minimalist-web-landing-design` |
| Visual or brand design systems | `star-unified-design`, `brand-concept-philosophy` |
| Property tests, fuzz harnesses, adversarial inputs | `property-fuzz-fortress` |
| Mutation testing, coverage ratchets | `mutation-killer-gauntlet` |
| Discriminative graders, mechanical oracles | `discriminative-grader-forge` |
| ClickHouse, SQL, ingestion pipelines | `sql-clickhouse-telemetry` |
| LOC census, repo metrics, telemetry audits | `libssloc-telemetry-audit` |
| Folder hygiene, manifest schema, packaging cleanup | `repo-architecture-hygiene` |
| Architecture docs, ADRs, READMEs, runbooks | `documentation-packs-adrs` |
| Security, MDL, leakage audits | `frontier-audit-mdl` |
| ML training, SiDoRA, LoRA/DoRA, eval harnesses | `deep-ml-rl-rsi-models` |
| Tool-use recovery, retry state machines | `agent-tool-recovery` |
| Kernel, OS, microkernel, isolation | `kernel-unizero-staros-mindos` |
| VC decks, demo grading, technical diligence | `vc-demo-critic`, `deep-vc-tech-diligence` |
| Cross-cutting general systems work, fallback only | `elite-swe-systems-architect` |

Before using any row, confirm the slug appears verbatim in the live
`AVAILABLE INCODAS` list. The table is a routing aid, not a license to assign
a slug the current catalog does not contain.

KV-cache batching is a secondary preference: when tasks naturally cluster,
prefer a small number of distinct specialist slugs per wave with several
workers sharing each slug, so the byte-0 prefix is reused. Batching never
overrides pairwise disjointness or specialist precision.

### Step 5: Assign incoda-router to the Captain role, not as a generic worker pack

`incoda-router` is the Star Fleet Captain pack (manifest title: "Star Fleet
Captain InCoDa Router", manifest domain value:
fleet-captain-incoda-routing-and-disjoint-planning).
The Captain loads it to plan the wave. Workers receive specialist packs from
Step 4.

Assign `incoda-router` itself only when the work product is routing: a Captain
planning artifact, a routing decision record, or consumer-facing documentation
of the routing workflow. Even then, confirm the exact slug `incoda-router` is
in `AVAILABLE INCODAS` first.

Do not assign `incoda-router` as a fallback for unrelated engineering work.
Training scripts go to `deep-ml-rl-rsi-models`, property tests go to
`property-fuzz-fortress`, manifest hygiene goes to
`repo-architecture-hygiene`, and documentation goes to
`documentation-packs-adrs`. A worker whose owned paths sit inside the
`incoda-router/` pack directory (its layers, manifest, or bench files) is a
pack-maintenance task: route it to `documentation-packs-adrs` or
`repo-architecture-hygiene` according to whether the edit is prose or schema,
with that single pack directory as its owned path. The Captain role and the
pack-maintenance worker are different assignments and must not share paths.

### Step 6: Give every worker a verify_cmd built from proven runners

Runner truth is a hard law: every `verify_cmd` must use only commands present
in `AVAILABLE RUNNERS`, and it must exercise the worker actual edits. A
command such as `true` or `echo ok` verifies nothing and is rejected. If a
runner is not proven present, do not emit it; either pick a proven runner or
label the value `UNKNOWN (verify via command -v <runner>)`.

Examples from proven runners in this repository:

```bash
python3 -m unittest tests/test_validate_packs.py
python3 tools/incodafab.py validate --root . --min-packs 10 --check-catalog
bash gate.sh
test -s docs/STAR-FLEET-CAPTAIN.md
```

If `pytest` is absent from `AVAILABLE RUNNERS`, never emit
`pytest ...`; use `python3 -m unittest` for Python suites instead, as in the
`tests/` suites in this repository (standard library `unittest` only).

### Step 7: Emit the plan and run the pre-flight self-check

The Captain emits one JSON object with `reasoning`, `goal_achieved`, and
`assignments`. Each assignment carries `id`, `role`, `incoda`, `owned_paths`,
`objective`, and `verify_cmd`. Before emitting, check all of the following:

1. Every `incoda` value appears verbatim in `AVAILABLE INCODAS`.
2. Pairwise disjointness holds for every pair of assignments: no equal paths
   and no parent/child directory prefix collisions.
3. Every path is a clean relative path inside the workspace root.
4. Every `verify_cmd` uses only runners from `AVAILABLE RUNNERS` and tests the
   worker actual edits.
5. No shared catalog or lockfile is owned by two workers in the same wave.
6. The plan contains zero U+2014 em dash characters.

If the global verification already passes and every mission requirement is
satisfied, set `goal_achieved` to `true` and emit an empty `assignments` list
instead of inventing make-work.

## Verification

Run the pack validation and the checks for this document:

```bash
python3 tools/incodafab.py validate --root . --min-packs 10 --check-catalog
python3 -m unittest tests/test_validate_packs.py
test -s docs/STAR-FLEET-CAPTAIN.md && grep -q incoda-router docs/STAR-FLEET-CAPTAIN.md && grep -q "pairwise disjointness" docs/STAR-FLEET-CAPTAIN.md
bash gate.sh
```

Expected output: each command exits 0, and `bash gate.sh` prints
`INCODAS_GATE_PASS`. The gate also enforces the repository-wide zero em dash
rule, so a pass confirms this file contains no U+2014 character.

## Common issues

| Symptom | Cause | Recovery |
|---|---|---|
| Two workers edit the same file or a parent/child path pair | Pairwise disjointness was checked by string equality only | Re-partition so no owned path equals or prefixes another; recheck every pair |
| Worker fails immediately with "unknown slug" | The assigned slug was invented or recalled from memory | Re-derive the allowlist from `AVAILABLE INCODAS`; pick the narrowest listed specialist or the listed fallback |
| `verify_cmd` fails with "command not found" | The command uses a runner absent from `AVAILABLE RUNNERS` | Replace it with a proven runner (for Python suites, `python3 -m unittest`); verify presence with `command -v <runner>` |
| Catalog diff conflicts between workers | Two workers owned `CATALOG.json` in one wave | Defer catalog regeneration to a single worker in a later wave |
| A code worker was assigned `incoda-router` | The router pack was used as a generic fallback | Reassign the narrow specialist for that domain; reserve `incoda-router` for the Captain role and routing artifacts |
| Routing breaks when packs are added or removed | A pack count or slug list was hardcoded | Derive slugs from `AVAILABLE INCODAS`, `CATALOG.json`, or manifest discovery at plan time |
