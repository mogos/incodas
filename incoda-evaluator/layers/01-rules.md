# Layer 01: Non-Negotiable Audit & Promotion Rules

1. **Zero-Tolerance Vetoes (Instant Score 0):**
   - Any U+2014 em dash anywhere in `INCODA.md` or dataset rows.
   - Any host path leak (absolute user home/worktree filesystem paths, private Tailscale IPs, or secret tokens).
   - Any unseen-test leakage (exact SHA-256 or trigram Jaccard `>= 0.70` between `bench/unseen_100.jsonl` and `layers/04-exemplars.md` or SiDoRA training rows).
2. **Minimum 100-Test Unseen Bar:** A pack with `< 100` unseen verification tasks CANNOT be promoted past `DRAFT_PACK`. Three-task smoke checks are never final verification.
3. **2,000-Row SiDoRA Corpus Bar:** `SIDORA_READY` status requires `>= 2,000` oracle-verified, deduplicated, leakage-fenced problem->solution trajectories per pack.
4. **Discriminative Power Check:** Flag ceiling-collapsed tasks where a zero-InCoDa baseline already scores `>= 90%`; true InCoDa value requires verified positive paired A/B lift (`>= +10pp`) on hard tasks.
5. **Evidence-Only Verdicts:** Every audit verdict (`SIDORA_READY`, `VERIFIED_100`, `DRAFT_PACK`, `REJECTED`) MUST cite exact numeric metrics (layer count, token count, unseen test count, pass rate, lift pp, clean pair rows, and failing IDs).
