#!/usr/bin/env python3
"""Build a deterministic SiDoRA v2 training config from teacher inputs.

Inputs are the two artifacts produced by the teacher distillation
pipeline:

* a dataset card from ``sidora/build_teacher_dataset_card.py``
  (``mogos.teacher-dataset-card/1``) carrying ``corpus_file``,
  ``corpus_sha256``, ``total_records``, ``per_pack``, ``per_split``,
  ``teacher_incoda_slugs``, ``excluded_unseen_ids`` and
  ``excluded_unseen_count``;
* optionally, a teacher corpus SFT stats manifest from
  ``sidora/export_teacher_sft.py`` carrying ``seed``, the counts
  ``in``/``dropped``/``leaked``/``deduped``/``out`` (at top level and
  under ``counts``), ``input_file``, ``output_file``, ``unseen_files``
  and ``output_sha256``.

The emitted config is canonical sorted JSON (sorted keys, indent 2,
LF terminated) with schema ``mogos.sidora-v2-training-config/1``.
It records the canonical SHA-256 of each validated input, a combined
input hash, and a ``config_sha256`` over the config without that key,
so any drift in an input changes the config identity. Split ratios
default to train 0.9 and validation 0.1 over the card records with a
floor rule for the validation count; the leakage fence records the
excluded unseen ids and the 0.70 trigram Jaccard threshold used by
the corpus builders. The seed is validated as a non-boolean integer:
an explicit seed wins, otherwise the manifest seed is used, otherwise
the fixed default seed 42 (the SFT export shuffle default).

Anti-overfitting is strict: epochs must be between 1 and 3 (default
1), ``min_steps`` must be 0 so training never forces extra passes
beyond the epoch budget, rank is 1 to 64, alpha is 1 to 128, the
learning rate is finite and at most 0.001, and ``max_seq_len`` is
128 to 8192. Packs are eligible only when explicitly listed: the
card slugs (and an optional card ``eligible_packs`` field, when
present) must match ``per_pack`` exactly, and a caller supplied
``eligible_packs`` must match exactly too. No scratch directory is
assumed; only the explicit output path (and, during the atomic
write, its sibling temp file) is touched. Input receipts hash the
exact canonical UTF-8 bytes of the normalized card and manifest;
file based builds can additionally record ``byte_sha256``, the
SHA-256 of the exact raw input file bytes, via
``exact_byte_hashes=True`` or ``--exact-byte-hashes``.

Fail closed: the build raises ``ValueError`` (CLI exit 1, no output
written, any pre-existing output preserved) on a missing or unreadable
input, malformed JSON, duplicate JSON keys, missing required fields,
wrong types, duplicate slugs or excluded ids, count mismatches
(per-pack/per-split sums, excluded count, manifest arithmetic or
top-level mirrors, manifest ``in`` against the card total when the
manifest input file matches the card corpus file), malformed hash
fields, non-basename (path-like) file fields, or invalid seed, rank,
ratio, or training scalar values.

Stdlib only. All payload bytes are rendered in memory before any file
is touched and writes go through a sibling temp file plus atomic
replace, so a failed run leaves no partial output. No timestamps and
no absolute paths are emitted: file fields carry basenames only.
``--check`` recomputes the expected config bytes and compares them
with the existing output without modifying it.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import pathlib
import re
import sys
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

SCHEMA_VERSION = "mogos.sidora-v2-training-config/1"
DATASET_CARD_SCHEMA = "mogos.teacher-dataset-card/1"
ADAPTER_FORMAT = "mogos.sidora/1"
DEFAULT_SEED = 42
DEFAULT_BASE_MODEL = "openbmb/MiniCPM5-15B-A2.5B"
DEFAULT_RANK = 16
DEFAULT_ALPHA = 32
DEFAULT_EPOCHS = 1
DEFAULT_MIN_STEPS = 0
MAX_EPOCHS = 3
DEFAULT_LEARNING_RATE = 3e-4
MAX_LEARNING_RATE = Decimal("0.001")
DEFAULT_MAX_SEQ_LEN = 4096
DEFAULT_TRAIN_RATIO = 0.9
DEFAULT_VALIDATION_RATIO = 0.1
LEAKAGE_JACCARD_THRESHOLD = 0.70
MAX_RANK = 64
MAX_ALPHA = 128
MIN_MAX_SEQ_LEN = 128
MAX_MAX_SEQ_LEN = 8192
TARGET_MODULES = ("q_proj", "k_proj", "v_proj", "o_proj")

_DEFAULT_OUT_NAME = "sidora_v2_training_config.json"
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_MANIFEST_COUNT_KEYS = ("in", "dropped", "leaked", "deduped", "out")
_CARD_REQUIRED_KEYS = (
    "schema_version",
    "corpus_file",
    "corpus_sha256",
    "total_records",
    "per_pack",
    "per_split",
    "teacher_incoda_slugs",
    "excluded_unseen_ids",
    "excluded_unseen_count",
)


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


DEFAULT_ROOT = _repo_root()
DEFAULT_DATASET_CARD = DEFAULT_ROOT / "sidora" / "teacher_dataset_card.json"
DEFAULT_OUT = DEFAULT_ROOT / "sidora" / _DEFAULT_OUT_NAME


class _DuplicateKeyError(ValueError):
    pass


def canonical_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_config_hash(config: dict) -> str:
    """SHA-256 of the canonical JSON of ``config`` without ``config_sha256``."""
    payload = {key: value for key, value in config.items() if key != "config_sha256"}
    return sha256_text(canonical_json(payload))


def compute_input_sha256(dataset_card: dict, teacher_manifest) -> str:
    """Combined canonical SHA-256 of the validated input objects."""
    payload = {"dataset_card": dataset_card, "teacher_manifest": teacher_manifest}
    return sha256_text(canonical_json(payload))


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _require_int(value: object, label: str, minimum: int) -> int:
    if not _is_int(value):
        raise ValueError(f"{label} must be an integer")
    if value < minimum:
        raise ValueError(f"{label} must be at least {minimum}")
    return int(value)


def _require_hex64(value: object, label: str) -> str:
    if not isinstance(value, str) or not _HEX64_RE.match(value):
        raise ValueError(f"{label} is not a lowercase 64-character hex digest")
    return value


def _require_basename(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty basename string")
    if (
        value != value.strip()
        or value in (".", "..")
        or "/" in value
        or "\\" in value
        or pathlib.Path(value).is_absolute()
        or pathlib.PureWindowsPath(value).is_absolute()
    ):
        raise ValueError(f"{label} must be a basename without path separators")
    return value


def _validate_seed(seed: object) -> int:
    if not _is_int(seed):
        raise ValueError("seed must be an integer")
    return int(seed)


def _ratio_to_decimal(value: object, label: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    try:
        dec = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{label} must be a number") from exc
    if not dec.is_finite():
        raise ValueError(f"{label} must be a finite number")
    return dec


def _validate_count_map(value: object, label: str, total: int) -> dict:
    if not isinstance(value, dict) or not value:
        raise ValueError(f"{label} must be a non-empty object of counts")
    out: dict = {}
    for key in sorted(value):
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"{label} keys must be non-empty strings")
        out[key] = _require_int(value[key], f"{label}[{key!r}]", 1)
    if sum(out.values()) != total:
        raise ValueError(
            f"{label} counts sum to {sum(out.values())}, not total_records {total}"
        )
    return {key: out[key] for key in sorted(out)}


def _validate_sidecar_descriptor(value: object, label: str):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object or null")
    normalized = copy.deepcopy(value)
    for key in ("file", "output_file"):
        if key in normalized and normalized[key] is not None:
            normalized[key] = _require_basename(normalized[key], f"{label}.{key}")
    if "sha256" in normalized and normalized["sha256"] is not None:
        normalized["sha256"] = _require_hex64(normalized["sha256"], f"{label}.sha256")
    if "present" in normalized and not isinstance(normalized["present"], bool):
        raise ValueError(f"{label}.present must be a boolean")
    return normalized


def validate_dataset_card(card: dict) -> dict:
    """Validate a dataset card object, returning a normalized deep copy.

    Normalized means slug and excluded-id lists are sorted and count
    maps are rebuilt in sorted key order, so the canonical hash of the
    result never depends on input enumeration order.
    """
    if not isinstance(card, dict):
        raise ValueError("dataset card must be a JSON object")
    missing = sorted(key for key in _CARD_REQUIRED_KEYS if key not in card)
    if missing:
        raise ValueError(f"dataset card is missing required fields: {', '.join(missing)}")
    if card.get("schema_version") != DATASET_CARD_SCHEMA:
        raise ValueError(f"dataset card schema_version must be {DATASET_CARD_SCHEMA!r}")
    normalized = copy.deepcopy(card)
    normalized["corpus_file"] = _require_basename(card["corpus_file"], "corpus_file")
    normalized["corpus_sha256"] = _require_hex64(card["corpus_sha256"], "corpus_sha256")
    total = _require_int(card["total_records"], "total_records", 1)

    normalized["per_pack"] = _validate_count_map(card["per_pack"], "per_pack", total)
    normalized["per_split"] = _validate_count_map(card["per_split"], "per_split", total)

    slugs = card["teacher_incoda_slugs"]
    if not isinstance(slugs, list) or not slugs:
        raise ValueError("teacher_incoda_slugs must be a non-empty list")
    for slug in slugs:
        if not isinstance(slug, str) or not slug.strip():
            raise ValueError("teacher_incoda_slugs entries must be non-empty strings")
    if len(set(slugs)) != len(slugs):
        raise ValueError("teacher_incoda_slugs contains duplicate entries")
    normalized["teacher_incoda_slugs"] = sorted(slugs)
    if normalized["teacher_incoda_slugs"] != sorted(normalized["per_pack"]):
        raise ValueError("teacher_incoda_slugs do not match the per_pack keys")

    if "eligible_packs" in normalized:
        eligible = normalized["eligible_packs"]
        if not isinstance(eligible, list) or not eligible:
            raise ValueError("eligible_packs must be a non-empty list when present")
        for entry in eligible:
            if not isinstance(entry, str) or not entry.strip():
                raise ValueError("eligible_packs entries must be non-empty strings")
        if len(set(eligible)) != len(eligible):
            raise ValueError("eligible_packs contains duplicate entries")
        if sorted(eligible) != normalized["teacher_incoda_slugs"]:
            raise ValueError("eligible_packs do not match the teacher_incoda_slugs exactly")
        normalized["eligible_packs"] = sorted(eligible)

    excluded = card["excluded_unseen_ids"]
    if not isinstance(excluded, list):
        raise ValueError("excluded_unseen_ids must be a list")
    for entry in excluded:
        if not isinstance(entry, str) or not entry.strip():
            raise ValueError("excluded_unseen_ids entries must be non-empty strings")
    if len(set(excluded)) != len(excluded):
        raise ValueError("excluded_unseen_ids contains duplicate entries")
    excluded_count = _require_int(card["excluded_unseen_count"], "excluded_unseen_count", 0)
    if excluded_count != len(excluded):
        raise ValueError(
            f"excluded_unseen_count {excluded_count} != excluded_unseen_ids length {len(excluded)}"
        )
    normalized["excluded_unseen_ids"] = sorted(excluded)

    for key in ("manifest", "receipt"):
        if key in normalized:
            normalized[key] = _validate_sidecar_descriptor(normalized[key], key)
    return normalized


def validate_teacher_manifest(manifest: dict) -> dict:
    """Validate an SFT stats manifest object, returning a normalized copy."""
    if not isinstance(manifest, dict):
        raise ValueError("teacher manifest must be a JSON object")
    if "seed" in manifest and manifest["seed"] is not None:
        _validate_seed(manifest["seed"])
    counts = manifest.get("counts")
    if not isinstance(counts, dict):
        raise ValueError("teacher manifest must carry a counts object")
    normalized = copy.deepcopy(manifest)
    normalized_counts: dict = {}
    for key in _MANIFEST_COUNT_KEYS:
        if key not in counts:
            raise ValueError(f"teacher manifest counts is missing {key!r}")
        normalized_counts[key] = _require_int(counts[key], f"counts.{key}", 0)
    if set(counts) != set(_MANIFEST_COUNT_KEYS):
        extra = sorted(set(counts) - set(_MANIFEST_COUNT_KEYS))
        raise ValueError(f"teacher manifest counts carries unexpected keys: {', '.join(extra)}")
    accounted = (
        normalized_counts["dropped"]
        + normalized_counts["leaked"]
        + normalized_counts["deduped"]
        + normalized_counts["out"]
    )
    if normalized_counts["in"] != accounted:
        raise ValueError(
            f"teacher manifest counts do not balance: in={normalized_counts['in']} "
            f"but dropped+leaked+deduped+out={accounted}"
        )
    for key in _MANIFEST_COUNT_KEYS:
        if key in manifest:
            top = _require_int(manifest[key], key, 0)
            if top != normalized_counts[key]:
                raise ValueError(
                    f"teacher manifest top-level {key}={top} != counts.{key}={normalized_counts[key]}"
                )
    normalized["counts"] = {key: normalized_counts[key] for key in sorted(normalized_counts)}
    if "seed" in manifest and manifest["seed"] is not None:
        normalized["seed"] = _validate_seed(manifest["seed"])
    if "output_sha256" in manifest and manifest["output_sha256"] is not None:
        normalized["output_sha256"] = _require_hex64(manifest["output_sha256"], "output_sha256")
    for key in ("input_file", "output_file"):
        if key in normalized and normalized[key] is not None:
            normalized[key] = _require_basename(normalized[key], key)
    unseen_files = normalized.get("unseen_files")
    if unseen_files is not None:
        if not isinstance(unseen_files, list):
            raise ValueError("teacher manifest unseen_files must be a list")
        for entry in unseen_files:
            _require_basename(entry, "unseen_files entry")
        if len(set(unseen_files)) != len(unseen_files):
            raise ValueError("teacher manifest unseen_files contains duplicate entries")
        normalized["unseen_files"] = sorted(unseen_files)
    return normalized


def _split_counts(total: int, train_ratio: object, validation_ratio: object):
    train_dec = _ratio_to_decimal(train_ratio, "train_ratio")
    validation_dec = _ratio_to_decimal(validation_ratio, "validation_ratio")
    if train_dec <= 0 or train_dec >= 1:
        raise ValueError("train_ratio must be strictly between 0 and 1")
    if validation_dec <= 0 or validation_dec >= 1:
        raise ValueError("validation_ratio must be strictly between 0 and 1")
    if train_dec + validation_dec != Decimal(1):
        raise ValueError("train_ratio and validation_ratio must sum to 1")
    validation = int((Decimal(total) * validation_dec).to_integral_value(rounding=ROUND_FLOOR))
    train = total - validation
    return train, validation, float(train_dec), float(validation_dec)


def build_config(
    dataset_card: dict,
    teacher_manifest: dict | None = None,
    *,
    seed: int | None = None,
    dataset_card_file: str | None = None,
    teacher_manifest_file: str | None = None,
    base_model: str = DEFAULT_BASE_MODEL,
    rank: int = DEFAULT_RANK,
    alpha: int = DEFAULT_ALPHA,
    epochs: int = DEFAULT_EPOCHS,
    min_steps: int = DEFAULT_MIN_STEPS,
    learning_rate: float = DEFAULT_LEARNING_RATE,
    max_seq_len: int = DEFAULT_MAX_SEQ_LEN,
    train_ratio: float = DEFAULT_TRAIN_RATIO,
    validation_ratio: float = DEFAULT_VALIDATION_RATIO,
    eligible_packs=None,
    exact_byte_hashes: bool = False,
    dataset_card_sha256: str | None = None,
    teacher_manifest_sha256: str | None = None,
) -> dict:
    """Build the SiDoRA v2 training config dict from validated inputs.

    Raises ``ValueError`` on any missing, malformed, duplicate, or
    hash/count mismatching input. The result carries ``config_sha256``
    computed over the canonical JSON of the config without that key.
    """
    card = validate_dataset_card(dataset_card)
    manifest = None
    if teacher_manifest is not None:
        manifest = validate_teacher_manifest(teacher_manifest)

    total = card["total_records"]
    if manifest is not None:
        counts = manifest["counts"]
        manifest_input = manifest.get("input_file")
        if manifest_input is not None and manifest_input == card["corpus_file"]:
            if counts["in"] != total:
                raise ValueError(
                    f"teacher manifest counts.in={counts['in']} describes the card corpus "
                    f"{card['corpus_file']!r} but total_records={total}"
                )
        card_manifest = card.get("manifest")
        if isinstance(card_manifest, dict):
            card_output = card_manifest.get("output_file")
            manifest_output = manifest.get("output_file")
            if card_output is not None and manifest_output is not None and card_output != manifest_output:
                raise ValueError(
                    "teacher manifest output_file does not match the dataset card manifest descriptor"
                )
            card_sha = card_manifest.get("sha256")
            manifest_sha = manifest.get("output_sha256")
            if card_sha is not None and manifest_sha is not None and card_sha != manifest_sha:
                raise ValueError(
                    "teacher manifest output_sha256 does not match the dataset card manifest descriptor"
                )

    if seed is not None:
        resolved_seed = _validate_seed(seed)
    elif manifest is not None and manifest.get("seed") is not None:
        resolved_seed = _validate_seed(manifest["seed"])
    else:
        resolved_seed = DEFAULT_SEED

    if not isinstance(base_model, str) or not base_model.strip() or base_model != base_model.strip():
        raise ValueError("base_model must be a non-empty model id without surrounding whitespace")
    if (
        " " in base_model
        or "\\" in base_model
        or base_model.startswith("/")
        or pathlib.Path(base_model).is_absolute()
        or pathlib.PureWindowsPath(base_model).is_absolute()
    ):
        raise ValueError("base_model must be a model id, not an absolute or local path")

    if not isinstance(exact_byte_hashes, bool):
        raise ValueError("exact_byte_hashes must be a boolean")
    if dataset_card_sha256 is not None:
        dataset_card_sha256 = _require_hex64(dataset_card_sha256, "dataset_card_sha256")
    if teacher_manifest_sha256 is not None:
        teacher_manifest_sha256 = _require_hex64(teacher_manifest_sha256, "teacher_manifest_sha256")
    if exact_byte_hashes:
        if dataset_card_sha256 is None:
            raise ValueError("exact_byte_hashes requires dataset_card_sha256")
        if teacher_manifest is not None and teacher_manifest_sha256 is None:
            raise ValueError("exact_byte_hashes requires teacher_manifest_sha256")

    resolved_eligible = list(card["teacher_incoda_slugs"])
    if eligible_packs is not None:
        if isinstance(eligible_packs, (str, bytes)) or not isinstance(eligible_packs, (list, tuple, set, frozenset)):
            raise ValueError("eligible_packs must be a sequence of pack names")
        candidate = list(eligible_packs)
        if not candidate:
            raise ValueError("eligible_packs must be a non-empty list")
        for entry in candidate:
            if not isinstance(entry, str) or not entry.strip():
                raise ValueError("eligible_packs entries must be non-empty strings")
        if len(set(candidate)) != len(candidate):
            raise ValueError("eligible_packs contains duplicate entries")
        if sorted(candidate) != card["teacher_incoda_slugs"]:
            raise ValueError("eligible_packs must match the eligible packs exactly")
        resolved_eligible = sorted(candidate)
    if "eligible_packs" in card and sorted(card["eligible_packs"]) != resolved_eligible:
        raise ValueError("eligible_packs must match the eligible packs exactly")

    rank_v = _require_int(rank, "rank", 1)
    if rank_v > MAX_RANK:
        raise ValueError(f"rank must be at most {MAX_RANK}")
    alpha_v = _require_int(alpha, "alpha", 1)
    if alpha_v > MAX_ALPHA:
        raise ValueError(f"alpha must be at most {MAX_ALPHA}")
    epochs_v = _require_int(epochs, "epochs", 1)
    if epochs_v > MAX_EPOCHS:
        raise ValueError(f"epochs must be between 1 and {MAX_EPOCHS}")
    min_steps_v = _require_int(min_steps, "min_steps", 0)
    if min_steps_v != 0:
        raise ValueError("min_steps must be 0; forced minimum steps overfit small sets")
    max_seq_len_v = _require_int(max_seq_len, "max_seq_len", MIN_MAX_SEQ_LEN)
    if max_seq_len_v > MAX_MAX_SEQ_LEN:
        raise ValueError(f"max_seq_len must be at most {MAX_MAX_SEQ_LEN}")
    if isinstance(learning_rate, bool) or not isinstance(learning_rate, (int, float)):
        raise ValueError("learning_rate must be a positive number")
    lr_dec = _ratio_to_decimal(learning_rate, "learning_rate")
    if lr_dec <= 0:
        raise ValueError("learning_rate must be a positive number")
    if lr_dec > MAX_LEARNING_RATE:
        raise ValueError("learning_rate must be at most 0.001")

    train_count, validation_count, train_f, validation_f = _split_counts(
        total, train_ratio, validation_ratio
    )

    card_file_name = None
    if dataset_card_file is not None:
        card_file_name = _require_basename(dataset_card_file, "dataset_card_file")
    manifest_file_name = None
    if teacher_manifest_file is not None:
        manifest_file_name = _require_basename(teacher_manifest_file, "teacher_manifest_file")

    dataset_card_descriptor = {
        "file": card_file_name,
        "schema_version": card["schema_version"],
        "sha256": sha256_text(canonical_json(card)),
    }
    if exact_byte_hashes:
        dataset_card_descriptor["byte_sha256"] = dataset_card_sha256

    manifest_descriptor = None
    if manifest is not None:
        manifest_descriptor = {
            "counts": manifest["counts"],
            "file": manifest_file_name,
            "input_file": manifest.get("input_file"),
            "output_file": manifest.get("output_file"),
            "output_sha256": manifest.get("output_sha256"),
            "seed": manifest.get("seed"),
            "sha256": sha256_text(canonical_json(manifest)),
            "unseen_files": manifest.get("unseen_files"),
        }
        if exact_byte_hashes:
            manifest_descriptor["byte_sha256"] = teacher_manifest_sha256

    combined = compute_input_sha256(card, manifest)
    if exact_byte_hashes:
        combined = sha256_text(
            canonical_json(
                {
                    "dataset_card_byte_sha256": dataset_card_sha256,
                    "dataset_card_sha256": dataset_card_descriptor["sha256"],
                    "teacher_manifest_byte_sha256": teacher_manifest_sha256,
                    "teacher_manifest_sha256": (
                        manifest_descriptor["sha256"] if manifest_descriptor is not None else None
                    ),
                }
            )
        )

    config: dict = {
        "adapter_format": ADAPTER_FORMAT,
        "base_model": {"name": base_model},
        "corpus": {
            "file": card["corpus_file"],
            "sha256": card["corpus_sha256"],
            "total_records": total,
        },
        "inputs": {
            "combined_sha256": combined,
            "dataset_card": dataset_card_descriptor,
            "teacher_manifest": manifest_descriptor,
        },
        "eligible_packs": resolved_eligible,
        "receipts": {
            "input_byte_hash_mode": "exact" if exact_byte_hashes else "canonical",
            "inputs": {
                "dataset_card": {
                    "byte_sha256": dataset_card_sha256 if exact_byte_hashes else None,
                    "sha256": dataset_card_descriptor["sha256"],
                },
                "teacher_manifest": {
                    "byte_sha256": teacher_manifest_sha256 if (exact_byte_hashes and manifest is not None) else None,
                    "sha256": manifest_descriptor["sha256"] if manifest_descriptor is not None else None,
                },
            },
        },
        "leakage": {
            "excluded_unseen_count": card["excluded_unseen_count"],
            "excluded_unseen_ids": card["excluded_unseen_ids"],
            "fence": "normalized prompt SHA-256 and trigram Jaccard >= 0.70 against unseen prompts",
            "jaccard_threshold": LEAKAGE_JACCARD_THRESHOLD,
        },
        "per_pack": card["per_pack"],
        "per_split": card["per_split"],
        "schema_version": SCHEMA_VERSION,
        "seed": resolved_seed,
        "split": {
            "assignment": "deterministic by canonical trajectory order with the recorded seed",
            "counts": {"train": train_count, "validation": validation_count},
            "ratios": {"train": train_f, "validation": validation_f},
            "total_records": total,
        },
        "teacher_incoda_slugs": card["teacher_incoda_slugs"],
        "total_records": total,
        "training": {
            "adapter_format": ADAPTER_FORMAT,
            "alpha": alpha_v,
            "decomposition": "dora",
            "epochs": epochs_v,
            "learning_rate": float(lr_dec),
            "max_seq_len": max_seq_len_v,
            "min_steps": min_steps_v,
            "rank": rank_v,
            "target_modules": sorted(TARGET_MODULES),
        },
    }
    config["config_sha256"] = compute_config_hash(config)
    return config


# Descriptive aliases for callers that prefer the fuller names.
build_training_config = build_config
prepare_config = build_config


def render_config(config: dict) -> bytes:
    """Render a config dict as canonical sorted JSON bytes, LF terminated."""
    return (json.dumps(config, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _object_without_duplicate_keys(pairs):
    obj: dict = {}
    for key, value in pairs:
        if key in obj:
            raise _DuplicateKeyError(key)
        obj[key] = value
    return obj


def load_json_object(path: pathlib.Path) -> dict:
    """Load a JSON object file, failing closed with basename-only messages."""
    data, parsed = _load_json_object_with_bytes(path)
    return parsed


def _load_json_object_with_bytes(path: pathlib.Path):
    p = pathlib.Path(path)
    if not p.is_file():
        raise ValueError(f"expected a file at {p.name}")
    try:
        data = p.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read input at {p.name} ({exc.strerror or 'I/O error'})") from exc
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"input at {p.name} is not valid UTF-8: {exc.reason}") from exc
    try:
        parsed = json.loads(text, object_pairs_hook=_object_without_duplicate_keys)
    except _DuplicateKeyError as exc:
        raise ValueError(f"duplicate JSON key {str(exc)!r} at {p.name}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed JSON at {p.name}: {exc.msg}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"expected a JSON object at {p.name}")
    return data, parsed


def build_config_from_files(dataset_card_path, manifest_path=None, **kwargs) -> dict:
    """Load validated inputs from files and build the training config."""
    card_path = pathlib.Path(dataset_card_path)
    exact = bool(kwargs.get("exact_byte_hashes", False))
    if exact:
        card_bytes, card = _load_json_object_with_bytes(card_path)
        computed_card = sha256_bytes(card_bytes)
        supplied_card = kwargs.get("dataset_card_sha256")
        if supplied_card is not None and supplied_card != computed_card:
            raise ValueError("dataset_card_sha256 does not match the exact input bytes")
        kwargs["dataset_card_sha256"] = computed_card
        manifest = None
        manifest_file_name = None
        if manifest_path is not None:
            manifest_path_p = pathlib.Path(manifest_path)
            manifest_bytes, manifest = _load_json_object_with_bytes(manifest_path_p)
            manifest_file_name = manifest_path_p.name
            computed_manifest = sha256_bytes(manifest_bytes)
            supplied_manifest = kwargs.get("teacher_manifest_sha256")
            if supplied_manifest is not None and supplied_manifest != computed_manifest:
                raise ValueError("teacher_manifest_sha256 does not match the exact input bytes")
            kwargs["teacher_manifest_sha256"] = computed_manifest
    else:
        card = load_json_object(card_path)
        manifest = None
        manifest_file_name = None
        if manifest_path is not None:
            manifest_path_p = pathlib.Path(manifest_path)
            manifest = load_json_object(manifest_path_p)
            manifest_file_name = manifest_path_p.name
    return build_config(
        card,
        manifest,
        dataset_card_file=card_path.name,
        teacher_manifest_file=manifest_file_name,
        **kwargs,
    )


def _resolve_out_file(out: pathlib.Path) -> pathlib.Path:
    out_p = pathlib.Path(out).expanduser()
    try:
        if out_p.is_dir():
            return out_p / _DEFAULT_OUT_NAME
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
            "Build a deterministic SiDoRA v2 training config JSON from a "
            "teacher dataset card and an optional SFT stats manifest."
        )
    )
    ap.add_argument(
        "--dataset-card", "--card", "--input", dest="dataset_card",
        default=str(DEFAULT_DATASET_CARD),
        help="Teacher dataset card JSON input (default: sidora/teacher_dataset_card.json derived from this script).",
    )
    ap.add_argument(
        "--manifest", dest="manifest", default=None,
        help="Teacher corpus SFT stats manifest JSON validated against the card; when given, a missing or mismatched manifest fails closed.",
    )
    ap.add_argument(
        "--out", "--output", dest="out",
        default=str(DEFAULT_OUT),
        help="Output training config JSON path, or a directory (default: sidora/sidora_v2_training_config.json derived from this script).",
    )
    ap.add_argument("--seed", type=int, default=None, help="Non-boolean integer seed; defaults to the manifest seed or 42.")
    ap.add_argument("--base-model", default=DEFAULT_BASE_MODEL, help="Frozen base model id recorded in the config.")
    ap.add_argument("--rank", type=int, default=DEFAULT_RANK, help="SiDoRA adapter rank (default 16).")
    ap.add_argument("--alpha", type=int, default=DEFAULT_ALPHA, help="SiDoRA adapter alpha (default 32).")
    ap.add_argument("--epochs", type=int, default=DEFAULT_EPOCHS, help="Training epochs, 1 to 3 (default 1).")
    ap.add_argument("--min-steps", type=int, default=DEFAULT_MIN_STEPS, help="Minimum optimizer steps; only 0 is accepted (default 0).")
    ap.add_argument("--learning-rate", type=float, default=DEFAULT_LEARNING_RATE, help="Learning rate, finite and at most 0.001.")
    ap.add_argument("--max-seq-len", type=int, default=DEFAULT_MAX_SEQ_LEN, help="Maximum sequence length, 128 to 8192 (default 4096).")
    ap.add_argument("--eligible-pack", dest="eligible_packs", action="append", default=None, metavar="PACK", help="Explicitly eligible pack; repeatable. Must match the card packs exactly when given.")
    ap.add_argument("--exact-byte-hashes", action="store_true", help="Record SHA-256 of the exact raw input file bytes in receipts.")
    ap.add_argument("--train-ratio", type=float, default=DEFAULT_TRAIN_RATIO, help="Train split ratio; must sum with --validation-ratio to 1 (default 0.9).")
    ap.add_argument("--validation-ratio", type=float, default=DEFAULT_VALIDATION_RATIO, help="Validation split ratio (default 0.1).")
    ap.add_argument(
        "--check", action="store_true",
        help="Recompute the expected config and compare it with --out without modifying it; exit nonzero on mismatch.",
    )
    args = ap.parse_args(argv)

    try:
        config = build_config_from_files(
            pathlib.Path(args.dataset_card),
            pathlib.Path(args.manifest) if args.manifest else None,
            seed=args.seed,
            base_model=args.base_model,
            rank=args.rank,
            alpha=args.alpha,
            epochs=args.epochs,
            min_steps=args.min_steps,
            learning_rate=args.learning_rate,
            max_seq_len=args.max_seq_len,
            train_ratio=args.train_ratio,
            validation_ratio=args.validation_ratio,
            eligible_packs=args.eligible_packs,
            exact_byte_hashes=args.exact_byte_hashes,
        )
        data = render_config(config)
        out_file = _resolve_out_file(pathlib.Path(args.out))
        if args.check:
            if not out_file.is_file():
                raise ValueError("--check failed: output file does not exist")
            if out_file.read_bytes() != data:
                raise ValueError("--check failed: output does not match recomputed config")
            print(
                f"SIDORA_V2_CONFIG_CHECK_OK {out_file.name} "
                f"records={config['total_records']} sha256={config['config_sha256']}"
            )
            return 0
        _write_atomic(out_file, data)
        print(
            f"SIDORA_V2_CONFIG_READY {out_file.name} "
            f"records={config['total_records']} sha256={config['config_sha256']}"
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
