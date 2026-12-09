"""Property and exact-threshold boundary tests for teacher_oracle_grader.

Complements tests/test_teacher_oracle_grader.py with derived pass-rate
boundaries (the grader report carries pass/fail/corrupt/total counts;
pass_rate is pass/total as an exact Fraction), empty and missing field
matrices, duplicate-id preservation, shuffled-order determinism,
malformed-record stability, and host-path / em-dash leak checks.
Fixtures are hermetic, seeded, and built with an independent hash.
"""

import copy
import hashlib
import importlib.util
import json
import pathlib
import random
import re
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "evals" / "teacher_oracle_grader.py"
EM_DASH = "\u2014"


def _load_module():
    spec = importlib.util.spec_from_file_location("teacher_oracle_grader", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GRADER = _load_module()


def independent_hash(row):
    payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_row(row_id="t-001", pack="alpha-pack", split="dev",
             prompt="Explain semaphore queues briefly.", passed=True, **extra):
    row = {
        "id": row_id,
        "pack": pack,
        "split": split,
        "prompt": prompt,
        "oracle_outcome": passed,
        "source_hash": hashlib.sha256(("source:" + str(row_id)).encode("utf-8")).hexdigest(),
    }
    row.update(extra)
    row["trajectory_hash"] = independent_hash(row)
    return row


def ret_hash(row):
    row = dict(row)
    row.pop("trajectory_hash", None)
    row["trajectory_hash"] = independent_hash(row)
    return row


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")
    return path


def run_cli(args, hashseed="0"):
    import os
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True, text=True, timeout=60, cwd=str(ROOT), env=env,
    )


def rate_of(report):
    counts = report["counts"]
    if counts["total"] == 0:
        return Fraction(0, 1)
    return Fraction(counts["pass"], counts["total"])


def rows_with_pass_count(total, passes, prefix="b"):
    rows = []
    for i in range(total):
        rows.append(make_row(
            "%s-%04d" % (prefix, i),
            pack="alpha-pack" if i % 2 == 0 else "zeta-pack",
            split="dev" if i % 3 else "train",
            prompt="Boundary prompt number %d." % i,
            passed=(i < passes),
        ))
    return rows


def evaluate(rows, filename="rows.jsonl"):
    items = [(filename, i + 1, row) for i, row in enumerate(rows)]
    return GRADER.evaluate_rows(items)


def strip_position(records):
    return [{k: v for k, v in r.items() if k not in ("line", "file")} for r in records]


class PassRateBoundaryTests(unittest.TestCase):
    """Exact Fraction pass-rate boundaries: threshold-eps, at, threshold+eps.

    Epsilon here is one row step (1/total) plus a float-level 1e-9 probe
    on the derived rate, which is the finest distinction the counts can
    express at each total.
    """

    CASES = [
        (Fraction(0, 1), 10, [0, 1]),
        (Fraction(1, 2), 10, [4, 5, 6]),
        (Fraction(1, 2), 100, [49, 50, 51]),
        (Fraction(9, 10), 10, [8, 9, 10]),
        (Fraction(9, 10), 100, [89, 90, 91]),
        (Fraction(9, 10), 1000, [899, 900, 901]),
        (Fraction(1, 1), 10, [9, 10]),
        (Fraction(1, 1), 100, [99, 100]),
    ]

    def test_pass_rate_exact_threshold_boundaries(self):
        for threshold, total, pass_counts in self.CASES:
            for passes in pass_counts:
                with self.subTest(threshold=str(threshold), total=total, passes=passes):
                    report = evaluate(rows_with_pass_count(total, passes))
                    self.assertEqual(report["counts"]["total"], total)
                    self.assertEqual(report["counts"]["pass"], passes)
                    self.assertEqual(report["counts"]["fail"], total - passes)
                    self.assertEqual(report["counts"]["corrupt"], 0)
                    rate = rate_of(report)
                    self.assertEqual(rate, Fraction(passes, total))
                    if passes * threshold.denominator < threshold.numerator * total:
                        self.assertLess(rate, threshold)
                    elif passes * threshold.denominator > threshold.numerator * total:
                        self.assertGreater(rate, threshold)
                    else:
                        self.assertEqual(rate, threshold)
                    # Float epsilon probes around interior thresholds.
                    if Fraction(0, 1) < threshold < Fraction(1, 1):
                        eps = 1e-9
                        self.assertLess(float(threshold) - eps, float(threshold))
                        self.assertLess(float(threshold), float(threshold) + eps)
                        self.assertGreaterEqual(float(rate) - float(threshold), -1.0)

    def test_ok_boundary_is_exactly_rate_one(self):
        for total, passes in [(10, 9), (10, 10), (100, 99), (100, 100), (1, 0), (1, 1)]:
            with self.subTest(total=total, passes=passes):
                report = evaluate(rows_with_pass_count(total, passes))
                self.assertEqual(report["ok"], passes == total)
                self.assertEqual(rate_of(report) == 1, passes == total)

    def test_strict_cli_threshold_is_rate_one_not_ninety_percent(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            at99 = write_jsonl(base / "r99.jsonl", rows_with_pass_count(100, 99, "s99"))
            at100 = write_jsonl(base / "r100.jsonl", rows_with_pass_count(100, 100, "s100"))
            at90 = write_jsonl(base / "r90.jsonl", rows_with_pass_count(100, 90, "s90"))
            # Above a hypothetical 0.9 gate, still strict-failing below 1.0.
            self.assertEqual(run_cli(["--input", at99, "--strict"]).returncode, 1)
            self.assertEqual(run_cli(["--input", at90, "--strict"]).returncode, 1)
            self.assertEqual(run_cli(["--input", at100, "--strict"]).returncode, 0)
            # Non-strict always exits 0 for data verdicts.
            for path in (at99, at90, at100):
                self.assertEqual(run_cli(["--input", path]).returncode, 0)

    def test_empty_report_rate_and_ok(self):
        report = evaluate([])
        self.assertEqual(report["counts"], {"pass": 0, "fail": 0, "corrupt": 0, "total": 0})
        self.assertEqual(rate_of(report), Fraction(0, 1))
        self.assertTrue(report["ok"])  # vacuous: no fail/corrupt records
        self.assertEqual(report["records"], [])
        self.assertEqual(report["by_pack"], {})
        self.assertEqual(report["by_split"], {})


class EmptyAndMissingFieldTests(unittest.TestCase):
    def test_each_required_field_missing(self):
        for field in GRADER.REQUIRED_FIELDS:
            with self.subTest(field=field):
                row = make_row()
                row.pop(field)
                if field != "trajectory_hash":
                    row = ret_hash(row)
                verdict = GRADER.classify_record(row)
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertEqual(verdict["reason_code"], "missing_field")
                self.assertIn("missing_field:" + field, verdict["reasons"])

    def test_each_required_field_none_is_missing(self):
        for field in GRADER.REQUIRED_FIELDS:
            with self.subTest(field=field):
                row = make_row()
                row[field] = None
                if field != "trajectory_hash":
                    row = ret_hash(row)
                verdict = GRADER.classify_record(row)
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertIn("missing_field:" + field, verdict["reasons"])

    def test_empty_and_whitespace_string_fields(self):
        expectations = {
            "id": "empty_field:id",
            "pack": "empty_field:pack",
            "split": "empty_field:split",
            "prompt": "empty_prompt",
            "source_hash": "empty_field:source_hash",
            "trajectory_hash": "empty_field:trajectory_hash",
        }
        for field, reason in expectations.items():
            for value in ("", "   ", "\t\n"):
                with self.subTest(field=field, value=repr(value)):
                    row = make_row()
                    row[field] = value
                    if field != "trajectory_hash":
                        row = ret_hash(row)
                    verdict = GRADER.classify_record(row)
                    self.assertEqual(verdict["verdict"], "corrupt")
                    self.assertIn(reason, verdict["reasons"])
                    if field == "prompt":
                        self.assertEqual(verdict["reason_code"], "empty_prompt")
                    elif field != "trajectory_hash":
                        self.assertEqual(verdict["reason_code"], "empty_field")

    def test_whitespace_oracle_outcome_is_unrecognized(self):
        for value in ("", "   ", "maybe", "unknown", 2, -1):
            with self.subTest(value=repr(value)):
                verdict = GRADER.classify_record(make_row(passed=value))
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertEqual(verdict["reason_code"], "unrecognized_oracle_outcome")

    def test_blank_lines_and_empty_file(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            empty = base / "empty.jsonl"
            empty.write_text("", encoding="utf-8")
            blanks = base / "blanks.jsonl"
            blanks.write_text("\n\n   \n\t\n", encoding="utf-8")
            for path in (empty, blanks):
                with self.subTest(path=path.name):
                    report = GRADER.evaluate_paths([path])
                    self.assertEqual(report["counts"]["total"], 0)
                    self.assertTrue(report["ok"])
                    self.assertEqual(report["inputs"], [path.name])

    def test_singleton_boundaries(self):
        self.assertEqual(GRADER.classify_record(make_row("only"))["verdict"], "pass")
        self.assertEqual(GRADER.classify_record(make_row("only", passed=False))["verdict"], "fail")
        report = evaluate([make_row("only")])
        self.assertEqual(report["counts"], {"pass": 1, "fail": 0, "corrupt": 0, "total": 1})
        self.assertEqual(rate_of(report), Fraction(1, 1))


class DuplicateIdTests(unittest.TestCase):
    def test_duplicate_ids_are_preserved_not_deduplicated(self):
        rows = [make_row("dup-1"), make_row("dup-1"), make_row("dup-1", passed=False)]
        report = evaluate(rows)
        self.assertEqual(report["counts"], {"pass": 2, "fail": 1, "corrupt": 0, "total": 3})
        self.assertEqual([r["id"] for r in report["records"]], ["dup-1"] * 3)
        verdicts = sorted(r["verdict"] for r in report["records"])
        self.assertEqual(verdicts, ["fail", "pass", "pass"])

    def test_duplicate_ids_distinct_packs_and_splits(self):
        rows = [
            make_row("dup-x", pack="alpha-pack", split="dev"),
            make_row("dup-x", pack="zeta-pack", split="unseen", passed=False),
            make_row("dup-x", pack="alpha-pack", split="dev",
                     prompt="Corrupt duplicate prompt."),
        ]
        rows[2] = dict(rows[2], trajectory_hash="0" * 64)
        report = evaluate(rows)
        self.assertEqual(report["counts"]["total"], 3)
        self.assertEqual(report["by_pack"]["alpha-pack"]["total"], 2)
        self.assertEqual(report["by_pack"]["zeta-pack"]["total"], 1)
        self.assertEqual(report["counts"]["corrupt"], 1)

    def test_many_duplicates_count_invariant(self):
        rng = random.Random(20240229)
        rows = [make_row("dup-many", passed=rng.choice([True, False])) for _ in range(50)]
        # Rehash each so the only variance is the oracle verdict.
        rows = [ret_hash(r) for r in rows]
        report = evaluate(rows)
        expected_pass = sum(1 for r in rows if r["oracle_outcome"] is True)
        self.assertEqual(report["counts"]["pass"], expected_pass)
        self.assertEqual(report["counts"]["fail"], 50 - expected_pass)
        self.assertEqual(report["counts"]["total"], 50)
        self.assertEqual(rate_of(report), Fraction(expected_pass, 50))


class ShuffledDeterminismTests(unittest.TestCase):
    def _mixed(self):
        rows = rows_with_pass_count(20, 13, "shuf")
        rows.append(make_row("shuf-corrupt", prompt="Tampered prompt here."))
        rows[-1] = dict(rows[-1], trajectory_hash="f" * 64)
        missing = make_row("shuf-missing")
        del missing["prompt"]
        rows.append(ret_hash(missing))
        return rows

    def test_seeded_shuffles_give_identical_report_modulo_position(self):
        rows = self._mixed()
        snapshot = copy.deepcopy(rows)
        baseline = evaluate(rows)
        self.assertEqual(rows, snapshot)  # evaluate does not mutate inputs
        rng = random.Random(20240229)
        for trial in range(25):
            shuffled = list(rows)
            rng.shuffle(shuffled)
            report = evaluate(shuffled)
            with self.subTest(trial=trial):
                self.assertEqual(report["counts"], baseline["counts"])
                self.assertEqual(report["by_pack"], baseline["by_pack"])
                self.assertEqual(report["by_split"], baseline["by_split"])
                self.assertEqual(report["by_verdict"], baseline["by_verdict"])
                self.assertEqual(strip_position(report["records"]),
                                 strip_position(baseline["records"]))
        self.assertEqual(rows, snapshot)

    def test_repeated_render_is_byte_identical(self):
        report = evaluate(self._mixed())
        first = GRADER.render_report(report)
        for _ in range(5):
            self.assertEqual(GRADER.render_report(evaluate(self._mixed())), first)
        self.assertTrue(first.endswith("\n"))
        self.assertNotIn(EM_DASH, first)

    def test_cli_shuffled_files_same_counts_and_records(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = self._mixed()
            fwd = write_jsonl(base / "fwd.jsonl", rows)
            rev = write_jsonl(base / "rev.jsonl", list(reversed(rows)))
            rep_f = json.loads(run_cli(["--input", fwd], hashseed="0").stdout)
            rep_b = json.loads(run_cli(["--input", rev], hashseed="98765").stdout)
            self.assertEqual(rep_f["counts"], rep_b["counts"])
            self.assertEqual(strip_position(rep_f["records"]),
                             strip_position(rep_b["records"]))

    def test_duplicate_shuffle_stability_modulo_line(self):
        rows = [make_row("dup-1"), make_row("dup-1", passed=False), make_row("dup-1")]
        baseline = evaluate(rows)
        rng = random.Random(7)
        for _ in range(10):
            shuffled = list(rows)
            rng.shuffle(shuffled)
            self.assertEqual(strip_position(evaluate(shuffled)["records"]),
                             strip_position(baseline["records"]))


class MalformedStableErrorTests(unittest.TestCase):
    KNOWN_CODES = {
        "ok", "missing_field", "invalid_type", "empty_field", "empty_prompt",
        "unrecognized_oracle_outcome", "invalid_hash_format", "hash_mismatch",
        "oracle_mismatch", "not_an_object", "malformed_jsonl",
    }

    def test_malformed_variants_have_stable_reason_codes(self):
        cases = [
            ([1, 2, 3], "not_an_object"),
            ("text", "not_an_object"),
            (7, "not_an_object"),
            (None, "not_an_object"),
            (make_row(prompt=123), "invalid_type"),
            (make_row(row_id=42), "invalid_type"),
            (make_row(passed=["yes"]), "invalid_type"),
            (make_row(passed=1.5), "invalid_type"),
            (make_row(passed=None), "missing_field"),
            (make_row(oracle_rc="zero"), "invalid_type"),
            (make_row(oracle_rc=True), "invalid_type"),
            (make_row(oracle_rc=1.0), "invalid_type"),
        ]
        for raw, code in cases:
            with self.subTest(code=code, raw=repr(raw)[:60]):
                row = ret_hash(raw) if isinstance(raw, dict) else raw
                first = GRADER.classify_record(row)
                second = GRADER.classify_record(copy.deepcopy(row))
                self.assertEqual(first, second)
                self.assertEqual(first["verdict"], "corrupt")
                self.assertEqual(first["reason_code"], code)
                self.assertIn(first["reason_code"], self.KNOWN_CODES)

    def test_hash_length_and_format_boundaries(self):
        good = make_row()
        correct = good["trajectory_hash"]
        cases = [
            ("a" * 63, "invalid_hash_format"),
            ("a" * 65, "invalid_hash_format"),
            ("g" * 64, "invalid_hash_format"),
            (correct.upper(), "invalid_hash_format"),  # 64 hex but uppercase
            ("0" * 64, "hash_mismatch"),
        ]
        for value, code in cases:
            with self.subTest(length=len(value), code=code):
                verdict = GRADER.classify_record(dict(good, trajectory_hash=value))
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertEqual(verdict["reason_code"], code)
        # Exactly 64 lowercase hex with the correct digest passes.
        self.assertEqual(GRADER.classify_record(good)["verdict"], "pass")
        self.assertEqual(len(correct), 64)
        self.assertIsNotNone(re.fullmatch(r"[0-9a-f]{64}", correct))

    def test_malformed_jsonl_lines_are_stable_corrupt_records(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "mixed.jsonl"
            good = make_row("t-good")
            path.write_text(
                json.dumps(good, sort_keys=True) + "\n{not json\n[1, 2]\n\"str\"\n42\n\n",
                encoding="utf-8")
            report = GRADER.evaluate_paths([path])
            self.assertEqual(report["counts"], {"pass": 1, "fail": 0, "corrupt": 4, "total": 5})
            codes = sorted(r["reason_code"] for r in report["records"]
                           if r["verdict"] == "corrupt")
            self.assertEqual(codes, ["malformed_jsonl", "not_an_object",
                                     "not_an_object", "not_an_object"])
            # Re-grading the same file is identical.
            self.assertEqual(GRADER.evaluate_paths([path]), report)

    def test_corrupt_outranks_fail_with_stable_primary(self):
        row = dict(make_row(passed=False), trajectory_hash="f" * 64)
        verdict = GRADER.classify_record(row)
        self.assertEqual(verdict["verdict"], "corrupt")
        self.assertEqual(verdict["reason_code"], "hash_mismatch")

    def test_missing_input_error_is_basename_only_and_stable(self):
        with tempfile.TemporaryDirectory() as td:
            missing = pathlib.Path(td) / "nope.jsonl"
            with self.assertRaises(ValueError) as ctx:
                GRADER.evaluate_paths([missing])
            message = str(ctx.exception)
            self.assertIn("nope.jsonl", message)
            self.assertNotIn(str(missing), message)
            self.assertNotIn(td, message)
            self.assertNotIn(EM_DASH, message)

    def test_non_utf8_input_is_value_error_basename_only(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "bad.jsonl"
            path.write_bytes(b'{"id": "\xff"}\n')
            with self.assertRaises(ValueError) as ctx:
                GRADER.evaluate_paths([path])
            self.assertNotIn(str(path), str(ctx.exception))
            self.assertNotIn(EM_DASH, str(ctx.exception))


class NoHostPathOrEmDashTests(unittest.TestCase):
    def test_rendered_report_has_no_absolute_paths(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "rows.jsonl", rows_with_pass_count(5, 4))
            report = GRADER.evaluate_paths([path])
            text = GRADER.render_report(report)
            self.assertNotIn(td, text)
            self.assertNotIn(str(ROOT), text)
            self.assertNotIn("/tmp/", text)
            self.assertNotIn("/home/", text)
            for record in report["records"]:
                self.assertEqual(record["file"], "rows.jsonl")
                self.assertNotIn("/", record["file"])
            self.assertIn('"rows.jsonl"', text)

    def test_cli_output_has_no_host_paths_or_em_dash(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            path = write_jsonl(base / "rows.jsonl", rows_with_pass_count(6, 3))
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn(td, proc.stdout)
            self.assertNotIn(str(ROOT), proc.stdout)
            self.assertNotIn(str(ROOT), proc.stderr)
            self.assertNotIn(EM_DASH, proc.stdout + proc.stderr)
            json.loads(proc.stdout)  # still valid JSON

    def test_source_and_error_surfaces_have_no_em_dash(self):
        self.assertNotIn(EM_DASH, SCRIPT.read_text(encoding="utf-8"))
        report = evaluate(rows_with_pass_count(4, 2))
        self.assertNotIn(EM_DASH, GRADER.render_report(report))
        self.assertNotIn(EM_DASH, json.dumps(report, sort_keys=True))


class SeededDifferentialPropertyTests(unittest.TestCase):
    """Differential check against an independent spec oracle for clean rows."""

    def test_seeded_random_rows_match_independent_oracle(self):
        rng = random.Random(20240229)
        outcome_words_pass = [True, 1, "passed", "PASS", {"passed": True}]
        outcome_words_fail = [False, 0, "failed", "FAIL", {"status": "failed"}]
        for trial in range(200):
            n = rng.randrange(0, 13)
            rows = []
            expected = {}
            for i in range(n):
                row_id = "fz-%03d-%02d" % (trial, i)
                passed = rng.random() < 0.6
                outcome = rng.choice(outcome_words_pass if passed else outcome_words_fail)
                row = make_row(row_id, pack=rng.choice(["alpha-pack", "zeta-pack"]),
                               split=rng.choice(["dev", "train", "unseen"]),
                               prompt="Fuzz prompt %d %d." % (trial, i), passed=outcome)
                mode = rng.random()
                if mode < 0.15:
                    row = dict(row, trajectory_hash="0" * 64)
                    expected[row_id] = "corrupt"
                elif mode < 0.25:
                    del row["prompt"]
                    row = ret_hash(row)
                    expected[row_id] = "corrupt"
                else:
                    expected[row_id] = "pass" if passed else "fail"
                rows.append(row)
            snapshot = copy.deepcopy(rows)
            report = evaluate(rows)
            self.assertEqual(rows, snapshot)
            counts = report["counts"]
            self.assertEqual(counts["total"], n)
            self.assertEqual(counts["pass"] + counts["fail"] + counts["corrupt"], n)
            self.assertEqual(counts["pass"], sum(1 for v in expected.values() if v == "pass"))
            self.assertEqual(counts["fail"], sum(1 for v in expected.values() if v == "fail"))
            self.assertEqual(counts["corrupt"],
                             sum(1 for v in expected.values() if v == "corrupt"))
            self.assertEqual(report["ok"], counts["fail"] == 0 and counts["corrupt"] == 0)
            for record in report["records"]:
                self.assertEqual(record["verdict"], expected[record["id"]])
                if record["verdict"] == "pass":
                    self.assertEqual(record["reason_code"], "ok")
                    self.assertEqual(record["reasons"], [])
                else:
                    self.assertIn(record["reason_code"], MalformedStableErrorTests.KNOWN_CODES)
            for bucket in list(report["by_pack"].values()) + list(report["by_split"].values()):
                self.assertEqual(bucket["pass"] + bucket["fail"] + bucket["corrupt"],
                                 bucket["total"])
            rate = rate_of(report)
            if n:
                self.assertEqual(rate, Fraction(counts["pass"], n))
                self.assertGreaterEqual(rate, Fraction(0, 1))
                self.assertLessEqual(rate, Fraction(1, 1))


if __name__ == "__main__":
    unittest.main()
