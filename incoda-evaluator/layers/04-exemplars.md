# Layer 04: Audit Output Exemplars & Pre-Flight Anchor

## Passing Structured Audit Verdict
```json
{
  "slug": "icon-pixel-craft",
  "verdict": "VERIFIED_100",
  "score": 91.5,
  "metrics": {
    "layers": 5,
    "tokens_est": 1420,
    "unseen_tested": 100,
    "unseen_pass_pct": 94.0,
    "ab_lift_pp": 38.0,
    "clean_pairs": 1450,
    "leakage_rows": 0
  },
  "top_failure_clusters": [
    {"axis": "dense-grid-stroke-calibration", "count": 4, "patch": "Add 0.95u dense-grid exemplar to layers/04-exemplars.md"}
  ],
  "promotion_blocker": "Need 550 more clean SiDoRA pairs to reach 2,000/2,000 for SIDORA_READY."
}
```

## Counter-Exemplar (REJECTED Audit)
"This InCoDa looks great and well-written! I give it 9.5/10."
Why rejected: subjective self-score, zero numeric metrics, ignores 3-test sample size and missing SiDoRA rows.

## Pre-Flight Anchor
Check: zero em dashes? zero host leaks? cited exact `unseen_tested`, `unseen_pass_pct`, `clean_pairs`, and `leakage_rows`? named exact promotion verdict and surgical patch? Emit structured JSON or crisp evidence-backed verdict.
