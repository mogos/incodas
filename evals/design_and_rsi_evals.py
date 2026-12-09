#!/usr/bin/env python3
"""MOGOS Design Evals (mogos.design-eval/1) + RSI Evals (mogos.rsi-eval/1).

Zero-mock deterministic evaluation harness:
  1. Design Evals: scores live product HTML surfaces + Design InCoDas against 11 mechanical
     anti-slop, hierarchy, thermal motion, accessibility, and star-unified-design-guard gates.
  2. RSI Evals: measures true recursive self-improvement (unseen lift, anti-overfit gap,
     non-ceiling discrimination, 3-way GraderFab discrimination, and R-08 MogFarm acceptance)
     across IncodaFab, GraderFab, and MogFarm.

Determinism and failure contract (stdlib only):
  - Pack, grader, and surface iteration is explicitly sorted or fixed-order;
    the CLI seeds the stdlib RNG from --seed (default 0) before evaluating.
  - The receipt "ts" field never reads the wall clock by default: it is the
    fixed epoch 1970-01-01T00:00:00+00:00, overridable only by an explicit
    --generated-at ISO 8601 value or a valid integer SOURCE_DATE_EPOCH
    environment variable (sidora convention). Repeat CLI runs on identical
    inputs therefore produce byte-identical receipts and stdout.
  - No absolute host paths are written to receipts or stdout: surface paths
    and error messages are shown repo-relative (or cwd-relative, else the
    basename) via _safe_display, and guard output is scrubbed of known
    local prefixes. Host-dependent GraderFab/MogFarm/universe inputs can be
    redirected hermetically with MOGOS_GRADERFAB_DIR, MOGOS_MOGFARM_LEDGER,
    and MOGOS_UNIVERSE_ROOT; unset (or blank) means the built-in defaults.
  - eval_html_surface fails fast with a named FileNotFoundError/ValueError
    for a missing, unreadable, or undecodable explicit HTML input.
  - eval_rsi_factories treats a missing incodas root as an empty (zeroed)
    universe and missing per-pack receipts as unknown lifts (None), which
    preserves the candidate-pack contract. Malformed manifests, malformed
    or non-object receipts, non-numeric/non-finite lifts, and malformed
    GraderFab/MogFarm records instead fail fast naming the offending path.
  - The CLI fails fast (argparse exit 2) when --incodas-root is missing or
    not a directory, when --out names an existing directory, or when
    --generated-at / SOURCE_DATE_EPOCH is invalid. The receipt payload is
    fully rendered before the output directory is created and is written
    via a temporary file plus atomic replace (indent=2, sort_keys=True,
    trailing newline), so failures leave no partial output behind.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import random
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _env_path(variable: str, default: pathlib.Path) -> pathlib.Path:
    raw = os.environ.get(variable, "").strip()
    if raw:
        return pathlib.Path(raw).expanduser()
    return default


_DEFAULT_UNIVERSE_ROOT = pathlib.Path("/data/.worktrees/universe-wo-mogos-01721-r3-main-full")
UNIVERSE_ROOT = _env_path("MOGOS_UNIVERSE_ROOT", _DEFAULT_UNIVERSE_ROOT)
DESIGN_GUARD = UNIVERSE_ROOT / "11-COLLECTIVE/collective-shell/immune/fences/star-unified-design-guard.sh"
DEFAULT_GRADERFAB_DIR = pathlib.Path("/data/tmp/emberfab/factories/v2-03-graderfab/verified")
DEFAULT_MOGFARM_LEDGER = pathlib.Path("/data/tmp/emberfab/mogfarm/MOG_LEDGER.jsonl")
DEFAULT_SEED = 0
GUARD_TIMEOUT_SECONDS = 30
_FIXED_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc).isoformat()


def _safe_display(path: pathlib.Path) -> str:
    """Return a repo-relative or cwd-relative display path, else basename.

    Mirrors sidora _safe_display so receipts and errors never leak the
    host workspace (or tempdir) absolute prefix.
    """
    p = pathlib.Path(path)
    try:
        resolved = p.resolve()
    except OSError:
        return p.name
    for base in (ROOT, pathlib.Path.cwd().resolve()):
        try:
            return resolved.relative_to(base).as_posix()
        except ValueError:
            continue
    return p.name


def _scrub_private_paths(text: str) -> str:
    """Replace known local absolute prefixes in external output with '.'.

    Longest-first with a lexical tie-breaker for determinism. Scrubbed
    prefixes: repo root, home, cwd, universe root, graderfab dir, and
    mogfarm ledger parent.
    """
    candidates = []
    for cand in (
        str(ROOT),
        str(pathlib.Path.home()),
        str(pathlib.Path.cwd()),
        str(UNIVERSE_ROOT),
        str(DEFAULT_GRADERFAB_DIR),
        str(DEFAULT_MOGFARM_LEDGER.parent),
    ):
        if cand and cand != "/" and cand not in candidates:
            candidates.append(cand)
    cleaned = text
    for prefix in sorted(set(candidates), key=lambda p: (-len(p), p)):
        if len(prefix) < 2:
            continue
        cleaned = cleaned.replace(prefix, ".")
    return cleaned


def _resolve_generated_at(explicit: str | None) -> str:
    """Resolve receipt ts deterministically (sidora convention).

    Precedence: explicit --generated-at, then SOURCE_DATE_EPOCH, then the
    fixed epoch. Rejects naive handling drift: accepts a trailing Z,
    assumes UTC when naive, and normalizes offsets to UTC.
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


def _atomic_write_text(path: pathlib.Path, text: str) -> None:
    """Write text via a temp file in the same directory plus atomic replace.

    The caller creates the parent directory first; on failure the temp
    file is removed and any pre-existing target is left untouched.
    """
    path = pathlib.Path(path)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _load_json_object(path: pathlib.Path, description: str) -> dict:
    """Load a JSON file that must contain one object; fail naming the path."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"{description}: cannot read {_safe_display(path)}: {exc.strerror or 'I/O error'}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{description}: {_safe_display(path)} is not valid UTF-8: {exc.reason}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{description}: malformed JSON in {_safe_display(path)}: {exc.msg} (line {exc.lineno} column {exc.colno})") from exc
    if not isinstance(data, dict):
        raise ValueError(
            f"{description}: {_safe_display(path)} must contain a JSON object, "
            f"got {type(data).__name__}"
        )
    return data


def _optional_finite_lift(value: object, path: pathlib.Path, field: str):
    """Return a lift unchanged when absent, else require a finite number."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(
            f"{_safe_display(path)}: field {field!r} must be a finite number or null, "
            f"got {value!r}"
        )
    if not math.isfinite(float(value)):
        raise ValueError(f"{_safe_display(path)}: field {field!r} must be finite, got {value!r}")
    return value


def eval_html_surface(name: str, html_path: pathlib.Path) -> dict:
    html_path = pathlib.Path(html_path)
    if not html_path.exists():
        raise FileNotFoundError(
            f"eval_html_surface: missing HTML surface {name!r} at {_safe_display(html_path)}"
        )
    if not html_path.is_file():
        raise ValueError(
            f"eval_html_surface: surface {name!r} at {_safe_display(html_path)} is not a file"
        )
    try:
        txt = html_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"eval_html_surface: cannot read surface {name!r} at {_safe_display(html_path)}: not valid UTF-8: {exc.reason}"
        ) from exc
    except OSError as exc:
        raise ValueError(
            f"eval_html_surface: cannot read surface {name!r} at {_safe_display(html_path)}: {exc.strerror or 'I/O error'}"
        ) from exc
    low = txt.lower()
    checks: list[dict] = []

    def add(code: str, label: str, passed: bool, detail: str = ""):
        checks.append({"code": code, "label": label, "passed": bool(passed), "detail": detail})

    add("D01", "Dual-polarity Volcanic Graphite / Mineral Daylight tokens",
        'data-theme="dark"' in low and 'data-theme="light"' in low and "#0b0c10" in low and "#f8fafc" in low)
    add("D02", "Zero banned slop colors (#000000, muddy brown, mogosflame)",
        "#000000" not in low and "mogosflame" not in low and "#1d1814" not in low and "#251f1a" not in low)
    add("D03", "Editorial typography (Plaza/Instrument Sans, zero monospace/Inter)",
        "instrument sans" in low and "monospace" not in low and "space grotesk" not in low and '"inter"' not in low)
    primary_ctas = len(re.findall(r'class="[^"]*\bbtn-primary\b', txt))
    add("D04", "Single primary CTA budget (S2: <= 1 .btn-primary in document)",
        primary_ctas <= 1, f"found={primary_ctas}")
    add("D05", "Zero native chrome (<select>, title=, window.confirm, alert)",
        "<select" not in low and " title=" not in low and "window.confirm(" not in low and "alert(" not in low)
    add("D06", "Zero 3-card equal grid cliché and zero border-left accent rails",
        "repeat(3, 1fr)" not in low and "border-left: 3px" not in low)
    add("D07", "Thermal/GPU motion & viewport hygiene (prefers-reduced-motion, 100dvh)",
        "prefers-reduced-motion" in low and "100dvh" in low)
    add("D08", "Accessibility & keyboard paths (skip-link, tablist, focus-visible, 44px touch)",
        "skip-link" in low and 'role="tablist"' in low and "focus-visible" in low and "44px" in low)
    add("D09", "Copy hygiene (zero U+2014 em dashes, zero Lorem/Acme)",
        "\u2014" not in txt and "lorem ipsum" not in low and "acme corp" not in low)
    add("D10", "Figure-first presence (<svg> or <canvas> artifact)",
        "<svg" in low or "<canvas" in low)

    guard_rc = -1
    guard_out = ""
    if DESIGN_GUARD.exists():
        try:
            p = subprocess.run(
                ["bash", str(DESIGN_GUARD), "--file", str(html_path)],
                capture_output=True, text=True, timeout=GUARD_TIMEOUT_SECONDS,
            )
            guard_rc = p.returncode
            guard_out = _scrub_private_paths((p.stdout + p.stderr).strip())[:200]
        except subprocess.TimeoutExpired:
            guard_rc = -1
            guard_out = f"timeout after {GUARD_TIMEOUT_SECONDS}s"
        except OSError as exc:
            guard_rc = -1
            guard_out = _scrub_private_paths(f"cannot run guard: {exc.strerror or 'I/O error'}")[:200]
    add("D11", "Canonical star-unified-design-guard.sh exit 0", guard_rc == 0, f"rc={guard_rc} {guard_out}")

    passed = sum(1 for c in checks if c["passed"])
    score_10 = round((passed / len(checks)) * 10.0, 2)
    return {
        "surface": name,
        "path": _safe_display(html_path),
        "passed_checks": passed,
        "total_checks": len(checks),
        "score_10": score_10,
        "verdict": "PASS" if passed == len(checks) else "NEEDS_FIX",
        "checks": checks,
    }


def eval_rsi_factories(incodas_root: pathlib.Path) -> dict:
    incodas_root = pathlib.Path(incodas_root)
    if incodas_root.exists() and not incodas_root.is_dir():
        raise ValueError(f"eval_rsi_factories: incodas root {_safe_display(incodas_root)} is not a directory")

    # 1. IncodaFab RSI audit. Sorted glob plus an explicit slug sort make
    # row order independent of filesystem creation/iteration order.
    incoda_rows = []
    verified_count = 0
    overfit_flags = 0
    ceiling_flags = 0
    unseen_lifts = []
    for mpath in sorted(incodas_root.glob("*/manifest.json")):
        pdir = mpath.parent
        slug = pdir.name
        m = _load_json_object(mpath, "pack manifest")
        dev_p = pdir / "EVAL-RECEIPT-dev.json"
        uns_p = pdir / "EVAL-RECEIPT-unseen.json"
        dev_d = _load_json_object(dev_p, "dev eval receipt") if dev_p.exists() else {}
        uns_d = _load_json_object(uns_p, "unseen eval receipt") if uns_p.exists() else {}
        dev_lift = _optional_finite_lift(dev_d.get("lift_pp"), dev_p, "lift_pp")
        uns_lift = _optional_finite_lift(uns_d.get("lift_pp"), uns_p, "lift_pp")
        ceiling = bool(uns_d.get("ceiling_non_discriminating")) or bool(dev_d.get("ceiling_non_discriminating"))
        overfit = (dev_lift is not None and uns_lift is not None and (uns_lift - dev_lift) < -15.0)
        if m.get("status") == "verified":
            verified_count += 1
        if ceiling:
            ceiling_flags += 1
        if overfit:
            overfit_flags += 1
        if uns_lift is not None:
            unseen_lifts.append(float(uns_lift))
        incoda_rows.append(
            {
                "slug": slug,
                "status": m.get("status"),
                "dev_lift_pp": dev_lift,
                "unseen_lift_pp": uns_lift,
                "ceiling": ceiling,
                "overfit_flag": overfit,
            }
        )
    incoda_rows.sort(key=lambda row: row["slug"])

    # 2. GraderFab RSI audit. A missing host directory is an empty audit;
    # a malformed grader file present on disk fails fast by name.
    gfab_dir = _env_path("MOGOS_GRADERFAB_DIR", DEFAULT_GRADERFAB_DIR)
    gfab_total = 0
    gfab_discriminating = 0
    gfab_upgraded_v2plus = 0
    if gfab_dir.exists():
        for jf in sorted(gfab_dir.glob("*.json")):
            d = _load_json_object(jf, "graderfab record")
            gfab_total += 1
            if d.get("rc_ref") == 0 and d.get("rc_b1", 0) != 0 and d.get("rc_b2", 0) != 0:
                gfab_discriminating += 1
            version = d.get("version", 1)
            if isinstance(version, bool):
                raise ValueError(f"graderfab record: {_safe_display(jf)}: field 'version' must be an integer, got {version!r}")
            try:
                version_int = int(version)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"graderfab record: {_safe_display(jf)}: field 'version' must be an integer, got {version!r}"
                ) from exc
            if version_int >= 2:
                gfab_upgraded_v2plus += 1

    # 3. MogFarm R-08 RSI audit. Records are consumed in ledger order;
    # a malformed line fails fast with its 1-based line number.
    mog_ledger = _env_path("MOGOS_MOGFARM_LEDGER", DEFAULT_MOGFARM_LEDGER)
    mog_total = 0
    mog_super_verified = 0
    if mog_ledger.exists():
        if not mog_ledger.is_file():
            raise ValueError(f"mogfarm ledger: {_safe_display(mog_ledger)} is not a file")
        try:
            ledger_lines = mog_ledger.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError as exc:
            raise ValueError(f"mogfarm ledger: cannot read {_safe_display(mog_ledger)}: not valid UTF-8: {exc.reason}") from exc
        except OSError as exc:
            raise ValueError(f"mogfarm ledger: cannot read {_safe_display(mog_ledger)}: {exc.strerror or 'I/O error'}") from exc
        for line_no, line in enumerate(ledger_lines, start=1):
            if not line.strip():
                continue
            try:
                d = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"mogfarm ledger: malformed JSON at {_safe_display(mog_ledger)}:{line_no}: {exc.msg} (line {exc.lineno} column {exc.colno})"
                ) from exc
            if not isinstance(d, dict):
                raise ValueError(
                    f"mogfarm ledger: {_safe_display(mog_ledger)}:{line_no} must contain a JSON object, "
                    f"got {type(d).__name__}"
                )
            mog_total += 1
            if d.get("verdict") == "SUPER_VERIFIED_MOG" and d.get("oracle_rc") == 0 and not d.get("super_verify_reasons"):
                mog_super_verified += 1

    mean_unseen_lift = round(sum(unseen_lifts) / len(unseen_lifts), 2) if unseen_lifts else 0.0
    rsi_score = 0.0
    if verified_count >= 3:
        rsi_score += 3.0
    if overfit_flags == 0:
        rsi_score += 2.0
    if gfab_total > 0 and gfab_discriminating == gfab_total:
        rsi_score += 2.5
    if mog_total > 0 and mog_super_verified == mog_total:
        rsi_score += 2.5

    return {
        "schema": "mogos.rsi-eval/1",
        "rsi_score_10": round(rsi_score, 2),
        "incodafab": {
            "total_packs": len(incoda_rows),
            "verified_packs": verified_count,
            "evaluated_unseen_packs": len(unseen_lifts),
            "mean_unseen_lift_pp": mean_unseen_lift,
            "overfit_flags": overfit_flags,
            "ceiling_flags": ceiling_flags,
            "packs": incoda_rows,
        },
        "graderfab": {
            "verified_graders": gfab_total,
            "strict_3way_discriminating": gfab_discriminating,
            "v2_plus_hardened": gfab_upgraded_v2plus,
        },
        "mogfarm": {
            "total_mogs": mog_total,
            "super_verified_mogs": mog_super_verified,
            "r08_pass_rate_pct": round((mog_super_verified / mog_total) * 100.0, 2) if mog_total else 0.0,
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--incodas-root", default=str(ROOT))
    ap.add_argument("--out", default=str(ROOT / "evals" / "DESIGN-AND-RSI-EVAL-RECEIPT.json"))
    ap.add_argument(
        "--seed", type=int, default=DEFAULT_SEED,
        help="seed for the stdlib RNG (default: %(default)s); ordering is sorted regardless",
    )
    ap.add_argument(
        "--generated-at", default=None,
        help="ISO 8601 receipt ts. Defaults to SOURCE_DATE_EPOCH or the fixed epoch for byte-identical reruns.",
    )
    args = ap.parse_args()

    # The harness itself samples nothing; seeding pins any stdlib RNG
    # consumer downstream so repeat CLI runs stay deterministic.
    random.seed(args.seed)

    try:
        receipt_ts = _resolve_generated_at(args.generated_at)
    except ValueError as exc:
        ap.error(str(exc))

    incodas_root = pathlib.Path(args.incodas_root)
    if not incodas_root.exists():
        ap.error(f"--incodas-root does not exist: {_safe_display(incodas_root)}")
    if not incodas_root.is_dir():
        ap.error(f"--incodas-root is not a directory: {_safe_display(incodas_root)}")
    out_path = pathlib.Path(args.out)
    if out_path.exists() and out_path.is_dir():
        ap.error(f"--out is an existing directory, not a file: {_safe_display(out_path)}")

    # Fixed surface order: host-optional surfaces are skipped only when
    # absent (explicit library inputs still fail fast, see above).
    surfaces = [
        ("emberfab-command-center-18421", UNIVERSE_ROOT / "11-COLLECTIVE/collective-autonomy/emberfab/dashboard/index.html"),
        ("mogos-graders-site-18422", UNIVERSE_ROOT / "05-WEB/graders-site/web/index.html"),
    ]
    design_results = [eval_html_surface(name, p) for name, p in surfaces if p.exists()]
    rsi_result = eval_rsi_factories(incodas_root)

    receipt = {
        "schema": "mogos.design-and-rsi-eval-suite/1",
        "ts": receipt_ts,
        "design_evals": {
            "surfaces_evaluated": len(design_results),
            "all_pass": all(r["verdict"] == "PASS" for r in design_results),
            "mean_score_10": round(sum(r["score_10"] for r in design_results) / max(1, len(design_results)), 2),
            "surfaces": design_results,
        },
        "rsi_evals": rsi_result,
    }

    # Fully rendered before the output dir is created, then atomic write:
    # a late failure leaves no partial receipt or parent directory behind.
    payload = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(out_path, payload)
    print(
        f"DESIGN_AND_RSI_EVAL_COMPLETE "
        f"design_mean={receipt['design_evals']['mean_score_10']}/10 all_design_pass={receipt['design_evals']['all_pass']} "
        f"rsi_score={rsi_result['rsi_score_10']}/10 "
        f"incoda_verified={rsi_result['incodafab']['verified_packs']}/{rsi_result['incodafab']['total_packs']} "
        f"mean_unseen_lift=+{rsi_result['incodafab']['mean_unseen_lift_pp']}pp "
        f"graderfab_3way={rsi_result['graderfab']['strict_3way_discriminating']}/{rsi_result['graderfab']['verified_graders']} "
        f"mogfarm_r08={rsi_result['mogfarm']['super_verified_mogs']}/{rsi_result['mogfarm']['total_mogs']} "
        f"receipt={_safe_display(out_path)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
