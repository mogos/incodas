"""Holdout overlap index over bench packs and optional sealed text.

``HoldoutIndex.from_root`` loads every ``*/bench/unseen*.jsonl`` file
under a root directory, plus the optional
``sealed_holdouts_text.jsonl`` file directly under that root.  A query
overlaps when it exactly matches an indexed text or shares a contiguous
13-word window with one, after the normalization in
``text_overlap.normalize_prompt``.  No input is truncated.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from pathlib import Path

try:
    from .text_overlap import OverlapIndex, normalize_prompt
except ImportError:
    try:
        from sidora.text_overlap import OverlapIndex, normalize_prompt
    except ImportError:
        from text_overlap import OverlapIndex, normalize_prompt

__all__ = ["HoldoutIndex"]

# String (or list-of-string) fields indexed in addition to ``prompt``.
_REFERENCE_FIELDS = (
    "reference",
    "references",
    "answer",
    "answers",
    "reference_answer",
    "expected",
    "expected_answer",
    "expected_output",
    "ground_truth",
    "gold",
    "gold_answer",
    "target",
    "output",
    "response",
    "completion",
    "solution",
    "ref",
)
_REFERENCE_SUBSTRINGS = (
    "reference",
    "answer",
    "expected",
    "ground_truth",
    "groundtruth",
    "gold",
    "target",
    "solution",
    "correct",
)
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SHA256_FIELDS = ("sha256", "sha256_hex", "sha256_text", "text_sha256")
_HEX64_RE = re.compile(r"[0-9a-f]{64}")
_SEALED_NAME = "sealed_holdouts_text.jsonl"
_UNSEEN_GLOB = "*/bench/unseen*.jsonl"


def _label(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def _ensure_safe_file(path: Path, base: Path, label: str) -> None:
    """Require a regular file whose resolved path stays inside ``base``."""
    if path.is_symlink() and not path.exists():
        raise ValueError(f"{label}: broken symlink")
    if not path.is_file():
        raise ValueError(f"{label}: expected a regular file")
    if not path.resolve().is_relative_to(base):
        raise ValueError(f"{label}: path escapes root (unsafe symlink)")


def _read_records(path: Path, label: str) -> list[dict]:
    records: list[dict] = []
    try:
        with path.open(encoding="utf-8") as handle:
            for lineno, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{label}:{lineno}: invalid JSON") from exc
                if not isinstance(record, dict):
                    raise ValueError(f"{label}:{lineno}: record must be a JSON object")
                records.append(record)
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label}: invalid UTF-8") from exc
    return records


def _reference_texts(record: dict, label: str) -> list[str]:
    fields = [field for field in _REFERENCE_FIELDS if field in record]
    for key in record:
        if key in fields:
            continue
        lowered = key.casefold()
        if lowered in ("prompt", "text"):
            continue
        tokens = _TOKEN_RE.findall(lowered)
        if any(token in _REFERENCE_SUBSTRINGS for token in tokens):
            fields.append(key)
    suggested: set[str] = set()
    for field in fields:
        value = record.get(field)
        if value is None:
            continue
        if isinstance(value, str):
            values = [value]
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            values = value
        else:
            raise ValueError(
                f"{label}: field {field!r} must be a string or list of strings"
            )
        for item in values:
            if normalize_prompt(item):
                suggested.add(item)
    return sorted(suggested)


def _verify_sha256(record: dict, text: str, label: str) -> None:
    """Verify any present sha256 field against raw or normalized text."""
    accepted = {
        hashlib.sha256(text.encode("utf-8")).hexdigest(),
        hashlib.sha256(normalize_prompt(text).encode("utf-8")).hexdigest(),
    }
    for key, value in record.items():
        lowered = key.casefold()
        if lowered in _SHA256_FIELDS or "sha256" in lowered:
            if value is None:
                continue
            if not isinstance(value, str):
                raise ValueError(f"{label}: field {key!r} must be a string")
            digest = value.strip().casefold()
            if not _HEX64_RE.fullmatch(digest):
                raise ValueError(f"{label}: field {key!r} is not a sha256 hex digest")
            if digest not in accepted:
                raise ValueError(f"{label}: sha256 mismatch in field {key!r}")


class HoldoutIndex:
    """Immutable overlap index over a nonempty set of holdout texts."""

    __slots__ = ("_index",)

    def __init__(self, texts: Iterable[str]) -> None:
        self._index = OverlapIndex(texts)

    @classmethod
    def from_root(cls, root: Path, *, require_texts: bool = True) -> HoldoutIndex | None:
        """Load all holdout texts under ``root``; reject invalid corpora.

        Unseen records require a nonempty ``prompt`` string; common
        reference/answer string fields are also indexed.  Sealed records
        require a nonempty ``text`` string and, when a sha256 field is
        present, a digest of the raw or normalized text.  Symlinks
        resolving outside ``root`` are rejected.
        """
        if not isinstance(root, Path):
            raise TypeError(f"root must be Path, got {type(root).__name__}")
        if not root.exists():
            raise ValueError(f"holdout root does not exist: {root}")
        if not root.is_dir():
            raise ValueError(f"holdout root is not a directory: {root}")
        base = root.resolve()
        texts: list[str] = []

        unseen_files = sorted(root.glob(_UNSEEN_GLOB), key=lambda p: _label(p, root))
        for path in unseen_files:
            label = _label(path, root)
            _ensure_safe_file(path, base, label)
            for record in _read_records(path, label):
                if "prompt" not in record:
                    raise ValueError(f"{label}: record missing 'prompt'")
                prompt = record["prompt"]
                if not isinstance(prompt, str) or not normalize_prompt(prompt):
                    raise ValueError(f"{label}: 'prompt' must be a nonempty string")
                texts.append(prompt)
                texts.extend(_reference_texts(record, label))

        sealed = root / _SEALED_NAME
        if sealed.is_symlink() or sealed.exists():
            label = _SEALED_NAME
            _ensure_safe_file(sealed, base, label)
            for record in _read_records(sealed, label):
                if "text" not in record:
                    raise ValueError(f"{label}: record missing 'text'")
                text = record["text"]
                if not isinstance(text, str) or not normalize_prompt(text):
                    raise ValueError(f"{label}: 'text' must be a nonempty string")
                _verify_sha256(record, text, label)
                texts.append(text)

        if require_texts and not texts:
            raise ValueError(f"no holdout texts found under root: {root}")
        return cls(texts) if texts else None

    @property
    def size(self) -> int:
        """Return the number of distinct indexed 13-word windows."""
        return self._index.size

    def has_prompt(self, text: str) -> bool:
        """Return True iff ``text`` exactly matches an indexed text."""
        return self._index.has_prompt(text)

    def overlaps(self, text: str) -> bool:
        """Return True on an exact match or a shared 13-word window."""
        return self._index.has_prompt(text) or self._index.overlaps(text)
