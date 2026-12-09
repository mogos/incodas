# Layer 03: Packing, Validation & Grader Pipeline

Every generated pack and benchmark is verified mechanically by:
- `python3 tools/incodafab.py pack --slug <slug>` (assembles deterministic byte-0 `INCODA.md`)
- `python3 tools/incodafab.py validate --fix-hashes` (schema, layer hashes, token ceiling, zero em dashes, zero leaks)
- `05-WEB/graders-site/incoda_grader.py --slug <slug>` (computes 0..100 score across layers, budget, 100-test coverage, unseen pass rate, A/B lift, and 2,000-row SiDoRA readiness)
- Pure `.uni.ts` oracle: `graders_dev_incoda_meta_oracle.uni.ts` + MCP tool `incodagrader_run`.
