# Teacher Corpus Schema V2 Reference

Operator reference for the rich oracle-verified Ember+InCoDa teacher corpus used for SiDoRA v2 distillation. Every field, constant, exit code, and command below is read from `sidora/build_teacher_corpus_v2.py`, `sidora/export_teacher_sft.py`, `evals/teacher_corpus_gate.py`, `evals/teacher_oracle_grader.py`, and cross-checked against `docs/TEACHER-DISTILLATION-RUNBOOK-V2.md`. No fields beyond those present in code are listed. Hash values in examples were recomputed with the functions in those modules and are synthetic.

## Artifact inventory

| Artifact | Producer | Default location | Format |
|---|---|---|---|
| Teacher trajectory corpus | `sidora/build_teacher_corpus_v2.py` (`build_teacher_corpus_v2`) | `sidora/teacher_corpus_v2.jsonl` | Canonical JSONL, one row per line, LF terminated |
| SFT chat corpus | `sidora/export_teacher_sft.py` (`export_teacher_sft`) | `sidora/teacher_sft.jsonl` | Canonical JSONL, one chat row per line |
| SFT stats manifest | `sidora/export_teacher_sft.py` | Beside output: `<out>.stats.json` | Indented JSON, sorted keys |
| Oracle grader report | `evals/teacher_oracle_grader.py` (`teacher_oracle_grader`) | Stdout or `--out PATH` | Indented JSON, sorted keys |
| Corpus gate report | `evals/teacher_corpus_gate.py` (`teacher_corpus_gate`) | Stdout or `--report` / `--out PATH` | Indented JSON, sorted keys |

Inputs consumed, for provenance only: per pack `bench/dev.jsonl`, `bench/unseen.jsonl`, optional `EVAL-RECEIPT-dev.json`, layer files `layers/*.md` in sorted order with fallback to `INCODA.md`, and `manifest.json` whose `slug`, when present, must be a non-empty string equal to the pack directory name.

## Canonicalization and hashing rules

All modules share the same canonical JSON encoding (`canonical_json`):

```python
json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
```

Rules that follow from the code:

1. Encoding is UTF-8, keys sorted, compact separators, no spaces. JSONL rows end with LF. Reports and the SFT manifest use `json.dumps(..., sort_keys=True, indent=2)` plus a trailing newline.
2. `trajectory_hash` (builder, grader, gate): SHA-256 hex digest of the canonical JSON of the whole row with the `trajectory_hash` key removed. Any other field change changes the hash; key order changes never do.
3. `source_hash` for `kind="dev_task"`: SHA-256 of the canonical JSON of the original bench record, exactly as parsed.
4. `source_hash` for `kind="layer_rule"`: SHA-256 of the stripped layer body text encoded as UTF-8.
5. `pack_context_hash`: SHA-256 of the canonical JSON of the sorted list of `[stem, sha256(body)]` pairs for the pack layers (`[]` when a pack has no layers). Layer body is the stripped file text.
6. Normalized prompt (`norm_prompt` / `normalize_text`): `re.sub(r"\s+", " ", text.strip().casefold())`. Used for prompt hashes, duplicate detection, and all leakage comparisons.
7. Trigrams: character 3-grams of the normalized text; text shorter than 3 characters yields a singleton set with the whole normalized string, or an empty set when empty.
8. Jaccard similarity: `len(a & b) / len(a | b)`, returning `0.0` when either set is empty.
9. `dedup_hash` (SFT export): SHA-256 of `normalize(instruction) + "\x00" + normalize(response)` encoded as UTF-8.
10. No timestamps and no absolute paths appear in any artifact. Reports and manifests carry input basenames only. Absolute root and pack path prefixes are scrubbed from prompt and assistant content by the builder (`_scrub_paths` replaces them with `.`).
11. Ordering: builder rows sorted by `trajectory_id`; packs, layer files, and bench rows consumed in sorted order. The builder `--seed` (default `0`) is validated as an integer and never affects ordering or content. The SFT `--seed` (default `42`) shuffles hash-sorted survivors deterministically via `random.Random(seed)`.
12. Writes are atomic: payload bytes render fully in memory, stage to a sibling temp file, then replace the target. A failed run leaves no partial output.

## Artifact 1: teacher trajectory corpus (`teacher_corpus_v2.jsonl`)

Produced by `build_teacher_corpus_v2.py`. Exactly these 17 fields per row (`TRAJECTORY_FIELDS`), in every row, for both kinds:

| Field | Type | `dev_task` value | `layer_rule` value |
|---|---|---|---|
| `id` | string | `"<slug>__dev__<record_id>"` | `"<slug>__layer__<stem>"` |
| `trajectory_id` | string | Identical to `id` | Identical to `id` |
| `pack` | string | Pack slug | Pack slug |
| `pack_slug` | string | Pack slug | Pack slug |
| `split` | string | `"dev"` | `"dev"` |
| `kind` | string | `"dev_task"` | `"layer_rule"` |
| `record_id` | string | Bench record `id` | Layer file stem |
| `prompt` | string | Bench `prompt` verbatim (path-scrubbed) | Generated invariant question naming stem and headings |
| `messages` | list of 3 objects | `system`, `user`, `assistant` (see below) | `system`, `user`, `assistant` (see below) |
| `oracle_kind` | string | Bench `oracle_kind`, or `"unspecified"` when absent | `"incoda_layer"` |
| `oracle_outcome` | string | Receipt verdict, only `"passed"` is emitted | `"passed"` |
| `oracle_verdict` | string | Same value as `oracle_outcome` | `"passed"` |
| `oracle_score` | number or null | `1.0` for a passed receipt result | `1.0` |
| `oracle_detail` | string | Receipt `detail`, or `"passed"` when the detail is empty | `"layer_rule"` |
| `source_hash` | string (64 lower hex) | SHA-256 of canonical bench record | SHA-256 of stripped layer body |
| `pack_context_hash` | string (64 lower hex) | SHA-256 of canonical `[[stem, sha256(body)], ...]` | Same pack value |
| `trajectory_hash` | string (64 lower hex) | SHA-256 of canonical row minus this key | Same rule |

`messages` entries are objects with exactly `role` and `content` string fields, in role order `system`, `user`, `assistant`:

| Role | `dev_task` content | `layer_rule` content |
|---|---|---|
| `system` | `TEACHER_SYSTEM_TEMPLATE` with slug substituted: "You are Ember+InCoDa, an oracle-verified teacher for the {slug} pack in the mogos/incodas repository. Follow the pack layers exactly, satisfy the mechanical oracle, and return only the requested artifact." | Same template |
| `user` | Same string as top-level `prompt` | Same string as top-level `prompt` |
| `assistant` | Oracle kind and verdict line, canonical `oracle_spec`, and layer hint line (path-scrubbed) | Layer body verbatim (stripped, path-scrubbed) |

Minimal synthetic example, `dev_task` (hash-consistent; recompute all hashes before comparing byte for byte):

```json
{"id":"example-pack__dev__t-001","trajectory_id":"example-pack__dev__t-001","pack":"example-pack","pack_slug":"example-pack","split":"dev","kind":"dev_task","record_id":"t-001","prompt":"Add two numbers.","messages":[{"role":"system","content":"You are Ember+InCoDa, an oracle-verified teacher for the example-pack pack in the mogos/incodas repository. Follow the pack layers exactly, satisfy the mechanical oracle, and return only the requested artifact."},{"role":"user","content":"Add two numbers."},{"role":"assistant","content":"Oracle kind: exact. Oracle verdict: passed (score 1.0, detail: passed).\nSatisfy this mechanical oracle spec exactly:\n{\"expected\":\"3\"}\nApply the example-pack pack invariants (layers: 00-invariants) and return only the requested artifact."}],"oracle_kind":"exact","oracle_outcome":"passed","oracle_verdict":"passed","oracle_score":1.0,"oracle_detail":"passed","source_hash":"a008cc4c564b1f846afdf5034fdcff57701a96ca34be016932b571aa2f0f489e","pack_context_hash":"bf7a210a774e6f3e2b7ce8a05d435683df2adf26d1ad29e7bda79a3084269874","trajectory_hash":"1deee39969a1a76beaa273fd2aba3ed5b8adc7473b2bf2c9affe8a2aee6c3b4b"}
```

Minimal synthetic example, `layer_rule`:

```json
{"id":"example-pack__layer__00-invariants","trajectory_id":"example-pack__layer__00-invariants","pack":"example-pack","pack_slug":"example-pack","split":"dev","kind":"layer_rule","record_id":"00-invariants","prompt":"Apply the MOGOS example-pack specification (00-invariants) cleanly and state its non-negotiable engineering invariants: # Invariant: return only the artifact","messages":[{"role":"system","content":"You are Ember+InCoDa, an oracle-verified teacher for the example-pack pack in the mogos/incodas repository. Follow the pack layers exactly, satisfy the mechanical oracle, and return only the requested artifact."},{"role":"user","content":"Apply the MOGOS example-pack specification (00-invariants) cleanly and state its non-negotiable engineering invariants: # Invariant: return only the artifact"},{"role":"assistant","content":"# Invariant: return only the artifact"}],"oracle_kind":"incoda_layer","oracle_outcome":"passed","oracle_verdict":"passed","oracle_score":1.0,"oracle_detail":"layer_rule","source_hash":"9f98180a302091233697d04ac102becb6c13c67145ce021b32ab95b96c783013","pack_context_hash":"bf7a210a774e6f3e2b7ce8a05d435683df2adf26d1ad29e7bda79a3084269874","trajectory_hash":"9d761b1d23f61b3e27f0f0b61ed0c415ccd200616e8479b4e82d47e71081a57f"}
```

Builder admission rules:

1. Pack discovery: top-level directories under `--root` containing `manifest.json`, sorted case-insensitively by name. Skip set (case-insensitive): `.git`, `tools`, `__pycache__`, `.github`, `docs`, `_star`, `sidora`, `evals`, plus any dot-directory. Symlinked children resolving outside the root or to a different name are excluded. No pack count is hardcoded.
2. Bench rows must be JSON objects with a non-empty string `id` and `prompt`. When present, `oracle_kind` must be a non-empty string and `oracle_spec` must be an object.
3. Dev receipts (`EVAL-RECEIPT-dev.json`): `adapted.results` entries need a boolean `passed` or `pass`, a boolean `infra_error` when present, and a non-empty string `id`. When several results share an `id`, the first in `(id, trial, canonical JSON)` order wins. Verdict mapping: `infra_error: true` gives `infra_error` with score `null`; boolean true gives `passed` with score `1.0`; boolean false gives `failed` with score `0.0`; no matching result gives `unverified` with score `null` and detail `no_receipt`.
4. Only `passed` dev records become `dev_task` rows. `failed`, `infra_error`, and `unverified` records are excluded, never emitted.
5. A missing bench file yields no records. A missing receipt yields an empty outcome map. A present but malformed receipt, manifest, bench file, or layer file fails the build.

## Artifact 2: SFT chat corpus (`teacher_sft.jsonl`)

Produced by `export_teacher_sft.py` from a teacher corpus JSONL. Each output row has exactly these fields:

| Field | Type | Rule |
|---|---|---|
| `messages` | list of 3 objects | `system`, `user`, `assistant` objects with `role` and `content` |
| `dedup_hash` | string (64 lower hex) | SHA-256 of normalized instruction plus NUL plus normalized response |
| `id` | string, optional | Copied from source row only when a non-empty string |
| `pack` | string, optional | Copied from source row only when a non-empty string |
| `split` | string, optional | Copied from source row only when a non-empty string |

Extraction rules, in code order: instruction is the first non-empty string among source keys `prompt`, `instruction`, `user`, `input`, `question`, `text`, else the first `user` message content. Response is the first non-empty string among `response`, `answer`, `completion`, `assistant`, `output`, `target`, else the first `assistant` message content. System content is the first `system` message content when present, else `--system-prompt` (default: "You are an expert assistant. Follow the instruction precisely and answer correctly.").

Pipeline order is fixed so the manifest arithmetic always holds (`in == dropped + leaked + deduped + out`):

1. Oracle gate (`dropped`): row must carry a recognizable pass in `oracle_outcome`, `oracle_passed`, `oracle_result`, `passed`, or `pass` (boolean true, or pass words `pass`, `passed`, `ok`, `success`, `succeeded`, `true`, `1`, `yes`, or a dict resolving through those keys), and both instruction and response must be non-empty.
2. Leakage fence (`leaked`): instruction must not match any unseen prompt (see Leakage rules).
3. Dedup (`deduped`): survivors sorted by `(dedup_hash, canonical JSON of source record)`; later rows sharing a `dedup_hash` are dropped. Winner never depends on input order.
4. Shuffle: `random.Random(seed)` shuffle of the hash-sorted survivors. Default seed `42`.

Minimal synthetic example (built from the `dev_task` example above with response `3`):

```json
{"dedup_hash":"5b72082434c47691a2c78cd2b8f25ffca43b5573b0e9cf691f49a830bf68fca5","id":"example-pack__dev__t-001","messages":[{"role":"system","content":"You are Ember+InCoDa, an oracle-verified teacher for the example-pack pack in the mogos/incodas repository. Follow the pack layers exactly, satisfy the mechanical oracle, and return only the requested artifact."},{"role":"user","content":"Add two numbers."},{"role":"assistant","content":"3"}],"pack":"example-pack","split":"dev"}
```

## Artifact 3: SFT stats manifest (`<out>.stats.json`)

Produced by `export_teacher_sft.py`, written beside the SFT output by default or to `--manifest-out`. Exactly these fields:

| Field | Type | Rule |
|---|---|---|
| `seed` | integer | Shuffle seed actually used |
| `in` | integer | Input record count |
| `dropped` | integer | Count removed by the oracle gate |
| `leaked` | integer | Count removed by the unseen fence |
| `deduped` | integer | Count removed by dedup |
| `out` | integer | Output row count |
| `counts` | object | Same five counts as top-level `in`, `dropped`, `leaked`, `deduped`, `out` |
| `output_file` | string | Output basename only |
| `input_file` | string | Input basename only |
| `unseen_files` | list of strings | Sorted basenames of unseen inputs |
| `output_sha256` | string (64 lower hex) | SHA-256 of the exact output file bytes |

Minimal synthetic example (counts and hash correspond to the one-row SFT example above):

```json
{
  "counts": {"deduped": 0, "dropped": 0, "in": 1, "leaked": 0, "out": 1},
  "deduped": 0,
  "dropped": 0,
  "in": 1,
  "input_file": "teacher_corpus_v2.jsonl",
  "leaked": 0,
  "out": 1,
  "output_file": "teacher_sft.jsonl",
  "output_sha256": "9fe14d687f796971c47f5f5ea1495fec82870566a807438e5d1ddaba368f561e",
  "seed": 42,
  "unseen_files": ["unseen.jsonl"]
}
```

## Artifact 4: oracle grader report (`teacher_oracle_grader`)

Produced by `evals/teacher_oracle_grader.py`. Top-level fields:

| Field | Type | Rule |
|---|---|---|
| `schema` | string | `"mogos.teacher-oracle-grader/1"` |
| `counts` | object | `pass`, `fail`, `corrupt`, `total` integer counts |
| `by_pack` | object | Per-pack count buckets with `pass`, `fail`, `corrupt`, `total` |
| `by_split` | object | Per-split count buckets, same shape |
| `by_verdict` | object | `pass`, `fail`, `corrupt` totals |
| `counts_by_pack` | object | Alias copy of `by_pack` |
| `counts_by_split` | object | Alias copy of `by_split` |
| `records` | list | One verdict entry per input record, sorted deterministically |
| `total_records` | integer | Total classified records, including malformed lines |
| `ok` | boolean | True only when `fail == 0` and `corrupt == 0` |
| `inputs` | list of strings | Sorted input basenames |

Each entry in `records` has exactly: `id` (string or null), `pack` (string or null), `split` (string or null), `line` (integer), `file` (basename string), `verdict` (`pass`, `fail`, or `corrupt`), `reason_code` (string), `reasons` (list of strings), `expected_trajectory_hash` (string or null), `actual_trajectory_hash` (string or null).

Grader semantics:

| Verdict | Condition |
|---|---|
| `pass` | All required fields present and well typed, non-empty prompt, lowercase 64-hex `trajectory_hash` matching recomputation, recognized pass outcome consistent with every other oracle-bearing field present |
| `fail` | Structurally sound and hash-consistent, but oracle outcome is not a pass, or an oracle-bearing field disagrees (`oracle_mismatch:...`) |
| `corrupt` | Missing field, invalid type, empty field or empty prompt, malformed hash format, hash mismatch, unrecognized oracle outcome, invalid subordinate oracle field, or non-object row. Corrupt always outranks fail |

Required fields for the grader: `id`, `pack`, `split`, `prompt`, `oracle_outcome`, `source_hash`, `trajectory_hash`. Aliases accepted (canonical name wins): `trajectory_id`, `record_id`, `task_id` for `id`; `pack_slug`, `slug` for `pack`; `oracle_result`, `oracle_verdict` for `oracle_outcome`. Pass words: `pass`, `passed`, `ok`, `success`, `succeeded`, `true`, `1`, `yes`. Fail words: `fail`, `failed`, `failure`, `error`, `false`, `0`, `no`. Integer `1` is pass and `0` is fail; other integers are unrecognized. Primary `reason_code` precedence for corrupt records: `missing_field`, `invalid_type`, `empty_prompt`/`empty_field`, `unrecognized_oracle_outcome`, `invalid_hash_format`, `hash_mismatch`, `not_an_object`. Malformed JSONL lines become corrupt records with reason `malformed_jsonl`.

Minimal synthetic example (one passing record; counts abbreviated to the fields the code emits):

```json
{
  "schema": "mogos.teacher-oracle-grader/1",
  "counts": {"pass": 1, "fail": 0, "corrupt": 0, "total": 1},
  "by_pack": {"example-pack": {"pass": 1, "fail": 0, "corrupt": 0, "total": 1}},
  "by_split": {"dev": {"pass": 1, "fail": 0, "corrupt": 0, "total": 1}},
  "by_verdict": {"pass": 1, "fail": 0, "corrupt": 0},
  "counts_by_pack": {"example-pack": {"pass": 1, "fail": 0, "corrupt": 0, "total": 1}},
  "counts_by_split": {"dev": {"pass": 1, "fail": 0, "corrupt": 0, "total": 1}},
  "records": [
    {
      "id": "example-pack__dev__t-001",
      "pack": "example-pack",
      "split": "dev",
      "line": 1,
      "file": "teacher_corpus_v2.jsonl",
      "verdict": "pass",
      "reason_code": "ok",
      "reasons": [],
      "expected_trajectory_hash": "1deee39969a1a76beaa273fd2aba3ed5b8adc7473b2bf2c9affe8a2aee6c3b4b",
      "actual_trajectory_hash": "1deee39969a1a76beaa273fd2aba3ed5b8adc7473b2bf2c9affe8a2aee6c3b4b"
    }
  ],
  "total_records": 1,
  "ok": true,
  "inputs": ["teacher_corpus_v2.jsonl"]
}
```

The code sets `by_verdict` from the same counts as `counts`, `counts_by_pack` is a copy of `by_pack`, and `counts_by_split` is a copy of `by_split`.

## Artifact 5: corpus gate report (`teacher_corpus_gate`)

Produced by `evals/teacher_corpus_gate.py`, which reuses grader verdicts and evaluator normalization so thresholds cannot drift. Top-level fields:

| Field | Type | Rule |
|---|---|---|
| `schema` | string | `"mogos.teacher-corpus-gate/1"` |
| `ok` | boolean | True only when `exit_code` is `0` |
| `exit_code` | integer | `0` all gates pass, `1` any gate fails, `2` malformed input or empty corpus |
| `inputs` | list of strings | Sorted input basenames |
| `counts` | object | `pass`, `fail`, `corrupt`, `total` from the grader |
| `total_rows` | integer | Parsed row count |
| `oracle_pass_rate` | number | `pass / total` rounded to 6 decimals, `0.0` when empty |
| `min_pass_rate` | number | Threshold in effect (default `0.9`) |
| `duplicate_ids` | list of strings | Sorted canonical ids seen more than once |
| `duplicate_trajectory_hashes` | list of strings | Sorted trajectory hashes seen more than once |
| `unknown_splits` | list of strings | Sorted split values outside the allowed split set |
| `malformed_errors` | list | Entries with `code`, `file`, `line`, `message` |
| `determinism_errors` | list | Entries with `code`, `file`, `line`, `message`, plus `field` for `invalid_determinism_field` and `id` when resolvable |
| `cross_split_leakage` | object | `count`, `ids`, `prompt_hashes`, `source_hashes`, `entries` |
| `dev_unseen_leakage` | object | `count`, `entries` (subset of cross-split entries whose splits include both `dev` and `unseen`) |
| `gates` | object | Six gate objects listed below |
| `records` | list | Grader verdict entries, same shape as Artifact 4 |

Gate objects inside `gates`:

| Gate | Fields | Pass condition |
|---|---|---|
| `schema` | `passed`, `corrupt_rows`, `unknown_splits` | Zero corrupt rows and no unknown splits |
| `oracle_pass_rate` | `passed`, `pass_rate`, `min_pass_rate`, `passed_rows`, `total_rows` | Pass rate at or above threshold |
| `duplicate_ids` | `passed`, `duplicate_ids` | No canonical id repeated |
| `determinism` | `passed`, `errors`, `duplicate_trajectory_hashes` | `source_hash` and `trajectory_hash` are lowercase 64-hex, recomputed trajectory hash matches, no repeated trajectory hash |
| `leakage` | `passed`, `count`, `entries` | No id, `source_hash`, or normalized prompt hash in more than one split |
| `dev_unseen_leakage` | `passed`, `count`, `entries` | No leakage entry spanning both `dev` and `unseen` |

Leakage entries have exactly `kind` (`id`, `source_hash`, or `prompt_hash`), `key`, and `splits` (sorted list). Allowed splits come from `sidora/eval_teacher_corpus.py`, with fallback set `dev`, `train`, `training`, `unseen`, `test`, `heldout`, `holdout`, `validation`, `val`. The v2 builder emits only `dev`; `unseen` rows in a gated corpus are therefore always a finding to inspect, not a normal state.

Minimal synthetic example (one passing row; gate objects shown in full):

```json
{
  "schema": "mogos.teacher-corpus-gate/1",
  "ok": true,
  "exit_code": 0,
  "inputs": ["teacher_corpus_v2.jsonl"],
  "counts": {"pass": 1, "fail": 0, "corrupt": 0, "total": 1},
  "total_rows": 1,
  "oracle_pass_rate": 1.0,
  "min_pass_rate": 0.9,
  "duplicate_ids": [],
  "duplicate_trajectory_hashes": [],
  "unknown_splits": [],
  "malformed_errors": [],
  "determinism_errors": [],
  "cross_split_leakage": {"count": 0, "ids": [], "prompt_hashes": [], "source_hashes": [], "entries": []},
  "dev_unseen_leakage": {"count": 0, "entries": []},
  "gates": {
    "schema": {"passed": true, "corrupt_rows": 0, "unknown_splits": []},
    "oracle_pass_rate": {"passed": true, "pass_rate": 1.0, "min_pass_rate": 0.9, "passed_rows": 1, "total_rows": 1},
    "duplicate_ids": {"passed": true, "duplicate_ids": []},
    "determinism": {"passed": true, "errors": [], "duplicate_trajectory_hashes": []},
    "leakage": {"passed": true, "count": 0, "entries": []},
    "dev_unseen_leakage": {"passed": true, "count": 0, "entries": []}
  },
  "records": [
    {
      "id": "example-pack__dev__t-001",
      "pack": "example-pack",
      "split": "dev",
      "line": 1,
      "file": "teacher_corpus_v2.jsonl",
      "verdict": "pass",
      "reason_code": "ok",
      "reasons": [],
      "expected_trajectory_hash": "1deee39969a1a76beaa273fd2aba3ed5b8adc7473b2bf2c9affe8a2aee6c3b4b",
      "actual_trajectory_hash": "1deee39969a1a76beaa273fd2aba3ed5b8adc7473b2bf2c9affe8a2aee6c3b4b"
    }
  ]
}
```

## Split and unseen leakage exclusion rules

Split law: the v2 builder emits `split="dev"` for every row. `unseen` bench records are never emitted as trajectories in any form; they exist only as fence input. The gate nevertheless checks any corpus it is given for cross-split collisions, and the grader accepts the wider allowed split vocabulary listed above.

Builder fence (per pack, `_LeakageFence`, threshold `JACCARD_REFUSAL_THRESHOLD = 0.70`). A candidate is blocked and counted as `leaked_blocked` (printed in the ready line, never emitted) when any of these holds against that pack's `bench/unseen.jsonl` prompts:

1. SHA-256 of the normalized user prompt equals the SHA-256 of a normalized unseen prompt.
2. Character trigram Jaccard similarity between user prompt and any unseen prompt is at or above `0.70`.
3. The assistant content, normalized, contains a full normalized unseen prompt as a substring.

After fencing, per-pack duplicates fail the build nonzero instead of being silently dropped: duplicate `trajectory_id` within a pack, duplicate normalized `prompt` within a pack, or duplicate `trajectory_hash` anywhere in the corpus.

Gate leakage (cross-split): the same canonical id, `source_hash`, or normalized prompt hash under more than one split is leakage. Entries spanning both `dev` and `unseen` are additionally broken out under `dev_unseen_leakage`. Any leakage makes the gate exit `1`.

Export fence: `export_teacher_sft.py` drops rows whose instruction exactly equals a normalized unseen prompt or reaches trigram Jaccard `>= 0.70` (`LEAKAGE_JACCARD_THRESHOLD`) against any unseen prompt, counted as `leaked`. Unseen prompts are loaded from repeatable `--unseen` files (JSONL objects read through keys `prompt`, `instruction`, `user`, `input`, `question`, `text`; plain text lines and JSON strings also accepted), or auto-discovered as `*/bench/unseen.jsonl` under `--root` when `--unseen` is omitted and `--root` is given. With neither, the fence has no unseen prompts and leaks nothing by construction; pass `--root .` or explicit `--unseen` files for a fenced export.

## Fail-closed error cases and exit codes

Builder `build_teacher_corpus_v2.py`: exit `0` prints `TEACHER_CORPUS_V2_READY <basename> trajectories=<n> packs=<n> leaked_blocked=<n>`; `--check` success prints `TEACHER_CORPUS_V2_CHECK_OK ...` with the same counters. Exit `1` (message `error: ...` on stderr, nothing written) for: invalid or non-integer `--seed`; `--root` missing or not a directory; no pack manifests under `--root`; malformed or non-object manifest, bench, receipt, or layer input; manifest `slug` non-string, empty, or mismatching the directory name; bench row with missing, non-string, or empty `id` or `prompt`; present `oracle_kind` not a non-empty string; present `oracle_spec` not an object; receipt `adapted` not an object, `adapted.results` not a list, result entries without a non-empty string `id`, non-boolean `infra_error`, or missing or non-boolean `passed`/`pass` verdict; empty layer file; duplicate `trajectory_id`, normalized prompt, or `trajectory_hash`; a discovered pack with zero emitted trajectories after fencing (coverage law); zero trajectories overall; `--check` with missing output or byte mismatch; unwritable output.

Grader `teacher_oracle_grader.py`: exit `0` after emitting the report (non-strict mode exits `0` even with fail or corrupt records, because verdicts are data). Exit `1` with `--strict` when any fail or corrupt record exists. Exit `2` (argparse error, no output file created) for missing required `--input`, missing or unreadable or non-UTF-8 input, or `--out` naming an existing directory. Malformed JSONL lines are corrupt records (`malformed_jsonl`), not CLI errors.

Gate `teacher_corpus_gate.py`: exit `0` only when all six gates pass; exit `1` when any gate fails; exit `2` for malformed input material (missing or unreadable file `unreadable_input`, invalid UTF-8 `invalid_utf8`, malformed or non-object JSONL line `malformed_jsonl`, empty corpus `empty_corpus`) and for an unwritable or directory `--report` path. `--input` is required and repeatable (argparse exits `2` without it); `--min-pass-rate` outside `[0.0, 1.0]` is an argparse error (exit `2`). A report is emitted in all non-argparse cases. Determinism error codes: `invalid_determinism_field`, `hash_mismatch`.

Export `export_teacher_sft.py`: exit `0` prints `TEACHER_SFT_READY in=<n> dropped=<n> leaked=<n> deduped=<n> out=<n> sha256=<hex>`. Exit `1` prints `error: ...` on stderr and writes nothing for: missing input or unseen file, invalid UTF-8, unreadable input, malformed JSONL line, non-object JSONL line, non-integer seed, output target existing as a non-file, or output parent not a directory.

Recovery law for every failure above: fix the source bench file, receipt, or layer file, then rebuild. Never hand-edit a generated corpus, SFT file, manifest, or report; hand edits break `trajectory_hash` recomputation and surface as `corrupt` / `hash_mismatch` findings.

## Operator commands

Confirm the live flag surface first. Each `--help` exits `0`:

```bash
python3 sidora/build_teacher_corpus_v2.py --help
python3 sidora/export_teacher_sft.py --help
python3 evals/teacher_corpus_gate.py --help
python3 evals/teacher_oracle_grader.py --help
python3 tools/incodafab.py validate --help
```

Rebuild the corpus and verify byte stability (`--seed` is accepted for parity and never changes bytes):

```bash
python3 sidora/build_teacher_corpus_v2.py
python3 sidora/build_teacher_corpus_v2.py --check
python3 sidora/build_teacher_corpus_v2.py --out teacher-a.jsonl
python3 sidora/build_teacher_corpus_v2.py --out teacher-b.jsonl
diff teacher-a.jsonl teacher-b.jsonl && echo BYTE_IDENTICAL
```

Expected: `TEACHER_CORPUS_V2_READY teacher_corpus_v2.jsonl trajectories=<n> packs=<n> leaked_blocked=<n>` with exit `0`, then `TEACHER_CORPUS_V2_CHECK_OK ...` with exit `0`, empty `diff` output, and `BYTE_IDENTICAL` printed. Flags: `--root ROOT` (default: repo root derived from the script), `--out` / `--out-dir OUT` (default: `sidora/teacher_corpus_v2.jsonl`; a directory value gets the default filename appended), `--seed SEED` (default `0`, validated only), `--check` (recompute and compare without modifying).

Grade, then gate (gate default `--min-pass-rate` is `0.9`):

```bash
python3 evals/teacher_oracle_grader.py --input sidora/teacher_corpus_v2.jsonl
python3 evals/teacher_oracle_grader.py --input sidora/teacher_corpus_v2.jsonl --strict --out teacher-grade.json
python3 evals/teacher_corpus_gate.py --input sidora/teacher_corpus_v2.jsonl
python3 evals/teacher_corpus_gate.py --input sidora/teacher_corpus_v2.jsonl --report teacher-gate.json
```

Expected: grader exits `0` non-strict (read the `counts` in the report) and exits `0` strict only when every record passes; gate exits `0` with `"ok": true` only when all six gates pass, `1` on any gate failure, `2` on malformed input.

Export SFT. The exporter default input is `sidora/teacher_corpus.jsonl`, so pass the v2 file explicitly. Pair `--root .` to auto-discover every `*/bench/unseen.jsonl`, or pass repeatable `--unseen` paths:

```bash
python3 sidora/export_teacher_sft.py --input sidora/teacher_corpus_v2.jsonl --out sidora/teacher_sft.jsonl --root .
python3 sidora/export_teacher_sft.py --input sidora/teacher_corpus_v2.jsonl --out sidora/teacher_sft.jsonl --unseen <pack-slug>/bench/unseen.jsonl
```

Expected: exit `0`, one `TEACHER_SFT_READY in=<n> dropped=<n> leaked=<n> deduped=<n> out=<n> sha256=<hex>` line, `sidora/teacher_sft.jsonl` written, and the stats manifest at `sidora/teacher_sft.jsonl.stats.json` (or at `--manifest-out` when given) with `output_sha256` equal to the `sha256sum` of the output file. Flags: `--input` / `--teacher-corpus`, `--out` / `--output`, `--unseen` (repeatable), `--root`, `--seed` (default `42`), `--system-prompt`, `--manifest-out`. Verify manifest arithmetic: `in` equals `dropped + leaked + deduped + out`.

Repository verification, run last from the repository root:

```bash
python3 -m unittest discover -s tests
python3 tools/incodafab.py validate
```

Expected: the unittest discovery run ends with `OK` and exit `0`; `validate` exits `0`. The stricter catalog form used in `docs/TEACHER-DISTILLATION-RUNBOOK-V2.md` is `python3 tools/incodafab.py validate --root . --check-catalog --min-packs 28`; it deliberately omits `--fix-hashes`, which is a repair action only.

## Pre-training acceptance checklist

1. `--check` exits `0` against the exact corpus file that was graded and gated.
2. Two independent builds to different `--out` paths are byte-identical.
3. Strict grader run exits `0` (zero `fail`, zero `corrupt` records read from the report, not just the exit code).
4. Gate exits `0` with all six gates `passed: true`, including `leakage` and `dev_unseen_leakage`, and `oracle_pass_rate` at or above the chosen `--min-pass-rate`.
5. SFT export was run with an explicit unseen fence (`--root .` or `--unseen` files) and the manifest arithmetic and `output_sha256` were verified.
6. No generated file was hand-edited; every fix landed in bench data, layers, or a regenerated receipt, followed by a rebuild.
7. `python3 -m unittest discover -s tests` exits `0` and ends with `OK`; `python3 tools/incodafab.py validate` exits `0`.
8. The run receipt records: trajectories count, corpus SHA-256, grader and gate strict results, SFT manifest counts and `output_sha256`, and the exact commands with exit codes.
