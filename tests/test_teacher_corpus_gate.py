"""Tests for evals/teacher_corpus_gate.py.

Self-contained stdlib-only suite.  Fixtures are temp JSONL files built
here; trajectory hashes come from the gate's own re-exported canonical
helper (which is the oracle grader's helper) so clean fixtures are
valid by construction and adversarial fixtures mutate one property
at a time before rehashing where the mutation is not the hash itself.
"""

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
SCRIPT = ROOT / "evals" / "teacher_corpus_gate.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("teacher_corpus_gate", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GATE = _load_module()


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_row(row_id, pack, split, prompt, passed, source_text=None):
    row = {
        "id": row_id,
        "pack": pack,
        "split": split,
        "prompt": prompt,
        "oracle_outcome": passed,
        "source_hash": _sha(source_text if source_text is not None else "source:" + row_id),
    }
    row["trajectory_hash"] = GATE.compute_trajectory_hash(row)
    return row


def ret_hash(row):
    row = dict(row)
    row.pop("trajectory_hash", None)
    row["trajectory_hash"] = GATE.compute_trajectory_hash(row)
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
        capture_output=True, text=True, timeout=120,
        cwd=str(ROOT), env=env,
    )


def clean_rows():
    return [
        make_row("t-001", "alpha-pack", "dev", "Explain semaphore queues briefly.", True),
        make_row("t-002", "alpha-pack", "dev", "Describe lunar irrigation cycles.", True),
        make_row("t-003", "zeta-pack", "unseen", "Summarize violet harbor lantern signals.", True),
    ]


class TeacherCorpusGateTests(unittest.TestCase):
    def test_help_lists_cli_options(self):
        proc = run_cli(["--help"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--input", "--report", "--min-pass-rate"):
            self.assertIn(option, proc.stdout)

    def test_clean_fixture_passes_exit_0(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "clean.jsonl", clean_rows())
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertTrue(report["ok"])
            self.assertEqual(report["exit_code"], 0)
            self.assertEqual(report["schema"], "mogos.teacher-corpus-gate/1")
            self.assertEqual(report["total_rows"], 3)
            self.assertEqual(report["counts"], {"pass": 3, "fail": 0, "corrupt": 0, "total": 3})
            self.assertEqual(report["oracle_pass_rate"], 1.0)
            self.assertEqual(report["min_pass_rate"], GATE.DEFAULT_MIN_PASS_RATE)
            self.assertEqual(report["duplicate_ids"], [])
            self.assertEqual(report["cross_split_leakage"]["count"], 0)
            self.assertEqual(report["dev_unseen_leakage"]["count"], 0)
            self.assertEqual(report["malformed_errors"], [])
            for name, gate in report["gates"].items():
                self.assertTrue(gate["passed"], name)

    def test_leaked_unseen_prompt_fails_exit_1(self):
        with tempfile.TemporaryDirectory() as td:
            rows = [
                make_row("t-101", "alpha-pack", "dev", "Identical prompt reused across splits.", True),
                make_row("t-102", "alpha-pack", "unseen", "identical   prompt reused across splits.", True),
            ]
            path = write_jsonl(pathlib.Path(td) / "leak.jsonl", rows)
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertEqual(report["exit_code"], 1)
            self.assertFalse(report["gates"]["leakage"]["passed"])
            self.assertFalse(report["gates"]["dev_unseen_leakage"]["passed"])
            self.assertGreaterEqual(report["dev_unseen_leakage"]["count"], 1)
            self.assertIn(GATE.prompt_hash(rows[0]["prompt"]),
                          report["cross_split_leakage"]["prompt_hashes"])
            # Leakage is the only failing gate: rows are otherwise valid.
            self.assertTrue(report["gates"]["schema"]["passed"])
            self.assertTrue(report["gates"]["oracle_pass_rate"]["passed"])

    def test_low_oracle_pass_rate_fails_exit_1(self):
        with tempfile.TemporaryDirectory() as td:
            rows = [
                make_row("t-201", "alpha-pack", "dev", "Prompt about harbor cranes one.", True),
                make_row("t-202", "alpha-pack", "dev", "Prompt about harbor cranes two.", False),
                make_row("t-203", "alpha-pack", "dev", "Prompt about harbor cranes three.", False),
                make_row("t-204", "alpha-pack", "dev", "Prompt about harbor cranes four.", False),
            ]
            path = write_jsonl(pathlib.Path(td) / "low.jsonl", rows)
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertEqual(report["oracle_pass_rate"], 0.25)
            self.assertFalse(report["gates"]["oracle_pass_rate"]["passed"])
            self.assertEqual(report["gates"]["oracle_pass_rate"]["passed_rows"], 1)
            self.assertTrue(report["gates"]["schema"]["passed"])
            self.assertTrue(report["gates"]["leakage"]["passed"])

    def test_custom_threshold_relaxes_pass_rate_gate(self):
        with tempfile.TemporaryDirectory() as td:
            rows = [
                make_row("t-301", "alpha-pack", "dev", "Passing prompt about amber canyons.", True),
                make_row("t-302", "alpha-pack", "dev", "Failing prompt about amber canyons.", False),
            ]
            path = write_jsonl(pathlib.Path(td) / "half.jsonl", rows)
            strict = run_cli(["--input", path])
            self.assertEqual(strict.returncode, 1, strict.stderr)
            relaxed = run_cli(["--input", path, "--min-pass-rate", "0.5"])
            self.assertEqual(relaxed.returncode, 0, relaxed.stderr)
            report = json.loads(relaxed.stdout)
            self.assertEqual(report["min_pass_rate"], 0.5)
            self.assertEqual(report["oracle_pass_rate"], 0.5)
            self.assertTrue(report["gates"]["oracle_pass_rate"]["passed"])

    def test_duplicate_ids_fail_exit_1(self):
        with tempfile.TemporaryDirectory() as td:
            rows = [
                make_row("t-dup", "alpha-pack", "dev", "Prompt one about violet harbors.", True),
                make_row("t-dup", "alpha-pack", "dev", "Prompt two about violet harbors.", True),
                make_row("t-402", "alpha-pack", "dev", "Prompt three about violet harbors.", True),
            ]
            path = write_jsonl(pathlib.Path(td) / "dup.jsonl", rows)
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertEqual(report["duplicate_ids"], ["t-dup"])
            self.assertFalse(report["gates"]["duplicate_ids"]["passed"])
            self.assertEqual(report["cross_split_leakage"]["count"], 0)

    def test_malformed_jsonl_exits_2_with_report(self):
        with tempfile.TemporaryDirectory() as td:
            good = make_row("t-501", "alpha-pack", "dev", "A perfectly valid prompt here.", True)
            path = pathlib.Path(td) / "broken.jsonl"
            path.write_text(json.dumps(good, sort_keys=True) + "\n{not valid json\n", encoding="utf-8")
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 2, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertEqual(report["exit_code"], 2)
            self.assertEqual(report["total_rows"], 1)
            codes = [e["code"] for e in report["malformed_errors"]]
            self.assertIn("malformed_jsonl", codes)

    def test_missing_file_and_empty_corpus_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            missing = run_cli(["--input", pathlib.Path(td) / "nope.jsonl"])
            self.assertEqual(missing.returncode, 2, missing.stderr)
            missing_report = json.loads(missing.stdout)
            self.assertIn("unreadable_input", [e["code"] for e in missing_report["malformed_errors"]])
            self.assertNotIn(str(td), missing.stdout)

            empty = pathlib.Path(td) / "empty.jsonl"
            empty.write_text("", encoding="utf-8")
            proc = run_cli(["--input", empty])
            self.assertEqual(proc.returncode, 2, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report["exit_code"], 2)
            self.assertIn("empty_corpus", [e["code"] for e in report["malformed_errors"]])

    def test_schema_and_determinism_failures_exit_1_not_2(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            missing_field = make_row("t-601", "alpha-pack", "dev", "Prompt missing a field.", True)
            del missing_field["prompt"]
            missing_field = ret_hash(missing_field) if "trajectory_hash" in missing_field else missing_field
            path = write_jsonl(base / "schema.jsonl", [missing_field])
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertFalse(report["gates"]["schema"]["passed"])
            self.assertEqual(report["malformed_errors"], [])

            tampered = make_row("t-602", "alpha-pack", "dev", "Prompt with a stale hash.", True)
            tampered["trajectory_hash"] = "0" * 64
            path2 = write_jsonl(base / "hash.jsonl", [tampered])
            proc2 = run_cli(["--input", path2])
            self.assertEqual(proc2.returncode, 1, proc2.stderr)
            report2 = json.loads(proc2.stdout)
            self.assertFalse(report2["gates"]["determinism"]["passed"])
            self.assertFalse(report2["gates"]["schema"]["passed"])
            self.assertIn("hash_mismatch", [e["code"] for e in report2["determinism_errors"]])

    def test_report_path_and_deterministic_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            path = write_jsonl(base / "clean.jsonl", clean_rows())
            out_a = base / "report-a.json"
            out_b = base / "report-b.json"
            proc_a = run_cli(["--input", path, "--report", out_a], hashseed="0")
            proc_b = run_cli(["--input", path, "--out", out_b], hashseed="98765")
            self.assertEqual(proc_a.returncode, 0, proc_a.stderr)
            self.assertEqual(proc_b.returncode, 0, proc_b.stderr)
            self.assertEqual(proc_a.stdout, "")
            self.assertEqual(out_a.read_bytes(), out_b.read_bytes())
            report = json.loads(out_a.read_text(encoding="utf-8"))
            self.assertTrue(report["ok"])
            self.assertNotIn(str(base), out_a.read_text(encoding="utf-8"))
            for key in ("gates", "counts", "duplicate_ids", "oracle_pass_rate",
                        "min_pass_rate", "cross_split_leakage", "dev_unseen_leakage",
                        "malformed_errors", "records", "inputs"):
                self.assertIn(key, report)

    def test_in_process_api_matches_cli(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "clean.jsonl", clean_rows())
            report = GATE.evaluate_corpus([path])
            self.assertEqual(report["exit_code"], 0)
            self.assertTrue(report["ok"])
            self.assertEqual(GATE.DEFAULT_MIN_PASS_RATE, GATE.MIN_PASS_RATE)
            self.assertEqual(GATE.compute_trajectory_hash(clean_rows()[0]),
                             clean_rows()[0]["trajectory_hash"])


if __name__ == "__main__":
    unittest.main()
