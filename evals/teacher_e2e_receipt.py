#!/usr/bin/env python3
"""Fail-closed end-to-end receipt for the teacher distillation pipeline.

This CLI chains the existing pipeline stages exactly as exposed in
code, on a caller supplied corpus root and work directory (tests use
a hermetic temporary fixture and never touch real corpus files):

1. build: ``sidora/build_teacher_corpus_v2.py``
   (``build_corpus`` + ``render_jsonl`` + ``compute_trajectory_hash``)
2. gate: ``evals/teacher_corpus_gate.py``
   (``evaluate_corpus``, verdict from its report)
3. oracle grader: ``evals/teacher_oracle_grader.py``
   (``evaluate_paths`` with strict semantics)
4. export: ``sidora/export_teacher_sft.py``
   (``discover_unseen_under_root`` + ``export_teacher_sft``)

Each stage is verified before the next one runs: build rows are
hash-rechecked and order-checked, the gate and grader reports must
be ok, and the export manifest SHA-256 and count arithmetic must
match the bytes on disk.  The chain is fail closed: the first
failing stage stops the chain, every later stage is recorded as
failed with a skipped detail, and the overall verdict is ``fail``
with a nonzero exit code.  A missing stage script is a stage
failure, never a crash and never a silent pass.

The receipt is one deterministic JSON object: sorted keys, pipeline
stage order, sorted pack slugs, stage hashes over canonical JSON
summaries, and a self ``receipt_hash`` over the receipt without
that key.  It carries no timestamps and no absolute paths (basenames
only), so two runs over identical inputs in different work
directories produce byte-identical receipts.

Exit codes: 0 when every stage passes (verdict ``pass``), 1 when
any stage fails (verdict ``fail``, receipt still written when the
receipt path is writable), 2 on CLI misuse or when the receipt
itself cannot be written.  Stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import pathlib
import sys
import tempfile

SCHEMA = "mogos.teacher-e2e-receipt/1"

STAGE_BUILD = "build"
STAGE_GATE = "gate"
STAGE_GRADER = "oracle_grader"
STAGE_EXPORT = "export_sft"
STAGE_ORDER = (STAGE_BUILD, STAGE_GATE, STAGE_GRADER, STAGE_EXPORT)

CORPUS_NAME = "teacher_corpus_v2.jsonl"
SFT_NAME = "teacher_sft.jsonl"
GATE_REPORT_NAME = "teacher_corpus_gate.json"
GRADER_REPORT_NAME = "teacher_oracle_grader.json"

DEFAULT_SEED = 0
DEFAULT_SFT_SEED = 42
DEFAULT_MIN_PASS_RATE = 0.9


def _repo_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


def default_scripts() -> dict:
    """Default stage script paths, derived from this file location."""
    root = _repo_root()
    return {
        STAGE_BUILD: root / "sidora" / "build_teacher_corpus_v2.py",
        STAGE_GATE: root / "evals" / "teacher_corpus_gate.py",
        STAGE_GRADER: root / "evals" / "teacher_oracle_grader.py",
        STAGE_EXPORT: root / "sidora" / "export_teacher_sft.py",
    }


def canonical_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def _stage_hash(summary: dict) -> str:
    """SHA-256 of the canonical JSON of one stage summary."""
    return sha256_text(canonical_json(summary))


def compute_receipt_hash(receipt: dict) -> str:
    """SHA-256 of the canonical receipt without ``receipt_hash``."""
    payload = {k: v for k, v in receipt.items() if k != "receipt_hash"}
    return sha256_text(canonical_json(payload))


def render_receipt(receipt: dict) -> str:
    """Serialize a receipt deterministically (sorted keys, LF end)."""
    return json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def _load_stage_module(path) -> object:
    """Load one stage module by path; raise ValueError if missing."""
    p = pathlib.Path(path)
    if not p.is_file():
        raise ValueError("missing_stage_script:" + p.name)
    module_name = "_teacher_e2e_" + "".join(c if c.isalnum() else "_" for c in p.stem)
    spec = importlib.util.spec_from_file_location(module_name, p)
    if spec is None or spec.loader is None:
        raise ValueError("missing_stage_script:" + p.name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _scrub(text: str, prefixes) -> str:
    cleaned = str(text)
    for prefix in sorted({str(p) for p in prefixes if p}, key=lambda s: (-len(s), s)):
        if len(prefix) >= 2:
            cleaned = cleaned.replace(prefix, ".")
    return cleaned


def _write_atomic(path: pathlib.Path, data: bytes) -> None:
    path = pathlib.Path(path)
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    if not parent.is_dir():
        raise ValueError("output parent must be a directory: " + parent.name)
    if path.exists() and not path.is_file():
        raise ValueError("output target exists and is not a file: " + path.name)
    tmp_path = parent / ("." + path.name + ".tmp")
    try:
        with tmp_path.open("wb") as fh:
            fh.write(data)
        tmp_path.replace(path)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _failed_stage(name: str, detail: str, counts=None, output_file=None, output_sha256=None) -> dict:
    counts = dict(counts or {})
    summary = {
        "detail": detail,
        "name": name,
        "output_file": output_file,
        "output_sha256": output_sha256,
        "record_counts": counts,
        "status": "fail",
    }
    return {
        "detail": detail,
        "exit_code": 1,
        "name": name,
        "output_file": output_file,
        "output_sha256": output_sha256,
        "record_counts": counts,
        "stage_hash": _stage_hash(summary),
        "status": "fail",
    }


def _passed_stage(name: str, counts: dict, output_file, output_sha256: str, detail: str = "ok") -> dict:
    counts = dict(counts)
    summary = {
        "detail": detail,
        "name": name,
        "output_file": output_file,
        "output_sha256": output_sha256,
        "record_counts": counts,
        "status": "pass",
    }
    return {
        "detail": detail,
        "exit_code": 0,
        "name": name,
        "output_file": output_file,
        "output_sha256": output_sha256,
        "record_counts": counts,
        "stage_hash": _stage_hash(summary),
        "status": "pass",
    }


def _skipped_stage(name: str) -> dict:
    return {
        "detail": "skipped_due_to_prior_failure",
        "exit_code": 1,
        "name": name,
        "output_file": None,
        "output_sha256": None,
        "record_counts": {},
        "stage_hash": None,
        "status": "fail",
    }


def _count_jsonl_rows(path: pathlib.Path) -> int:
    text = path.read_bytes().decode("utf-8")
    return sum(1 for line in text.splitlines() if line.strip())


def run_e2e_receipt(root, work_dir, *, seed: int = DEFAULT_SEED,
                    sft_seed: int = DEFAULT_SFT_SEED,
                    min_pass_rate: float = DEFAULT_MIN_PASS_RATE,
                    scripts=None, after_build=None) -> tuple:
    """Run the chained pipeline and return ``(receipt, exit_code)``.

    ``scripts`` may override any stage path by stage name (used to
    prove a missing stage fails closed).  ``after_build`` is an
    optional callable invoked with the corpus path after the build
    stage writes it and before the gate runs (used by tests to
    tamper with a record).  The receipt dict is complete, including
    its self ``receipt_hash``; no timestamps or absolute paths are
    included.
    """
    root_p = pathlib.Path(root)
    work_p = pathlib.Path(work_dir)
    script_map = default_scripts()
    if scripts:
        script_map.update(scripts)
    prefixes = (str(root_p), str(work_p), str(_repo_root()))

    stages: list[dict] = []
    record_counts: dict = {}
    packs: list[str] = []
    corpus_path = work_p / CORPUS_NAME
    sft_path = work_p / SFT_NAME
    corpus_sha256 = None
    sft_sha256 = None
    prior_failed = False

    def note_skipped_remaining(remaining):
        for stage_name in remaining:
            stages.append(_skipped_stage(stage_name))

    # ---- Stage 1: build -------------------------------------------------
    build_ok = False
    try:
        builder = _load_stage_module(script_map[STAGE_BUILD])
        trajectories, stats = builder.build_corpus(root_p, seed=seed)
        # Independent canonical-hash and order re-verification.
        ids = [row["trajectory_id"] for row in trajectories]
        if ids != sorted(ids):
            raise ValueError("build_rows_not_sorted_by_trajectory_id")
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate_trajectory_id")
        for row in trajectories:
            expected = builder.compute_trajectory_hash(row)
            if row.get("trajectory_hash") != expected:
                raise ValueError("trajectory_hash_mismatch")
        if not trajectories:
            raise ValueError("empty_corpus")
        data = builder.render_jsonl(trajectories)
        _write_atomic(corpus_path, data)
        corpus_sha256 = sha256_bytes(corpus_path.read_bytes())
        packs = sorted(stats.get("packs", []))
        counts = {
            "leaked_blocked": int(stats.get("leaked_blocked", 0)),
            "packs": len(packs),
            "trajectories": len(trajectories),
        }
        record_counts[STAGE_BUILD] = dict(counts)
        stages.append(_passed_stage(STAGE_BUILD, counts, CORPUS_NAME, corpus_sha256))
        build_ok = True
    except Exception as exc:  # fail closed: any build error fails the chain
        detail = _scrub(str(exc) or type(exc).__name__, prefixes)
        if not detail.startswith("missing_stage_script:"):
            detail = "build_failed:" + type(exc).__name__ + ":" + detail
        stages.append(_failed_stage(STAGE_BUILD, detail, output_file=CORPUS_NAME,
                                    output_sha256=corpus_sha256))
        prior_failed = True

    # Optional test hook: runs only on a successfully built corpus.
    if build_ok and after_build is not None:
        try:
            after_build(corpus_path)
        except Exception as exc:
            detail = "after_build_hook_failed:" + _scrub(str(exc) or type(exc).__name__, prefixes)
            stages.append(_failed_stage(STAGE_GATE, detail))
            note_skipped_remaining([STAGE_GRADER, STAGE_EXPORT])
            prior_failed = True
            build_ok = False

    # ---- Stage 2: corpus gate -------------------------------------------
    if not prior_failed:
        try:
            gate = _load_stage_module(script_map[STAGE_GATE])
            corpus_sha256 = sha256_bytes(corpus_path.read_bytes())
            report = gate.evaluate_corpus([corpus_path], min_pass_rate=min_pass_rate)
            _write_atomic(work_p / GATE_REPORT_NAME,
                          gate.render_report(report).encode("utf-8"))
            counts = dict(report.get("counts", {}))
            counts["total_rows"] = int(report.get("total_rows", 0))
            record_counts[STAGE_GATE] = dict(counts)
            if report.get("ok") is True and int(report.get("exit_code", 1)) == 0:
                stages.append(_passed_stage(STAGE_GATE, counts, CORPUS_NAME, corpus_sha256))
            else:
                stages.append(_failed_stage(STAGE_GATE, "gate_failed", counts,
                                            output_file=CORPUS_NAME,
                                            output_sha256=corpus_sha256))
                prior_failed = True
        except Exception as exc:
            detail = _scrub(str(exc) or type(exc).__name__, prefixes)
            stages.append(_failed_stage(STAGE_GATE, detail, output_file=CORPUS_NAME,
                                        output_sha256=corpus_sha256))
            prior_failed = True

    # ---- Stage 3: oracle grader ------------------------------------------
    if not prior_failed:
        try:
            grader = _load_stage_module(script_map[STAGE_GRADER])
            corpus_sha256 = sha256_bytes(corpus_path.read_bytes())
            report = grader.evaluate_paths([corpus_path], strict=True)
            _write_atomic(work_p / GRADER_REPORT_NAME,
                          grader.render_report(report).encode("utf-8"))
            counts = dict(report.get("counts", {}))
            record_counts[STAGE_GRADER] = dict(counts)
            if report.get("ok") is True:
                stages.append(_passed_stage(STAGE_GRADER, counts, CORPUS_NAME, corpus_sha256))
            else:
                stages.append(_failed_stage(STAGE_GRADER, "oracle_grader_failed", counts,
                                            output_file=CORPUS_NAME,
                                            output_sha256=corpus_sha256))
                prior_failed = True
        except Exception as exc:
            detail = _scrub(str(exc) or type(exc).__name__, prefixes)
            stages.append(_failed_stage(STAGE_GRADER, detail, output_file=CORPUS_NAME,
                                        output_sha256=corpus_sha256))
            prior_failed = True

    # ---- Stage 4: SFT export ---------------------------------------------
    if not prior_failed:
        try:
            exporter = _load_stage_module(script_map[STAGE_EXPORT])
            corpus_sha256 = sha256_bytes(corpus_path.read_bytes())
            unseen_paths = list(exporter.discover_unseen_under_root(root_p))
            manifest = exporter.export_teacher_sft(
                corpus_path, sft_path, unseen_paths, seed=sft_seed,
            )
            sft_bytes = sft_path.read_bytes()
            sft_sha256 = sha256_bytes(sft_bytes)
            counts = dict(manifest.get("counts", {}))
            if manifest.get("output_sha256") != sft_sha256:
                raise ValueError("sft_output_sha256_mismatch")
            arithmetic = (int(manifest["in"]) == int(manifest["dropped"])
                          + int(manifest["leaked"]) + int(manifest["deduped"])
                          + int(manifest["out"]))
            if not arithmetic:
                raise ValueError("sft_count_arithmetic_mismatch")
            if int(manifest["out"]) != _count_jsonl_rows(sft_path):
                raise ValueError("sft_row_count_mismatch")
            record_counts[STAGE_EXPORT] = dict(counts)
            stages.append(_passed_stage(STAGE_EXPORT, counts, SFT_NAME, sft_sha256))
        except Exception as exc:
            detail = _scrub(str(exc) or type(exc).__name__, prefixes)
            stages.append(_failed_stage(STAGE_EXPORT, detail, output_file=SFT_NAME,
                                        output_sha256=sft_sha256))
            prior_failed = True

    # Any stage not yet recorded (an earlier failure stopped the chain
    # before it) is a skipped failure, in pipeline order.
    recorded = {stage["name"] for stage in stages}
    for stage_name in STAGE_ORDER:
        if stage_name not in recorded:
            stages.append(_skipped_stage(stage_name))
    # Keep pipeline order regardless of the order failures appended.
    order_index = {name: index for index, name in enumerate(STAGE_ORDER)}
    stages.sort(key=lambda stage: order_index[stage["name"]])

    verdict = "fail" if prior_failed else "pass"
    exit_code = 1 if prior_failed else 0
    receipt = {
        "corpus_file": CORPUS_NAME,
        "corpus_sha256": corpus_sha256,
        "exit_code": exit_code,
        "min_pass_rate": float(min_pass_rate),
        "ok": exit_code == 0,
        "packs": packs,
        "record_counts": record_counts,
        "schema": SCHEMA,
        "seed": seed,
        "sft_file": SFT_NAME if sft_sha256 is not None else None,
        "sft_seed": sft_seed,
        "sft_sha256": sft_sha256,
        "stage_hashes": {stage["name"]: stage["stage_hash"] for stage in stages},
        "stages": stages,
        "verdict": verdict,
    }
    receipt["receipt_hash"] = compute_receipt_hash(receipt)
    return receipt, exit_code


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-closed end-to-end receipt for the teacher pipeline."
    )
    parser.add_argument("--root", default=str(_repo_root()), metavar="PATH",
                        help="Corpus root containing pack manifests (default: repo root).")
    parser.add_argument("--work-dir", default=None, metavar="PATH",
                        help="Directory for intermediate artifacts (default: fresh temp dir).")
    parser.add_argument("--out", "--receipt", dest="out", default=None, metavar="PATH",
                        help="Write the receipt JSON here instead of stdout.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED,
                        help="Builder seed (default: %(default)s).")
    parser.add_argument("--sft-seed", type=int, default=DEFAULT_SFT_SEED,
                        help="SFT export seed (default: %(default)s).")
    parser.add_argument("--min-pass-rate", type=float, default=DEFAULT_MIN_PASS_RATE,
                        help="Gate minimum pass rate (default: %(default)s).")
    parser.add_argument("--build-script", default=None, metavar="PATH",
                        help="Override the build stage script path.")
    parser.add_argument("--gate-script", default=None, metavar="PATH",
                        help="Override the gate stage script path.")
    parser.add_argument("--grader-script", default=None, metavar="PATH",
                        help="Override the oracle grader stage script path.")
    parser.add_argument("--export-script", default=None, metavar="PATH",
                        help="Override the SFT export stage script path.")
    args = parser.parse_args(argv)

    if not (0.0 <= args.min_pass_rate <= 1.0):
        parser.error("--min-pass-rate must be between 0.0 and 1.0")

    out_path = pathlib.Path(args.out) if args.out else None
    if out_path is not None and out_path.exists() and out_path.is_dir():
        print("cannot write receipt to " + out_path.name + ": path is a directory",
              file=sys.stderr)
        return 2

    scripts = {}
    if args.build_script:
        scripts[STAGE_BUILD] = pathlib.Path(args.build_script)
    if args.gate_script:
        scripts[STAGE_GATE] = pathlib.Path(args.gate_script)
    if args.grader_script:
        scripts[STAGE_GRADER] = pathlib.Path(args.grader_script)
    if args.export_script:
        scripts[STAGE_EXPORT] = pathlib.Path(args.export_script)

    if args.work_dir:
        work_dir = pathlib.Path(args.work_dir)
        if work_dir.exists() and not work_dir.is_dir():
            print("work dir exists and is not a directory: " + work_dir.name,
                  file=sys.stderr)
            return 2
        try:
            work_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            print("cannot create work dir " + work_dir.name + ": "
                  + (exc.strerror or "I/O error"), file=sys.stderr)
            return 2
        receipt, exit_code = run_e2e_receipt(
            pathlib.Path(args.root), work_dir, seed=args.seed,
            sft_seed=args.sft_seed, min_pass_rate=args.min_pass_rate,
            scripts=scripts,
        )
    else:
        with tempfile.TemporaryDirectory(prefix="teacher_e2e_") as td:
            receipt, exit_code = run_e2e_receipt(
                pathlib.Path(args.root), pathlib.Path(td), seed=args.seed,
                sft_seed=args.sft_seed, min_pass_rate=args.min_pass_rate,
                scripts=scripts,
            )

    text = render_receipt(receipt)
    if out_path is not None:
        try:
            _write_atomic(out_path, text.encode("utf-8"))
        except (OSError, ValueError) as exc:
            supplied = _scrub(str(exc), (str(_repo_root()),))
            print("cannot write receipt to " + out_path.name + ": " + supplied,
                  file=sys.stderr)
            return 2
        counts = receipt["record_counts"]
        build_counts = counts.get(STAGE_BUILD, {})
        export_counts = counts.get(STAGE_EXPORT, {})
        print("TEACHER_E2E_RECEIPT verdict=" + receipt["verdict"]
              + " trajectories=" + str(build_counts.get("trajectories", 0))
              + " sft_out=" + str(export_counts.get("out", 0))
              + " receipt_hash=" + receipt["receipt_hash"])
    else:
        sys.stdout.write(text)
    return int(exit_code)


if __name__ == "__main__":
    sys.exit(main())
