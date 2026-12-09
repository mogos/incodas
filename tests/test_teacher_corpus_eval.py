"""Tests for sidora/eval_teacher_corpus.py.

Self-contained stdlib-only suite: every fixture is a temp JSONL file
built here (never w01 builder output). Trajectory hashes in fixtures are
computed with the evaluator's own canonical helper so the fixtures are
valid by construction; corruption tests then mutate one field at a time.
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
SCRIPT = ROOT / "sidora" / "eval_teacher_corpus.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("eval_teacher_corpus", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EVAL = _load_module()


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
    row["trajectory_hash"] = EVAL.compute_trajectory_hash(row)
    return row


def ret_hash(row):
    row = dict(row)
    row.pop("trajectory_hash", None)
    row["trajectory_hash"] = EVAL.compute_trajectory_hash(row)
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
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(ROOT),
        env=env,
    )


def clean_rows():
    return [
        make_row("t-001", "alpha-pack", "dev", "Explain semaphore queues briefly.", True),
        make_row("t-002", "alpha-pack", "dev", "Describe lunar irrigation cycles.", False),
        make_row("t-003", "zeta-pack", "unseen", "Summarize violet harbor lantern signals.", True),
    ]


class TeacherCorpusEvalTests(unittest.TestCase):
    def test_help_lists_cli_options(self):
        proc = run_cli(["--help"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--input", "--out", "--strict"):
            self.assertIn(option, proc.stdout)

    def test_compute_hash_excludes_itself_and_ignores_key_order(self):
        row = make_row("t-100", "alpha-pack", "dev", "Order should not matter here.", True)
        shuffled = dict(reversed(list(row.items())))
        self.assertEqual(EVAL.compute_trajectory_hash(row), row["trajectory_hash"])
        self.assertEqual(EVAL.compute_trajectory_hash(shuffled), row["trajectory_hash"])
        tampered = dict(row, prompt="Tampered prompt text entirely.")
        self.assertNotEqual(EVAL.compute_trajectory_hash(tampered), row["trajectory_hash"])

    def test_clean_pass_reports_per_pack_and_per_split(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "clean.jsonl", clean_rows())
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertTrue(report["ok"])
            self.assertEqual(report["total_rows"], 3)
            self.assertEqual(report["counts"]["passed_rows"], 2)
            self.assertEqual(report["counts"]["valid_rows"], 3)
            self.assertEqual(
                report["per_pack"]["alpha-pack"],
                {"count": 2, "passed": 1, "pass_rate": 0.5},
            )
            self.assertEqual(report["per_pack"]["zeta-pack"]["count"], 1)
            self.assertEqual(report["per_pack"]["zeta-pack"]["pass_rate"], 1.0)
            self.assertEqual(report["per_split"]["dev"]["count"], 2)
            self.assertEqual(report["per_split"]["unseen"]["pass_rate"], 1.0)
            self.assertEqual(report["duplicate_ids"], [])
            self.assertEqual(report["cross_split_leakage_count"], 0)
            self.assertEqual(report["hash_mismatches"], [])
            self.assertEqual(report["errors"], [])

    def test_corrupted_hash_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            rows = clean_rows()
            rows[1] = dict(rows[1], trajectory_hash="0" * 64)
            path = write_jsonl(pathlib.Path(td) / "bad.jsonl", rows)
            proc = run_cli(["--input", path])
            self.assertNotEqual(proc.returncode, 0)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertEqual(report["counts"]["hash_mismatch_count"], 1)
            self.assertEqual(len(report["hash_mismatches"]), 1)
            mismatch = report["hash_mismatches"][0]
            self.assertEqual(mismatch["id"], "t-002")
            self.assertEqual(mismatch["actual"], "0" * 64)
            self.assertEqual(mismatch["expected"], clean_rows()[1]["trajectory_hash"])
            codes = [e["code"] for e in report["errors"]]
            self.assertIn("hash_mismatch", codes)

    def test_cross_split_leakage_by_source_hash_detected(self):
        with tempfile.TemporaryDirectory() as td:
            shared_source = _sha("shared oracle source artifact")
            rows = [
                make_row("t-201", "alpha-pack", "dev", "First unique prompt about cranes.", True, source_text="placeholder-a"),
                make_row("t-202", "alpha-pack", "unseen", "Second unrelated prompt about violins.", True, source_text="placeholder-b"),
            ]
            rows[0] = ret_hash(dict(rows[0], source_hash=shared_source))
            rows[1] = ret_hash(dict(rows[1], source_hash=shared_source))
            path = write_jsonl(pathlib.Path(td) / "leak.jsonl", rows)
            proc = run_cli(["--input", path])
            self.assertNotEqual(proc.returncode, 0)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertGreaterEqual(report["cross_split_leakage_count"], 1)
            self.assertIn(shared_source, report["cross_split_leakage"]["source_hashes"])
            self.assertEqual(report["duplicate_ids"], [])

    def test_cross_split_leakage_by_prompt_detected(self):
        with tempfile.TemporaryDirectory() as td:
            rows = [
                make_row("t-301", "alpha-pack", "dev", "Identical prompt reused across splits.", True),
                make_row("t-302", "alpha-pack", "test", "identical   prompt reused across splits.", True),
            ]
            path = write_jsonl(pathlib.Path(td) / "leak2.jsonl", rows)
            proc = run_cli(["--input", path])
            self.assertNotEqual(proc.returncode, 0)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertIn(EVAL.prompt_hash(rows[0]["prompt"]), report["cross_split_leakage"]["prompt_hashes"])

    def test_duplicate_id_detected(self):
        with tempfile.TemporaryDirectory() as td:
            rows = [
                make_row("t-dup", "alpha-pack", "dev", "Prompt one about harbor cranes.", True),
                make_row("t-dup", "alpha-pack", "dev", "Prompt two about lunar greenhouses.", False),
                make_row("t-402", "alpha-pack", "dev", "Prompt three about amber canyons.", True),
            ]
            path = write_jsonl(pathlib.Path(td) / "dup.jsonl", rows)
            proc = run_cli(["--input", path])
            self.assertNotEqual(proc.returncode, 0)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertEqual(report["duplicate_ids"], ["t-dup"])
            self.assertEqual(report["duplicate_id_count"], 1)
            self.assertEqual(report["duplicate_row_count"], 1)
            self.assertEqual(report["cross_split_leakage_count"], 0)

    def test_empty_input_handling(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "empty.jsonl"
            path.write_text("", encoding="utf-8")
            proc = run_cli(["--input", path])
            self.assertNotEqual(proc.returncode, 0)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertTrue(report["empty"])
            self.assertEqual(report["total_rows"], 0)
            self.assertEqual(report["per_pack"], {})
            self.assertEqual(report["per_split"], {})
            codes = [e["code"] for e in report["errors"]]
            self.assertIn("empty_corpus", codes)

    def test_missing_field_and_malformed_jsonl_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            good = make_row("t-501", "alpha-pack", "dev", "A perfectly valid prompt here.", True)
            broken = make_row("t-502", "alpha-pack", "dev", "A prompt missing its hash field.", True)
            del broken["trajectory_hash"]
            path = pathlib.Path(td) / "mixed.jsonl"
            lines = [
                json.dumps(good, sort_keys=True),
                json.dumps(broken, sort_keys=True),
                "{not valid json",
                "[1, 2, 3]",
            ]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            proc = run_cli(["--input", path])
            self.assertNotEqual(proc.returncode, 0)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertEqual(report["total_rows"], 2)
            codes = [e["code"] for e in report["errors"]]
            self.assertIn("missing_field", codes)
            self.assertGreaterEqual(codes.count("malformed_jsonl"), 2)

    def test_missing_file_rejected_with_report(self):
        with tempfile.TemporaryDirectory() as td:
            missing = pathlib.Path(td) / "does-not-exist.jsonl"
            proc = run_cli(["--input", missing])
            self.assertNotEqual(proc.returncode, 0)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            codes = [e["code"] for e in report["errors"]]
            self.assertIn("unreadable_input", codes)
            self.assertNotIn(str(missing), proc.stdout)

    def test_deterministic_report_bytes_stdout_and_out(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            path = write_jsonl(base / "clean.jsonl", clean_rows())
            out_a = base / "report-a.json"
            out_b = base / "report-b.json"
            proc_a = run_cli(["--input", path, "--out", out_a], hashseed="0")
            proc_b = run_cli(["--input", path, "--out", out_b], hashseed="98765")
            self.assertEqual(proc_a.returncode, 0, proc_a.stderr)
            self.assertEqual(proc_b.returncode, 0, proc_b.stderr)
            self.assertEqual(proc_a.stdout, "")
            bytes_a = out_a.read_bytes()
            bytes_b = out_b.read_bytes()
            self.assertEqual(bytes_a, bytes_b)
            proc_stdout = run_cli(["--input", path], hashseed="12345")
            self.assertEqual(proc_stdout.returncode, 0, proc_stdout.stderr)
            self.assertEqual(proc_stdout.stdout.encode("utf-8"), bytes_a)
            # Sorted keys: re-serializing the parsed report must reproduce bytes.
            report = json.loads(bytes_a.decode("utf-8"))
            reserialized = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
            self.assertEqual(bytes_a, reserialized)

    def test_repeatable_input_and_strict_mode(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = clean_rows()
            first = write_jsonl(base / "part-a.jsonl", rows[:2])
            second = write_jsonl(base / "part-b.jsonl", rows[2:])
            proc = run_cli(["--input", first, "--input", second])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["total_rows"], 3)
            reversed_proc = run_cli(["--input", second, "--input", first])
            self.assertEqual(reversed_proc.returncode, 0, reversed_proc.stderr)
            self.assertEqual(reversed_proc.stdout, proc.stdout)

            weird = [make_row("t-601", "alpha-pack", "mystery-split", "Prompt under an odd split name.", True)]
            weird_path = write_jsonl(base / "weird.jsonl", weird)
            lenient = run_cli(["--input", weird_path])
            self.assertEqual(lenient.returncode, 0, lenient.stderr)
            strict = run_cli(["--input", weird_path, "--strict"])
            self.assertNotEqual(strict.returncode, 0)
            strict_report = json.loads(strict.stdout)
            self.assertIn("unknown_split", [e["code"] for e in strict_report["errors"]])

    def test_no_input_files_is_graceful_nonzero(self):
        proc = run_cli([])
        self.assertNotEqual(proc.returncode, 0)
        report = json.loads(proc.stdout)
        self.assertFalse(report["ok"])
        self.assertIn("missing_input", [e["code"] for e in report["errors"]])


if __name__ == "__main__":
    unittest.main()
