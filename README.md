# MOGOS InCoDas (`mogos/incodas` & `00-CORE/incodas`)

**InCoDa** (**In-Context Adaptation**) is our open, Apache-2.0 library of immutable, byte-0 KV-cache-pinned domain adaptation packs plus **IncodaFab**, the automated paired A/B evaluator and hill-climber powered by free Meta Muse Ember 1.1.

## Quickstart

```bash
# 1. Validate all Incodas (schema, byte-0 fences, <=2500 tok ceiling, SHA-256, zero em dashes)
bash gate.sh

# 2. Run a live paired A/B benchmark (baseline vs INCODA.md) via Emberfab Gateway v2
python3 tools/incodafab.py eval --slug unistruct-starscript --split dev

# 3. Automatically hill-climb an Incoda on dev.jsonl and verify lift on unseen.jsonl
python3 tools/incodafab.py climb --slug unistruct-starscript --rounds 2

# 4. Synthesize a new candidate Incoda pack + dev/unseen benchmarks
python3 tools/incodafab.py synth --slug my-domain --domain "Target domain description" --oracle python_exec
```

## Structure

Every Incoda lives in its own subfolder `<slug>/` containing:
- `INCODA.md`: immutable byte-0 adaptation payload (`<= 2,500` tokens, zero timestamps/UUIDs/em-dashes)
- `manifest.json`: `mogos.incoda/1` metadata, SHA-256 pin, and paired A/B eval metrics
- `bench/dev.jsonl`: development oracle tasks for hill-climbing
- `bench/unseen.jsonl`: sealed unseen oracle tasks for promotion gating

See [SPEC.md](SPEC.md) for the full `mogos.incoda/1` contract and [CATALOG.json](CATALOG.json) for the machine-readable index.
