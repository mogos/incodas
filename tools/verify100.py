"""Validate an optional verify100 receipt against its pack files.

The public function is read only and pure: it writes nothing and logs
nothing. An absent receipt is optional and yields no errors. A present
receipt must bind the exact bytes of the pack description, task file,
and result file.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import stat
import unicodedata
from pathlib import Path

__all__ = ["validate_verify100"]


_PACK_REL = "INCODA.md"
_RECEIPT_REL = "bench/verify100_receipt.json"
_TASKS_REL = "bench/unseen_100.jsonl"
_RESULTS_REL = "bench/verify100_results.jsonl"
_REQUIRED_RECEIPT_KEYS = (
    "slug",
    "total_tested",
    "passed",
    "failed",
    "pass_rate",
    "pass_rate_pct",
    "pack_sha256",
    "tasks_sha256",
    "results_sha256",
)
_HASH_FIELDS = (
    ("pack_sha256", _PACK_REL),
    ("tasks_sha256", _TASKS_REL),
    ("results_sha256", _RESULTS_REL),
)
_HEX_DIGITS = frozenset("0123456789abcdef")
_RATE_TOLERANCE = 1e-9
_PCT_TOLERANCE = 1e-7


class _DuplicateKeyError(ValueError):
    pass


class _NonfiniteError(ValueError):
    pass


def _object_without_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError(key)
        result[key] = value
    return result


def _reject_nonfinite_constant(value: str) -> object:
    raise _NonfiniteError(value)


def _parse_finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise _NonfiniteError(value)
    return number


def _loads_strict(text: str) -> object:
    return json.loads(
        text,
        object_pairs_hook=_object_without_duplicates,
        parse_constant=_reject_nonfinite_constant,
        parse_float=_parse_finite_float,
    )


def _is_int(value: object) -> bool:
    return type(value) is int


def _is_finite_number(value: object) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _read_regular_file(path: Path, rel: str, errors: list[str]) -> bytes | None:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        errors.append(f"{rel}: missing")
        return None
    except OSError:
        errors.append(f"{rel}: unreadable")
        return None
    if stat.S_ISLNK(info.st_mode):
        errors.append(f"{rel}: must not be a symlink")
        return None
    if not stat.S_ISREG(info.st_mode):
        errors.append(f"{rel}: must be a regular file")
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError:
        errors.append(f"{rel}: unreadable")
        return None
    try:
        with os.fdopen(descriptor, "rb") as handle:
            return handle.read()
    except OSError:
        errors.append(f"{rel}: unreadable")
        return None


def _decode_utf8(data: bytes, rel: str, errors: list[str]) -> str | None:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        errors.append(f"{rel}: must be valid UTF-8")
        return None


def _split_jsonl(text: str) -> list[str]:
    if not text:
        return []
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    return lines


def _load_jsonl(
    data: bytes, rel: str, errors: list[str]
) -> tuple[list[tuple[int, object]], bool]:
    text = _decode_utf8(data, rel, errors)
    if text is None:
        return [], False
    rows: list[tuple[int, object]] = []
    for line_number, line in enumerate(_split_jsonl(text), start=1):
        if not line.strip():
            errors.append(f"{rel}: blank row at line {line_number}")
            continue
        try:
            value = _loads_strict(line)
        except _DuplicateKeyError:
            errors.append(f"{rel}: duplicate JSON key at line {line_number}")
        except _NonfiniteError:
            errors.append(f"{rel}: nonfinite number at line {line_number}")
        except (ValueError, RecursionError):
            errors.append(f"{rel}: malformed JSON at line {line_number}")
        else:
            rows.append((line_number, value))
    return rows, True


def _normalized_prompt(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _validate_tasks(
    rows: list[tuple[int, object]], errors: list[str]
) -> set[str]:
    rel = _TASKS_REL
    seen_ids: set[str] = set()
    seen_prompts: set[str] = set()
    objects = 0
    for line_number, row in rows:
        if not isinstance(row, dict):
            errors.append(f"{rel}: line {line_number} must be a JSON object")
            continue
        objects += 1
        if "id" not in row:
            errors.append(f"{rel}: line {line_number} is missing required key 'id'")
        elif not isinstance(row["id"], str) or not row["id"].strip():
            errors.append(f"{rel}: line {line_number} id must be a nonempty string")
        elif row["id"] in seen_ids:
            errors.append(f"{rel}: duplicate id at line {line_number}")
        else:
            seen_ids.add(row["id"])
        if "prompt" not in row:
            errors.append(
                f"{rel}: line {line_number} is missing required key 'prompt'"
            )
        elif not isinstance(row["prompt"], str):
            errors.append(f"{rel}: line {line_number} prompt must be a nonempty string")
        else:
            normalized = _normalized_prompt(row["prompt"])
            if not normalized:
                errors.append(
                    f"{rel}: line {line_number} prompt must be a nonempty string"
                )
            elif normalized in seen_prompts:
                errors.append(f"{rel}: duplicate prompt at line {line_number}")
            else:
                seen_prompts.add(normalized)
    if objects != 100:
        errors.append(f"{rel}: must contain exactly 100 tasks")
    return seen_ids


def _validate_results(
    rows: list[tuple[int, object]], errors: list[str]
) -> tuple[set[str], int, int]:
    rel = _RESULTS_REL
    seen_ids: set[str] = set()
    passed = 0
    failed = 0
    objects = 0
    for line_number, row in rows:
        if not isinstance(row, dict):
            errors.append(f"{rel}: line {line_number} must be a JSON object")
            continue
        objects += 1
        if "id" not in row:
            errors.append(f"{rel}: line {line_number} is missing required key 'id'")
        elif not isinstance(row["id"], str) or not row["id"].strip():
            errors.append(f"{rel}: line {line_number} id must be a nonempty string")
        elif row["id"] in seen_ids:
            errors.append(f"{rel}: duplicate id at line {line_number}")
        else:
            seen_ids.add(row["id"])
        if "passed" not in row:
            errors.append(
                f"{rel}: line {line_number} is missing required key 'passed'"
            )
        elif type(row["passed"]) is not bool:
            errors.append(f"{rel}: line {line_number} passed must be a boolean")
        elif row["passed"]:
            passed += 1
        else:
            failed += 1
    if objects != 100:
        errors.append(f"{rel}: must contain exactly 100 results")
    return seen_ids, passed, failed


def _validate_receipt(
    receipt: dict[str, object],
    directory_name: str,
    digests: dict[str, str | None],
    results_available: bool,
    computed_passed: int,
    computed_failed: int,
    errors: list[str],
) -> None:
    rel = _RECEIPT_REL
    for key in _REQUIRED_RECEIPT_KEYS:
        if key not in receipt:
            errors.append(f"{rel}: missing required key '{key}'")

    if "slug" in receipt:
        slug = receipt["slug"]
        if not isinstance(slug, str):
            errors.append(f"{rel}: slug must be a string")
        elif slug != directory_name:
            errors.append(f"{rel}: slug must match the pack directory name")

    if "total_tested" in receipt:
        total = receipt["total_tested"]
        if not _is_int(total):
            errors.append(f"{rel}: total_tested must be an integer equal to 100")
        elif total != 100:
            errors.append(f"{rel}: total_tested must equal 100")

    for field in ("passed", "failed"):
        if field not in receipt:
            continue
        value = receipt[field]
        if not _is_int(value):
            errors.append(f"{rel}: {field} must be an integer")
        elif not 0 <= value <= 100:
            errors.append(f"{rel}: {field} must be between 0 and 100")

    passed_value = receipt.get("passed")
    failed_value = receipt.get("failed")
    if _is_int(passed_value) and _is_int(failed_value):
        if passed_value + failed_value != 100:
            errors.append(f"{rel}: passed + failed must equal 100")
    if results_available:
        if _is_int(passed_value) and passed_value != computed_passed:
            errors.append(
                f"{rel}: passed must match the number of passed results "
                f"in {_RESULTS_REL}"
            )
        if _is_int(failed_value) and failed_value != computed_failed:
            errors.append(
                f"{rel}: failed must match the number of failed results "
                f"in {_RESULTS_REL}"
            )

    if "pass_rate" in receipt:
        rate = receipt["pass_rate"]
        if not _is_finite_number(rate):
            errors.append(f"{rel}: pass_rate must be a finite number")
        elif not 0.0 <= rate <= 1.0:
            errors.append(f"{rel}: pass_rate must be between 0 and 1")
        elif _is_int(passed_value) and 0 <= passed_value <= 100 and abs(float(rate) - passed_value / 100) > _RATE_TOLERANCE:
            errors.append(f"{rel}: pass_rate must equal passed / 100")

    if "pass_rate_pct" in receipt:
        pct = receipt["pass_rate_pct"]
        if not _is_finite_number(pct):
            errors.append(f"{rel}: pass_rate_pct must be a finite number")
        elif not 0.0 <= pct <= 100.0:
            errors.append(f"{rel}: pass_rate_pct must be between 0 and 100")
        elif _is_int(passed_value) and 0 <= passed_value <= 100 and abs(float(pct) - float(passed_value)) > _PCT_TOLERANCE:
            errors.append(f"{rel}: pass_rate_pct must equal passed / 100 * 100")

    for field, target_rel in _HASH_FIELDS:
        if field not in receipt:
            continue
        value = receipt[field]
        if (
            not isinstance(value, str)
            or len(value) != 64
            or any(char not in _HEX_DIGITS for char in value)
        ):
            errors.append(
                f"{rel}: {field} must be a 64-character lowercase hex digest"
            )
        elif digests[field] is not None and value != digests[field]:
            errors.append(f"{rel}: {field} must match the SHA-256 of {target_rel}")


def validate_verify100(pack_dir: Path) -> list[str]:
    """Return validation errors for a pack, or [] when valid or optional.

    [] is returned when bench/verify100_receipt.json is absent. When the
    receipt is present, every check is failure closed and errors use
    relative names without file contents.
    """
    if isinstance(pack_dir, str):
        pack = Path(pack_dir)
    elif isinstance(pack_dir, os.PathLike):
        pack = Path(pack_dir)
    else:
        return ["pack_dir: must be a Path"]

    try:
        pack_info = os.lstat(pack)
    except (FileNotFoundError, NotADirectoryError):
        return ["pack_dir: does not exist"]
    except OSError:
        return ["pack_dir: unreadable"]
    if stat.S_ISLNK(pack_info.st_mode):
        return ["pack_dir: must not be a symlink"]
    if not stat.S_ISDIR(pack_info.st_mode):
        return ["pack_dir: must be a directory"]

    bench = pack / "bench"
    try:
        bench_info = os.lstat(bench)
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError:
        return ["bench: unreadable"]
    if stat.S_ISLNK(bench_info.st_mode):
        return ["bench: must not be a symlink"]
    if not stat.S_ISDIR(bench_info.st_mode):
        return []

    receipt_path = bench / "verify100_receipt.json"
    try:
        os.lstat(receipt_path)
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError:
        return [f"{_RECEIPT_REL}: unreadable"]

    errors: list[str] = []
    receipt_bytes = _read_regular_file(receipt_path, _RECEIPT_REL, errors)
    if receipt_bytes is None:
        return errors

    pack_bytes = _read_regular_file(pack / _PACK_REL, _PACK_REL, errors)
    tasks_bytes = _read_regular_file(pack / _TASKS_REL, _TASKS_REL, errors)
    results_bytes = _read_regular_file(pack / _RESULTS_REL, _RESULTS_REL, errors)

    receipt: dict[str, object] | None = None
    receipt_text = _decode_utf8(receipt_bytes, _RECEIPT_REL, errors)
    if receipt_text is not None:
        try:
            parsed = _loads_strict(receipt_text)
        except _DuplicateKeyError:
            errors.append(f"{_RECEIPT_REL}: duplicate JSON key")
        except _NonfiniteError:
            errors.append(f"{_RECEIPT_REL}: nonfinite number not allowed")
        except (ValueError, RecursionError):
            errors.append(f"{_RECEIPT_REL}: malformed JSON")
        else:
            if isinstance(parsed, dict):
                receipt = parsed
            else:
                errors.append(f"{_RECEIPT_REL}: top-level value must be a JSON object")

    task_ids: set[str] | None = None
    if tasks_bytes is not None:
        task_rows, _ = _load_jsonl(tasks_bytes, _TASKS_REL, errors)
        task_ids = _validate_tasks(task_rows, errors)

    result_ids: set[str] = set()
    computed_passed = 0
    computed_failed = 0
    results_available = False
    if results_bytes is not None:
        result_rows, results_available = _load_jsonl(
            results_bytes, _RESULTS_REL, errors
        )
        result_ids, computed_passed, computed_failed = _validate_results(
            result_rows, errors
        )

    if task_ids is not None and results_available:
        extra = result_ids - task_ids
        if extra:
            errors.append(
                f"{_RESULTS_REL}: {len(extra)} result id(s) have no matching task"
            )
        missing_ids = task_ids - result_ids
        if missing_ids:
            errors.append(
                f"{_RESULTS_REL}: missing result for {len(missing_ids)} task(s)"
            )

    if receipt is not None:
        digests = {
            "pack_sha256": (
                hashlib.sha256(pack_bytes).hexdigest()
                if pack_bytes is not None
                else None
            ),
            "tasks_sha256": (
                hashlib.sha256(tasks_bytes).hexdigest()
                if tasks_bytes is not None
                else None
            ),
            "results_sha256": (
                hashlib.sha256(results_bytes).hexdigest()
                if results_bytes is not None
                else None
            ),
        }
        directory_name = pack.name or Path(os.path.abspath(pack)).name
        _validate_receipt(
            receipt,
            directory_name,
            digests,
            results_available,
            computed_passed,
            computed_failed,
            errors,
        )

    return errors
