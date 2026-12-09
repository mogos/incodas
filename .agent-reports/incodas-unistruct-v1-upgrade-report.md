# INCODAS-UNISTRUCT-V1-UPGRADE Report

Lane: `lane/ef-incodas-uni-v1`, base `origin/main` (`d282b91`), worktree-only edits.

## Updated files

- `unistruct-starscript/` upgraded to Uni v1.0 content at version `2.0.0` (manifest version already `2.0.0`; header, title, hashes regenerated): all five layers rewritten.
  - Layer 0 persona: profile-first stance, idiomatic-by-default within the admitted profile.
  - Layer 1 hard laws: canonical naming (`unic`, `uni_*`, zero `ss_*`, one spelling per module), preserved kernel laws (SSC7007/SSC7011 loops, SSC1203/SSC7006/SSC7008 reads, SSC1700 tails), new Law 7 profile-gated Uni v1.0 idiom law (kernel-admitted vs app-only vs Wave-2, live-binary verified), R-15/R-38 perf/safety, R-45/R-46 zero-Python for new Uni tooling, R-25 pure-Uni separation.
  - Layer 2 skills: profile-first decision tree, idiom selection table, dual-syntax quick reference, Alien magic shapes taught with live downgrades (`where` to guard+requires, `machine` to enum+match+OM, `soa [T]` to parallel flat columns).
  - Layer 3 tools: `unic check` default and `--profile app/v1/0.1`, parity/run/compile commands preserved, convert+re-check discipline, strict-TS honesty rule (`tsc --strict`, `tsgo --strict`, Bun, `scriptc` only when present), `unic audit machines|invariants`, `unic om-emit --check`.
  - Layer 4 exemplars: A to F kernel exemplars preserved verbatim; new G (native `.uni` guard/defer/units/match/requires/tail), H (state enum live equivalent), I (columnar `soa` live equivalent), J (pipeline downgrade). Pre-flight anchor extended with profile check.
- `c17-freestanding-diet/` (`2.1.0` to `2.2.0`): Uni bridge in Layers 1/2/4 (requires to C17 elision, `uni_*` naming, `soa` columnar guidance, zero-UB flags note, new Exemplar 6).
- `om-modelling/` (`2.0.0` to `2.1.0`): Uni bridge in Layers 1/2/4 (requires/ensures extraction to OM claims, `machine` to OM model mapping, `uni_*` naming, new Procedure E and Exemplar G).
- `polyglot-rosetta-kernels/` (`2.1.0` to `2.2.0`): Uni bridge in Layers 1/2/4 (`unic` canonical, `uni_*` symbols, contracts across ports, FSM enum porting, `soa` parallel-column guidance, new Procedure E and Exemplar 6).
- `CATALOG.json`: regenerated via `python3 tools/incodafab.py validate --root . --fix-hashes --min-packs 27` (versions, token estimates, byte-0 hashes for the four packs). No other pack entries changed.
- Bench fixtures (`bench/dev.jsonl`, `bench/unseen.jsonl`) and `EVAL-RECEIPT.json`: unchanged (existing tasks already exercise the admitted kernel shapes; no schema change needed, unseen holdout untouched).
- `SPEC.md` (retry fix): section 3 rule 5 no longer spells the forbidden local path prefixes literally; it describes them in words (local worktree, scratch, and home-directory absolute paths) so the public spec itself passes strict leak scans.
- `tests/test_leakage_fencing.py` (retry fix): `find_leaks` now requires a trailing slash after the workspace root and after the real home directory, matching the documented precise-leak definition. Real leaks (workspace path with a following file, `root/` paths, home-user paths) still fail; bare documented tokens pass under any home, including a root home.

## Gate output

- `python3 tools/incodafab.py pack --slug <each of the four packs> --root .` : all PACKED, exit 0.
- `bash gate.sh` : exit 0, `INCODAS_GATE_PASS`, `Ran 752 tests ... OK` (validate 31 packs, byte scans, full unittest suite).
- Retry verification: `bash gate.sh` also exits 0 in a copied workspace with `HOME=/root` (`Ran 752 tests ... OK`, `INCODAS_GATE_PASS`); strict public-artifact leak scan (workspace root, scratch prefix, worktrees prefix, home-user, root-user) reports no hits; zero U+2014 em dashes in modified files.
- Zero U+2014 em dashes: verified over all modified files (byte scan, no hits); `gate.sh` layer-1 scan also clean.

## Live-binary verification (why Law 7 is profile-gated)

Probed with the installed `unic` (`check`, `convert --to uni|uni.ts --verify`, `test --all-targets`, `explain`) before writing. Findings taught in Law 7: kernel admits native `.uni` guard/defer/units/match/requires/pipeline/tail-return/`pub enum`; kernel refuses native `.uni` counted loops (SSC7007), record spread (SSC7001), mutable arrays (SSC7005), generics (SSC7010), dot-variants (SSC7005), and `|>` in `.uni.ts` (SSC2124); app profile admits the loop/spread/mut/generics subset. `<<bitstring>>`, `soa [T]`, refined `where`, `machine`, named args, `fn = expr`, `let-else` on plain values, and native record literals are parse/semantic refused today (SSC1001/SSC4012 family) and are taught as Wave-2 with live downgrades. Converted `.uni` output currently fails re-check for loops/records, so Layer 3 mandates convert-then-check. Exemplar H additionally avoids a mutable tagged-union local (SSC7006) and a C-emitter duplicate-member defect by using a scalar state tag in kernel `.uni.ts`.

## Deviations

- Trigger: brief lists Core 7 / Top 5 / Alien Top 3 as write-by-default idioms -> conservative choice: teach all of them, but gate each by verified profile admission (Law 7 three-tier table) with a live downgrade emitted for builds -> why: several spellings are refused by the live binary today; ungated teaching would break every build that follows it. Wave-2 shapes are named, explained, and shown as target syntax without being emitted into live files.
- Trigger: brief says upgrade to v2.0.0 while the pack manifest already reads `2.0.0` -> conservative choice: keep version `2.0.0`, refresh title/content/hashes -> why: bumping past the brief target would desync the requested version; content is the upgrade.
- Trigger: `scriptc` absent (and `tsc` not on PATH; `tsgo` and Bun present) on this host -> conservative choice: Layer 3 documents strict-TS commands with an availability honesty rule and relies on `unic check` + four-target parity -> why: claiming unrun tools would fabricate verification.
- Trigger: independent audit in a copied workspace with a root home flagged the bare documented root token in a valid pack and the literal forbidden prefixes spelled in `SPEC.md` -> conservative choice: tighten only the false-positive substring checks to require a following segment, and reword the spec rule without path literals -> why: real absolute-path leaks still fail every scan, while legitimate prose no longer depends on the auditor home directory.
