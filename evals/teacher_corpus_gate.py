#!/usr/bin/env python3
"""Fail-closed gate for teacher-distillation corpus JSONL.

This gate reuses the scoring semantics of the two neighbouring tools
instead of re-inventing them, so thresholds and hashes cannot drift:

* ``evals/teacher_oracle_grader.py`` decides per-record verdicts
  (pass / fail / corrupt).  Schema validity, trajectory-hash integrity
  and oracle consistency all come from ``classify_record`` there.
* ``sidora/eval_teacher_corpus.py`` supplies the canonical hash helpers
  and the prompt/source normalisation used for cross-split leakage.

Gate checks (all must pass for exit 0):

1. schema: no record is ``corrupt`` under the oracle grader (required
   fields present and well typed, non-empty prompt, recognized oracle
   outcome, trajectory hash well formed and matching recomputation),
   and every ``split`` is a known split name.
2. oracle_pass_rate: grader ``pass`` verdicts divided by parsed rows
   must be at least ``--min-pass-rate`` (default
   ``DEFAULT_MIN_PASS_RATE``).
3. duplicate_ids: no canonical trajectory id appears more than once.
4. determinism: ``source_hash`` and ``trajectory_hash`` are present,
   lowercase sha256 hex digests, the recomputed trajectory hash
   matches, and no trajectory hash is repeated.
5. leakage: no id, ``source_hash`` or normalized prompt hash appears
   in more than one split.  The dev/unseen subset (same key in both
   ``dev`` and ``unseen``) is reported separately.

Exit codes: 0 when every gate passes, 1 on any gate failure, 2 on
malformed input (missing or unreadable file, invalid UTF-8, a JSONL
line that is not valid JSON or not a JSON object, no --input, or an
empty corpus).  A JSON report is emitted to stdout, or to ``--report``
(alias ``--out``), in all of those cases; identical inputs produce
byte-identical reports (sorted keys, sorted lists, basenames only,
no timestamps).  Stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import pathlib
import re
import sys

SCHEMA = "mogos.teacher-corpus-gate/1"

# Single pinned threshold for this gate.  The oracle grader itself has
# no pass-rate threshold (it is per-record), so the gate owns exactly
# one constant here rather than copying one from elsewhere.
DEFAULT_MIN_PASS_RATE = 0.9
MIN_PASS_RATE = DEFAULT_MIN_PASS_RATE
DEFAULT_THRESHOLD = DEFAULT_MIN_PASS_RATE

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

# Determinism-bearing fields: both must be valid sha256 hex digests.
DETERMINISM_FIELDS = ("source_hash", "trajectory_hash")

# Fallback split vocabulary, used only if the evaluator module cannot
# be loaded; mirrors sidora/eval_teacher_corpus.py _ALLOWED_SPLITS.
_FALLBACK_ALLOWED_SPLITS = {
    "dev", "train", "training", "unseen", "test",
    "heldout", "holdout", "validation", "val",
}


def _load_sibling(module_name: str, relative: str):
    """Load a neighbouring module by path, or return None."""
    path = pathlib.Path(__file__).resolve().parent / relative
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_GRADER = _load_sibling("_teacher_corpus_gate_oracle_grader", "teacher_oracle_grader.py")
_EVAL = _load_sibling(
    "_teacher_corpus_gate_eval_corpus",
    pathlib.Path("..") / "sidora" / "eval_teacher_corpus.py",
)

# Re-export the shared canonical helpers so fixtures and callers use
# exactly the same hashing as the grader and the evaluator.
if _GRADER is not None:
    canonical_json = _GRADER.canonical_json
    compute_trajectory_hash = _GRADER.compute_trajectory_hash
    classify_record = _GRADER.classify_record
    _FIELD_ALIASES = getattr(_GRADER, "_FIELD_ALIASES", {})
else:  # pragma: no cover - exercised only if the grader file is absent
    def canonical_json(obj):
        return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def compute_trajectory_hash(row):
        payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
        return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()

    classify_record = None

if _EVAL is not None:
    prompt_hash = _EVAL.prompt_hash
    norm_prompt = _EVAL.norm_prompt
    _ALLOWED_SPLITS = set(getattr(_EVAL, "_ALLOWED_SPLITS", _FALLBACK_ALLOWED_SPLITS))
else:  # pragma: no cover - exercised only if the evaluator file is absent
    def norm_prompt(prompt):
        return " ".join(prompt.strip().lower().split())

    def prompt_hash(prompt):
        return hashlib.sha256(norm_prompt(prompt).encode("utf-8")).hexdigest()

    _ALLOWED_SPLITS = set(_FALLBACK_ALLOWED_SPLITS)

_ID_ALIASES = _FIELD_ALIASES.get("id", ("id", "trajectory_id", "record_id", "task_id")) if _FIELD_ALIASES else ("id", "trajectory_id", "record_id", "task_id")


def _canonical_id(row: dict):
    for name in _ID_ALIASES:
        if name in row:
            value = row[name]
            return value if isinstance(value, str) and value.strip() else None
    return None


def _norm_split(row: dict) -> str:
    value = row.get("split")
    return value.strip().lower() if isinstance(value, str) else ""


def _fallback_classify(row: dict, line: int, filename: str) -> dict:
    """Minimal stand-in used only when the oracle grader is absent."""
    reasons = []
    for field in ("id", "pack", "split", "prompt", "oracle_outcome", "source_hash", "trajectory_hash"):
        if field not in row or row[field] is None:
            reasons.append("missing_field:" + field)
    if isinstance(row.get("prompt"), str) and not row["prompt"].strip():
        reasons.append("empty_prompt")
    actual = row.get("trajectory_hash")
    if isinstance(actual, str) and actual.strip():
        if actual.lower() != compute_trajectory_hash(row):
            reasons.append("hash_mismatch")
    passed = row.get("oracle_outcome") is True
    verdict = "corrupt" if reasons else ("pass" if passed else "fail")
    return {
        "id": _canonical_id(row),
        "pack": row.get("pack") if isinstance(row.get("pack"), str) else None,
        "split": row.get("split") if isinstance(row.get("split"), str) else None,
        "line": line,
        "file": filename,
        "verdict": verdict,
        "reason_code": reasons[0].split(":", 1)[0] if reasons else "ok",
        "reasons": reasons,
    }


def _classify(row: dict, line: int, filename: str) -> dict:
    if classify_record is not None:
        return classify_record(row, line=line, filename=filename)
    return _fallback_classify(row, line, filename)


def _load_rows(path):
    """Return (items, malformed_errors) for one JSONL file.

    Items are (basename, lineno, row) for every parseable object line.
    Malformed lines, non-object lines, unreadable files and invalid
    UTF-8 become error entries (exit 2 material) instead of raising.
    """
    p = pathlib.Path(path)
    name = p.name
    items = []
    errors = []
    if not p.is_file():
        errors.append({"code": "unreadable_input", "file": name, "line": 0,
                       "message": "input file is missing or not a regular file"})
        return items, errors
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        errors.append({"code": "invalid_utf8", "file": name, "line": 0,
                       "message": "input is not valid UTF-8: " + exc.reason})
        return items, errors
    except OSError as exc:
        errors.append({"code": "unreadable_input", "file": name, "line": 0,
                       "message": "cannot read input: " + (exc.strerror or "I/O error")})
        return items, errors
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            errors.append({"code": "malformed_jsonl", "file": name, "line": lineno,
                           "message": "malformed JSONL: " + exc.msg})
            continue
        if not isinstance(parsed, dict):
            errors.append({"code": "malformed_jsonl", "file": name, "line": lineno,
                           "message": "expected a JSON object per line"})
            continue
        items.append((name, lineno, parsed))
    return items, errors


def evaluate_corpus(paths, *, min_pass_rate: float = DEFAULT_MIN_PASS_RATE) -> dict:
    """Grade corpus files at ``paths`` and return the gate report dict.

    The report always carries ``exit_code``: 2 when any malformed-input
    error was seen (or the corpus is empty), else 1 when any gate
    fails, else 0.  ``ok`` is True only for exit code 0.
    """
    if not (0.0 <= float(min_pass_rate) <= 1.0):
        raise ValueError("min_pass_rate must be between 0.0 and 1.0")
    threshold = float(min_pass_rate)

    malformed_errors: list[dict] = []
    records: list[dict] = []
    rows: list[tuple[str, int, dict]] = []
    input_names: list[str] = []
    for path in paths:
        input_names.append(pathlib.Path(path).name)
        items, errors = _load_rows(path)
        malformed_errors.extend(errors)
        for filename, line, row in items:
            rows.append((filename, line, row))
            records.append(_classify(row, line, filename))

    total = len(rows)
    if total == 0 and not malformed_errors:
        malformed_errors.append({"code": "empty_corpus", "file": "", "line": 0,
                                 "message": "no teacher corpus rows found"})

    counts = {"pass": 0, "fail": 0, "corrupt": 0, "total": total}
    for rec in records:
        counts[rec["verdict"]] = counts.get(rec["verdict"], 0) + 1
    pass_rate = round(counts["pass"] / total, 6) if total else 0.0

    # Schema gate: no corrupt verdicts, and only known split names.
    unknown_splits = sorted({
        _norm_split(row) for _, _, row in rows
        if _norm_split(row) and _norm_split(row) not in _ALLOWED_SPLITS
    })
    schema_passed = counts["corrupt"] == 0 and not unknown_splits

    # Duplicate canonical trajectory ids.
    id_counts: dict[str, int] = {}
    for _, _, row in rows:
        rid = _canonical_id(row)
        if rid:
            id_counts[rid] = id_counts.get(rid, 0) + 1
    duplicate_ids = sorted(rid for rid, n in id_counts.items() if n > 1)

    # Determinism fields: hex64 shape, hash recomputation, uniqueness.
    determinism_errors: list[dict] = []
    traj_counts: dict[str, int] = {}
    for filename, line, row in rows:
        rid = _canonical_id(row)
        for field in DETERMINISM_FIELDS:
            value = row.get(field)
            if not isinstance(value, str) or not _HEX64_RE.match(value or ""):
                entry = {"code": "invalid_determinism_field", "file": filename,
                         "line": line, "field": field,
                         "message": "field must be a lowercase sha256 hex digest: " + field}
                if rid:
                    entry["id"] = rid
                determinism_errors.append(entry)
        actual = row.get("trajectory_hash")
        if isinstance(actual, str) and actual.strip() and _HEX64_RE.match(actual):
            traj_counts[actual] = traj_counts.get(actual, 0) + 1
            if actual != compute_trajectory_hash(row):
                entry = {"code": "hash_mismatch", "file": filename, "line": line,
                         "message": "trajectory_hash mismatch"}
                if rid:
                    entry["id"] = rid
                determinism_errors.append(entry)
    duplicate_trajectory_hashes = sorted(h for h, n in traj_counts.items() if n > 1)
    determinism_passed = not determinism_errors and not duplicate_trajectory_hashes

    # Leakage: same id / source_hash / normalized prompt in >1 split,
    # with the dev-vs-unseen subset broken out.
    leakage_keys: dict[tuple[str, str], set] = {}

    def note(kind: str, key: str, split: str) -> None:
        if key and split:
            leakage_keys.setdefault((kind, key), set()).add(split)

    for _, _, row in rows:
        split = _norm_split(row)
        rid = _canonical_id(row)
        if rid:
            note("id", rid, split)
        source = row.get("source_hash")
        if isinstance(source, str) and source.strip():
            note("source_hash", source, split)
        prompt = row.get("prompt")
        if isinstance(prompt, str) and prompt.strip():
            note("prompt_hash", prompt_hash(prompt), split)

    leaking = [
        {"kind": kind, "key": key, "splits": sorted(splits)}
        for (kind, key), splits in sorted(leakage_keys.items())
        if len(splits) > 1
    ]
    dev_unseen = [e for e in leaking if {"dev", "unseen"} <= set(e["splits"])]
    leakage_passed = not leaking

    gates = {
        "schema": {"passed": schema_passed, "corrupt_rows": counts["corrupt"],
                   "unknown_splits": unknown_splits},
        "oracle_pass_rate": {"passed": total > 0 and pass_rate >= threshold,
                             "pass_rate": pass_rate, "min_pass_rate": threshold,
                             "passed_rows": counts["pass"], "total_rows": total},
        "duplicate_ids": {"passed": not duplicate_ids, "duplicate_ids": duplicate_ids},
        "determinism": {"passed": determinism_passed, "errors": determinism_errors,
                        "duplicate_trajectory_hashes": duplicate_trajectory_hashes},
        "leakage": {"passed": leakage_passed, "count": len(leaking),
                    "entries": leaking},
        "dev_unseen_leakage": {"passed": not dev_unseen, "count": len(dev_unseen),
                               "entries": dev_unseen},
    }

    if malformed_errors:
        exit_code = 2
    elif not all(g["passed"] for g in gates.values()):
        exit_code = 1
    else:
        exit_code = 0

    malformed_errors.sort(key=lambda e: (e["file"], e["line"], e["code"], e["message"]))
    records.sort(key=lambda r: (r.get("file") or "", r.get("line") or 0,
                                r.get("id") or "", r.get("verdict") or ""))

    return {
        "schema": SCHEMA,
        "ok": exit_code == 0,
        "exit_code": exit_code,
        "inputs": sorted(input_names),
        "counts": counts,
        "total_rows": total,
        "oracle_pass_rate": pass_rate,
        "min_pass_rate": threshold,
        "duplicate_ids": duplicate_ids,
        "duplicate_trajectory_hashes": duplicate_trajectory_hashes,
        "unknown_splits": unknown_splits,
        "malformed_errors": malformed_errors,
        "determinism_errors": determinism_errors,
        "cross_split_leakage": {
            "count": len(leaking),
            "ids": sorted(e["key"] for e in leaking if e["kind"] == "id"),
            "prompt_hashes": sorted(e["key"] for e in leaking if e["kind"] == "prompt_hash"),
            "source_hashes": sorted(e["key"] for e in leaking if e["kind"] == "source_hash"),
            "entries": leaking,
        },
        "dev_unseen_leakage": {
            "count": len(dev_unseen),
            "entries": dev_unseen,
        },
        "gates": gates,
        "records": records,
    }


# Compatibility aliases for importers using other conventional names.
gate_paths = evaluate_corpus
evaluate_paths = evaluate_corpus
build_report = evaluate_corpus


def render_report(report: dict) -> str:
    """Serialize a report deterministically (sorted keys, trailing newline)."""
    return json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-closed gate for teacher-distillation corpus JSONL."
    )
    parser.add_argument(
        "--input", action="append", required=True, metavar="PATH",
        help="teacher corpus JSONL file (repeatable)",
    )
    parser.add_argument(
        "--report", "--out", dest="report", default=None, metavar="PATH",
        help="write the JSON report to this file instead of stdout",
    )
    parser.add_argument(
        "--min-pass-rate", type=float, default=DEFAULT_MIN_PASS_RATE, metavar="RATE",
        help="minimum grader pass rate required (default %(default)s)",
    )
    args = parser.parse_args(argv)

    if not (0.0 <= args.min_pass_rate <= 1.0):
        parser.error("--min-pass-rate must be between 0.0 and 1.0")

    report_path = pathlib.Path(args.report) if args.report else None
    if report_path is not None and report_path.exists() and report_path.is_dir():
        print("cannot write report to " + report_path.name + ": path is a directory",
              file=sys.stderr)
        return 2

    report = evaluate_corpus(args.input, min_pass_rate=args.min_pass_rate)
    text = render_report(report)
    if report_path is not None:
        try:
            if report_path.parent and str(report_path.parent) not in ("", "."):
                report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(text, encoding="utf-8")
        except OSError as exc:
            print("cannot write report to " + report_path.name + ": " + (exc.strerror or "I/O error"),
                  file=sys.stderr)
            return 2
    else:
        sys.stdout.write(text)
    return int(report["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
