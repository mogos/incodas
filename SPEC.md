# MOGOS InCoDa Specification (`mogos.incoda/2.1`)

**InCoDa** = **In-Context Adaptation** (singular: *an InCoDa*, plural: *InCoDas*).

An **InCoDa** is a single, compiled, byte-0 immutable **CachePack** (`<= 15,000` tokens) loaded at the top of an agent's context window and held **frozen** across the entire loop so prompt KV-cache hit stays `>= 98%` while adapting any model to a specific domain without fine-tuning weights.

## 1. Scientific Grounding (ICL Literature)

1. **Many-Shot Contrastive ICL:** Dense verified positive AND negative (`WRONG -> RIGHT`) pairs outperform long abstract prose instructions.
2. **Primacy + Recency ("Lost in the Middle"):** Highest-leverage rules sit at byte-0 (Layer 0 Persona + Layer 1 Hard Laws) and immediately before `[INCODA-END]` (Pre-Flight Anchor).
3. **Structured Persona Induction:** Opening with a sharp role identity, refusal stance, and mechanical verification ethic reduces hedging and lazy stubs.
4. **KV-Cache Prefix Immortality:** Byte-0 stability (`0` dynamic tokens, LF-only, no BOM, NFC) guarantees `98%-99%` cached prompt reads across 50-200 turn loops.
5. **GEPA / Prompt-Evolution Discipline:** Mutate on `dev` only; touch sealed `unseen` only for promotion; never promote on ceiling tasks (`baseline == 100%`).

## 2. Canonical Directory Layout (`mogos/incodas` == `00-CORE/incodas`)

Each InCoDa lives in its own clean subfolder `<slug>/`:

```text
<slug>/
  INCODA.md                  # Compiled single-file byte-0 CachePack (IMMUTABLE during loop)
  manifest.json              # Schema mogos.incoda/2, hashes, tier, metrics, status
  layers/                    # Canonical 5-layer modular sources compiled by `incodafab.py pack`
    00-persona.md            # Layer 0: Persona Induction & Operating Stance
    01-rules.md              # Layer 1: Hard Laws, Refusals & Ban Lists
    02-skills.md             # Layer 2: Ultra-Compressed Domain Skills & Decision Trees
    03-tools-scripts.md      # Layer 3: Exact CLI Commands, Oracle Gates & Templates
    04-exemplars.md          # Layer 4: Many-Shot Contrastive Exemplars + Pre-Flight Anchor
  bench/
    dev.jsonl                # >=2 development benchmark tasks (used for climb)
    unseen.jsonl             # >=2 sealed holdout tasks (NEVER leaked into INCODA.md)
  EVAL-RECEIPT-dev.json      # Mechanical paired A/B receipt for dev split
  EVAL-RECEIPT-unseen.json   # Mechanical paired A/B receipt for unseen split
```

## 3. Byte-Level Prefix Determinism Laws

Every compiled `INCODA.md` MUST obey ALL six byte-level invariants:
1. **UTF-8, no BOM, NFC normalized.**
2. **LF (`\n`) line endings only** (zero `\r\n`), ending with exactly one trailing `\n`.
3. **Byte-0 header:** Line 1 starts with `[INCODA-PREFIX: <slug> | v<ver> | ... | IMMUTABLE | PINNED_BYTE_0]`.
4. **Footer:** Final non-empty line is `[INCODA-END]`.
5. **Zero dynamic cache-busters:** No ISO timestamps/dates, no UUIDs, no local worktree absolute paths, no local scratch absolute paths, no home-directory absolute paths, or hostnames (`omo-nl-*`).
6. **Zero U+2014 em dashes** across `INCODA.md`, `layers/*.md`, `manifest.json`, and `bench/*.jsonl`.
7. **Deterministic Hashes:** `manifest.json` pins `byte0_sha256` (`SHA-256` of `INCODA.md` bytes) and, when `layers/` is present, `layers_sha256` (`SHA-256` of canonical recompile). `validate` refuses any drift between `layers/` and `INCODA.md`.

## 4. Token Budget Tiers

| Tier | Max Est. Tokens | Typical Use |
|---|---:|---|
| `micro` | `<= 2,500` | Ultra-tight single-call ballast & narrow syntax packs |
| `standard` | `<= 8,000` | Focused engineering, spec, or oracle packs |
| `full` | `<= 15,000` | Complete multi-layer agent CachePacks (Persona + Rules + Skills + Tools + Exemplars) |

## 5. Paired A/B Evaluation, Reasoning Floor & Anti-Goodhart Laws

1. **Reasoning Floor (`R-06`):** Every eval MUST use `reasoning_effort` in `{"high", "xhigh", "max"}` (default `"max"` on all codewriting/engineering packs). Lower efforts (`low`, `medium`, `minimal`) are REFUSED.
2. **Zero Artificial Hard Caps (`R-07`):** Streaming enabled (`stream: true`), `max_tokens: null`, HTTP wall-clock `timeout_s: null`.
3. **Infrastructure Error Separation:** Gateway/network/HTTP failures mark `infra_error: true` and abort scoring (`exit 3`); they NEVER count as `0%` model failures.
4. **Ceiling-Task Detection:** If `baseline_pass_rate >= 100.0%`, the split is flagged `ceiling_non_discriminating: true`. A ceiling split CANNOT promote a pack to `verified`.
5. **Dual-Split Promotion Bar (Law 7):** A pack reaches `status: "verified"` ONLY when BOTH `dev` AND `unseen` receipts exist at the current `byte0_sha256`, `unseen` is NOT ceiling-saturated (`baseline_unseen < 100%`), AND (`adapted_unseen >= 93.0%` OR `unseen_lift_pp >= +5.0`).
6. **Holdout Sealing:** `validate` scans `INCODA.md` against `bench/unseen.jsonl` task IDs and distinctive prompt fingerprints to block holdout leakage.
7. **Receipt Schema (`mogos.incoda-eval/2`):** Records `ts`, `slug`, `split`, `model`, `reasoning_effort`, `max_tokens`, `timeout_s`, `k`, `byte0_sha256`, `ceiling_non_discriminating`, `infra_errors`, `baseline` (with Wilson 95% CI), `adapted` (with Wilson 95% CI), and `lift_pp`.
