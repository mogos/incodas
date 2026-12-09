#!/usr/bin/env python3
"""Deterministic 3-way discriminative grader for teacher trajectories.

Input schema (one JSON object per line, aligned with
``sidora/eval_teacher_corpus.py``)::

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
Common aliases are accepted for the identity fields (``slug`` for
``pack``, ``trajectory_id``/``record_id``/``task_id`` for ``id``), but
the canonical names above are what the corpus builder emits.

Canonical trajectory hash: SHA-256 hex digest of the canonical JSON
encoding (``json.dumps(..., sort_keys=True, separators=(",", ":"),
ensure_ascii=False)`` encoded as UTF-8) of the whole row with the
``trajectory_hash`` key removed.

Three-way classification per record:

  * ``pass``: every required field is present and well typed, the
    prompt is non-empty, the recomputed ``trajectory_hash`` matches,
    and ``oracle_outcome`` is a recognized pass that is consistent
    with every other oracle-bearing field on the record.
  * ``fail``: the record is structurally sound and hash-consistent,
    but the oracle says the trajectory failed, or oracle-bearing
    fields on the record disagree with each other (oracle mismatch).
  * ``corrupt``: a required field is missing, a field has a malformed
    type or an empty value (including an empty prompt), a hash field
    is malformed, the ``trajectory_hash`` does not match its
    recomputation, or the ``oracle_outcome`` value is unrecognized.

Corrupt always outranks fail: hash and type integrity are checked
before oracle semantics, so a tampered record can never hide behind
an oracle verdict. Each non-pass record carries a stable primary
``reason_code`` plus a ``reasons`` list of detailed codes.

CLI: ``--input JSONL`` (repeatable) with optional ``--out report.json``
and ``--strict``. The report contains sorted counts by pack, split,
and verdict, and a deterministically sorted per-record verdict list.
Without ``--strict`` the CLI exits 0 after emitting the report even
when fail/corrupt records exist; with ``--strict`` it exits 1 when
any fail or corrupt record exists. A missing, unreadable, or
non-UTF-8 input file (or an ``--out`` path that is a directory) is a
CLI error and exits 2 without creating an output file. Malformed
JSONL lines are data, not CLI errors: each becomes a corrupt record.

Determinism: no timestamps, no absolute paths (input basenames only),
sorted keys and sorted lists everywhere, so identical inputs produce
byte-identical reports regardless of row order or PYTHONHASHSEED.
Stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import sys
import tempfile

SCHEMA = "mogos.teacher-oracle-grader/1"

REQUIRED_FIELDS = (
    "id",
    "pack",
    "split",
    "prompt",
    "oracle_outcome",
    "source_hash",
    "trajectory_hash",
)

# Alias spellings accepted for the identity fields. Canonical names win
# when both are present.
_FIELD_ALIASES = {
    "id": ("id", "trajectory_id", "record_id", "task_id"),
    "pack": ("pack", "pack_slug", "slug"),
    "split": ("split",),
    "prompt": ("prompt",),
    "oracle_outcome": ("oracle_outcome", "oracle_result", "oracle_verdict"),
    "source_hash": ("source_hash",),
    "trajectory_hash": ("trajectory_hash",),
}

_STRING_FIELDS = ("id", "pack", "split", "prompt", "source_hash", "trajectory_hash")

# Extra oracle-bearing fields cross-checked against oracle_outcome when
# present with a recognizable meaning. expected_* fields state what the
# oracle outcome must be; verdict-like fields must agree with it.
_EXPECTED_FIELDS = ("expected_outcome", "expected_passed", "expected_oracle_outcome")
_RC_FIELDS = ("oracle_rc", "oracle_exit_code", "oracle_returncode")
_AGREE_BOOL_FIELDS = ("oracle_passed", "passed")
_AGREE_OUTCOME_FIELDS = ("outcome", "result", "verdict")

_PASS_WORDS = {"pass", "passed", "ok", "success", "succeeded", "true", "1", "yes"}
_FAIL_WORDS = {"fail", "failed", "failure", "error", "false", "0", "no"}
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

VERDICTS = ("pass", "fail", "corrupt")


def canonical_json(obj: object) -> str:
    """Serialize ``obj`` canonically: sorted keys, tight separators."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def compute_trajectory_hash(row: dict) -> str:
    """Return the SHA-256 hex digest of ``row`` without ``trajectory_hash``."""
    payload = {key: value for key, value in row.items() if key != "trajectory_hash"}
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _field(row: dict, canonical: str):
    """Return (present, value) for a canonical field, honoring aliases."""
    for name in _FIELD_ALIASES[canonical]:
        if name in row:
            return True, row[name]
    return False, None


def normalize_oracle_outcome(value: object):
    """Return ``"pass"``, ``"fail"``, or None when unrecognized.

    Booleans pass through directly, integers 1/0 are pass/fail, strings
    are matched case-insensitively against pass/fail vocabularies, and
    objects are resolved through their known oracle-bearing keys in a
    fixed precedence order.
    """
    if isinstance(value, bool):
        return "pass" if value else "fail"
    if isinstance(value, int):
        if value == 1:
            return "pass"
        if value == 0:
            return "fail"
        return None
    if isinstance(value, str):
        word = value.strip().lower()
        if word in _PASS_WORDS:
            return "pass"
        if word in _FAIL_WORDS:
            return "fail"
        return None
    if isinstance(value, dict):
        for key in ("passed", "pass", "ok", "success", "oracle_outcome",
                    "outcome", "result", "status", "verdict"):
            if key in value:
                resolved = normalize_oracle_outcome(value[key])
                if resolved is not None:
                    return resolved
        return None
    return None


def _reason_code_of(detailed: str) -> str:
    return detailed.split(":", 1)[0]


def classify_record(row: object, *, line: int = 0, filename: str = "") -> dict:
    """Classify one parsed record as pass, fail, or corrupt.

    Never mutates ``row``. ``line`` and ``filename`` are echoed into the
    verdict entry for reporting only.
    """
    record_id = None
    pack_value = None
    split_value = None
    if isinstance(row, dict):
        _, raw_id = _field(row, "id")
        if isinstance(raw_id, str) and raw_id.strip():
            record_id = raw_id
        _, raw_pack = _field(row, "pack")
        if isinstance(raw_pack, str) and raw_pack.strip():
            pack_value = raw_pack
        _, raw_split = _field(row, "split")
        if isinstance(raw_split, str) and raw_split.strip():
            split_value = raw_split

    def entry(verdict: str, reasons: list, expected_hash=None, actual_hash=None) -> dict:
        ordered = list(dict.fromkeys(reasons))
        out = {
            "id": record_id,
            "pack": pack_value,
            "split": split_value,
            "line": line,
            "file": filename,
            "verdict": verdict,
            "reason_code": _reason_code_of(ordered[0]) if ordered else "ok",
            "reasons": ordered,
            "expected_trajectory_hash": expected_hash,
            "actual_trajectory_hash": actual_hash,
        }
        return out

    if not isinstance(row, dict):
        return entry("corrupt", ["not_an_object"])

    corrupt_reasons: list[str] = []
    values: dict[str, object] = {}
    for field in REQUIRED_FIELDS:
        present, value = _field(row, field)
        values[field] = value
        if not present or value is None:
            corrupt_reasons.append("missing_field:" + field)

    for field in _STRING_FIELDS:
        present, value = _field(row, field)
        if not present or value is None:
            continue
        if not isinstance(value, str):
            corrupt_reasons.append("invalid_type:" + field)
        elif not value.strip():
            if field == "prompt":
                corrupt_reasons.append("empty_prompt")
            else:
                corrupt_reasons.append("empty_field:" + field)

    # oracle_outcome must have a recognized pass/fail meaning.
    outcome_norm = None
    if values["oracle_outcome"] is not None:
        raw_outcome = values["oracle_outcome"]
        if not isinstance(raw_outcome, (bool, int, str, dict)):
            corrupt_reasons.append("invalid_type:oracle_outcome")
        else:
            outcome_norm = normalize_oracle_outcome(raw_outcome)
            if outcome_norm is None:
                corrupt_reasons.append("unrecognized_oracle_outcome")

    # Cross-check subordinate oracle-bearing fields for type errors
    # (corrupt) and collect agreement targets for the fail check.
    agreement_targets: list[tuple[str, str]] = []  # (field, normalized)
    for field in _AGREE_BOOL_FIELDS + _EXPECTED_FIELDS:
        if field in row and row[field] is not None:
            if isinstance(row[field], bool):
                agreement_targets.append((field, "pass" if row[field] else "fail"))
            elif field in _EXPECTED_FIELDS and isinstance(row[field], (str, int, dict)):
                norm = normalize_oracle_outcome(row[field])
                if norm is not None:
                    agreement_targets.append((field, norm))
                else:
                    corrupt_reasons.append("unrecognized_oracle_outcome:" + field)
            else:
                corrupt_reasons.append("invalid_type:" + field)
    for field in _RC_FIELDS:
        if field in row and row[field] is not None:
            rc = row[field]
            if isinstance(rc, bool) or not isinstance(rc, int):
                corrupt_reasons.append("invalid_type:" + field)
            else:
                agreement_targets.append((field, "pass" if rc == 0 else "fail"))
    for field in _AGREE_OUTCOME_FIELDS:
        if field in row and isinstance(row[field], str):
            norm = normalize_oracle_outcome(row[field])
            if norm is not None:
                agreement_targets.append((field, norm))

    # Trajectory hash: format first, then recomputation.
    expected_hash = None
    actual_hash = values["trajectory_hash"] if isinstance(values["trajectory_hash"], str) else None
    if isinstance(values["trajectory_hash"], str) and values["trajectory_hash"].strip():
        candidate = values["trajectory_hash"]
        if not _HEX64_RE.match(candidate):
            corrupt_reasons.append("invalid_hash_format:trajectory_hash")
        expected_hash = compute_trajectory_hash(row)
        if candidate.lower() != expected_hash:
            corrupt_reasons.append("hash_mismatch")

    if corrupt_reasons:
        # Stable precedence for the primary code: missing, type, empty,
        # unrecognized oracle, hash format, then hash mismatch. The list
        # order above already follows that insertion order per class,
        # but sort stably by class rank to make it explicit.
        rank = {
            "missing_field": 0,
            "invalid_type": 1,
            "empty_prompt": 2,
            "empty_field": 2,
            "unrecognized_oracle_outcome": 3,
            "invalid_hash_format": 4,
            "hash_mismatch": 5,
            "not_an_object": 0,
        }
        corrupt_reasons.sort(key=lambda r: (rank.get(_reason_code_of(r), 9), r))
        return entry("corrupt", corrupt_reasons, expected_hash, actual_hash)

    # Structurally sound and hash-consistent: oracle semantics decide.
    fail_reasons: list[str] = []
    if outcome_norm != "pass":
        fail_reasons.append("oracle_mismatch:oracle_outcome_not_pass")
    for field, target in agreement_targets:
        if outcome_norm is not None and target != outcome_norm:
            fail_reasons.append("oracle_mismatch:inconsistent_field:" + field)
    if fail_reasons:
        return entry("fail", sorted(dict.fromkeys(fail_reasons)), expected_hash, actual_hash)

    return entry("pass", [], expected_hash, actual_hash)


# Compatibility aliases for importers using other conventional names.
grade_record = classify_record
classify_trajectory = classify_record
verdict_for_record = classify_record


def _blank_counts() -> dict:
    return {"pass": 0, "fail": 0, "corrupt": 0, "total": 0}


def _record_sort_key(rec: dict):
    return (rec.get("pack") or "", rec.get("split") or "", rec.get("id") or "",
            rec.get("verdict") or "", tuple(rec.get("reasons") or ()), rec.get("line") or 0)


def evaluate_rows(items) -> dict:
    """Build a report from ``(filename, line, row)`` items.

    ``row`` is the parsed JSON value, or the sentinel string produced
    by the JSONL reader for a malformed line.
    """
    records: list[dict] = []
    for filename, line, row in items:
        records.append(classify_record(row, line=line, filename=filename))
    records.sort(key=_record_sort_key)

    by_pack: dict[str, dict] = {}
    by_split: dict[str, dict] = {}
    by_verdict: dict[str, int] = {verdict: 0 for verdict in VERDICTS}
    for rec in records:
        by_verdict[rec["verdict"]] += 1
        if rec.get("pack") is not None:
            bucket = by_pack.setdefault(rec["pack"], _blank_counts())
            bucket[rec["verdict"]] += 1
            bucket["total"] += 1
        if rec.get("split") is not None:
            bucket = by_split.setdefault(rec["split"], _blank_counts())
            bucket[rec["verdict"]] += 1
            bucket["total"] += 1

    counts = {
        "pass": by_verdict["pass"],
        "fail": by_verdict["fail"],
        "corrupt": by_verdict["corrupt"],
        "total": len(records),
    }
    return {
        "schema": SCHEMA,
        "counts": counts,
        "by_pack": {k: by_pack[k] for k in sorted(by_pack)},
        "by_split": {k: by_split[k] for k in sorted(by_split)},
        "by_verdict": by_verdict,
        "counts_by_pack": {k: by_pack[k] for k in sorted(by_pack)},
        "counts_by_split": {k: by_split[k] for k in sorted(by_split)},
        "records": records,
        "total_records": len(records),
        "ok": counts["fail"] == 0 and counts["corrupt"] == 0,
    }


def read_jsonl_items(path: pathlib.Path):
    """Read one JSONL file into (filename, line, row) items.

    Malformed lines and non-object lines become corrupt marker rows
    handled by classify_record (a dict with a grader-internal marker
    key is avoided here; instead the raw ``None`` sentinel is mapped
    by evaluate_paths, see there). Raises ValueError naming only the
    basename for missing, non-file, non-UTF-8, or unreadable inputs.
    """
    p = pathlib.Path(path)
    name = p.name
    if not p.is_file():
        raise ValueError("input file is missing or not a regular file: " + name)
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("input is not valid UTF-8: " + name + ": " + exc.reason) from exc
    except OSError as exc:
        raise ValueError("cannot read input: " + name + ": " + (exc.strerror or "I/O error")) from exc
    items = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            items.append((name, lineno, _MalformedLine()))
            continue
        items.append((name, lineno, parsed))
    return items


class _MalformedLine:
    """Marker for a JSONL line that is not valid JSON."""

    pass


def evaluate_paths(paths, *, strict: bool = False) -> dict:
    """Grade every record in ``paths`` and return the report dict.

    ``strict`` is accepted for API symmetry with the CLI; verdicts do
    not depend on it, only the CLI exit code does. Raises ValueError
    (basename only) for missing or unreadable input files.
    """
    all_items = []
    input_names: list[str] = []
    for path in paths:
        input_names.append(pathlib.Path(path).name)
        all_items.extend(read_jsonl_items(pathlib.Path(path)))

    # Translate malformed-line markers into corrupt verdict entries
    # without routing them through classify_record's dict logic.
    items = []
    extra_records: list[dict] = []
    for filename, line, row in all_items:
        if isinstance(row, _MalformedLine):
            extra_records.append({
                "id": None,
                "pack": None,
                "split": None,
                "line": line,
                "file": filename,
                "verdict": "corrupt",
                "reason_code": "malformed_jsonl",
                "reasons": ["malformed_jsonl"],
                "expected_trajectory_hash": None,
                "actual_trajectory_hash": None,
            })
        else:
            items.append((filename, line, row))

    report = evaluate_rows(items)
    if extra_records:
        records = report["records"] + extra_records
        records.sort(key=_record_sort_key)
        report["records"] = records
        counts = _blank_counts()
        by_pack: dict[str, dict] = {}
        by_split: dict[str, dict] = {}
        for rec in records:
            by_verdict_key = rec["verdict"]
            counts[by_verdict_key] += 1
            counts["total"] += 1
            if rec.get("pack") is not None:
                bucket = by_pack.setdefault(rec["pack"], _blank_counts())
                bucket[by_verdict_key] += 1
                bucket["total"] += 1
            if rec.get("split") is not None:
                bucket = by_split.setdefault(rec["split"], _blank_counts())
                bucket[by_verdict_key] += 1
                bucket["total"] += 1
        report["counts"] = counts
        report["by_verdict"] = {"pass": counts["pass"], "fail": counts["fail"], "corrupt": counts["corrupt"]}
        report["by_pack"] = {k: by_pack[k] for k in sorted(by_pack)}
        report["by_split"] = {k: by_split[k] for k in sorted(by_split)}
        report["counts_by_pack"] = report["by_pack"]
        report["counts_by_split"] = report["by_split"]
        report["total_records"] = counts["total"]
        report["ok"] = counts["fail"] == 0 and counts["corrupt"] == 0
    report["inputs"] = sorted(input_names)
    return report


# Compatibility aliases.
grade_paths = evaluate_paths
evaluate_file = evaluate_paths
build_report = evaluate_paths


def render_report(report: dict) -> str:
    """Serialize a report deterministically (sorted keys, trailing newline)."""
    return json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def _atomic_write_text(path: pathlib.Path, text: str) -> None:
    path = pathlib.Path(path)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministically grade teacher trajectory JSONL records (pass/fail/corrupt)."
    )
    parser.add_argument(
        "--input",
        action="append",
        required=True,
        metavar="PATH",
        help="teacher trajectory JSONL file (repeatable)",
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
        help="exit nonzero when any fail or corrupt record exists",
    )
    args = parser.parse_args(argv)

    out_path = pathlib.Path(args.out) if args.out else None
    if out_path is not None and out_path.exists() and out_path.is_dir():
        parser.error("--out is an existing directory, not a file: " + out_path.name)

    try:
        report = evaluate_paths(args.input, strict=args.strict)
    except ValueError as exc:
        parser.error(str(exc))

    text = render_report(report)
    if out_path is not None:
        try:
            if out_path.parent and str(out_path.parent) not in ("", "."):
                out_path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_text(out_path, text)
        except OSError as exc:
            print("cannot write report to " + out_path.name + ": " + (exc.strerror or "I/O error"), file=sys.stderr)
            return 2
    else:
        sys.stdout.write(text)

    if args.strict and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
