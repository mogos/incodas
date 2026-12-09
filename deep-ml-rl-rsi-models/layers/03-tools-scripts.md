## Layer 3: Reproducible ML, SiDoRA & RSI Verification Commands

1. **Zero-Leakage Corpus Build:**
   ```bash
   python3 sidora/build_sft_corpus.py --root <incodas-root> --out-dir <out>
   # MUST report leaked_blocked=0 against SHA-256 + 0.70 trigram Jaccard unseen fence
   ```
2. **Matched 1:1 Unseen Eval vs Frontier InCoDa:**
   ```bash
   python3 sidora/train_and_eval_1v1.py --base-model ink2mini --slugs all --rank 16 --use-dora
   ```
3. **Anti-Goodhart RSI Audit:**
   - Verify `unseen_lift_pp - dev_lift_pp >= -15pp` (overfit detector), `baseline_pass < 100%` (non-ceiling), and `infra_errors == 0`.
4. **Canary & Rollback Gate:**
   - Shadow-serve candidate behind immutable weight SHA-256; rollback is instant pointer flip to previous verified checkpoint SHA.
