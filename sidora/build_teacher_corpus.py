#!/usr/bin/env python3
"""Build deterministic teacher-distillation trajectories for SiDoRA v2.

Discovers pack directories under --root using the same skip logic as
tools/incodafab.py (top-level directories containing manifest.json,
skipping SKIP_DIRS case-insensitively, dot directories, and symlinks
that resolve outside the root or to a different name). No pack count
is hardcoded. For every pack, bench/dev.jsonl and bench/unseen.jsonl
records are read and one trajectory per record is emitted:

    id, pack, split, prompt, oracle_outcome, source_hash,
    trajectory_hash

source_hash is the SHA-256 of the canonical JSON of the original
bench record. trajectory_hash is the SHA-256 of the canonical JSON
of the trajectory without trajectory_hash itself. Canonical JSON
means sorted keys and compact separators, with no timestamps, so
hashes are stable under row reordering, key reordering, filesystem
order, and hash seed variation.

oracle_outcome is derived from EVAL-RECEIPT-<split>.json when present:
"passed" or "failed" from the adapted result verdict, "infra_error"
when the result flags an infrastructure error, and "unverified" when
no receipt or matching result exists. A present but malformed receipt
fails the build instead of being silently ignored.

Leakage fence (per pack, across splits and within a split): a build
fails nonzero on a duplicate id, a duplicate normalized prompt, or a
duplicate trajectory_hash. Ids are scoped to their pack because real
packs legitimately reuse ids such as dev-01 across packs.

Determinism: packs, splits, and rows are consumed in sorted order and
output rows are sorted by (pack, split, id). The --seed value is
validated and accepted for interface parity with the SFT builder; no
step uses randomness, so the seed never changes ordering or content.
All payload bytes are rendered in memory before any file is touched,
and writes go through a sibling temporary file plus atomic replace, so
a failed run leaves no partial output. --check recomputes the expected
bytes and compares them with the existing output without modifying it,
exiting nonzero on any mismatch or missing output file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


DEFAULT_ROOT = _repo_root()
DEFAULT_SEED = 0
DEFAULT_OUT_NAME = "teacher_corpus.jsonl"
DEFAULT_OUT = DEFAULT_ROOT / "sidora" / DEFAULT_OUT_NAME

# Mirrors SKIP_DIRS and discover_packs in tools/incodafab.py exactly.
SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
_SKIP_DIRS_CASEFOLD = frozenset(d.casefold() for d in SKIP_DIRS)
SPLITS = ("dev", "unseen")
TRAJECTORY_FIELDS = (
    "id",
    "pack",
    "split",
    "prompt",
    "oracle_outcome",
    "source_hash",
    "trajectory_hash",
)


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


def canonical_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def source_hash(record: dict) -> str:
    """SHA-256 of the canonical JSON of an original bench record."""
    return sha256_text(canonical_json(record))


def trajectory_hash_for(core: dict) -> str:
    """SHA-256 of the canonical JSON of a trajectory core (no hash field)."""
    return sha256_text(canonical_json(core))


def _validate_seed(seed: object) -> int:
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer")
    return seed


def _norm_prompt(prompt: str) -> str:
    return re.sub(r"\s+", " ", prompt.strip().casefold())


def discover_packs(root: pathlib.Path) -> list[pathlib.Path]:
    """Discover pack dirs under root in deterministic sorted order.

    Mirrors tools/incodafab.py discover_packs: only manifest-bearing
    top-level directories count as packs; skip-list and dot-directory
    matching is case-insensitive for the listed names; symlinked
    children whose target resolves outside root (or to a different
    name) are excluded. Missing or non-directory roots yield an empty
    list; the caller decides the appropriate failure.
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
            if not child.is_dir() or child.name.casefold() in _SKIP_DIRS_CASEFOLD or child.name.startswith("."):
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
    """Validate a pack manifest and return the pack slug (directory name)."""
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
            f"cannot read manifest at {_safe_display(man_path, root)} ({exc.strerror or 'I/O error'})"
        ) from exc
    try:
        manifest = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"malformed JSON at {_safe_display(man_path, root)}: {exc.msg}"
        ) from exc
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
    return slug


def load_bench_records(path: pathlib.Path, root: pathlib.Path) -> list[dict]:
    """Load and structurally validate one bench JSONL file.

    A missing file yields no records. A present file must be valid
    UTF-8 and every non-blank line must be a JSON object with a
    non-empty string id and prompt. oracle_kind and oracle_spec are
    validated only when present, so minimal records stay acceptable.
    """
    p = pathlib.Path(path)
    if not p.exists():
        return []
    if not p.is_file():
        raise ValueError(f"expected a file at {_safe_display(p, root)}")
    try:
        text = p.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"input at {_safe_display(p, root)} is not valid UTF-8: {exc.reason}"
        ) from exc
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
    return records


def _load_receipt_outcomes(
    pack_dir: pathlib.Path, split: str, root: pathlib.Path
) -> dict[str, str]:
    """Map bench id to oracle_outcome from EVAL-RECEIPT-<split>.json.

    A missing receipt yields an empty mapping (every record is then
    "unverified"). A present but malformed receipt fails the build.
    When several results share an id, the first in (trial, canonical)
    order wins, so the choice never depends on file order.
    """
    receipt_path = pack_dir / f"EVAL-RECEIPT-{split}.json"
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
            f"cannot read input at {_safe_display(receipt_path, root)} ({exc.strerror or 'I/O error'})"
        ) from exc
    try:
        receipt = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"malformed JSON at {_safe_display(receipt_path, root)}: {exc.msg}"
        ) from exc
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

    def result_sort_key(result: dict) -> tuple[str, int, str]:
        trial = result.get("trial", 0)
        trial_key = trial if isinstance(trial, int) and not isinstance(trial, bool) else 0
        return (str(result.get("id")), trial_key, canonical_json(result))

    outcomes: dict[str, str] = {}
    for result in sorted(
        (r for r in results if isinstance(r, dict)),
        key=result_sort_key,
    ):
        if not isinstance(result.get("id"), str) or not result.get("id"):
            raise ValueError(
                f"expected entries with a non-empty string id in 'adapted.results' "
                f"at {_safe_display(receipt_path, root)}"
            )
        rid = result["id"]
        if rid in outcomes:
            continue
        infra = result.get("infra_error", False)
        if not isinstance(infra, bool):
            raise ValueError(
                f"expected boolean 'infra_error' at {_safe_display(receipt_path, root)}"
            )
        if infra:
            outcomes[rid] = "infra_error"
            continue
        if "passed" in result:
            verdict = result.get("passed")
        elif "pass" in result:
            verdict = result.get("pass")
        else:
            raise ValueError(
                f"expected boolean 'passed' or 'pass' verdict at {_safe_display(receipt_path, root)}"
            )
        if not isinstance(verdict, bool):
            raise ValueError(
                f"expected boolean 'passed' or 'pass' verdict at {_safe_display(receipt_path, root)}"
            )
        outcomes[rid] = "passed" if verdict else "failed"
    for result in results:
        if not isinstance(result, dict):
            raise ValueError(
                f"expected object entries in 'adapted.results' at {_safe_display(receipt_path, root)}"
            )
    return outcomes


def _check_leakage(trajectories: list[dict]) -> None:
    """Fail on duplicate id, prompt, or trajectory_hash within a pack.

    Scope is per pack across both splits and within each split. All
    checks run in sorted order so the reported offender is stable and
    independent of filesystem or row order.
    """
    by_pack_id: dict[tuple[str, str], list[dict]] = {}
    by_pack_prompt: dict[tuple[str, str], list[dict]] = {}
    by_hash: dict[str, list[dict]] = {}
    for traj in trajectories:
        by_pack_id.setdefault((traj["pack"], traj["id"]), []).append(traj)
        by_pack_prompt.setdefault((traj["pack"], _norm_prompt(traj["prompt"])), []).append(traj)
        by_hash.setdefault(traj["trajectory_hash"], []).append(traj)

    def describe(group: list[dict]) -> str:
        return ", ".join(
            sorted(f"{t['pack']}/{t['split']}/{t['id']}" for t in group)
        )

    for key in sorted(by_pack_id):
        group = by_pack_id[key]
        if len(group) > 1:
            raise ValueError(
                f"leakage: duplicate id {key[1]!r} in pack {key[0]!r} ({describe(group)})"
            )
    for key in sorted(by_pack_prompt):
        group = by_pack_prompt[key]
        if len(group) > 1:
            raise ValueError(
                f"leakage: duplicate prompt in pack {key[0]!r} ({describe(group)})"
            )
    for key in sorted(by_hash):
        group = by_hash[key]
        if len(group) > 1:
            raise ValueError(
                f"leakage: duplicate trajectory_hash {key} ({describe(group)})"
            )


def build_trajectories(root: pathlib.Path, seed: int = DEFAULT_SEED) -> list[dict]:
    """Build every trajectory under root in stable sorted order.

    Raises ValueError on a missing root, no discovered packs, no
    trajectories, malformed inputs, or leakage (see module docstring).
    """
    _validate_seed(seed)
    root_p = pathlib.Path(root)
    try:
        root_resolved = root_p.expanduser().resolve()
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        raise ValueError("invalid --root path") from exc
    if not root_resolved.is_dir():
        raise ValueError("--root must be an existing directory containing pack manifests (*/manifest.json)")
    packs = discover_packs(root_resolved)
    if not packs:
        raise ValueError(
            "--root contains no pack manifests (*/manifest.json); refusing to emit an empty corpus"
        )
    trajectories: list[dict] = []
    for pack_dir in packs:
        slug = _read_manifest_slug(pack_dir, root_resolved)
        for split in SPLITS:
            bench_path = pack_dir / "bench" / f"{split}.jsonl"
            records = load_bench_records(bench_path, root_resolved)
            outcomes = _load_receipt_outcomes(pack_dir, split, root_resolved)
            for record in records:
                core = {
                    "id": record["id"],
                    "pack": slug,
                    "split": split,
                    "prompt": record["prompt"],
                    "oracle_outcome": outcomes.get(record["id"], "unverified"),
                    "source_hash": source_hash(record),
                }
                trajectory = dict(core)
                trajectory["trajectory_hash"] = trajectory_hash_for(core)
                trajectories.append(trajectory)
    trajectories.sort(key=lambda t: (t["pack"], t["split"], t["id"]))
    if not trajectories:
        raise ValueError("no bench records found under --root; refusing to emit an empty corpus")
    _check_leakage(trajectories)
    return trajectories


def render_jsonl(trajectories: list[dict]) -> bytes:
    """Render sorted trajectories as canonical JSONL bytes, LF-terminated."""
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
        description="Build a deterministic teacher-distillation corpus (Ember+InCoDa trajectories) as sorted JSONL."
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
        help="Output JSONL file path, or a directory (default: sidora/teacher_corpus.jsonl under the repo root derived from this script).",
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
        root = pathlib.Path(args.root)
        trajectories = build_trajectories(root, seed=args.seed)
        data = render_jsonl(trajectories)
        out_file = _resolve_out_file(pathlib.Path(args.out))
        if args.check:
            if not out_file.is_file():
                raise ValueError("--check failed: output file does not exist")
            existing = out_file.read_bytes()
            if existing != data:
                raise ValueError("--check failed: output does not match recomputed corpus")
            print(
                f"TEACHER_CORPUS_CHECK_OK {out_file.name} trajectories={len(trajectories)}"
            )
            return 0
        _write_atomic(out_file, data)
        print(f"TEACHER_CORPUS_READY {out_file.name} trajectories={len(trajectories)}")
        return 0
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot write output ({exc.strerror or 'I/O error'})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
