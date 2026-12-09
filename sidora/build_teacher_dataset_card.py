#!/usr/bin/env python3
"""Build a deterministic dataset card for a teacher-distillation corpus.

Input is a teacher corpus JSONL produced by
``sidora/build_teacher_corpus_v2.py`` (rich Ember+InCoDa trajectories
with ``trajectory_hash``), by ``sidora/build_teacher_corpus.py`` (v1
rows), or an SFT chat JSONL produced by
``sidora/export_teacher_sft.py`` (``messages`` rows without a
trajectory hash). An optional stats manifest (the ``<out>.stats.json``
sidecar written by the exporter) or a receipt JSON may accompany the
corpus; when supplied, or when a sibling ``<corpus>.stats.json`` exists
beside the corpus, its declared hash and counts are validated and the
build fails closed on any mismatch.

The card is canonical sorted JSON (sorted keys, indent 2, LF
terminated) carrying:

* ``schema_version``: ``mogos.teacher-dataset-card/1``;
* ``corpus_file``: the corpus basename only (never a path);
* ``corpus_sha256``: SHA-256 of the canonical corpus bytes, where the
  canonical bytes are the per-row canonical JSON lines (sorted keys,
  compact separators, UTF-8) sorted by trajectory identity then by
  canonical line, LF terminated (the only corpus hash in the card, so
  row order and JSON key order never change the card bytes);
* ``total_records``, ``per_pack`` and ``per_split`` counts, which each
  sum to ``total_records``;
* ``teacher_incoda_slugs``: sorted pack slugs present in the corpus;
* ``excluded_unseen_ids``: sorted unseen bench ids fenced out of the
  corpus, collected from ``--unseen`` files, from ``--root`` discovery
  of ``*/bench/unseen.jsonl``, and from any corpus rows in the
  ``unseen`` split;
* ``manifest`` and ``receipt`` descriptors (basenames only), or null.

Determinism: rows, packs, splits, slugs, unseen ids, and discovered
files are all consumed in sorted order, so the card bytes are identical
regardless of input enumeration order, JSON key order, or
``PYTHONHASHSEED``. No timestamps and no absolute paths are emitted.

Fail closed: the build raises ``ValueError`` (CLI exit 1, no output
written, any pre-existing output preserved) on a missing or unreadable
corpus, malformed JSONL, non-object rows, missing pack/split/identity
fields, duplicate trajectory identities, a present but malformed or
mismatched ``trajectory_hash``, an empty corpus, a missing or corrupt
manifest/receipt, a manifest hash or count mismatch, a manifest that
describes a different output file, or malformed unseen bench files.

Stdlib only. All payload bytes are rendered in memory before any file
is touched and writes go through a sibling temp file plus atomic
replace, so a failed run leaves no partial output. ``--check``
recomputes the expected card bytes and compares them with the existing
output without modifying it.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import pathlib
import re
import sys


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


DEFAULT_ROOT = _repo_root()
DEFAULT_OUT_NAME = "teacher_dataset_card.json"
DEFAULT_OUT = DEFAULT_ROOT / "sidora" / DEFAULT_OUT_NAME
SCHEMA_VERSION = "mogos.teacher-dataset-card/1"

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_HASH_KEYS = ("output_sha256", "corpus_sha256", "sha256", "corpus_hash")
_COUNT_KEYS = ("out", "total_records", "trajectories", "records")


def canonical_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_trajectory_hash(row: dict) -> str:
    """SHA-256 of the canonical JSON of ``row`` without ``trajectory_hash``."""
    payload = {key: value for key, value in row.items() if key != "trajectory_hash"}
    return sha256_text(canonical_json(payload))


def row_identity(row: dict) -> str:
    """Return the trajectory identity of a row, or an empty string."""
    for key in ("trajectory_id", "id"):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _row_sort_key(row: dict) -> tuple[str, str]:
    return (row_identity(row), canonical_json(row))


def canonical_corpus_bytes(rows) -> bytes:
    """Render rows as canonical corpus bytes in identity-sorted order."""
    ordered = sorted((dict(r) for r in rows), key=_row_sort_key)
    return "".join(canonical_json(row) + "\n" for row in ordered).encode("utf-8")


def corpus_sha256(rows) -> str:
    """SHA-256 hex digest of the canonical corpus bytes for ``rows``."""
    return sha256_bytes(canonical_corpus_bytes(rows))


def _display_name(path) -> str:
    return pathlib.Path(path).name


def load_jsonl(path: pathlib.Path) -> tuple[list[dict], bytes]:
    """Load a JSONL file of objects, returning (rows, raw_bytes).

    Fails closed with basename-only messages on a missing file,
    invalid UTF-8, malformed JSON, or a non-object row.
    """
    p = pathlib.Path(path)
    if not p.is_file():
        raise ValueError(f"expected a file at {p.name}")
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read input at {p.name} ({exc.strerror or 'I/O error'})") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"input at {p.name} is not valid UTF-8: {exc.reason}") from exc
    rows: list[dict] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"malformed JSONL at {p.name}:{lineno}: {exc.msg}") from exc
        if not isinstance(parsed, dict):
            raise ValueError(f"expected a JSON object at {p.name}:{lineno}")
        rows.append(parsed)
    return rows, raw


def load_json_object(path: pathlib.Path) -> dict:
    """Load a JSON object file (manifest or receipt), failing closed."""
    p = pathlib.Path(path)
    if not p.is_file():
        raise ValueError(f"expected a file at {p.name}")
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"input at {p.name} is not valid UTF-8: {exc.reason}") from exc
    except OSError as exc:
        raise ValueError(f"cannot read input at {p.name} ({exc.strerror or 'I/O error'})") from exc
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed JSON at {p.name}: {exc.msg}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"expected a JSON object at {p.name}")
    return parsed


def _validate_rows(rows: list[dict], corpus_name: str) -> None:
    if not rows:
        raise ValueError(f"empty corpus at {corpus_name}: refusing to emit a card")
    seen: dict[str, int] = {}
    for index, row in enumerate(rows, 1):
        identity = row_identity(row)
        if not identity:
            raise ValueError(
                f"row {index} at {corpus_name} is missing a trajectory_id/id"
            )
        if identity in seen:
            raise ValueError(
                f"duplicate trajectory identity {identity!r} at {corpus_name} "
                f"(rows {seen[identity]} and {index})"
            )
        seen[identity] = index
        pack = row.get("pack_slug") or row.get("pack")
        if not isinstance(pack, str) or not pack.strip():
            raise ValueError(f"row {index} ({identity}) at {corpus_name} is missing a pack slug")
        split = row.get("split")
        if not isinstance(split, str) or not split.strip():
            raise ValueError(f"row {index} ({identity}) at {corpus_name} is missing a split")
        if "trajectory_hash" in row and row["trajectory_hash"] is not None:
            claimed = row["trajectory_hash"]
            if not isinstance(claimed, str) or not _HEX64_RE.match(claimed):
                raise ValueError(
                    f"trajectory_hash at {corpus_name}:{index} ({identity}) "
                    "is not a lowercase 64-character hex digest"
                )
            expected = compute_trajectory_hash(row)
            if claimed != expected:
                raise ValueError(
                    f"trajectory_hash mismatch at {corpus_name}:{index} ({identity})"
                )


def load_unseen_ids(path: pathlib.Path) -> list[str]:
    """Load excluded unseen bench ids from one unseen JSONL file."""
    rows, _raw = load_jsonl(pathlib.Path(path))
    ids: list[str] = []
    for index, row in enumerate(rows, 1):
        rid = row.get("id")
        if not isinstance(rid, str) or not rid.strip():
            raise ValueError(
                f"unseen record {index} at {_display_name(path)} is missing a bench id"
            )
        ids.append(rid)
    return ids


def discover_unseen_under_root(root: pathlib.Path) -> list[pathlib.Path]:
    root_p = pathlib.Path(root)
    if not root_p.is_dir():
        raise ValueError("root must be an existing directory containing pack bench files")
    found = sorted(root_p.glob("*/bench/unseen.jsonl"), key=lambda p: p.as_posix())
    return [p for p in found if p.is_file()]


def collect_excluded_unseen_ids(rows, unseen_paths=(), root=None) -> list[str]:
    """Collect sorted unique excluded unseen bench ids from all sources."""
    excluded: set[str] = set()
    paths: list[pathlib.Path] = [pathlib.Path(p) for p in (unseen_paths or [])]
    if root is not None:
        paths.extend(discover_unseen_under_root(pathlib.Path(root)))
    for path in sorted(paths, key=lambda p: (p.name, p.as_posix())):
        excluded.update(load_unseen_ids(path))
    for row in rows:
        split = row.get("split")
        if isinstance(split, str) and split.strip().casefold() == "unseen":
            rid = row.get("record_id") or row_identity(row)
            if isinstance(rid, str) and rid.strip():
                excluded.add(rid)
    return sorted(excluded)


def _declared_hash(obj: dict):
    for key in _HASH_KEYS:
        value = obj.get(key)
        if value is not None:
            return value
    return None


def _declared_count(obj: dict):
    counts = obj.get("counts")
    if isinstance(counts, dict):
        for key in _COUNT_KEYS:
            if key in counts:
                return counts[key]
    for key in _COUNT_KEYS:
        if key in obj:
            return obj[key]
    return None


def _describe_sidecar(
    obj: dict,
    path: pathlib.Path,
    *,
    corpus_name: str,
    raw_sha256: str,
    canonical_sha256: str,
    total_records: int,
    check_counts: bool,
    kind: str,
) -> dict:
    name = _display_name(path)
    declared_file = None
    for key in ("output_file", "corpus_file"):
        value = obj.get(key)
        if isinstance(value, str) and value:
            declared_file = pathlib.Path(value).name
            break
    if check_counts and declared_file is not None and declared_file != corpus_name:
        raise ValueError(
            f"{kind} at {name} describes output file {declared_file!r}, "
            f"not corpus file {corpus_name!r}"
        )
    declared_hash = _declared_hash(obj)
    normalized_hash = None
    if declared_hash is not None:
        if not isinstance(declared_hash, str) or not _HEX64_RE.match(declared_hash.strip().lower()):
            raise ValueError(f"{kind} at {name} carries a malformed sha256 value")
        normalized_hash = declared_hash.strip().lower()
        if normalized_hash not in (raw_sha256, canonical_sha256):
            raise ValueError(f"{kind} hash mismatch at {name} for corpus {corpus_name}")
    if check_counts:
        declared_count = _declared_count(obj)
        if declared_count is not None:
            if isinstance(declared_count, bool) or not isinstance(declared_count, int):
                raise ValueError(f"{kind} at {name} carries a non-integer record count")
            if declared_count != total_records:
                raise ValueError(
                    f"{kind} count mismatch at {name}: declared {declared_count} "
                    f"!= corpus records {total_records}"
                )
    return {"file": name, "output_file": declared_file, "present": True, "sha256": normalized_hash}


def build_card(
    corpus_path,
    *,
    manifest_path=None,
    receipt_path=None,
    unseen_paths=(),
    root=None,
) -> dict:
    """Build the dataset card dict for the corpus at ``corpus_path``.

    Raises ``ValueError`` on any missing, corrupt, or hash-mismatched
    input. When neither a manifest nor a receipt is given, a sibling
    ``<corpus>.stats.json`` sidecar (the exporter default) is validated
    if present.
    """
    corpus_p = pathlib.Path(corpus_path)
    rows, raw = load_jsonl(corpus_p)
    _validate_rows(rows, corpus_p.name)
    raw_sha256 = sha256_bytes(raw)
    canonical_sha256 = corpus_sha256(rows)
    total = len(rows)

    per_pack_counter: collections.Counter = collections.Counter()
    per_split_counter: collections.Counter = collections.Counter()
    slugs: set[str] = set()
    for row in rows:
        pack = (row.get("pack_slug") or row.get("pack")).strip()
        split = row.get("split").strip()
        per_pack_counter[pack] += 1
        per_split_counter[split] += 1
        slugs.add(pack)

    manifest_obj = None
    manifest_p = None
    receipt_obj = None
    receipt_p = None
    if manifest_path is not None:
        manifest_p = pathlib.Path(manifest_path)
        manifest_obj = load_json_object(manifest_p)
    if receipt_path is not None:
        receipt_p = pathlib.Path(receipt_path)
        receipt_obj = load_json_object(receipt_p)
    if manifest_obj is None and receipt_obj is None:
        candidate = corpus_p.parent / (corpus_p.name + ".stats.json")
        if candidate.is_file():
            manifest_p = candidate
            manifest_obj = load_json_object(candidate)

    manifest_info = None
    if manifest_obj is not None:
        manifest_info = _describe_sidecar(
            manifest_obj,
            manifest_p,
            corpus_name=corpus_p.name,
            raw_sha256=raw_sha256,
            canonical_sha256=canonical_sha256,
            total_records=total,
            check_counts=True,
            kind="manifest",
        )
    receipt_info = None
    if receipt_obj is not None:
        receipt_info = _describe_sidecar(
            receipt_obj,
            receipt_p,
            corpus_name=corpus_p.name,
            raw_sha256=raw_sha256,
            canonical_sha256=canonical_sha256,
            total_records=total,
            check_counts=False,
            kind="receipt",
        )

    excluded = collect_excluded_unseen_ids(rows, unseen_paths=unseen_paths, root=root)

    return {
        "corpus_file": corpus_p.name,
        "corpus_sha256": canonical_sha256,
        "excluded_unseen_count": len(excluded),
        "excluded_unseen_ids": excluded,
        "manifest": manifest_info,
        "per_pack": {key: per_pack_counter[key] for key in sorted(per_pack_counter)},
        "per_split": {key: per_split_counter[key] for key in sorted(per_split_counter)},
        "receipt": receipt_info,
        "schema_version": SCHEMA_VERSION,
        "teacher_incoda_slugs": sorted(slugs),
        "total_records": total,
    }


def render_card(card: dict) -> bytes:
    """Render a card dict as canonical sorted JSON bytes, LF terminated."""
    return (json.dumps(card, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _resolve_out_file(out: pathlib.Path) -> pathlib.Path:
    out_p = pathlib.Path(out).expanduser()
    try:
        if out_p.is_dir():
            return out_p / DEFAULT_OUT_NAME
    except OSError:
        pass
    return out_p


def _write_atomic(out_file: pathlib.Path, data: bytes) -> None:
    parent = out_file.parent
    parent.mkdir(parents=True, exist_ok=True)
    if not parent.is_dir():
        raise ValueError("output parent must be a directory")
    if out_file.exists() and not out_file.is_file():
        raise ValueError("output target exists and is not a file")
    tmp_path = parent / f".{out_file.name}.tmp"
    try:
        with tmp_path.open("wb") as fh:
            fh.write(data)
        tmp_path.replace(out_file)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=(
            "Build a deterministic dataset card (canonical sorted JSON) "
            "for a teacher-distillation corpus JSONL."
        )
    )
    ap.add_argument(
        "--input", "--corpus", "--teacher-corpus", dest="input",
        default=str(DEFAULT_ROOT / "sidora" / "teacher_corpus_v2.jsonl"),
        help="Teacher corpus JSONL input (default: sidora/teacher_corpus_v2.jsonl derived from this script).",
    )
    ap.add_argument(
        "--out", "--output", dest="out",
        default=str(DEFAULT_OUT),
        help="Output dataset card JSON path, or a directory (default: sidora/teacher_dataset_card.json derived from this script).",
    )
    ap.add_argument(
        "--manifest", dest="manifest", default=None,
        help="Stats manifest JSON (export_teacher_sft sidecar) validated against the corpus; repeatable inputs fail closed on mismatch. Defaults to a sibling <input>.stats.json when present.",
    )
    ap.add_argument(
        "--receipt", dest="receipt", default=None,
        help="Receipt JSON accompanying the corpus; a declared corpus/output hash is validated when present.",
    )
    ap.add_argument(
        "--unseen", dest="unseen", action="append", default=[],
        help="Unseen bench JSONL whose bench ids are recorded as excluded; repeatable.",
    )
    ap.add_argument(
        "--root", dest="root", default=None,
        help="Incodas root used to auto-discover */bench/unseen.jsonl excluded ids when given.",
    )
    ap.add_argument(
        "--check", action="store_true",
        help="Recompute the expected card and compare it with --out without modifying it; exit nonzero on mismatch.",
    )
    args = ap.parse_args(argv)

    try:
        card = build_card(
            pathlib.Path(args.input),
            manifest_path=pathlib.Path(args.manifest) if args.manifest else None,
            receipt_path=pathlib.Path(args.receipt) if args.receipt else None,
            unseen_paths=list(args.unseen),
            root=pathlib.Path(args.root) if args.root else None,
        )
        data = render_card(card)
        out_file = _resolve_out_file(pathlib.Path(args.out))
        if args.check:
            if not out_file.is_file():
                raise ValueError("--check failed: output file does not exist")
            if out_file.read_bytes() != data:
                raise ValueError("--check failed: output does not match recomputed card")
            print(
                f"TEACHER_DATASET_CARD_CHECK_OK {out_file.name} "
                f"records={card['total_records']} packs={len(card['teacher_incoda_slugs'])} "
                f"sha256={card['corpus_sha256']}"
            )
            return 0
        _write_atomic(out_file, data)
        print(
            f"TEACHER_DATASET_CARD_READY {out_file.name} "
            f"records={card['total_records']} packs={len(card['teacher_incoda_slugs'])} "
            f"sha256={card['corpus_sha256']}"
        )
        return 0
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot write output ({exc.strerror or 'I/O error'})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
