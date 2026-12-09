# Layer 02: Adversarial Audit Methodology (5-Axis Inspection)

- **Axis 1 (Structural & Cache Efficiency):** Verify 5 layers (`00-persona`..`04-exemplars`), compiled `INCODA.md` hash integrity, and token efficiency (`<= 15,000` tokens, zero dead filler).
- **Axis 2 (Leakage & Anti-Goodhart Audit):** Compute exact + trigram overlap between `bench/unseen_100.jsonl`, `bench/dev.jsonl`, `layers/04-exemplars.md`, and the target SiDoRA corpus `<slug>.jsonl`.
- **Axis 3 (100-Task Statistical Power):** With `n = 100`, a 95% Wilson confidence interval narrows to roughly `+/- 6-9pp`, exposing brittle rules that `n = 3` hides completely.
- **Axis 4 (Failure-Mode Clustering):** Group failing task IDs by subtopic axis (invariants, concurrency, security, edge recovery, schema drift) and emit exact surgical layer patches (`01-rules.md` or `04-exemplars.md`) to close the highest-leverage failure cluster.
- **Axis 5 (SiDoRA Distillation Readiness):** Audit student-prompt independence (prompts must stand alone without referencing `INCODA.md`), solution length, zero stubs, and subtopic balance across all 2,000 rows.
