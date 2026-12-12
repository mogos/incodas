#!/usr/bin/env python3
"""Build rich oracle-verified Ember+InCoDa teacher trajectories for SiDoRA v2.

This is the v2 successor to ``sidora/build_teacher_corpus.py``.  Where v1
emitted one thin row per bench record (both splits), v2 emits one or
more rich chat trajectories per pack, trained only on evidence that
exists in the repository:

* Pack discovery is dynamic: top-level directories under ``--root``
  containing ``manifest.json`` (same skip logic as
  ``tools/incodafab.py``).  No pack count is hardcoded anywhere.
* ``kind="dev_task"`` trajectories: one per ``bench/dev.jsonl`` record
  whose dev receipt verdict is ``passed`` (the oracle-verified subset;
  ``failed``, ``infra_error``, and unverified records are excluded, so
  every emitted row is recognized as passing by the strict evaluator
  and grader).  The user message is the dev prompt verbatim.  The assistant
  message restates the record's mechanical oracle kind and its full
  ``oracle_spec`` (canonical JSON) plus the receipt verdict and detail
  when an ``EVAL-RECEIPT-dev.json`` exists, so the trace is grounded in
  the deterministic oracle instead of invented prose.
* ``kind="layer_rule"`` trajectories: one per pack layer file
  (``layers/*.md`` in sorted order, falling back to ``INCODA.md``).
  The user message asks for the layer invariants and the assistant
  message is the layer body verbatim.  These carry the InCoDa rules
  into the corpus in chat form.

Every trajectory is a superset of the v1/evaluator schema (``id``,
``pack``, ``split``, ``prompt``, ``oracle_outcome``, ``source_hash``,
``trajectory_hash``) and additionally carries ``trajectory_id``,
``pack_slug``, ``kind``, ``record_id``, ``messages`` (system, user,
assistant), ``oracle_kind``, ``oracle_verdict``, ``oracle_score``,
``oracle_detail``, and ``pack_context_hash`` (SHA-256 of the sorted
``[layer_name, sha256(body)]`` list for the pack, ``[]`` when a pack
has no layers).  ``trajectory_hash`` is the SHA-256 of the canonical
JSON (sorted keys, compact separators, UTF-8) of the whole row minus
the ``trajectory_hash`` key itself, matching
``sidora/eval_teacher_corpus.py`` and ``evals/teacher_oracle_grader.py``.

Leakage fence (per pack): unseen prompts from ``bench/unseen.jsonl``
are hashed (Unicode-normalized SHA-256), trigram-indexed, and indexed
by exact 13-word contiguous windows.  A candidate whose user prompt
matches an unseen hash, shares a 13-word window with any unseen
prompt, whose prompt trigram Jaccard similarity against any unseen
prompt is ``>= 0.70``, or whose assistant content contains a
normalized unseen prompt or a 13-word unseen window is excluded
from the output and counted as ``leaked_blocked`` (never emitted, not
even in hashed form beyond its own row hashes).  Unseen records are
never emitted as trajectories in any form.  Duplicate trajectory ids,
duplicate normalized prompts, or duplicate trajectory hashes within a
pack fail the build nonzero instead of being silently dropped.
Packs whose manifest explicitly sets a training eligibility field to
false are skipped; malformed or contradictory eligibility, duplicate
bench ids, and contradictory dev receipt verdicts fail the build.
Passing dev records without an oracle kind and oracle spec are never
emitted with synthesized evidence.

Determinism: packs, layer files, bench rows, and receipt results are
consumed in sorted order; output rows are sorted by
``trajectory_id`` and serialized with sorted keys and LF endings.
The ``--seed`` flag is validated and accepted for interface parity;
no step uses randomness, so the seed never changes ordering or
content.  All payload bytes are rendered in memory before any file
is touched and writes go through a sibling temp file plus atomic
replace, so a failed run leaves no partial output.  ``--check``
recomputes the expected bytes and compares them with the existing
output without modifying it.  A build fails if the root is missing,
no packs are discovered, no trajectories survive the fence, or any
discovered pack ends up with zero trajectories (coverage law).

Stdlib only.  No timestamps, no absolute paths in output rows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys
import unicodedata

if __package__:
    from .holdout_index import HoldoutIndex
else:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from holdout_index import HoldoutIndex


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


DEFAULT_ROOT = _repo_root()
DEFAULT_SEED = 0
DEFAULT_OUT_NAME = "teacher_corpus_v2.jsonl"
DEFAULT_OUT = DEFAULT_ROOT / "sidora" / DEFAULT_OUT_NAME

# Mirrors SKIP_DIRS and discover_packs in tools/incodafab.py / v1 builder.
SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
_SKIP_DIRS_CASEFOLD = frozenset(d.casefold() for d in SKIP_DIRS)

JACCARD_REFUSAL_THRESHOLD = 0.70
WINDOWS_SIZE = 13
_TRAINING_ELIGIBILITY_KEYS = ("sidora_eligible", "eligible_for_training", "training_eligible", "eligible")
TEACHER_SYSTEM_TEMPLATE = (
    "You are Ember+InCoDa, an oracle-verified teacher for the {slug} pack "
    "in the mogos/incodas repository. Follow the pack layers exactly, "
    "satisfy the mechanical oracle, and return only the requested artifact."
)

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


def canonical_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def source_hash(record: dict) -> str:
    """SHA-256 of the canonical JSON of an original bench record."""
    return sha256_text(canonical_json(record))


def compute_trajectory_hash(row: dict) -> str:
    """SHA-256 of the canonical JSON of ``row`` without ``trajectory_hash``."""
    payload = {key: value for key, value in row.items() if key != "trajectory_hash"}
    return sha256_text(canonical_json(payload))


def norm_prompt(prompt: str) -> str:
    normalized = unicodedata.normalize("NFKC", prompt).casefold()
    normalized = unicodedata.normalize("NFKC", normalized)
    return re.sub(r"\s+", " ", normalized.strip())


def word_windows(text: str, size: int = WINDOWS_SIZE) -> set[tuple[str, ...]]:
    words = norm_prompt(text).split()
    if len(words) < size:
        return set()
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def _word_set(text: str) -> set[str]:
    return set(norm_prompt(text).split())


def _manifest_training_eligible(manifest: dict, slug: str, root: pathlib.Path) -> bool:
    values: set[bool] = set()
    for key in _TRAINING_ELIGIBILITY_KEYS:
        if key in manifest:
            value = manifest[key]
            if not isinstance(value, bool):
                raise ValueError(
                    f"manifest at {_safe_display(pathlib.Path(slug) / 'manifest.json', root)} "
                    f"has non-boolean '{key}' eligibility"
                )
            values.add(value)
    if len(values) > 1:
        raise ValueError(f"manifest for pack {slug!r} has contradictory training eligibility")
    return values.pop() if values else True



def trigrams(text: str) -> set[str]:
    normalized = norm_prompt(text)
    if len(normalized) < 3:
        return {normalized} if normalized else set()
    return {normalized[i : i + 3] for i in range(len(normalized) - 2)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def _validate_seed(seed: object) -> int:
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer")
    return seed


def _safe_display(path: pathlib.Path, root: pathlib.Path | None = None) -> str:
    """Return a root-relative display path, else the bare basename."""
    p = pathlib.Path(path)
    bases: list[pathlib.Path] = []
    if root is not None:
        bases.append(pathlib.Path(root))
    bases.append(_repo_root())
    for base in bases:
        try:
            return p.resolve().relative_to(base.resolve()).as_posix()
        except (OSError, RuntimeError, ValueError):
            continue
    return p.name


def _scrub_paths(text: str, prefixes: tuple[str, ...]) -> str:
    cleaned = text
    for prefix in sorted(set(prefixes), key=lambda p: (-len(p), p)):
        if len(prefix) < 2 or prefix == "/":
            continue
        cleaned = cleaned.replace(prefix, ".")
    return cleaned


def discover_packs(root: pathlib.Path) -> list[pathlib.Path]:
    """Only eligible pack directories may produce training trajectories."""
    return [p for p in _pack_directories(root) if _read_manifest_info(p, root)[1]]


def _pack_directories(root: pathlib.Path) -> list[pathlib.Path]:
    """Discover pack dirs under root in deterministic sorted order.

    Mirrors tools/incodafab.py: only manifest-bearing top-level
    directories count; skip-list and dot-directory matching is
    case-insensitive for the listed names; symlinked children whose
    target resolves outside root (or to a different name) are excluded.
    """
    packs: list[pathlib.Path] = []
    try:
        root_p = pathlib.Path(root)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return packs
    try:
        children = sorted(root_p.iterdir(), key=lambda p: (p.name.casefold(), p.name))
    except (OSError, ValueError, AttributeError):
        return packs
    try:
        root_resolved = root_p.resolve()
    except (OSError, RuntimeError, ValueError):
        root_resolved = root_p
    for child in children:
        try:
            if (
                not child.is_dir()
                or child.name.casefold() in _SKIP_DIRS_CASEFOLD
                or child.name.startswith(".")
            ):
                continue
            if child.is_symlink():
                try:
                    resolved = child.resolve()
                except (OSError, RuntimeError, ValueError):
                    continue
                if resolved.parent != root_resolved or resolved.name != child.name:
                    continue
            if (child / "manifest.json").is_file():
                packs.append(child)
        except OSError:
            continue
    return packs


def _read_manifest_slug(pack_dir: pathlib.Path, root: pathlib.Path) -> str:
    _slug, _eligible = _read_manifest_info(pack_dir, root)
    return _slug


def _read_manifest_info(pack_dir: pathlib.Path, root: pathlib.Path) -> tuple[str, bool]:
    slug = pack_dir.name
    man_path = pack_dir / "manifest.json"
    try:
        text = man_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"manifest at {_safe_display(man_path, root)} is not valid UTF-8: {exc.reason}"
        ) from exc
    except OSError as exc:
        raise ValueError(
            f"cannot read manifest at {_safe_display(man_path, root)} "
            f"({exc.strerror or 'I/O error'})"
        ) from exc
    try:
        manifest = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed JSON at {_safe_display(man_path, root)}: {exc.msg}") from exc
    if not isinstance(manifest, dict):
        raise ValueError(f"expected a JSON object at {_safe_display(man_path, root)}")
    if "slug" in manifest:
        man_slug = manifest.get("slug")
        if not isinstance(man_slug, str) or not man_slug:
            raise ValueError(
                f"manifest at {_safe_display(man_path, root)} must define a non-empty string 'slug'"
            )
        if man_slug != slug:
            raise ValueError(
                f"manifest slug {man_slug!r} does not match pack directory {slug!r} "
                f"at {_safe_display(man_path, root)}"
            )
    if "pack" in manifest:
        man_pack = manifest.get("pack")
        if not isinstance(man_pack, str) or not man_pack:
            raise ValueError(
                f"manifest at {_safe_display(man_path, root)} must define a non-empty string 'pack' when present"
            )
        if man_pack != slug:
            raise ValueError(
                f"manifest pack {man_pack!r} does not match pack directory {slug!r} "
                f"at {_safe_display(man_path, root)}"
            )
    return slug, _manifest_training_eligible(manifest, slug, root)


def load_bench_records(path: pathlib.Path, root: pathlib.Path) -> list[dict]:
    """Load and structurally validate one bench JSONL file.

    A missing file yields no records.  Every non-blank line must be a
    JSON object with a non-empty string id and prompt; ``oracle_kind``
    and ``oracle_spec`` are validated only when present.
    """
    p = pathlib.Path(path)
    if not p.exists():
        return []
    if not p.is_file():
        raise ValueError(f"expected a file at {_safe_display(p, root)}")
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"input at {_safe_display(p, root)} is not valid UTF-8: {exc.reason}") from exc
    except OSError as exc:
        raise ValueError(
            f"cannot read input at {_safe_display(p, root)} ({exc.strerror or 'I/O error'})"
        ) from exc
    records: list[dict] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        loc = f"{_safe_display(p, root)}:{lineno}"
        try:
            row = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"malformed JSONL at {loc}: {exc.msg}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"expected a JSON object at {loc}")
        rid = row.get("id")
        if not isinstance(rid, str) or not rid.strip():
            raise ValueError(f"expected a non-empty string id at {loc}")
        prompt = row.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"expected a non-empty string prompt at {loc}")
        if "oracle_kind" in row:
            kind = row.get("oracle_kind")
            if not isinstance(kind, str) or not kind.strip():
                raise ValueError(f"expected a non-empty string oracle_kind at {loc}")
        if "oracle_spec" in row and not isinstance(row.get("oracle_spec"), dict):
            raise ValueError(f"expected an object oracle_spec at {loc}")
        records.append(row)
    seen_ids: dict[str, int] = {}
    for idx, rec in enumerate(records, 1):
        rid = rec.get("id")
        if rid in seen_ids:
            raise ValueError(
                f"duplicate trajectory_id {p.parent.parent.name}__{p.stem}__{rid} from duplicate bench id {rid!r} at {_safe_display(p, root)}:{idx} (first at line {seen_ids[rid]})"
            )
        seen_ids[rid] = idx
    return records


def _load_dev_receipt_outcomes(
    pack_dir: pathlib.Path, root: pathlib.Path
) -> dict[str, tuple[str, object, str]]:
    """Map dev bench id to (verdict, score, detail) from the dev receipt.

    Missing receipt yields an empty mapping.  A present but malformed
    receipt fails the build.  When several results share an id, the
    first in (id, trial, canonical) order wins.
    """
    receipt_path = pack_dir / "EVAL-RECEIPT-dev.json"
    if not receipt_path.exists():
        return {}
    if not receipt_path.is_file():
        raise ValueError(f"expected a file at {_safe_display(receipt_path, root)}")
    try:
        text = receipt_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"input at {_safe_display(receipt_path, root)} is not valid UTF-8: {exc.reason}"
        ) from exc
    except OSError as exc:
        raise ValueError(
            f"cannot read input at {_safe_display(receipt_path, root)} "
            f"({exc.strerror or 'I/O error'})"
        ) from exc
    try:
        receipt = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed JSON at {_safe_display(receipt_path, root)}: {exc.msg}") from exc
    if not isinstance(receipt, dict):
        raise ValueError(f"expected a JSON object at {_safe_display(receipt_path, root)}")
    adapted = receipt.get("adapted", {})
    if adapted is None:
        adapted = {}
    if not isinstance(adapted, dict):
        raise ValueError(f"expected object field 'adapted' at {_safe_display(receipt_path, root)}")
    results = adapted.get("results", [])
    if results is None:
        results = []
    if not isinstance(results, list):
        raise ValueError(
            f"expected list field 'adapted.results' at {_safe_display(receipt_path, root)}"
        )
    for result in results:
        if not isinstance(result, dict):
            raise ValueError(
                f"expected object entries in 'adapted.results' at {_safe_display(receipt_path, root)}"
            )

    def result_sort_key(result: dict) -> tuple[str, int, str]:
        trial = result.get("trial", 0)
        if type(trial) is not int or trial < 0:
            raise ValueError(f"invalid trial at {_safe_display(receipt_path, root)}")
        return (str(result.get("id")), trial, canonical_json(result))

    outcomes: dict[str, tuple[str, object, str]] = {}
    seen_outcomes: dict[tuple[str, int], str] = {}
    for result in sorted(results, key=result_sort_key):
        rid = result.get("id")
        if not isinstance(rid, str) or not rid:
            raise ValueError(
                f"expected entries with a non-empty string id in 'adapted.results' "
                f"at {_safe_display(receipt_path, root)}"
            )
        detail = result.get("detail", "")
        if not isinstance(detail, str):
            detail = canonical_json(detail)
        infra = result.get("infra_error", False)
        if not isinstance(infra, bool):
            raise ValueError(
                f"expected boolean 'infra_error' at {_safe_display(receipt_path, root)}"
            )
        if infra:
            candidate = ("infra_error", None, detail or "infra_error")
        else:
            has_passed = "passed" in result
            has_pass = "pass" in result
            if has_passed and has_pass and bool(result["passed"]) != bool(result["pass"]):
                raise ValueError(
                    f"contradictory passed/pass verdicts for id {rid!r} "
                    f"at {_safe_display(receipt_path, root)}"
                )
            if has_passed:
                verdict_raw = result.get("passed")
            elif has_pass:
                verdict_raw = result.get("pass")
            else:
                raise ValueError(
                    f"expected boolean 'passed' or 'pass' verdict at {_safe_display(receipt_path, root)}"
                )
            if not isinstance(verdict_raw, bool):
                raise ValueError(
                    f"expected boolean 'passed' or 'pass' verdict at {_safe_display(receipt_path, root)}"
                )
            if verdict_raw:
                candidate = ("passed", 1.0, detail or "passed")
            else:
                candidate = ("failed", 0.0, detail or "failed")
        trial_key = (rid, result.get("trial", 0))
        if seen_outcomes.setdefault(trial_key, candidate[0]) != candidate[0]:
            raise ValueError(
                f"contradictory dev receipt verdicts for id {rid!r} "
                f"at {_safe_display(receipt_path, root)}"
            )
        # Sorted order admits only the first trial, even when it failed.
        outcomes.setdefault(rid, candidate)
    return outcomes


def _load_pack_layers(
    pack_dir: pathlib.Path, root: pathlib.Path
) -> list[tuple[str, str]]:
    """Return sorted (stem, stripped_body) pairs for layers or INCODA.md."""
    layers_dir = pack_dir / "layers"
    files: list[pathlib.Path] = []
    if layers_dir.exists():
        if not layers_dir.is_dir():
            raise ValueError(f"expected a directory at {_safe_display(layers_dir, root)}")
        files = sorted(
            (entry for entry in layers_dir.iterdir() if entry.is_file() and entry.suffix == ".md"),
            key=lambda item: item.name,
        )
    if not files:
        incoda = pack_dir / "INCODA.md"
        if incoda.is_file():
            files = [incoda]
    layers: list[tuple[str, str]] = []
    for layer_path in files:
        try:
            body = layer_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"input at {_safe_display(layer_path, root)} is not valid UTF-8: {exc.reason}"
            ) from exc
        except OSError as exc:
            raise ValueError(
                f"cannot read input at {_safe_display(layer_path, root)} "
                f"({exc.strerror or 'I/O error'})"
            ) from exc
        stripped = body.strip()
        if not stripped:
            raise ValueError(f"layer file at {_safe_display(layer_path, root)} is empty")
        layers.append((layer_path.stem, stripped))
    return layers


def _layer_headings(body: str) -> list[str]:
    return [line.strip() for line in body.splitlines() if line.lstrip().startswith("#")]


class _LeakageFence:
    """Per-pack unseen fence: hash, trigram Jaccard, containment, 13-word windows."""

    def __init__(self, unseen_records: list[dict], extra_unseen_prompts: list[str] | None = None) -> None:
        self._hashes: set[str] = set()
        self._trigrams: list[set[str]] = []
        self._normalized: list[str] = []
        self._windows: set[tuple[str, ...]] = set()
        source_records = sorted(unseen_records, key=lambda r: (r["id"], canonical_json(r)))
        self._source_hashes: set[str] = {source_hash(r) for r in source_records}
        for record in source_records:
            normalized = norm_prompt(record["prompt"])
            self._hashes.add(sha256_text(normalized))
            self._trigrams.append(trigrams(record["prompt"]))
            self._normalized.append(normalized)
            self._windows.update(word_windows(record["prompt"]))
        for prompt in extra_unseen_prompts or []:
            normalized = norm_prompt(prompt)
            if not normalized:
                continue
            self._hashes.add(sha256_text(normalized))
            self._trigrams.append(trigrams(prompt))
            self._normalized.append(normalized)
            self._windows.update(word_windows(prompt))

    def blocks(self, user_prompt: str, assistant_content: str = "") -> bool:
        normalized = norm_prompt(user_prompt)
        if sha256_text(normalized) in self._hashes:
            return True
        if word_windows(user_prompt) & self._windows:
            return True
        candidate_tris = trigrams(user_prompt)
        if any(
            jaccard(candidate_tris, unseen_tris) >= JACCARD_REFUSAL_THRESHOLD
            for unseen_tris in self._trigrams
        ):
            return True
        if assistant_content:
            haystack = norm_prompt(assistant_content)
            if word_windows(assistant_content) & self._windows:
                return True
            for needle in self._normalized:
                if needle and needle in haystack:
                    return True
        return False

    def blocks_source(self, record: dict) -> bool:
        return source_hash(record) in self._source_hashes


def _check_duplicates(trajectories: list[dict], global_scope: bool = False) -> None:
    """Fail on duplicate trajectory id, prompt, or hash.

    Prompt duplicates are scoped per pack by default. Global scope
    additionally fails only when rows in different packs share both
    the normalized prompt and the normalized assistant content;
    per-pack prompt duplicates fail in either scope.
    """
    by_id: dict[tuple[str, str], list[dict]] = {}
    by_prompt: dict[tuple[str, str], list[dict]] = {}
    by_hash: dict[str, list[dict]] = {}
    by_global_pair: dict[tuple[str, str], list[dict]] = {}
    for traj in trajectories:
        by_id.setdefault((traj["pack_slug"], traj["trajectory_id"]), []).append(traj)
        by_prompt.setdefault(
            (traj["pack_slug"], norm_prompt(traj["prompt"])), []
        ).append(traj)
        by_hash.setdefault(traj["trajectory_hash"], []).append(traj)
        assistant_text = ""
        for message in traj.get("messages", []):
            if isinstance(message, dict) and message.get("role") == "assistant":
                assistant_text = str(message.get("content", ""))
                break
        by_global_pair.setdefault(
            (norm_prompt(traj["prompt"]), norm_prompt(assistant_text)), []
        ).append(traj)

    def describe(group: list[dict]) -> str:
        return ", ".join(sorted(t["trajectory_id"] for t in group))

    for key in sorted(by_id):
        if len(by_id[key]) > 1:
            raise ValueError(
                f"leakage: duplicate trajectory_id {key[1]!r} in pack {key[0]!r} "
                f"({describe(by_id[key])})"
            )
    for key in sorted(by_prompt):
        if len(by_prompt[key]) > 1:
            raise ValueError(
                f"leakage: duplicate prompt in pack {key[0]!r} ({describe(by_prompt[key])})"
            )
    if global_scope:
        for key in sorted(by_global_pair):
            group = by_global_pair[key]
            if len(group) > 1 and len({t["pack_slug"] for t in group}) > 1:
                raise ValueError(
                    f"leakage: duplicate prompt across packs ({describe(group)})"
                )
    for key in sorted(by_hash):
        if len(by_hash[key]) > 1:
            raise ValueError(
                f"leakage: duplicate trajectory_hash {key} ({describe(by_hash[key])})"
            )


def _dev_assistant_content(
    slug: str,
    record: dict,
    verdict: str,
    score: object,
    detail: str,
    layer_stems: tuple[str, ...],
) -> str:
    oracle_kind = record.get("oracle_kind") or "unspecified"
    oracle_spec = record.get("oracle_spec", {})
    layers_hint = ", ".join(layer_stems) if layer_stems else "none"
    score_text = "null" if score is None else repr(float(score))  # type: ignore[arg-type]
    return (
        f"Oracle kind: {oracle_kind}. Oracle verdict: {verdict} "
        f"(score {score_text}, detail: {detail}).\n"
        f"Satisfy this mechanical oracle spec exactly:\n"
        f"{canonical_json(oracle_spec)}\n"
        f"Apply the {slug} pack invariants (layers: {layers_hint}) "
        f"and return only the requested artifact."
    )


def build_corpus(
    root: pathlib.Path, seed: int = DEFAULT_SEED
) -> tuple[list[dict], dict]:
    """Build every v2 trajectory under root in stable sorted order.

    Returns ``(trajectories, stats)`` where stats carries
    ``leaked_blocked`` and the sorted discovered ``packs`` list.
    Raises ValueError on a missing root, no packs, no trajectories,
    malformed inputs, duplicates, or a pack left with no coverage.
    Note: pack coverage can rely on layer trajectories when a pack has
    no passing dev records, but a pack with neither layers nor passing
    dev records fails the coverage law instead of silently vanishing.
    """
    _validate_seed(seed)
    try:
        root_p = pathlib.Path(root)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid --root path") from exc
    try:
        root_resolved = root_p.expanduser().resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError("invalid --root path") from exc
    if not root_resolved.is_dir():
        raise ValueError("--root must be an existing directory containing pack manifests (*/manifest.json)")
    packs = _pack_directories(root_resolved)
    if not packs:
        raise ValueError(
            "--root contains no pack manifests (*/manifest.json); refusing to emit an empty corpus"
        )

    trajectories: list[dict] = []
    slugs: list[str] = []
    leaked_blocked = 0
    # First pass: read manifests and collect global unseen fence inputs so a
    # candidate in one pack is also checked against every pack unseen row.
    pack_infos: list[tuple[pathlib.Path, str, bool]] = []
    all_unseen_records: list[dict] = []
    for pack_dir in packs:
        slug, eligible = _read_manifest_info(pack_dir, root_resolved)
        pack_infos.append((pack_dir, slug, eligible))
        all_unseen_records.extend(
            load_bench_records(pack_dir / "bench" / "unseen.jsonl", root_resolved)
        )
    all_unseen_prompts = [record["prompt"] for record in all_unseen_records]
    # The legacy format also supports layer-only fixtures with no benchmarks.
    holdouts = HoldoutIndex.from_root(root_resolved, require_texts=False)
    for pack_dir, slug, eligible in pack_infos:
        if not eligible:
            continue
        slugs.append(slug)
        try:
            pack_resolved = pack_dir.resolve()
        except (OSError, RuntimeError, ValueError):
            pack_resolved = pack_dir
        prefixes = tuple({root_resolved.as_posix(), pack_resolved.as_posix()})
        fence = _LeakageFence(
            load_bench_records(pack_dir / "bench" / "unseen.jsonl", root_resolved),
            extra_unseen_prompts=all_unseen_prompts,
        )
        layers = _load_pack_layers(pack_dir, root_resolved)
        context_pairs = [[stem, sha256_text(body)] for stem, body in layers]
        pack_context_hash = sha256_text(canonical_json(context_pairs))
        layer_stems = tuple(stem for stem, _body in layers)
        system_content = TEACHER_SYSTEM_TEMPLATE.format(slug=slug)
        headings_by_stem = {stem: _layer_headings(body) for stem, body in layers}

        outcomes = _load_dev_receipt_outcomes(pack_dir, root_resolved)
        dev_records = sorted(
            load_bench_records(pack_dir / "bench" / "dev.jsonl", root_resolved),
            key=lambda r: (r["id"], canonical_json(r)),
        )
        for record in dev_records:
            verdict, score, detail = outcomes.get(
                record["id"], ("unverified", None, "no_receipt")
            )
            if verdict != "passed":
                # Oracle-verified subset only: failed, infra_error, and
                # unverified dev records never become teacher rows.
                continue
            if fence.blocks_source(record):
                leaked_blocked += 1
                continue
            oracle_kind = record.get("oracle_kind")
            oracle_spec = record.get("oracle_spec")
            if not isinstance(oracle_kind, str) or not oracle_kind.strip() or not isinstance(oracle_spec, dict):
                leaked_blocked += 1
                continue
            prompt = _scrub_paths(record["prompt"], prefixes)
            assistant = _scrub_paths(
                _dev_assistant_content(slug, record, verdict, score, detail, layer_stems),
                prefixes,
            )
            if (fence.blocks(prompt, assistant) or
                    holdouts and any(holdouts.overlaps(text) for text in (system_content, prompt, assistant))):
                leaked_blocked += 1
                continue
            trajectory_id = f"{slug}__dev__{record['id']}"
            core = {
                "id": trajectory_id,
                "trajectory_id": trajectory_id,
                "pack": slug,
                "pack_slug": slug,
                "split": "dev",
                "kind": "dev_task",
                "record_id": record["id"],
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
            trajectory = dict(core)
            trajectory["trajectory_hash"] = compute_trajectory_hash(core)
            trajectories.append(trajectory)

        for stem, body in layers:
            headings_text = "; ".join(headings_by_stem[stem]) or stem
            prompt = (
                f"Apply the MOGOS {slug} specification ({stem}) cleanly and "
                f"state its non-negotiable engineering invariants: {headings_text}"
            )
            prompt = _scrub_paths(prompt, prefixes)
            assistant = _scrub_paths(body, prefixes)
            if (fence.blocks(prompt, assistant) or
                    holdouts and any(holdouts.overlaps(text) for text in (system_content, prompt, assistant))):
                leaked_blocked += 1
                continue
            trajectory_id = f"{slug}__layer__{stem}"
            core = {
                "id": trajectory_id,
                "trajectory_id": trajectory_id,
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
            trajectory = dict(core)
            trajectory["trajectory_hash"] = compute_trajectory_hash(core)
            trajectories.append(trajectory)

    trajectories.sort(key=lambda t: t["trajectory_id"])
    if not slugs:
        raise ValueError("coverage: no eligible pack(s) with training eligibility; refusing empty corpus")
    covered = {t["pack_slug"] for t in trajectories}
    uncovered = sorted(set(slugs) - covered)
    if uncovered:
        raise ValueError(
            "coverage: pack(s) with no emitted trajectories after the leakage fence: "
            + ", ".join(uncovered)
        )
    if not trajectories:
        raise ValueError("no bench records found under --root; refusing to emit an empty corpus")
    _check_duplicates(trajectories, global_scope=True)
    stats = {"leaked_blocked": leaked_blocked, "packs": sorted(slugs)}
    return trajectories, stats


def build_trajectories(root: pathlib.Path, seed: int = DEFAULT_SEED) -> list[dict]:
    """Build every v2 trajectory under root (rows only, sorted by id)."""
    trajectories, _stats = build_corpus(root, seed=seed)
    return trajectories


def render_jsonl(trajectories: list[dict]) -> bytes:
    """Render trajectories as canonical JSONL bytes, LF-terminated."""
    lines = [canonical_json(t) for t in trajectories]
    return "".join(line + "\n" for line in lines).encode("utf-8")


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
            "Build a deterministic rich teacher corpus (Ember+InCoDa "
            "trajectories for SiDoRA v2) as sorted JSONL."
        )
    )
    ap.add_argument(
        "--root",
        default=str(DEFAULT_ROOT),
        help="Repository root containing pack manifest.json files (default: repo root derived from this script).",
    )
    ap.add_argument(
        "--out",
        "--out-dir",
        dest="out",
        default=str(DEFAULT_OUT),
        help="Output JSONL file path, or a directory (default: sidora/teacher_corpus_v2.jsonl under the repo root derived from this script).",
    )
    ap.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="Deterministic seed, validated only; ordering is sorted and never uses randomness (default: 0).",
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="Recompute the expected output and compare it with --out without modifying it; exit nonzero on mismatch.",
    )
    args = ap.parse_args(argv)

    try:
        trajectories, stats = build_corpus(pathlib.Path(args.root), seed=args.seed)
        data = render_jsonl(trajectories)
        out_file = _resolve_out_file(pathlib.Path(args.out))
        if args.check:
            if not out_file.is_file():
                raise ValueError("--check failed: output file does not exist")
            existing = out_file.read_bytes()
            if existing != data:
                raise ValueError("--check failed: output does not match recomputed corpus")
            print(
                f"TEACHER_CORPUS_V2_CHECK_OK {out_file.name} "
                f"trajectories={len(trajectories)} packs={len(stats['packs'])} "
                f"leaked_blocked={stats['leaked_blocked']}"
            )
            return 0
        _write_atomic(out_file, data)
        print(
            f"TEACHER_CORPUS_V2_READY {out_file.name} "
            f"trajectories={len(trajectories)} packs={len(stats['packs'])} "
            f"leaked_blocked={stats['leaked_blocked']}"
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
