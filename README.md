# MOGOS InCoDas (`mogos/incodas`)

Canonical open registry of **In-Context Adaptation (InCoDa)** byte-0 CachePacks (`mogos.incoda/2.1`) and **IncodaFab** (`tools/incodafab.py`), mirrored at `00-CORE/incodas/` in the MOGOS universe.

## What Is an InCoDa?

An InCoDa compiles 5 modular layers (`00-persona.md` -> `01-rules.md` -> `02-skills.md` -> `03-tools-scripts.md` -> `04-exemplars.md`) into one continuous, byte-0 immutable `INCODA.md` CachePack (`<= 15,000` tokens across `micro` / `standard` / `full` tiers). Loading it at byte-0 and freezing it across an agent's loop preserves `98%-99%` KV-cache hit while turning general models into domain specialists verified by paired A/B mechanical oracles (`dev` + sealed `unseen`).

See [SPEC.md](SPEC.md) for the complete `mogos.incoda/2.1` specification and [docs/audits/carbon-high-audit-v2.md](docs/audits/carbon-high-audit-v2.md) for the independent Carbon High audit.

## Star Harness Special InCoDa Mode & Ember Swarm Rule

All production **Ember swarms** (`emberfab`) MUST run with matched InCoDas loaded and **max KV-cache packing** through **Star Harness's special 2-slot InCoDa mode**:
- **Slot 0 (Shared Immutable Base Prefix, byte 0, never compacted):** `_star/STAR-INCODA-PREFIX.md` (`710` est tokens, byte-identical across all InCoDas).
- **Slot 1 (Pinned Domain InCoDa, immediately after Slot 0, never compacted):** `<slug>/INCODA.md`.

```bash
# Compose Slot 0 + Slot 1 deterministically for Star Harness
python3 tools/incodafab.py compose-star --slug kernel-unizero-staros-mindos --out /data/tmp/emberfab/star-prefixes/star+kernel.md

# Run local Star Harness directly in Special InCoDa Mode
bash _star/star-incoda.sh --incoda kernel-unizero-staros-mindos -- -p "<prompt>"

# Run a bwrap-jailed Emberfab swarm lane in Special InCoDa Mode (max cache packing)
bash 11-COLLECTIVE/collective-autonomy/emberfab/emberfab_launch.sh \
  --campaign <c> --lane <id> --wt <open-wt> --brief <brief.md> --incoda <slug> --thinking max
```

## Quick Commands

```bash
# Validate all packs, byte-level prefix rules, layer compile parity, hashes & em-dash guard
bash gate.sh

# Compile a 5-layer pack from <slug>/layers/*.md -> <slug>/INCODA.md
python3 tools/incodafab.py pack --slug <slug>

# Run paired A/B evaluation (baseline vs adapted, reasoning_effort=max, uncapped streaming)
python3 tools/incodafab.py eval --slug <slug> --split dev
python3 tools/incodafab.py eval --slug <slug> --split unseen

# Automated dev-only hill climb (sealed unseen verified only on promotion)
python3 tools/incodafab.py climb --slug <slug> --rounds 2
```

## License

Apache-2.0 (`open_cleanroom`).
