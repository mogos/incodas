#!/usr/bin/env python3
"""Train SiDoRA (mogos.sidora/1) adapters for Core InCoDa packs on ink2mini and cpm5-15
and evaluate 1:1 against Ember 1.1 + InCoDa on identical bench/unseen.jsonl oracles.

Determinism contract: pack discovery is sorted, explicit slug lists are
stably deduplicated in first-seen order, training rows are consumed in
corpus file order every epoch (never shuffled), and generation is greedy.
The --seed value is validated, recorded in receipts/scoreboards, and used
to seed the stdlib and torch RNGs (adapter init and dropout) when torch is
available, so identical inputs and seed reproduce identical ordering.
No step relies on hash iteration order or wall-clock ordering.

Training budget is strict: --epochs defaults to 1 and must be 1..3, and
--min-steps defaults to 0 and is never met by forcing extra epochs (a pack
whose requested epochs cannot reach --min-steps is rejected before GPU
use). Only explicitly eligible packs with no train/unseen overlap pass
preflight. Evaluation is three isolated arms on identical tasks and
seeds: base with no adapter and no pack instructions, the same base with
an adapter and no pack instructions, and that same adapter with pack
instructions. Receipts and the scoreboard contain no wall-clock or
duration fields; receipts carry SHA-256 hashes of their inputs.

Run on RTX 4090 / RTX 5090 / RTX PRO 6000:
  python3 sidora/train_and_eval_1v1.py \
    --base-model cpm5-15 --model-path openbmb/MiniCPM5-15B-A2.5B \
    --slugs all --epochs 3 --rank 16 --use-dora --resume

  python3 sidora/train_and_eval_1v1.py \
    --base-model ink2mini --model-path thinkingmachines/Inkling-2-Mini \
    --slugs all --epochs 3 --rank 16 --use-dora --resume

Use --scoreboard-only on CPU (nl-5) to aggregate existing Ember InCoDa unseen baselines
and any completed SiDoRA 1:1 receipts into one canonical comparison matrix, optionally
re-scoring saved raw responses with local binaries (--rescore-local).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import random
import re
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_ROOT = ROOT
DEFAULT_CORPUS_DIR = ROOT / "sidora" / "corpus"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "sidora"))
from holdout_index import HoldoutIndex
from text_overlap import normalize_prompt
try:
    import incodafab  # noqa: E402
except ImportError:  # --help and --scoreboard-only must work without the oracle module
    incodafab = None  # type: ignore[assignment]

_ABS_PATH_RE = re.compile(r"(?<![\w.:/-])/[^\s'\"():,\]]+")

DEFAULT_SEED = 0

MAX_EPOCHS = 3
DEFAULT_EPOCHS = 1
DEFAULT_MIN_STEPS = 0

ARM_NAMES = ("base", "adapted", "adapted_pack")


def _seed_value_ok(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def apply_seed(seed: int) -> int:
    """Seed stdlib (and any already-imported numpy) RNGs, return the seed.

    Torch seeding happens in train_and_eval_gpu where torch is required;
    this helper covers the CPU/stdlib surface (and lets callers and
    tests verify seed handling without torch).  Numpy is seeded only if
    the caller already imported it (`sys.modules` check), so no new
    dependency is introduced and imports stay lazy.
    """
    if not _seed_value_ok(seed):
        raise ValueError("seed must be an integer")
    random.seed(seed)
    _np = sys.modules.get("numpy")
    if _np is not None:
        _np.random.seed(seed % (2**32))
    return seed


def _dump_json_sorted(obj: object, indent: int = 2) -> str:
    """Serialize JSON with sorted keys and a stable trailing newline."""
    return json.dumps(obj, indent=indent, allow_nan=False, sort_keys=True, ensure_ascii=False) + "\n"


def _write_json_sorted(path: pathlib.Path, obj: object) -> None:
    """Atomically write sorted JSON (temp file in same dir, then rename).

    A failed write therefore leaves no partial artifact at ``path``.
    """
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = pathlib.Path(handle.name)
        try:
            handle.write(_dump_json_sorted(obj).encode("utf-8"))
            handle.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def _resolve_root(value) -> pathlib.Path:
    raw = str(value or "").strip()
    if not raw:
        return DEFAULT_ROOT
    p = pathlib.Path(raw)
    return p if p.is_absolute() else (pathlib.Path.cwd() / p)


def _resolve_corpus_dir(value) -> pathlib.Path:
    raw = str(value or "").strip()
    if not raw:
        return DEFAULT_CORPUS_DIR
    p = pathlib.Path(raw)
    # Legacy absolute default and any absolute path are kept verbatim when
    # explicitly supplied; only missing/relative values are anchored.
    return p if p.is_absolute() else (pathlib.Path.cwd() / p)


def load_jsonl_rows(path: pathlib.Path) -> list[dict]:
    """Load JSONL rows in file order, failing fast on malformed input.

    Raises ValueError naming the basename and line (never the absolute
    path or raw line content) so callers can abort with no partial
    artifacts instead of silently training on truncated data.
    """
    p = pathlib.Path(path)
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
            row = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"malformed JSONL at {p.name}:{lineno}: {exc.msg}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"expected a JSON object at {p.name}:{lineno}")
        rows.append(row)
    return rows


def resolve_slugs(root: pathlib.Path, slugs_arg: str) -> list[str]:
    """Resolve the slug list deterministically.

    ``all`` discovers pack manifests in sorted slug order. An explicit
    comma list keeps first-seen order with duplicates removed stably, so
    repeated slugs are never trained twice and ordering never depends on
    set iteration order.
    """
    if not isinstance(slugs_arg, str) or not slugs_arg.strip():
        raise ValueError("--slugs must be a non-empty string: use 'all' or a comma-separated slug list")
    root_path = pathlib.Path(root)
    if slugs_arg.strip() == "all":
        # A missing or malformed eligibility flag is refused by preflight.
        return sorted(p.parent.name for p in root_path.glob("*/manifest.json")
                      if json.loads(p.read_bytes()).get("sidora_eligible") is not False)
    slugs: list[str] = []
    seen: set[str] = set()
    for raw in slugs_arg.split(","):
        slug = raw.strip()
        if slug and not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", slug):
            raise ValueError("invalid pack slug")
        if slug and slug not in seen:
            seen.add(slug)
            slugs.append(slug)
    if not slugs:
        raise ValueError("--slugs must name at least one pack slug (or 'all')")
    return slugs


def validate_epochs_min_steps(epochs, min_steps, train_rows_count: int) -> None:
    """Enforce the strict deterministic budget for one pack.

    ``epochs`` must be an integer in 1..MAX_EPOCHS (bool rejected).
    ``min_steps`` must be a non-negative integer (bool rejected). The
    effective step count is exactly ``epochs * train_rows_count``: this
    helper never raises epochs to reach ``min_steps``. When
    ``train_rows_count`` is known (positive) and
    ``epochs * train_rows_count < min_steps`` it raises ValueError, so
    e.g. 12 epochs, or min_steps=60 on a tiny set, fail before GPU use.
    ``train_rows_count`` of 0/None means "unknown yet" and only the
    scalar budget is checked.
    """
    if isinstance(epochs, bool) or not isinstance(epochs, int):
        raise ValueError(f"--epochs must be an integer between 1 and {MAX_EPOCHS}")
    if epochs < 1 or epochs > MAX_EPOCHS:
        raise ValueError(f"--epochs must be an integer between 1 and {MAX_EPOCHS}")
    if isinstance(min_steps, bool) or not isinstance(min_steps, int):
        raise ValueError("--min-steps must be a non-negative integer")
    if min_steps < 0:
        raise ValueError("--min-steps must be a non-negative integer")
    if train_rows_count:
        if isinstance(train_rows_count, bool) or not isinstance(train_rows_count, int):
            raise ValueError("train_rows_count must be a non-negative integer")
        if train_rows_count < 0:
            raise ValueError("train_rows_count must be a non-negative integer")
        if epochs * train_rows_count < min_steps:
            raise ValueError(
                "--min-steps cannot be met within --epochs on this train set "
                f"(epochs={epochs} x train_rows={train_rows_count} < min_steps={min_steps}); "
                "refusing to force extra epochs"
            )


def _normalized_prompt(value) -> str:
    return normalize_prompt(str(value or ""))


def prompt_overlap(train_rows, unseen_tasks) -> list[str]:
    """Return sorted unseen ids whose normalized prompt appears in train.

    Pure function used by preflight and tests. Train prompts are taken
    from row message content (all messages) and a top-level prompt/id
    field when present; unseen prompts from task prompt fields. Exact
    normalized overlap is a hard leak: the pack is rejected.
    """
    train_prompts: set[str] = set()
    for row in train_rows or []:
        if not isinstance(row, dict):
            continue
        for key in ("prompt", "user", "input"):
            if isinstance(row.get(key), str) and row[key].strip():
                train_prompts.add(_normalized_prompt(row[key]))
        for msg in (row.get("messages") if isinstance(row.get("messages"), list) else []):
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                train_prompts.add(_normalized_prompt(msg["content"]))
    hits: list[str] = []
    for task in unseen_tasks or []:
        if not isinstance(task, dict):
            continue
        prompt = task.get("prompt") or task.get("input") or task.get("user") or ""
        if _normalized_prompt(prompt) in train_prompts:
            hits.append(str(task.get("id") or prompt)[:80])
    return sorted(hits)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rows_sha256(rows) -> str:
    """SHA-256 of canonical sorted JSON for rows (deterministic, reusable)."""
    canonical = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256_hex(canonical.encode("utf-8"))


def file_sha256(path: pathlib.Path) -> str:
    return sha256_hex(pathlib.Path(path).read_bytes())


def pack_is_eligible(manifest, slug: str) -> tuple[bool, str]:
    """Core membership is explicit and independent of release status."""
    if not isinstance(manifest, dict):
        return False, "missing manifest"
    if str(manifest.get("slug") or "") != str(slug):
        return False, "manifest slug mismatch"
    if manifest.get("sidora_eligible") is not True:
        return False, "pack is not eligible for SiDoRA"
    return True, "eligible"


def build_arm_plan(slug: str, seed: int) -> list[dict]:
    """The three isolated evaluation arms, in fixed order, sharing tasks/seed.

    * base: no adapter, no pack instructions
    * adapted: same adapted model, no pack instructions
    * adapted_pack: same adapted model, with pack instructions

    ``pack_instructions`` is a boolean flag only; adapters are never
    carried between packs (each pack builds a fresh adapter from the
    frozen base and unloads it before the next pack).
    """
    if not _seed_value_ok(seed):
        raise ValueError("seed must be an integer")
    return [
        {"arm": "base", "slug": slug, "seed": seed, "adapter": False, "pack_instructions": False},
        {"arm": "adapted", "slug": slug, "seed": seed, "adapter": True, "pack_instructions": False},
        {"arm": "adapted_pack", "slug": slug, "seed": seed, "adapter": True, "pack_instructions": True},
    ]


def validate_args(args: argparse.Namespace) -> None:
    """Fail early with clear errors on invalid scalar args and paths.

    Raises ValueError naming the offending flag (no absolute paths).
    Scoreboard-only mode only needs a valid root; GPU mode additionally
    needs a corpus directory, a model path, and sane training bounds.
    """
    if not _seed_value_ok(getattr(args, "seed", DEFAULT_SEED)):
        raise ValueError("--seed must be an integer")
    validate_epochs_min_steps(getattr(args, "epochs", DEFAULT_EPOCHS),
                              getattr(args, "min_steps", DEFAULT_MIN_STEPS), 0)
    for name, default, low, high in (
        ("rank", 16, 1, 64),
        ("max_seq_len", 4096, 128, 8192),
        ("max_new_tokens", 4096, 1, 8192),
    ):
        value = getattr(args, name, default)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"--{name.replace('_', '-')} must be an integer in {low}..{high}")
    lr = getattr(args, "lr", 3e-4)
    if type(lr) not in (int, float) or not 0 < lr <= 1e-3:
        raise ValueError("--lr must be finite and in (0, 0.001]")
    if not str(getattr(args, "model_path", "openbmb/MiniCPM5-15B-A2.5B") or "").strip():
        raise ValueError("--model-path must be a non-empty model id or local path")
    if (getattr(args, "base_model", None) == "ink2mini" and not args.scoreboard_only
            and args.model_path == "openbmb/MiniCPM5-15B-A2.5B"):
        raise ValueError("supply the matching --model-path for --base-model ink2mini")
    if not str(getattr(args, "slugs", "all") or "").strip():
        raise ValueError("--slugs must be a non-empty string: use 'all' or a comma-separated slug list")
    # Missing/empty root or corpus-dir fall back to script-anchored
    # defaults (never cwd-relative, never a hardcoded absolute path).
    # An explicitly supplied path that does not exist fails fast so GPU
    # mode creates no partial artifacts for missing data.  Note: the
    # default corpus dir (sidora/corpus) may not exist until built; in
    # GPU mode a missing corpus dir is an error, matching prior behaviour
    # for explicit paths and preventing silent empty training.
    raw_root = str(getattr(args, "root", "") or "").strip()
    root = DEFAULT_ROOT if not raw_root else _resolve_root(raw_root)
    if not root.is_dir():
        raise ValueError("--root must be an existing directory containing pack manifests (*/manifest.json)")
    if not getattr(args, "scoreboard_only", False):
        raw_corpus = str(getattr(args, "corpus_dir", "") or "").strip()
        corpus_dir = _resolve_corpus_dir(raw_corpus)
        if not corpus_dir.is_dir():
            raise ValueError(
                "--corpus-dir must be an existing directory containing "
                "<slug>.train.jsonl files (build it first with sidora/build_sft_corpus.py)"
            )


def _display_token(value: str) -> str:
    """Return a log/receipt-safe form of a path or identifier.

    Hub model identifiers (no leading slash) are returned unchanged. Absolute
    paths under the repo become repo-relative; other absolute paths reduce to
    their basename so private host prefixes never leak into logs or receipts.
    """
    text = str(value)
    p = pathlib.Path(text)
    if p.is_absolute():
        try:
            return p.resolve().relative_to(ROOT).as_posix()
        except (OSError, ValueError):
            return p.name
    return text


def _sanitize_message(text: str) -> str:
    """Collapse an error message to one deterministic, path-free line."""
    msg = str(text).strip() or "unknown error"
    for prefix in (str(ROOT), str(pathlib.Path.cwd())):
        if prefix and prefix != "/":
            msg = msg.replace(prefix + "/", "").replace(prefix, ".")
    msg = _ABS_PATH_RE.sub(lambda m: pathlib.Path(m.group(0)).name, msg)
    return " ".join(msg.split())


def pack_instructions(pack_dir, manifest):
    raw = (pack_dir / "INCODA.md").read_bytes()
    if not raw.strip() or sha256_hex(raw) != manifest.get("byte0_sha256"):
        raise ValueError("missing or stale INCODA.md content hash")
    return raw.decode("utf-8")


def arm_messages(slug, prompt, instructions=""):
    system = f"You are a specialist for MOGOS domain: {slug}."
    if instructions:
        system += "\n\n" + instructions
    return [{"role": "system", "content": system}, {"role": "user", "content": prompt}]


def preflight_pack(root, corpus_dir, slug, epochs, min_steps, train_rows=None, unseen_tasks=None,
                   holdouts=None):
    """Pure preflight for one pack; returns (eligible, reasons, detail).

    Checks, without touching GPU or model files: manifest exists, names
    this slug and is explicitly eligible; train and unseen files load;
    at least one train row and one unseen task; strict epoch/min-steps
    budget against the real train row count; and exact normalized
    train/unseen prompt disjointness. Rows/tasks may be passed in
    (tests) or loaded from disk under ``root``/``corpus_dir``.
    """
    root_p = pathlib.Path(root)
    corpus_p = pathlib.Path(corpus_dir)
    reasons: list[str] = []
    manifest = None
    manifest_path = root_p / slug / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            reasons.append("manifest unreadable")
    eligible, why = pack_is_eligible(manifest, slug)
    if not eligible:
        reasons.append(why)
    else:
        try:
            pack_instructions(root_p / slug, manifest)
        except (ValueError, OSError):
            reasons.append("missing or stale INCODA.md instructions")
    if train_rows is None:
        train_path = corpus_p / f"{slug}.train.jsonl"
        if not train_path.is_file():
            reasons.append("missing train corpus")
            train_rows = []
        else:
            try:
                train_rows = load_jsonl_rows(train_path)
            except ValueError as exc:
                reasons.append(_sanitize_message(str(exc)))
                train_rows = []
    if unseen_tasks is None:
        unseen_path = root_p / slug / "bench" / "unseen.jsonl"
        if not unseen_path.is_file():
            reasons.append("missing unseen tasks")
            unseen_tasks = []
        else:
            try:
                unseen_tasks = load_jsonl_rows(unseen_path)
            except ValueError as exc:
                reasons.append(_sanitize_message(str(exc)))
                unseen_tasks = []
    if train_rows is not None and len(train_rows) == 0:
        reasons.append("empty train corpus")
    if unseen_tasks is not None and len(unseen_tasks) == 0:
        reasons.append("empty unseen tasks")
    try:
        validate_epochs_min_steps(epochs, min_steps, len(train_rows or []))
    except ValueError as exc:
        reasons.append(str(exc))
    ids, prompts = set(), set()
    for task in unseen_tasks:
        tid, prompt = task.get("id"), task.get("prompt")
        if (not isinstance(tid, str) or not tid.strip() or tid in ids or
                not isinstance(prompt, str) or not prompt.strip() or normalize_prompt(prompt) in prompts):
            reasons.append("invalid or duplicate unseen task")
            break
        ids.add(tid)
        prompts.add(normalize_prompt(prompt))
    if holdouts is None and unseen_tasks:
        try:
            holdouts = HoldoutIndex.from_root(root_p)
        except ValueError as exc:
            reasons.append(_sanitize_message(str(exc)))
    for index, row in enumerate(train_rows):
        messages = row.get("messages")
        if (row.get("slug", slug) != slug or not isinstance(messages, list)
                or len(messages) < 2 or not all(isinstance(m, dict) and
                    isinstance(m.get("content"), str) and m["content"].strip() for m in messages)
                or [m.get("role") for m in messages[-2:]] != ["user", "assistant"]):
            reasons.append(f"invalid train row {index + 1}")
            break
        if holdouts is not None and any(holdouts.overlaps(m["content"]) for m in messages):
            reasons.append(f"holdout overlap at train row {index + 1}")
            break
    hits = prompt_overlap(train_rows or [], unseen_tasks or [])
    if hits:
        reasons.append("train/unseen prompt overlap: " + ", ".join(hits[:5]))
    detail = {
        "slug": slug,
        "manifest": manifest if isinstance(manifest, dict) else {},
        "train_rows": len(train_rows or []),
        "unseen_tasks": len(unseen_tasks or []),
        "overlap_ids": hits,
        "train_sha256": rows_sha256(train_rows or []),
        "unseen_sha256": rows_sha256(unseen_tasks or []),
    }
    return (not reasons), reasons, detail


def preflight_packs(root, corpus_dir, slugs, epochs, min_steps) -> list[dict]:
    """Preflight every resolved slug, in order, before any GPU use."""
    if not slugs:
        raise ValueError("no eligible packs")
    holdouts = HoldoutIndex.from_root(pathlib.Path(root))
    results = []
    for slug in slugs:
        ok, reasons, detail = preflight_pack(root, corpus_dir, slug, epochs, min_steps, holdouts=holdouts)
        results.append({"slug": slug, "ok": ok, "reasons": reasons, **detail})
    return results


def receipt_digest(receipt):
    payload = {k: v for k, v in receipt.items() if k != "receipt_sha256"}
    return rows_sha256(payload)


def plan_digest(args, entry):
    return rows_sha256({
        "args": {k: getattr(args, k) for k in (
            "base_model", "model_path", "seed", "epochs", "min_steps", "lr", "rank",
            "max_seq_len", "max_new_tokens", "use_dora", "no_4bit")},
        "slug": entry["slug"],
        "train": entry["train_sha256"],
        "unseen": entry["unseen_sha256"],
        "pack": entry["manifest"]["byte0_sha256"],
        "arms": ARM_NAMES,
    })


def make_receipt(*, slug, base_model, model_path, decomposition, rank, seed,
                 epochs, min_steps, lr, train_rows, unseen_tasks, arm_results,
                 pack_sha256, plan_sha256, final_loss, steps_done, gpu=""):
    """Build the deterministic EVAL-1V1 receipt (no wall-clock/durations).

    ``arm_results`` maps arm name to {"passed": int, "total": int,
    "details": [...]} for the three arms in ``build_arm_plan``. Legacy
    ``base_pass``/``sidora_pass`` fields are preserved alongside the
    explicit three-arm fields; ``sidora_pass`` is the adapted-without-
    instructions arm for backward compatibility.
    """
    total = len(unseen_tasks or [])
    if not total or not train_rows or set(arm_results) != set(ARM_NAMES):
        raise ValueError("all three arms, train rows and unseen tasks are required")
    validate_epochs_min_steps(epochs, min_steps, len(train_rows))
    task_ids = [t["id"] for t in unseen_tasks]
    if len(set(task_ids)) != total:
        raise ValueError("duplicate task IDs")
    if not math.isfinite(final_loss) or not 0 < steps_done <= epochs * len(train_rows):
        raise ValueError("invalid observed loss or optimizer step count")
    arms = {}
    for name in ARM_NAMES:
        res = arm_results[name]
        details = res.get("details") or []
        if ([d.get("id") for d in details] != task_ids or
                any(type(d.get("passed")) is not bool or not isinstance(d.get("response"), str)
                    for d in details)):
            raise ValueError(f"unpaired results in {name}")
        passed = sum(d["passed"] for d in details)
        if type(res.get("passed")) is not int or res["passed"] != passed:
            raise ValueError(f"incorrect passed count in {name}")
        arms[name] = {
            "passed": passed,
            "total": total,
            "pass": f"{passed}/{total}",
            "wilson_95": wilson_ci(passed, total),
            "details": res.get("details") or [],
        }
    base_pass = arms["base"]["passed"]
    adapted_pass = arms["adapted"]["passed"]
    pack_pass = arms["adapted_pack"]["passed"]
    n = max(1, total)
    receipt = {
        "schema": "mogos.sidora-eval-1v1/1",
        "slug": slug,
        "base_model": base_model,
        "model_path": _display_token(model_path),
        "gpu": str(gpu or ""),
        "decomposition": decomposition,
        "rank": rank,
        "seed": seed,
        "epochs": epochs,
        "min_steps": min_steps,
        "lr": lr,
        "train_examples": len(train_rows or []),
        "unseen_tasks": total,
        "train_sha256": rows_sha256(train_rows),
        "unseen_sha256": rows_sha256(unseen_tasks),
        "pack_sha256": pack_sha256,
        "plan_sha256": plan_sha256,
        "final_loss": round(final_loss, 4),
        "steps_done": steps_done,
        "arms": {name: {"pass": arms[name]["pass"], "wilson_95": arms[name]["wilson_95"]} for name in ARM_NAMES},
        "base_pass": arms["base"]["pass"],
        "sidora_pass": arms["adapted"]["pass"],
        "adapted_pass": arms["adapted"]["pass"],
        "adapted_pack_pass": arms["adapted_pack"]["pass"],
        "base_wilson_95": arms["base"]["wilson_95"],
        "sidora_wilson_95": arms["adapted"]["wilson_95"],
        "adapted_pack_wilson_95": arms["adapted_pack"]["wilson_95"],
        "lift_pp": round(((adapted_pass - base_pass) / n) * 100.0, 2),
        "adapted_pack_lift_pp": round(((pack_pass - base_pass) / n) * 100.0, 2),
        "verdict": "VERIFIED" if adapted_pass > base_pass else "CANDIDATE",
        "base_details": arms["base"]["details"],
        "sidora_details": arms["adapted"]["details"],
        "adapted_details": arms["adapted"]["details"],
        "adapted_pack_details": arms["adapted_pack"]["details"],
    }
    receipt["receipt_sha256"] = receipt_digest(receipt)
    return receipt


def _require_incodafab():
    if incodafab is None:
        raise RuntimeError(
            "missing required local module: incodafab (expected tools/incodafab.py "
            "next to this script; --help and --scoreboard-only do not need it)"
        )
    return incodafab


def wilson_ci(k: int, n: int, z: float = 1.96) -> list[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / denom
    return [round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2)]


def checked_receipt(root, path, plan_sha256=None):
    """Refuse stale or partially paired scores before resume, aggregation or replay."""
    rec = json.loads(path.read_bytes())
    slug = path.parent.parent.name
    manifest = json.loads((root / slug / "manifest.json").read_bytes())
    tasks = load_jsonl_rows(root / slug / "bench" / "unseen.jsonl")
    if (not pack_is_eligible(manifest, slug)[0] or rec.get("slug") != slug
            or rec.get("base_model") != path.parent.name
            or rec.get("receipt_sha256") != receipt_digest(rec)
            or rec.get("unseen_sha256") != rows_sha256(tasks)
            or rec.get("pack_sha256") != manifest.get("byte0_sha256")
            or (plan_sha256 is not None and rec.get("plan_sha256") != plan_sha256)
            or set(rec.get("arms", {})) != set(ARM_NAMES)):
        raise ValueError(f"invalid or stale receipt for {slug}")
    pack_instructions(root / slug, manifest)
    ids = [t["id"] for t in tasks]
    for name in ARM_NAMES:
        details = rec.get(name + "_details") or []
        if ([d.get("id") for d in details] != ids or not ids or
                any(type(d.get("passed")) is not bool or not isinstance(d.get("response"), str)
                    for d in details)):
            raise ValueError(f"unpaired results for {slug} {name}")
        expected = f"{sum(d['passed'] for d in details)}/{len(ids)}"
        if not rec.get(name + "_pass") == rec["arms"][name]["pass"] == expected:
            raise ValueError(f"inconsistent pass counts for {slug} {name}")
    if (rec["sidora_details"] != rec["adapted_details"] or
            rec["sidora_pass"] != rec["adapted_pass"]):
        raise ValueError(f"inconsistent adapted scores for {slug}")
    return rec, tasks


def score_response(oracle, task, response):
    ok, detail = oracle.run_oracle(task, response)
    if detail.startswith(("deferred_remote_binary_missing:", "unsupported_oracle:", "oracle_err:")):
        raise ValueError(f"oracle unavailable for {task['id']}")
    return bool(ok), detail


def rescore_saved_receipts(root: pathlib.Path) -> int:
    """Re-run each arm against the original ordered tasks and refresh all aliases."""
    oracle = _require_incodafab()
    updated = 0
    for path in sorted(root.glob("sidora/adapters/*/*/EVAL-1V1-unseen.json")):
        rec, tasks = checked_receipt(root, path)
        counts = {}
        n = len(tasks)
        for name in ARM_NAMES:
            details = rec[name + "_details"]
            for task, row in zip(tasks, details, strict=True):
                row["passed"], row["detail"] = score_response(oracle, task, row["response"])
            counts[name] = sum(row["passed"] for row in details)
            count = f"{counts[name]}/{n}"
            ci = wilson_ci(counts[name], n)
            rec[name + "_pass"] = count
            rec[("sidora" if name == "adapted" else name) + "_wilson_95"] = ci
            rec["arms"][name] = {"pass": count, "wilson_95": ci}
        rec["sidora_pass"] = rec["adapted_pass"]
        rec["sidora_details"] = rec["adapted_details"]
        for name, key in (("adapted", "lift_pp"), ("adapted_pack", "adapted_pack_lift_pp")):
            rec[key] = round(((counts[name] - counts["base"]) / n) * 100.0, 2)
        rec["verdict"] = "VERIFIED" if counts["adapted"] > counts["base"] else "CANDIDATE"
        digest = receipt_digest(rec)
        if digest != rec["receipt_sha256"]:
            rec["receipt_sha256"] = digest
            _write_json_sorted(path, rec)
            updated += 1
    return updated


def load_ember_baseline_matrix(root: pathlib.Path) -> list[dict]:
    rows = []
    for mpath in sorted(root.glob("*/manifest.json")):
        pdir = mpath.parent
        slug = pdir.name
        m = json.loads(mpath.read_text(encoding="utf-8"))
        unseen_p = pdir / "EVAL-RECEIPT-unseen.json"
        dev_p = pdir / "EVAL-RECEIPT-dev.json"
        rec = json.loads(unseen_p.read_text(encoding="utf-8")) if unseen_p.exists() else (
            json.loads(dev_p.read_text(encoding="utf-8")) if dev_p.exists() else {}
        )
        split_used = "unseen" if unseen_p.exists() else ("dev" if dev_p.exists() else "none")
        base_ok = rec.get("baseline", {}).get("passed")
        adap_ok = rec.get("adapted", {}).get("passed")
        total = rec.get("task_count") or rec.get("baseline", {}).get("total") or 0

        pending = "not_eligible" if m.get("sidora_eligible") is False else "pending_gpu_run"
        sidora_arms = {}
        for bm in ("cpm5-15", "ink2mini"):
            sp = root / "sidora" / "adapters" / slug / bm / "EVAL-1V1-unseen.json"
            if sp.exists():
                sd, _ = checked_receipt(root, sp)
                sidora_arms[bm] = {
                    "base_pass": sd.get("base_pass"),
                    "sidora_pass": sd.get("sidora_pass"),
                    "adapted_pass": sd.get("adapted_pass") or sd.get("sidora_pass"),
                    "adapted_pack_pass": sd.get("adapted_pack_pass"),
                    "lift_pp": sd.get("lift_pp"),
                    "adapted_pack_lift_pp": sd.get("adapted_pack_lift_pp"),
                    "decomposition": sd.get("decomposition"),
                    "receipt_sha256": sd.get("receipt_sha256"),
                    "train_sha256": sd.get("train_sha256"),
                    "unseen_sha256": sd.get("unseen_sha256"),
                    "epochs": sd.get("epochs"),
                    "verdict": sd.get("verdict"),
                }

        rows.append(
            {
                "slug": slug,
                "status": m.get("status", "candidate"),
                "incoda_tokens": m.get("actual_tokens_est") or m.get("est_tokens") or m.get("token_estimate") or 0,
                "ember_split": split_used,
                "ember_baseline_pass": f"{base_ok}/{total}" if base_ok is not None else "pending",
                "ember_incoda_pass": f"{adap_ok}/{total}" if adap_ok is not None else "pending",
                "ember_lift_pp": rec.get("lift_pp"),
                "sidora_ink2mini": sidora_arms.get("ink2mini", pending),
                "sidora_cpm5_15": sidora_arms.get("cpm5-15", pending),
            }
        )
    return rows


def load_base_model(model_path: str, use_4bit: bool):
    try:
        import torch
    except ImportError as exc:
        raise RuntimeError(
            "missing required dependency: torch "
            "(install the GPU training stack, or use --scoreboard-only on CPU)"
        ) from exc
    try:
        from transformers import (
            AutoConfig,
            AutoModelForCausalLM,
            AutoModelForImageTextToText,
            AutoTokenizer,
            BitsAndBytesConfig,
        )
    except ImportError as exc:
        raise RuntimeError(
            "missing required dependency: transformers "
            "(install the GPU training stack, or use --scoreboard-only on CPU)"
        ) from exc

    cfg = AutoConfig.from_pretrained(model_path, trust_remote_code=True)
    tok = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    has_prequant = getattr(cfg, "quantization_config", None) is not None
    kwargs: dict = {
        "device_map": {"": 0},
        "trust_remote_code": True,
    }
    if use_4bit and not has_prequant:
        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        )
    else:
        kwargs["dtype"] = torch.bfloat16

    model_type = getattr(cfg, "model_type", "")
    archs = getattr(cfg, "architectures", None) or []
    is_vlm_or_cond = any("ConditionalGeneration" in a for a in archs) or model_type == "inkling2_loop"

    if is_vlm_or_cond:
        model = AutoModelForImageTextToText.from_pretrained(model_path, **kwargs)
    else:
        model = AutoModelForCausalLM.from_pretrained(model_path, **kwargs)
    return model, tok, cfg


def apply_template_safe(tok, messages: list[dict], add_generation_prompt: bool) -> str:
    try:
        return tok.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=add_generation_prompt, enable_thinking=False
        )
    except TypeError:
        return tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=add_generation_prompt)


def clean_decoded_response(tok, gen_ids) -> str:
    raw = tok.decode(gen_ids, skip_special_tokens=False)
    if "</think>" in raw:
        raw = raw.split("</think>")[-1]
    for stop_tok in ("<|im_end|>", "<|endoftext|>", "</s>", "<|eot_id|>", "<end_of_turn>"):
        raw = raw.replace(stop_tok, "")
    return raw.strip()


def build_supervised_tokens(tok, messages: list[dict], max_seq_len: int):
    """Mask prompt tokens to -100 so SiDoRA trains purely on assistant completion tokens."""
    full_txt = apply_template_safe(tok, messages, add_generation_prompt=False)
    prompt_msgs = [m for m in messages[:-1]]
    prompt_txt = apply_template_safe(tok, prompt_msgs, add_generation_prompt=True)

    full_ids = tok(full_txt, return_tensors="pt", truncation=True, max_length=max_seq_len)["input_ids"]
    prompt_ids = tok(prompt_txt, return_tensors="pt", truncation=True, max_length=max_seq_len)["input_ids"]

    labels = full_ids.clone()
    p_len = prompt_ids.shape[1]
    if p_len >= full_ids.shape[1] or not full_ids[:, :p_len].equal(prompt_ids):
        raise ValueError("assistant completion truncated or chat template prefix mismatch")
    labels[:, :p_len] = -100
    return full_ids, labels


def train_and_eval_gpu(args: argparse.Namespace) -> int:
    # Pure preflight BEFORE any GPU/model load: strict budget, explicit
    # eligibility, non-empty data, and no train/unseen overlap per pack.
    # Any ineligible or over-budget pack aborts the whole run untouched.
    root = _resolve_root(getattr(args, "root", ""))
    corpus_dir = _resolve_corpus_dir(getattr(args, "corpus_dir", ""))
    try:
        validate_epochs_min_steps(args.epochs, args.min_steps, 0)
    except (AttributeError, ValueError) as exc:
        print(f"[SiDoRA] error: {_sanitize_message(str(exc))}", file=sys.stderr, flush=True)
        return 2
    slugs = resolve_slugs(root, args.slugs)
    preflight = preflight_packs(root, corpus_dir, slugs, args.epochs, args.min_steps)
    rejected = [p for p in preflight if not p["ok"]]
    for entry in preflight:
        for reason in entry["reasons"]:
            print(f"[SiDoRA] preflight reject {entry['slug']}: {_sanitize_message(reason)}", flush=True)
    if rejected:
        print(
            f"[SiDoRA] error: preflight rejected {len(rejected)} pack(s); no GPU training started",
            file=sys.stderr,
            flush=True,
        )
        return 2
    if args.resume:
        for entry in preflight:
            path = root / "sidora" / "adapters" / entry["slug"] / args.base_model / "EVAL-1V1-unseen.json"
            if path.exists():
                checked_receipt(root, path, plan_digest(args, entry))
    if args.preflight_only:
        for entry in preflight:
            print(f"SIDORA_PLAN model={args.base_model} slug={entry['slug']} "
                  f"train={entry['train_rows']} tasks={entry['unseen_tasks']} "
                  f"arms={','.join(ARM_NAMES)} sha256={plan_digest(args, entry)}")
        return 0
    try:
        import torch
    except ImportError as exc:
        print(
            "[SiDoRA] error: missing required dependency: torch "
            "(install the GPU training stack, or use --scoreboard-only on CPU)",
            file=sys.stderr,
            flush=True,
        )
        return 2
    try:
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    except ImportError as exc:
        print(
            "[SiDoRA] error: missing required dependency: peft "
            "(install the GPU training stack, or use --scoreboard-only on CPU)",
            file=sys.stderr,
            flush=True,
        )
        return 2
    oracle = _require_incodafab()

    if not torch.cuda.is_available():
        print(
            "[SiDoRA] error: CUDA GPU required for SiDoRA training; use --scoreboard-only on CPU.",
            file=sys.stderr,
            flush=True,
        )
        return 2

    gpu_name = _sanitize_message(torch.cuda.get_device_name(0))
    free_gb, tot_gb = [round(x / 1e9, 2) for x in torch.cuda.mem_get_info()]
    print(
        f"[SiDoRA] GPU={gpu_name} free={free_gb}/{tot_gb}GB base={args.base_model} "
        f"model={_display_token(args.model_path)} rank={args.rank} epochs={args.epochs} dora={args.use_dora}",
        flush=True,
    )

    base_model, tok, cfg = load_base_model(args.model_path, use_4bit=not args.no_4bit)
    if getattr(base_model, "is_loaded_in_4bit", False) or getattr(base_model, "is_loaded_in_8bit", False):
        base_model = prepare_model_for_kbit_training(base_model, use_gradient_checkpointing=True)
    elif hasattr(base_model, "gradient_checkpointing_enable"):
        base_model.gradient_checkpointing_enable()

    # Freeze base parameters explicitly
    for p in base_model.parameters():
        p.requires_grad = False

    # Explicit seeded determinism: this controls adapter init/dropout RNG
    # and the stdlib RNG. Training rows intentionally stay in corpus file
    # order (no shuffle) and generation stays greedy, so the seed is the
    # only randomness source and it is fully pinned by this call.
    apply_seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    root = _resolve_root(getattr(args, "root", ""))
    corpus_dir = _resolve_corpus_dir(getattr(args, "corpus_dir", ""))
    print(f"[SiDoRA] Loaded {args.base_model} ({getattr(cfg, 'model_type', '?')}). Target slugs: {len(slugs)}", flush=True)

    for idx, slug in enumerate(slugs, 1):
        out_dir = root / "sidora" / "adapters" / slug / args.base_model
        rec_path = out_dir / "EVAL-1V1-unseen.json"
        entry = preflight[idx - 1]
        plan_hash = plan_digest(args, entry)
        if args.resume and rec_path.exists():
            checked_receipt(root, rec_path, plan_hash)
            print(f"[SiDoRA] [{idx}/{len(slugs)}] resume-skip {slug} (plan verified)", flush=True)
            continue

        train_path = corpus_dir / f"{slug}.train.jsonl"
        unseen_path = root / slug / "bench" / "unseen.jsonl"
        unseen_tasks = load_jsonl_rows(unseen_path)
        train_rows = load_jsonl_rows(train_path)
        if (rows_sha256(train_rows) != entry["train_sha256"] or
                rows_sha256(unseen_tasks) != entry["unseen_sha256"]):
            raise ValueError(f"inputs changed after preflight for {slug}")
        # Fresh adapter per pack from the frozen base; never carried over.
        apply_seed(args.seed)
        torch.manual_seed(args.seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(args.seed)
        arm_plan = build_arm_plan(slug, args.seed)
        pack_instruction = pack_instructions(root / slug, entry["manifest"])

        def generate_one(model, prompt: str, with_pack: bool = False) -> str:
            msgs = arm_messages(slug, prompt, pack_instruction if with_pack else "")
            text = apply_template_safe(tok, msgs, add_generation_prompt=True)
            inputs = tok(text, return_tensors="pt").to(model.device)
            with torch.no_grad():
                out = model.generate(
                    **inputs,
                    max_new_tokens=args.max_new_tokens,
                    do_sample=False,
                    pad_token_id=tok.eos_token_id,
                )
            gen = out[0][inputs["input_ids"].shape[1] :]
            return clean_decoded_response(tok, gen)

        def run_arm(model, with_pack: bool):
            passed = 0
            details = []
            model.eval()
            for task in unseen_tasks:
                resp = generate_one(model, task["prompt"], with_pack=with_pack)
                ok, detail = score_response(oracle, task, resp)
                passed += int(ok)
                details.append({"id": task["id"], "passed": bool(ok), "detail": detail, "response": resp})
            return {"passed": passed, "details": details}

        # Arm 1: base with NO adapter and NO pack instructions.
        print(f"[SiDoRA] [{idx}/{len(slugs)}] {slug} arm=base adapter=off pack=off", flush=True)
        arm_results = {"base": run_arm(base_model, with_pack=False)}

        # Train one fresh SiDoRA adapter for this pack only.
        decomp = "dora" if args.use_dora else "lora"
        try:
            lcfg = LoraConfig(
                r=args.rank,
                lora_alpha=args.rank * 2,
                target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
                lora_dropout=0.05,
                bias="none",
                task_type="CAUSAL_LM",
                use_dora=args.use_dora,
            )
            peft_model = get_peft_model(base_model, lcfg)
        except Exception as dora_err:
            print(f"[SiDoRA] DoRA unavailable on {args.base_model} ({dora_err}); falling back to LoRA", flush=True)
            decomp = "lora"
            lcfg = LoraConfig(
                r=args.rank,
                lora_alpha=args.rank * 2,
                target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
                lora_dropout=0.05,
                bias="none",
                task_type="CAUSAL_LM",
                use_dora=False,
            )
            peft_model = get_peft_model(base_model, lcfg)

        trainable_params = [p for p in peft_model.parameters() if p.requires_grad]
        opt = torch.optim.AdamW(trainable_params, lr=args.lr, weight_decay=0.01)
        peft_model.train()
        if hasattr(peft_model.config, "use_cache"):
            peft_model.config.use_cache = False
        last_loss = 0.0
        steps_done = 0
        for _ep in range(args.epochs):
            ep_loss = 0.0
            for row in train_rows:
                input_ids, labels = build_supervised_tokens(tok, row["messages"], args.max_seq_len)
                input_ids = input_ids.to(peft_model.device)
                labels = labels.to(peft_model.device)
                out = peft_model(input_ids=input_ids, labels=labels)
                loss = out.loss
                if not torch.isfinite(loss).item():
                    raise ValueError(f"nonfinite training loss for {slug}")
                loss.backward()
                torch.nn.utils.clip_grad_norm_(trainable_params, 1.0)
                opt.step()
                opt.zero_grad()
                lv = float(loss.detach().cpu().item())
                ep_loss += lv
                last_loss = lv
                steps_done += 1
            mean_ep_loss = ep_loss / max(1, len(train_rows))
            if steps_done >= 20 and mean_ep_loss < 0.08:
                break
        peft_model.eval()
        if hasattr(peft_model.config, "use_cache"):
            peft_model.config.use_cache = True

        # Arms 2 and 3: same adapted model, differing only in pack
        # instructions. Identical unseen tasks and seed for every arm.
        print(f"[SiDoRA] [{idx}/{len(slugs)}] {slug} arm=adapted adapter=on pack=off", flush=True)
        arm_results["adapted"] = run_arm(peft_model, with_pack=False)
        print(f"[SiDoRA] [{idx}/{len(slugs)}] {slug} arm=adapted_pack adapter=on pack=on", flush=True)
        arm_results["adapted_pack"] = run_arm(peft_model, with_pack=True)

        out_dir.mkdir(parents=True, exist_ok=True)
        peft_model.save_pretrained(str(out_dir))
        receipt = make_receipt(
            slug=slug, base_model=args.base_model, model_path=args.model_path,
            decomposition=decomp, rank=args.rank, seed=args.seed,
            epochs=args.epochs, min_steps=args.min_steps, lr=args.lr,
            train_rows=train_rows, unseen_tasks=unseen_tasks, arm_results=arm_results,
            pack_sha256=entry["manifest"]["byte0_sha256"], plan_sha256=plan_hash,
            final_loss=last_loss, steps_done=steps_done, gpu=gpu_name,
        )
        _write_json_sorted(rec_path, receipt)
        print(
            f"[SiDoRA] [{idx}/{len(slugs)}] {slug} ({args.base_model}/{decomp}): "
            f"base={receipt['base_pass']} adapted={receipt['adapted_pass']} "
            f"adapted_pack={receipt['adapted_pack_pass']} arms={[a['arm'] for a in arm_plan]} loss={last_loss:.3f}",
            flush=True,
        )

        # Unload this pack adapter; next pack starts from the frozen base.
        base_model = peft_model.unload()
        del peft_model, opt
        torch.cuda.empty_cache()

    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--corpus-dir", default=str(DEFAULT_CORPUS_DIR))
    ap.add_argument("--base-model", choices=["ink2mini", "cpm5-15"], default="cpm5-15")
    ap.add_argument("--model-path", default="openbmb/MiniCPM5-15B-A2.5B")
    ap.add_argument("--slugs", default="all")
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--epochs", type=int, default=DEFAULT_EPOCHS)
    ap.add_argument("--min-steps", type=int, default=DEFAULT_MIN_STEPS)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--max-seq-len", type=int, default=4096)
    ap.add_argument("--max-new-tokens", type=int, default=4096)
    ap.add_argument("--use-dora", action="store_true", default=True)
    ap.add_argument("--no-dora", dest="use_dora", action="store_false")
    ap.add_argument("--no-4bit", action="store_true", default=False)
    ap.add_argument("--resume", action="store_true", default=False)
    ap.add_argument("--rescore-local", action="store_true", default=False)
    modes = ap.add_mutually_exclusive_group()
    modes.add_argument("--scoreboard-only", action="store_true")
    modes.add_argument("--preflight-only", action="store_true",
                       help="Validate the requested plans and print hashes without GPU access or writes.")
    ap.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=(
            "Deterministic seed for adapter init/dropout and stdlib RNG "
            "(default: 0). Ordering is sorted/corpus-order and generation "
            "is greedy, so the seed is the only randomness source."
        ),
    )
    args = ap.parse_args()

    try:
        validate_args(args)
    except (TypeError, ValueError) as exc:
        ap.error(_sanitize_message(str(exc)))

    # Normalize resolved paths back into args (no schema change) so every
    # downstream consumer uses the same script-anchored defaults, and
    # seed once at startup (GPU path re-seeds right before training).
    args.root = str(_resolve_root(getattr(args, "root", "")))
    args.corpus_dir = str(_resolve_corpus_dir(getattr(args, "corpus_dir", "")))
    try:
        apply_seed(args.seed)
    except ValueError as exc:
        ap.error(_sanitize_message(str(exc)))

    if not args.scoreboard_only:
        try:
            rc = train_and_eval_gpu(args)
        except (OSError, ValueError) as exc:
            ap.error(_sanitize_message(str(exc)))
        if args.preflight_only or rc != 0:
            return rc

    root = _resolve_root(getattr(args, "root", ""))
    try:
        if args.rescore_local:
            upd = rescore_saved_receipts(root)
            print(f"SIDORA_RESCORED_LOCAL updated={upd}", flush=True)
        matrix = load_ember_baseline_matrix(root)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        ap.error(_sanitize_message(str(exc)))
    out = {
        "schema": "mogos.sidora-vs-incoda-scoreboard/1",
        "seed": args.seed,
        "epochs": args.epochs,
        "min_steps": args.min_steps,
        "total_packs": len(matrix),
        "matrix": matrix,
    }
    # Atomic SHA-256 receipt digest over the scoreboard content.
    out["scoreboard_sha256"] = sha256_hex(
        json.dumps(out, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    out_path = root / "sidora" / "SCOREBOARD-1V1.json"
    _write_json_sorted(out_path, out)
    print(f"SIDORA_SCOREBOARD_WRITTEN packs={len(matrix)} path={_display_token(str(out_path))}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
