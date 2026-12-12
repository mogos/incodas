#!/usr/bin/env python3
"""Build zero-leakage SFT training corpora for all MOGOS InCoDas (mogos.sidora/1).

Extracts ONLY:
  1. Distilled rules, skills, tools, and contrastive exemplars from layers/00..04 (or INCODA.md).
  2. Oracle-verified dev solutions from EVAL-RECEIPT-dev.json (adapted passing trajectories only).

STRICT LEAKAGE FENCE:
  Hashes every prompt in bench/unseen.jsonl and refuses any training row with
  exact hash match OR trigram Jaccard similarity >= 0.70 against any unseen task.

DETERMINISM CONTRACT:
  Pack discovery, layer files, dev tasks, and receipt results are all consumed
  in sorted order with explicit tie-breakers. Duplicate training rows are
  removed stably (first occurrence in sorted order wins). The manifest
  timestamp is fixed unless --generated-at or SOURCE_DATE_EPOCH is supplied,
  so repeated runs on identical inputs produce byte-identical outputs. The
  --seed value is validated, recorded in the manifest, and otherwise does not
  affect ordering because no step uses randomness. Default --root and
  --out-dir are derived from this script's location, never from the caller's
  working directory, and no absolute local paths are written to outputs.
  Private-path scrubbing applies prefixes in a stable length-then-lexical
  order (every ancestor of the pack, corpus root, output dir, working
  directory, and home, in both resolved and unresolved absolute forms),
  and training rows are serialized with sorted JSON keys. Display paths
  in errors are repo-relative or a bare basename and never depend on the
  caller's working directory. The corpus manifest is serialized with
  sorted keys as well. Every output payload is fully rendered in memory
  before the output directory or any output file is created, and each
  file is written via a temporary file plus atomic replace, so a failed
  run leaves no partial corpus behind. Stale train files and staging
  leftovers from an earlier run into the same output directory are
  removed only after a successful write, so a reused output directory
  ends up byte-identical to a fresh one.
  Malformed inputs (non-object rows, non-boolean verdicts, passed
  receipts without a matching dev task, empty layer files, packs with no
  corpus source) fail fast with a safe repo-relative location instead of
  being silently skipped.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import sys
from datetime import datetime, timezone


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


DEFAULT_ROOT = _repo_root()
DEFAULT_OUT_DIR = DEFAULT_ROOT / "sidora" / "corpus"
DEFAULT_SEED = 0
_FIXED_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc).isoformat()


def _safe_display(path: pathlib.Path) -> str:
    """Return a repo-relative display path, else the bare basename.

    Error messages and logs use this helper so absolute private filesystem
    paths never leak into corpus outputs or logs. The caller's working
    directory is deliberately not a base: a path under the cwd but outside
    the repo renders as its basename on every host and from every cwd, so
    diagnostics never depend on where the caller happens to run from.
    """
    p = pathlib.Path(path)
    try:
        resolved = p.resolve()
    except OSError:
        return p.name
    try:
        return resolved.relative_to(_repo_root()).as_posix()
    except ValueError:
        return p.name


def _canonical(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _read_text(path: pathlib.Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"input at {_safe_display(path)} is not valid UTF-8: {exc.reason}") from exc
    except OSError as exc:
        raise ValueError(f"cannot read input at {_safe_display(path)} ({exc.strerror or 'I/O error'})") from exc


def _ancestor_prefixes(path: pathlib.Path) -> list[str]:
    """Return every ancestor prefix of path, resolved and unresolved.

    Scrubbing only the resolved form leaks the caller's spelling: a
    symlinked temp dir (for example /var resolving to /private/var on
    macOS) or a path spelled with a trailing slash or a ``..`` segment
    would survive untouched and make output host-dependent. Collecting
    both spellings of the path itself and of each ancestor guarantees
    extracted content never carries a host-specific absolute prefix, no
    matter how the caller spelled the input.
    """
    forms: list[str] = []
    candidates = [path]
    try:
        candidates.append(path.resolve())
    except OSError:
        pass
    for candidate in candidates:
        current = candidate
        while True:
            forms.append(current.as_posix().rstrip("/"))
            if current.parent == current:
                break
            current = current.parent
    return forms


def _scrub_private_paths(text: str, prefixes: tuple[str, ...]) -> str:
    """Replace known local filesystem prefixes with '.' in extracted content.

    Prefixes are applied longest-first with a lexical tie-breaker, so the
    result never depends on the caller's container iteration order.
    """
    for prefix in prefixes:
        if not isinstance(prefix, str):
            raise ValueError("private path prefixes must be strings")
    cleaned = text
    for prefix in sorted(set(prefixes), key=lambda p: (-len(p), p)):
        if len(prefix) < 2 or prefix == "/":
            continue
        cleaned = cleaned.replace(prefix, ".")
    return cleaned


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def trigrams(s: str) -> set[str]:
    t = norm_text(s)
    if len(t) < 3:
        return {t} if t else set()
    return {t[i : i + 3] for i in range(len(t) - 2)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def load_jsonl(path: pathlib.Path) -> list[dict]:
    """Load a JSONL file deterministically, rejecting malformed rows clearly.

    A missing file returns an empty list for backward compatibility (bench
    splits are optional). A present but unreadable, non-UTF-8, malformed, or
    non-object row raises ValueError naming the file and line, without any
    absolute path or raw line content.
    """
    p = pathlib.Path(path)
    if not p.exists():
        return []
    if not p.is_file():
        raise ValueError(f"expected a file at {_safe_display(p)}")
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"input at {_safe_display(p)} is not valid UTF-8: {exc.reason}") from exc
    except OSError as exc:
        raise ValueError(f"cannot read input at {_safe_display(p)} ({exc.strerror or 'I/O error'})") from exc
    out: list[dict] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"malformed JSONL at {_safe_display(p)}:{lineno}: {exc.msg}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"expected a JSON object at {_safe_display(p)}:{lineno}")
        prompt = row.get("prompt", "")
        if prompt is not None and not isinstance(prompt, str):
            raise ValueError(f"expected string prompt at {_safe_display(p)}:{lineno}")
        out.append(row)
    return out


def _prompt_of(row: dict) -> str:
    prompt = row.get("prompt", "")
    return "" if prompt is None else prompt


def _validate_seed(seed: object) -> int:
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer")
    return seed


def _read_manifest(path: pathlib.Path) -> dict:
    """Load a pack manifest, rejecting malformed input with a safe location."""
    if not path.is_file():
        raise ValueError(f"expected a file at {_safe_display(path)}")
    text = _read_text(path)
    try:
        manifest = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed JSON at {_safe_display(path)}: {exc.msg}") from exc
    if not isinstance(manifest, dict):
        raise ValueError(f"expected a JSON object at {_safe_display(path)}")
    return manifest


def _require_prompt(row: dict, path: pathlib.Path) -> str:
    """Return a row prompt, rejecting non-string values with a safe location."""
    prompt = row.get("prompt", "")
    if prompt is None:
        return ""
    if not isinstance(prompt, str):
        raise ValueError(f"expected string prompt at {_safe_display(path)}")
    return prompt


def _stable_dedupe(rows: list[dict], path: pathlib.Path) -> list[dict]:
    """Validate prompts and drop exact duplicate rows, first occurrence wins.

    Input order is the caller's (already deterministic) order, so the kept
    rows and their relative order are stable across runs and independent of
    any set iteration order.
    """
    seen: set[str] = set()
    out: list[dict] = []
    for row in rows:
        _require_prompt(row, path)
        key = _canonical(row)
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def build_pack_corpus(
    pack_dir: pathlib.Path,
    *,
    seed: int = DEFAULT_SEED,
    private_prefixes: tuple[str, ...] = (),
    manifest_slug: str | None = None,
) -> dict:
    """Build one pack corpus in sorted, stably deduplicated order.

    The seed parameter is validated and accepted for explicit deterministic
    handling; ordering never depends on randomness, so the seed does not
    change row order or content. Malformed inputs raise ValueError with a
    safe (non-absolute) location.
    """
    _validate_seed(seed)
    pack_path = pathlib.Path(pack_dir)
    if not pack_path.exists() or not pack_path.is_dir():
        raise ValueError(f"pack directory must exist at {_safe_display(pack_path)}")
    slug = pack_path.name
    if not slug or slug in {".", ".."}:
        raise ValueError(f"pack directory must have a valid slug name: {_safe_display(pack_path)}")
    if manifest_slug is not None:
        if not isinstance(manifest_slug, str) or not manifest_slug:
            raise ValueError(f"manifest slug must be a non-empty string for pack at {_safe_display(pack_path)}")
        if manifest_slug != slug:
            raise ValueError(
                f"manifest slug {manifest_slug!r} does not match pack directory {slug!r} at {_safe_display(pack_path)}"
            )
    try:
        pack_resolved = pack_path.resolve()
    except OSError as exc:
        raise ValueError(f"cannot resolve pack directory at {_safe_display(pack_path)}") from exc
    prefixes: list[str] = list(private_prefixes)
    prefixes.extend(_ancestor_prefixes(pack_path))
    prefixes.extend(_ancestor_prefixes(pack_resolved))
    for extra in (pathlib.Path.cwd(), _repo_root()):
        try:
            prefixes.extend(_ancestor_prefixes(extra))
        except OSError:
            continue
    try:
        prefixes.extend(_ancestor_prefixes(pathlib.Path.home()))
    except (OSError, RuntimeError):
        pass
    scrub_prefixes = tuple(prefixes)

    unseen_path = pack_path / "bench" / "unseen.jsonl"
    unseen_rows = _stable_dedupe(load_jsonl(unseen_path), unseen_path)
    unseen_hashes = {
        hashlib.sha256(norm_text(_prompt_of(r)).encode("utf-8")).hexdigest() for r in unseen_rows
    }
    unseen_tris = [trigrams(_prompt_of(r)) for r in unseen_rows]

    def is_leaked(prompt: str) -> bool:
        h = hashlib.sha256(norm_text(prompt).encode("utf-8")).hexdigest()
        if h in unseen_hashes:
            return True
        pt = trigrams(prompt)
        return any(jaccard(pt, ut) >= 0.70 for ut in unseen_tris)

    examples: list[dict] = []
    seen_rows: set[str] = set()
    leaked_blocked = 0

    def append_example(row: dict) -> None:
        key = _canonical(row)
        if key in seen_rows:
            return
        seen_rows.add(key)
        examples.append(row)

    def make_example(source: str, prompt: str, content: str) -> dict:
        return {
            "slug": slug,
            "source": source,
            "messages": [
                {"role": "system", "content": f"You are a specialist trained via MOGOS SiDoRA for domain: {slug}."},
                {"role": "user", "content": _scrub_private_paths(prompt, scrub_prefixes)},
                {"role": "assistant", "content": _scrub_private_paths(content, scrub_prefixes)},
            ],
        }

    # 1. Layer-derived rule/skill/exemplar SFT pairs, in sorted file order.
    layers_dir = pack_path / "layers"
    incoda_md = pack_path / "INCODA.md"
    if layers_dir.exists() and not layers_dir.is_dir():
        raise ValueError(f"expected a directory at {_safe_display(layers_dir)}")
    if layers_dir.is_dir():
        layer_files = sorted(
            (entry for entry in layers_dir.iterdir() if entry.suffix == ".md"),
            key=lambda item: item.name,
        )
        for lf in layer_files:
            if lf.is_dir():
                raise ValueError(f"expected a file at {_safe_display(lf)}")
            if not lf.is_file():
                continue
            body = _read_text(lf).strip()
            if not body:
                raise ValueError(f"layer file at {_safe_display(lf)} is empty")
            prompt = f"Apply the MOGOS {slug} specification ({lf.stem}) cleanly and state its non-negotiable engineering invariants."
            if is_leaked(prompt):
                leaked_blocked += 1
                continue
            append_example(make_example(f"layers/{lf.name}", prompt, body))
    elif incoda_md.exists():
        if not incoda_md.is_file():
            raise ValueError(f"expected a file at {_safe_display(incoda_md)}")
        incoda_text = _read_text(incoda_md)
        if not incoda_text.strip():
            raise ValueError(f"INCODA.md at {_safe_display(incoda_md)} is empty")
        prompt = f"Internalize and reproduce the complete MOGOS {slug} operating laws, fences, and exemplars."
        if is_leaked(prompt):
            leaked_blocked += 1
        else:
            append_example(make_example("INCODA.md", prompt, incoda_text))
    else:
        raise ValueError(
            f"pack at {_safe_display(pack_path)} has no corpus source: expected a layers/ directory or INCODA.md"
        )

    # 2. Oracle-verified dev trajectories from EVAL-RECEIPT-dev.json (never unseen!)
    dev_receipt = pack_path / "EVAL-RECEIPT-dev.json"
    dev_rows = load_jsonl(pack_path / "bench" / "dev.jsonl")
    # Stable deterministic choice when ids collide: sort by id then canonical
    # row, keep the first occurrence. Exact duplicates are dropped first.
    dev_path = pack_path / "bench" / "dev.jsonl"
    dev_tasks: dict[str, dict] = {}
    for row in sorted(
        _stable_dedupe(dev_rows, dev_path),
        key=lambda r: (str(r.get("id")), _canonical(r)),
    ):
        key = _canonical(row.get("id"))
        if key not in dev_tasks:
            dev_tasks[key] = row
    if dev_receipt.exists():
        if not dev_receipt.is_file():
            raise ValueError(f"expected a file at {_safe_display(dev_receipt)}")
        receipt_text = _read_text(dev_receipt)
        try:
            receipt = json.loads(receipt_text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"malformed JSON at {_safe_display(dev_receipt)}: {exc.msg}") from exc
        if not isinstance(receipt, dict):
            raise ValueError(f"expected a JSON object at {_safe_display(dev_receipt)}")
        adapted = receipt.get("adapted", {})
        if adapted is None:
            adapted = {}
        if not isinstance(adapted, dict):
            raise ValueError(f"expected object field 'adapted' at {_safe_display(dev_receipt)}")
        results = adapted.get("results", [])
        if results is None:
            results = []
        if not isinstance(results, list):
            raise ValueError(f"expected list field 'adapted.results' at {_safe_display(dev_receipt)}")
        for result in results:
            if not isinstance(result, dict):
                raise ValueError(f"expected object entries in 'adapted.results' at {_safe_display(dev_receipt)}")

        def result_sort_key(result: dict) -> tuple[str, int, str]:
            trial = result.get("trial", 0)
            trial_key = trial if isinstance(trial, int) and not isinstance(trial, bool) else 0
            return (str(result.get("id")), trial_key, _canonical(result))

        for r in sorted(results, key=result_sort_key):
            # Receipts use either "passed" or "pass" for the boolean verdict.
            # A missing or non-boolean verdict is malformed input, not a silent
            # skip: only an explicit False excludes a result from training.
            if "passed" in r:
                passed = r.get("passed")
            elif "pass" in r:
                passed = r.get("pass")
            else:
                raise ValueError(
                    f"expected boolean 'passed' or 'pass' verdict at {_safe_display(dev_receipt)}"
                )
            if not isinstance(passed, bool):
                raise ValueError(
                    f"expected boolean 'passed' or 'pass' verdict at {_safe_display(dev_receipt)}"
                )
            if not passed:
                continue
            tid = r.get("id")
            task = dev_tasks.get(_canonical(tid))
            if task is None:
                raise ValueError(
                    f"passed dev result references unknown task id at {_safe_display(dev_receipt)}"
                )
            prompt = _require_prompt(task, dev_path)
            response = r.get("response") or r.get("output") or ""
            if response is None:
                response = ""
            if not isinstance(response, str):
                raise ValueError(
                    f"expected string response for dev task at {_safe_display(dev_receipt)}"
                )
            if not prompt or not response:
                continue
            if is_leaked(prompt):
                leaked_blocked += 1
                continue
            append_example(make_example(f"dev_verified:{tid}", prompt, response))

    return {
        "slug": slug,
        "unseen_count": len(unseen_rows),
        "train_examples": len(examples),
        "leaked_blocked": leaked_blocked,
        "examples": examples,
    }


def _resolve_generated_at(explicit: str | None) -> str:
    """Resolve the manifest timestamp deterministically.

    Precedence: explicit --generated-at, then SOURCE_DATE_EPOCH, then the
    fixed epoch. This keeps repeated runs byte-identical by default.
    """
    if explicit is not None and explicit.strip():
        candidate = explicit.strip()
        parse_candidate = candidate[:-1] + "+00:00" if candidate.endswith(("Z", "z")) else candidate
        try:
            parsed = datetime.fromisoformat(parse_candidate)
        except ValueError as exc:
            raise ValueError("--generated-at must be an ISO 8601 timestamp") from exc
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    raw_epoch = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if raw_epoch:
        try:
            epoch_seconds = int(raw_epoch)
        except ValueError as exc:
            raise ValueError("SOURCE_DATE_EPOCH must be an integer number of seconds") from exc
        try:
            return datetime.fromtimestamp(epoch_seconds, tz=timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError) as exc:
            raise ValueError("SOURCE_DATE_EPOCH is out of range") from exc
    return _FIXED_EPOCH


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Build a deterministic, zero-leakage SFT corpus (mogos.sidora-corpus/1)."
    )
    ap.add_argument(
        "--root",
        default=str(DEFAULT_ROOT),
        help="Repository root containing pack manifest.json files (default: repo root derived from this script).",
    )
    ap.add_argument(
        "--out-dir",
        default=str(DEFAULT_OUT_DIR),
        help="Output directory for corpus files (default: sidora/corpus under the repo root derived from this script).",
    )
    ap.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="Deterministic seed recorded in the manifest (default: 0). Ordering is sorted and never uses randomness.",
    )
    ap.add_argument(
        "--generated-at",
        default=None,
        help="ISO 8601 manifest timestamp. Defaults to SOURCE_DATE_EPOCH or a fixed epoch for byte-identical reruns.",
    )
    args = ap.parse_args(argv)

    try:
        root = pathlib.Path(args.root).expanduser().resolve()
        out_dir = pathlib.Path(args.out_dir).expanduser().resolve()
        if not root.is_dir():
            raise ValueError("--root must be an existing directory containing pack manifests (*/manifest.json)")
        _validate_seed(args.seed)
        pack_manifests = sorted(
            root.glob("*/manifest.json"),
            key=lambda item: (item.parent.name, item.parent.as_posix()),
        )
        if not pack_manifests:
            raise ValueError(
                "--root contains no pack manifests (*/manifest.json); refusing to emit an empty corpus"
            )
        pack_entries: list[tuple[pathlib.Path, str]] = []
        seen_slugs: set[str] = set()
        for item in pack_manifests:
            manifest = _read_manifest(item)
            if manifest.get("sidora_eligible") is False:
                continue
            if "sidora_eligible" in manifest and manifest["sidora_eligible"] is not True:
                raise ValueError(f"invalid sidora_eligible at {_safe_display(item)}")
            manifest_slug = manifest.get("slug")
            if not isinstance(manifest_slug, str) or not manifest_slug:
                raise ValueError(
                    f"manifest at {_safe_display(item)} must define a non-empty string 'slug'"
                )
            if manifest_slug in seen_slugs:
                raise ValueError(f"duplicate pack slug {manifest_slug!r} in pack manifests")
            seen_slugs.add(manifest_slug)
            pack_entries.append((item, manifest_slug))
        if not pack_entries:
            raise ValueError("no eligible training packs")
        generated_at = _resolve_generated_at(args.generated_at)
        # Build every pack before writing anything, so a malformed pack
        # cannot leave a partial corpus behind.
        pack_results = [
            build_pack_corpus(
                pack_dir=item.parent,
                seed=args.seed,
                private_prefixes=(str(root), str(out_dir)),
                manifest_slug=manifest_slug,
            )
            for item, manifest_slug in pack_entries
        ]

        summary = {
            "schema": "mogos.sidora-corpus/1",
            "generated_at": generated_at,
            "seed": args.seed,
            "total_packs": len(pack_results),
            "total_train_examples": 0,
            "total_unseen_tasks": 0,
            "total_leaked_blocked": 0,
            "packs": [],
        }
        for res in pack_results:
            summary["total_train_examples"] += res["train_examples"]
            summary["total_unseen_tasks"] += res["unseen_count"]
            summary["total_leaked_blocked"] += res["leaked_blocked"]
            summary["packs"].append(
                {
                    "slug": res["slug"],
                    "train_examples": res["train_examples"],
                    "unseen_tasks": res["unseen_count"],
                    "leaked_blocked": res["leaked_blocked"],
                    # Bare filename relative to the output directory: no
                    # absolute local path ever enters the manifest.
                    "train_file": f"{res['slug']}.train.jsonl",
                }
            )

        # Render every payload fully in memory before touching the
        # filesystem, so a serialization failure cannot leave partial
        # output. Rows and the manifest use sorted JSON keys, so the
        # bytes never depend on dict insertion or hash iteration order.
        payloads: list[tuple[str, bytes]] = []
        all_lines: list[str] = []
        for res in pack_results:
            lines = [_canonical(row) for row in res["examples"]]
            all_lines.extend(lines)
            payloads.append(
                (
                    f"{res['slug']}.train.jsonl",
                    "".join(line + "\n" for line in lines).encode("utf-8"),
                )
            )
        payloads.append(
            (
                "all_18_incodas_train.jsonl",
                "".join(line + "\n" for line in all_lines).encode("utf-8"),
            )
        )
        payloads.append(
            (
                "corpus_manifest.json",
                (
                    json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2)
                    + "\n"
                ).encode("utf-8"),
            )
        )
        tmp_paths: list[pathlib.Path] = []
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            if not out_dir.is_dir():
                raise ValueError("--out-dir must be a directory")
            # Preflight every target path before writing anything, so a
            # blocked target (for example a directory where a corpus file
            # belongs) refuses the run with no partial output.
            for filename, _data in payloads:
                target = out_dir / filename
                if target.exists() and not target.is_file():
                    raise ValueError("--out-dir contains a non-file target path")
            # Stage every payload to a sibling temp file first, then atomically
            # replace the targets, so readers never observe a torn corpus.
            for index, (filename, data) in enumerate(payloads):
                tmp_path = out_dir / f".{filename}.tmp-{index}"
                tmp_paths.append(tmp_path)
                with tmp_path.open("wb") as fh:
                    fh.write(data)
            for tmp_path, (filename, _data) in zip(tmp_paths, payloads, strict=True):
                tmp_path.replace(out_dir / filename)
            manifest_path = out_dir / "corpus_manifest.json"
            # Remove stale corpus files from an earlier run into this same
            # output directory (packs that no longer exist, renamed slugs,
            # staging leftovers). Only now that the fresh corpus is fully
            # in place, so a failure above never destroys prior output and
            # a reused directory ends up identical to a fresh one.
            keep = {filename for filename, _data in payloads}
            for entry in sorted(out_dir.iterdir(), key=lambda item: item.name):
                if entry.name in keep:
                    continue
                if entry.name.endswith(".train.jsonl") or (
                    entry.name.startswith(".") and ".tmp-" in entry.name
                ):
                    if entry.is_file() or entry.is_symlink():
                        entry.unlink()
        except ValueError:
            for tmp_path in tmp_paths:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        except OSError as exc:
            for tmp_path in tmp_paths:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise ValueError(
                f"failed to write corpus output ({exc.strerror or 'I/O error'})"
            ) from exc
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(
        f"SIDORA_CORPUS_READY packs={summary['total_packs']} "
        f"train_examples={summary['total_train_examples']} "
        f"unseen_sealed={summary['total_unseen_tasks']} "
        f"leaked_blocked={summary['total_leaked_blocked']} "
        f"seed={args.seed} "
        f"manifest={_safe_display(manifest_path)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
