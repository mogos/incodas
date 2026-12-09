"""Boundary tests for SiDoRA v2 teacher distillation verification.

Distinct from tests/test_sidora_v2_teacher_distillation.py (corpus gate
schema, leakage, and tamper contracts) and
tests/test_teacher_e2e_receipt_determinism.py (full receipt
determinism over a multi-record fixture). These tests exercise the
boundary surface of sidora/build_teacher_corpus_v2.py and the receipt
helpers in evals/teacher_e2e_receipt.py on synthetic tempfile packs:

- empty splits (empty files, blank lines only, missing bench files),
- single-record splits (one passed dev row, one unseen row, one layer),
- duplicate ids and duplicate normalized prompts in dev,
- a dev prompt fenced by an identical unseen prompt,
- shuffled row, key, layer, and receipt-result order still producing
  byte-identical corpora, hashes, and receipts,
- relative-path-only diagnostics (malformed input, empty layers,
  pack discovery) with no absolute host path and no U+2014 anywhere,
- seed validation boundaries and hash helper edge cases,
- stable receipt content across repeat runs, including a fail-closed
  malformed fixture.

Stdlib unittest only. No network. All fixtures live under
TemporaryDirectory trees and the repository corpus is never read or
written.
"""

import hashlib
import importlib.util
import json
import pathlib
import re
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / "sidora" / "build_teacher_corpus_v2.py"
RECEIPT_SCRIPT = ROOT / "evals" / "teacher_e2e_receipt.py"
EM_DASH = chr(0x2014)
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

LAYER_BODY = "# Boundary invariants\n\nKeep tide gauges calibrated.\n"
SECOND_LAYER_BODY = "# Second rule\n\nLog every calibration reading.\n"

DEV_ONE = {
    "id": "b-001",
    "prompt": "Describe how tide gauges self-calibrate at dawn.",
    "oracle_kind": "exact",
    "oracle_spec": {"expected": "dawn"},
}
UNSEEN_ONE = {
    "id": "u-001",
    "prompt": "Quantum orchids pollinate violet semaphore towers nightly.",
    "oracle_kind": "exact",
    "oracle_spec": {"expected": "nightly"},
}


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILD = _load_module("sidora_v2_boundary_builder", BUILD_SCRIPT)
RECEIPT = _load_module("sidora_v2_boundary_receipt", RECEIPT_SCRIPT)


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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


def _receipt_file(pack, results):
    payload = {"adapted": {"results": results}}
    (pack / "EVAL-RECEIPT-dev.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def make_pack(base, slug="boundary-pack", dev_rows="default",
              unseen_rows="default", receipt_results="default",
              layers=None, dev_text=None, unseen_text=None,
              reverse_keys=False, reverse_layers=False):
    """Create one synthetic pack under base; return (root, pack_dir).

    dev_rows/unseen_rows of None means the bench file is absent.
    receipt_results of None means no receipt file is written.
    The string "default" selects the single-record fixtures above.
    """
    if dev_rows == "default":
        dev_rows = [dict(DEV_ONE)]
    if unseen_rows == "default":
        unseen_rows = [dict(UNSEEN_ONE)]
    if receipt_results == "default":
        receipt_results = [
            {"id": "b-001", "passed": True, "detail": "ok", "infra_error": False}
        ]
    if layers is None:
        layers = {"00-core": LAYER_BODY}
    root = pathlib.Path(base) / "incodas"
    pack = root / slug
    pack.mkdir(parents=True, exist_ok=True)
    (pack / "manifest.json").write_text(
        json.dumps({"slug": slug}), encoding="utf-8")
    if dev_text is not None:
        bench = pack / "bench"
        bench.mkdir(parents=True, exist_ok=True)
        (bench / "dev.jsonl").write_text(dev_text, encoding="utf-8")
    elif dev_rows is not None:
        _write_jsonl(pack / "bench" / "dev.jsonl", dev_rows,
                     reverse_keys=reverse_keys)
    if unseen_text is not None:
        bench = pack / "bench"
        bench.mkdir(parents=True, exist_ok=True)
        (bench / "unseen.jsonl").write_text(unseen_text, encoding="utf-8")
    elif unseen_rows is not None:
        _write_jsonl(pack / "bench" / "unseen.jsonl", unseen_rows,
                     reverse_keys=reverse_keys)
    if receipt_results is not None:
        _receipt_file(pack, receipt_results)
    items = list(layers.items())
    if reverse_layers:
        items.reverse()
    for stem, body in items:
        layer_path = pack / "layers" / (stem + ".md")
        layer_path.parent.mkdir(parents=True, exist_ok=True)
        layer_path.write_text(body, encoding="utf-8")
    return root, pack


class _CleanAssertions:
    def assert_clean(self, case, text, *host_paths):
        case.assertNotIn(EM_DASH, text)
        case.assertNotIn(str(ROOT), text)
        for host_path in host_paths:
            if host_path:
                case.assertNotIn(str(host_path), text)


class BuilderBoundaryTests(_CleanAssertions, unittest.TestCase):

    def test_empty_splits_with_one_layer_emit_only_layer_trajectory(self):
        with tempfile.TemporaryDirectory() as td:
            root, _pack = make_pack(
                td, dev_rows=[], unseen_rows=[], receipt_results=[],
                dev_text="", unseen_text="\n\n   \n")
            trajectories, stats = BUILD.build_corpus(root)
            self.assertEqual(len(trajectories), 1)
            row = trajectories[0]
            self.assertEqual(row["kind"], "layer_rule")
            self.assertEqual(row["split"], "dev")
            self.assertEqual(row["record_id"], "00-core")
            # Layer source hash binds the stripped layer body verbatim.
            self.assertEqual(row["source_hash"], _sha(LAYER_BODY.strip()))
            self.assertRegex(row["trajectory_hash"], HEX64_RE)
            self.assertEqual(
                row["trajectory_hash"], BUILD.compute_trajectory_hash(row))
            self.assertEqual(stats["packs"], ["boundary-pack"])
            self.assertEqual(stats["leaked_blocked"], 0)
            rendered = BUILD.render_jsonl(trajectories).decode("utf-8")
            self.assert_clean(self, rendered, td)
            self.assertTrue(rendered.endswith("\n"))
            self.assertNotIn("\r", rendered)

    def test_missing_bench_files_with_layers_still_build(self):
        with tempfile.TemporaryDirectory() as td:
            root, _pack = make_pack(
                td, dev_rows=None, unseen_rows=None, receipt_results=None)
            trajectories, _stats = BUILD.build_corpus(root)
            self.assertEqual([r["kind"] for r in trajectories], ["layer_rule"])

    def test_empty_splits_without_layers_fail_coverage_cleanly(self):
        with tempfile.TemporaryDirectory() as td:
            root, _pack = make_pack(
                td, dev_rows=[], unseen_rows=[], receipt_results=[], layers={})
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(root)
            message = str(ctx.exception)
            self.assertIn("coverage", message)
            self.assert_clean(self, message, td)

    def test_single_record_splits_hashes_match_independent_recompute(self):
        with tempfile.TemporaryDirectory() as td:
            root, _pack = make_pack(td)
            trajectories, stats = BUILD.build_corpus(root)
            self.assertEqual(len(trajectories), 2)
            ids = [r["trajectory_id"] for r in trajectories]
            self.assertEqual(ids, sorted(ids))
            self.assertEqual(
                ids,
                ["boundary-pack__dev__b-001", "boundary-pack__layer__00-core"])
            dev_row = trajectories[0]
            # source_hash over the canonical original bench row, recomputed
            # here from scratch rather than via the builder helper.
            self.assertEqual(dev_row["source_hash"], _sha(_canon(DEV_ONE)))
            self.assertEqual(
                dev_row["source_hash"], BUILD.source_hash(dict(DEV_ONE)))
            expected_context = _sha(_canon(
                [["00-core", _sha(LAYER_BODY.strip())]]))
            for row in trajectories:
                self.assertRegex(row["source_hash"], HEX64_RE)
                self.assertRegex(row["trajectory_hash"], HEX64_RE)
                self.assertEqual(row["pack_context_hash"], expected_context)
                self.assertEqual(
                    row["trajectory_hash"], BUILD.compute_trajectory_hash(row))
                self.assertEqual(
                    [m["role"] for m in row["messages"]],
                    ["system", "user", "assistant"])
                self.assertEqual(row["messages"][1]["content"], row["prompt"])
            self.assertEqual(dev_row["oracle_outcome"], "passed")
            self.assertEqual(dev_row["oracle_score"], 1.0)
            self.assertEqual(stats["leaked_blocked"], 0)

    def test_failed_and_unverified_single_dev_records_are_excluded(self):
        with tempfile.TemporaryDirectory() as td:
            failed = dict(DEV_ONE)
            failed["id"] = "b-failed"
            failed["prompt"] = "Explain why the gauge record was rejected."
            unverified = dict(DEV_ONE)
            unverified["id"] = "b-unverified"
            unverified["prompt"] = "Explain why the gauge record is pending."
            root, _pack = make_pack(
                td,
                dev_rows=[failed, unverified],
                receipt_results=[
                    {"id": "b-failed", "passed": False,
                     "detail": "oracle mismatch", "infra_error": False},
                ])
            trajectories, _stats = BUILD.build_corpus(root)
            self.assertEqual([r["kind"] for r in trajectories], ["layer_rule"])

    def test_infra_error_dev_record_is_excluded(self):
        with tempfile.TemporaryDirectory() as td:
            root, _pack = make_pack(
                td,
                receipt_results=[
                    {"id": "b-001", "passed": False,
                     "detail": "runner down", "infra_error": True},
                ])
            trajectories, _stats = BUILD.build_corpus(root)
            self.assertEqual([r["kind"] for r in trajectories], ["layer_rule"])

    def test_duplicate_normalized_dev_prompts_fail_build(self):
        with tempfile.TemporaryDirectory() as td:
            first = dict(DEV_ONE)
            second = dict(DEV_ONE)
            second["id"] = "b-002"
            # Same prompt after casefold and whitespace collapsing.
            second["prompt"] = "  DESCRIBE how tide gauges   self-calibrate at dawn. "
            root, _pack = make_pack(
                td,
                dev_rows=[first, second],
                receipt_results=[
                    {"id": "b-001", "passed": True, "infra_error": False},
                    {"id": "b-002", "passed": True, "infra_error": False},
                ])
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(root)
            message = str(ctx.exception)
            self.assertIn("leakage: duplicate prompt", message)
            self.assertIn("boundary-pack", message)
            self.assert_clean(self, message, td)

    def test_duplicate_dev_ids_fail_build(self):
        with tempfile.TemporaryDirectory() as td:
            first = dict(DEV_ONE)
            second = dict(DEV_ONE)
            second["prompt"] = "Describe how tide gauges report drift at noon."
            root, _pack = make_pack(
                td,
                dev_rows=[first, second],
                receipt_results=[
                    {"id": "b-001", "passed": True, "infra_error": False},
                ])
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(root)
            message = str(ctx.exception)
            self.assertIn("duplicate trajectory_id", message)
            self.assert_clean(self, message, td)

    def test_dev_prompt_identical_to_unseen_is_fenced_not_emitted(self):
        with tempfile.TemporaryDirectory() as td:
            unseen = dict(UNSEEN_ONE)
            unseen["prompt"] = DEV_ONE["prompt"]
            root, _pack = make_pack(td, unseen_rows=[unseen])
            trajectories, stats = BUILD.build_corpus(root)
            self.assertEqual([r["kind"] for r in trajectories], ["layer_rule"])
            self.assertGreaterEqual(stats["leaked_blocked"], 1)
            rendered = BUILD.render_jsonl(trajectories).decode("utf-8")
            self.assertNotIn(DEV_ONE["prompt"], rendered)
            self.assert_clean(self, rendered, td)

    def test_blank_lines_inside_bench_files_are_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            dev_text = (
                "\n\n" + _canon(DEV_ONE) + "\n\n   \n")
            unseen_text = "\n" + _canon(UNSEEN_ONE) + "\n\n"
            root, _pack = make_pack(
                td, dev_text=dev_text, unseen_text=unseen_text)
            trajectories, _stats = BUILD.build_corpus(root)
            self.assertEqual(len(trajectories), 2)

    def test_shuffled_rows_keys_layers_and_receipt_are_byte_identical(self):
        dev_a = dict(DEV_ONE)
        dev_b = dict(DEV_ONE)
        dev_b["id"] = "b-002"
        # Non-ASCII prompt pins ensure_ascii=False canonical hashing.
        dev_b["prompt"] = "Explain café tide gauge readings at Zürich harbor."
        unseen_a = dict(UNSEEN_ONE)
        unseen_b = dict(UNSEEN_ONE)
        unseen_b["id"] = "u-002"
        unseen_b["prompt"] = "Silent metronomes tick beneath marshland archives."
        layers = {"00-core": LAYER_BODY, "01-second": SECOND_LAYER_BODY}
        results = [
            {"id": "b-001", "passed": True, "detail": "ok", "infra_error": False},
            {"id": "b-002", "passed": True, "detail": "ok", "infra_error": False},
        ]
        with tempfile.TemporaryDirectory() as td:
            root_a, _ = make_pack(
                pathlib.Path(td) / "a", dev_rows=[dev_a, dev_b],
                unseen_rows=[unseen_a, unseen_b], receipt_results=results,
                layers=layers)
            root_b, _ = make_pack(
                pathlib.Path(td) / "b", dev_rows=[dev_b, dev_a],
                unseen_rows=[unseen_b, unseen_a],
                receipt_results=list(reversed(results)), layers=layers,
                reverse_keys=True, reverse_layers=True)
            traj_a, stats_a = BUILD.build_corpus(root_a)
            traj_b, stats_b = BUILD.build_corpus(root_b)
            bytes_a = BUILD.render_jsonl(traj_a)
            bytes_b = BUILD.render_jsonl(traj_b)
            self.assertEqual(bytes_a, bytes_b)
            self.assertEqual(_sha(bytes_a.decode("utf-8")),
                             hashlib.sha256(bytes_b).hexdigest())
            self.assertEqual([r["trajectory_id"] for r in traj_a],
                             [r["trajectory_id"] for r in traj_b])
            self.assertEqual([r["trajectory_hash"] for r in traj_a],
                             [r["trajectory_hash"] for r in traj_b])
            self.assertEqual([r["source_hash"] for r in traj_a],
                             [r["source_hash"] for r in traj_b])
            self.assertEqual(stats_a, stats_b)
            text = bytes_a.decode("utf-8")
            self.assertIn("café", text)
            self.assert_clean(self, text, td)

    def test_repeat_builds_stable_and_seed_boundaries(self):
        with tempfile.TemporaryDirectory() as td:
            root, _pack = make_pack(td)
            baseline = BUILD.render_jsonl(BUILD.build_corpus(root, seed=0)[0])
            for seed in (0, 0, -5, 999999):
                with self.subTest(seed=seed):
                    rendered = BUILD.render_jsonl(
                        BUILD.build_corpus(root, seed=seed)[0])
                    self.assertEqual(rendered, baseline)
            for bad_seed in (True, False, "0", 1.5, None):
                with self.subTest(bad_seed=repr(bad_seed)):
                    with self.assertRaises(ValueError) as ctx:
                        BUILD.build_corpus(root, seed=bad_seed)
                    self.assert_clean(self, str(ctx.exception), td)

    def test_malformed_bench_line_reports_relative_path_only(self):
        with tempfile.TemporaryDirectory() as td:
            bad_text = _canon(DEV_ONE) + "\n{not json}\n"
            root, _pack = make_pack(td, dev_text=bad_text)
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(root)
            message = str(ctx.exception)
            self.assertIn("boundary-pack/bench/dev.jsonl:2", message)
            self.assert_clean(self, message, td)
            self.assertFalse(message.startswith("/"))

    def test_blank_prompt_record_reports_relative_path_only(self):
        with tempfile.TemporaryDirectory() as td:
            bad = dict(DEV_ONE)
            bad["prompt"] = "   "
            root, _pack = make_pack(td, dev_rows=[bad])
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(root)
            message = str(ctx.exception)
            self.assertIn("boundary-pack/bench/dev.jsonl:1", message)
            self.assert_clean(self, message, td)

    def test_empty_layer_file_reports_relative_path_only(self):
        with tempfile.TemporaryDirectory() as td:
            root, _pack = make_pack(td, layers={"00-core": "  \n\n"})
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(root)
            message = str(ctx.exception)
            self.assertIn("boundary-pack/layers/00-core.md", message)
            self.assert_clean(self, message, td)

    def test_pack_discovery_ignores_dot_skip_and_manifestless_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            root.mkdir(parents=True)
            for name in (".hidden-pack", "Tools", "plain-dir"):
                directory = root / name
                directory.mkdir()
                if name != "plain-dir":
                    (directory / "manifest.json").write_text(
                        json.dumps({"slug": name}), encoding="utf-8")
            self.assertEqual(BUILD.discover_packs(root), [])
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(root)
            message = str(ctx.exception)
            self.assertIn("no pack manifests", message)
            self.assert_clean(self, message, td)

    def test_missing_root_is_clean_error(self):
        with tempfile.TemporaryDirectory() as td:
            missing = pathlib.Path(td) / "does-not-exist"
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(missing)
            message = str(ctx.exception)
            self.assertIn("--root", message)
            self.assert_clean(self, message, td)

    def test_relative_root_path_builds(self):
        with tempfile.TemporaryDirectory() as td:
            make_pack(td)
            old_cwd = pathlib.Path.cwd()
            try:
                import os
                os.chdir(td)
                trajectories, _stats = BUILD.build_corpus(
                    pathlib.Path("incodas"))
            finally:
                os.chdir(old_cwd)
            self.assertEqual(len(trajectories), 2)
            rendered = BUILD.render_jsonl(trajectories).decode("utf-8")
            self.assert_clean(self, rendered, td)

    def test_safe_display_relative_or_basename_only(self):
        with tempfile.TemporaryDirectory() as td:
            root, pack = make_pack(td)
            inside = pack / "bench" / "dev.jsonl"
            shown = BUILD._safe_display(inside, root)
            self.assertEqual(shown, "boundary-pack/bench/dev.jsonl")
            self.assertFalse(shown.startswith("/"))
            outside = pathlib.Path(td) / "sibling-secret.txt"
            shown_outside = BUILD._safe_display(outside, root)
            self.assertEqual(shown_outside, "sibling-secret.txt")
            self.assertNotIn("/", shown_outside)
            self.assert_clean(self, shown + shown_outside, td)


class HashHelperBoundaryTests(_CleanAssertions, unittest.TestCase):

    def test_norm_prompt_and_trigram_boundaries(self):
        self.assertEqual(BUILD.norm_prompt("  A\t B\nC  "), "a b c")
        self.assertEqual(BUILD.norm_prompt(""), "")
        self.assertEqual(BUILD.norm_prompt("   "), "")
        self.assertEqual(BUILD.trigrams(""), set())
        self.assertEqual(BUILD.trigrams("a"), {"a"})
        self.assertEqual(BUILD.trigrams("ab"), {"ab"})
        self.assertEqual(BUILD.trigrams("abc"), {"abc"})
        self.assertEqual(BUILD.trigrams("AbC d"), {"abc", "bc ", "c d"})

    def test_jaccard_boundaries(self):
        self.assertEqual(BUILD.jaccard(set(), set()), 0.0)
        self.assertEqual(BUILD.jaccard(set(), {"abc"}), 0.0)
        self.assertEqual(BUILD.jaccard({"abc"}, set()), 0.0)
        self.assertEqual(BUILD.jaccard({"abc"}, {"abc"}), 1.0)
        self.assertEqual(BUILD.jaccard({"abc"}, {"xyz"}), 0.0)
        self.assertAlmostEqual(
            BUILD.jaccard({"a", "b"}, {"b", "c"}), 1.0 / 3.0)

    def test_hash_helpers_key_order_and_self_field_boundaries(self):
        row = {"id": "x-1", "prompt": "Boundary prompt.", "n": 1}
        flipped = {"n": 1, "prompt": "Boundary prompt.", "id": "x-1"}
        self.assertEqual(BUILD.source_hash(row), BUILD.source_hash(flipped))
        self.assertRegex(BUILD.source_hash(row), HEX64_RE)
        base_hash = BUILD.compute_trajectory_hash(row)
        with_self = dict(row, trajectory_hash="f" * 64)
        self.assertEqual(BUILD.compute_trajectory_hash(with_self), base_hash)
        extended = dict(row, extra="changes the hash")
        self.assertNotEqual(
            BUILD.compute_trajectory_hash(extended), base_hash)
        changed = dict(row, n=2)
        self.assertNotEqual(BUILD.source_hash(changed), BUILD.source_hash(row))


class ReceiptBoundaryTests(_CleanAssertions, unittest.TestCase):

    def test_receipt_hash_ignores_self_key_and_key_order(self):
        receipt_a = {
            "schema": "mogos.teacher-e2e-receipt/1",
            "verdict": "pass",
            "seed": 0,
            "packs": ["boundary-pack"],
        }
        receipt_b = {
            "packs": ["boundary-pack"],
            "seed": 0,
            "verdict": "pass",
            "schema": "mogos.teacher-e2e-receipt/1",
        }
        self.assertEqual(RECEIPT.compute_receipt_hash(receipt_a),
                         RECEIPT.compute_receipt_hash(receipt_b))
        with_junk_self = dict(receipt_a, receipt_hash="0" * 64)
        self.assertEqual(RECEIPT.compute_receipt_hash(with_junk_self),
                         RECEIPT.compute_receipt_hash(receipt_a))
        rendered = RECEIPT.render_receipt(with_junk_self)
        self.assertTrue(rendered.endswith("\n"))
        self.assertFalse(rendered.endswith("\n\n"))
        self.assertEqual(json.loads(rendered), with_junk_self)
        self.assert_clean(self, rendered)

    def test_single_record_e2e_receipt_stable_across_repeat_runs(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root, _pack = make_pack(base)
            receipt_a, code_a = RECEIPT.run_e2e_receipt(root, base / "work-a")
            receipt_b, code_b = RECEIPT.run_e2e_receipt(
                root, base / "deep" / "work-b")
            self.assertEqual((code_a, code_b), (0, 0))
            self.assertEqual(receipt_a, receipt_b)
            self.assertEqual(RECEIPT.render_receipt(receipt_a),
                             RECEIPT.render_receipt(receipt_b))
            self.assertEqual(receipt_a["verdict"], "pass")
            self.assertEqual(receipt_a["packs"], ["boundary-pack"])
            self.assertEqual(
                receipt_a["receipt_hash"],
                RECEIPT.compute_receipt_hash(receipt_a))
            self.assertRegex(receipt_a["receipt_hash"], HEX64_RE)
            self.assertRegex(receipt_a["corpus_sha256"], HEX64_RE)
            # Stage output files are basenames only: no separators at all.
            for stage in receipt_a["stages"]:
                output_file = stage["output_file"]
                if output_file is not None:
                    self.assertNotIn("/", output_file)
                    self.assertNotIn("\\", output_file)
            rendered = RECEIPT.render_receipt(receipt_a)
            self.assert_clean(self, rendered, td)
            for forbidden in ("timestamp", "created_at", "generated_at"):
                self.assertNotIn(forbidden, rendered)
            for work_name in ("work-a", "deep/work-b"):
                work = base / work_name
                corpus_bytes = (work / RECEIPT.CORPUS_NAME).read_bytes()
                self.assertEqual(
                    receipt_a["corpus_sha256"],
                    hashlib.sha256(corpus_bytes).hexdigest())
                for artifact in sorted(work.iterdir()):
                    if artifact.is_file():
                        self.assert_clean(
                            self,
                            artifact.read_bytes().decode("utf-8"), td)

    def test_malformed_fixture_e2e_receipt_fails_closed_stably(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            bad_text = _canon(DEV_ONE) + "\n{not json}\n"
            root, _pack = make_pack(base, dev_text=bad_text)
            receipt_a, code_a = RECEIPT.run_e2e_receipt(root, base / "work-a")
            receipt_b, code_b = RECEIPT.run_e2e_receipt(root, base / "work-b")
            self.assertEqual((code_a, code_b), (1, 1))
            self.assertEqual(RECEIPT.render_receipt(receipt_a),
                             RECEIPT.render_receipt(receipt_b))
            self.assertEqual(receipt_a["verdict"], "fail")
            self.assertFalse(receipt_a["ok"])
            self.assertIsNone(receipt_a["corpus_sha256"])
            self.assertIsNone(receipt_a["sft_sha256"])
            stages = {s["name"]: s for s in receipt_a["stages"]}
            self.assertEqual(stages["build"]["status"], "fail")
            for downstream in ("gate", "oracle_grader", "export_sft"):
                self.assertEqual(
                    stages[downstream]["detail"],
                    "skipped_due_to_prior_failure", downstream)
            self.assertEqual(
                receipt_a["receipt_hash"],
                RECEIPT.compute_receipt_hash(receipt_a))
            rendered = RECEIPT.render_receipt(receipt_a)
            self.assert_clean(self, rendered, td)


if __name__ == "__main__":
    unittest.main()
