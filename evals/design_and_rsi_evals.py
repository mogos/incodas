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
  - eval_html_surface fails fast with a named FileNotFoundError/ValueError
    for a missing, unreadable, or undecodable explicit HTML input.
  - eval_rsi_factories treats a missing incodas root as an empty (zeroed)
    universe and missing per-pack receipts as unknown lifts (None), which
    preserves the candidate-pack contract. Malformed manifests, malformed
    or non-object receipts, non-numeric/non-finite lifts, and malformed
    GraderFab/MogFarm records instead fail fast naming the offending path.
  - The CLI fails fast (argparse exit 2) when --incodas-root is missing or
    not a directory, or when --out names an existing directory.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import random
import re
import subprocess
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
UNIVERSE_ROOT = pathlib.Path("/data/.worktrees/universe-wo-mogos-01721-r3-main-full")
DESIGN_GUARD = UNIVERSE_ROOT / "11-COLLECTIVE/collective-shell/immune/fences/star-unified-design-guard.sh"
DEFAULT_SEED = 0
GUARD_TIMEOUT_SECONDS = 30


def _load_json_object(path: pathlib.Path, description: str) -> dict:
    """Load a JSON file that must contain one object; fail naming the path."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"{description}: cannot read {path}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{description}: {path} is not valid UTF-8: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{description}: malformed JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(
            f"{description}: {path} must contain a JSON object, "
            f"got {type(data).__name__}"
        )
    return data


def _optional_finite_lift(value: object, path: pathlib.Path, field: str):
    """Return a lift unchanged when absent, else require a finite number."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(
            f"{path}: field {field!r} must be a finite number or null, "
            f"got {value!r}"
        )
    if not math.isfinite(float(value)):
        raise ValueError(f"{path}: field {field!r} must be finite, got {value!r}")
    return value


def eval_html_surface(name: str, html_path: pathlib.Path) -> dict:
    html_path = pathlib.Path(html_path)
    if not html_path.exists():
        raise FileNotFoundError(
            f"eval_html_surface: missing HTML surface {name!r} at {html_path}"
        )
    if not html_path.is_file():
        raise ValueError(
            f"eval_html_surface: surface {name!r} at {html_path} is not a file"
        )
    try:
        txt = html_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(
            f"eval_html_surface: cannot read surface {name!r} at {html_path}: {exc}"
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
            guard_out = (p.stdout + p.stderr).strip()[:200]
        except subprocess.TimeoutExpired:
            guard_rc = -1
            guard_out = f"timeout after {GUARD_TIMEOUT_SECONDS}s"
        except OSError as exc:
            guard_rc = -1
            guard_out = f"cannot run guard: {exc}"[:200]
    add("D11", "Canonical star-unified-design-guard.sh exit 0", guard_rc == 0, f"rc={guard_rc} {guard_out}")

    passed = sum(1 for c in checks if c["passed"])
    score_10 = round((passed / len(checks)) * 10.0, 2)
    return {
        "surface": name,
        "path": str(html_path),
        "passed_checks": passed,
        "total_checks": len(checks),
        "score_10": score_10,
        "verdict": "PASS" if passed == len(checks) else "NEEDS_FIX",
        "checks": checks,
    }


def eval_rsi_factories(incodas_root: pathlib.Path) -> dict:
    incodas_root = pathlib.Path(incodas_root)
    if incodas_root.exists() and not incodas_root.is_dir():
        raise ValueError(f"eval_rsi_factories: incodas root {incodas_root} is not a directory")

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
    gfab_dir = pathlib.Path("/data/tmp/emberfab/factories/v2-03-graderfab/verified")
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
                raise ValueError(f"graderfab record: {jf}: field 'version' must be an integer, got {version!r}")
            try:
                version_int = int(version)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"graderfab record: {jf}: field 'version' must be an integer, got {version!r}"
                ) from exc
            if version_int >= 2:
                gfab_upgraded_v2plus += 1

    # 3. MogFarm R-08 RSI audit. Records are consumed in ledger order;
    # a malformed line fails fast with its 1-based line number.
    mog_ledger = pathlib.Path("/data/tmp/emberfab/mogfarm/MOG_LEDGER.jsonl")
    mog_total = 0
    mog_super_verified = 0
    if mog_ledger.exists():
        try:
            ledger_lines = mog_ledger.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError(f"mogfarm ledger: cannot read {mog_ledger}: {exc}") from exc
        for line_no, line in enumerate(ledger_lines, start=1):
            if not line.strip():
                continue
            try:
                d = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"mogfarm ledger: malformed JSON at {mog_ledger}:{line_no}: {exc}"
                ) from exc
            if not isinstance(d, dict):
                raise ValueError(
                    f"mogfarm ledger: {mog_ledger}:{line_no} must contain a JSON object, "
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
    args = ap.parse_args()

    # The harness itself samples nothing; seeding pins any stdlib RNG
    # consumer downstream so repeat CLI runs stay deterministic.
    random.seed(args.seed)

    incodas_root = pathlib.Path(args.incodas_root)
    if not incodas_root.exists():
        ap.error(f"--incodas-root does not exist: {incodas_root}")
    if not incodas_root.is_dir():
        ap.error(f"--incodas-root is not a directory: {incodas_root}")
    out_path = pathlib.Path(args.out)
    if out_path.exists() and out_path.is_dir():
        ap.error(f"--out is an existing directory, not a file: {out_path}")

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
        "ts": datetime.now(timezone.utc).isoformat(),
        "design_evals": {
            "surfaces_evaluated": len(design_results),
            "all_pass": all(r["verdict"] == "PASS" for r in design_results),
            "mean_score_10": round(sum(r["score_10"] for r in design_results) / max(1, len(design_results)), 2),
            "surfaces": design_results,
        },
        "rsi_evals": rsi_result,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8")
    print(
        f"DESIGN_AND_RSI_EVAL_COMPLETE "
        f"design_mean={receipt['design_evals']['mean_score_10']}/10 all_design_pass={receipt['design_evals']['all_pass']} "
        f"rsi_score={rsi_result['rsi_score_10']}/10 "
        f"incoda_verified={rsi_result['incodafab']['verified_packs']}/{rsi_result['incodafab']['total_packs']} "
        f"mean_unseen_lift=+{rsi_result['incodafab']['mean_unseen_lift_pp']}pp "
        f"graderfab_3way={rsi_result['graderfab']['strict_3way_discriminating']}/{rsi_result['graderfab']['verified_graders']} "
        f"mogfarm_r08={rsi_result['mogfarm']['super_verified_mogs']}/{rsi_result['mogfarm']['total_mogs']} "
        f"receipt={out_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
