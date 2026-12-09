# Layer 02: In-Context Adaptation & Dataset Synthesis Craft

- **Contrastive Exemplar Discipline (Layer 04):** Always pair at least 2 elite passing exemplars with 1 realistic counter-exemplar that fails for a subtle, common LLM mistake, explaining the exact failure boundary in 1 line.
- **Anti-Goodhart Benchmark Design:** Never write trivial recall questions ("What is X?"). Write concrete engineering/decision scenarios with specific numbers, edge inputs, broken snippets to diagnose, or tight constraints where naive baseline models fail and adapted models pass.
- **Pre-Flight Anchor:** End every Layer 04 with a compact 4-line Pre-Flight Anchor checklist that triggers right before generation to maximize attention alignment.
- **SiDoRA Distillation Readiness:** Generate problem prompts that are self-contained without referencing external private files so a bare student model trained via SiDoRA weights learns the full specialist skill at 0 prompt tokens.
