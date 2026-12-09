# How to run the teacher-distillation pipeline for SiDoRA v2

Operator runbook for the full v2 flow: build the oracle-verified Ember plus InCoDa trajectory corpus, evaluate it, grade it, gate it, export the SFT training corpus, and verify the repository. The contract behind this runbook is `docs/TEACHER-DISTILLATION-SIDORA-V2.md`; the weight-space format is `sidora/SPEC.md`. Every flag below was read from the argparse definitions in the cited scripts. Re-check them at any time with the `--help` commands in Step 1.

Pipeline at a glance:

```text
<slug>/bench/dev.jsonl, <slug>/bench/unseen.jsonl
<slug>/EVAL-RECEIPT-dev.json, <slug>/EVAL-RECEIPT-unseen.json   (when evaluated)
        |
        v
sidora/build_teacher_corpus.py     build the v2 trajectory index
        |
        v
teacher_corpus.jsonl               7-field records, content-addressed by hash
        |
        +--> sidora/eval_teacher_corpus.py    determinism and leakage gate
        +--> evals/teacher_oracle_grader.py   3-way pass/fail/corrupt grader
        |
        v
sidora/build_sft_corpus.py         export the training corpus (never train on the v2 file)
sidora/train_and_eval_1v1.py       train and score (see its --help before use)
```

Two rules govern the whole runbook. First, fix failures in the source bench data or receipts and rebuild; never hand-edit a generated corpus or report. Second, the v2 file is an audit index covering both splits. Training data comes only from the v1 SFT builder, which admits dev rows with an oracle pass and fences them against sealed unseen prompts.

## Prerequisites

- Repository root as the working directory. All paths below are relative to it.
- Python 3 with the standard library only for the build, eval, grade, SFT export, unit-test, and validate steps. No network or GPU is needed for those steps.
- Pack directories at the repository root: top-level directories containing `manifest.json`, each with `bench/dev.jsonl` and `bench/unseen.jsonl` task records. Bench rows must be JSON objects with a non-empty string `id` and `prompt`.
- Optional but decisive for strict gates: `EVAL-RECEIPT-<split>.json` per pack and split, produced by real eval runs (Step 2).
- A writable scratch path for intermediate reports, for example `/tmp/teacher-grade.json`. The build writes through a sibling temporary file plus atomic replace, so a failed build never leaves partial output.

Confirm the live flag surface before scripting against it:

```bash
python3 sidora/build_teacher_corpus.py --help
python3 sidora/eval_teacher_corpus.py --help
python3 evals/teacher_oracle_grader.py --help
python3 sidora/build_sft_corpus.py --help
python3 tools/incodafab.py validate --help
```

Expected: each command exits `0` and lists the flags used below.

## Steps

### Step 1. Build the teacher corpus

```bash
python3 sidora/build_teacher_corpus.py
python3 sidora/build_teacher_corpus.py --check
```

Expected output: `TEACHER_CORPUS_READY teacher_corpus.jsonl trajectories=<n>` with exit `0`, then `TEACHER_CORPUS_CHECK_OK teacher_corpus.jsonl trajectories=<n>` with exit `0`.

The default output is `sidora/teacher_corpus.jsonl` under the repository root derived from the script location, never from the caller working directory. Exact flags defined by `argparse` in `sidora/build_teacher_corpus.py`:

| Flag | Default | Effect |
|---|---|---|
| `--root ROOT` | Repository root derived from the script location | Pack tree to scan. Must be an existing directory with at least one `*/manifest.json` pack. |
| `--out OUT`, `--out-dir OUT` | `sidora/teacher_corpus.jsonl` under the repository root | Output JSONL file path, or a directory (the default filename `teacher_corpus.jsonl` is appended). Both spellings set the same destination. |
| `--seed SEED` | `0` | Validated integer, accepted for interface parity only. No step uses randomness, so any seed produces byte-identical output (see Seed handling). |
| `--check` | off | Recompute the expected bytes and compare with the `--out` target without modifying it. Exit `1` on mismatch or missing output. |

To build into scratch space instead of the default location:

```bash
python3 sidora/build_teacher_corpus.py --out /tmp/teacher_corpus.jsonl
python3 sidora/build_teacher_corpus.py --out /tmp/teacher_corpus.jsonl --check
python3 sidora/build_teacher_corpus.py --out /tmp/teacher_corpus.jsonl --seed 42 --check
```

Expected: the `--seed 42 --check` run still exits `0`, because the seed never changes ordering or content.

Each output row is one canonical JSON object per line with exactly seven fields: `id`, `pack`, `split` (`dev` or `unseen`), `prompt`, `oracle_outcome`, `source_hash`, and `trajectory_hash`. `source_hash` is the SHA-256 of the canonical JSON of the original bench record. `trajectory_hash` is the SHA-256 of the canonical JSON of the trajectory row with the `trajectory_hash` field removed. Rows are sorted by `(pack, split, id)`. `oracle_outcome` is `passed` or `failed` from the matching receipt result, `infra_error` when the result flags `infra_error: true`, and `unverified` when no receipt or no matching result exists.

### Step 2. Produce or refresh receipts when outcomes are missing

Skip this step when every pack already has current `EVAL-RECEIPT-dev.json` and `EVAL-RECEIPT-unseen.json` files. Run it when the built corpus contains `unverified` or stale outcomes and you need strict gates to pass. Flags verified via `python3 tools/incodafab.py eval --help`:

```bash
python3 tools/incodafab.py eval --slug <pack-slug> --split dev
python3 tools/incodafab.py eval --slug <pack-slug> --split unseen
```

`--slug SLUG` is required; `--split` accepts only `dev` or `unseen`. Other defined flags are `--root`, `--limit`, `--k`, and `--reasoning {high,xhigh,max}`; consult `--help` before using them. After any receipt change, rebuild the corpus (Step 1) so `oracle_outcome` and `trajectory_hash` reflect the new verdicts. Never hand-edit verdicts in a receipt.

### Step 3. Evaluate the corpus

```bash
python3 sidora/eval_teacher_corpus.py --input sidora/teacher_corpus.jsonl
python3 sidora/eval_teacher_corpus.py --input sidora/teacher_corpus.jsonl --strict --out /tmp/teacher-eval.json
```

Exact flags defined in `sidora/eval_teacher_corpus.py`: `--input PATH` (repeatable; omit it and the report carries a `missing_input` error and the command exits `1`), `--out PATH` (write the JSON report to a file instead of stdout), and `--strict` (additionally reject unknown split names, unrecognized oracle outcomes, and hashes that are not lowercase 64-character hex digests).

Exit contract: `0` only when the report `ok` flag is true (no errors, no hash mismatches, no cross-split leakage, no duplicate ids); `1` otherwise. The report is deterministic sorted-key JSON with no timestamps and only input basenames: `counts` (`total_rows`, `valid_rows`, `passed_rows`, `duplicate_id_count`, `duplicate_row_count`, `hash_mismatch_count`), `per_pack` and `per_split` buckets, `cross_split_leakage` detail (`ids`, `prompt_hashes`, `source_hashes`, `count`), `duplicate_ids`, `hash_mismatches`, and sorted `errors` entries (`code`, `file`, `line`, `id`, `message`).

Practical consequence: a corpus built from packs without receipts contains `unverified` rows. A non-strict run still fails on structural, hash, duplicate, and cross-split problems, but only a strict run requires every outcome to be recognized; that run is green only with receipt coverage for every row.

### Step 4. Grade the corpus with the oracle grader

```bash
python3 evals/teacher_oracle_grader.py --input sidora/teacher_corpus.jsonl
python3 evals/teacher_oracle_grader.py --input sidora/teacher_corpus.jsonl --strict --out /tmp/teacher-grade.json
```

Exact flags defined in `evals/teacher_oracle_grader.py`: `--input PATH` (repeatable and required; argparse exits `2` without it), `--out PATH` (write the JSON report to a file instead of stdout), and `--strict` (exit `1` when any `fail` or `corrupt` record exists).

The grader classifies every record three ways, with `corrupt` always outranking `fail`:

- `pass`: all required fields present and well typed, prompt non-empty, recomputed `trajectory_hash` matches, and `oracle_outcome` is a recognized pass consistent with every other oracle-bearing field on the record.
- `fail`: structurally sound and hash-consistent, but the oracle outcome is a failure or oracle-bearing fields disagree.
- `corrupt`: a required field is missing or mistyped, a hash field is malformed, the `trajectory_hash` does not match recomputation, or the outcome is unrecognized.

Exit contract: without `--strict` the command exits `0` after emitting the report even when `fail` or `corrupt` records exist (verdicts are data, not exit status). With `--strict` it exits `1` when any `fail` or `corrupt` record exists. A missing, unreadable, or non-UTF-8 input, or an `--out` path that is an existing directory, is a CLI error: exit `2` and no output file is created. Malformed JSONL lines are data, not CLI errors; each becomes a `corrupt` record. Each non-pass record carries a primary `reason_code` plus a `reasons` list; hashes appear as `expected_trajectory_hash` and `actual_trajectory_hash`.

Note the interaction with Step 1 outcomes: builder values `passed` and `failed` are recognized by the grader, while `unverified` and `infra_error` are not recognized pass/fail values and classify as `corrupt` with reason `unrecognized_oracle_outcome`. A strict grading run therefore also requires evaluated packs, just as strict evaluation does.

### Step 5. Gate determinism and leakage before anything downstream

These checks turn the guarantees below into receipts. Run them after Steps 1, 3, and 4:

```bash
python3 sidora/build_teacher_corpus.py --out /tmp/teacher-a.jsonl
python3 sidora/build_teacher_corpus.py --out /tmp/teacher-b.jsonl
diff /tmp/teacher-a.jsonl /tmp/teacher-b.jsonl && echo BYTE_IDENTICAL
python3 sidora/build_teacher_corpus.py --out /tmp/teacher-a.jsonl --check
sha256sum /tmp/teacher-a.jsonl
```

Expected: no `diff` output, `BYTE_IDENTICAL` printed, `--check` prints `TEACHER_CORPUS_CHECK_OK ... trajectories=<n>`, and the SHA-256 is stable across reruns. The builder already enforces the per-pack leakage fence at build time (Step 1 refuses exit `1` on duplicates), and the evaluator enforces the cross-split gate in Step 3. Treat any leakage failure as a source-data defect: fix the bench files, rebuild, and re-evaluate. Never edit the corpus to remove a row.

### Step 6. Export the SFT training corpus

```bash
python3 sidora/build_sft_corpus.py
```

Expected: exit `0` and a populated corpus directory. Flags defined in `sidora/build_sft_corpus.py`: `--root ROOT` (default: repository root derived from the script location), `--out-dir OUT_DIR` (default: `sidora/corpus` under the repository root), `--seed SEED` (default `0`; ordering is sorted and never uses randomness, and the seed is recorded in the corpus manifest), and `--generated-at GENERATED_AT` (ISO 8601 manifest timestamp; defaults to `SOURCE_DATE_EPOCH` or a fixed epoch for byte-identical reruns). To export into scratch space, pass an explicit `--out-dir`, for example `--out-dir /tmp/sidora-corpus`.

This export is the only training input. It contains dev-only, oracle-passing rows and refuses prompts that match or near-match sealed unseen prompts (trigram Jaccard similarity at or above `0.70`, counted as blocked leakage). The v2 file from Step 1 deliberately contains unseen-split trajectories for audit, so training on it directly would leak the sealed split.

### Step 7. Train and score, when training is in scope

Training itself is out of scope for the corpus gates in this runbook, but the entry point is `sidora/train_and_eval_1v1.py`. Confirm its current surface before running it:

```bash
python3 sidora/train_and_eval_1v1.py --help
python3 sidora/train_and_eval_1v1.py --scoreboard-only
```

`--scoreboard-only` aggregates existing receipts CPU-side without GPU training. All other flags (including `--root`, `--corpus-dir`, `--slugs`, and `--seed`, default `0`) must be read from `--help` output at run time; do not script against remembered defaults. The trainer consumes the Step 6 export, not the v2 index.

### Step 8. Run the repository verification gates

```bash
python3 -m unittest discover -s tests
python3 -m unittest discover -s tests -p 'test_teacher_corpus_builder.py'
python3 tools/incodafab.py validate --root . --check-catalog --min-packs 28
```

Expected: the unittest discovery run ends with `OK` and exit `0`; the scoped builder run likewise exits `0`; `validate` exits `0` and prints a validated pack count line. The `validate` flags are `--root ROOT`, `--fix-hashes`, `--check-catalog`, and `--min-packs MIN_PACKS`. The command above deliberately omits `--fix-hashes`: it checks the catalog without modifying files. Run `--fix-hashes` only as a deliberate repair action, then rerun validate.

## Determinism and leakage guarantees

Determinism contract, shared by the builder, evaluator, and grader:

1. Canonical JSON everywhere: `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))`, LF-terminated lines, sorted report keys. Key order in source files cannot change output bytes.
2. Sorted consumption and emission: packs are discovered in sorted order with the same skip rules as `tools/incodafab.py` (top-level `manifest.json` directories only, case-insensitive skip list, dot directories and escaping symlinks excluded, no hardcoded pack count); splits iterate as `dev`, then `unseen`; output rows sort by `(pack, split, id)`.
3. Hash identity: `source_hash` binds each trajectory to its exact bench record and `trajectory_hash` binds the trajectory to itself. Any input byte change changes a hash or fails recomputation; row reordering changes neither.
4. No timestamps and no absolute paths in records or reports (input basenames only), so identical inputs produce byte-identical outputs regardless of file order, filesystem order, or `PYTHONHASHSEED`. The single timestamped artifact in the wider pipeline is the SFT corpus manifest, fixed by `--generated-at`, then `SOURCE_DATE_EPOCH`, then a fixed epoch.
5. Atomic writes: payload bytes render fully in memory, stage to a sibling temporary file, then replace the target. A failed run leaves no partial output.

Leakage is enforced in three layers:

1. Builder fence (per pack, fail-nonzero): a duplicate `id`, a duplicate normalized prompt (trimmed, whitespace-collapsed, casefolded), or a duplicate `trajectory_hash` within one pack, across splits or within a split, fails the build. Scope is per pack because ids legitimately repeat across packs.
2. Evaluator gate (cross-split, fail-nonzero): the same `id`, `source_hash`, or normalized prompt hash under more than one split is reported as `cross_split_leakage`; duplicate ids anywhere also fail the report.
3. Training fence (dev versus sealed unseen): the SFT exporter hashes normalized unseen prompts and refuses training rows with an identical hash or trigram Jaccard similarity at or above `0.70`.

A present but malformed receipt fails the build instead of being silently ignored; a missing receipt simply yields `unverified` outcomes. When several receipt results share an id, the first in `(trial, canonical row)` order wins, so file order never decides an outcome.

## Seed handling

- `sidora/build_teacher_corpus.py --seed` (default `0`): validated as an integer and otherwise inert. No step uses randomness, so every seed value yields byte-identical output. Use a non-default seed only to prove this property with `--check`.
- `sidora/eval_teacher_corpus.py` and `evals/teacher_oracle_grader.py`: no seed flag exists. Both are pure functions of their input files.
- `sidora/build_sft_corpus.py --seed` (default `0`): ordering is sorted and never uses randomness; the value is recorded in the corpus manifest for provenance.
- `sidora/train_and_eval_1v1.py --seed` (default `0`): this seed is functional. Per `--help`, it drives adapter initialization, dropout, and the stdlib RNG, and is the only randomness source because ordering is sorted and generation is greedy. Record the training seed in any run receipt.

## Verification

Run from the repository root:

```bash
python3 sidora/build_teacher_corpus.py --help
python3 sidora/eval_teacher_corpus.py --help
python3 evals/teacher_oracle_grader.py --help
python3 sidora/build_sft_corpus.py --help
python3 sidora/build_teacher_corpus.py --check
python3 sidora/eval_teacher_corpus.py --input sidora/teacher_corpus.jsonl
python3 evals/teacher_oracle_grader.py --input sidora/teacher_corpus.jsonl
python3 -m unittest discover -s tests -p 'test_teacher_corpus_builder.py'
python3 -m unittest discover -s tests
python3 tools/incodafab.py validate --root . --check-catalog --min-packs 28
```

Expected results: every `--help` exits `0`; `--check` prints `TEACHER_CORPUS_CHECK_OK`; the non-strict evaluator and grader emit reports (grader exits `0` in non-strict mode even when `fail` or `corrupt` records exist, so read its counts); both unittest runs end with `OK` and exit `0`; `validate` exits `0`. The behavioral tests behind these gates are `tests/test_teacher_corpus_builder.py`, `tests/test_teacher_corpus_eval.py`, and `tests/test_teacher_oracle_grader.py`.

## Common issues

Builder failures print `error: ...` to stderr, exit `1`, and write nothing.

| Symptom | Cause | Recovery |
|---|---|---|
| `error: --root must be an existing directory containing pack manifests (*/manifest.json)` | `--root` path missing or not a directory | Point `--root` at the repository root (or omit it to use the script-derived default). |
| `error: --root contains no pack manifests (*/manifest.json); refusing to emit an empty corpus` | No top-level `manifest.json` pack directories under `--root` | Check the root path and that packs are direct children containing `manifest.json`. |
| `error: no bench records found under --root; refusing to emit an empty corpus` | Packs exist but every `bench/dev.jsonl` and `bench/unseen.jsonl` is missing or empty | Restore bench files in the pack directories, then rebuild. |
| `error: leakage: duplicate id '...' in pack '...'` | Same task id twice in one pack, including across splits | Rename or drop the duplicate bench record in the source pack. Ids may repeat across different packs only. |
| `error: leakage: duplicate prompt in pack '...'` | Same normalized prompt twice in one pack, including a dev prompt copied into `unseen.jsonl` | Remove or rewrite the copied bench row at the source; never edit the corpus. |
| `error: leakage: duplicate trajectory_hash ...` | Two trajectories with identical content | Find the named rows in the message, fix the duplicated source record, rebuild. |
| `error: manifest slug '...' does not match pack directory '...'` | `manifest.json` slug disagrees with its directory name | Correct the manifest slug or rename the directory so they match. |
| `malformed JSONL at ...`, `expected a non-empty string id/prompt at ...`, oracle field type errors | A bench row is not a JSON object, or `id`/`prompt` is blank, or present `oracle_kind`/`oracle_spec` has the wrong type | Fix the cited line in the bench file; every non-blank line must be an object with non-empty string `id` and `prompt`. |
| `malformed JSON at ...EVAL-RECEIPT-...`, `expected boolean 'passed' or 'pass' verdict`, `expected boolean 'infra_error'`, `expected list field 'adapted.results'` | Present receipt is structurally invalid | Regenerate the receipt from a real eval run (Step 2); never hand-edit verdicts. |
| `error: --check failed: output file does not exist` | `--check` ran before any successful build to that `--out` | Build once without `--check`, then re-check. |
| `error: --check failed: output does not match recomputed corpus` | An input changed since the output was built, or the output was edited | Inspect the source change, rebuild without `--check`, and re-run `--check`. |
| Evaluator exits `1` with `missing_input` | No `--input` was given | Pass `--input sidora/teacher_corpus.jsonl` (repeatable for multiple files). |
| Evaluator exits `1` with `empty_corpus` | Input files contain no rows | Rebuild the corpus (Step 1) and confirm the `--input` path. |
| Evaluator report has non-empty `hash_mismatches` | A row was edited after hashing | Rebuild from source; never patch hashes by hand. |
| Evaluator exits `1` with `cross_split_leakage` | Same `id`, `source_hash`, or prompt hash under two splits | Locate the shared key in `cross_split_leakage` (`ids`, `prompt_hashes`, `source_hashes`), fix the source bench data, rebuild, re-evaluate. |
| Evaluator `--strict` exits `1` on `unverified` or `infra_error` rows (detail code `unrecognized_oracle_outcome`) | Pack has no receipt coverage, or the oracle reported an infrastructure error | Run Step 2 for that pack and split, rebuild, then re-evaluate strictly. |
| Grader exits `2` immediately | Missing required `--input`, unreadable or non-UTF-8 input, or `--out` names an existing directory | Supply at least one readable UTF-8 `--input` file and a file path (not a directory) for `--out`. |
| Grader `--strict` exits `1` with `corrupt` records (`hash_mismatch`, `invalid_hash_format:trajectory_hash`, `missing_field:<field>`, `empty_prompt`, `unrecognized_oracle_outcome`) | Tampered, malformed, or unevaluated records | Rebuild from source after fixing inputs or receipts; corrupt records are tamper evidence, never patch them in place. |
| Grader `--strict` exits `1` with `fail` records | Oracle outcome is a failure, or oracle-bearing fields disagree | Re-run the teacher trajectory for that task via Step 2 and rebuild; a claimed pass without oracle agreement is not evidence. |
| Rerun `diff` is non-empty | An input changed, or output was hand-edited | Compare hashes with `sha256sum`; rebuild and confirm `--check` passes. Deterministic inputs cannot produce differing outputs. |
| `validate` exits nonzero after corpus work | Pack or catalog drift unrelated to the corpus build, or fewer than the required packs | Read the validate output, repair pack data or the catalog (deliberate `--fix-hashes` run if hashes are stale), then rerun the exact validate command from Step 8. |

## Pre-training acceptance checklist

Do not start SiDoRA training until every box is checked:

- [ ] `python3 sidora/build_teacher_corpus.py --check` exits `0` against the exact corpus file that was evaluated and graded.
- [ ] Two independent builds to different `--out` paths are byte-identical (`diff` empty, same `sha256sum`).
- [ ] `python3 sidora/eval_teacher_corpus.py --input sidora/teacher_corpus.jsonl` exits `0` with report `ok` true, zero `hash_mismatches`, empty `duplicate_ids`, and `cross_split_leakage` count `0`.
- [ ] Strict evaluation was considered explicitly: either `--strict` exits `0`, or every strict rejection is a known `unverified` row with a scheduled receipt run (Step 2), recorded before proceeding.
- [ ] The grader report was read, not just its exit code: zero `corrupt` records, and every `fail` record has a named owner task. For a distillation-ready corpus, the `--strict` grader run exits `0`.
- [ ] No corpus or receipt file was hand-edited at any point; all fixes landed in bench files or regenerated receipts, followed by a rebuild.
- [ ] Leakage failures, if any occurred, were resolved in source bench data (builder fence and evaluator gate both green), never by editing generated output.
- [ ] The SFT corpus was exported with `sidora/build_sft_corpus.py` after the v2 gates passed, and training will consume that export only (dev-only, oracle-passing, unseen-fenced), never `teacher_corpus.jsonl` directly.
- [ ] Seeds are recorded: builder and SFT seeds noted for provenance, and the training seed for `sidora/train_and_eval_1v1.py` chosen and recorded (default `0`).
- [ ] `python3 -m unittest discover -s tests` exits `0` and ends with `OK`.
- [ ] `python3 tools/incodafab.py validate --root . --check-catalog --min-packs 28` exits `0`.
- [ ] The run receipt records: corpus `trajectories=<n>` count, corpus SHA-256, evaluator and grader strict-mode results, SFT export location, and the exact gate commands with exit codes.
