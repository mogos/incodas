#!/usr/bin/env python3
"""Export a teacher-distillation corpus to deterministic SFT chat JSONL.

Input is the v1 teacher trajectory JSONL produced by
sidora/build_teacher_corpus.py (fields: id, pack, split, prompt,
oracle_outcome, source_hash, trajectory_hash), optionally enriched
with a verified response. Richer rows that already carry chat
``messages`` are also accepted.

Conversion pipeline, in this exact order, so the stats manifest
arithmetic always holds (in == dropped + leaked + deduped + out):

1. Oracle gate: drop records without an oracle pass (``dropped``).
   Passing outcomes mirror sidora/eval_teacher_corpus.py: boolean
   True, pass words such as "passed"/"pass"/"ok", or dict verdicts.
   Records with no usable instruction or response are also dropped.
   Contradictory provenance (for example a passing verdict beside a
   failing verdict, or a held-out split) fails closed as
   ``dropped``; malformed provenance hashes fail the export.
2. Leakage fence: drop records whose prompt text overlaps any unseen
   bench prompt (``leaked``). Overlap means Unicode-normalized exact
   match, shared exact 13-word contiguous window, or character
   trigram Jaccard similarity >= 0.70, mirroring
   sidora/build_sft_corpus.py. Assistant content containing a full
   unseen prompt or an unseen 13-word window is also leaked.
3. Dedup: drop later records sharing the SHA-256 of the normalized
   instruction plus response (``deduped``). Dedup is global across
   packs. The winner is chosen by sorting on (dedup hash, canonical
   JSON of the source record), so the survivor never depends on
   input order.

Survivors are shuffled with ``random.Random(seed)`` (default seed 42)
applied to the hash-sorted list, which makes the final order
seed-deterministic and independent of input row order, JSON key order,
and PYTHONHASHSEED. Each output row is a chat object with a
``messages`` list (system, user, assistant) plus provenance fields
when present (id, pack, split). Rows are serialized as canonical JSON
(sorted keys, compact separators), LF-terminated.

A sidecar stats manifest is written next to the output by default
(``<out>.stats.json``), or to ``--manifest-out`` when given. It records
the counts (in, dropped, leaked, deduped, out, both at top level and
under ``counts``), the seed, input/unseen basenames, and the SHA-256
of the output bytes. No timestamps and no absolute paths are written,
so repeat runs on identical inputs are byte-identical.

Stdlib only. All payload bytes are rendered in memory before any file
is touched, and writes go through a sibling temp file plus atomic
replace, so a failed run leaves no partial output.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import random
import re
import sys
import unicodedata
from collections import Counter

if __package__:
    from .holdout_index import HoldoutIndex
else:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from holdout_index import HoldoutIndex


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


DEFAULT_SEED = 42
DEFAULT_SYSTEM_PROMPT = "You are an expert assistant. Follow the instruction precisely and answer correctly."
LEAKAGE_JACCARD_THRESHOLD = 0.70
WINDOWS_SIZE = 13

_PASS_WORDS = {"pass", "passed", "ok", "success", "succeeded", "true", "1", "yes"}
_INSTRUCTION_KEYS = ("prompt", "instruction", "user", "input", "question", "text")
_RESPONSE_KEYS = ("response", "answer", "completion", "assistant", "output", "target")
_UNSEEN_KEYS = ("prompt", "instruction", "user", "input", "question", "text")


def canonical_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalize_text(text: str) -> str:
    """Normalize text for hashing/leakage: Unicode NFKC, casefold, collapsed whitespace."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = unicodedata.normalize("NFKC", normalized)
    return re.sub(r"\s+", " ", normalized.strip())


def word_windows(text: str, size: int = WINDOWS_SIZE) -> set[tuple[str, ...]]:
    """Exact contiguous word windows of ``size`` from normalized text."""
    words = normalize_text(text).split()
    if len(words) < size:
        return set()
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def dedup_hash(instruction: str, response: str) -> str:
    """SHA-256 of the normalized instruction plus normalized response."""
    payload = normalize_text(instruction) + "\x00" + normalize_text(response)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def trigrams(text: str) -> set[str]:
    t = normalize_text(text)
    if len(t) < 3:
        return {t} if t else set()
    return {t[i:i + 3] for i in range(len(t) - 2)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def _oracle_passed(value: object) -> bool:
    if value is True:
        return True
    if isinstance(value, str):
        return value.strip().casefold() in _PASS_WORDS
    if isinstance(value, dict):
        for key in ("passed", "pass", "ok", "success"):
            if key in value:
                return _oracle_passed(value[key])
        for key in ("outcome", "result", "status", "verdict"):
            if key in value:
                return _oracle_passed(value[key])
    return False


def _provenance_contradictory(row: dict) -> bool:
    """True when row provenance fields contradict a trustworthy pass."""
    if "trajectory_hash" in row:
        core = {k: v for k, v in row.items() if k != "trajectory_hash"}
        if row["trajectory_hash"] != hashlib.sha256(canonical_json(core).encode("utf-8")).hexdigest():
            return True
    verdicts: list[bool] = []
    for key in ("oracle_outcome", "oracle_verdict", "oracle_result", "oracle_passed", "passed", "pass"):
        if key in row and row[key] is not None:
            verdicts.append(_oracle_passed(row[key]))
    if any(verdicts) and not all(verdicts):
        return True
    outcome = row.get("oracle_outcome")
    if outcome is not None and isinstance(outcome, str) and outcome.strip().casefold() in {
        "failed", "failure", "fail", "error", "infra_error", "unverified", "pending"
    }:
        return True
    verdict = row.get("oracle_verdict")
    if verdict is not None and isinstance(verdict, str) and verdict.strip().casefold() in {
        "failed", "failure", "fail", "error", "infra_error", "unverified", "pending"
    }:
        return True
    split = row.get("split")
    if split is not None:
        if not isinstance(split, str):
            return True
        if split.strip().casefold() not in ("dev", "train"):
            return True
    if "sidora_eligible" in row and row["sidora_eligible"] is not True:
        return True
    if "eligible" in row and row["eligible"] is not True:
        return True
    if "eligible_for_training" in row and row["eligible_for_training"] is not True:
        return True
    if "training_eligible" in row and row["training_eligible"] is not True:
        return True
    if row.get("infra_error") is True:
        return True
    return False


def _validate_provenance_hashes(row: dict) -> None:
    """Fail closed on malformed provenance hashes."""
    for key in ("source_hash", "trajectory_hash", "pack_context_hash"):
        if key in row and row[key] is not None:
            value = row[key]
            if not isinstance(value, str) or len(value.strip()) != 64:
                raise ValueError(f"malformed provenance hash '{key}'")
            lowered = value.strip().casefold()
            if any(ch not in "0123456789abcdef" for ch in lowered):
                raise ValueError(f"malformed provenance hash '{key}'")


def is_oracle_pass(row: dict) -> bool:
    """True only when the row carries a recognizable oracle pass.

    Contradictory provenance (mixed pass/fail verdicts, a failing
    outcome beside a pass, a held-out split, or explicit training
    ineligibility) is never a pass.
    """
    if not isinstance(row, dict):
        return False
    if _provenance_contradictory(row):
        return False
    for key in ("oracle_outcome", "oracle_passed", "oracle_result", "passed", "pass"):
        if key in row and row[key] is not None:
            return _oracle_passed(row[key])
    for key in ("oracle_verdict",):
        if key in row and row[key] is not None:
            return _oracle_passed(row[key])
    return False


def _messages_from(row: dict) -> list:
    messages = row.get("messages")
    if isinstance(messages, list):
        return [m for m in messages if isinstance(m, dict)]
    return []


def extract_instruction(row: dict) -> str:
    for key in _INSTRUCTION_KEYS:
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value
    for message in _messages_from(row):
        if message.get("role") == "user":
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                return content
    return ""


def extract_response(row: dict) -> str:
    for key in _RESPONSE_KEYS:
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value
    for message in _messages_from(row):
        if message.get("role") == "assistant":
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                return content
    return ""


def extract_system_prompt(row: dict, fallback: str) -> str:
    for message in _messages_from(row):
        if message.get("role") == "system":
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                return content
    return fallback


def load_jsonl(path: pathlib.Path) -> list[dict]:
    """Load a JSONL file of objects, failing clearly on malformed rows."""
    p = pathlib.Path(path)
    if not p.is_file():
        raise ValueError(f"expected a file at {p.name}")
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"input at {p.name} is not valid UTF-8: {exc.reason}") from exc
    except OSError as exc:
        raise ValueError(f"cannot read input at {p.name} ({exc.strerror or 'I/O error'})") from exc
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
    return rows


def load_unseen_prompts(paths) -> list[str]:
    """Load unseen bench prompts from JSONL files (or plain text lines).

    Malformed JSON lines and objects without a usable prompt fail
    closed instead of being silently treated as plain text.
    """
    prompts: list[str] = []
    for raw_path in paths or []:
        p = pathlib.Path(raw_path)
        if not p.is_file():
            raise ValueError(f"expected a file at {p.name}")
        try:
            text = p.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"input at {p.name} is not valid UTF-8: {exc.reason}") from exc
        except OSError as exc:
            raise ValueError(f"cannot read input at {p.name} ({exc.strerror or 'I/O error'})") from exc
        for lineno, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if not stripped:
                continue
            loc = f"{p.name}:{lineno}"
            if stripped.startswith("{") or stripped.startswith("["):
                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"malformed JSONL at {loc}: {exc.msg}") from exc
                prompt = ""
                if isinstance(parsed, dict):
                    for key in _UNSEEN_KEYS:
                        value = parsed.get(key)
                        if isinstance(value, str) and value.strip():
                            prompt = value
                            break
                elif isinstance(parsed, str) and parsed.strip():
                    prompt = parsed
                if not prompt.strip():
                    raise ValueError(f"expected a non-empty unseen prompt at {loc}")
                prompts.append(prompt)
            else:
                prompts.append(stripped)
    return prompts


def overlaps_unseen(prompt: str, unseen_prompts) -> bool:
    """True on normalized exact match, 13-word window, or trigram Jaccard >= 0.70."""
    normalized = normalize_text(prompt)
    if not normalized:
        return False
    prompt_trigrams = trigrams(normalized)
    prompt_windows = word_windows(normalized)
    for unseen in unseen_prompts:
        unseen_norm = normalize_text(unseen)
        if not unseen_norm:
            continue
        if normalized == unseen_norm:
            return True
        if prompt_windows & word_windows(unseen_norm):
            return True
        if jaccard(prompt_trigrams, trigrams(unseen_norm)) >= LEAKAGE_JACCARD_THRESHOLD:
            return True
    return False


def build_sft_row(row: dict, instruction: str, response: str, hash_value: str, system_prompt: str) -> dict:
    out: dict = {
        "messages": [
            {"role": "system", "content": extract_system_prompt(row, system_prompt)},
            {"role": "user", "content": instruction},
            {"role": "assistant", "content": response},
        ],
        "dedup_hash": hash_value,
    }
    for key in ("id", "pack", "split"):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            out[key] = value
    return out


def convert_records(records, unseen_prompts=(), *, seed: int = DEFAULT_SEED,
                    system_prompt: str = DEFAULT_SYSTEM_PROMPT, root_index=None):
    """Convert teacher records to SFT rows plus a stats dict.

    Returns ``(rows, stats)`` where stats has in/dropped/leaked/
    deduped/out counts satisfying in == dropped + leaked + deduped + out.
    """
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer")
    records = list(records)
    unseen_prompts = list(unseen_prompts)
    indices = [root_index] if root_index is not None else []
    if any(unseen_prompts):
        indices.append(HoldoutIndex(unseen_prompts))
    # Precompute unseen normalized, trigram, and 13-word window forms once.
    unseen_forms = [
        (normalize_text(u), trigrams(u), word_windows(u))
        for u in unseen_prompts
        if isinstance(u, str) and normalize_text(u)
    ]
    unseen_normalized = [form[0] for form in unseen_forms]
    unseen_window_set: set[tuple[str, ...]] = set()
    for _norm, _tris, wins in unseen_forms:
        unseen_window_set.update(wins)

    def leaked(prompt: str) -> bool:
        normalized = normalize_text(prompt)
        prompt_trigrams = trigrams(normalized)
        prompt_windows = word_windows(normalized)
        for unseen_norm, unseen_trigrams, unseen_windows in unseen_forms:
            if normalized == unseen_norm:
                return True
            if prompt_windows & unseen_windows:
                return True
            # The smaller set bounds intersection and the larger bounds union.
            smaller, larger = sorted((len(prompt_trigrams), len(unseen_trigrams)))
            if smaller < LEAKAGE_JACCARD_THRESHOLD * larger:
                continue
            if jaccard(prompt_trigrams, unseen_trigrams) >= LEAKAGE_JACCARD_THRESHOLD:
                return True
        return False

    def response_leaked(response: str) -> bool:
        if not unseen_forms:
            return False
        normalized = normalize_text(response)
        if not normalized:
            return False
        if word_windows(response) & unseen_window_set:
            return True
        return any(needle and needle in normalized for needle in unseen_normalized)

    dropped = 0
    leaked_count = 0
    deduped = 0
    candidates = []
    for row in records:
        if not isinstance(row, dict):
            dropped += 1
            continue
        _validate_provenance_hashes(row)
        if not is_oracle_pass(row):
            dropped += 1
            continue
        instruction = extract_instruction(row)
        response = extract_response(row)
        if not instruction.strip() or not response.strip():
            dropped += 1
            continue
        if (leaked(instruction) or response_leaked(response) or any(
                index.overlaps(text) for index in indices for text in
                (instruction, response, extract_system_prompt(row, system_prompt)))):
            leaked_count += 1
            continue
        h = dedup_hash(instruction, response)
        candidates.append((h, canonical_json(row), row, instruction, response))
    # Deterministic winner selection, independent of input order.
    candidates.sort(key=lambda item: (item[0], item[1]))
    seen: set[str] = set()
    kept: list[dict] = []
    for h, _canonical, row, instruction, response in candidates:
        if h in seen:
            deduped += 1
            continue
        seen.add(h)
        kept.append(build_sft_row(row, instruction, response, h, system_prompt))
    # Seed-deterministic shuffle of the hash-sorted survivors.
    shuffled = list(kept)
    random.Random(seed).shuffle(shuffled)
    stats = {
        "in": len(records),
        "dropped": dropped,
        "leaked": leaked_count,
        "deduped": deduped,
        "out": len(shuffled),
    }
    return shuffled, stats


def render_sft_jsonl(rows) -> bytes:
    lines = [canonical_json(row) for row in rows]
    return "".join(line + "\n" for line in lines).encode("utf-8")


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


def default_manifest_path(out_file: pathlib.Path) -> pathlib.Path:
    return out_file.parent / (out_file.name + ".stats.json")


def discover_unseen_under_root(root: pathlib.Path) -> list[pathlib.Path]:
    root_p = pathlib.Path(root)
    if not root_p.is_dir():
        raise ValueError("--root does not exist")
    found = sorted(root_p.glob("*/bench/unseen*.jsonl"))
    sealed = root_p / "sealed_holdouts_text.jsonl"
    if sealed.exists():
        found.append(sealed)
    return found


def export_teacher_sft(input_path, out_path, unseen_paths=(), *, seed: int = DEFAULT_SEED,
                       system_prompt: str = DEFAULT_SYSTEM_PROMPT, manifest_path=None, root_index=None) -> dict:
    """Run the full export and return the stats manifest dict."""
    input_p = pathlib.Path(input_path)
    out_p = pathlib.Path(out_path)
    unseen_paths = tuple(pathlib.Path(p) for p in (unseen_paths or ()))
    counts = Counter(p.name for p in unseen_paths)
    names = sorted(p.name if counts[p.name] == 1 else f"{p.parent.parent.name}-{p.name}"
                   for p in unseen_paths)
    records = load_jsonl(input_p)
    unseen_prompts = load_unseen_prompts(unseen_paths)
    rows, stats = convert_records(records, unseen_prompts, seed=seed, system_prompt=system_prompt, root_index=root_index)
    data = render_sft_jsonl(rows)
    output_sha256 = hashlib.sha256(data).hexdigest()
    manifest = {
        "seed": seed,
        "in": stats["in"],
        "dropped": stats["dropped"],
        "leaked": stats["leaked"],
        "deduped": stats["deduped"],
        "out": stats["out"],
        "counts": dict(stats),
        "output_file": out_p.name,
        "input_file": input_p.name,
        "unseen_files": names,
        "output_sha256": output_sha256,
    }
    manifest_p = pathlib.Path(manifest_path) if manifest_path else default_manifest_path(out_p)
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    _write_atomic(out_p, data)
    _write_atomic(manifest_p, manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Export a teacher-distillation corpus JSONL to deterministic SFT chat JSONL."
    )
    ap.add_argument(
        "--input", "--teacher-corpus", dest="input",
        default=str(_repo_root() / "sidora" / "teacher_corpus.jsonl"),
        help="Teacher corpus JSONL input (default: sidora/teacher_corpus.jsonl derived from this script).",
    )
    ap.add_argument(
        "--out", "--output", dest="out",
        default=str(_repo_root() / "sidora" / "teacher_sft.jsonl"),
        help="Output SFT chat JSONL path (default: sidora/teacher_sft.jsonl derived from this script).",
    )
    ap.add_argument(
        "--unseen", dest="unseen", action="append", default=[],
        help="Unseen bench JSONL whose prompts fence the export; repeatable. Pair with --root to include every */bench/unseen*.jsonl and sealed holdout text.",
    )
    ap.add_argument(
        "--root", dest="root", default=None,
        help="Incodas root used only to auto-discover unseen bench files alongside explicit --unseen inputs.",
    )
    ap.add_argument(
        "--seed", type=int, default=DEFAULT_SEED,
        help="Seed for the deterministic shuffle of hash-sorted survivors (default: 42).",
    )
    ap.add_argument(
        "--system-prompt", dest="system_prompt", default=DEFAULT_SYSTEM_PROMPT,
        help="System message used when a record carries no system message.",
    )
    ap.add_argument(
        "--manifest-out", dest="manifest_out", default=None,
        help="Stats manifest path (default: <out>.stats.json beside the output).",
    )
    args = ap.parse_args(argv)

    try:
        unseen_paths = list(args.unseen)
        root_index = None
        if args.root:
            root = pathlib.Path(args.root)
            root_index = HoldoutIndex.from_root(root)
            unseen_paths = sorted(set(map(pathlib.Path, unseen_paths)) | set(discover_unseen_under_root(root)))
        manifest = export_teacher_sft(
            pathlib.Path(args.input),
            pathlib.Path(args.out),
            unseen_paths,
            seed=args.seed,
            system_prompt=args.system_prompt,
            manifest_path=pathlib.Path(args.manifest_out) if args.manifest_out else None,
            root_index=root_index,
        )
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(
        "TEACHER_SFT_READY "
        f"in={manifest['in']} dropped={manifest['dropped']} leaked={manifest['leaked']} "
        f"deduped={manifest['deduped']} out={manifest['out']} sha256={manifest['output_sha256']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
