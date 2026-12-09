"""Tamper and schema property tests for evals/teacher_e2e_receipt.py.

These tests complement tests/test_teacher_e2e_receipt.py (happy path)
and tests/test_teacher_e2e_receipt_determinism.py (byte-identical
reruns across work directories and hash seeds) by focusing on the
tamper-evidence contract instead of repeat determinism:

- flipping any single receipt field (top-level scalars, nested stage
  fields, pack list, record counts, stage hashes) changes the
  recomputed receipt hash, so a stored hash no longer verifies;
- the receipt_hash field itself is excluded from its own hash, so
  overwriting it is detected only by comparing stored vs computed;
- removing any required top-level section changes the computed hash
  and breaks the exact schema key set (the module has no validator
  that raises, so the key-set plus hash comparison is the gate);
- flipping a corpus prompt with a stale trajectory hash, swapping
  prompts between rows, truncating the corpus, emptying it, or
  deleting a required corpus field fails closed at the gate with
  downstream stages skipped;
- duplicate trajectory ids are detected both at input build time
  (duplicate bench record id) and at gate time (duplicated corpus
  row after build, with or without a recomputed hash);
- a prompt flip with a freshly recomputed trajectory hash passes
  the chain (the hash is self-consistency only) but provably changes
  corpus_sha256, pinning the tamper to the receipt;
- corpus row order permutation (reversal and seeded shuffle) still
  passes with byte-identical SFT output and identical record counts,
  while corpus bytes and the gate/grader stage hashes move;
- flipping corpus_sha256 or sft_sha256 makes the receipt disagree
  with the bytes on disk;
- serialized receipts contain no absolute host path and no
  U+2014 character.

Stdlib unittest only. One clean receipt is produced once per class
in a TemporaryDirectory and deep-copied for pure tamper tests;
mutating runs use the after_build hook and per-run work dirs.
Seeded random only; the repository corpus is never read as input.
"""

import copy
import hashlib
import importlib.util
import json
import pathlib
import random
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "evals" / "teacher_e2e_receipt.py"
EM_DASH = chr(8212)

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
STAGE_SUMMARY_KEYS = (
    "detail",
    "name",
    "output_file",
    "output_sha256",
    "record_counts",
    "status",
)


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "teacher_e2e_receipt_property_fixture", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECEIPT = _load_module()


def _trajectory_hash(row):
    """Recompute a row hash exactly as the gate and grader do."""
    payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
    return RECEIPT.sha256_text(RECEIPT.canonical_json(payload))


def _stage_hash(stage):
    """Recompute one stage hash from its summary fields."""
    summary = {k: stage[k] for k in STAGE_SUMMARY_KEYS}
    return RECEIPT.sha256_text(RECEIPT.canonical_json(summary))


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(
        json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")
    return path


def _make_root(base, duplicate_dev=False):
    """Build one tiny pack fixture under base/incodas; return its root."""
    root = pathlib.Path(base) / "incodas"
    pack = root / "alpha-pack"
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    (pack / "manifest.json").write_text(
        json.dumps({"slug": "alpha-pack"}), encoding="utf-8")
    dev_rows = list(DEV_RECORDS)
    if duplicate_dev:
        dev_rows.append(dict(DEV_RECORDS[0]))
    _write_jsonl(pack / "bench" / "dev.jsonl", dev_rows)
    _write_jsonl(pack / "bench" / "unseen.jsonl", UNSEEN_RECORDS)
    (pack / "EVAL-RECEIPT-dev.json").write_text(
        json.dumps(RECEIPT_DEV), encoding="utf-8")
    for stem, body in LAYER_BODIES.items():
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


class _CleanReceiptFixture(unittest.TestCase):
    """One shared clean receipt, produced once per concrete subclass."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.base = pathlib.Path(cls._tmp.name)
        cls.root = _make_root(cls.base)
        cls.work_clean = cls.base / "work-clean"
        cls.clean, code = RECEIPT.run_e2e_receipt(cls.root, cls.work_clean)
        if code != 0 or cls.clean["verdict"] != "pass":
            raise AssertionError("clean fixture run did not pass: %r" % (cls.clean,))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def fresh(self):
        return copy.deepcopy(self.clean)

    def run_tampered(self, label, after_build):
        work = self.base / label
        receipt, exit_code = RECEIPT.run_e2e_receipt(
            self.root, work, after_build=after_build)
        # Every produced receipt, pass or fail, must self-verify.
        self.assertEqual(
            receipt["receipt_hash"],
            RECEIPT.compute_receipt_hash(receipt), label)
        return receipt, exit_code, work

    def assert_gate_fail_closed(self, receipt, exit_code):
        self.assertEqual(exit_code, 1)
        self.assertEqual(receipt["verdict"], "fail")
        self.assertFalse(receipt["ok"])
        self.assertEqual(receipt["exit_code"], 1)
        self.assertNotEqual(receipt["receipt_hash"], self.clean["receipt_hash"])
        stages = _stages_by_name(receipt)
        self.assertEqual(stages["gate"]["status"], "fail")
        for downstream in ("oracle_grader", "export_sft"):
            self.assertEqual(stages[downstream]["status"], "fail", downstream)
            self.assertEqual(
                stages[downstream]["detail"],
                "skipped_due_to_prior_failure", downstream)
        self.assertIsNone(receipt["sft_sha256"])


class ReceiptHashTamperTests(_CleanReceiptFixture):
    """Pure receipt-dict tamper properties (no pipeline reruns)."""

    def test_clean_receipt_verifies_and_matches_exact_schema(self):
        self.assertEqual(set(self.clean.keys()), EXPECTED_RECEIPT_KEYS)
        self.assertEqual(
            self.clean["receipt_hash"],
            RECEIPT.compute_receipt_hash(self.clean))
        rendered = RECEIPT.render_receipt(self.clean)
        self.assertEqual(json.loads(rendered), self.clean)

    def test_flipping_verdict_changes_computed_receipt_hash(self):
        tampered = self.fresh()
        tampered["verdict"] = "fail"
        self.assertNotEqual(
            RECEIPT.compute_receipt_hash(tampered), tampered["receipt_hash"])
        self.assertNotEqual(
            RECEIPT.compute_receipt_hash(tampered), self.clean["receipt_hash"])

    def test_flipping_each_top_level_scalar_changes_computed_hash(self):
        flips = {
            "schema": "bogus.example/9",
            "verdict": "fail",
            "ok": False,
            "exit_code": 99,
            "seed": self.clean["seed"] + 1,
            "sft_seed": self.clean["sft_seed"] + 1,
            "min_pass_rate": 0.5,
            "corpus_file": "other_corpus.jsonl",
            "sft_file": "other_sft.jsonl",
            "corpus_sha256": "0" * 64,
            "sft_sha256": "0" * 64,
            "packs": ["beta-pack"],
        }
        for field, value in flips.items():
            with self.subTest(field=field):
                tampered = self.fresh()
                tampered[field] = value
                self.assertNotEqual(tampered[field], self.clean[field])
                self.assertNotEqual(
                    RECEIPT.compute_receipt_hash(tampered),
                    self.clean["receipt_hash"])

    def test_flipping_nested_record_counts_changes_computed_hash(self):
        tampered = self.fresh()
        tampered["record_counts"]["build"]["trajectories"] += 1
        self.assertNotEqual(
            RECEIPT.compute_receipt_hash(tampered), self.clean["receipt_hash"])

    def test_flipping_stage_hashes_map_entry_changes_computed_hash(self):
        tampered = self.fresh()
        tampered["stage_hashes"]["build"] = "0" * 64
        self.assertNotEqual(
            RECEIPT.compute_receipt_hash(tampered), self.clean["receipt_hash"])

    def test_overwriting_receipt_hash_is_detected_by_recomputation(self):
        # receipt_hash is excluded from its own hash, so the computed
        # value is unchanged; detection is stored != computed.
        tampered = self.fresh()
        tampered["receipt_hash"] = "0" * 64
        self.assertEqual(
            RECEIPT.compute_receipt_hash(tampered), self.clean["receipt_hash"])
        self.assertNotEqual(
            tampered["receipt_hash"],
            RECEIPT.compute_receipt_hash(tampered))

    def test_removing_each_required_key_changes_hash_and_breaks_schema(self):
        for key in sorted(EXPECTED_RECEIPT_KEYS - {"receipt_hash"}):
            with self.subTest(removed=key):
                tampered = self.fresh()
                del tampered[key]
                self.assertNotEqual(set(tampered.keys()), EXPECTED_RECEIPT_KEYS)
                self.assertNotEqual(
                    RECEIPT.compute_receipt_hash(tampered),
                    self.clean["receipt_hash"])

    def test_removing_receipt_hash_key_breaks_schema_but_not_computed(self):
        tampered = self.fresh()
        del tampered["receipt_hash"]
        self.assertNotEqual(set(tampered.keys()), EXPECTED_RECEIPT_KEYS)
        self.assertEqual(
            RECEIPT.compute_receipt_hash(tampered), self.clean["receipt_hash"])

    def test_adding_unexpected_top_level_key_changes_computed_hash(self):
        tampered = self.fresh()
        tampered["unexpected_section"] = {"smuggled": True}
        self.assertNotEqual(
            RECEIPT.compute_receipt_hash(tampered), self.clean["receipt_hash"])

    def test_stage_status_flip_changes_stage_and_receipt_hash(self):
        tampered = self.fresh()
        stage = tampered["stages"][0]
        stage["status"] = "fail"
        self.assertNotEqual(_stage_hash(stage), self.clean["stages"][0]["stage_hash"])
        self.assertNotEqual(
            RECEIPT.compute_receipt_hash(tampered), self.clean["receipt_hash"])

    def test_stage_output_sha_flip_changes_stage_and_receipt_hash(self):
        tampered = self.fresh()
        stage = tampered["stages"][0]
        stage["output_sha256"] = "0" * 64
        self.assertNotEqual(_stage_hash(stage), self.clean["stages"][0]["stage_hash"])
        self.assertNotEqual(
            RECEIPT.compute_receipt_hash(tampered), self.clean["receipt_hash"])

    def test_stage_exit_code_flip_changes_receipt_but_not_stage_hash(self):
        # Real stage-hash formula covers only the summary keys, so
        # exit_code sits outside it; the receipt hash still covers it.
        tampered = self.fresh()
        stage = tampered["stages"][0]
        stage["exit_code"] = 99
        self.assertEqual(_stage_hash(stage), self.clean["stages"][0]["stage_hash"])
        self.assertNotEqual(
            RECEIPT.compute_receipt_hash(tampered), self.clean["receipt_hash"])

    def test_reversing_stage_list_changes_receipt_hash_not_stage_hashes(self):
        tampered = self.fresh()
        tampered["stages"] = list(reversed(tampered["stages"]))
        self.assertEqual(tampered["stage_hashes"], self.clean["stage_hashes"])
        self.assertNotEqual(
            [s["name"] for s in tampered["stages"]],
            [s["name"] for s in self.clean["stages"]])
        self.assertNotEqual(
            RECEIPT.compute_receipt_hash(tampered), self.clean["receipt_hash"])

    def test_canonical_json_ignores_key_order_but_not_list_order(self):
        self.assertEqual(
            RECEIPT.canonical_json({"b": 1, "a": [1, 2]}),
            RECEIPT.canonical_json({"a": [1, 2], "b": 1}))
        self.assertNotEqual(
            RECEIPT.canonical_json({"a": [1, 2]}),
            RECEIPT.canonical_json({"a": [2, 1]}))


class ReceiptDiskBindingTests(_CleanReceiptFixture):
    """Receipt hashes must pin the artifact bytes on disk."""

    def test_corpus_sha256_tamper_disagrees_with_disk_bytes(self):
        on_disk = hashlib.sha256(
            (self.work_clean / "teacher_corpus_v2.jsonl").read_bytes()).hexdigest()
        self.assertEqual(on_disk, self.clean["corpus_sha256"])
        tampered = self.fresh()
        tampered["corpus_sha256"] = "0" * 64
        self.assertNotEqual(on_disk, tampered["corpus_sha256"])

    def test_sft_sha256_tamper_disagrees_with_disk_bytes(self):
        on_disk = hashlib.sha256(
            (self.work_clean / "teacher_sft.jsonl").read_bytes()).hexdigest()
        self.assertEqual(on_disk, self.clean["sft_sha256"])
        tampered = self.fresh()
        tampered["sft_sha256"] = "0" * 64
        self.assertNotEqual(on_disk, tampered["sft_sha256"])

    def test_tampered_rendered_receipt_fails_self_verification(self):
        parsed = json.loads(RECEIPT.render_receipt(self.clean))
        self.assertEqual(parsed, self.clean)
        parsed["stages"][1]["status"] = "fail"
        self.assertNotEqual(
            parsed["receipt_hash"], RECEIPT.compute_receipt_hash(parsed))
        self.assertNotEqual(
            _stage_hash(parsed["stages"][1]),
            parsed["stage_hashes"][parsed["stages"][1]["name"]])

    def test_rendered_receipt_has_no_host_path_or_em_dash(self):
        rendered = RECEIPT.render_receipt(self.clean)
        for forbidden in (self.base, self.root, self.work_clean, ROOT):
            self.assertNotIn(str(forbidden), rendered)
        self.assertNotIn(EM_DASH, rendered)
        self.assertNotIn('"/', rendered)
        self.assertNotIn("/tmp/", rendered)


class CorpusTamperTests(_CleanReceiptFixture):
    """Corpus mutations after build, via the after_build hook."""

    def test_prompt_flip_with_stale_trajectory_hash_fails_gate(self):
        def tamper(corpus_path):
            rows = _read_corpus_rows(corpus_path)
            rows[0]["prompt"] = "Tampered prompt that was never built."
            _write_corpus_rows(corpus_path, rows)

        receipt, code, _work = self.run_tampered("w-flip-stale", tamper)
        self.assert_gate_fail_closed(receipt, code)
        stages = _stages_by_name(receipt)
        self.assertEqual(stages["build"]["status"], "pass")
        self.assertEqual(stages["gate"]["detail"], "gate_failed")

    def test_prompt_flip_with_recomputed_hash_passes_but_moves_corpus_sha(self):
        def tamper(corpus_path):
            rows = _read_corpus_rows(corpus_path)
            rows[0]["prompt"] = "Tampered but self-consistent prompt text."
            rows[0]["trajectory_hash"] = _trajectory_hash(rows[0])
            _write_corpus_rows(corpus_path, rows)

        receipt, code, _work = self.run_tampered("w-flip-rehashed", tamper)
        self.assertEqual(code, 0)
        self.assertEqual(receipt["verdict"], "pass")
        self.assertNotEqual(receipt["corpus_sha256"], self.clean["corpus_sha256"])
        self.assertNotEqual(receipt["receipt_hash"], self.clean["receipt_hash"])

    def test_swapping_prompts_between_rows_fails_gate(self):
        def tamper(corpus_path):
            rows = _read_corpus_rows(corpus_path)
            rows[0]["prompt"], rows[1]["prompt"] = (
                rows[1]["prompt"], rows[0]["prompt"])
            _write_corpus_rows(corpus_path, rows)

        receipt, code, _work = self.run_tampered("w-swap-prompts", tamper)
        self.assert_gate_fail_closed(receipt, code)

    def test_removing_trajectory_hash_fails_gate(self):
        def tamper(corpus_path):
            rows = _read_corpus_rows(corpus_path)
            del rows[0]["trajectory_hash"]
            _write_corpus_rows(corpus_path, rows)

        receipt, code, _work = self.run_tampered("w-drop-hash", tamper)
        self.assert_gate_fail_closed(receipt, code)

    def test_removing_required_corpus_fields_fails_gate(self):
        for field in ("prompt", "split", "source_hash"):
            with self.subTest(removed_field=field):
                def tamper(corpus_path, target=field):
                    rows = _read_corpus_rows(corpus_path)
                    del rows[0][target]
                    _write_corpus_rows(corpus_path, rows)

                receipt, code, _work = self.run_tampered(
                    "w-drop-" + field, tamper)
                self.assert_gate_fail_closed(receipt, code)

    def test_duplicate_exact_corpus_row_fails_gate(self):
        def tamper(corpus_path):
            rows = _read_corpus_rows(corpus_path)
            rows.append(dict(rows[0]))
            _write_corpus_rows(corpus_path, rows)

        receipt, code, _work = self.run_tampered("w-dup-exact", tamper)
        self.assert_gate_fail_closed(receipt, code)

    def test_duplicate_trajectory_id_with_recomputed_hash_fails_gate(self):
        def tamper(corpus_path):
            rows = _read_corpus_rows(corpus_path)
            clone = dict(rows[0])
            clone["prompt"] = "Different prompt under the same trajectory id."
            clone["trajectory_hash"] = _trajectory_hash(clone)
            rows.append(clone)
            _write_corpus_rows(corpus_path, rows)

        receipt, code, _work = self.run_tampered("w-dup-rehashed", tamper)
        self.assert_gate_fail_closed(receipt, code)

    def test_empty_corpus_after_build_fails_gate(self):
        def tamper(corpus_path):
            pathlib.Path(corpus_path).write_text("", encoding="utf-8")

        receipt, code, _work = self.run_tampered("w-empty-corpus", tamper)
        self.assert_gate_fail_closed(receipt, code)

    def test_truncated_corpus_fails_gate(self):
        def tamper(corpus_path):
            text = pathlib.Path(corpus_path).read_text(encoding="utf-8")
            pathlib.Path(corpus_path).write_text(
                text[: len(text) // 2], encoding="utf-8")

        receipt, code, _work = self.run_tampered("w-truncated", tamper)
        self.assert_gate_fail_closed(receipt, code)

    def test_duplicate_bench_record_id_fails_build(self):
        dup_root = _make_root(self.base / "dup-input", duplicate_dev=True)
        receipt, code = RECEIPT.run_e2e_receipt(
            dup_root, self.base / "w-dup-input")
        self.assertEqual(code, 1)
        self.assertEqual(receipt["verdict"], "fail")
        self.assertNotEqual(receipt["receipt_hash"], self.clean["receipt_hash"])
        self.assertEqual(
            receipt["receipt_hash"],
            RECEIPT.compute_receipt_hash(receipt))
        stages = _stages_by_name(receipt)
        self.assertEqual(stages["build"]["status"], "fail")
        self.assertIn("duplicate", stages["build"]["detail"])
        for downstream in ("gate", "oracle_grader", "export_sft"):
            self.assertEqual(stages[downstream]["status"], "fail", downstream)
            self.assertEqual(
                stages[downstream]["detail"],
                "skipped_due_to_prior_failure", downstream)
        self.assertIsNone(receipt["sft_sha256"])
        rendered = RECEIPT.render_receipt(receipt)
        self.assertNotIn(str(self.base), rendered)
        self.assertNotIn(EM_DASH, rendered)


class CorpusOrderPermutationTests(_CleanReceiptFixture):
    """Row permutation behaviour against the real canonicalization."""

    def test_corpus_row_reversal_passes_with_identical_sft(self):
        def tamper(corpus_path):
            rows = _read_corpus_rows(corpus_path)
            _write_corpus_rows(corpus_path, list(reversed(rows)))

        receipt, code, work = self.run_tampered("w-reversed", tamper)
        self.assertEqual(code, 0)
        self.assertEqual(receipt["verdict"], "pass")
        self.assertEqual(receipt["record_counts"], self.clean["record_counts"])
        self.assertEqual(receipt["sft_sha256"], self.clean["sft_sha256"])
        self.assertEqual(
            (work / "teacher_sft.jsonl").read_bytes(),
            (self.work_clean / "teacher_sft.jsonl").read_bytes())
        # Corpus bytes and the hash-binding gate/grader stage hashes
        # move with row order; build and export stage hashes do not.
        self.assertNotEqual(
            receipt["corpus_sha256"], self.clean["corpus_sha256"])
        self.assertNotEqual(
            receipt["receipt_hash"], self.clean["receipt_hash"])
        self.assertEqual(
            receipt["stage_hashes"]["build"],
            self.clean["stage_hashes"]["build"])
        self.assertEqual(
            receipt["stage_hashes"]["export_sft"],
            self.clean["stage_hashes"]["export_sft"])
        self.assertNotEqual(
            receipt["stage_hashes"]["gate"],
            self.clean["stage_hashes"]["gate"])
        self.assertNotEqual(
            receipt["stage_hashes"]["oracle_grader"],
            self.clean["stage_hashes"]["oracle_grader"])

    def test_corpus_row_seeded_shuffle_passes_with_identical_sft(self):
        original_ids = [
            row["trajectory_id"]
            for row in _read_corpus_rows(
                self.work_clean / "teacher_corpus_v2.jsonl")
        ]

        def tamper(corpus_path):
            rows = _read_corpus_rows(corpus_path)
            shuffled = list(rows)
            random.Random(20240501).shuffle(shuffled)
            _write_corpus_rows(corpus_path, shuffled)

        receipt, code, work = self.run_tampered("w-shuffled", tamper)
        self.assertEqual(code, 0)
        self.assertEqual(receipt["verdict"], "pass")
        permuted_ids = [
            row["trajectory_id"] for row in _read_corpus_rows(
                work / "teacher_corpus_v2.jsonl")]
        self.assertNotEqual(permuted_ids, original_ids)
        self.assertEqual(sorted(permuted_ids), sorted(original_ids))
        self.assertEqual(
            (work / "teacher_sft.jsonl").read_bytes(),
            (self.work_clean / "teacher_sft.jsonl").read_bytes())
        self.assertEqual(receipt["record_counts"], self.clean["record_counts"])


if __name__ == "__main__":
    unittest.main()
