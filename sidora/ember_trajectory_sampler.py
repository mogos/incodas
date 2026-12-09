#!/usr/bin/env python3
"""Deterministically sample Ember+InCoDa teacher trajectories (SiDoRA v2).

This module samples rich oracle-verified teacher trajectory candidates
from discovered pack manifests (or from explicitly supplied fixture
pack directories) and emits accepted records in the exact v2 schema
defined by ``sidora/build_teacher_corpus_v2.py`` (see
``docs/TEACHER-CORPUS-SCHEMA-V2.md``): the 17 ``TRAJECTORY_FIELDS``,
canonical JSON with sorted keys and compact separators, LF endings,
rows sorted by ``trajectory_id``.

Pipeline, in fixed order so every rejection is attributable:

1. Candidate collection per pack.  A candidate is marked
   ``oracle_verified=True`` only when the pack ``manifest.json`` exists
   and validates (JSON object whose ``slug``, when present, is a
   non-empty string equal to the pack directory name) AND the bench
   evidence exists and validates AND, for ``dev_task`` candidates, the
   dev receipt verdict is ``passed``.  Layer candidates additionally
   require a non-empty readable layer file.  Any candidate that fails
   this gate is rejected with an ``oracle_unverified: ...`` reason
   instead of being emitted.
2. Deduplication by ``trajectory_id`` (first in deterministic
   ``(trajectory_id, canonical JSON)`` order wins; input order never
   matters).
3. Leakage exclusion: candidates whose trajectory id or record id is
   an unseen bench id, whose source hash or normalized prompt hash is
   an unseen hash, whose prompt trigram Jaccard similarity against an
   unseen prompt is >= 0.70, or whose assistant content contains a
   normalized unseen prompt are rejected.  Caller supplied
   ``unseen_ids`` / ``unseen_hashes`` / ``unseen_prompts`` apply on top
   of each pack local unseen fence.
4. Oracle re-validation of the emitted record itself: exact v2 field
   set, ``trajectory_hash`` recomputation, ``passed`` verdict with
   score 1.0, and system/user/assistant messages with user == prompt.
5. Seed controlled sampling: when ``limit`` is given, a
   ``random.Random(seed)`` shuffle of the sorted surviving pool picks
   the sample; the emitted rows are then sorted by ``trajectory_id``
   again so the JSONL bytes are sorted and deterministic.

Stdlib only.  No timestamps and no absolute paths in emitted rows.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import pathlib
import random
import re
import sys


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


DEFAULT_SEED = 0
DEFAULT_OUT_NAME = "ember_trajectory_sample.jsonl"
JACCARD_REFUSAL_THRESHOLD = 0.70

TRAJECTORY_FIELDS = (
    "id",
    "trajectory_id",
    "pack",
    "pack_slug",
    "split",
    "kind",
    "record_id",
    "prompt",
    "messages",
    "oracle_kind",
    "oracle_outcome",
    "oracle_verdict",
    "oracle_score",
    "oracle_detail",
    "source_hash",
    "pack_context_hash",
    "trajectory_hash",
)

TEACHER_SYSTEM_TEMPLATE = (
    "You are Ember+InCoDa, an oracle-verified teacher for the {slug} pack "
    "in the mogos/incodas repository. Follow the pack layers exactly, "
    "satisfy the mechanical oracle, and return only the requested artifact."
)

SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
_SKIP_DIRS_CASEFOLD = frozenset(d.casefold() for d in SKIP_DIRS)


# --- Canonical helpers (identical rules to build_teacher_corpus_v2) ---

def canonical_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def source_hash(record: dict) -> str:
    return sha256_text(canonical_json(record))


def compute_trajectory_hash(row: dict) -> str:
    payload = {key: value for key, value in row.items() if key != "trajectory_hash"}
    return sha256_text(canonical_json(payload))


def norm_prompt(prompt: str) -> str:
    return re.sub(r"\s+", " ", prompt.strip().casefold())


def trigrams(text: str) -> set[str]:
    normalized = norm_prompt(text)
    if len(normalized) < 3:
        return {normalized} if normalized else set()
    return {normalized[i:i + 3] for i in range(len(normalized) - 2)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def _load_builder():
    """Load the sibling v2 builder module when present, else None."""
    path = pathlib.Path(__file__).resolve().parent / "build_teacher_corpus_v2.py"
    try:
        spec = importlib.util.spec_from_file_location(
            "ember_sampler_build_teacher_corpus_v2", path
        )
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


_BUILDER = _load_builder()


def _builder_call(name, *args, **kwargs):
    fn = getattr(_BUILDER, name, None) if _BUILDER is not None else None
    return fn(*args, **kwargs) if callable(fn) else None


def _validate_seed(seed: object) -> int:
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer")
    return seed


def _validate_limit(limit: object) -> int | None:
    if limit is None:
        return None
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("limit must be a non-negative integer or None")
    if limit < 0:
        raise ValueError("limit must be a non-negative integer or None")
    return limit


def _scrub_paths(text: str, prefixes: tuple[str, ...]) -> str:
    cleaned = text
    for prefix in sorted(set(prefixes), key=lambda p: (-len(p), p)):
        if len(prefix) < 2 or prefix == "/":
            continue
        cleaned = cleaned.replace(prefix, ".")
    return cleaned


def _layer_headings(body: str) -> list[str]:
    got = _builder_call("_layer_headings", body)
    if got is not None:
        return list(got)
    return [line.strip() for line in body.splitlines() if line.lstrip().startswith("#")]


def _dev_assistant_content(slug, record, verdict, score, detail, layer_stems):
    got = _builder_call(
        "_dev_assistant_content", slug, record, verdict, score, detail, layer_stems
    )
    if got is not None:
        return got
    oracle_kind = record.get("oracle_kind") or "unspecified"
    oracle_spec = record.get("oracle_spec", {})
    layers_hint = ", ".join(layer_stems) if layer_stems else "none"
    score_text = "null" if score is None else repr(float(score))
    return (
        f"Oracle kind: {oracle_kind}. Oracle verdict: {verdict} "
        f"(score {score_text}, detail: {detail}).\n"
        f"Satisfy this mechanical oracle spec exactly:\n"
        f"{canonical_json(oracle_spec)}\n"
        f"Apply the {slug} pack invariants (layers: {layers_hint}) "
        f"and return only the requested artifact."
    )


# --- Discovery (mirrors tools/incodafab.py and the v2 builder) ---

def discover_packs(root: pathlib.Path) -> list[pathlib.Path]:
    got = _builder_call("discover_packs", pathlib.Path(root))
    if got is not None:
        return list(got)
    packs: list[pathlib.Path] = []
    try:
        root_p = pathlib.Path(root)
        children = sorted(root_p.iterdir(), key=lambda p: (p.name.casefold(), p.name))
        root_resolved = root_p.resolve()
    except (OSError, RuntimeError, ValueError, AttributeError):
        return packs
    for child in children:
        try:
            if (
                not child.is_dir()
                or child.name.casefold() in _SKIP_DIRS_CASEFOLD
                or child.name.startswith(".")
            ):
                continue
            if child.is_symlink():
                resolved = child.resolve()
                if resolved.parent != root_resolved or resolved.name != child.name:
                    continue
            if (child / "manifest.json").is_file():
                packs.append(child)
        except OSError:
            continue
    return packs


# --- Result containers ---
# Plain classes (no dataclasses): the module is loaded by tests via
# importlib spec without sys.modules registration, which dataclass
# processing does not tolerate.

class RejectedCandidate:
    __slots__ = ("trajectory_id", "pack_slug", "record_id", "reason", "oracle_verified")

    def __init__(self, trajectory_id, pack_slug, record_id, reason, oracle_verified=False):
        self.trajectory_id = trajectory_id
        self.pack_slug = pack_slug
        self.record_id = record_id
        self.reason = reason
        self.oracle_verified = bool(oracle_verified)

    def to_dict(self):
        return {
            "trajectory_id": self.trajectory_id,
            "pack_slug": self.pack_slug,
            "record_id": self.record_id,
            "reason": self.reason,
            "oracle_verified": bool(self.oracle_verified),
        }


class SamplingResult:
    __slots__ = ("records", "rejected", "stats")

    def __init__(self, records=None, rejected=None, stats=None):
        self.records = records if records is not None else []
        self.rejected = rejected if rejected is not None else []
        self.stats = stats if stats is not None else {}

    @property
    def emitted(self):
        return self.records

    @property
    def accepted(self):
        return self.records

    def to_dict(self):
        return {
            "records": self.records,
            "rejected": self.rejected,
            "stats": self.stats,
        }


class _Candidate:
    __slots__ = (
        "trajectory_id", "pack_slug", "record_id", "kind", "record",
        "oracle_verified", "oracle_reason", "source_hash_value", "prompt",
        "assistant_content", "unseen_ids", "unseen_hashes",
        "unseen_trigrams", "unseen_normalized",
    )

    def __init__(self, trajectory_id="", pack_slug="", record_id="", kind="",
                 record=None, oracle_verified=False, oracle_reason="",
                 source_hash_value="", prompt="", assistant_content="",
                 unseen_ids=frozenset(), unseen_hashes=frozenset(),
                 unseen_trigrams=(), unseen_normalized=()):
        self.trajectory_id = trajectory_id
        self.pack_slug = pack_slug
        self.record_id = record_id
        self.kind = kind
        self.record = record
        self.oracle_verified = bool(oracle_verified)
        self.oracle_reason = oracle_reason
        self.source_hash_value = source_hash_value
        self.prompt = prompt
        self.assistant_content = assistant_content
        self.unseen_ids = unseen_ids
        self.unseen_hashes = unseen_hashes
        self.unseen_trigrams = unseen_trigrams
        self.unseen_normalized = unseen_normalized


class _Fence:
    __slots__ = ("ids", "hashes", "trigram_sets", "normalized", "error")

    def __init__(self, ids=frozenset(), hashes=frozenset(), trigram_sets=(),
                 normalized=(), error=""):
        self.ids = ids
        self.hashes = hashes
        self.trigram_sets = trigram_sets
        self.normalized = normalized
        self.error = error


def _make_fence(unseen_records=(), unseen_prompts=()) -> _Fence:
    ids: set[str] = set()
    hashes: set[str] = set()
    trigram_sets: list[frozenset] = []
    normalized: list[str] = []
    rows = []
    for rec in unseen_records or ():
        if isinstance(rec, dict) and isinstance(rec.get("prompt"), str):
            rows.append(rec)
    rows.sort(key=lambda r: (str(r.get("id", "")), canonical_json(r)))
    for rec in rows:
        if isinstance(rec.get("id"), str) and rec.get("id"):
            ids.add(rec["id"])
        hashes.add(source_hash(rec))
        norm = norm_prompt(rec["prompt"])
        hashes.add(sha256_text(norm))
        trigram_sets.append(frozenset(trigrams(rec["prompt"])))
        normalized.append(norm)
    for prompt in unseen_prompts or ():
        if isinstance(prompt, str) and prompt.strip():
            norm = norm_prompt(prompt)
            hashes.add(sha256_text(norm))
            trigram_sets.append(frozenset(trigrams(prompt)))
            normalized.append(norm)
    return _Fence(
        ids=frozenset(ids),
        hashes=frozenset(hashes),
        trigram_sets=tuple(trigram_sets),
        normalized=tuple(normalized),
    )


def _merge_fence(global_fence: _Fence, extra_ids, extra_hashes) -> _Fence:
    ids = set(global_fence.ids)
    for value in extra_ids or ():
        if isinstance(value, str) and value:
            ids.add(value)
    hashes = set(global_fence.hashes)
    for value in extra_hashes or ():
        if isinstance(value, str) and value:
            hashes.add(value.casefold())
    return _Fence(
        ids=frozenset(ids),
        hashes=frozenset(hashes),
        trigram_sets=global_fence.trigram_sets,
        normalized=global_fence.normalized,
        error=global_fence.error,
    )


def _validate_record(record: object) -> str:
    """Return '' when record is a valid oracle-verified v2 row, else a reason."""
    if not isinstance(record, dict):
        return "record_not_object"
    fields = set(record.keys())
    expected = set(TRAJECTORY_FIELDS)
    if fields != expected:
        missing = sorted(expected - fields)
        extra = sorted(fields - expected)
        return f"field_set_mismatch missing={missing} extra={extra}"
    if record.get("id") != record.get("trajectory_id"):
        return "id_trajectory_id_mismatch"
    tid = record.get("trajectory_id")
    if not isinstance(tid, str) or not tid:
        return "empty_trajectory_id"
    if record.get("pack") != record.get("pack_slug"):
        return "pack_slug_mismatch"
    if not isinstance(record.get("pack_slug"), str) or not record.get("pack_slug"):
        return "empty_pack_slug"
    if record.get("split") != "dev":
        return "split_not_dev"
    if record.get("kind") not in ("dev_task", "layer_rule"):
        return "unknown_kind"
    if record.get("oracle_outcome") != "passed" or record.get("oracle_verdict") != "passed":
        return "oracle_not_passed"
    score = record.get("oracle_score")
    if isinstance(score, bool) or score != 1.0:
        return "oracle_score_not_1.0"
    prompt = record.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return "empty_prompt"
    messages = record.get("messages")
    if not isinstance(messages, list) or len(messages) != 3:
        return "messages_not_three"
    roles = []
    for msg in messages:
        if not isinstance(msg, dict) or set(msg.keys()) != {"role", "content"}:
            return "message_shape_invalid"
        if not isinstance(msg.get("content"), str):
            return "message_content_not_string"
        roles.append(msg.get("role"))
    if roles != ["system", "user", "assistant"]:
        return "message_roles_invalid"
    if messages[1]["content"] != prompt:
        return "user_prompt_mismatch"
    for key in ("source_hash", "pack_context_hash", "trajectory_hash"):
        val = record.get(key)
        if not isinstance(val, str) or len(val) != 64:
            return f"hash_shape_invalid:{key}"
        try:
            int(val, 16)
        except ValueError:
            return f"hash_shape_invalid:{key}"
        if val != val.casefold():
            return f"hash_shape_invalid:{key}"
    if compute_trajectory_hash(record) != record.get("trajectory_hash"):
        return "trajectory_hash_mismatch"
    return ""


def _assistant_of(record: dict) -> str:
    messages = record.get("messages")
    if isinstance(messages, list):
        for msg in messages:
            if isinstance(msg, dict) and msg.get("role") == "assistant":
                content = msg.get("content")
                return content if isinstance(content, str) else ""
    return ""


def _leakage_reason(candidate: _Candidate, fence: _Fence) -> str:
    if candidate.trajectory_id in fence.ids or (
        candidate.record_id and candidate.record_id in fence.ids
    ):
        return "leakage_unseen_id"
    cand_hashes = set(fence_hashes_for(candidate))
    if cand_hashes & set(fence.hashes):
        return "leakage_unseen_hash"
    cand_tris = trigrams(candidate.prompt) if candidate.prompt else set()
    if cand_tris and any(
        jaccard(cand_tris, set(other)) >= JACCARD_REFUSAL_THRESHOLD
        for other in fence.trigram_sets
    ):
        return "leakage_trigram_jaccard"
    if candidate.assistant_content:
        haystack = norm_prompt(candidate.assistant_content)
        for needle in fence.normalized:
            if needle and needle in haystack:
                return "leakage_assistant_containment"
    return ""


def fence_hashes_for(candidate: _Candidate) -> set[str]:
    values: set[str] = set()
    if candidate.source_hash_value:
        values.add(candidate.source_hash_value.casefold())
    if candidate.prompt:
        values.add(sha256_text(norm_prompt(candidate.prompt)))
    return values


def _classify(reason: str) -> str:
    if reason.startswith("duplicate_"):
        return "deduped"
    if reason.startswith("leakage_"):
        return "leaked_blocked"
    return "oracle_rejected"


def _filter_and_sample(candidates, seed, limit, global_fence) -> SamplingResult:
    seed = _validate_seed(seed)
    limit = _validate_limit(limit)
    ordered = sorted(
        candidates,
        key=lambda c: (
            c.trajectory_id,
            canonical_json(c.record) if isinstance(c.record, dict) else "",
            c.pack_slug,
            c.record_id,
            c.oracle_reason,
        ),
    )
    rejected: list[RejectedCandidate] = []
    seen_ids: set[str] = set()
    pool: list[_Candidate] = []
    for cand in ordered:
        if cand.trajectory_id in seen_ids:
            rejected.append(RejectedCandidate(
                trajectory_id=cand.trajectory_id,
                pack_slug=cand.pack_slug,
                record_id=cand.record_id,
                reason="duplicate_trajectory_id",
                oracle_verified=False,
            ))
            continue
        seen_ids.add(cand.trajectory_id)
        fence = _Fence(
            ids=frozenset(set(cand.unseen_ids) | set(global_fence.ids)),
            hashes=frozenset(set(cand.unseen_hashes) | set(global_fence.hashes)),
            trigram_sets=tuple(cand.unseen_trigrams) + tuple(global_fence.trigram_sets),
            normalized=tuple(cand.unseen_normalized) + tuple(global_fence.normalized),
            error=cand.oracle_reason if cand.oracle_reason.startswith("leakage_") else "",
        )
        leak = _leakage_reason(cand, fence)
        if leak:
            rejected.append(RejectedCandidate(
                trajectory_id=cand.trajectory_id,
                pack_slug=cand.pack_slug,
                record_id=cand.record_id,
                reason=leak,
                oracle_verified=False,
            ))
            continue
        if not cand.oracle_verified or cand.record is None:
            reason = cand.oracle_reason or "oracle_unverified:missing_oracle_evidence"
            if not reason.startswith(("oracle_", "leakage_")):
                reason = f"oracle_unverified:{reason}"
            rejected.append(RejectedCandidate(
                trajectory_id=cand.trajectory_id,
                pack_slug=cand.pack_slug,
                record_id=cand.record_id,
                reason=reason,
                oracle_verified=False,
            ))
            continue
        invalid = _validate_record(cand.record)
        if invalid:
            rejected.append(RejectedCandidate(
                trajectory_id=cand.trajectory_id,
                pack_slug=cand.pack_slug,
                record_id=cand.record_id,
                reason=f"oracle_unverified:invalid_record:{invalid}",
                oracle_verified=False,
            ))
            continue
        pool.append(cand)

    not_sampled = 0
    selected = pool
    if limit is not None and limit < len(pool):
        shuffled = list(pool)
        random.Random(seed).shuffle(shuffled)
        selected = shuffled[:limit]
        not_sampled = len(pool) - len(selected)
    records = [c.record for c in selected if c.record is not None]
    records.sort(key=lambda r: (r["trajectory_id"], canonical_json(r)))
    rejected_sorted = sorted(
        rejected,
        key=lambda r: (r.trajectory_id, r.reason, r.pack_slug, r.record_id),
    )
    counts = {"deduped": 0, "leaked_blocked": 0, "oracle_rejected": 0}
    for rej in rejected_sorted:
        counts[_classify(rej.reason)] += 1
    stats = {
        "seed": seed,
        "limit": limit,
        "candidates": len(ordered),
        "emitted": len(records),
        "rejected": len(rejected_sorted),
        "deduped": counts["deduped"],
        "leaked_blocked": counts["leaked_blocked"],
        "oracle_rejected": counts["oracle_rejected"],
        "not_sampled": not_sampled,
    }
    return SamplingResult(
        records=records,
        rejected=[r.to_dict() for r in rejected_sorted],
        stats=stats,
    )


# --- In-memory record sampling ---

def sample_candidate_records(records, *, seed=DEFAULT_SEED, limit=None,
                               unseen_ids=(), unseen_hashes=(), unseen_prompts=(),
                               excluded_ids=(), excluded_hashes=()) -> SamplingResult:
    """Filter and sample already built v2 records deterministically.

    Each input record is stripped of a caller supplied
    ``oracle_verified`` key when present (the v2 output never carries
    it); the candidate is oracle verified only when that flag is not
    ``False`` and the stripped record fully validates, including its
    ``trajectory_hash``.  Deduplication, leakage exclusion against the
    supplied unseen ids/hashes/prompts, and seed sampling then apply
    exactly as in the pack based path.
    """
    _validate_seed(seed)
    _validate_limit(limit)
    global_fence = _make_fence((), list(unseen_prompts or ()))
    global_fence = _merge_fence(
        global_fence,
        list(unseen_ids or ()) + list(excluded_ids or ()),
        list(unseen_hashes or ()) + list(excluded_hashes or ()),
    )
    candidates: list[_Candidate] = []
    for index, raw in enumerate(records or ()):
        if not isinstance(raw, dict):
            candidates.append(_Candidate(
                trajectory_id=f"invalid-record-{index}",
                pack_slug="",
                record_id="",
                kind="",
                record=None,
                oracle_verified=False,
                oracle_reason="oracle_unverified:record_not_object",
            ))
            continue
        supplied_flag = raw.get("oracle_verified", True)
        record = {k: v for k, v in raw.items() if k != "oracle_verified"}
        tid = record.get("trajectory_id") or record.get("id") or ""
        if not isinstance(tid, str):
            tid = str(tid)
        pack_slug = record.get("pack_slug") or record.get("pack") or ""
        if not isinstance(pack_slug, str):
            pack_slug = str(pack_slug)
        record_id = record.get("record_id") or ""
        if not isinstance(record_id, str):
            record_id = str(record_id)
        prompt = record.get("prompt") if isinstance(record.get("prompt"), str) else ""
        invalid = _validate_record(record)
        if supplied_flag is False:
            verified, reason = False, "oracle_unverified:supplied_flag_false"
        elif invalid:
            verified, reason = False, f"oracle_unverified:{invalid}"
        else:
            verified, reason = True, ""
        candidates.append(_Candidate(
            trajectory_id=tid or f"invalid-record-{index}",
            pack_slug=pack_slug,
            record_id=record_id,
            kind=str(record.get("kind", "")),
            record=record if verified else record,
            oracle_verified=verified,
            oracle_reason=reason,
            source_hash_value=str(record.get("source_hash", "")),
            prompt=prompt,
            assistant_content=_assistant_of(record),
        ))
    return _filter_and_sample(candidates, seed, limit, global_fence)


# Alias with a verb style name some callers may expect.
filter_and_sample_records = sample_candidate_records


def deduplicate_by_trajectory_id(records) -> list[dict]:
    """Return records deduplicated by trajectory id, sorted by id."""
    seen: dict[str, dict] = {}
    ordered = sorted(
        [r for r in (records or ()) if isinstance(r, dict)],
        key=lambda r: (
            str(r.get("trajectory_id") or r.get("id") or ""),
            canonical_json(r),
        ),
    )
    for rec in ordered:
        tid = str(rec.get("trajectory_id") or rec.get("id") or "")
        if tid and tid not in seen:
            seen[tid] = rec
    return [seen[key] for key in sorted(seen)]


# --- Pack based candidate collection ---

def _manifest_gate(pack_dir: pathlib.Path) -> tuple[bool, str]:
    man_path = pack_dir / "manifest.json"
    if not man_path.is_file():
        return False, "oracle_unverified:missing_manifest"
    try:
        text = man_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return False, f"oracle_unverified:invalid_manifest:not_utf8:{exc.reason}"
    except OSError as exc:
        return False, f"oracle_unverified:invalid_manifest:unreadable:{exc.strerror or 'I/O error'}"
    try:
        manifest = json.loads(text)
    except json.JSONDecodeError as exc:
        return False, f"oracle_unverified:invalid_manifest:malformed_json:{exc.msg}"
    if not isinstance(manifest, dict):
        return False, "oracle_unverified:invalid_manifest:not_object"
    if "slug" in manifest:
        slug_val = manifest.get("slug")
        if not isinstance(slug_val, str) or not slug_val:
            return False, "oracle_unverified:invalid_manifest:slug_not_nonempty_string"
        if slug_val != pack_dir.name:
            return False, "oracle_unverified:invalid_manifest:slug_mismatch"
    return True, ""


def _load_bench(pack_dir: pathlib.Path, root: pathlib.Path, name: str):
    path = pack_dir / "bench" / name
    got = _builder_call("load_bench_records", path, root)
    if got is not None:
        return list(got), ""
    if not path.exists():
        return [], ""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        return [], f"invalid_bench:{getattr(exc, 'strerror', None) or exc}"
    rows = []
    for line in lines:
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row.get("id"):
            raise ValueError("bench row needs non-empty string id")
        if not isinstance(row.get("prompt"), str) or not row.get("prompt"):
            raise ValueError("bench row needs non-empty string prompt")
        rows.append(row)
    return rows, ""


def _load_outcomes(pack_dir: pathlib.Path, root: pathlib.Path):
    got = _builder_call("_load_dev_receipt_outcomes", pack_dir, root)
    if got is not None:
        return dict(got), ""
    receipt_path = pack_dir / "EVAL-RECEIPT-dev.json"
    if not receipt_path.exists():
        return {}, ""
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    adapted = receipt.get("adapted", {}) if isinstance(receipt, dict) else {}
    if adapted is None:
        adapted = {}
    results = adapted.get("results", []) if isinstance(adapted, dict) else []
    if results is None:
        results = []
    outcomes = {}
    for result in sorted(results, key=lambda r: (str(r.get("id")), canonical_json(r))):
        rid = result.get("id")
        if rid in outcomes:
            continue
        if result.get("infra_error"):
            outcomes[rid] = ("infra_error", None, result.get("detail") or "infra_error")
        elif result.get("passed", result.get("pass")):
            outcomes[rid] = ("passed", 1.0, result.get("detail") or "passed")
        else:
            outcomes[rid] = ("failed", 0.0, result.get("detail") or "failed")
    return outcomes, ""


def _enumerate_layers(pack_dir: pathlib.Path):
    """Return list of (stem, body_or_None, error_reason) in sorted order."""
    layers_dir = pack_dir / "layers"
    files: list[pathlib.Path] = []
    dir_error = ""
    if layers_dir.exists():
        if not layers_dir.is_dir():
            return [], "oracle_unverified:invalid_layer_dir"
        files = sorted(
            (e for e in layers_dir.iterdir() if e.is_file() and e.suffix == ".md"),
            key=lambda item: item.name,
        )
    if not files:
        incoda = pack_dir / "INCODA.md"
        if incoda.is_file():
            files = [incoda]
    out = []
    for path in files:
        try:
            body = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            out.append((path.stem, None, f"oracle_unverified:invalid_layer_file:not_utf8:{exc.reason}"))
            continue
        except OSError as exc:
            out.append((path.stem, None, f"oracle_unverified:invalid_layer_file:unreadable:{exc.strerror or 'I/O error'}"))
            continue
        stripped = body.strip()
        if not stripped:
            out.append((path.stem, None, "oracle_unverified:empty_layer_file"))
            continue
        out.append((path.stem, stripped, ""))
    return out, dir_error


def _collect_pack_candidates(pack_dir: pathlib.Path) -> list[_Candidate]:
    slug = pack_dir.name
    try:
        pack_resolved = pack_dir.resolve()
    except (OSError, RuntimeError, ValueError):
        pack_resolved = pack_dir
    root_resolved = pack_resolved.parent
    prefixes = tuple({root_resolved.as_posix(), pack_resolved.as_posix()})
    manifest_ok, manifest_reason = _manifest_gate(pack_dir)

    fence_error = ""
    try:
        unseen_records, fence_error = _load_bench(pack_dir, root_resolved, "unseen.jsonl")
    except Exception as exc:  # malformed unseen bench poisons the fence
        unseen_records, fence_error = [], f"invalid_unseen_bench:{exc}"
    fence = _make_fence(unseen_records)
    fence_with_error = _Fence(
        ids=fence.ids, hashes=fence.hashes,
        trigram_sets=fence.trigram_sets, normalized=fence.normalized,
        error=fence_error,
    )

    def base_failure(kind_reason=""):
        if not manifest_ok:
            return manifest_reason
        if fence_error:
            return f"leakage_invalid_unseen:{fence_error}"
        return kind_reason

    try:
        dev_records, dev_error = _load_bench(pack_dir, root_resolved, "dev.jsonl")
    except Exception as exc:
        dev_records, dev_error = [], f"invalid_bench_evidence:{exc}"
    try:
        outcomes, outcomes_error = _load_outcomes(pack_dir, root_resolved)
    except Exception as exc:
        outcomes, outcomes_error = {}, f"invalid_receipt:{exc}"

    layer_rows, layer_dir_error = _enumerate_layers(pack_dir)
    valid_layers = [(stem, body) for stem, body, err in layer_rows if body is not None]
    context_pairs = [[stem, sha256_text(body)] for stem, body in valid_layers]
    pack_context_hash = sha256_text(canonical_json(context_pairs))
    layer_stems = tuple(stem for stem, _b in valid_layers)
    system_content = TEACHER_SYSTEM_TEMPLATE.format(slug=slug)

    candidates: list[_Candidate] = []

    def add(cand: _Candidate) -> None:
        cand.unseen_ids = fence_with_error.ids
        cand.unseen_hashes = fence_with_error.hashes
        cand.unseen_trigrams = fence_with_error.trigram_sets
        cand.unseen_normalized = fence_with_error.normalized
        candidates.append(cand)

    bench_by_id: dict[str, list[dict]] = {}
    for rec in dev_records:
        bench_by_id.setdefault(rec["id"], []).append(rec)
    for rows in bench_by_id.values():
        rows.sort(key=lambda r: canonical_json(r))

    candidate_ids = sorted(set(bench_by_id) | set(outcomes))
    for rid in candidate_ids:
        tid = f"{slug}__dev__{rid}"
        failure = base_failure("")
        if not failure and dev_error:
            failure = f"oracle_unverified:{dev_error}"
        if not failure and outcomes_error:
            failure = f"oracle_unverified:{outcomes_error}"
        if not failure and rid not in bench_by_id:
            failure = "oracle_unverified:missing_bench_evidence"
        verdict = score = detail = None
        if not failure:
            if rid not in outcomes:
                failure = "oracle_unverified:no_receipt_verdict"
            else:
                verdict, score, detail = outcomes[rid]
                if verdict != "passed":
                    failure = f"oracle_unverified:verdict_{verdict}"
        if failure:
            prompt0 = bench_by_id[rid][0]["prompt"] if rid in bench_by_id else ""
            add(_Candidate(
                trajectory_id=tid, pack_slug=slug, record_id=rid, kind="dev_task",
                record=None, oracle_verified=False, oracle_reason=failure,
                source_hash_value=source_hash(bench_by_id[rid][0]) if rid in bench_by_id else "",
                prompt=_scrub_paths(prompt0, prefixes) if prompt0 else "",
                assistant_content="",
            ))
            continue
        for record in bench_by_id[rid]:
            prompt = _scrub_paths(record["prompt"], prefixes)
            assistant = _scrub_paths(
                _dev_assistant_content(slug, record, verdict, score, detail, layer_stems),
                prefixes,
            )
            core = {
                "id": tid,
                "trajectory_id": tid,
                "pack": slug,
                "pack_slug": slug,
                "split": "dev",
                "kind": "dev_task",
                "record_id": rid,
                "prompt": prompt,
                "messages": [
                    {"role": "system", "content": system_content},
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": assistant},
                ],
                "oracle_kind": record.get("oracle_kind") or "unspecified",
                "oracle_outcome": verdict,
                "oracle_verdict": verdict,
                "oracle_score": score,
                "oracle_detail": detail,
                "source_hash": source_hash(record),
                "pack_context_hash": pack_context_hash,
            }
            full = dict(core)
            full["trajectory_hash"] = compute_trajectory_hash(core)
            add(_Candidate(
                trajectory_id=tid, pack_slug=slug, record_id=rid, kind="dev_task",
                record=full, oracle_verified=True, oracle_reason="",
                source_hash_value=full["source_hash"], prompt=prompt,
                assistant_content=assistant,
            ))

    if layer_dir_error and not layer_rows and manifest_ok:
        # A present-but-invalid layers entry yields no stem to reject;
        # surface it through any layer candidate path by skipping here.
        pass
    for stem, body, layer_error in layer_rows:
        tid = f"{slug}__layer__{stem}"
        failure = base_failure(layer_error or "")
        if not failure and layer_error:
            failure = layer_error
        if failure or body is None:
            add(_Candidate(
                trajectory_id=tid, pack_slug=slug, record_id=stem, kind="layer_rule",
                record=None, oracle_verified=False,
                oracle_reason=failure or "oracle_unverified:missing_layer_evidence",
                source_hash_value=sha256_text(body) if body else "",
                prompt="",
                assistant_content=body or "",
            ))
            continue
        headings = _layer_headings(body)
        headings_text = "; ".join(headings) or stem
        prompt = _scrub_paths(
            f"Apply the MOGOS {slug} specification ({stem}) cleanly and "
            f"state its non-negotiable engineering invariants: {headings_text}",
            prefixes,
        )
        assistant = _scrub_paths(body, prefixes)
        core = {
            "id": tid,
            "trajectory_id": tid,
            "pack": slug,
            "pack_slug": slug,
            "split": "dev",
            "kind": "layer_rule",
            "record_id": stem,
            "prompt": prompt,
            "messages": [
                {"role": "system", "content": system_content},
                {"role": "user", "content": prompt},
                {"role": "assistant", "content": assistant},
            ],
            "oracle_kind": "incoda_layer",
            "oracle_outcome": "passed",
            "oracle_verdict": "passed",
            "oracle_score": 1.0,
            "oracle_detail": "layer_rule",
            "source_hash": sha256_text(body),
            "pack_context_hash": pack_context_hash,
        }
        full = dict(core)
        full["trajectory_hash"] = compute_trajectory_hash(core)
        add(_Candidate(
            trajectory_id=tid, pack_slug=slug, record_id=stem, kind="layer_rule",
            record=full, oracle_verified=True, oracle_reason="",
            source_hash_value=full["source_hash"], prompt=prompt,
            assistant_content=assistant,
        ))
    return candidates


def sample_from_packs(pack_dirs, *, seed=DEFAULT_SEED, limit=None,
                        unseen_ids=(), unseen_hashes=(), unseen_prompts=(),
                        excluded_ids=(), excluded_hashes=()) -> SamplingResult:
    """Sample candidates from explicitly supplied pack directories.

    Pack directories may be fixture packs whose manifest or bench
    evidence is missing or invalid; such candidates are rejected with
    a reason rather than raising, so oracle rejection is observable.
    """
    _validate_seed(seed)
    _validate_limit(limit)
    dirs = [pathlib.Path(p) for p in (pack_dirs or ())]
    dirs.sort(key=lambda p: (p.name.casefold(), p.name, str(p)))
    candidates: list[_Candidate] = []
    for pack_dir in dirs:
        candidates.extend(_collect_pack_candidates(pack_dir))
    global_fence = _make_fence((), list(unseen_prompts or ()))
    global_fence = _merge_fence(
        global_fence,
        list(unseen_ids or ()) + list(excluded_ids or ()),
        list(unseen_hashes or ()) + list(excluded_hashes or ()),
    )
    result = _filter_and_sample(candidates, seed, limit, global_fence)
    result.stats["packs"] = sorted({p.name for p in dirs})
    return result


def sample_trajectories(root=None, *, pack_dirs=None, seed=DEFAULT_SEED, limit=None,
                          unseen_ids=(), unseen_hashes=(), unseen_prompts=(),
                          excluded_ids=(), excluded_hashes=()) -> SamplingResult:
    """Sample teacher trajectories from discovered packs under root.

    When ``pack_dirs`` is supplied it takes precedence (fixture mode);
    otherwise packs are discovered under ``root`` exactly like the v2
    builder.  ``root`` is required in discovery mode.
    """
    _validate_seed(seed)
    _validate_limit(limit)
    if pack_dirs is not None:
        return sample_from_packs(
            pack_dirs, seed=seed, limit=limit,
            unseen_ids=unseen_ids, unseen_hashes=unseen_hashes,
            unseen_prompts=unseen_prompts,
            excluded_ids=excluded_ids, excluded_hashes=excluded_hashes,
        )
    if root is None:
        raise ValueError("root is required when pack_dirs is not supplied")
    try:
        root_p = pathlib.Path(root).expanduser().resolve()
    except (OSError, RuntimeError, ValueError, AttributeError) as exc:
        raise ValueError("invalid root path") from exc
    if not root_p.is_dir():
        raise ValueError("--root must be an existing directory containing pack manifests (*/manifest.json)")
    packs = discover_packs(root_p)
    if not packs:
        raise ValueError("--root contains no pack manifests (*/manifest.json); refusing to sample")
    return sample_from_packs(
        packs, seed=seed, limit=limit,
        unseen_ids=unseen_ids, unseen_hashes=unseen_hashes,
        unseen_prompts=unseen_prompts,
        excluded_ids=excluded_ids, excluded_hashes=excluded_hashes,
    )


# Verb-style aliases.
build_sample = sample_trajectories
sample_teacher_trajectories = sample_trajectories


def render_jsonl(records) -> bytes:
    """Render records as canonical sorted JSONL bytes, LF terminated."""
    rows = [r for r in (records or ()) if isinstance(r, dict)]
    rows.sort(key=lambda r: (str(r.get("trajectory_id") or r.get("id") or ""), canonical_json(r)))
    return "".join(canonical_json(r) + "\n" for r in rows).encode("utf-8")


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
            "Deterministically sample oracle-verified Ember+InCoDa "
            "teacher trajectories (v2 schema) as sorted JSONL."
        )
    )
    ap.add_argument("--root", default=None,
                    help="Repository root containing pack manifest.json files (discovery mode).")
    ap.add_argument("--pack-dir", action="append", default=None,
                    help="Explicit pack directory (repeatable; fixture mode, takes precedence over --root).")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED,
                    help="Deterministic sampling seed (default: 0).")
    ap.add_argument("--limit", type=int, default=None,
                    help="Maximum number of trajectories to emit after filtering (default: all).")
    ap.add_argument("--out", "--out-dir", dest="out", default=None,
                    help="Output JSONL file path, or a directory.")
    ap.add_argument("--check", action="store_true",
                    help="Recompute the sample and compare it with --out without modifying it.")
    ap.add_argument("--unseen-id", action="append", default=[],
                    help="Extra unseen bench id to exclude (repeatable).")
    ap.add_argument("--unseen-hash", action="append", default=[],
                    help="Extra unseen hash to exclude (repeatable).")
    args = ap.parse_args(argv)
    try:
        if args.pack_dir:
            result = sample_from_packs(
                [pathlib.Path(p) for p in args.pack_dir],
                seed=args.seed, limit=args.limit,
                unseen_ids=args.unseen_id, unseen_hashes=args.unseen_hash,
            )
        elif args.root:
            result = sample_trajectories(
                pathlib.Path(args.root), seed=args.seed, limit=args.limit,
                unseen_ids=args.unseen_id, unseen_hashes=args.unseen_hash,
            )
        else:
            result = sample_trajectories(
                _repo_root(), seed=args.seed, limit=args.limit,
                unseen_ids=args.unseen_id, unseen_hashes=args.unseen_hash,
            )
        data = render_jsonl(result.records)
        if args.out:
            out_p = pathlib.Path(args.out).expanduser()
            out_file = out_p / DEFAULT_OUT_NAME if out_p.is_dir() else out_p
        else:
            out_file = pathlib.Path(__file__).resolve().parent / DEFAULT_OUT_NAME
        if args.check:
            if not out_file.is_file():
                raise ValueError("--check failed: output file does not exist")
            if out_file.read_bytes() != data:
                raise ValueError("--check failed: output does not match recomputed sample")
            print(
                f"EMBER_TRAJECTORY_SAMPLE_CHECK_OK {out_file.name} "
                f"emitted={result.stats['emitted']} rejected={result.stats['rejected']} "
                f"leaked_blocked={result.stats['leaked_blocked']} "
                f"oracle_rejected={result.stats['oracle_rejected']} deduped={result.stats['deduped']}"
            )
            return 0
        _write_atomic(out_file, data)
        print(
            f"EMBER_TRAJECTORY_SAMPLE_READY {out_file.name} "
            f"emitted={result.stats['emitted']} rejected={result.stats['rejected']} "
            f"leaked_blocked={result.stats['leaked_blocked']} "
            f"CANDIDATES={result.stats['candidates']} "
            f"oracle_rejected={result.stats['oracle_rejected']} deduped={result.stats['deduped']} "
            f"seed={result.stats['seed']}"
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

__all__ = [
    "TRAJECTORY_FIELDS",
    "TEACHER_SYSTEM_TEMPLATE",
    "JACCARD_REFUSAL_THRESHOLD",
    "DEFAULT_SEED",
    "RejectedCandidate",
    "SamplingResult",
    "canonical_json",
    "sha256_text",
    "source_hash",
    "compute_trajectory_hash",
    "norm_prompt",
    "trigrams",
    "jaccard",
    "discover_packs",
    "sample_trajectories",
    "sample_from_packs",
    "sample_candidate_records",
    "filter_and_sample_records",
    "deduplicate_by_trajectory_id",
    "render_jsonl",
    "build_sample",
    "sample_teacher_trajectories",
    "main",
]
