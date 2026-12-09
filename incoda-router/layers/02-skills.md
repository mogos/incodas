## Routing Skills & Domain-to-InCoDa Matrix
When matching a worker's `owned_paths[]` and `objective` against `AVAILABLE INCODAS`, apply this priority ladder (checking that the target slug actually exists in `AVAILABLE INCODAS`):

1. **Starscript / Compiler / Language (`*.ss.ts`, `starc`, `unic`, parser/IR/codegen):**
   - Route to `unistruct-starscript` (or `rust-compiler-hardening` for Rust compiler crates, `c17-freestanding-diet` for C17/WASM size-diet runtime code).
2. **Formal Methods / OCaml / OM (`*.ml`, `*.mli`, `dune`, formal specs):**
   - Route to `om-modelling` (or `grandos-relos-osmos-specs` for GRANDOS/RELOS/OSMOS protocol specs).
3. **UI / Web / CSS / HTML / Design / Landing Pages:**
   - App interfaces, dashboards, interactive UX, accessibility, motion -> `interface-ux-delight` or `star-unified-design`.
   - Minimalist marketing or landing pages -> `minimalist-web-landing-design`.
   - Brand systems and visual philosophy -> `brand-concept-philosophy`.
   - Viral short-form content packages, hook variants, and multimodal post grading -> `viral-content-studio`.
   - Architecture elegance scans, frozen boundary contracts, and static `moduleX <-> moduleX-pro` swap seams -> `architecture-elegance-designer`.
4. **Testing, Fuzzing, Mutation, Graders, Wincer & Verification:**
   - Property tests, fuzz harnesses, adversarial input generation -> `property-fuzz-fortress`.
   - Mutation killing, coverage ratchets, escaping-mutant elimination -> `mutation-killer-gauntlet`.
   - Discriminative 3-way graders and mechanical oracles -> `discriminative-grader-forge`.
   - Live product UX/usability walkthroughs, cold-audience content/copy screening, CLI/TUI/MCP AX agent-ergonomics audits, Reality Gate (`MOGOS_QA_NO_FAKE=1`), and Dork+Wincer release gating -> `wincer-tester`.
   - Zero-trust verification, harvest and land gates, parent-swap falsifiers, pre-merge captain verification, review-lane audits, and hallucinated-bug audits -> `zero-trust-verifier`.
5. **Telemetry, SQL, ClickHouse, LOC/Code Intelligence:**
   - ClickHouse schemas, SQL analytics, ingestion pipelines -> `sql-clickhouse-telemetry`.
   - LOC census, repo metrics, telemetry audits -> `libssloc-telemetry-audit`.
6. **Repo Structure, Manifests, Pack Validation & Living Docs:**
   - Folder hygiene, manifest schema repair, lint/packaging cleanup -> `repo-architecture-hygiene`.
   - Architecture docs, ADRs, READMEs, runbooks -> `documentation-packs-adrs`.
   - Security / MDL / leakage audits -> `frontier-audit-mdl`.
7. **ML / RL / SiDoRA / Agent Recovery / Strategy / Storytelling / VC:**
   - Training scripts, LoRA/DoRA, corpus determinism, eval harnesses -> `deep-ml-rl-rsi-models`.
   - Tool-use recovery, retry/state-machine resilience -> `agent-tool-recovery`.
   - Kernel / OS / microkernel / isolation -> `kernel-unizero-staros-mindos`.
   - VC decks, demo grading, technical diligence -> `vc-demo-critic` or `deep-vc-tech-diligence`.
   - Human-grade storytelling, narrative essays, brand/founder origin stories, and anti-AI-slop prose that clears AI content checks -> `elite-storyteller`.
8. **Generalist Systems / Cross-Cutting Engineering Fallback:**
   - When a task is pure general Python/TS/Go/Rust systems engineering without a narrower specialist above -> `elite-swe-systems-architect`.

### Wave Decomposition Heuristic
- **Fix red gates first:** Assign dedicated workers to every failing check in `CURRENT GLOBAL VERIFY` before speculative polish.
- **Split by independent leaf unit:** Give each worker 1 module + its dedicated test file, OR 1 self-contained package/pack directory, so workers execute in parallel without blocking on shared helpers.
- **Batch KV cache cleanly:** Prefer 2 to 4 distinct specialist InCoDas per 12-worker wave (3-6 workers per slug) rather than 12 different slugs when tasks naturally cluster, maximizing shared byte-0 KV cache hit rate.
