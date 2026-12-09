# Teacher Pipeline Map for SiDoRA v2

Reference map of the deterministic teacher-distillation pipeline that produces oracle-verified Ember+InCoDa trajectories for SiDoRA v2. Every stage, flag, default, hash, threshold, and exit code below was read from the cited script in this repository, and the end-to-end commands were executed against this tree (see Expected results).

Companion references in this directory: `TEACHER-CORPUS-SCHEMA-V2.md` (field-level schema for the v2 corpus, SFT rows, manifest, grader report, and gate report), `TEACHER-DISTILLATION-SIDORA-V2.md` (the v1 seven-field contract), and `TEACHER-DISTILLATION-RUNBOOK-V2.md` (the v1 audit-index runbook). This map covers the v2 chain end to end, including the stages those documents predate.

## Pipeline at a glance

```text
Per pack: manifest.json, bench/dev.jsonl, bench/unseen.jsonl,
          layers/*.md (fallback INCODA.md), EVAL-RECEIPT-dev.json (when evaluated)
        |
        +--> Stage 1  sidora/build_teacher_corpus.py        (v1 audit index, both splits)
        +--> Stage 2  sidora/build_teacher_corpus_v2.py     (rich trajectories, dev only)
        |                    |
        |                    v
        |            Stage 3  sidora/eval_teacher_corpus.py      (independent evaluator)
        |            Stage 4  evals/teacher_oracle_grader.py     (3-way grader)
        |            Stage 5  evals/teacher_corpus_gate.py       (fail-closed gate, 0.9 floor)
        |                    |
        |                    v
        |            Stage 6  sidora/export_teacher_sft.py       (SFT chat JSONL + stats manifest)
        |                    |
        |                    v
        |            Stage 7  sidora/build_teacher_dataset_card.py (dataset card)
        |                    |
        |                    v
        |            Stage 8  sidora/prepare_sidora_v2_config.py (training config from card)

        |
        +--> Stage 9  evals/teacher_e2e_receipt.py  (chains Stages 2, 5, 4, 6 in process)
```

Two structural facts govern reading this map. First, Stage 1 is an audit index: it emits one row per bench record in both splits, including `unseen`, so its output is never a training input. Second, Stage 9 re-runs Stages 2, 5, 4, and 6 in process as one fail-closed receipt; it does not run Stage 7 or Stage 8, so a green Stage 9 receipt proves the corpus-to-SFT chain, not dataset-card or training-config readiness.

## Stage table

| Stage | Script | Inputs | Outputs | Primary hashes | Exit contract |
|---|---|---|---|---|---|
| 1 | `sidora/build_teacher_corpus.py` | Pack tree under `--root` (default repo root): `*/manifest.json`, `*/bench/dev.jsonl`, `*/bench/unseen.jsonl`, optional `*/EVAL-RECEIPT-<split>.json` | `sidora/teacher_corpus.jsonl` by default; seven-field rows sorted by `(pack, split, id)` | `source_hash`, `trajectory_hash` | `0` ready or check-ok; `1` on any refusal |
| 2 | `sidora/build_teacher_corpus_v2.py` | Same pack tree, plus `*/layers/*.md` (fallback `*/INCODA.md`) and `*/EVAL-RECEIPT-dev.json` | `sidora/teacher_corpus_v2.jsonl` by default; 17-field rows sorted by `trajectory_id` | `source_hash`, `pack_context_hash`, `trajectory_hash` | `0` ready or check-ok; `1` on any refusal |
| 3 | `sidora/eval_teacher_corpus.py` | One or more corpus JSONL files via repeatable `--input` | Sorted-key JSON report to stdout or `--out` | Recomputed `trajectory_hash`; `prompt_hash` for leakage keys | `0` only when report `ok` is true; `1` otherwise |
| 4 | `evals/teacher_oracle_grader.py` | One or more corpus JSONL files via repeatable `--input` | Sorted-key JSON report to stdout or `--out` | Recomputed `trajectory_hash` per record | `0` report-only without `--strict`; `1` with `--strict` on any fail or corrupt; `2` on CLI input errors |
| 5 | `evals/teacher_corpus_gate.py` | One or more corpus JSONL files via repeatable `--input` | Sorted-key JSON report to stdout or `--report`/`--out` | Grader verdicts plus `source_hash` and `trajectory_hash` shape and recomputation | `0` all gates pass; `1` any gate fails; `2` malformed input |
| 6 | `sidora/export_teacher_sft.py` | Teacher corpus JSONL (`--input`, default `sidora/teacher_corpus.jsonl`); unseen fence via repeatable `--unseen` or `--root` discovery of `*/bench/unseen.jsonl` | `sidora/teacher_sft.jsonl` by default plus sibling `<out>.stats.json` manifest | `dedup_hash` per row; manifest `output_sha256` over output bytes | `0` ready; `1` on refusal |
| 7 | `sidora/build_teacher_dataset_card.py` | Teacher corpus JSONL (`--input`, default `sidora/teacher_corpus_v2.jsonl`); optional `--manifest`, `--receipt`, `--unseen`, `--root` | `sidora/teacher_dataset_card.json` by default; schema `mogos.teacher-dataset-card/1` | Card `corpus_sha256` (canonical bytes); per-row `trajectory_hash` re-verification | `0` card written or check-ok; `1` on any refusal |
| 8 | `sidora/prepare_sidora_v2_config.py` | Dataset card (`--dataset-card`, default `sidora/teacher_dataset_card.json`); optional SFT stats manifest (`--manifest`) | `sidora/sidora_v2_training_config.json` by default; schema `mogos.sidora-v2-training-config/1` | Card canonical SHA-256, combined input SHA-256, `config_sha256` | `0` ready or check-ok; `1` on any refusal |
| 9 | `evals/teacher_e2e_receipt.py` | `--root` pack tree; stage scripts resolved beside each other by default, overridable per stage | Receipt JSON (stdout or `--out`/`--receipt`, schema `mogos.teacher-e2e-receipt/1`) plus, in the work directory, `teacher_corpus_v2.jsonl`, `teacher_corpus_gate.json`, `teacher_oracle_grader.json`, `teacher_sft.jsonl`, and the SFT stats sidecar | Per-stage `stage_hash`; receipt `receipt_hash`; corpus and SFT file SHA-256 | `0` verdict `pass`; `1` verdict `fail` (receipt still written when writable); `2` CLI misuse or unwritable receipt |

## Shared hashing and determinism rules

All stages share one canonical JSON encoding: `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))` encoded as UTF-8. JSONL lines are LF-terminated. Reports, the stats manifest, the dataset card, and the e2e receipt use sorted keys with indent 2 and a trailing newline. No artifact carries a timestamp or an absolute path; reports and manifests carry input basenames only, and the v2 builder scrubs absolute root and pack prefixes out of prompt and assistant content.

| Hash | Definition | Used by |
|---|---|---|
| `source_hash` (Stage 1, and Stage 2 `dev_task`) | SHA-256 of the canonical JSON of the original bench record | Stages 1, 2, 3, 5, 7 |
| `source_hash` (Stage 2 `layer_rule`) | SHA-256 of the stripped layer body text, UTF-8 | Stage 2 |
| `pack_context_hash` | SHA-256 of the canonical JSON of the sorted `[layer_stem, sha256(stripped body)]` list for the pack; the hash of `[]` when a pack has no layers | Stage 2 |
| `trajectory_hash` | SHA-256 of the canonical JSON of the whole row with the `trajectory_hash` key removed; every other field participates | Stages 1, 2, 3, 4, 5, 7, 9 |
| `dedup_hash` | SHA-256 of normalized instruction plus a NUL byte plus normalized response | Stage 6 |
| Manifest `output_sha256` | SHA-256 of the exact SFT output bytes | Stage 6; re-verified by Stages 7 and 9 |
| Card `corpus_sha256` | SHA-256 of canonical corpus bytes: per-row canonical JSON lines sorted by trajectory identity then canonical line, LF-terminated | Stage 7 |
| Stage 9 `corpus_sha256`, `sft_sha256` | SHA-256 of the raw file bytes on disk | Stage 9 |
| `stage_hash`, `receipt_hash` | SHA-256 of the canonical JSON of one stage summary; SHA-256 of the canonical receipt without the `receipt_hash` key | Stage 9 |
| Dataset-card SHA-256 (Stage 8 input) | SHA-256 of the canonical JSON of the normalized validated card object | Stage 8 |
| Manifest SHA-256 (Stage 8 input) | SHA-256 of the canonical JSON of the normalized validated manifest object | Stage 8 |
| Combined input SHA-256 | SHA-256 of the canonical JSON of `{dataset_card, teacher_manifest}` validated objects (manifest may be null) | Stage 8 (`inputs.combined_sha256`) |
| `config_sha256` | SHA-256 of the canonical JSON of the config without the `config_sha256` key | Stage 8 |

The two corpus-hash definitions (card canonical bytes versus Stage 9 raw bytes) are not interchangeable in general. They coincide for a corpus file already written in canonical identity-sorted order, which is what Stage 2 emits, but Stage 7 accepts a sidecar hash only when it equals its raw-file SHA-256 or its canonical-corpus SHA-256, computed separately. Pair a receipt or manifest with the corpus file it actually describes; a mismatched pairing fails closed by design.

Determinism mechanics, shared across stages: packs, splits, layer files, bench rows, and receipt results are consumed in sorted order; output rows are sorted before serialization; every payload is rendered fully in memory and written through a sibling temporary file plus atomic replace, so a failed run leaves no partial output and any pre-existing output is preserved. Builders Stage 1 and Stage 2 validate `--seed` (default `0`, booleans rejected) but use no randomness, so the seed never changes ordering or content. Stage 6 is the only stage where a seed acts: `random.Random(seed)` with default `42` shuffles the hash-sorted survivors, making the result independent of input row order and `PYTHONHASHSEED`.

## Stage details

### Stage 1: v1 trajectory index (`sidora/build_teacher_corpus.py`)

Inputs per pack: `manifest.json` (a `slug` field, when present, must be a non-empty string equal to the directory name), `bench/dev.jsonl` and `bench/unseen.jsonl` (a missing file yields no records; each non-blank line must be a JSON object with non-empty string `id` and `prompt`, and `oracle_kind`/`oracle_spec` are type-checked only when present), and optional `EVAL-RECEIPT-dev.json` / `EVAL-RECEIPT-unseen.json`. Pack discovery mirrors `tools/incodafab.py`: top-level directories containing `manifest.json`, skipping `.git`, `tools`, `__pycache__`, `.github`, `docs`, `_star`, `sidora`, and `evals` case-insensitively, plus dot directories and symlinks resolving outside the root or to a different name. No pack count is hardcoded.

Each output row has exactly seven fields: `id`, `pack`, `split`, `prompt`, `oracle_outcome`, `source_hash`, `trajectory_hash`. `oracle_outcome` comes from the matching receipt result: `passed` or `failed` from the boolean verdict, `infra_error` when the result flags it, and `unverified` when no receipt or matching result exists. A present but malformed receipt fails the build. Fail-closed checks: missing root, zero packs, zero trajectories, malformed manifest, bench, or receipt input, and per-pack leakage duplicates (duplicate `id`, duplicate normalized prompt, or duplicate `trajectory_hash` within a pack across or within splits) all refuse with exit `1` and write nothing. `--check` recomputes the expected bytes and compares without modifying; it exits nonzero on mismatch or missing output. Success prints `TEACHER_CORPUS_READY <file> trajectories=<n>`.

Leakage boundary for this stage: uniqueness is scoped per pack because packs legitimately reuse ids such as `dev-01`. The stage does not fence against unseen prompts; it deliberately indexes both splits. Downstream stages must not train on this file.

### Stage 2: v2 rich corpus (`sidora/build_teacher_corpus_v2.py`)

Inputs per pack: the Stage 1 inputs, except only `EVAL-RECEIPT-dev.json` is read for outcomes, plus layer files (`layers/*.md` in sorted order, falling back to `INCODA.md`; an empty layer file fails the build). Two trajectory kinds are emitted, both with `split` set to `dev`:

- `dev_task`: one row per dev bench record whose receipt verdict is `passed`. `failed`, `infra_error`, and `unverified` records are excluded. The user message is the dev prompt verbatim (path-scrubbed); the assistant message restates the oracle kind, the full canonical `oracle_spec`, the verdict, score, and detail, and the pack layer stems. `trajectory_id` is `<slug>__dev__<record_id>`.
- `layer_rule`: one row per layer file. The user message asks for the layer invariants (naming the stem and its headings); the assistant message is the stripped layer body verbatim. `trajectory_id` is `<slug>__layer__<stem>`, `oracle_kind` is `incoda_layer`, and `source_hash` is over the layer body.

Each row carries 17 fields: the seven Stage 1 fields plus `trajectory_id`, `pack_slug`, `kind`, `record_id`, `messages` (system, user, assistant), `oracle_kind`, `oracle_verdict`, `oracle_score`, `oracle_detail`, and `pack_context_hash`. The system message is the `TEACHER_SYSTEM_TEMPLATE` with the pack slug substituted.

Leakage fence (per pack, applied to both kinds before emission): unseen prompts from `bench/unseen.jsonl` are normalized-hash indexed and trigram indexed. A candidate is excluded and counted as `leaked_blocked` when its user prompt matches an unseen normalized hash, when its prompt trigram Jaccard similarity against any unseen prompt is at least `0.70`, or when its assistant content contains a normalized unseen prompt. Unseen records are never emitted in any form. Duplicate trajectory ids, duplicate normalized prompts, or duplicate trajectory hashes within a pack fail the build instead of being dropped silently. Coverage law: the build fails if the root is missing, no packs are discovered, no trajectories survive, or any discovered pack ends up with zero trajectories. Success prints one ready line with exit `0`; `--check` behaves as in Stage 1.

### Stage 3: independent evaluator (`sidora/eval_teacher_corpus.py`)

Reads one or more corpus files (`--input` is repeatable; omitting it produces a `missing_input` error) and emits a deterministic report to stdout or `--out`. It recomputes every `trajectory_hash`, checks the seven required fields and their types, counts duplicate ids, and indexes `id`, `source_hash`, and normalized prompt hash across splits: the same key in more than one split is cross-split leakage. The report carries `counts`, `per_pack` and `per_split` buckets with pass rates, `hash_mismatches`, `duplicate_ids`, `cross_split_leakage` detail, and sorted `errors`. `--strict` additionally rejects unknown split names, unrecognized oracle outcomes, and hashes that are not lowercase 64-character hex. Exit `0` only when the report is `ok`; exit `1` otherwise, including an empty corpus. Practical consequence: `unverified` and `infra_error` outcomes are unrecognized under `--strict`, so a green strict run requires receipt coverage for every row.

### Stage 4: oracle grader (`evals/teacher_oracle_grader.py`)

Classifies each record three ways. `pass`: required fields present and well typed, prompt non-empty, recomputed `trajectory_hash` matches, and the oracle outcome is a recognized pass consistent with every other oracle-bearing field on the record. `fail`: structurally sound and hash-consistent, but the oracle outcome is a failure or oracle-bearing fields disagree. `corrupt`: missing or mistyped field, empty prompt, malformed hash, hash mismatch, or unrecognized oracle outcome. Corrupt always outranks fail. Each non-pass record carries a primary `reason_code` plus a `reasons` list and `expected_trajectory_hash`/`actual_trajectory_hash`. The report (schema `mogos.teacher-oracle-grader/1`) holds counts by pack, split, and verdict and a deterministically sorted per-record verdict list; `ok` is true only when fail and corrupt counts are both zero.

Exit contract: without `--strict` the CLI exits `0` after emitting the report even when fail or corrupt records exist; with `--strict` it exits `1` when any exist. A missing, unreadable, or non-UTF-8 input, or an `--out` path that is a directory, exits `2` and creates no output file. Malformed JSONL lines are data, not CLI errors: each becomes one corrupt record. Aliases are accepted on read (`trajectory_id`/`record_id`/`task_id` for `id`, `pack_slug`/`slug` for `pack`), but the builders emit canonical names, which are the contract.

### Stage 5: corpus gate (`evals/teacher_corpus_gate.py`)

Fail-closed gate that reuses Stage 4 classification and Stage 3 hash and prompt helpers instead of redefining them, so thresholds and hashes cannot drift between tools. All six gates must pass for exit `0`: `schema` (no corrupt records, only known split names), `oracle_pass_rate` (grader pass verdicts over parsed rows at least `--min-pass-rate`, default `0.9`), `duplicate_ids` (no canonical trajectory id repeated), `determinism` (`source_hash` and `trajectory_hash` are lowercase SHA-256 hex, `trajectory_hash` recomputes correctly, no trajectory hash repeated), `leakage` (no id, `source_hash`, or normalized prompt hash in more than one split), and `dev_unseen_leakage` (the dev-plus-unseen subset of the leakage gate, reported separately).

Exit codes: `0` when every gate passes, `1` on any gate failure, `2` on malformed input (missing or unreadable file, invalid UTF-8, a non-JSON or non-object line, no `--input`, or an empty corpus). A JSON report (schema `mogos.teacher-corpus-gate/1`) is emitted to stdout or `--report`/`--out` in all cases. A valid rate outside `0.0` to `1.0` is a CLI error before any grading.

### Stage 6: SFT export (`sidora/export_teacher_sft.py`)

Converts a teacher corpus (v1 rows, or richer rows already carrying chat `messages` such as Stage 2 output) into deterministic SFT chat JSONL plus a stats manifest. The `--root` flag auto-discovers `*/bench/unseen.jsonl` only when no `--unseen` file is given. Conversion runs in a fixed order so the manifest arithmetic always holds (`in == dropped + leaked + deduped + out`):

1. Oracle gate (`dropped`): the row must carry a recognizable pass (`oracle_outcome`, `oracle_passed`, `oracle_result`, `passed`, or `pass`; boolean true, a pass word such as `passed` or `ok`, or a dict resolving through those keys), and both instruction and response must be extractable and non-empty. Instruction keys are `prompt`, `instruction`, `user`, `input`, `question`, `text`, else the first user message; response keys are `response`, `answer`, `completion`, `assistant`, `output`, `target`, else the first assistant message.
2. Leakage fence (`leaked`): the normalized instruction must not exactly match any unseen prompt and its trigram Jaccard similarity against any unseen prompt must stay below `0.70`.
3. Dedup (`deduped`): survivors are sorted by `(dedup_hash, canonical JSON of the source record)`; later rows sharing a `dedup_hash` are dropped, so the survivor never depends on input order.
4. Shuffle: `random.Random(seed)` (default `42`) over the hash-sorted survivors.

Each output row has `messages` (system, user, assistant), `dedup_hash`, and `id`, `pack`, `split` copied only when present as non-empty strings. The system content is the source row system message when present, else `--system-prompt` (default: "You are an expert assistant. Follow the instruction precisely and answer correctly."). The manifest (`<out>.stats.json` by default, or `--manifest-out`) records `seed`, the five counts at top level and under `counts`, `input_file` and `unseen_files` basenames, `output_file` basename, and `output_sha256`. Success prints `TEACHER_SFT_READY` with the counts and hash, exit `0`; refusals exit `1` and write nothing.

### Stage 7: dataset card (`sidora/build_teacher_dataset_card.py`)

Builds a deterministic card (schema `mogos.teacher-dataset-card/1`) over a v2 corpus, a v1 corpus, or an SFT chat corpus. The card is canonical sorted JSON with indent 2 and carries `corpus_file` (basename only), `corpus_sha256` (canonical-bytes definition above), `total_records`, `per_pack` and `per_split` counts (each summing to `total_records`), sorted `teacher_incoda_slugs`, sorted `excluded_unseen_ids` with `excluded_unseen_count`, and `manifest`/`receipt` descriptors (basename, declared output file, declared hash) or `null`. Excluded unseen ids are collected from repeatable `--unseen` files, from `--root` discovery of `*/bench/unseen.jsonl`, and from any corpus rows in the `unseen` split.

Fail-closed behavior: the build refuses (exit `1`, no output written, any pre-existing output preserved) on a missing or unreadable corpus, malformed JSONL, non-object rows, missing identity/pack/split fields, duplicate trajectory identities, a malformed or mismatched `trajectory_hash`, an empty corpus, a missing or corrupt manifest or receipt, a manifest hash or count mismatch, a manifest describing a different output file, or malformed unseen bench files. When neither `--manifest` nor `--receipt` is given, a sibling `<corpus>.stats.json` beside the corpus is validated if present; the SFT stats sidecar is therefore picked up automatically for an SFT input written by Stage 6. `--check` recomputes the expected card and compares without modifying; success prints `TEACHER_DATASET_CARD_CHECK_OK` with records, pack count, and `corpus_sha256`.

### Stage 8: SiDoRA v2 training config (`sidora/prepare_sidora_v2_config.py`)

Builds a deterministic training config (schema `mogos.sidora-v2-training-config/1`, adapter format `mogos.sidora/1`) from the Stage 7 dataset card, with an optional Stage 6 stats manifest validated against the card. Input validation is strict and fail closed (exit `1`, no output written, pre-existing output preserved): duplicate JSON keys are rejected at load; the card must carry `schema_version` equal to `mogos.teacher-dataset-card/1`, a basename `corpus_file`, a hex64 `corpus_sha256`, `total_records`, non-empty `per_pack`/`per_split` count maps each summing to `total_records`, `teacher_incoda_slugs` exactly matching the `per_pack` keys with no duplicates, and `excluded_unseen_ids` with no duplicates whose length equals `excluded_unseen_count`. Sidecar descriptors (`manifest`, `receipt`) are basename- and hex64-checked when present.

The optional manifest must carry a `counts` object with exactly `in`/`dropped`/`leaked`/`deduped`/`out`, balanced by `in == dropped + leaked + deduped + out`, with any top-level count mirrors equal to the `counts` values; `seed`, `output_sha256`, `input_file`, `output_file`, and `unseen_files` are type- and basename-checked, and duplicate `unseen_files` entries are rejected. Cross-checks: when the manifest `input_file` equals the card `corpus_file`, manifest `counts.in` must equal card `total_records`; when both the card manifest descriptor and the manifest declare an output file or hash, those values must agree. This cross-check has a concrete consequence on this tree: the Stage 6 manifest records one `unseen.jsonl` basename per discovered pack, so over a multi-pack root its `unseen_files` list contains duplicates and Stage 8 correctly refuses that manifest (`teacher manifest unseen_files contains duplicate entries`, exit `1`). Omitting `--manifest` is the supported path for such corpora; the config then records the card-side leakage fence only. Card validation also requires the card manifest descriptor and the supplied manifest to agree, so an SFT-derived card (whose corpus is the SFT file) pairs only with the manifest of that same SFT export.

Resolved settings: seed precedence is explicit `--seed`, else manifest `seed`, else fixed default `42` (non-boolean integers only). Defaults: `--base-model openbmb/MiniCPM5-15B-A2.5B`, `--rank 16`, `--alpha 32`, `--epochs 12`, `--learning-rate 3e-4`, `--max-seq-len 4096`, `--train-ratio 0.9`, `--validation-ratio 0.1`. Ratios must each lie strictly between 0 and 1 and sum exactly to 1 (Decimal arithmetic); the validation count is `floor(total_records * validation_ratio)` and train takes the remainder. The emitted config records `corpus` (file, sha256, total), per-pack and per-split counts, sorted slugs, a `leakage` block (excluded ids and count, the fence description, and `jaccard_threshold` `0.70`), a `split` block, `training` scalars with decomposition `dora` and target modules `k_proj`, `o_proj`, `q_proj`, `v_proj` (sorted), per-input canonical SHA-256 values plus the combined input hash, and `config_sha256`. Success prints `SIDORA_V2_CONFIG_READY <file> records=<n> sha256=<config_sha256>`; `--check` prints the `SIDORA_V2_CONFIG_CHECK_OK` form without modifying output.

### Stage 9: end-to-end receipt (`evals/teacher_e2e_receipt.py`)

Chains the exposed module interfaces in exact order: Stage 2 build (`build_corpus`, `render_jsonl`, `compute_trajectory_hash`), Stage 5 gate (`evaluate_corpus`), Stage 4 oracle grader (`evaluate_paths` with strict semantics), Stage 6 export (`discover_unseen_under_root`, `export_teacher_sft`). Each stage is verified before the next runs: build rows are hash-rechecked and order-checked (sorted unique `trajectory_id`, recomputed hashes, non-empty), the gate and grader reports must be `ok`, and the export manifest `output_sha256`, count arithmetic, and SFT row count must match the bytes on disk. The chain is fail closed: the first failing stage stops the chain, every later stage is recorded as `fail` with detail `skipped_due_to_prior_failure`, and the verdict is `fail` with exit `1`. A missing stage script is a stage failure (`missing_stage_script:<basename>`), never a crash and never a silent pass; per-stage script paths are overridable (`--build-script`, `--gate-script`, `--grader-script`, `--export-script`), which is how the missing-stage path is tested.

The receipt (schema `mogos.teacher-e2e-receipt/1`) is one deterministic JSON object: sorted keys, stages in pipeline order with per-stage `stage_hash`, sorted pack slugs, `corpus_sha256` and `sft_sha256` over raw file bytes, seeds (`--seed` default `0`, `--sft-seed` default `42`), `--min-pass-rate` (default `0.9`), per-stage record counts, and a self `receipt_hash`. It carries no timestamps and no absolute paths, so runs over identical inputs in different work directories produce byte-identical receipts. Exit `0` on verdict `pass`, `1` on verdict `fail` (receipt still written when the receipt path is writable), `2` on CLI misuse or when the receipt itself cannot be written. Without `--work-dir` the chain runs in a fresh temporary directory; the CLI also accepts a test-only `after_build` hook through the module API, which is not a CLI flag. Stage 9 does not invoke Stage 7 or Stage 8, so run Stage 8 explicitly in the command sequence below.

## Leakage exclusions, by stage

| Stage | What is excluded | Mechanism | Failure mode |
|---|---|---|---|
| 1 | Nothing; both splits are indexed for audit | Per-pack duplicate fence on `id`, normalized prompt, `trajectory_hash` | Duplicate within a pack refuses the build, exit `1` |
| 2 | Unseen prompts in every form; non-passing dev records | Normalized-hash match, trigram Jaccard at least `0.70`, assistant containment; only `passed` dev verdicts admitted | Blocked candidates counted as `leaked_blocked`; duplicates or an uncovered pack refuse the build, exit `1` |
| 3 | Nothing removed; keys reported | Same `id`, `source_hash`, or prompt hash in more than one split | `cross_split_leakage` error, exit `1` |
| 4 | Nothing removed; records classified | Oracle and hash integrity per record | `fail`/`corrupt` verdicts; exit `1` under `--strict` |
| 5 | Nothing removed; keys reported | Same leakage keys as Stage 3, with the dev/unseen subset broken out | `leakage` or `dev_unseen_leakage` gate fails, exit `1` |
| 6 | Non-passing rows, unseen-overlapping instructions, duplicate instruction/response pairs | Oracle pass gate, normalized match or trigram Jaccard at least `0.70`, `dedup_hash` | Counted as `dropped`, `leaked`, `deduped`; arithmetic `in == dropped + leaked + deduped + out` must hold |
| 7 | Unseen bench ids recorded, not emitted as records | `--unseen` files, `--root` discovery of `*/bench/unseen.jsonl`, corpus rows in the `unseen` split | Malformed unseen input or missing bench id refuses the card, exit `1` |
| 8 | Excluded unseen ids carried from the card; duplicate `unseen_files` basenames in the manifest rejected | Card `excluded_unseen_ids`/`excluded_unseen_count` copied into the `leakage` block with threshold `0.70`; manifest validation | Card or manifest mismatch refuses the config, exit `1`; omit `--manifest` when its `unseen_files` basenames repeat across packs |
| 9 | Inherits Stages 2, 5, 4, and 6 exclusions | Stage verification before each next stage | First failure stops the chain; later stages recorded as skipped failures, exit `1` |

## Failure modes and recovery

| Failure mode | Detected at | Signal | Recovery |
|---|---|---|---|
| Root missing, or no pack manifests under `--root` | Stages 1, 2 | Exit `1`; refusal names the root condition | Point `--root` at the pack tree; never emit an empty corpus |
| Malformed manifest, slug mismatch with directory name | Stages 1, 2 | Exit `1`; error names the manifest basename | Fix the manifest or directory name; rebuild |
| Malformed bench JSONL, non-object row, empty `id`/`prompt`, mistyped `oracle_kind`/`oracle_spec` | Stages 1, 2, 6, 7 | Exit `1` (Stage 7 via builder refusal); Stage 4 records corrupt per line | Fix the bench line named by file and line number; rebuild |
| Present but malformed eval receipt | Stages 1, 2 | Exit `1` | Regenerate the receipt with a real eval run; never hand-edit verdicts |
| Empty layer file | Stage 2 | Exit `1` | Restore layer content or remove the empty file so the fallback applies |
| Duplicate id, normalized prompt, or `trajectory_hash` within a pack | Stages 1, 2; Stage 5 gate | Build refuses exit `1`; gate `duplicate_ids` check fails exit `1` | Fix the duplicate source record; rebuild. Never delete a corpus row by hand |
| Unseen overlap at trigram Jaccard `0.70` or above, exact normalized match, or assistant containment | Stages 2, 6 | Stage 2 counts `leaked_blocked`; Stage 6 counts `leaked` | Treat as a source-data defect: fix prompts, rebuild, re-export |
| Pack left with zero trajectories after the fence | Stage 2 | Exit `1` (coverage law) | Restore passing dev evidence or layers for that pack; rebuild |
| Tampered or stale corpus row | Stages 3, 4, 5, 7, 9 | `hash_mismatch` errors; corrupt verdicts; gate `determinism` fails; card refuses; Stage 9 chain stops | Rebuild from pack sources; never edit the corpus to remove a row |
| Unknown split name | Stages 3 (`--strict`), 5 | Stage 3 `unknown_split` error; gate `schema` fails | Correct the split value at the builder source; rebuild |
| Unrecognized oracle outcome (`unverified`, `infra_error` under strict checks) | Stages 3 (`--strict`), 4, 5 | `unrecognized_oracle_outcome` errors or corrupt verdicts; pass rate drops | Produce real receipts for the affected records, then rebuild (Stage 2 admits only `passed`) |
| Pass rate below `--min-pass-rate` (default `0.9`) | Stage 5, Stage 9 | Gate `oracle_pass_rate` fails, exit `1`; Stage 9 verdict `fail` | Fix failing source records or receipts; do not lower the floor to force a pass |
| Malformed input file (missing, unreadable, non-UTF-8, non-object line) | Stages 4, 5 CLI | Stage 4 exit `2` with no output file; Stage 5 exit `2` with report | Restore a readable UTF-8 JSONL input and rerun |
| Manifest or receipt hash/count mismatch, manifest for a different output file | Stages 7, 9 | Card refuses exit `1`; Stage 9 export stage fails | Regenerate the manifest with Stage 6 over the same corpus; pair sidecars with the file they describe |
| SFT count arithmetic or row-count mismatch | Stage 9 | Export stage fails `sft_count_arithmetic_mismatch` or `sft_row_count_mismatch` | Re-run Stage 6; investigate any hand-edited SFT or manifest bytes |
| Card or manifest count/hash mismatch, duplicate slugs or excluded ids, duplicate JSON keys, path-like file fields, invalid seed/rank/ratio/scalars | Stage 8 | Exit `1`, no output written | Fix the card or manifest at its producer stage (Stages 6 and 7); when the Stage 6 manifest repeats `unseen.jsonl` basenames across packs, omit `--manifest` |
| Missing stage script | Stage 9 | Stage fails with `missing_stage_script:<basename>`, verdict `fail`, exit `1` | Restore the named script; rerun the receipt |

## Exact end-to-end commands

Run from the repository root. All paths below are relative. The two scratch directories are created by the commands that write into them.

```bash
# Stage 2: build the rich v2 corpus, then prove a byte-identical rerun
python3 sidora/build_teacher_corpus_v2.py --root . --out teacher_pipeline_work/teacher_corpus_v2.jsonl
python3 sidora/build_teacher_corpus_v2.py --root . --out teacher_pipeline_work/teacher_corpus_v2.jsonl --seed 42 --check

# Stage 1: build the v1 audit index (both splits; audit only, never a training input)
python3 sidora/build_teacher_corpus.py --root . --out teacher_pipeline_work/teacher_corpus.jsonl
python3 sidora/build_teacher_corpus.py --root . --out teacher_pipeline_work/teacher_corpus.jsonl --check

# Stage 3: independent evaluation, strict
python3 sidora/eval_teacher_corpus.py --input teacher_pipeline_work/teacher_corpus_v2.jsonl --strict --out teacher_pipeline_work/teacher_eval.json

# Stage 4: three-way oracle grading, strict
python3 evals/teacher_oracle_grader.py --input teacher_pipeline_work/teacher_corpus_v2.jsonl --strict --out teacher_pipeline_work/teacher_oracle_grader.json

# Stage 5: fail-closed corpus gate at the default 0.9 pass-rate floor
python3 evals/teacher_corpus_gate.py --input teacher_pipeline_work/teacher_corpus_v2.jsonl --report teacher_pipeline_work/teacher_corpus_gate.json

# Stage 6: export SFT chat rows; --root auto-discovers unseen bench files for the fence
python3 sidora/export_teacher_sft.py --input teacher_pipeline_work/teacher_corpus_v2.jsonl --out teacher_pipeline_work/teacher_sft.jsonl --root .

# Stage 7: dataset card over the SFT corpus (sibling stats manifest is auto-validated), then check mode
python3 sidora/build_teacher_dataset_card.py --input teacher_pipeline_work/teacher_sft.jsonl --out teacher_pipeline_work/teacher_dataset_card.json --root .
python3 sidora/build_teacher_dataset_card.py --input teacher_pipeline_work/teacher_sft.jsonl --out teacher_pipeline_work/teacher_dataset_card.json --root . --check

# Stage 8: SiDoRA v2 training config from the dataset card (manifest omitted:
# the Stage 6 manifest repeats the unseen.jsonl basename once per pack and
# Stage 8 rejects duplicate unseen_files entries; see Stage 8 above)
python3 sidora/prepare_sidora_v2_config.py --dataset-card teacher_pipeline_work/teacher_dataset_card.json --out teacher_pipeline_work/sidora_v2_training_config.json
python3 sidora/prepare_sidora_v2_config.py --dataset-card teacher_pipeline_work/teacher_dataset_card.json --out teacher_pipeline_work/sidora_v2_training_config.json --check

# Stage 9: fail-closed end-to-end receipt over its own work directory
python3 evals/teacher_e2e_receipt.py --root . --work-dir teacher_pipeline_work_e2e --out teacher_pipeline_work_e2e/teacher_e2e_receipt.json

# Repository verification gates
python3 -m unittest discover -s tests
python3 tools/incodafab.py validate
```

Expected results, verified by executing this sequence on this tree: the Stage 2 build printed `TEACHER_CORPUS_V2_READY teacher_corpus_v2.jsonl trajectories=160 packs=28 leaked_blocked=1` and its `--check` passed; the Stage 1 build printed `TEACHER_CORPUS_READY teacher_corpus.jsonl trajectories=126`; Stages 3, 4, and 5 each exited `0`; Stage 6 printed `TEACHER_SFT_READY in=160 dropped=0 leaked=0 deduped=0 out=160`; Stage 7 printed `TEACHER_DATASET_CARD_READY ... records=160 packs=28` and its `--check` passed; Stage 8 printed `SIDORA_V2_CONFIG_READY sidora_v2_training_config.json records=160` with split counts train 144 and validation 16 at the defaults, and its `--check` passed; Stage 9 exited `0` with verdict `pass` (trajectories 160, sft_out 160), and its corpus and SFT files were byte-identical to the Stage 2 and Stage 6 outputs. Passing `--manifest teacher_pipeline_work/teacher_sft.jsonl.stats.json` to Stage 8 exits `1` on this tree for the duplicate-basename reason documented in Stage 8; that refusal is correct fail-closed behavior, not a defect to work around by editing the manifest.

Known boundary, stated once more because it changes what a green run proves: Stage 9 chains Stages 2, 5, 4, and 6 only. Dataset-card readiness is proven by Stage 7, and training-config readiness by Stage 8; neither is implied by a green Stage 9 receipt.
