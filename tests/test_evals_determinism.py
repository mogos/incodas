#!/usr/bin/env python3
"""Determinism and receipt-schema tests for evals/design_and_rsi_evals.py.

Boundary: a full upstream eval run depends on host paths hardcoded in the
script (the universe design-guard surfaces, the GraderFab verified dir and
the MogFarm ledger). Those are environment inputs, not pure scoring logic,
so this suite tests the pure helpers (eval_html_surface,
eval_rsi_factories) on small synthetic fixtures under tempfile, runs the
CLI on a synthetic incodas root, and validates the committed receipt JSON
files structurally and arithmetically. No network or model calls are made
and no live guard/ledger result is used as an oracle.
"""
from __future__ import annotations

import importlib.util
import json
import math
import pathlib
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "evals" / "design_and_rsi_evals.py"
SUITE_RECEIPT = ROOT / "evals" / "DESIGN-AND-RSI-EVAL-RECEIPT.json"
EM_DASH = "\u2014"


def load_module():
    spec = importlib.util.spec_from_file_location(
        "design_and_rsi_evals_under_test", SCRIPT
    )
    if spec is None or spec.loader is None:
        raise AssertionError("cannot build import spec for evals script")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def canonical_bytes(obj) -> bytes:
    return json.dumps(obj, indent=2, sort_keys=True).encode("utf-8")


def assert_finite_number(case: unittest.TestCase, value, field: str) -> None:
    case.assertIsInstance(value, (int, float), f"{field} must be numeric: {value!r}")
    case.assertNotIsInstance(value, bool, f"{field} must not be bool")
    case.assertTrue(math.isfinite(float(value)), f"{field} must be finite: {value!r}")


GOOD_HTML = """<!DOCTYPE html>
<html data-theme="dark" data-theme="light">
<head><style>
:root { --bg: #0b0c10; --fg: #f8fafc; }
body { font-family: "Instrument Sans", sans-serif; height: 100dvh; }
@media (prefers-reduced-motion: reduce) { * { transition: none; } }
.skip-link { min-height: 44px; }
a:focus-visible { outline: 2px solid currentColor; }
</style></head>
<body>
<a class="skip-link" href="#main">Skip to content</a>
<main id="main">
<div role="tablist"><button role="tab">One</button></div>
<svg viewBox="0 0 10 10" aria-hidden="true"><circle cx="5" cy="5" r="4"/></svg>
<a class="btn-primary hero" href="#go">Start</a>
</main>
</body>
</html>
"""

BAD_HTML = "<html><body>hello</body></html>\n"


def build_synthetic_root(base: pathlib.Path) -> pathlib.Path:
    """Create five packs exercising verified/candidate/overfit/ceiling paths."""
    root = base / "incodas"
    specs = [
        # slug, status, dev_receipt_or_None, unseen_receipt_or_None
        ("alpha", "verified", {"lift_pp": 80.0}, {"lift_pp": 90.0}),
        ("beta", "verified", {"lift_pp": 100.0}, {"lift_pp": 50.0}),
        ("delta", "verified", {"lift_pp": 100.0},
         {"lift_pp": 100.0, "ceiling_non_discriminating": True}),
        ("gamma", "candidate", None, None),
        ("zeta", "candidate",
         {"lift_pp": 10.0, "ceiling_non_discriminating": True}, None),
    ]
    # Create in reverse order so sorted output cannot be creation order.
    for slug, status, dev, unseen in reversed(specs):
        pack = root / slug
        pack.mkdir(parents=True)
        (pack / "manifest.json").write_text(
            json.dumps({"slug": slug, "status": status}), encoding="utf-8"
        )
        if dev is not None:
            (pack / "EVAL-RECEIPT-dev.json").write_text(
                json.dumps(dev), encoding="utf-8"
            )
        if unseen is not None:
            (pack / "EVAL-RECEIPT-unseen.json").write_text(
                json.dumps(unseen), encoding="utf-8"
            )
    return root


EXPECTED_PACKS = [
    {"slug": "alpha", "status": "verified", "dev_lift_pp": 80.0,
     "unseen_lift_pp": 90.0, "ceiling": False, "overfit_flag": False},
    {"slug": "beta", "status": "verified", "dev_lift_pp": 100.0,
     "unseen_lift_pp": 50.0, "ceiling": False, "overfit_flag": True},
    {"slug": "delta", "status": "verified", "dev_lift_pp": 100.0,
     "unseen_lift_pp": 100.0, "ceiling": True, "overfit_flag": False},
    {"slug": "gamma", "status": "candidate", "dev_lift_pp": None,
     "unseen_lift_pp": None, "ceiling": False, "overfit_flag": False},
    {"slug": "zeta", "status": "candidate", "dev_lift_pp": 10.0,
     "unseen_lift_pp": None, "ceiling": True, "overfit_flag": False},
]

EXPECTED_INCODA = {
    "total_packs": 5,
    "verified_packs": 3,
    "evaluated_unseen_packs": 3,
    "mean_unseen_lift_pp": 80.0,
    "overfit_flags": 1,
    "ceiling_flags": 2,
    "packs": EXPECTED_PACKS,
}


def expected_rsi_score(rsi: dict) -> float:
    score = 0.0
    incoda = rsi["incodafab"]
    if incoda["verified_packs"] >= 3:
        score += 3.0
    if incoda["overfit_flags"] == 0:
        score += 2.0
    graderfab = rsi["graderfab"]
    if (graderfab["verified_graders"] > 0
            and graderfab["strict_3way_discriminating"]
            == graderfab["verified_graders"]):
        score += 2.5
    mogfarm = rsi["mogfarm"]
    if (mogfarm["total_mogs"] > 0
            and mogfarm["super_verified_mogs"] == mogfarm["total_mogs"]):
        score += 2.5
    return round(score, 2)


def assert_rsi_internal_consistency(case: unittest.TestCase, rsi: dict) -> None:
    case.assertEqual(rsi["schema"], "mogos.rsi-eval/1")
    assert_finite_number(case, rsi["rsi_score_10"], "rsi_score_10")
    case.assertTrue(0.0 <= float(rsi["rsi_score_10"]) <= 10.0)
    case.assertEqual(float(rsi["rsi_score_10"]), expected_rsi_score(rsi))
    graderfab = rsi["graderfab"]
    for key in ("verified_graders", "strict_3way_discriminating",
                "v2_plus_hardened"):
        case.assertIsInstance(graderfab[key], int, key)
        case.assertGreaterEqual(graderfab[key], 0, key)
    case.assertLessEqual(graderfab["strict_3way_discriminating"],
                         graderfab["verified_graders"])
    case.assertLessEqual(graderfab["v2_plus_hardened"],
                         graderfab["verified_graders"])
    mogfarm = rsi["mogfarm"]
    case.assertIsInstance(mogfarm["total_mogs"], int)
    case.assertIsInstance(mogfarm["super_verified_mogs"], int)
    assert_finite_number(case, mogfarm["r08_pass_rate_pct"], "r08_pass_rate_pct")
    case.assertLessEqual(mogfarm["super_verified_mogs"], mogfarm["total_mogs"])
    expected_r08 = (round(mogfarm["super_verified_mogs"] / mogfarm["total_mogs"]
                          * 100.0, 2) if mogfarm["total_mogs"] else 0.0)
    case.assertEqual(float(mogfarm["r08_pass_rate_pct"]), expected_r08)


class HelpAndCliTests(unittest.TestCase):
    def test_script_exists_and_help_exits_zero(self):
        self.assertTrue(SCRIPT.is_file(), f"missing eval script: {SCRIPT}")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--help"],
            capture_output=True, text=True, timeout=60, cwd=str(ROOT),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--incodas-root", proc.stdout)
        self.assertIn("--out", proc.stdout)
        self.assertIn("--help", proc.stdout)

    def test_unknown_flag_exits_two(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--definitely-unknown-flag"],
            capture_output=True, text=True, timeout=60, cwd=str(ROOT),
        )
        self.assertEqual(proc.returncode, 2)

    def test_cli_twice_on_synthetic_root_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            incodas_root = build_synthetic_root(base)
            out_path = base / "receipt.json"
            runs = []
            for _ in range(2):
                proc = subprocess.run(
                    [sys.executable, str(SCRIPT),
                     "--incodas-root", str(incodas_root),
                     "--out", str(out_path)],
                    capture_output=True, text=True, timeout=60, cwd=str(ROOT),
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertTrue(proc.stdout.startswith("DESIGN_AND_RSI_EVAL_COMPLETE "))
                raw = out_path.read_bytes()
                receipt = json.loads(raw.decode("utf-8"))
                runs.append((proc.stdout, receipt))
            # Same --out path, so stdout must be byte-identical across runs.
            self.assertEqual(runs[0][0], runs[1][0])
            # Receipts embed a wall-clock ts; everything else must match and
            # serialize to identical canonical bytes.
            first, second = runs[0][1], runs[1][1]
            self.assertIn("ts", first)
            self.assertIn("ts", second)
            first.pop("ts")
            second.pop("ts")
            self.assertEqual(first, second)
            self.assertEqual(canonical_bytes(first), canonical_bytes(second))
            self.assertEqual(first["schema"], "mogos.design-and-rsi-eval-suite/1")
            self.assertEqual(first["rsi_evals"]["incodafab"], EXPECTED_INCODA)
            assert_rsi_internal_consistency(self, first["rsi_evals"])
            assert_finite_number(
                self, first["design_evals"]["mean_score_10"], "mean_score_10")
            self.assertEqual(
                first["design_evals"]["surfaces_evaluated"],
                len(first["design_evals"]["surfaces"]),
            )


class HtmlSurfaceDeterminismTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_module()

    def _score(self, tmp: pathlib.Path, name: str, html: str) -> dict:
        path = tmp / "surface.html"
        path.write_text(html, encoding="utf-8")
        return self.module.eval_html_surface(name, path)

    @staticmethod
    def _by_code(result: dict) -> dict:
        return {check["code"]: check for check in result["checks"]}

    def test_repeated_scoring_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            path = base / "surface.html"
            path.write_text(GOOD_HTML, encoding="utf-8")
            outputs = []
            for index in range(2):
                result = self.module.eval_html_surface("good", path)
                out = base / f"result-{index}.json"
                out.write_bytes(canonical_bytes(result))
                outputs.append(out.read_bytes())
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(self.module.eval_html_surface("good", path),
                             self.module.eval_html_surface("good", path))

    def test_good_fixture_passes_d01_to_d10(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self._score(pathlib.Path(tmp), "good", GOOD_HTML)
            codes = [check["code"] for check in result["checks"]]
            self.assertEqual(codes, [f"D{index:02d}" for index in range(1, 12)])
            by_code = self._by_code(result)
            for index in range(1, 11):
                code = f"D{index:02d}"
                self.assertTrue(by_code[code]["passed"], f"{code} should pass")
            self.assertEqual(by_code["D04"]["detail"], "found=1")
            self.assertEqual(result["total_checks"], 11)
            # D11 depends on the host guard script; without it rc is -1.
            if not self.module.DESIGN_GUARD.exists():
                self.assertFalse(by_code["D11"]["passed"])
                self.assertEqual(by_code["D11"]["detail"], "rc=-1 ")
            self.assert_internal_consistency(result)

    def test_bad_fixture_fails_expected_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self._score(pathlib.Path(tmp), "bad", BAD_HTML)
            by_code = self._by_code(result)
            expected = {
                "D01": False, "D02": True, "D03": False, "D04": True,
                "D05": True, "D06": True, "D07": False, "D08": False,
                "D09": True, "D10": False,
            }
            for code, passed in expected.items():
                self.assertEqual(by_code[code]["passed"], passed, code)
            self.assertLess(result["score_10"], 10.0)
            self.assert_internal_consistency(result)
            # Bad fixture is also deterministic across repeated scoring.
            again = self._score(pathlib.Path(tmp), "bad", BAD_HTML)
            self.assertEqual(canonical_bytes(result), canonical_bytes(again))

    def test_two_primary_ctas_fail_d04_with_count_detail(self):
        html = GOOD_HTML.replace(
            "</main>", '<a class="btn-primary" href="#again">Again</a></main>')
        with tempfile.TemporaryDirectory() as tmp:
            result = self._score(pathlib.Path(tmp), "two-cta", html)
            by_code = self._by_code(result)
            self.assertFalse(by_code["D04"]["passed"])
            self.assertEqual(by_code["D04"]["detail"], "found=2")

    def test_em_dash_fails_d09_only_among_first_ten(self):
        html = GOOD_HTML.replace("</main>", f"<p>oops{EM_DASH}here</p></main>")
        self.assertIn(EM_DASH, html)
        with tempfile.TemporaryDirectory() as tmp:
            result = self._score(pathlib.Path(tmp), "emdash", html)
            by_code = self._by_code(result)
            self.assertFalse(by_code["D09"]["passed"])
            for index in range(1, 11):
                code = f"D{index:02d}"
                if code != "D09":
                    self.assertTrue(by_code[code]["passed"], code)

    def assert_internal_consistency(self, result: dict) -> None:
        passed = sum(1 for check in result["checks"] if check["passed"])
        self.assertEqual(result["passed_checks"], passed)
        self.assertEqual(result["total_checks"], len(result["checks"]))
        expected_score = round((passed / len(result["checks"])) * 10.0, 2)
        self.assertEqual(result["score_10"], expected_score)
        assert_finite_number(self, result["score_10"], "score_10")
        self.assertEqual(
            result["verdict"],
            "PASS" if passed == len(result["checks"]) else "NEEDS_FIX",
        )
        for check in result["checks"]:
            self.assertIsInstance(check["passed"], bool)
            self.assertIsInstance(check["label"], str)
            self.assertTrue(check["label"])


class RsiScoringDeterminismTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_module()

    def test_repeated_scoring_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root = build_synthetic_root(base)
            outputs = []
            for index in range(2):
                result = self.module.eval_rsi_factories(root)
                out = base / f"rsi-{index}.json"
                out.write_bytes(canonical_bytes(result))
                outputs.append(out.read_bytes())
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(self.module.eval_rsi_factories(root),
                             self.module.eval_rsi_factories(root))

    def test_synthetic_packs_match_oracle_exactly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = build_synthetic_root(pathlib.Path(tmp))
            result = self.module.eval_rsi_factories(root)
            self.assertEqual(result["incodafab"], EXPECTED_INCODA)
            slugs = [pack["slug"] for pack in result["incodafab"]["packs"]]
            self.assertEqual(slugs, sorted(slugs))
            self.assertEqual(slugs, ["alpha", "beta", "delta", "gamma", "zeta"])
            assert_rsi_internal_consistency(self, result)

    def test_empty_root_is_deterministic_and_zeroed(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = pathlib.Path(tmp) / "does-not-exist"
            first = self.module.eval_rsi_factories(empty)
            second = self.module.eval_rsi_factories(empty)
            self.assertEqual(canonical_bytes(first), canonical_bytes(second))
            incoda = first["incodafab"]
            self.assertEqual(incoda["total_packs"], 0)
            self.assertEqual(incoda["packs"], [])
            self.assertEqual(incoda["verified_packs"], 0)
            self.assertEqual(incoda["evaluated_unseen_packs"], 0)
            self.assertEqual(incoda["mean_unseen_lift_pp"], 0.0)
            self.assertEqual(incoda["overfit_flags"], 0)
            self.assertEqual(incoda["ceiling_flags"], 0)
            assert_rsi_internal_consistency(self, first)

    def test_overfit_boundary_is_strict_less_than_minus_15(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "incodas"
            for slug, dev_lift, unseen_lift in (
                ("exact", 100.0, 85.0),   # diff exactly -15.0: not overfit
                ("past", 100.0, 84.99),   # diff -15.01: overfit
            ):
                pack = root / slug
                pack.mkdir(parents=True)
                (pack / "manifest.json").write_text(
                    json.dumps({"status": "candidate"}), encoding="utf-8")
                (pack / "EVAL-RECEIPT-dev.json").write_text(
                    json.dumps({"lift_pp": dev_lift}), encoding="utf-8")
                (pack / "EVAL-RECEIPT-unseen.json").write_text(
                    json.dumps({"lift_pp": unseen_lift}), encoding="utf-8")
            result = self.module.eval_rsi_factories(root)
            by_slug = {p["slug"]: p for p in result["incodafab"]["packs"]}
            self.assertFalse(by_slug["exact"]["overfit_flag"])
            self.assertTrue(by_slug["past"]["overfit_flag"])
            assert_rsi_internal_consistency(self, result)


class CommittedSuiteReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = json.loads(SUITE_RECEIPT.read_text(encoding="utf-8"))

    def test_receipt_parses_with_required_schema_and_ts(self):
        self.assertEqual(self.receipt["schema"],
                         "mogos.design-and-rsi-eval-suite/1")
        ts = self.receipt["ts"]
        self.assertIsInstance(ts, str)
        parsed = datetime.fromisoformat(ts)
        self.assertIsNotNone(parsed.tzinfo)
        self.assertEqual(set(self.receipt["design_evals"]),
                         {"surfaces_evaluated", "all_pass", "mean_score_10",
                          "surfaces"})
        self.assertIn("rsi_evals", self.receipt)

    def test_design_section_recomputes_exactly(self):
        design = self.receipt["design_evals"]
        surfaces = design["surfaces"]
        self.assertGreaterEqual(len(surfaces), 1)
        self.assertEqual(design["surfaces_evaluated"], len(surfaces))
        for surface in surfaces:
            assert_finite_number(self, surface["score_10"], "surface score_10")
            self.assertTrue(0.0 <= float(surface["score_10"]) <= 10.0)
            self.assertEqual(len(surface["checks"]), surface["total_checks"])
            codes = [check["code"] for check in surface["checks"]]
            self.assertEqual(codes, [f"D{i:02d}" for i in range(1, 12)])
            recount = sum(1 for check in surface["checks"] if check["passed"])
            self.assertEqual(surface["passed_checks"], recount)
            self.assertEqual(float(surface["score_10"]),
                             round(recount / len(surface["checks"]) * 10.0, 2))
            self.assertEqual(
                surface["verdict"],
                "PASS" if recount == len(surface["checks"]) else "NEEDS_FIX")
        assert_finite_number(self, design["mean_score_10"], "mean_score_10")
        expected_mean = round(
            sum(s["score_10"] for s in surfaces) / max(1, len(surfaces)), 2)
        self.assertEqual(float(design["mean_score_10"]), expected_mean)
        self.assertEqual(design["all_pass"],
                         all(s["verdict"] == "PASS" for s in surfaces))

    def test_rsi_section_recomputes_exactly(self):
        rsi = self.receipt["rsi_evals"]
        assert_rsi_internal_consistency(self, rsi)
        incoda = rsi["incodafab"]
        packs = incoda["packs"]
        self.assertEqual(incoda["total_packs"], len(packs))
        slugs = [pack["slug"] for pack in packs]
        self.assertEqual(slugs, sorted(slugs))
        self.assertEqual(len(slugs), len(set(slugs)))
        self.assertEqual(incoda["verified_packs"],
                         sum(1 for p in packs if p["status"] == "verified"))
        self.assertEqual(incoda["overfit_flags"],
                         sum(1 for p in packs if p["overfit_flag"]))
        self.assertEqual(incoda["ceiling_flags"],
                         sum(1 for p in packs if p["ceiling"]))
        lifts = [p["unseen_lift_pp"] for p in packs
                 if p["unseen_lift_pp"] is not None]
        self.assertEqual(incoda["evaluated_unseen_packs"], len(lifts))
        for lift in lifts:
            assert_finite_number(self, lift, "unseen_lift_pp")
        expected_mean = round(sum(lifts) / len(lifts), 2) if lifts else 0.0
        self.assertEqual(float(incoda["mean_unseen_lift_pp"]), expected_mean)
        for pack in packs:
            for key in ("dev_lift_pp", "unseen_lift_pp"):
                if pack[key] is not None:
                    assert_finite_number(self, pack[key], key)
            expected_overfit = (
                pack["dev_lift_pp"] is not None
                and pack["unseen_lift_pp"] is not None
                and (pack["unseen_lift_pp"] - pack["dev_lift_pp"]) < -15.0
            )
            self.assertEqual(pack["overfit_flag"], expected_overfit, pack["slug"])
            self.assertIsInstance(pack["ceiling"], bool)

    def test_parsed_receipt_reserializes_deterministically(self):
        first = canonical_bytes(self.receipt)
        second = canonical_bytes(
            json.loads(SUITE_RECEIPT.read_text(encoding="utf-8")))
        self.assertEqual(first, second)


class PackReceiptSchemaTests(unittest.TestCase):
    REQUIRED_KEYS = {"schema", "slug", "split", "lift_pp", "baseline",
                     "adapted", "byte0_sha256", "model", "ts"}

    @classmethod
    def setUpClass(cls):
        cls.receipt_paths = sorted(ROOT.glob("*/EVAL-RECEIPT*.json"))

    def test_pack_receipts_exist(self):
        self.assertGreaterEqual(len(self.receipt_paths), 20)

    def test_every_pack_receipt_parses_with_required_finite_fields(self):
        for path in self.receipt_paths:
            with self.subTest(receipt=str(path.relative_to(ROOT))):
                data = json.loads(path.read_text(encoding="utf-8"))
                missing = self.REQUIRED_KEYS - set(data)
                self.assertEqual(missing, set())
                self.assertIn(data["schema"],
                              {"mogos.incoda-eval/1", "mogos.incoda-eval/2"})
                self.assertEqual(data["slug"], path.parent.name)
                self.assertIn(data["split"], {"dev", "unseen"})
                self.assertIsInstance(data["model"], str)
                self.assertTrue(data["model"])
                self.assertIsNotNone(
                    datetime.fromisoformat(str(data["ts"]).replace("Z", "+00:00")))
                self.assertRegex(data["byte0_sha256"], r"\A[0-9a-f]{64}\Z")
                assert_finite_number(self, data["lift_pp"], "lift_pp")
                self.assertTrue(-100.0 <= float(data["lift_pp"]) <= 100.0)
                rates = {}
                for side_name in ("baseline", "adapted"):
                    side = data[side_name]
                    self.assertIsInstance(side, dict)
                    for key in ("pass_rate", "passed", "total"):
                        self.assertIn(key, side, f"{side_name}.{key}")
                    assert_finite_number(
                        self, side["pass_rate"], f"{side_name}.pass_rate")
                    self.assertTrue(0.0 <= float(side["pass_rate"]) <= 100.0)
                    self.assertIsInstance(side["passed"], int)
                    self.assertIsInstance(side["total"], int)
                    self.assertGreaterEqual(side["total"], 1)
                    self.assertGreaterEqual(side["passed"], 0)
                    self.assertLessEqual(side["passed"], side["total"])
                    expected_rate = side["passed"] / side["total"] * 100.0
                    self.assertAlmostEqual(
                        float(side["pass_rate"]), expected_rate, delta=0.11)
                    rates[side_name] = float(side["pass_rate"])
                self.assertAlmostEqual(
                    float(data["lift_pp"]),
                    rates["adapted"] - rates["baseline"], delta=0.11)

    def test_receipt_discovery_is_sorted_and_repeatable(self):
        again = sorted(ROOT.glob("*/EVAL-RECEIPT*.json"))
        self.assertEqual(self.receipt_paths, again)
        names = [str(p.relative_to(ROOT)) for p in self.receipt_paths]
        self.assertEqual(names, sorted(names))


if __name__ == "__main__":
    unittest.main()
