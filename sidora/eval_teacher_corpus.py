#!/usr/bin/env python3
"""Deterministic evaluator for teacher-distillation corpus JSONL.

Schema (one JSON object per line)::

    {
      "id": "t-001",
      "pack": "deep-ml-rl-rsi-models",
      "split": "dev",
      "prompt": "...",
      "oracle_outcome": true,
      "source_hash": "<sha256 hex of the oracle source artifact>",
      "trajectory_hash": "<sha256 hex, see below>"
    }

Extra fields are allowed and participate in the trajectory hash.

Canonical trajectory hash:
    ``trajectory_hash`` is the SHA-256 hex digest of the canonical JSON
    encoding (``json.dumps(..., sort_keys=True, separators=(",", ":"),
    ensure_ascii=False)`` encoded as UTF-8) of the whole row with the
    ``trajectory_hash`` key removed. Recomputing it therefore needs no
    builder-specific field list: any field present on the row is hashed,
    and the hash field itself is excluded.

The evaluator recomputes every ``trajectory_hash``, reports per-pack and
per-split counts and pass rates, duplicate ids, and cross-split leakage
(the same id, ``source_hash``, or normalized prompt appearing in more
than one split). It emits a sorted-key JSON report to stdout, or to
``--out`` when given, and exits nonzero on hash mismatch, leakage,
duplicate ids, missing fields, malformed JSONL, unreadable inputs, or
an empty corpus. ``--strict`` additionally rejects unknown split names,
unrecognized oracle outcomes, and hashes that are not lowercase
64-character hex digests.

Determinism: the report contains no timestamps and no absolute paths
(only input basenames), every list is sorted, and the JSON is serialized
with sorted keys, so identical inputs produce byte-identical reports
regardless of input file order or ``PYTHONHASHSEED``.

Stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys

REQUIRED_FIELDS = (
    "id",
    "pack",
    "split",
    "prompt",
    "oracle_outcome",
    "source_hash",
    "trajectory_hash",
)

STRING_FIELDS = ("id", "pack", "split", "prompt", "source_hash", "trajectory_hash")

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

_PASS_WORDS = {"pass", "passed", "ok", "success", "succeeded", "true", "1", "yes"}
_FAIL_WORDS = {"fail", "failed", "failure", "error", "false", "0", "no"}
_ALLOWED_SPLITS = {
    "dev",
    "train",
    "training",
    "unseen",
    "test",
    "heldout",
    "holdout",
    "validation",
    "val",
}


def canonical_json(obj: object) -> str:
    """Serialize ``obj`` canonically: sorted keys, tight separators."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def compute_trajectory_hash(row: dict) -> str:
    """Return the SHA-256 hex digest of ``row`` without ``trajectory_hash``."""
    payload = {key: value for key, value in row.items() if key != "trajectory_hash"}
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def norm_prompt(prompt: str) -> str:
    """Normalize a prompt for leakage comparison (lowercase, collapsed space)."""
    return " ".join(prompt.strip().lower().split())


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(norm_prompt(prompt).encode("utf-8")).hexdigest()


def _oracle_passed(value: object) -> bool:
    """Interpret an oracle outcome as pass or not-pass."""
    if value is True:
        return True
    if isinstance(value, str):
        return value.strip().lower() in _PASS_WORDS
    if isinstance(value, dict):
        for key in ("passed", "pass", "ok", "success"):
            if key in value:
                return _oracle_passed(value[key])
        for key in ("outcome", "result", "status", "verdict"):
            if key in value:
                return _oracle_passed(value[key])
    return False


def _oracle_recognized(value: object) -> bool:
    """Return True when the outcome has a recognizable pass/fail meaning."""
    if isinstance(value, bool):
        return True
    if isinstance(value, str):
        word = value.strip().lower()
        return word in _PASS_WORDS or word in _FAIL_WORDS
    if isinstance(value, dict):
        for key in ("passed", "pass", "ok", "success", "outcome", "result", "status", "verdict"):
            if key in value:
                return _oracle_recognized(value[key])
    return False


def _error(code: str, filename: str, line, message: str, row_id=None) -> dict:
    entry = {"code": code, "file": filename, "line": line, "message": message}
    if row_id is not None:
        entry["id"] = row_id
    return entry


def load_jsonl(path: pathlib.Path):
    """Load one JSONL file, returning (rows, errors).

    Rows are ``{"file": basename, "line": int, "row": dict}`` mappings in
    file order. Malformed lines, non-object rows, unreadable files, and
    invalid UTF-8 become error entries instead of raising, so a report is
    still emitted for bad inputs.
    """
    name = pathlib.Path(path).name
    rows: list[dict] = []
    errors: list[dict] = []
    p = pathlib.Path(path)
    if not p.is_file():
        errors.append(_error("unreadable_input", name, 0, "input file is missing or not a regular file"))
        return rows, errors
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        errors.append(_error("invalid_utf8", name, 0, "input is not valid UTF-8: " + exc.reason))
        return rows, errors
    except OSError as exc:
        errors.append(_error("unreadable_input", name, 0, "cannot read input: " + (exc.strerror or "I/O error")))
        return rows, errors
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            errors.append(_error("malformed_jsonl", name, lineno, "malformed JSONL: " + exc.msg))
            continue
        if not isinstance(parsed, dict):
            errors.append(_error("malformed_jsonl", name, lineno, "expected a JSON object per line"))
            continue
        rows.append({"file": name, "line": lineno, "row": parsed})
    return rows, errors


def _blank_bucket() -> dict:
    return {"count": 0, "passed": 0, "pass_rate": 0.0}


def evaluate_paths(paths, *, strict: bool = False) -> dict:
    """Evaluate teacher corpus files at ``paths`` and return the report dict."""
    errors: list[dict] = []
    hash_mismatches: list[dict] = []
    per_pack: dict[str, dict] = {}
    per_split: dict[str, dict] = {}
    id_counts: dict[str, int] = {}
    # leakage key -> {"kind": str, "key": str, "splits": set[str]}
    leakage_keys: dict[tuple[str, str], dict] = {}
    total_rows = 0
    passed_rows = 0
    invalid_row_indexes: set[int] = set()

    def note_leakage(kind: str, key: str, split: str) -> None:
        if not key:
            return
        entry = leakage_keys.setdefault((kind, key), {"kind": kind, "key": key, "splits": set()})
        entry["splits"].add(split)

    input_names: list[str] = []
    for path in paths:
        input_names.append(pathlib.Path(path).name)
        rows, load_errors = load_jsonl(pathlib.Path(path))
        errors.extend(load_errors)
        for item in rows:
            row = item["row"]
            filename = item["file"]
            line = item["line"]
            row_index = total_rows
            total_rows += 1
            row_id = row.get("id") if isinstance(row.get("id"), str) else None

            row_errors_before = len(errors)

            for field in REQUIRED_FIELDS:
                if field not in row or row[field] is None:
                    invalid_row_indexes.add(row_index)
                    errors.append(
                        _error("missing_field", filename, line, "missing required field: " + field, row_id)
                    )
            for field in STRING_FIELDS:
                if field in row and row[field] is not None:
                    if not isinstance(row[field], str) or not row[field].strip():
                        invalid_row_indexes.add(row_index)
                        errors.append(
                            _error(
                                "invalid_field",
                                filename,
                                line,
                                "field must be a non-empty string: " + field,
                                row_id,
                            )
                        )
            if "oracle_outcome" in row and row["oracle_outcome"] is not None:
                if not isinstance(row["oracle_outcome"], (bool, str, dict)):
                    invalid_row_indexes.add(row_index)
                    errors.append(
                        _error(
                            "invalid_field",
                            filename,
                            line,
                            "field must be a boolean, string, or object: oracle_outcome",
                            row_id,
                        )
                    )
                elif strict and not _oracle_recognized(row["oracle_outcome"]):
                    invalid_row_indexes.add(row_index)
                    errors.append(
                        _error(
                            "unrecognized_oracle_outcome",
                            filename,
                            line,
                            "unrecognized oracle_outcome value",
                            row_id,
                        )
                    )

            split_value = row.get("split") if isinstance(row.get("split"), str) else ""
            if strict and split_value and split_value.strip().lower() not in _ALLOWED_SPLITS:
                invalid_row_indexes.add(row_index)
                errors.append(
                    _error("unknown_split", filename, line, "unknown split: " + split_value, row_id)
                )
            if strict:
                for field in ("source_hash", "trajectory_hash"):
                    value = row.get(field)
                    if isinstance(value, str) and value.strip() and not _HEX64_RE.match(value):
                        invalid_row_indexes.add(row_index)
                        errors.append(
                            _error(
                                "invalid_hash_format",
                                filename,
                                line,
                                "field must be a lowercase sha256 hex digest: " + field,
                                row_id,
                            )
                        )

            actual_hash = row.get("trajectory_hash")
            if isinstance(actual_hash, str) and actual_hash.strip():
                expected_hash = compute_trajectory_hash(row)
                if actual_hash.lower() != expected_hash:
                    invalid_row_indexes.add(row_index)
                    mismatch = {
                        "expected": expected_hash,
                        "actual": actual_hash,
                        "file": filename,
                        "line": line,
                    }
                    if row_id is not None:
                        mismatch["id"] = row_id
                    hash_mismatches.append(mismatch)
                    errors.append(
                        _error("hash_mismatch", filename, line, "trajectory_hash mismatch", row_id)
                    )

            if row_id:
                id_counts[row_id] = id_counts.get(row_id, 0) + 1
            if isinstance(row.get("source_hash"), str):
                note_leakage("source_hash", row["source_hash"], split_value)
            if row_id:
                note_leakage("id", row_id, split_value)
            if isinstance(row.get("prompt"), str) and row["prompt"].strip():
                note_leakage("prompt_hash", prompt_hash(row["prompt"]), split_value)

            passed = _oracle_passed(row.get("oracle_outcome"))
            if passed:
                passed_rows += 1
            pack_value = row.get("pack") if isinstance(row.get("pack"), str) and row["pack"].strip() else None
            if pack_value is not None:
                bucket = per_pack.setdefault(pack_value, _blank_bucket())
                bucket["count"] += 1
                if passed:
                    bucket["passed"] += 1
            if split_value.strip():
                bucket = per_split.setdefault(split_value, _blank_bucket())
                bucket["count"] += 1
                if passed:
                    bucket["passed"] += 1

            if len(errors) > row_errors_before:
                invalid_row_indexes.add(row_index)

    duplicate_ids = sorted(row_id for row_id, count in id_counts.items() if count > 1)
    duplicate_row_count = sum(count - 1 for count in id_counts.values() if count > 1)
    if duplicate_ids:
        errors.append(
            _error(
                "duplicate_id",
                "",
                0,
                "duplicate ids present: " + ", ".join(duplicate_ids[:20]),
            )
        )

    leaking = [entry for entry in leakage_keys.values() if len(entry["splits"]) > 1]
    cross_split_ids = sorted(e["key"] for e in leaking if e["kind"] == "id")
    cross_split_source_hashes = sorted(e["key"] for e in leaking if e["kind"] == "source_hash")
    cross_split_prompt_hashes = sorted(e["key"] for e in leaking if e["kind"] == "prompt_hash")
    cross_split_count = len(leaking)
    if leaking:
        errors.append(
            _error(
                "cross_split_leakage",
                "",
                0,
                "cross-split leakage keys present: " + str(cross_split_count),
            )
        )

    if total_rows == 0:
        errors.append(_error("empty_corpus", "", 0, "no teacher corpus rows found"))

    for bucket in list(per_pack.values()) + list(per_split.values()):
        bucket["pass_rate"] = round(bucket["passed"] / bucket["count"], 6) if bucket["count"] else 0.0

    errors.sort(key=lambda e: (e["file"], e["line"], e["code"], e.get("id", ""), e["message"]))
    hash_mismatches.sort(key=lambda m: (m["file"], m["line"], m.get("id", "")))

    ok = not errors and not hash_mismatches and cross_split_count == 0 and not duplicate_ids

    return {
        "counts": {
            "duplicate_id_count": len(duplicate_ids),
            "duplicate_row_count": duplicate_row_count,
            "hash_mismatch_count": len(hash_mismatches),
            "passed_rows": passed_rows,
            "total_rows": total_rows,
            "valid_rows": total_rows - len(invalid_row_indexes),
        },
        "cross_split_leakage": {
            "count": cross_split_count,
            "ids": cross_split_ids,
            "prompt_hashes": cross_split_prompt_hashes,
            "source_hashes": cross_split_source_hashes,
        },
        "cross_split_leakage_count": cross_split_count,
        "duplicate_id_count": len(duplicate_ids),
        "duplicate_ids": duplicate_ids,
        "duplicate_row_count": duplicate_row_count,
        "empty": total_rows == 0,
        "errors": errors,
        "hash_mismatches": hash_mismatches,
        "inputs": sorted(input_names),
        "ok": ok,
        "per_pack": per_pack,
        "per_split": per_split,
        "total_rows": total_rows,
    }


def render_report(report: dict) -> str:
    """Serialize a report deterministically (sorted keys, trailing newline)."""
    return json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministically evaluate a teacher-distillation corpus JSONL."
    )
    parser.add_argument(
        "--input",
        action="append",
        default=[],
        metavar="PATH",
        help="teacher corpus JSONL file (repeatable)",
    )
    parser.add_argument(
        "--out",
        default=None,
        metavar="PATH",
        help="write the JSON report to this file instead of stdout",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="also reject unknown splits, unrecognized oracle outcomes, and non-hex64 hashes",
    )
    args = parser.parse_args(argv)

    if args.input:
        report = evaluate_paths(args.input, strict=args.strict)
    else:
        report = evaluate_paths([], strict=args.strict)
        report["errors"].insert(
            0, _error("missing_input", "", 0, "no --input files provided")
        )
        report["errors"].sort(key=lambda e: (e["file"], e["line"], e["code"], e.get("id", ""), e["message"]))
        report["ok"] = False

    text = render_report(report)
    if args.out:
        try:
            out_path = pathlib.Path(args.out)
            if out_path.parent and str(out_path.parent) not in ("", "."):
                out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(text, encoding="utf-8")
        except OSError as exc:
            print("cannot write report to " + out_path.name + ": " + (exc.strerror or "I/O error"), file=sys.stderr)
            return 1
    else:
        sys.stdout.write(text)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
