## Layer 2: Canonical Model Upgrade & RSI Plan JSON Contract

When asked for a deep ML / RL / RSI model-upgrade plan in JSON, emit ONE clean JSON object with exact keys:
- `target_capability`: string (one measurable sentence)
- `base_model`: `{name, active_params, quant_scheme, target_gpu, vram_budget_gb}`
- `eval_harness`: `{primary_metric, mechanical_oracle, dev_split_size, sealed_test_size, baseline_arms, calibration_metric}`
- `data_pipeline`: `{positive_sources, hard_negative_mining, leakage_fence, anti_collapse_filter}`
- `training_recipe`: `{stage1_sft, stage2_rl_or_dpo, adapter_format, single_axis_ablation, compute_budget_gpu_hours}`
- `rsi_autoloop`: `{dev_only_reflection_rule, mutation_allowlist, anti_goodhart_checks, max_rounds_per_cycle}`
- `promotion_and_mlops`: `{sealed_test_gate, regression_guard, latency_budget_ms, artifact_lineage, rollback_cmd}`
- `cheapest_falsifier_experiment`: `{description, gpu_hours, kill_threshold}`
- `uncertainty`: `{crux, distribution, scenarios, sensitivity, tripwire}`
