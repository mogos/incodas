# SiDoRA Specification (`mogos.sidora/1`)

Canonical convergence of `SiLoRA` and `SiDoRA` into one unified weight-space adaptation format paired 1:1 with `InCoDa` (`mogos.incoda/2.1`) context-space packs.

## 1. Canonical Naming Decision
- **Canonical Name:** **`SiDoRA`** (*Silicon Weight-Decomposed Low-Rank Adaptation*).
- **Legacy Alias:** `SiLoRA` is deprecated as a standalone format name; rank-`r` LoRA without a magnitude vector is simply `mogos.sidora/1` with `"decomposition": "lora"` (`magnitude_vector: null`). Every new adapter defaults to `"decomposition": "dora"` (`W' = m * (W_q + (alpha/r) * B @ A) / ||W_q + (alpha/r) * B @ A||_c`) because DoRA dominates matched-rank LoRA under NVFP4/FP8 `SiQuant` quantization error (`benchmark_20_sidora_vs_silora_supremacy.py`).
- **Duality with `InCoDa`:**
  - `InCoDa` (`mogos.incoda/2.1`) = **Context-Space Adaptation** (byte-0 KV-cached 5-layer CachePack `<= 15K` tok for frontier/API models like Meta Muse Ember 1.1).
  - `SiDoRA` (`mogos.sidora/1`) = **Weight-Space Adaptation** (quantized `SiQuant` frozen base + BF16 directional/magnitude adapter in `.safetensors` for local/edge `StarInfer` models: `ink2mini` and `cpm5-15`).

## 2. Canonical Directory & Artifact Layout
Every InCoDa slug `<slug>` maps 1:1 to its weight-space twin under `sidora/adapters/<slug>/<base_model>/`:

```text
sidora/
  SPEC.md
  build_sft_corpus.py          # Compiles zero-leakage SFT corpus for all 18 InCoDas (dev-only)
  train_and_eval_1v1.py        # Trains SiDoRA on 4090/5090 + runs 1:1 unseen eval vs Ember InCoDa
  adapters/
    <slug>/
      <base_model>/            # ink2mini | cpm5-15
        manifest.json          # mogos.sidora/1 metadata, base hash, rank, quant, leakage sha
        adapter.safetensors    # BF16 lora_A, lora_B, and dora_m tensors
        EVAL-1V1-unseen.json   # Exact 1:1 comparison vs Ember 1.1 + InCoDa on bench/unseen.jsonl
```

## 3. Base Model Matrix (Shared RTX 4090 24 GB / RTX 5090 32 GB)
| Short ID | Model | Params (Active) | Precision / Quant on 4090/5090 | Target Rank | Target Modules |
|---|---|---|---|---|---|
| `ink2mini` | Inkling-2-Mini (dense-only) | ~3-4B | SiQuant NVFP4 E2M1 (`gs=16`) + BF16 SiDoRA | `r=16`, `alpha=32` | `q_proj,k_proj,v_proj,o_proj,gate_proj,up_proj,down_proj` |
| `cpm5-15` | `openbmb/MiniCPM5-15B-A2.5B` | 15B (`2.5B` active MoE) | SiQuant NVFP4 / 4-bit NF4 + BF16 SiDoRA | `r=16`, `alpha=32` | `q_proj,k_proj,v_proj,o_proj` (shared attention + router-safe) |

## 4. Strict 1:1 Evaluation & Anti-Leakage Contract
1. **Training boundary.** Only manifests with `sidora_eligible: true` enter
   training. Preflight checks all messages against all `*/bench/unseen*.jsonl`
   files and optional root `sealed_holdouts_text.jsonl`. An exact normalized
   match or a shared 13-word window stops training. The budget is 1 to 3
   epochs. A minimum step count can never extend that budget.
2. **Paired comparison.** On each of `ink2mini` and `cpm5-15`, run
   `tools/incodafab.py:run_oracle` against the same ordered unseen tasks.
   The three arms are the frozen base, that base plus a fresh SiDoRA adapter,
   and the same adapter plus the hash-checked `INCODA.md` instructions.
   The scoreboard shows existing Ember results separately, with the split
   named. The three-arm receipts bind the plan, pack, train and unseen inputs.
3. **Promotion Bar:** A `SiDoRA` adapter is promoted to `status: verified` ONLY when `pass_rate(base + SiDoRA) > pass_rate(base)` on `bench/unseen.jsonl` with `0` infra errors and `leakage_hits == 0`. It earns **`PARITY_WITH_EMBER_INCODA`** when `pass_rate(base + SiDoRA) >= pass_rate(ember + InCoDa) - 5.0pp` at `< 20%` of the prompt token footprint!
