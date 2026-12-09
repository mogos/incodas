## Layer 4: Contrastive Deep ML / RL / RSI Exemplar (WRONG vs RIGHT)

**WRONG (RL before baseline, LLM-vibes reward, test leakage, no rollback):**
```json
{
  "plan": "Run PPO on GPT-4 synthetic text with an LLM judge until test accuracy hits 99%."
}
```
*(Fails 6 laws: no baseline, LLM-judge Goodhart collapse, optimizing on TEST split, no leakage check, no ablation, no VRAM/rollback contract.)*

**RIGHT (Karpathy Eval-First + Hard Negatives + SiDoRA + Mechanical RLVR + Sealed TEST Gate):**
```json
{
  "target_capability": "Compile strict freestanding Uni kernel modules passing byte-identical TS == C parity on first attempt.",
  "base_model": {
    "name": "openbmb/MiniCPM5-15B-A2.5B",
    "active_params": "2.5B active MoE (15B total)",
    "quant_scheme": "SiQuant NVFP4 E2M1 gs=16 frozen base + BF16 SiDoRA",
    "target_gpu": "1x RTX 5090 32GB",
    "vram_budget_gb": 24
  },
  "eval_harness": {
    "primary_metric": "pass@1 exact multi-input TS == C byte-identical parity",
    "mechanical_oracle": "unic test --all-targets --targets ts,c --require-all --require-exit-zero",
    "dev_split_size": 80,
    "sealed_test_size": 40,
    "baseline_arms": ["cpm5-15_base", "ember-1.1_plus_incoda"],
    "calibration_metric": "10-bin ECE on verifier confidence <= 0.08"
  },
  "data_pipeline": {
    "positive_sources": ["oracle-verified dev repair trajectories", "5-layer compiled InCoDa rules"],
    "hard_negative_mining": ["real SSC4376/SSC1203 compiler refusals paired with minimal fixing diffs"],
    "leakage_fence": "SHA-256 exact match + trigram Jaccard >= 0.70 hard refusal against sealed TEST",
    "anti_collapse_filter": "zero synthetic prose admitted without unic exit 0 mechanical proof"
  },
  "training_recipe": {
    "stage1_sft": "3 epochs BF16 SiDoRA r=16 alpha=32 on q/k/v/o_proj, lr=2e-4 cosine, seq_pack=4096",
    "stage2_rl_or_dpo": "GRPO G=8 rollouts per dev prompt scored strictly by binary unic parity reward + length penalty",
    "adapter_format": "mogos.sidora/1 (.safetensors directional B@A + column magnitude m)",
    "single_axis_ablation": "compare SFT-only vs SFT+GRPO holding corpus and rank constant",
    "compute_budget_gpu_hours": 3.5
  },
  "rsi_autoloop": {
    "dev_only_reflection_rule": "failure clustering inspects ONLY dev misses; TEST stays cryptographically sealed",
    "mutation_allowlist": ["hard_negative_sampling_weights", "curriculum_bucket_ratios"],
    "anti_goodhart_checks": ["verbose_padding_penalty", "exact_multi_input_vector_check", "unseen_minus_dev_gap >= -10pp"],
    "max_rounds_per_cycle": 3
  },
  "promotion_and_mlops": {
    "sealed_test_gate": "pass@1 >= baseline + 10pp with non-overlapping Wilson 95% CI and 0 infra errors",
    "regression_guard": "general coding holdout drop <= 1.0pp",
    "latency_budget_ms": 18,
    "artifact_lineage": "immutable adapter.safetensors SHA-256 + corpus manifest SHA-256",
    "rollback_cmd": "starinfer route --adapter-sha <prev_verified_sha>"
  },
  "cheapest_falsifier_experiment": {
    "description": "Train 1-epoch SiDoRA SFT on 200 verified repair arcs and score on 40-task dev split before launching GRPO.",
    "gpu_hours": 0.4,
    "kill_threshold": "SFT dev lift < +8pp over base model -> stop and fix dataset coverage first"
  },
  "uncertainty": {
    "crux": "Whether 2.5B active MoE capacity holds strict compiler invariants without 4K prompt context",
    "distribution": "p10=+12pp p50=+28pp p90=+42pp sealed TEST pass@1 lift over base",
    "scenarios": "base=SFT+GRPO beats base by 28pp; pessimistic=MoE router instability causes format drift",
    "sensitivity": "Ratio of real compiler-refusal repair pairs vs clean positive examples",
    "tripwire": "GRPO reward rises on dev while syntax diversity drops > 30% (mode collapse)"
  }
}
```

### Pre-Flight Anchor
1. All 9 top-level keys (`target_capability`, `base_model`, `eval_harness`, `data_pipeline`, `training_recipe`, `rsi_autoloop`, `promotion_and_mlops`, `cheapest_falsifier_experiment`, `uncertainty`) with exact nested fields?
2. Strictly mechanical oracle rewards (NEVER vibes-only LLM judge), DEV-only reflection, SHA-256 + Jaccard leakage fence, 1-axis ablation, and rollback command?
3. Zero U+2014 em dashes, zero `TODO`/`TBD`, zero fabricated claims?
