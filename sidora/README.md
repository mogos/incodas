# SiDoRA Scripts

This directory holds the two operational scripts for `mogos.sidora/1`, the
weight-space adaptation format paired 1:1 with the context-space InCoDa packs.
See `SPEC.md` in this directory for the format specification. This README is
only about running the scripts: their inputs, outputs, command-line flags,
determinism contract, dependencies, smoke commands, and failure modes.

| Script | Role |
|---|---|
| `build_sft_corpus.py` | Build a deterministic, zero-leakage SFT corpus from pack rules and oracle-verified dev trajectories only. |
| `train_and_eval_1v1.py` | Train SiDoRA adapters per pack slug and evaluate 1:1 against the base model on the sealed `bench/unseen.jsonl` oracle, or aggregate existing receipts into a scoreboard. |

Both scripts are invoked from the repository root, for example
`python3 sidora/build_sft_corpus.py`. Paths printed in logs, errors, and
outputs are made repository-relative (or reduced to a basename) rather than
absolute local paths.

## Leakage fence (shared by the pipeline)

Training data is DEV-only. `build_sft_corpus.py` normalizes every prompt in
each pack's `bench/unseen.jsonl` (whitespace collapsed, lowercased), hashes it
with SHA-256, and refuses any candidate training row whose prompt hashes
identically or whose trigram Jaccard similarity against any unseen prompt is
greater than or equal to `0.70`. Refused rows are counted as `leaked_blocked`
in the corpus manifest. `train_and_eval_1v1.py` never trains on unseen rows;
it only generates against them for evaluation.

## build_sft_corpus.py

### Purpose

Compile one `<slug>.train.jsonl` corpus per pack from exactly two sources:

1. Distilled rules, skills, tools, and exemplars from the pack's `layers/`
   directory (`*.md` files), or from `INCODA.md` when there is no `layers/`
   directory.
2. Oracle-verified dev solutions: passing entries of `adapted.results` in
   `EVAL-RECEIPT-dev.json`, joined to their prompts in `bench/dev.jsonl`.

Each emitted row is a chat example with `slug`, `source`, and `messages`
(system, user, assistant) keys. Layer files produce a fixed prompt stem per
file (`Apply the MOGOS <slug> specification (<layer stem>) ...`), the
`INCODA.md` fallback uses its own fixed prompt stem, and dev rows use source
`dev_verified:<task id>`.

### Inputs

- `<root>/*/manifest.json` for every pack directory. Each manifest must be a
  JSON object with a non-empty string `slug`, and the slug must match the
  directory name and be unique across packs.
- Per pack: `bench/unseen.jsonl` (leakage fence input; a missing file is
  treated as empty), `bench/dev.jsonl`, `EVAL-RECEIPT-dev.json` (optional),
  and either `layers/*.md` or `INCODA.md` (at least one is required).
- Environment: `SOURCE_DATE_EPOCH` (optional, integer seconds) is an
  alternative timestamp source, see the determinism contract below.

### Outputs

Written under `--out-dir`:

- `<slug>.train.jsonl` per pack: one canonical JSON object per line.
- `all_18_incodas_train.jsonl`: the literal legacy filename used by the code,
  containing every pack's rows concatenated in pack order.
- `corpus_manifest.json`: schema `mogos.sidora-corpus/1` with `generated_at`,
  `seed`, `total_packs`, `total_train_examples`, `total_unseen_tasks`,
  `total_leaked_blocked`, and a `packs` list whose entries carry `slug`,
  `train_examples`, `unseen_tasks`, `leaked_blocked`, and the bare
  `train_file` filename (never an absolute path).

On success the final stdout line is
`SIDORA_CORPUS_READY packs=<n> train_examples=<n> unseen_sealed=<n> leaked_blocked=<n> seed=<n> manifest=<path>`
and the exit code is `0`. Validation or write failures print `error: ...` to
stderr and exit `2`.

### CLI flags

Every flag defined by the argument parser, with its default:

| Flag | Type | Default | Effect |
|---|---|---|---|
| `--root` | path | Repository root derived from this script's location (`sidora/` parent) | Directory containing `*/manifest.json` pack manifests. |
| `--out-dir` | path | `<repo root>/sidora/corpus` | Output directory for the per-pack files, the combined file, and the manifest. |
| `--seed` | int | `0` | Validated (booleans rejected) and recorded in the manifest. Ordering is sorted with no randomness, so the seed does not change row order or content. |
| `--generated-at` | string or unset | unset (`None`) | ISO 8601 manifest timestamp. A trailing `Z`/`z` is accepted, a naive value is treated as UTC, and the value is normalized to UTC. |

### Determinism contract

- Pack discovery sorts manifests by `(parent directory name, parent path)`.
  Duplicate slugs and slug/directory mismatches are hard errors.
- Layer files are consumed in sorted filename order; `INCODA.md` is used
  only when no `layers/` directory exists.
- Unseen rows, dev rows, and emitted examples are stably deduplicated using
  canonical JSON (`json.dumps` with sorted keys, tight separators,
  `ensure_ascii=False`): the first occurrence in the already deterministic
  input order wins, and row order is preserved in a list, never set order.
- Dev tasks are indexed by sorting deduplicated rows by `(str(id), canonical
  row)` and keeping the first per id, so id collisions resolve the same way
  on every run. Receipt results are sorted by `(str(id), trial, canonical
  row)`, where a non-integer `trial` counts as `0`. Only an explicit boolean
  `passed`/`pass` verdict of `true` admits a dev example.
- Private-path scrubbing applies prefixes longest-first with a lexical
  tie-breaker (`sorted(set(prefixes), key=(-len, prefix))`), skipping
  prefixes shorter than 2 characters and `/`.
- Rows are serialized with sorted JSON keys and written with `\n` newlines.
- The manifest timestamp is fixed by precedence: explicit `--generated-at`,
  then `SOURCE_DATE_EPOCH`, then the fixed epoch `1970-01-01T00:00:00+00:00`.
  Repeated runs on identical inputs therefore produce byte-identical outputs.
- All packs are fully built in memory before anything is written, so a
  malformed pack cannot leave a partial corpus from the build phase.
- Default `--root` and `--out-dir` derive from the script location, never
  from the caller's working directory.

### Dependencies and smoke commands

Standard library only (argparse, hashlib, json, os, pathlib, re, sys,
datetime). No GPU, no network, no third-party packages.

```bash
python3 sidora/build_sft_corpus.py --help
python3 sidora/build_sft_corpus.py --out-dir /tmp/sidora-corpus-smoke
```

The second command reads the real packs and writes only to the directory
given by `--out-dir`; check its `corpus_manifest.json` totals before using
the output for training.

### Common failure modes

All of these exit `2` with a safe repository-relative location and no
absolute paths in the message:

- `--root` is not an existing directory, or contains no `*/manifest.json`.
- A manifest is malformed JSON, is not a JSON object, has a missing or empty
  `slug`, duplicates another pack's slug, or its slug does not match the
  pack directory name.
- A pack has neither a `layers/` directory nor `INCODA.md`, or a layer file
  or `INCODA.md` is empty.
- A JSONL file (unseen or dev) has a malformed line, a non-object row, or a
  non-string `prompt`; or an input is not valid UTF-8 or cannot be read.
  (A missing `bench/unseen.jsonl` or `bench/dev.jsonl` is not an error: it
  loads as an empty list.)
- A passing dev receipt entry references an unknown task id, or a receipt
  entry has a missing or non-boolean `passed`/`pass` verdict, a non-list
  `adapted.results`, or a non-string response.
- `--seed` is not an integer (booleans are rejected even though Python treats
  them as ints), `--generated-at` is not ISO 8601, or `SOURCE_DATE_EPOCH`
  is not an in-range integer.
- An output write fails with an OS error.

Rows blocked by the leakage fence are not failures; they are skipped and
counted in `leaked_blocked`.

## train_and_eval_1v1.py

### Purpose

Two modes:

1. GPU mode (default): for each resolved slug, evaluate the base model
   (adapter off) on `bench/unseen.jsonl`, train a SiDoRA adapter on the
   matching `<slug>.train.jsonl` corpus file, evaluate again with the
   adapter on, and write the adapter plus a per-slug receipt. The mechanical
   oracle is `tools/incodafab.py:run_oracle`, imported from the repository's
   `tools/` directory next to the pack roots.
2. `--scoreboard-only` mode (CPU-safe): skip training entirely, optionally
   re-score saved raw responses (`--rescore-local`), then aggregate the
   Ember baseline receipts and any completed SiDoRA receipts into
   `sidora/SCOREBOARD-1V1.json`.

### Inputs

- `--root` pack tree: `<slug>/bench/unseen.jsonl` (GPU mode),
  `<slug>/manifest.json`, and per-slug `EVAL-RECEIPT-unseen.json` or
  `EVAL-RECEIPT-dev.json` (scoreboard) plus any existing
  `sidora/adapters/<slug>/<base-model>/EVAL-1V1-unseen.json` receipts.
- `--corpus-dir/<slug>.train.jsonl` files built by `build_sft_corpus.py`
  (GPU mode only). Each row must have a `messages` list; prompt tokens are
  masked to `-100` so only assistant completion tokens contribute loss.
- A base model given by `--model-path`: either a local directory or a remote
  hub identifier that will be downloaded and cached by the ML stack.
- `tools/incodafab.py` next to the repository root. It is required for GPU
  mode and for `--rescore-local`, but not for `--help` or scoreboard-only
  aggregation.

### Outputs

- GPU mode, per slug under `sidora/adapters/<slug>/<base-model>/`:
  the saved adapter (`save_pretrained`) and `EVAL-1V1-unseen.json` with
  schema `mogos.sidora-eval-1v1/1`, including `seed`, `rank`, `epochs`,
  `lr`, chosen `decomposition` (`dora` or `lora`), pass counts as
  `"<passed>/<total>"` strings, Wilson 95% intervals in percent, `lift_pp`,
  `verdict` (`VERIFIED` only when the SiDoRA pass count strictly exceeds the
  base count, otherwise `CANDIDATE`), and per-task `base_details` /
  `sidora_details` (id, passed, detail, raw response) in unseen file order.
- Both modes rewrite `sidora/SCOREBOARD-1V1.json` (schema
  `mogos.sidora-vs-incoda-scoreboard/1`) with `generated_at`, `seed`,
  `total_packs`, and a `matrix` row per slug in sorted manifest order, and
  print a `SIDORA_SCOREBOARD_WRITTEN` line. Missing receipts render as
  `pending` / `pending_gpu_run` placeholders rather than errors.
- `--rescore-local` additionally rewrites changed saved receipts in place
  (recomputed counts, Wilson intervals, lift, verdict, `rescored_local_at`)
  and prints `SIDORA_RESCORED_LOCAL updated=<n>`.
- Exit codes: `0` on success; `2` when the GPU stack or CUDA is unavailable
  in GPU mode; argparse exits `2` on validation errors.

### CLI flags

Every flag defined by the argument parser, with its default:

| Flag | Type | Default | Effect |
|---|---|---|---|
| `--root` | path | Repository root (parent of this script's directory) | Pack tree root and scoreboard output anchor. |
| `--corpus-dir` | path | `/data/tmp/emberfab/sidora-corpus` | Directory of `<slug>.train.jsonl` files. Must exist in GPU mode; point it at the `build_sft_corpus.py` output directory. |
| `--base-model` | choice | `cpm5-15` | Short id used in output paths; one of `ink2mini`, `cpm5-15`. |
| `--model-path` | string | `openbmb/MiniCPM5-15B-A2.5B` | Hub id or local path of the base model. Must be non-empty. |
| `--slugs` | string | `all` | `all` discovers every `*/manifest.json` slug in sorted order; otherwise a comma-separated slug list. |
| `--rank` | int | `16` | LoRA/DoRA rank; also sets `lora_alpha` to `rank * 2`. Must be at least 1. |
| `--epochs` | int | `12` | Minimum training epochs; see effective-epoch rule below. Must be at least 1. |
| `--min-steps` | int | `60` | Floor on optimizer steps; effective epochs can exceed `--epochs` to reach it. Must be at least 0. |
| `--lr` | float | `3e-4` | AdamW learning rate (`weight_decay=0.01`). Must be positive. |
| `--max-seq-len` | int | `4096` | Tokenization truncation length for training rows. Must be at least 1. |
| `--max-new-tokens` | int | `4096` | Greedy generation cap when evaluating both arms. Must be at least 1. |
| `--use-dora` | flag | `true` (on by default) | Request DoRA decomposition; falls back to plain LoRA per slug if DoRA construction fails. |
| `--no-dora` | flag | off | Same destination as `--use-dora`; forces plain LoRA (`use_dora=False`). |
| `--no-4bit` | flag | off | Load the base in BF16 instead of 4-bit NF4 (when the model has no prequantization config). |
| `--resume` | flag | off | Skip a slug when its `EVAL-1V1-unseen.json` receipt already exists. |
| `--rescore-local` | flag | off | Re-run the local oracle over saved raw responses in existing receipts before (or instead of, with `--scoreboard-only`) training. |
| `--scoreboard-only` | flag | off | CPU-safe aggregation mode: no model load, no training. |
| `--seed` | int | `0` | Validated (booleans rejected), recorded in receipts and the scoreboard, and used to seed the stdlib and torch RNGs (adapter init and dropout). |

Training constants not exposed as flags: target modules
`q_proj, k_proj, v_proj, o_proj`, `lora_dropout=0.05`, `bias="none"`,
gradient clipping at norm `1.0`, an early stop when at least 20 steps are
done and the mean epoch loss drops below `0.08`, and effective epochs of
`max(--epochs, ceil(--min-steps / max(1, train_rows)))`. A VLM or
conditional-generation architecture loads via the image-text-to-text class;
other models load as causal LM.

### Determinism contract

- `--seed` (default `0`) is the only randomness source. `apply_seed`
  validates that the seed is an integer and not a boolean, then calls
  `random.seed(seed)`. In GPU mode, before any adapter is built, the script
  also calls `torch.manual_seed(seed)` and `torch.cuda.manual_seed_all(seed)`.
  The validated seed is recorded in every per-slug receipt and in the
  scoreboard, so a receipt always states which seed produced it.
- Slug resolution is sorted or stable: `all` returns
  `sorted(parent name for each */manifest.json)`. An explicit comma list is
  split on commas, stripped, empty entries dropped, and deduplicated in
  first-seen order (a companion `seen` set is used only for membership; the
  output list preserves first-seen order and never depends on set iteration).
- Training rows are consumed in corpus file order for every epoch and are
  never shuffled. Evaluation iterates unseen tasks in file order for both
  arms, and generation is greedy (`do_sample=False`), so identical inputs
  and seed reproduce identical ordering and outputs apart from the wall-clock
  fields noted below.
- The scoreboard matrix is built from `sorted(root.glob("*/manifest.json"))`,
  and re-scoring visits receipts in sorted glob order; detail lists keep
  their stored order. Tie-breaking is explicit: `verdict` is `VERIFIED` only
  on a strict pass-count increase, and Wilson intervals use the fixed
  `z=1.96` formula rounded to 2 decimals.
- No step relies on hash iteration order or wall-clock ordering. Note the
  boundary of the guarantee, unlike `build_sft_corpus.py`: receipts and the
  scoreboard embed wall-clock fields (`ts`, `generated_at`, measured
  durations such as `train_s`), so their bytes vary run to run even though
  ordering, counts, and tie-breaking are deterministic.
- Log and receipt text is sanitized: absolute repository paths become
  repo-relative, other absolute paths reduce to their basename, and error
  messages collapse to a single path-free line.

### Dependencies and smoke commands

- `--help` and `--scoreboard-only` need only the standard library.
  `--rescore-local` additionally needs `tools/incodafab.py`.
- GPU mode needs a CUDA GPU (RTX 4090, RTX 5090, or similar) plus `torch`,
  `transformers`, and `peft` (which pulls in the adapter serialization
  stack); `bitsandbytes` is used when 4-bit NF4 loading is active and the
  model is not already prequantized. Missing `torch` or `peft` prints a
  clear error and exits `2`; a missing `transformers` raises a
  `RuntimeError` naming the dependency.
- Remote dependency: `--model-path` hub identifiers are downloaded by the ML
  stack on first use (cache thereafter), and models load with
  `trust_remote_code=True`, so only use model ids you trust. Local paths
  avoid the download.

```bash
python3 sidora/train_and_eval_1v1.py --help

# CPU-safe smoke: aggregate existing receipts in a scratch root.
mkdir -p /tmp/sidora-scoreboard-smoke
python3 sidora/train_and_eval_1v1.py --scoreboard-only --root /tmp/sidora-scoreboard-smoke

# Full GPU run (after building the corpus, 1x RTX 4090/5090):
python3 sidora/build_sft_corpus.py --out-dir sidora/corpus
python3 sidora/train_and_eval_1v1.py \
  --base-model cpm5-15 --model-path openbmb/MiniCPM5-15B-A2.5B \
  --corpus-dir sidora/corpus --slugs all --epochs 5 --rank 16 --use-dora --resume
```

### Common failure modes

- Validation errors (exit `2` via argparse, before any work): non-integer or
  boolean `--seed`, `--rank` below 1, `--epochs` below 1, negative
  `--min-steps`, non-positive `--lr`, `--max-seq-len` or `--max-new-tokens`
  below 1, empty `--model-path` or `--slugs`, a `--root` that is not an
  existing directory, or (GPU mode only) a `--corpus-dir` that does not
  exist. The error hints to build the corpus first with
  `build_sft_corpus.py`. Scoreboard-only mode skips the corpus check.
- Missing GPU stack or no CUDA: GPU mode prints an error naming the missing
  dependency (or `CUDA GPU required`) and exits `2`. Use
  `--scoreboard-only` on CPU machines.
- Missing `tools/incodafab.py`: GPU mode and `--rescore-local` fail with a
  clear `RuntimeError`; `--help` and plain `--scoreboard-only` still work
  because the import is guarded.
- Per-slug skips (not failures): a slug is skipped with a log line when its
  train file or `bench/unseen.jsonl` is missing, or, with `--resume`, when
  its receipt already exists. A run can therefore exit `0` having trained
  fewer slugs than `--slugs` requested; check the `[i/n]` log lines.
- DoRA unavailable on a given base model: training falls back to plain LoRA
  for that slug and the receipt records `decomposition: "lora"`.
- Model load problems (unknown hub id, no network for an uncached hub id,
  out of VRAM): surfaced by the ML stack as exceptions. Prefer `--no-4bit`
  off (4-bit NF4) on 24 GB cards and a cached or local `--model-path`.
- Empty or pending data is not an error in scoreboard mode: packs without
  receipts appear as `pending` rows and `total_packs` simply counts the
  manifests found under `--root`.
