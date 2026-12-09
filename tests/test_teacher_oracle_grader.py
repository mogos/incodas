"""Tests for evals/teacher_oracle_grader.py.

Self-contained stdlib unittest suite. Fixtures are temp JSONL files
built here with an independent canonical-hash helper (written from
the schema, not imported from the grader), so a grader that hashes
the wrong payload fails the pass case. Covers pass, oracle fail,
corrupt hash, missing field, empty prompt, malformed types, strict
exit codes, and deterministic ordering.
"""

import copy
import hashlib
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "evals" / "teacher_oracle_grader.py"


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
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True, text=True, timeout=60, cwd=str(ROOT), env=env,
    )


def mixed_rows():
    return [
        make_row("t-001", "alpha-pack", "dev", "Passing prompt about cranes.", True),
        make_row("t-002", "alpha-pack", "dev", "Oracle failed prompt about violins.", False),
        make_row("t-003", "zeta-pack", "unseen", "Passing prompt about lanterns.", True),
    ]


def record_for(report, row_id):
    matches = [r for r in report["records"] if r.get("id") == row_id]
    assert len(matches) == 1, matches
    return matches[0]


class ClassifyRecordTests(unittest.TestCase):
    def test_pass_record(self):
        row = make_row()
        verdict = GRADER.classify_record(row)
        self.assertEqual(verdict["verdict"], "pass")
        self.assertEqual(verdict["reason_code"], "ok")
        self.assertEqual(verdict["reasons"], [])
        self.assertEqual(verdict["expected_trajectory_hash"], row["trajectory_hash"])
        self.assertEqual(verdict["actual_trajectory_hash"], row["trajectory_hash"])

    def test_module_hash_matches_independent_hash(self):
        row = make_row("t-hash", extra_field={"nested": [1, 2, 3]})
        self.assertEqual(GRADER.compute_trajectory_hash(row), independent_hash(row))
        self.assertEqual(GRADER.compute_trajectory_hash(row), row["trajectory_hash"])

    def test_oracle_fail_record(self):
        row = make_row(passed=False)
        verdict = GRADER.classify_record(row)
        self.assertEqual(verdict["verdict"], "fail")
        self.assertEqual(verdict["reason_code"], "oracle_mismatch")
        self.assertIn("oracle_mismatch:oracle_outcome_not_pass", verdict["reasons"])

    def test_oracle_fail_word_and_dict_outcomes(self):
        for outcome in ("failed", "FAIL", 0, {"passed": False}, {"status": "failed"}):
            with self.subTest(outcome=outcome):
                verdict = GRADER.classify_record(make_row(passed=outcome))
                self.assertEqual(verdict["verdict"], "fail")

    def test_oracle_pass_word_and_dict_outcomes(self):
        for outcome in ("passed", "PASS", 1, {"passed": True}, {"outcome": "ok"}):
            with self.subTest(outcome=outcome):
                verdict = GRADER.classify_record(make_row(passed=outcome))
                self.assertEqual(verdict["verdict"], "pass")

    def test_oracle_inconsistent_fields_are_fail(self):
        row = make_row(passed=True, oracle_rc=3)
        verdict = GRADER.classify_record(row)
        self.assertEqual(verdict["verdict"], "fail")
        self.assertEqual(verdict["reason_code"], "oracle_mismatch")
        self.assertIn("oracle_mismatch:inconsistent_field:oracle_rc", verdict["reasons"])
        row2 = make_row(passed=False, expected_outcome=True)
        self.assertEqual(GRADER.classify_record(row2)["verdict"], "fail")

    def test_corrupt_hash(self):
        row = dict(make_row(), trajectory_hash="0" * 64)
        verdict = GRADER.classify_record(row)
        self.assertEqual(verdict["verdict"], "corrupt")
        self.assertEqual(verdict["reason_code"], "hash_mismatch")
        self.assertEqual(verdict["expected_trajectory_hash"], independent_hash(row))
        self.assertEqual(verdict["actual_trajectory_hash"], "0" * 64)

    def test_corrupt_tampered_field_breaks_hash(self):
        row = dict(make_row(), prompt="Tampered after hashing entirely.")
        verdict = GRADER.classify_record(row)
        self.assertEqual(verdict["verdict"], "corrupt")
        self.assertIn("hash_mismatch", verdict["reasons"])

    def test_missing_field_is_corrupt(self):
        for field in GRADER.REQUIRED_FIELDS:
            with self.subTest(field=field):
                row = make_row()
                row.pop(field)
                # Rehash so only the missing-field defect remains.
                if field != "trajectory_hash":
                    row = ret_hash(row)
                verdict = GRADER.classify_record(row)
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertEqual(verdict["reason_code"], "missing_field")
                self.assertIn("missing_field:" + field, verdict["reasons"])

    def test_empty_prompt_is_corrupt(self):
        for prompt in ("", "   ", "\t\n"):
            with self.subTest(prompt=repr(prompt)):
                verdict = GRADER.classify_record(make_row(prompt=prompt))
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertEqual(verdict["reason_code"], "empty_prompt")
                self.assertIn("empty_prompt", verdict["reasons"])

    def test_malformed_types_are_corrupt(self):
        cases = [
            make_row(prompt=123),
            make_row(row_id=42),
            make_row(passed=["yes"]),
            make_row(passed=None),
            make_row(passed="maybe"),
            make_row(oracle_rc="zero"),
        ]
        for row in cases:
            with self.subTest(row=row):
                verdict = GRADER.classify_record(ret_hash(row))
                self.assertEqual(verdict["verdict"], "corrupt")

    def test_non_object_record_is_corrupt(self):
        for row in ([1, 2, 3], "text", 7, None):
            with self.subTest(row=row):
                verdict = GRADER.classify_record(row)
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertEqual(verdict["reason_code"], "not_an_object")

    def test_corrupt_outranks_fail(self):
        # Oracle says fail AND the hash is wrong: corrupt must win.
        row = dict(make_row(passed=False), trajectory_hash="f" * 64)
        verdict = GRADER.classify_record(row)
        self.assertEqual(verdict["verdict"], "corrupt")
        self.assertEqual(verdict["reason_code"], "hash_mismatch")

    def test_input_not_mutated(self):
        row = make_row(passed=True, extra={"deep": [1, 2]})
        snapshot = copy.deepcopy(row)
        GRADER.classify_record(row)
        GRADER.compute_trajectory_hash(row)
        self.assertEqual(row, snapshot)


class CliReportTests(unittest.TestCase):
    def test_help_lists_options(self):
        proc = run_cli(["--help"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--input", "--out", "--strict"):
            self.assertIn(option, proc.stdout)

    def test_pass_report_counts_by_pack_split_verdict(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "rows.jsonl", mixed_rows())
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report["counts"], {"pass": 2, "fail": 1, "corrupt": 0, "total": 3})
            self.assertEqual(report["by_verdict"], {"pass": 2, "fail": 1, "corrupt": 0})
            self.assertEqual(report["by_pack"]["alpha-pack"], {"pass": 1, "fail": 1, "corrupt": 0, "total": 2})
            self.assertEqual(report["by_pack"]["zeta-pack"], {"pass": 1, "fail": 0, "corrupt": 0, "total": 1})
            self.assertEqual(report["by_split"]["dev"]["total"], 2)
            self.assertEqual(report["by_split"]["unseen"]["pass"], 1)
            self.assertFalse(report["ok"])  # one fail record present
            self.assertEqual(record_for(report, "t-001")["verdict"], "pass")
            self.assertEqual(record_for(report, "t-002")["verdict"], "fail")
            self.assertNotIn(td, proc.stdout)  # no absolute paths leak

    def test_corrupt_hash_report(self):
        with tempfile.TemporaryDirectory() as td:
            rows = mixed_rows()
            rows[0] = dict(rows[0], trajectory_hash="0" * 64)
            path = write_jsonl(pathlib.Path(td) / "rows.jsonl", rows)
            report = json.loads(run_cli(["--input", path]).stdout)
            self.assertEqual(report["counts"]["corrupt"], 1)
            rec = record_for(report, "t-001")
            self.assertEqual(rec["verdict"], "corrupt")
            self.assertEqual(rec["reason_code"], "hash_mismatch")
            self.assertEqual(rec["expected_trajectory_hash"], independent_hash(rows[0]))

    def test_missing_field_and_empty_prompt_report(self):
        with tempfile.TemporaryDirectory() as td:
            missing = make_row("t-missing")
            del missing["prompt"]
            empty = make_row("t-empty", prompt="")
            path = write_jsonl(pathlib.Path(td) / "rows.jsonl", [missing, empty, make_row("t-ok")])
            report = json.loads(run_cli(["--input", path]).stdout)
            self.assertEqual(report["counts"], {"pass": 1, "fail": 0, "corrupt": 2, "total": 3})
            self.assertEqual(record_for(report, "t-missing")["reason_code"], "missing_field")
            self.assertEqual(record_for(report, "t-empty")["reason_code"], "empty_prompt")

    def test_malformed_jsonl_line_is_corrupt_record(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "rows.jsonl"
            good = make_row("t-good")
            path.write_text(json.dumps(good, sort_keys=True) + "\n{not json\n[1, 2]\n", encoding="utf-8")
            report = json.loads(run_cli(["--input", path]).stdout)
            self.assertEqual(report["counts"], {"pass": 1, "fail": 0, "corrupt": 2, "total": 3})
            codes = sorted(r["reason_code"] for r in report["records"] if r["verdict"] == "corrupt")
            self.assertEqual(codes, ["malformed_jsonl", "not_an_object"])

    def test_strict_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            clean = write_jsonl(pathlib.Path(td) / "clean.jsonl", [make_row("t-1")])
            self.assertEqual(run_cli(["--input", clean]).returncode, 0)
            self.assertEqual(run_cli(["--input", clean, "--strict"]).returncode, 0)
            failing = write_jsonl(pathlib.Path(td) / "fail.jsonl", [make_row("t-2", passed=False)])
            self.assertEqual(run_cli(["--input", failing]).returncode, 0)
            self.assertEqual(run_cli(["--input", failing, "--strict"]).returncode, 1)
            corrupt = write_jsonl(pathlib.Path(td) / "corrupt.jsonl",
                                  [dict(make_row("t-3"), trajectory_hash="0" * 64)])
            self.assertEqual(run_cli(["--input", corrupt]).returncode, 0)
            self.assertEqual(run_cli(["--input", corrupt, "--strict"]).returncode, 1)

    def test_missing_input_file_exits_nonzero_without_report(self):
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "report.json"
            missing = pathlib.Path(td) / "does-not-exist.jsonl"
            proc = run_cli(["--input", missing, "--out", out])
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(out.exists())
            self.assertNotIn(str(missing), proc.stdout + proc.stderr)

    def test_deterministic_ordering_under_row_shuffle(self):
        with tempfile.TemporaryDirectory() as td:
            rows = mixed_rows() + [
                dict(make_row("t-004", "zeta-pack", "dev", "Corrupt prompt here.", True),
                     trajectory_hash="0" * 64),
                make_row("t-005", "alpha-pack", "unseen", "Another passing prompt.", True),
            ]
            forward = write_jsonl(pathlib.Path(td) / "forward.jsonl", rows)
            backward = write_jsonl(pathlib.Path(td) / "backward.jsonl", list(reversed(rows)))
            report_f = json.loads(run_cli(["--input", forward], hashseed="0").stdout)
            report_b = json.loads(run_cli(["--input", backward], hashseed="98765").stdout)
            for key in ("counts", "by_pack", "by_split", "by_verdict"):
                self.assertEqual(report_f[key], report_b[key], key)
            strip_pos = lambda recs: [
                {k: v for k, v in r.items() if k not in ("line", "file")} for r in recs
            ]
            self.assertEqual(strip_pos(report_f["records"]), strip_pos(report_b["records"]))
            sort_keys = [(r["pack"] or "", r["split"] or "", r["id"] or "") for r in report_f["records"]]
            self.assertEqual(sort_keys, sorted(sort_keys))
            self.assertEqual(list(report_f["by_pack"].keys()), sorted(report_f["by_pack"].keys()))
            self.assertEqual(list(report_f["by_split"].keys()), sorted(report_f["by_split"].keys()))

    def test_out_file_byte_identical_across_runs(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            path = write_jsonl(base / "rows.jsonl", mixed_rows())
            out_a, out_b = base / "a" / "report.json", base / "b" / "report.json"
            proc_a = run_cli(["--input", path, "--out", out_a], hashseed="0")
            proc_b = run_cli(["--input", path, "--out", out_b], hashseed="424242")
            self.assertEqual(proc_a.returncode, 0, proc_a.stderr)
            self.assertEqual(proc_b.returncode, 0, proc_b.stderr)
            self.assertEqual(proc_a.stdout, "")
            self.assertEqual(out_a.read_bytes(), out_b.read_bytes())
            self.assertTrue(out_a.read_bytes().endswith(b"\n"))

    def test_no_em_dash_in_grader_source(self):
        self.assertNotIn("\u2014", SCRIPT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
