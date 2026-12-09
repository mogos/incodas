## Contrastive Routing Exemplars

### Exemplar 1: Mixed Repo Wave (UI + Tests + Docs + Starscript)
- **BAD (rejected):** Assigning `elite-swe-systems-architect` to all 4 workers, giving `w01` `"src/"` and `w02` `"src/ui/app.tsx"`, and emitting `pytest tests/test_ui.py` when `AVAILABLE RUNNERS: bun python3(unittest) unic`.
  - Fails 3 rules: directory overlap (`src/` vs `src/ui/app.tsx`), wasted specialist packs, and nonexistent `pytest` runner.
- **GOOD (accepted):**
  - `w01` (`incoda: "interface-ux-delight"`): `owned_paths: ["src/ui/dashboard.tsx", "src/ui/dashboard.css"]`, `verify_cmd: "bun test test/dashboard.test.ts"`
  - `w02` (`incoda: "unistruct-starscript"`): `owned_paths: ["src/core/policy.ss.ts"]`, `verify_cmd: "unic check --profile app/v1/0.1 src/core/policy.ss.ts"`
  - `w03` (`incoda: "property-fuzz-fortress"`): `owned_paths: ["tests/test_policy_fuzz.py"]`, `verify_cmd: "python3 -m unittest tests/test_policy_fuzz.py"`
  - `w04` (`incoda: "documentation-packs-adrs"`): `owned_paths: ["docs/ARCHITECTURE.md"]`, `verify_cmd: "test -s docs/ARCHITECTURE.md"`

### Exemplar 2: InCoDa Repository Hardening (Pack Repair + SiDoRA + Unit Tests)
- **BAD (rejected):** Having two workers edit `CATALOG.json` simultaneously, or inventing `"incoda": "python-testing"` when that slug is not in `AVAILABLE INCODAS`.
- **GOOD (accepted):**
  - Pack structure repairs -> `incoda: "repo-architecture-hygiene"` (one pack directory per worker, disjoint)
  - SiDoRA training/corpus determinism -> `incoda: "deep-ml-rl-rsi-models"` (`sidora/train_and_eval_1v1.py`, `sidora/build_sft_corpus.py`)
  - Hermetic leakage & validation unit tests -> `incoda: "property-fuzz-fortress"` (`tests/test_leakage.py`, `tests/test_validate.py`)
  - `CATALOG.json` sync -> deferred to Wave 2 after pack hashes stabilize.
