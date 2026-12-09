# Teacher Distillation for SiDoRA v2

Reference contract for the SiDoRA v2 teacher-distillation corpus: the trajectory schema, the three tools that build, evaluate, and grade it, and the determinism and leakage guarantees every artifact must satisfy. SiDoRA (`mogos.sidora/1`, see `sidora/SPEC.md`) is the weight-space twin of an InCoDa pack; teacher distillation records, per bench task, what the teacher (Ember running with the pack InCoDa, the same configuration `tools/incodafab.py eval` scores) was asked and whether the mechanical oracle passed it. The v1 path (`sidora/build_sft_corpus.py`) remains the training-corpus builder; v2 adds a content-addressed trajectory index over both bench splits so corpus membership is auditable by hash.

## Pipeline at a glance

```text
<slug>/bench/dev.jsonl + <slug>/bench/unseen.jsonl   (task prompts)
<slug>/EVAL-RECEIPT-dev.json + EVAL-RECEIPT-unseen.json (adapted verdicts, when present)
        |
        v
sidora/build_teacher_corpus.py          (build: hash every record, fence leakage, write JSONL)
        |
        v
sidora/teacher_corpus.jsonl             (default output; --out may name a file or a directory)
        |
        +--> sidora/eval_teacher_corpus.py  (independent determinism and leakage gate)
        +--> evals/teacher_oracle_grader.py (3-way pass/fail/corrupt discriminative grader)
        |
        v
sidora/build_sft_corpus.py              (training rows: dev-only, oracle-passing, fence-checked)
sidora/train_and_eval_1v1.py            (SiDoRA training on the SFT corpus, sealed unseen eval)
```

Two fences, two jobs. The v2 builder is an index and integrity gate: it emits one trajectory per bench record in both splits, each content-addressed by `source_hash` and `trajectory_hash`, and fails nonzero on any leakage-class duplicate (below). Training still flows only through the v1 SFT builder, which admits dev tasks with an explicit oracle pass and refuses any prompt matching or near-matching a sealed unseen prompt. Never train on the v2 file directly: it deliberately contains unseen-split trajectories for audit, which is exactly what training must exclude.

## Corpus trajectory schema (7 fields, closed)

One JSON object per line (JSONL), UTF-8, LF-terminated, serialized as canonical JSON (sorted keys, tight separators, no timestamps). The builder emits exactly these seven fields; there is no `schema` field and no other key. The evaluator and grader require all seven fields present with the right types, and recompute `trajectory_hash` over the whole row minus that field, so any extra field a record might carry still participates in its hash.

| Field | Type | Meaning and constraints |
|---|---|---|
| `id` | string | Bench record `id`, non-empty. Ids are scoped to their pack: real packs legitimately reuse ids such as `dev-01` across packs, so uniqueness is per `(pack, id)`, not global. |
| `pack` | string | Pack slug; the pack directory name, validated against `manifest.json` when the manifest carries a `slug`. |
| `split` | string | Bench split the record came from: `dev` or `unseen` (the builder iterates `SPLITS = ("dev", "unseen")`). The evaluator in `--strict` mode recognizes a wider split vocabulary (`train`, `test`, `heldout`, `validation`, and similar) and rejects unknown splits. |
| `prompt` | string | Bench task prompt, verbatim, non-empty. |
| `oracle_outcome` | string | Oracle verdict for this `(pack, split, id)` from `EVAL-RECEIPT-<split>.json` adapted results: `passed` or `failed` from the boolean `passed`/`pass` verdict, `infra_error` when the result flags `infra_error: true`, and `unverified` when no receipt or no matching result exists. When several results share an id, the first in `(trial, canonical row)` order wins. |
| `source_hash` | string | Lowercase hex SHA-256 (64 chars) of the canonical JSON of the original bench record (the full `dev.jsonl`/`unseen.jsonl` row, including fields the trajectory does not carry, such as `oracle_kind` or `oracle_spec`). |
| `trajectory_hash` | string | Lowercase hex SHA-256 (64 chars) of the canonical JSON of the trajectory core, that is, the record without the `trajectory_hash` field itself. The grader and evaluator recompute it the same way (whole row minus `trajectory_hash`) and flag any mismatch. |

Source bench records are validated before hashing: each non-blank line must be a JSON object with a non-empty string `id` and `prompt`; `oracle_kind`, when present, must be a non-empty string, and `oracle_spec`, when present, must be an object. A present but malformed receipt (non-object, non-list `adapted.results`, non-boolean verdict or `infra_error`) fails the build instead of being silently ignored; a missing receipt simply yields `unverified` outcomes.

### Synthetic example record

Invented fixture data only; no bench prompt or response appears here. Both hashes below were computed from the fixture record exactly as shown (`source_hash` over the canonical bench row `{"id": "synth-dev-01", "prompt": "Sort the harbor crates by color name, then size, and list the order."}`, `trajectory_hash` over the canonical six-field core):

```json
{"id":"synth-dev-01","oracle_outcome":"passed","pack":"synthetic-harbor-pack","prompt":"Sort the harbor crates by color name, then size, and list the order.","source_hash":"8f0407c2ed530169ed51738fa50dc335fd22921613dfed676b2e03267da18497","split":"dev","trajectory_hash":"c68dd76bb33a9f4993b0e11361e658dbcae70b0a4af3619f933c0a3553a3ad1f"}
```

Verify both hashes yourself (run from the repository root):

```bash
python3 - <<'PY'
import hashlib, json
def canon(o):
    return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()
record = json.loads("""{"id":"synth-dev-01","oracle_outcome":"passed","pack":"synthetic-harbor-pack","prompt":"Sort the harbor crates by color name, then size, and list the order.","source_hash":"8f0407c2ed530169ed51738fa50dc335fd22921613dfed676b2e03267da18497","split":"dev","trajectory_hash":"c68dd76bb33a9f4993b0e11361e658dbcae70b0a4af3619f933c0a3553a3ad1f"}""")
bench = {"id": record["id"], "prompt": record["prompt"]}
record_hash = record.pop("trajectory_hash")
print("MATCH" if sha(canon(bench)) == record["source_hash"] and sha(canon(record)) == record_hash else "DIFF")
PY
```

Expected output: `MATCH`.

## Build command: `sidora/build_teacher_corpus.py`

Discovers packs under `--root` with the same rules as `tools/incodafab.py` (top-level directories containing `manifest.json`, case-insensitive skip list, dot directories and escaping symlinks excluded; no pack count is hardcoded). Defaults derive from the script location, never the caller working directory; errors print `error: ...` to stderr and exit `1`. Confirm the live flag surface before scripting against it:

```bash
python3 sidora/build_teacher_corpus.py --help
```

| Flag | Default | Effect |
|---|---|---|
| `--root` | Repository root derived from the script location | Pack tree to scan. Must be an existing directory with at least one manifest-bearing pack. |
| `--out` / `--out-dir` | `<repo root>/sidora/teacher_corpus.jsonl` | Output JSONL file path, or a directory (the default filename is appended). |
| `--seed` | `0` | Validated (booleans rejected) and accepted for parity with the SFT builder; no step uses randomness, so the seed never changes ordering or content. |
| `--check` | off | Recompute the expected bytes and compare with `--out` without modifying it; exit nonzero on mismatch or missing output. |

Canonical invocations:

```bash
# Build the real corpus to the default location (sidora/teacher_corpus.jsonl):
python3 sidora/build_teacher_corpus.py

# Build to a scratch file, then verify a rerun would be byte-identical:
python3 sidora/build_teacher_corpus.py --out /tmp/teacher_corpus.jsonl
python3 sidora/build_teacher_corpus.py --out /tmp/teacher_corpus.jsonl --check
```

Success prints one line, `TEACHER_CORPUS_READY <file> trajectories=<n>`, and exits `0`; `--check` success prints `TEACHER_CORPUS_CHECK_OK <file> trajectories=<n>`. Refusals (exit `1`, nothing written): missing root, no packs, no trajectories, malformed bench or receipt input, or any leakage duplicate (next sections). Writes go through a sibling temp file plus atomic replace after all payload bytes render in memory, so a failed run leaves no partial output.

## Eval command: `sidora/eval_teacher_corpus.py`

The evaluator is the independent gate. It re-reads the corpus file(s), recomputes every `trajectory_hash`, checks required fields and types, and indexes `id`, `source_hash`, and normalized prompt hash across splits to detect leakage-class collisions (below). It prints a deterministic JSON report (sorted keys) to stdout, or to `--out`.

```bash
python3 sidora/eval_teacher_corpus.py --help
python3 sidora/eval_teacher_corpus.py --input sidora/teacher_corpus.jsonl
python3 sidora/eval_teacher_corpus.py --input sidora/teacher_corpus.jsonl --strict
```

Flags: `--input PATH` is repeatable (omit it and the report carries a `missing_input` error); `--out PATH` writes the report to a file instead of stdout; `--strict` additionally rejects unknown splits, unrecognized oracle outcomes (including `unverified` and `infra_error`), and non-hex64 hash fields. Exit contract: `0` only when the report is `ok` (no errors, no hash mismatches, no cross-split leakage, no duplicate ids); `1` otherwise, including when no `--input` is given. Note the practical consequence: a corpus built from packs without receipts contains `unverified` rows, so a green strict run requires evaluated packs; a non-strict run still fails on structural, hash, duplicate, and cross-split problems.

Report shape: `counts` (`total_rows`, `valid_rows`, `passed_rows`, `duplicate_id_count`, `duplicate_row_count`, `hash_mismatch_count`), `per_pack` and `per_split` buckets with `count`, `passed`, and `pass_rate`, `cross_split_leakage` detail (`ids`, `prompt_hashes`, `source_hashes`, `count`), `duplicate_ids`, `hash_mismatches`, sorted `errors` (`code`, `file`, `line`, `id`, `message`), and the top-level `ok` flag.

## Grade command: `evals/teacher_oracle_grader.py`

The grader is a discriminative 3-way classifier over trajectory records. It does not re-execute tasks; it adjudicates the recorded oracle evidence: every required field present and well typed, prompt non-empty, `trajectory_hash` recomputed and matched, `oracle_outcome` a recognized pass/fail value, and every other oracle-bearing field on the record (aliases such as `expected_outcome`, `oracle_passed`, `outcome`, `oracle_rc`) consistent with it. Verdicts:

- `pass`: structurally sound, hash-consistent, and the oracle outcome is a recognized pass consistent with all oracle-bearing fields.
- `fail`: structurally sound and hash-consistent, but the oracle says the trajectory failed or oracle-bearing fields disagree.
- `corrupt`: a required field is missing or malformed, a hash field is not hex64, the `trajectory_hash` does not match recomputation, or the outcome is unrecognized. Corrupt always outranks fail, so a tampered record can never hide behind an oracle verdict.

Each non-pass record carries a stable `reason_code` primary reason plus a `reasons` list. The report holds sorted counts by pack, split, and verdict, a deterministically sorted per-record verdict list, and the `ok` flag. Exit contract: without `--strict` the CLI exits `0` after emitting the report even when fail or corrupt records exist (scores are data, not exit status); with `--strict` it exits `1` when any fail or corrupt record exists; a missing, unreadable, or non-UTF-8 input, or an `--out` path that is a directory, exits `2` without creating output.

```bash
python3 evals/teacher_oracle_grader.py --help
python3 evals/teacher_oracle_grader.py --input sidora/teacher_corpus.jsonl
python3 evals/teacher_oracle_grader.py --input sidora/teacher_corpus.jsonl --strict --out /tmp/teacher-grade.json
```

`--input PATH` is repeatable and required (argparse rejects a run without it, exit `2`). Extra fields beyond the seven are allowed by the grader and the evaluator and participate in the hash; common aliases (`slug` for `pack`, `task_id` for `id`) are accepted on read, but the builder's canonical names are the contract.

## Determinism contract

Repeated runs on identical inputs produce byte-identical output trees, regardless of input file order, filesystem order, row reordering, key reordering, or `PYTHONHASHSEED`. The mechanisms, shared across all three tools and inherited from `sidora/build_sft_corpus.py`:

1. **Canonical JSON:** every record serializes with `json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))`, LF-terminated. Reports use sorted keys with `indent=2` plus a trailing newline.
2. **Sorted consumption and emission:** packs are discovered in sorted order; splits iterate as `("dev", "unseen")`; output rows sort by `(pack, split, id)`. Receipt results resolve id collisions by `(id, trial, canonical row)`, first wins, so file order never decides outcomes.
3. **SHA-256 identity:** `source_hash` binds a trajectory to its exact bench record, and `trajectory_hash` binds the trajectory core to itself. Drift in any input byte (prompt edit, verdict flip, row reorder is not drift) changes a hash or fails a recomputation check; there is no silent acceptance.
4. **No timestamps:** no wall-clock value enters any record or report. The one timestamped artifact in the wider pipeline is the v1 corpus manifest, and even there the value is fixed by precedence: explicit `--generated-at`, then `SOURCE_DATE_EPOCH`, then the fixed epoch `1970-01-01T00:00:00+00:00`. The `--seed` is validated (booleans rejected) and otherwise inert because no step uses randomness.
5. **Atomic, all-or-nothing writes:** payload bytes render fully in memory, stage to a sibling temp file, then replace the target, so a failed run leaves no partial corpus and readers never observe a torn file.

Check determinism directly:

```bash
python3 sidora/build_teacher_corpus.py --out /tmp/teacher-a.jsonl
python3 sidora/build_teacher_corpus.py --out /tmp/teacher-b.jsonl
diff /tmp/teacher-a.jsonl /tmp/teacher-b.jsonl && echo BYTE_IDENTICAL
python3 sidora/build_teacher_corpus.py --out /tmp/teacher-a.jsonl --check
sha256sum /tmp/teacher-a.jsonl
```

Expected: no diff output, `BYTE_IDENTICAL` printed, `--check` prints `TEACHER_CORPUS_CHECK_OK`, and the hash is stable across reruns.

## Leakage contract

Leakage is a hard fence at build time and a hard gate at eval time. Three layers:

1. **Builder fence (within pack, fail-nonzero):** after building every trajectory, the builder checks per pack, across both splits and within each split, for a duplicate `id`, a duplicate normalized prompt (lowercased via `casefold`, whitespace collapsed), or a duplicate `trajectory_hash`. Any hit raises `leakage: duplicate ...` and the build exits `1` writing nothing. Because ids and prompts are compared across splits inside a pack, a dev task copied into `unseen.jsonl` (or the reverse) fails the build even before training is considered. Scope is deliberately per pack: ids legitimately repeat across packs, and prompt-hash uniqueness across packs is the evaluator's and grader's concern (below), plus the v1 SFT fence at training time.
2. **Evaluator gate (cross-split, fail-nonzero):** `sidora/eval_teacher_corpus.py` indexes every row's `id`, `source_hash`, and normalized prompt hash (`prompt_hash`: SHA-256 of the lowercased, whitespace-collapsed prompt). Any key that appears under more than one split is reported as `cross_split_leakage` with its constituent ids, prompt hashes, and source hashes. Duplicate ids anywhere in the input are also errors. The report's `ok` flag (and CLI exit `1`) requires zero leakage keys and zero duplicate ids.
3. **Training fence (dev versus sealed unseen, from v1):** `sidora/build_sft_corpus.py` normalizes every prompt in a pack's `bench/unseen.jsonl`, hashes it with SHA-256, and refuses any training row whose prompt hashes identically or whose trigram Jaccard similarity against an unseen prompt is at least `0.70`, counting refusals as `leaked_blocked`. This near-duplicate fence exists only on the training path; the v2 index records exact duplicates, while v1 additionally blocks fuzzy copies. Repository tests back all three layers: `tests/test_leakage_fencing.py` asserts no raw unseen line appears verbatim in a compiled pack and no workspace path leaks into committed artifacts, and `tests/test_sidora_determinism.py` asserts shuffled, duplicated fixtures rebuild byte-identically.

Practical reading of the three layers: a build that exits `1` on leakage is working as designed; fix the source bench files (never edit the corpus by hand), rebuild, and re-evaluate. A corpus can build cleanly and still fail the evaluator (for example `unverified` rows under `--strict`, or a prompt reused across splits in a hand-assembled file), which is why promotion requires build, eval, and grade to pass in that order.

## How the corpus feeds SiDoRA training

The v2 trajectory file is the audit index, not the training set. Training consumes the v1 SFT corpus that `sidora/build_sft_corpus.py` builds from the same packs: layer-derived rule rows plus oracle-passing dev trajectories, each a chat row (`slug`, `source`, `messages`) with dev-only provenance and the `0.70` trigram fence against sealed unseen prompts. `sidora/train_and_eval_1v1.py` trains per slug with prompt tokens masked to `-100` (assistant completions carry the loss), then scores base versus adapted 1:1 on `bench/unseen.jsonl` through the shared oracle, `tools/incodafab.py:run_oracle`. The v2 record supports that loop three ways: `source_hash` proves which exact bench row a training row came from, `oracle_outcome` shows which tasks have verified teacher passes to distill, and `trajectory_hash` makes any post-hoc corpus edit detectable by the evaluator and grader before training ever starts. `sidora/train_and_eval_1v1.py --scoreboard-only` aggregates receipts CPU-side without GPU training.

## Failure modes and recovery

| Symptom | Cause | Recovery |
|---|---|---|
| Builder exits `1`, `leakage: duplicate prompt` | Same normalized prompt twice in one pack (including across dev/unseen) | Remove or rewrite the copied bench row in its source pack; rebuild. Never hand-edit the corpus. |
| Builder exits `1`, `leakage: duplicate id` | Repeated task id inside one pack | Rename or drop the duplicate bench record; ids may repeat across packs only. |
| Builder exits `1` on a receipt | Malformed receipt, non-boolean verdict or `infra_error`, entry without a string id | Regenerate `EVAL-RECEIPT-<split>.json` from a real eval run (`python3 tools/incodafab.py eval --slug <slug> --split <split>`); never hand-edit verdicts. |
| Builder exits `1`, `--root` or no packs | Missing root, or root with no `*/manifest.json` | Point `--root` at the repository root; no output is written. |
| `--check` exits `1` | Existing output differs from the recomputed corpus, or the file is missing | Rebuild without `--check`, then inspect the diff; a mismatch means an input changed since the file was produced. |
| Evaluator exits `1`, `cross_split_leakage` | Same `id`, `source_hash`, or prompt hash under two splits | Find the shared key in the report, fix the source bench data, rebuild, re-evaluate. |
| Evaluator exits `1` under `--strict` on `unverified` | Pack has no receipt coverage for that task | Run the pack eval to produce receipts, rebuild, then re-evaluate strictly. |
| Grader `--strict` exits `1` with `corrupt` records | Missing or mistyped field, non-hex64 hash, or `trajectory_hash` mismatch | Rebuild from source; corrupt records are tamper evidence, never patch them in place. |
| Grader `--strict` exits `1` with `fail` records | Oracle outcome is a failure or oracle-bearing fields disagree | Re-run the teacher trajectory for that task and rebuild; a claimed pass without oracle agreement is not evidence. |
| Rerun diff is non-empty | A timestamp, absolute path, or unsorted input entered output | Compare against this contract: canonical JSON, sorted keys, no timestamps, sorted `(pack, split, id)` emission. |

## Verification

All commands run from the repository root; standard library only, no network or GPU needed for the gates:

```bash
python3 sidora/build_teacher_corpus.py --help
python3 sidora/eval_teacher_corpus.py --help
python3 evals/teacher_oracle_grader.py --help

python3 -m unittest discover -s tests
python3 tools/incodafab.py validate
```

Expected results: each `--help` exits `0` and lists its flags; the unittest discovery run ends with `OK`; `validate` exits `0` with the pack registry line (live count derived from discovery, not hardcoded here). The full gate is `bash gate.sh`, which additionally scans the tree for U+2014 em dashes: this document, like every corpus record, contains none (use colons, commas, and periods instead).

End-to-end smoke against a tiny fixture (verified at this revision):

```bash
mkdir -p /tmp/tpack/pack-a/bench /tmp/tpack/pack-a/layers
printf '{"slug":"pack-a"}' > /tmp/tpack/pack-a/manifest.json
printf 'rule body alpha one\n' > /tmp/tpack/pack-a/layers/00-core.md
printf '%s\n' '{"id":"d1","prompt":"Explain semaphore queues for harbor cranes briefly.","oracle_kind":"python_exec"}' > /tmp/tpack/pack-a/bench/dev.jsonl
printf '%s\n' '{"id":"u1","prompt":"Quantum lanterns orbit violet harbor surveillance engines.","oracle_kind":"python_exec"}' > /tmp/tpack/pack-a/bench/unseen.jsonl
printf '%s' '{"adapted":{"results":[{"id":"d1","passed":true}]}}' > /tmp/tpack/pack-a/EVAL-RECEIPT-dev.json
python3 sidora/build_teacher_corpus.py --root /tmp/tpack --out /tmp/tpack/out.jsonl
python3 sidora/build_teacher_corpus.py --root /tmp/tpack --out /tmp/tpack/out.jsonl --check
```

Expected: `TEACHER_CORPUS_READY out.jsonl trajectories=2`, then `TEACHER_CORPUS_CHECK_OK out.jsonl trajectories=2`. Copying the dev row into `bench/unseen.jsonl` under the same pack makes the next build exit `1` with `leakage: duplicate id` (and duplicate prompt), writing no output. Evaluating that two-row fixture in `--strict` mode exits `1` because the unseen row is `unverified`; without `--strict` the same corpus evaluates `ok` structurally, and the grader reports one `pass` (dev, oracle-verified) and one `corrupt` (unseen, unrecognized outcome) record. That split of duties is intentional: structural gates pass on well-formed unverified data, while pass/fail promotion decisions use `--strict` plus receipt-backed outcomes.
