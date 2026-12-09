"""End-to-end determinism tests for evals/teacher_e2e_receipt.py.

These tests complement tests/test_teacher_e2e_receipt.py (happy-path
counts, CLI surface, missing-stage fail-closed behavior) with the
determinism contracts from docs/TEACHER-DISTILLATION-RUNBOOK-V2.md
applied to the real chained receipt flow (build, gate, oracle
grader, SFT export) on a hermetic seeded tempfile fixture:

- two runs over the identical fixture into different work
  directories produce byte-identical receipts (schema keys, stage
  ordering, verdicts, stage hashes, receipt self-hash, corpus and
  SFT hashes);
- bench record key order and bench row order cannot change the
  receipt (canonical JSON plus sorted consumption in the builder);
- the builder seed is interface parity only (corpus, SFT, and stage
  hashes are seed-invariant), while the SFT export seed is the one
  axis that legitimately reorders SFT rows;
- no absolute host path, timestamp field, or U+2014 character leaks
  into the rendered receipt or any work artifact;
- a mutated fixture changes the verdict: a record leaked across
  splits with a freshly recomputed valid trajectory hash is caught
  only by the gate leakage check, and a record missing a required
  field is caught as corrupt at the gate, both fail-closed with
  downstream stages skipped;
- empty-fixture boundaries (an empty root and a manifest-only pack)
  fail closed deterministically instead of passing or crashing.

Stdlib unittest only. No network. Every fixture and work directory
lives under a TemporaryDirectory that is cleaned up on exit, and
the repository corpus files are never read as input or written.
"""

import hashlib
import importlib.util
import json
import pathlib
import re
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

EXPECTED_RECEIPT_KEYS = {
    "corpus_file",
    "corpus_sha256",
    "exit_code",
    "min_pass_rate",
    "ok",
    "packs",
    "receipt_hash",
    "record_counts",
    "schema",
    "seed",
    "sft_file",
    "sft_seed",
    "sft_sha256",
    "stage_hashes",
    "stages",
    "verdict",
}
EXPECTED_STAGE_KEYS = {
    "detail",
    "exit_code",
    "name",
    "output_file",
    "output_sha256",
    "record_counts",
    "stage_hash",
    "status",
}
EXPECTED_STAGE_ORDER = ["build", "gate", "oracle_grader", "export_sft"]
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
EM_DASH = "\u2014"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "teacher_e2e_receipt_determinism_fixture", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECEIPT = _load_module()


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _trajectory_hash(row):
    """Recompute a row hash exactly as the grader and gate do."""
    payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
    return RECEIPT.sha256_text(RECEIPT.canonical_json(payload))


def _write_jsonl(path, rows, reverse_keys=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for row in rows:
        if reverse_keys:
            flipped = {k: row[k] for k in reversed(list(row.keys()))}
            lines.append(json.dumps(flipped, ensure_ascii=False))
        else:
            lines.append(json.dumps(row, ensure_ascii=False, sort_keys=True))
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return path


def _make_root(base, reverse_keys=False, reverse_rows=False):
    """Build one tiny pack fixture under base/incodas and return its root."""
    root = pathlib.Path(base) / "incodas"
    pack = root / "alpha-pack"
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    (pack / "manifest.json").write_text(
        json.dumps({"slug": "alpha-pack"}), encoding="utf-8")
    dev_rows = list(reversed(DEV_RECORDS)) if reverse_rows else list(DEV_RECORDS)
    unseen_rows = (
        list(reversed(UNSEEN_RECORDS)) if reverse_rows else list(UNSEEN_RECORDS))
    _write_jsonl(pack / "bench" / "dev.jsonl", dev_rows, reverse_keys=reverse_keys)
    _write_jsonl(
        pack / "bench" / "unseen.jsonl", unseen_rows, reverse_keys=reverse_keys)
    (pack / "EVAL-RECEIPT-dev.json").write_text(
        json.dumps(RECEIPT_DEV), encoding="utf-8")
    layer_items = (
        list(reversed(list(LAYER_BODIES.items())))
        if reverse_rows else list(LAYER_BODIES.items()))
    for stem, body in layer_items:
        layer_path = pack / "layers" / (stem + ".md")
        layer_path.parent.mkdir(parents=True, exist_ok=True)
        layer_path.write_text(body, encoding="utf-8")
    return root


def _read_corpus_rows(corpus_path):
    text = pathlib.Path(corpus_path).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _write_corpus_rows(corpus_path, rows):
    text = "".join(
        json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    pathlib.Path(corpus_path).write_text(text, encoding="utf-8")


def _stages_by_name(receipt):
    return {stage["name"]: stage for stage in receipt["stages"]}


def _assert_no_host_leaks(test_case, text, forbidden_paths):
    for forbidden in forbidden_paths:
        if forbidden:
            test_case.assertNotIn(str(forbidden), text)
    for forbidden_field in ("timestamp", "created_at", "generated_at"):
        test_case.assertNotIn(forbidden_field, text)
    test_case.assertNotIn(EM_DASH, text)


class TeacherE2EReceiptDeterminismTests(unittest.TestCase):
    def test_two_runs_into_different_work_dirs_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            work_a = base / "run-a" / "work"
            work_b = base / "deep" / "nested" / "run-b" / "work"
            receipt_a, code_a = RECEIPT.run_e2e_receipt(root, work_a)
            receipt_b, code_b = RECEIPT.run_e2e_receipt(root, work_b)
            self.assertEqual(code_a, 0)
            self.assertEqual(code_b, 0)
            self.assertEqual(receipt_a, receipt_b)
            rendered_a = RECEIPT.render_receipt(receipt_a)
            rendered_b = RECEIPT.render_receipt(receipt_b)
            self.assertEqual(rendered_a, rendered_b)
            self.assertEqual(receipt_a["verdict"], "pass")
            self.assertEqual(receipt_b["verdict"], "pass")
            self.assertEqual(receipt_a["receipt_hash"], receipt_b["receipt_hash"])
            self.assertEqual(
                receipt_a["receipt_hash"],
                RECEIPT.compute_receipt_hash(receipt_a))
            self.assertEqual(receipt_a["stage_hashes"], receipt_b["stage_hashes"])
            self.assertEqual(receipt_a["corpus_sha256"], receipt_b["corpus_sha256"])
            self.assertEqual(receipt_a["sft_sha256"], receipt_b["sft_sha256"])
            # Hashes tie both receipts to the exact bytes on disk.
            for work, receipt in ((work_a, receipt_a), (work_b, receipt_b)):
                corpus_bytes = (work / "teacher_corpus_v2.jsonl").read_bytes()
                sft_bytes = (work / "teacher_sft.jsonl").read_bytes()
                self.assertEqual(receipt["corpus_sha256"], _sha_bytes(corpus_bytes))
                self.assertEqual(receipt["sft_sha256"], _sha_bytes(sft_bytes))
            self.assertEqual(
                (work_a / "teacher_sft.jsonl").read_bytes(),
                (work_b / "teacher_sft.jsonl").read_bytes())
            self.assertEqual(
                (work_a / "teacher_corpus_v2.jsonl").read_bytes(),
                (work_b / "teacher_corpus_v2.jsonl").read_bytes())

    def test_receipt_schema_keys_ordering_and_hash_shapes(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            receipt, exit_code = RECEIPT.run_e2e_receipt(root, base / "work")
            self.assertEqual(exit_code, 0)
            self.assertEqual(set(receipt.keys()), EXPECTED_RECEIPT_KEYS)
            self.assertEqual(receipt["schema"], "mogos.teacher-e2e-receipt/1")
            self.assertEqual(receipt["packs"], sorted(receipt["packs"]))
            self.assertEqual(
                [stage["name"] for stage in receipt["stages"]],
                EXPECTED_STAGE_ORDER)
            self.assertEqual(
                [stage["name"] for stage in receipt["stages"]],
                list(RECEIPT.STAGE_ORDER))
            self.assertEqual(
                set(receipt["stage_hashes"].keys()), set(EXPECTED_STAGE_ORDER))
            for stage in receipt["stages"]:
                self.assertEqual(set(stage.keys()), EXPECTED_STAGE_KEYS)
                self.assertEqual(stage["status"], "pass")
                self.assertIsNotNone(stage["stage_hash"])
                self.assertRegex(stage["stage_hash"], HEX64_RE)
                self.assertEqual(
                    stage["stage_hash"], receipt["stage_hashes"][stage["name"]])
                self.assertRegex(stage["output_sha256"], HEX64_RE)
            self.assertRegex(receipt["receipt_hash"], HEX64_RE)
            self.assertRegex(receipt["corpus_sha256"], HEX64_RE)
            self.assertRegex(receipt["sft_sha256"], HEX64_RE)
            self.assertEqual(
                receipt["receipt_hash"],
                RECEIPT.compute_receipt_hash(receipt))
            rendered = RECEIPT.render_receipt(receipt)
            parsed = json.loads(rendered)
            self.assertEqual(parsed, receipt)
            self.assertEqual(
                rendered,
                json.dumps(parsed, ensure_ascii=False, sort_keys=True, indent=2)
                + "\n")

    def test_no_host_path_timestamp_or_em_dash_leaks_in_receipt_or_artifacts(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            work = base / "work"
            receipt, exit_code = RECEIPT.run_e2e_receipt(root, work)
            self.assertEqual(exit_code, 0)
            forbidden = (base, root, work, ROOT)
            _assert_no_host_leaks(
                self, RECEIPT.render_receipt(receipt), forbidden)
            for artifact in sorted(work.iterdir()):
                if not artifact.is_file():
                    continue
                text = artifact.read_bytes().decode("utf-8")
                _assert_no_host_leaks(self, text, forbidden)

    def test_bench_key_order_and_row_order_do_not_change_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root_plain = _make_root(base / "plain")
            root_shuffled = _make_root(
                base / "shuffled", reverse_keys=True, reverse_rows=True)
            receipt_plain, code_plain = RECEIPT.run_e2e_receipt(
                root_plain, base / "work-plain")
            receipt_shuffled, code_shuffled = RECEIPT.run_e2e_receipt(
                root_shuffled, base / "work-shuffled")
            self.assertEqual(code_plain, 0)
            self.assertEqual(code_shuffled, 0)
            self.assertEqual(receipt_plain, receipt_shuffled)
            self.assertEqual(
                RECEIPT.render_receipt(receipt_plain),
                RECEIPT.render_receipt(receipt_shuffled))

    def test_builder_seed_is_parity_only_but_sft_seed_reorders_sft(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            receipt_0, code_0 = RECEIPT.run_e2e_receipt(
                root, base / "w-seed0", seed=0)
            receipt_99, code_99 = RECEIPT.run_e2e_receipt(
                root, base / "w-seed99", seed=99)
            self.assertEqual((code_0, code_99), (0, 0))
            self.assertEqual(receipt_0["seed"], 0)
            self.assertEqual(receipt_99["seed"], 99)
            self.assertEqual(receipt_0["corpus_sha256"], receipt_99["corpus_sha256"])
            self.assertEqual(receipt_0["sft_sha256"], receipt_99["sft_sha256"])
            self.assertEqual(receipt_0["stage_hashes"], receipt_99["stage_hashes"])
            self.assertEqual(receipt_0["verdict"], receipt_99["verdict"])
            # The receipt records the seed, so only the self-hash moves.
            self.assertNotEqual(
                receipt_0["receipt_hash"], receipt_99["receipt_hash"])
            sft_42, code_42 = RECEIPT.run_e2e_receipt(
                root, base / "w-sft42", sft_seed=42)
            sft_7, code_7 = RECEIPT.run_e2e_receipt(
                root, base / "w-sft7", sft_seed=7)
            self.assertEqual((code_42, code_7), (0, 0))
            self.assertEqual(sft_42["corpus_sha256"], sft_7["corpus_sha256"])
            self.assertNotEqual(sft_42["sft_sha256"], sft_7["sft_sha256"])
            self.assertEqual(
                sft_42["record_counts"]["export_sft"],
                sft_7["record_counts"]["export_sft"])
            self.assertEqual(sft_42["verdict"], "pass")
            self.assertEqual(sft_7["verdict"], "pass")

    def test_rerun_into_same_work_dir_overwrites_identically(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            work = base / "work"
            receipt_first, code_first = RECEIPT.run_e2e_receipt(root, work)
            corpus_first = (work / "teacher_corpus_v2.jsonl").read_bytes()
            sft_first = (work / "teacher_sft.jsonl").read_bytes()
            receipt_second, code_second = RECEIPT.run_e2e_receipt(root, work)
            self.assertEqual(code_first, 0)
            self.assertEqual(code_second, 0)
            self.assertEqual(receipt_first, receipt_second)
            self.assertEqual(
                RECEIPT.render_receipt(receipt_first),
                RECEIPT.render_receipt(receipt_second))
            self.assertEqual(
                corpus_first, (work / "teacher_corpus_v2.jsonl").read_bytes())
            self.assertEqual(
                sft_first, (work / "teacher_sft.jsonl").read_bytes())

    def test_leaked_record_across_splits_with_valid_hash_fails_gate(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            baseline, baseline_code = RECEIPT.run_e2e_receipt(
                root, base / "work-clean")
            self.assertEqual(baseline_code, 0)
            self.assertEqual(baseline["verdict"], "pass")

            def leak_across_splits(corpus_path):
                rows = _read_corpus_rows(corpus_path)
                clone = dict(rows[0])
                clone["split"] = "unseen"
                clone["id"] = "alpha-pack__unseen__leaked-d1"
                clone["trajectory_id"] = "alpha-pack__unseen__leaked-d1"
                clone["record_id"] = "leaked-d1"
                clone["trajectory_hash"] = _trajectory_hash(clone)
                rows.append(clone)
                _write_corpus_rows(corpus_path, rows)

            work = base / "work-leaked"
            receipt, exit_code = RECEIPT.run_e2e_receipt(
                root, work, after_build=leak_across_splits)
            self.assertEqual(exit_code, 1)
            self.assertEqual(receipt["verdict"], "fail")
            self.assertFalse(receipt["ok"])
            self.assertNotEqual(receipt["receipt_hash"], baseline["receipt_hash"])
            self.assertEqual(
                receipt["receipt_hash"],
                RECEIPT.compute_receipt_hash(receipt))
            stages = _stages_by_name(receipt)
            self.assertEqual(stages["build"]["status"], "pass")
            self.assertEqual(stages["gate"]["status"], "fail")
            self.assertEqual(stages["gate"]["detail"], "gate_failed")
            for downstream in ("oracle_grader", "export_sft"):
                self.assertEqual(stages[downstream]["status"], "fail", downstream)
                self.assertEqual(
                    stages[downstream]["detail"],
                    "skipped_due_to_prior_failure", downstream)
            self.assertIsNone(receipt["sft_sha256"])
            gate_report = json.loads(
                (work / "teacher_corpus_gate.json").read_text(encoding="utf-8"))
            self.assertEqual(gate_report["counts"]["corrupt"], 0)
            self.assertTrue(gate_report["gates"]["schema"]["passed"])
            self.assertTrue(gate_report["gates"]["determinism"]["passed"])
            self.assertFalse(gate_report["gates"]["leakage"]["passed"])
            self.assertFalse(gate_report["gates"]["dev_unseen_leakage"]["passed"])
            self.assertGreaterEqual(
                gate_report["cross_split_leakage"]["count"], 1)
            _assert_no_host_leaks(
                self, RECEIPT.render_receipt(receipt), (base, root, work, ROOT))

    def test_missing_required_field_fails_gate_and_skips_downstream(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _make_root(base)
            baseline, baseline_code = RECEIPT.run_e2e_receipt(
                root, base / "work-clean")
            self.assertEqual(baseline_code, 0)
            self.assertEqual(baseline["verdict"], "pass")

            def drop_required_field(corpus_path):
                rows = _read_corpus_rows(corpus_path)
                del rows[0]["source_hash"]
                _write_corpus_rows(corpus_path, rows)

            work = base / "work-missing-field"
            receipt, exit_code = RECEIPT.run_e2e_receipt(
                root, work, after_build=drop_required_field)
            self.assertEqual(exit_code, 1)
            self.assertEqual(receipt["verdict"], "fail")
            self.assertFalse(receipt["ok"])
            self.assertNotEqual(receipt["receipt_hash"], baseline["receipt_hash"])
            self.assertEqual(
                receipt["receipt_hash"],
                RECEIPT.compute_receipt_hash(receipt))
            stages = _stages_by_name(receipt)
            self.assertEqual(stages["build"]["status"], "pass")
            self.assertEqual(stages["gate"]["status"], "fail")
            self.assertEqual(stages["gate"]["detail"], "gate_failed")
            for downstream in ("oracle_grader", "export_sft"):
                self.assertEqual(stages[downstream]["status"], "fail", downstream)
                self.assertEqual(
                    stages[downstream]["detail"],
                    "skipped_due_to_prior_failure", downstream)
                self.assertIsNone(stages[downstream]["stage_hash"], downstream)
            self.assertIsNone(receipt["sft_sha256"])
            gate_report = json.loads(
                (work / "teacher_corpus_gate.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(gate_report["counts"]["corrupt"], 1)
            self.assertFalse(gate_report["gates"]["schema"]["passed"])
            _assert_no_host_leaks(
                self, RECEIPT.render_receipt(receipt), (base, root, work, ROOT))

    def test_empty_root_fails_closed_deterministically(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            empty_root = base / "empty-root"
            empty_root.mkdir(parents=True)
            receipt_a, code_a = RECEIPT.run_e2e_receipt(
                empty_root, base / "work-a")
            receipt_b, code_b = RECEIPT.run_e2e_receipt(
                empty_root, base / "deep" / "work-b")
            self.assertEqual((code_a, code_b), (1, 1))
            self.assertEqual(receipt_a, receipt_b)
            self.assertEqual(
                RECEIPT.render_receipt(receipt_a),
                RECEIPT.render_receipt(receipt_b))
            self.assertEqual(receipt_a["verdict"], "fail")
            self.assertFalse(receipt_a["ok"])
            self.assertEqual(receipt_a["exit_code"], 1)
            self.assertEqual(receipt_a["packs"], [])
            self.assertIsNone(receipt_a["corpus_sha256"])
            self.assertIsNone(receipt_a["sft_sha256"])
            self.assertIsNone(receipt_a["sft_file"])
            self.assertEqual(set(receipt_a.keys()), EXPECTED_RECEIPT_KEYS)
            self.assertEqual(
                [stage["name"] for stage in receipt_a["stages"]],
                EXPECTED_STAGE_ORDER)
            stages = _stages_by_name(receipt_a)
            self.assertEqual(stages["build"]["status"], "fail")
            self.assertIn("build_failed", stages["build"]["detail"])
            for downstream in ("gate", "oracle_grader", "export_sft"):
                self.assertEqual(stages[downstream]["status"], "fail", downstream)
                self.assertEqual(
                    stages[downstream]["detail"],
                    "skipped_due_to_prior_failure", downstream)
            self.assertEqual(
                receipt_a["receipt_hash"],
                RECEIPT.compute_receipt_hash(receipt_a))
            _assert_no_host_leaks(
                self, RECEIPT.render_receipt(receipt_a),
                (base, empty_root, ROOT))

    def test_manifest_only_pack_fails_closed_without_trajectories(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            pack = root / "beta-pack"
            pack.mkdir(parents=True)
            (pack / "manifest.json").write_text(
                json.dumps({"slug": "beta-pack"}), encoding="utf-8")
            receipt, exit_code = RECEIPT.run_e2e_receipt(root, base / "work")
            self.assertEqual(exit_code, 1)
            self.assertEqual(receipt["verdict"], "fail")
            self.assertFalse(receipt["ok"])
            stages = _stages_by_name(receipt)
            self.assertEqual(stages["build"]["status"], "fail")
            self.assertIn("coverage", stages["build"]["detail"])
            for downstream in ("gate", "oracle_grader", "export_sft"):
                self.assertEqual(stages[downstream]["status"], "fail", downstream)
                self.assertEqual(
                    stages[downstream]["detail"],
                    "skipped_due_to_prior_failure", downstream)
            self.assertIsNone(receipt["corpus_sha256"])
            self.assertIsNone(receipt["sft_sha256"])
            self.assertEqual(
                receipt["receipt_hash"],
                RECEIPT.compute_receipt_hash(receipt))
            rendered = RECEIPT.render_receipt(receipt)
            _assert_no_host_leaks(self, rendered, (base, root, ROOT))
            self.assertEqual(json.loads(rendered), receipt)


if __name__ == "__main__":
    unittest.main()
