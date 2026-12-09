"""End-to-end receipt tests for evals/teacher_e2e_receipt.py.

Stdlib unittest only.  Every fixture lives under a hermetic
TemporaryDirectory: one tiny pack (manifest, dev and unseen bench
rows, a passing dev receipt, and two layer files) plus a separate
work directory per run.  The real repository corpus files are never
read as corpus input and never written.

Covered contracts:
- happy path: all four stages pass, exact record counts and stage
  hashes, receipt self-hash verifies, export manifest arithmetic;
- determinism: two runs into different work directories under
  different PYTHONHASHSEED values produce byte-identical receipts
  with no timestamps and no absolute paths;
- tampered record: mutating a corpus row after build (stale hash)
  fails the gate, skips downstream stages, verdict fail, exit 1;
- missing stage: a missing gate (or build) script fails closed
  with a written fail receipt and skipped downstream stages;
- a missing corpus root fails the build stage closed.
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
SCRIPT = ROOT / "evals" / "teacher_e2e_receipt.py"

LAYER_BODIES = {
    "00-persona": "# Persona\n\nAct as the harbor crane specialist.\n",
    "01-rules": "# Rules\n\n- Never exceed the semaphore limit.\n- Log every lift.\n",
}
DEV_RECORDS = [
    {
        "id": "d1",
        "prompt": "Explain semaphore queues for harbor cranes briefly.",
        "oracle_kind": "python_exec",
        "oracle_spec": {"test_code": "assert True"},
    },
    {
        "id": "d2",
        "prompt": "Describe lunar greenhouse irrigation cycles clearly.",
        "oracle_kind": "python_exec",
        "oracle_spec": {"test_code": "assert True"},
    },
]
UNSEEN_RECORDS = [
    {
        "id": "u1",
        "prompt": "Quantum lanterns orbit violet harbor surveillance engines.",
        "oracle_kind": "python_exec",
        "oracle_spec": {"test_code": "assert True"},
    },
]
RECEIPT_DEV = {
    "adapted": {
        "results": [
            {"id": "d1", "passed": True, "detail": "ok", "infra_error": False},
            {"id": "d2", "passed": True, "detail": "ok", "infra_error": False},
        ]
    }
}
EXPECTED_TRAJECTORIES = 4  # 2 dev tasks + 2 layer rules, one pack.


def _load_module():
    spec = importlib.util.spec_from_file_location("teacher_e2e_receipt", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECEIPT = _load_module()


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")
    return path


def _make_root(base):
    root = pathlib.Path(base) / "incodas"
    pack = root / "alpha-pack"
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    (pack / "manifest.json").write_text(
        json.dumps({"slug": "alpha-pack"}), encoding="utf-8")
    _write_jsonl(pack / "bench" / "dev.jsonl", DEV_RECORDS)
    _write_jsonl(pack / "bench" / "unseen.jsonl", UNSEEN_RECORDS)
    (pack / "EVAL-RECEIPT-dev.json").write_text(
        json.dumps(RECEIPT_DEV), encoding="utf-8")
    for stem, body in LAYER_BODIES.items():
        layer_path = pack / "layers" / (stem + ".md")
        layer_path.parent.mkdir(parents=True, exist_ok=True)
        layer_path.write_text(body, encoding="utf-8")
    return root


def _snapshot_tree(root):
    return {
        str(p.relative_to(root)): _sha_bytes(p.read_bytes())
        for p in sorted(pathlib.Path(root).rglob("*"))
        if p.is_file()
    }


def _run_cli(args, cwd, hashseed="0"):
    env = dict(os.environ)
    env.pop("SOURCE_DATE_EPOCH", None)
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True, text=True, timeout=120,
        cwd=str(cwd), env=env,
    )


def _stages_by_name(receipt):
    return {stage["name"]: stage for stage in receipt["stages"]}


class TeacherE2EReceiptTests(unittest.TestCase):
    def test_help_lists_cli_options(self):
        proc = _run_cli(["--help"], ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--root", "--work-dir", "--out", "--seed",
                       "--sft-seed", "--min-pass-rate", "--gate-script"):
            self.assertIn(option, proc.stdout)

    def test_happy_path_all_stages_pass_with_exact_counts(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            before = _snapshot_tree(root)
            work = base / "work"
            receipt, exit_code = RECEIPT.run_e2e_receipt(root, work)
            self.assertEqual(exit_code, 0)
            self.assertEqual(receipt["verdict"], "pass")
            self.assertTrue(receipt["ok"])
            self.assertEqual(receipt["exit_code"], 0)
            self.assertEqual(receipt["schema"], "mogos.teacher-e2e-receipt/1")
            self.assertEqual(receipt["packs"], ["alpha-pack"])
            self.assertEqual(
                [s["name"] for s in receipt["stages"]],
                ["build", "gate", "oracle_grader", "export_sft"],
            )
            stages = _stages_by_name(receipt)
            for name, stage in stages.items():
                self.assertEqual(stage["status"], "pass", name)
                self.assertEqual(stage["exit_code"], 0, name)
                self.assertEqual(len(stage["stage_hash"]), 64, name)
                self.assertEqual(stage["stage_hash"], receipt["stage_hashes"][name], name)
                summary = {k: stage[k] for k in
                           ("detail", "name", "output_file", "output_sha256",
                            "record_counts", "status")}
                self.assertEqual(stage["stage_hash"],
                                 RECEIPT.sha256_text(RECEIPT.canonical_json(summary)),
                                 name)
            self.assertEqual(stages["build"]["record_counts"],
                             {"leaked_blocked": 0, "packs": 1,
                              "trajectories": EXPECTED_TRAJECTORIES})
            self.assertEqual(stages["gate"]["record_counts"]["pass"],
                             EXPECTED_TRAJECTORIES)
            self.assertEqual(stages["gate"]["record_counts"]["total"],
                             EXPECTED_TRAJECTORIES)
            self.assertEqual(stages["oracle_grader"]["record_counts"],
                             {"corrupt": 0, "fail": 0, "pass": EXPECTED_TRAJECTORIES,
                              "total": EXPECTED_TRAJECTORIES})
            self.assertEqual(stages["export_sft"]["record_counts"],
                             {"deduped": 0, "dropped": 0,
                              "in": EXPECTED_TRAJECTORIES, "leaked": 0,
                              "out": EXPECTED_TRAJECTORIES})
            # Canonical hashes tie receipt stages to bytes on disk.
            corpus = work / "teacher_corpus_v2.jsonl"
            sft = work / "teacher_sft.jsonl"
            self.assertEqual(receipt["corpus_sha256"], _sha_bytes(corpus.read_bytes()))
            self.assertEqual(receipt["sft_sha256"], _sha_bytes(sft.read_bytes()))
            self.assertEqual(stages["build"]["output_sha256"], receipt["corpus_sha256"])
            self.assertEqual(stages["export_sft"]["output_sha256"], receipt["sft_sha256"])
            manifest = json.loads(
                pathlib.Path(str(sft) + ".stats.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["output_sha256"], receipt["sft_sha256"])
            self.assertEqual(manifest["in"],
                             manifest["dropped"] + manifest["leaked"]
                             + manifest["deduped"] + manifest["out"])
            # Self-hash verifies against the canonical receipt payload.
            self.assertEqual(receipt["receipt_hash"],
                             RECEIPT.compute_receipt_hash(receipt))
            # The corpus fixture itself was not mutated by the run.
            self.assertEqual(_snapshot_tree(root), before)

    def test_happy_path_determinism_across_two_cli_runs(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            receipts = []
            for label, hashseed in (("run-a", "0"), ("run-b", "98765")):
                work = base / label / "work"
                out = base / label / "receipt.json"
                proc = _run_cli(
                    ["--root", root, "--work-dir", work, "--out", out],
                    base, hashseed=hashseed,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
                self.assertIn("TEACHER_E2E_RECEIPT verdict=pass", proc.stdout)
                receipts.append(out.read_bytes())
            self.assertEqual(receipts[0], receipts[1])
            text = receipts[0].decode("utf-8")
            self.assertNotIn(str(base), text)
            self.assertNotIn(str(root), text)
            parsed = json.loads(text)
            self.assertEqual(parsed["verdict"], "pass")
            for forbidden in ("timestamp", "created_at", "generated_at"):
                self.assertNotIn(forbidden, text)
            # Sorted-key serialization round-trips byte-identically.
            self.assertEqual(
                text,
                json.dumps(parsed, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            )

    def test_tampered_record_fails_closed_at_gate(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            work = base / "work"

            def tamper(corpus_path):
                rows = [json.loads(line) for line in
                        pathlib.Path(corpus_path).read_text(encoding="utf-8").splitlines()
                        if line.strip()]
                rows[0]["prompt"] = "Tampered prompt that was never built."
                pathlib.Path(corpus_path).write_text(
                    "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
                            for r in rows),
                    encoding="utf-8",
                )

            receipt, exit_code = RECEIPT.run_e2e_receipt(
                root, work, after_build=tamper)
            self.assertEqual(exit_code, 1)
            self.assertEqual(receipt["verdict"], "fail")
            self.assertFalse(receipt["ok"])
            stages = _stages_by_name(receipt)
            self.assertEqual(stages["build"]["status"], "pass")
            self.assertEqual(stages["gate"]["status"], "fail")
            self.assertEqual(stages["gate"]["detail"], "gate_failed")
            self.assertGreaterEqual(stages["gate"]["record_counts"].get("corrupt", 0), 1)
            for downstream in ("oracle_grader", "export_sft"):
                self.assertEqual(stages[downstream]["status"], "fail", downstream)
                self.assertEqual(stages[downstream]["detail"],
                                 "skipped_due_to_prior_failure", downstream)
                self.assertIsNone(stages[downstream]["stage_hash"], downstream)
            self.assertIsNone(receipt["sft_sha256"])
            self.assertEqual(receipt["receipt_hash"],
                             RECEIPT.compute_receipt_hash(receipt))
            self.assertNotIn(str(base), RECEIPT.render_receipt(receipt))

    def test_missing_gate_stage_fails_closed_via_cli(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            out = base / "receipt.json"
            proc = _run_cli(
                ["--root", root, "--work-dir", base / "work", "--out", out,
                 "--gate-script", base / "no_such_gate.py"],
                base,
            )
            self.assertEqual(proc.returncode, 1, proc.stderr)
            self.assertIn("TEACHER_E2E_RECEIPT verdict=fail", proc.stdout)
            self.assertTrue(out.is_file())
            receipt = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(receipt["verdict"], "fail")
            self.assertEqual(receipt["exit_code"], 1)
            stages = _stages_by_name(receipt)
            self.assertEqual(stages["build"]["status"], "pass")
            self.assertEqual(stages["gate"]["status"], "fail")
            self.assertIn("missing_stage_script:no_such_gate.py",
                          stages["gate"]["detail"])
            self.assertEqual(stages["oracle_grader"]["detail"],
                             "skipped_due_to_prior_failure")
            self.assertEqual(stages["export_sft"]["detail"],
                             "skipped_due_to_prior_failure")
            self.assertNotIn(str(base), out.read_text(encoding="utf-8"))

    def test_missing_build_stage_and_missing_root_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            # Missing build script: build fails, everything downstream skips.
            receipt, exit_code = RECEIPT.run_e2e_receipt(
                root, base / "w1",
                scripts={"build": base / "no_such_build.py"})
            self.assertEqual(exit_code, 1)
            self.assertEqual(receipt["verdict"], "fail")
            stages = _stages_by_name(receipt)
            self.assertIn("missing_stage_script:no_such_build.py",
                          stages["build"]["detail"])
            for downstream in ("gate", "oracle_grader", "export_sft"):
                self.assertEqual(stages[downstream]["detail"],
                                 "skipped_due_to_prior_failure", downstream)
            # Missing root: the real builder refuses, receipt still fails closed.
            receipt2, exit_code2 = RECEIPT.run_e2e_receipt(
                base / "no_such_root", base / "w2")
            self.assertEqual(exit_code2, 1)
            self.assertEqual(receipt2["verdict"], "fail")
            stages2 = _stages_by_name(receipt2)
            self.assertEqual(stages2["build"]["status"], "fail")
            self.assertNotIn(str(base), RECEIPT.render_receipt(receipt2))

    def test_cli_stdout_receipt_without_out_path(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            proc = _run_cli(
                ["--root", root, "--work-dir", base / "work"], base)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            parsed = json.loads(proc.stdout)
            self.assertEqual(parsed["verdict"], "pass")
            self.assertEqual(parsed["receipt_hash"],
                             RECEIPT.compute_receipt_hash(parsed))


if __name__ == "__main__":
    unittest.main()
