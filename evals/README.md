# Design and RSI Evaluation Harness

## Purpose

`design_and_rsi_evals.py` is a zero-mock, deterministic evaluation harness
(stdlib only) that combines two mechanical audits into one receipt:

1. **Design evals** (`mogos.design-eval/1` in the module docstring): scores
   live product HTML surfaces against 11 mechanical checks, `D01` through
   `D11`, covering dual-polarity theme tokens, banned slop colors, editorial
   typography, a single primary CTA budget, zero native chrome, zero
   3-card equal grid and zero `border-left: 3px` accent rails, thermal
   motion and viewport hygiene, accessibility and keyboard paths, copy
   hygiene (zero U+2014 em dashes, zero Lorem/Acme filler), figure-first
   presence, and exit 0 from the canonical star-unified design guard script
   when that guard is present on the host.
2. **RSI evals** (`mogos.rsi-eval/1`): measures recursive self-improvement
   across IncodaFab (per-pack dev/unseen lift, overfit gap, ceiling flags),
   GraderFab (strict 3-way discrimination and v2-plus hardening), and
   MogFarm (R-08 super-verified acceptance rate).

Each surface gets `score_10` equal to `round(passed / total * 10.0, 2)` and
a verdict of `PASS` only when every check passes, otherwise `NEEDS_FIX`.
The RSI score out of 10 awards 3.0 when at least 3 packs are verified,
2.0 when there are zero overfit flags, 2.5 when GraderFab records exist
and every one discriminates, and 2.5 when MogFarm records exist and every
one is super-verified. A pack is flagged overfit when
`unseen_lift_pp - dev_lift_pp < -15.0` with both lifts present.

## Bench and input discovery

Nothing is downloaded and no bench is hardcoded as a data file list beyond
the paths coded in `design_and_rsi_evals.py`:

- **Design surfaces (fixed order, host-optional in the CLI):** the CLI
  evaluates, in this exact order, `emberfab-command-center-18421` and
  `mogos-graders-site-18422` under the universe root
  (`/data/.worktrees/universe-wo-mogos-01721-r3-main-full/...`). A surface
  whose file does not exist is skipped by the CLI. Calling the library
  function `eval_html_surface(name, html_path)` directly with an explicit
  path fails fast instead: a named `FileNotFoundError` when missing, and a
  `ValueError` when the path is not a file or cannot be read as UTF-8.
- **Design guard (optional):** when `star-unified-design-guard.sh` exists
  under the universe root, it is run as
  `bash <guard> --file <html_path>` with a 30 second timeout. Its exit
  code drives check `D11`; output is truncated to 200 characters in the
  check detail, and a timeout or spawn failure records `rc=-1`. When the
  guard is absent, `rc=-1` is recorded and `D11` fails.
- **IncodaFab packs:** every `*/manifest.json` found by a sorted glob under
  the incodas root, one row per pack directory. Per pack, the optional
  `EVAL-RECEIPT-dev.json` and `EVAL-RECEIPT-unseen.json` receipts are
  read when present; a missing receipt yields unknown (null) lifts, not
  an error. Rows are explicitly re-sorted by slug afterwards.
- **GraderFab records:** sorted `*.json` files in
  `/data/tmp/emberfab/factories/v2-03-graderfab/verified/` when that
  directory exists; a missing directory is an empty audit (zero counts).
- **MogFarm ledger:** line-sequential records in
  `/data/tmp/emberfab/mogfarm/MOG_LEDGER.jsonl` when the file exists;
  blank lines are skipped, and a missing ledger is an empty audit.

## CLI

Full CLI surface (`python3 evals/design_and_rsi_evals.py --help`):

| Flag | Type | Default | Meaning |
|---|---|---|---|
| `--incodas-root` | path | repository root (parent of `evals/`) | Directory scanned for `*/manifest.json` pack manifests. |
| `--out` | path | `<repo root>/evals/DESIGN-AND-RSI-EVAL-RECEIPT.json` | Receipt file to write; parent directories are created as needed. |
| `--seed` | int | `0` (`DEFAULT_SEED`) | Seeds the stdlib RNG via `random.seed(args.seed)` before evaluating. |

Notes on `--seed`: the actual default is `0`. The harness itself samples
nothing and its ordering is sorted regardless of the seed; seeding only
pins any stdlib RNG consumer downstream so repeat CLI runs stay
deterministic. Passing a different `--seed` therefore does not change
scores, row order, or receipt content (other than the timestamp, below).

Examples:

```bash
# Produce or refresh the committed receipt in place:
python3 evals/design_and_rsi_evals.py

# Explicit form, identical to the defaults above:
python3 evals/design_and_rsi_evals.py --seed 0 --incodas-root . --out evals/DESIGN-AND-RSI-EVAL-RECEIPT.json

# Rerun to a scratch location for comparison (does not touch the receipt):
python3 evals/design_and_rsi_evals.py --seed 0 --out /tmp/DESIGN-AND-RSI-EVAL-RECEIPT.json
```

## Deterministic behavior

- Pack glob results are sorted, pack rows are sorted by slug, GraderFab
  files are sorted, MogFarm lines keep ledger order, and the two design
  surfaces are evaluated in a fixed coded order, so filesystem iteration
  order never affects output.
- The receipt is written with `json.dumps(receipt, indent=2, sort_keys=True)`,
  so key order and formatting are stable byte for byte given identical
  inputs.
- The stdlib RNG is seeded from `--seed` (default `0`) before evaluation.
- The single intentionally variable field is `ts`, the UTC ISO timestamp
  recorded at receipt creation. Comparisons between runs must exclude
  `ts`; every other field is a pure function of the discovered inputs,
  the optional design guard result, and `--seed`.

## Stdout and exit-code contract

- **Success:** `main()` returns `0` and the process exits `0` via
  `raise SystemExit(main())`. Exactly one line is printed to stdout:

  ```text
  DESIGN_AND_RSI_EVAL_COMPLETE design_mean=<mean_score_10>/10 all_design_pass=<bool> rsi_score=<rsi_score_10>/10 incoda_verified=<verified>/<total> mean_unseen_lift=+<pp>pp graderfab_3way=<n>/<total> mogfarm_r08=<n>/<total> receipt=<out_path>
  ```

  Note that a `NEEDS_FIX` design verdict or a low RSI score is still a
  successful run (exit `0`); scores are data in the receipt and stdout
  line, not the exit status.
- **CLI validation failure:** exit code `2` from argparse. This covers a
  missing or non-directory `--incodas-root`, an `--out` that names an
  existing directory, and any other argparse error (unknown flag, missing
  value, non-integer `--seed`).
- **Fail-fast data errors:** malformed manifests, malformed or non-object
  receipts, non-numeric or non-finite `lift_pp` values, malformed
  GraderFab records, and malformed or non-object MogFarm ledger lines
  raise a `ValueError` naming the offending path (and, for the ledger,
  the 1-based line number). These are not caught by `main()`, so Python
  prints a traceback and exits non-zero (`1`). A missing incodas root is
  an empty universe for the library function `eval_rsi_factories`, but
  the CLI rejects a missing `--incodas-root` before evaluation.

## Receipt: `DESIGN-AND-RSI-EVAL-RECEIPT.json`

`DESIGN-AND-RSI-EVAL-RECEIPT.json` is the output artifact of
`design_and_rsi_evals.py`, written to `--out` (default
`evals/DESIGN-AND-RSI-EVAL-RECEIPT.json` in the repo root layout). The
CLI creates the output parent directory (`mkdir(parents=True,
exist_ok=True)`) and writes UTF-8 JSON with `indent=2` and
`sort_keys=True`. Its top-level schema is
`mogos.design-and-rsi-eval-suite/1` with fields:

- `ts`: UTC ISO-8601 creation timestamp (the only run-varying field).
- `design_evals`: `surfaces_evaluated`, `all_pass`, `mean_score_10`, and
  the ordered `surfaces` list, each with per-check `D01` to `D11`
  results, counts, `score_10`, and `verdict`.
- `rsi_evals`: schema `mogos.rsi-eval/1` with `rsi_score_10`, the
  `incodafab` block (total/verified/evaluated counts, mean unseen lift,
  overfit and ceiling flags, and one slug-sorted row per pack),
  the `graderfab` block, and the `mogfarm` block including
  `r08_pass_rate_pct`.

### Rerunning for comparison

To check that a committed receipt still matches current inputs, rerun to
a scratch path and diff while ignoring `ts`:

```bash
python3 evals/design_and_rsi_evals.py --seed 0 --out /tmp/DESIGN-AND-RSI-EVAL-RECEIPT.json
python3 -c "
import json
old = json.load(open('evals/DESIGN-AND-RSI-EVAL-RECEIPT.json'))
new = json.load(open('/tmp/DESIGN-AND-RSI-EVAL-RECEIPT.json'))
old.pop('ts', None); new.pop('ts', None)
print('MATCH' if old == new else 'DIFF')
"
```

A `MATCH` means the committed `DESIGN-AND-RSI-EVAL-RECEIPT.json` is an
exact, deterministic product of the current packs, receipts, host
surfaces, and guard. A `DIFF` means at least one input (a manifest, an
eval receipt, a surface, the guard, a GraderFab record, or the MogFarm
ledger) changed since the receipt was produced; regenerate the receipt
in place with the plain command above and review the diff before
committing it. Do not hand-edit the receipt: always regenerate it by
running `design_and_rsi_evals.py`.
