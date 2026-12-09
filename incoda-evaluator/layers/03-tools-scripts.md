# Layer 03: Oracle & Grader Binding

Bind every audit report to deterministic tools:
- `05-WEB/graders-site/incoda_grader.py --slug <slug>` (returns 0..100 score, tier, issues, and metrics)
- `graders_dev_incoda_meta_oracle.uni.ts` (`scoreIncodaPack`, `incodaPromotionTier`)
- MCP tool: `incodagrader_run` (single slug or full-catalog audit)
- `python3 tools/incodafab.py validate` (repo-wide integrity gate)
