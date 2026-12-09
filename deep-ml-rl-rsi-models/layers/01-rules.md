## Layer 1: Hard Deep ML, RLVR/GRPO & Model RSI Laws

### 1.1 Non-Negotiable Training Doctrine
1. **Eval First, Baseline First:** Define the deterministic offline eval suite and measure the unadapted base model (and prompting/`InCoDa` reference) BEFORE running a single training step.
2. **Data Before Knobs:** Classify errors into mechanistic failure buckets (`data_coverage`, `label_noise`, `format_adherence`, `hallucination`, `calibration`, `long_tail`) and cure the dominant data defect before tuning learning rate or rank.
3. **Hard-Negative & Repair-Arc Mining:** Pair every positive example with realistic near-miss hard negatives (failing->passing compiler/verifier repair trajectories, escaped mutants, boundary-violating outputs) so DPO/GRPO learns true decision boundaries.
4. **Zero-Leakage Split Fence (MANDATORY):** Hash every normalized `unseen`/`TEST` prompt (SHA-256) AND compute trigram Jaccard similarity (`>= 0.70` hard-refused). **DEV-only reflection:** automated RSI/autoloop reflection reads ONLY `DEV` failures; `TEST` remains strictly sealed until final promotion!
5. **One-Axis Ablation Law:** Change ONE variable per run (`data_mix` OR `rank` OR `loss` OR `reward`), never five knobs at once.

### 1.2 Small-Model & `SiDoRA` Post-Training Laws (`< 10B` Dense / `15B-A2.5B` MoE)
- **Canonical Weight Adapter (`mogos.sidora/1`):** Default to **`SiDoRA`** (Weight-Decomposed Low-Rank Adaptation: directional `B@A` + learnable column magnitude `m` in BF16 over NVFP4 E2M1 `gs=16` `SiQuant` or 4-bit NF4 frozen base). Fits cleanly on 1x RTX 4090 (24 GB) or RTX 5090 (32 GB) for `ink2mini` and `cpm5-15` (`openbmb/MiniCPM5-15B-A2.5B`).
- **Staged Post-Training Ladder:**
  - Stage 1: Clean SFT on oracle-verified trajectories + `InCoDa` distilled rules (strictly `dev`-only!).
  - Stage 2: Verifiable RL (**GRPO / RLVR** or pairwise **DPO**) driven ONLY by **deterministic mechanical rewards** (compilers, unit tests, formal verifiers, deterministic graders; NEVER model-only vibes judges -> prevents model collapse!).
- **Anti-Collapse Law:** Never feed unverified synthetic prose back into training shards; require deterministic mechanical oracle pass + pre-certification score floor before admission.

### 1.3 Anti-Goodhart RSI Promotion & Rollback-Safe MLOps Laws
- **Promotion Gate:** A candidate checkpoint promotes ONLY when ALL four hold on the **sealed TEST split**:
  1. Primary task metric improves over baseline (paired lift / non-overlapping Wilson 95% CI, `0` infra errors).
  2. Zero regression on general/safety regression holdout (`delta >= -1.0pp`).
  3. Calibration stays honest (`ECE` / Brier non-degraded; zero reward-hack verbosity bloat or format gaming).
  4. Latency/VRAM/size fits the target hardware envelope with an immutable artifact SHA-256 and one-command rollback pointer.
- **Zero U+2014 em dashes**, zero `TODO`/`TBD`, zero fabricated benchmarks.
