#!/usr/bin/env python3
"""MOGOS Design Evals (mogos.design-eval/1) + RSI Evals (mogos.rsi-eval/1).

Zero-mock deterministic evaluation harness:
  1. Design Evals: scores live product HTML surfaces + Design InCoDas against 11 mechanical
     anti-slop, hierarchy, thermal motion, accessibility, and star-unified-design-guard gates.
  2. RSI Evals: measures true recursive self-improvement (unseen lift, anti-overfit gap,
     non-ceiling discrimination, 3-way GraderFab discrimination, and R-08 MogFarm acceptance)
     across IncodaFab, GraderFab, and MogFarm.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
UNIVERSE_ROOT = pathlib.Path("/data/.worktrees/universe-wo-mogos-01721-r3-main-full")
DESIGN_GUARD = UNIVERSE_ROOT / "11-COLLECTIVE/collective-shell/immune/fences/star-unified-design-guard.sh"


def eval_html_surface(name: str, html_path: pathlib.Path) -> dict:
    txt = html_path.read_text(encoding="utf-8")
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
        p = subprocess.run(["bash", str(DESIGN_GUARD), "--file", str(html_path)], capture_output=True, text=True)
        guard_rc = p.returncode
        guard_out = (p.stdout + p.stderr).strip()[:200]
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
    # 1. IncodaFab RSI audit
    incoda_rows = []
    verified_count = 0
    overfit_flags = 0
    ceiling_flags = 0
    unseen_lifts = []
    for mpath in sorted(incodas_root.glob("*/manifest.json")):
        pdir = mpath.parent
        slug = pdir.name
        m = json.loads(mpath.read_text(encoding="utf-8"))
        dev_p = pdir / "EVAL-RECEIPT-dev.json"
        uns_p = pdir / "EVAL-RECEIPT-unseen.json"
        dev_d = json.loads(dev_p.read_text(encoding="utf-8")) if dev_p.exists() else {}
        uns_d = json.loads(uns_p.read_text(encoding="utf-8")) if uns_p.exists() else {}
        dev_lift = dev_d.get("lift_pp")
        uns_lift = uns_d.get("lift_pp")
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

    # 2. GraderFab RSI audit
    gfab_dir = pathlib.Path("/data/tmp/emberfab/factories/v2-03-graderfab/verified")
    gfab_total = 0
    gfab_discriminating = 0
    gfab_upgraded_v2plus = 0
    if gfab_dir.exists():
        for jf in sorted(gfab_dir.glob("*.json")):
            try:
                d = json.loads(jf.read_text(encoding="utf-8"))
                gfab_total += 1
                if d.get("rc_ref") == 0 and d.get("rc_b1", 0) != 0 and d.get("rc_b2", 0) != 0:
                    gfab_discriminating += 1
                if int(d.get("version", 1)) >= 2:
                    gfab_upgraded_v2plus += 1
            except Exception:
                pass

    # 3. MogFarm R-08 RSI audit
    mog_ledger = pathlib.Path("/data/tmp/emberfab/mogfarm/MOG_LEDGER.jsonl")
    mog_total = 0
    mog_super_verified = 0
    if mog_ledger.exists():
        for line in mog_ledger.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            d = json.loads(line)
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
    args = ap.parse_args()

    surfaces = [
        ("emberfab-command-center-18421", UNIVERSE_ROOT / "11-COLLECTIVE/collective-autonomy/emberfab/dashboard/index.html"),
        ("mogos-graders-site-18422", UNIVERSE_ROOT / "05-WEB/graders-site/web/index.html"),
    ]
    design_results = [eval_html_surface(name, p) for name, p in surfaces if p.exists()]
    rsi_result = eval_rsi_factories(pathlib.Path(args.incodas_root))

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

    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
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
