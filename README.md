# MOGOS InCoDas (`mogos/incodas`)

Canonical open registry of **In-Context Adaptation (InCoDa)** byte-0 CachePacks (`mogos.incoda/2.1`) and **IncodaFab** (`tools/incodafab.py`), mirrored at `00-CORE/incodas/` in the MOGOS universe.

## What Is an InCoDa?

An InCoDa compiles 5 modular layers (`00-persona.md` -> `01-rules.md` -> `02-skills.md` -> `03-tools-scripts.md` -> `04-exemplars.md`) into one continuous, byte-0 immutable `INCODA.md` CachePack. Tier ceilings enforced by `tools/incodafab.py` are `micro` 2500, `standard` 8000, and `full` 15000 estimated tokens, with a global ceiling of 15000. Loading the pack at byte-0 and freezing it across an agent loop keeps the prefix byte-identical for KV-cache reuse, and packs are verified by paired A/B mechanical oracles (`dev` plus sealed `unseen` bench splits).

See [SPEC.md](SPEC.md) for the complete `mogos.incoda/2.1` specification and [docs/audits/carbon-high-audit-v2.md](docs/audits/carbon-high-audit-v2.md) for the independent Carbon High audit.

## Registry Status (verified)

`python3 tools/incodafab.py validate` exits 0 and prints:

```text
VALIDATED 27 Incoda packs cleanly (25 5-layer compiled, 0 errors, all <= 15000 tok)
```

- Total packs discovered (top-level dirs with `manifest.json`): **27**.
- Of those, **25** carry a `layers/` directory with the 5 required layers and a compiled `INCODA.md`.
- The remaining **2** are legacy monolithic packs with no `layers/` directory (`sql-clickhouse-telemetry`, `star-unified-design`). The validator enforces the 5-layer rule only when `layers/` is present, so these 2 still validate.
- `CATALOG.json` is checked against the discovered packs by the gate (see below); keep it in sync when packs or hashes change.

### Upgraded packs

The following 4 packs were upgraded to full 5-layer structure (each has `layers/00-persona.md` through `layers/04-exemplars.md`, a compiled `INCODA.md`, `manifest.json`, and `bench/dev.jsonl` plus `bench/unseen.jsonl`):

- `vc-demo-critic` (fixed so `tools/incodafab.py validate` passes across the full registry)
- `agent-tool-recovery`
- `frontier-audit-mdl`
- `libssloc-telemetry-audit`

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
- `tests/test_upgraded_packs.py`: the 4 upgraded packs listed above have all 5 layers with matching slug, bench files, and no U+2014.
- `tests/test_catalog_sync.py`: `CATALOG.json` stays in sync with the discovered packs.
- `tests/test_token_budget.py`: tier token ceilings.
- `tests/test_manifest_schema.py`: manifest schema, allowed values, and required keys across all packs.

## License

Apache-2.0 (`open_cleanroom`).
