"""Paired integrity tests for the teacher builder and exporter.

Stdlib unittest only. Synthetic fixtures live under hermetic
TemporaryDirectory trees; no network, no mocks, no real corpora.
Covers: Unicode-normalized matching, exact 13-word windows against
unseen prompts embedded in longer text, cross-pack unseen fencing
and global dedup, explicit training eligibility, contradictory or
malformed provenance, and never synthesizing missing oracle evidence.
"""

import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parents[1]
BUILDER = ROOT / "sidora" / "build_teacher_corpus_v2.py"
EXPORTER = ROOT / "sidora" / "export_teacher_sft.py"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILD = _load("build_teacher_corpus_v2", BUILDER)
EXPORT = _load("export_teacher_sft", EXPORTER)

WINDOW_WORDS = (
    "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike"
).split()
UNSEEN_13 = " ".join(WINDOW_WORDS)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _hash64(label):
    return _sha("hash:" + label)


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8",
    )
    return path


def _make_pack(root, slug, *, dev=None, unseen=None, receipt=None, layers=None, manifest_extra=None):
    pack = pathlib.Path(root) / slug
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    manifest = {"slug": slug}
    if manifest_extra:
        manifest.update(manifest_extra)
    (pack / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if dev is not None:
        _write_jsonl(pack / "bench" / "dev.jsonl", dev)
    if unseen is not None:
        _write_jsonl(pack / "bench" / "unseen.jsonl", unseen)
    if receipt is not None:
        (pack / "EVAL-RECEIPT-dev.json").write_text(json.dumps(receipt), encoding="utf-8")
    for stem, body in (layers or {"00-rules": "# Rules\n\nLog every lift carefully.\n"}).items():
        layer = pack / "layers" / f"{stem}.md"
        layer.parent.mkdir(parents=True, exist_ok=True)
        layer.write_text(body, encoding="utf-8")
    return pack


def _dev_record(row_id, prompt, *, with_oracle=True):
    record = {"id": row_id, "prompt": prompt}
    if with_oracle:
        record["oracle_kind"] = "python_exec"
        record["oracle_spec"] = {"test_code": "assert True"}
    return record


def _receipt(*ids):
    return {"adapted": {"results": [{"id": i, "passed": True, "detail": "ok"} for i in ids]}}


def _build(base, root):
    out = pathlib.Path(base) / "out.jsonl"
    proc = subprocess.run(
        [sys.executable, str(BUILDER), "--root", str(root), "--out", str(out)],
        capture_output=True, text=True, timeout=120, cwd=str(base),
    )
    return proc, out


def _rows(out):
    return [json.loads(line) for line in pathlib.Path(out).read_text(encoding="utf-8").splitlines() if line.strip()]


def _export_row(row_id, prompt, response, pack="alpha-pack", **extra):
    row = {
        "id": row_id, "pack": pack, "split": "dev", "prompt": prompt,
        "response": response, "oracle_outcome": "passed",
        "source_hash": _hash64("src:" + row_id),
    }
    row.update(extra)
    row.setdefault("trajectory_hash", _sha(EXPORT.canonical_json(row)))
    return row


class BuilderIntegrityTests(unittest.TestCase):
    def test_unicode_normalized_exact_unseen_blocked(self):
        composed = "Caf\u00e9 semaphore queues for harbor cranes briefly."
        decomposed = unicodedata.normalize("NFD", composed)
        fullwidth = "".join(
            chr(0xFF01 + ord(ch) - 0x21) if "!" <= ch <= "~" else ch for ch in composed
        )
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "inc"
            _make_pack(
                root, "alpha-pack",
                dev=[_dev_record("d1", decomposed), _dev_record("d2", "Harbor cranes queue semaphore lifts at dawn.")],
                unseen=[_dev_record("u1", fullwidth)],
                receipt=_receipt("d1", "d2"),
            )
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            ids = {r["trajectory_id"] for r in _rows(out)}
            self.assertNotIn("alpha-pack__dev__d1", ids)
            self.assertIn("alpha-pack__dev__d2", ids)
            self.assertIn("leaked_blocked=1", proc.stdout)

    def test_thirteen_word_window_in_longer_dev_prompt_blocked(self):
        long_prompt = f"Please review this note carefully now. {UNSEEN_13} Thank you."
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "inc"
            _make_pack(
                root, "alpha-pack",
                dev=[_dev_record("d1", long_prompt), _dev_record("d2", "Harbor cranes queue semaphore lifts at dawn.")],
                unseen=[_dev_record("u1", f"Context preamble. {UNSEEN_13} Context suffix.")],
                receipt=_receipt("d1", "d2"),
            )
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            ids = {r["trajectory_id"] for r in _rows(out)}
            self.assertNotIn("alpha-pack__dev__d1", ids)
            self.assertIn("alpha-pack__dev__d2", ids)

    def test_thirteen_window_shape_boundaries(self):
        unseen = [_dev_record("u1", UNSEEN_13)]
        fence = BUILD._LeakageFence(unseen)
        self.assertTrue(fence.blocks(UNSEEN_13))
        self.assertTrue(fence.blocks(f"prefix words here {UNSEEN_13} suffix words here"))
        # Window rule itself: exactly the 13-word window and no shorter.
        full = BUILD.word_windows(UNSEEN_13)
        self.assertEqual(full, {tuple(WINDOW_WORDS)})
        self.assertEqual(BUILD.word_windows(" ".join(WINDOW_WORDS[:12])), set())
        self.assertFalse(BUILD.word_windows(" ".join(reversed(WINDOW_WORDS))) & full)
        self.assertTrue(fence.blocks("Harbor cranes queue lifts.", f"Answer contains {UNSEEN_13} verbatim."))

    def test_cross_pack_unseen_fence_blocks_dev(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "inc"
            _make_pack(
                root, "alpha-pack",
                dev=[_dev_record("d1", "Velvet telescopes photograph amber canyon fossils remotely.")],
                unseen=[_dev_record("u1", "Quantum lanterns orbit violet harbor surveillance engines.")],
                receipt=_receipt("d1"),
            )
            _make_pack(
                root, "zeta-pack",
                dev=[_dev_record("d9", "Harbor cranes queue semaphore lifts at dawn.")],
                unseen=[_dev_record("u1", "Velvet telescopes photograph amber canyon fossils remotely.")],
                receipt=_receipt("d9"),
            )
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            ids = {r["trajectory_id"] for r in _rows(out)}
            self.assertNotIn("alpha-pack__dev__d1", ids)
            self.assertIn("zeta-pack__dev__d9", ids)

    def test_ineligible_pack_skipped_and_others_emit(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "inc"
            _make_pack(
                root, "alpha-pack",
                dev=[_dev_record("d1", "Harbor cranes queue semaphore lifts at dawn.")],
                unseen=[_dev_record("u1", "Quantum lanterns orbit violet engines.")],
                receipt=_receipt("d1"),
                manifest_extra={"eligible_for_training": False},
            )
            _make_pack(
                root, "zeta-pack",
                dev=[_dev_record("d2", "Lunar greenhouse irrigation cycles run clearly.")],
                unseen=[_dev_record("u1", "Velvet telescopes photograph amber fossils.")],
                receipt=_receipt("d2"),
            )
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            packs = {r["pack_slug"] for r in _rows(out)}
            self.assertEqual(packs, {"zeta-pack"})

    def test_contradictory_manifest_eligibility_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "inc"
            _make_pack(
                root, "alpha-pack",
                dev=[_dev_record("d1", "Harbor cranes queue semaphore lifts at dawn.")],
                unseen=[_dev_record("u1", "Quantum lanterns orbit violet engines.")],
                receipt=_receipt("d1"),
                manifest_extra={"eligible_for_training": True, "training_eligible": False},
            )
            out = base / "out.jsonl"
            out.write_text("sentinel\n", encoding="utf-8")
            proc, _ = _build(base, root)
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("contradictory", proc.stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), "sentinel\n")

    def test_malformed_manifest_eligibility_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "inc"
            _make_pack(
                root, "alpha-pack",
                dev=[_dev_record("d1", "Harbor cranes queue semaphore lifts at dawn.")],
                unseen=[_dev_record("u1", "Quantum lanterns orbit violet engines.")],
                receipt=_receipt("d1"),
                manifest_extra={"eligible_for_training": "yes"},
            )
            proc, _ = _build(base, root)
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_contradictory_dev_receipt_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "inc"
            _make_pack(
                root, "alpha-pack",
                dev=[_dev_record("d1", "Harbor cranes queue semaphore lifts at dawn.")],
                unseen=[_dev_record("u1", "Quantum lanterns orbit violet engines.")],
                receipt={"adapted": {"results": [
                    {"id": "d1", "passed": True, "detail": "ok"},
                    {"id": "d1", "passed": False, "detail": "bad"},
                ]}},
            )
            proc, _ = _build(base, root)
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("contradictory", proc.stderr)

    def test_passing_dev_without_oracle_evidence_never_synthesized(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "inc"
            bare = {"id": "d1", "prompt": "Harbor cranes queue semaphore lifts at dawn."}
            _make_pack(
                root, "alpha-pack",
                dev=[bare, _dev_record("d2", "Lunar greenhouse irrigation cycles run clearly.")],
                unseen=[_dev_record("u1", "Quantum lanterns orbit violet engines.")],
                receipt=_receipt("d1", "d2"),
            )
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            ids = {r["trajectory_id"] for r in _rows(out)}
            self.assertNotIn("alpha-pack__dev__d1", ids)
            self.assertIn("alpha-pack__dev__d2", ids)
            self.assertIn("leaked_blocked=1", proc.stdout)


class ExporterIntegrityTests(unittest.TestCase):
    def test_normalize_unicode_and_windows_helpers(self):
        self.assertEqual(EXPORT.normalize_text("ＣＡＦＥ\u0301  Things"), EXPORT.normalize_text("café things"))
        self.assertEqual(EXPORT.normalize_text("e\u0301lan"), EXPORT.normalize_text("\u00e9lan"))
        windows = EXPORT.word_windows(UNSEEN_13)
        self.assertEqual(windows, {tuple(WINDOW_WORDS)})
        self.assertEqual(EXPORT.word_windows(" ".join(WINDOW_WORDS[:12])), set())

    def test_overlaps_unseen_exact_window_and_embedded(self):
        unseen = [UNSEEN_13]
        self.assertTrue(EXPORT.overlaps_unseen(UNSEEN_13.upper(), unseen))
        self.assertTrue(EXPORT.overlaps_unseen(f"Review this {UNSEEN_13} carefully please.", unseen))
        self.assertFalse(EXPORT.word_windows(" ".join(reversed(WINDOW_WORDS))) & EXPORT.word_windows(UNSEEN_13))
        self.assertEqual(EXPORT.word_windows(UNSEEN_13), {tuple(WINDOW_WORDS)})
        self.assertEqual(EXPORT.word_windows(" ".join(WINDOW_WORDS[:12])), set())
        self.assertFalse(EXPORT.word_windows(" ".join(reversed(WINDOW_WORDS))) & EXPORT.word_windows(UNSEEN_13))

    def test_unicode_normalized_unseen_drop(self):
        rows = [
            _export_row("keep", "Harbor cranes queue semaphore lifts at dawn.", "Kept answer body."),
            _export_row("leak", unicodedata.normalize("NFD", "Caf\u00e9 semaphore queues for harbor cranes briefly."), "Leaked body."),
        ]
        unseen = ["CAF\u00c9 semaphore queues for harbor cranes briefly."]
        out_rows, stats = EXPORT.convert_records(rows, unseen, seed=42)
        self.assertEqual(stats["leaked"], 1)
        self.assertEqual([r["id"] for r in out_rows], ["keep"])

    def test_embedded_thirteen_window_in_instruction_and_response_leaked(self):
        rows = [
            _export_row("keep", "Harbor cranes queue semaphore lifts at dawn.", "Kept answer body."),
            _export_row("leak1", f"Please review {UNSEEN_13} carefully now.", "Instruction leak body."),
            _export_row("leak2", "A wholly unrelated harbor question here.", f"Answer quotes {UNSEEN_13} verbatim."),
        ]
        out_rows, stats = EXPORT.convert_records(rows, [UNSEEN_13], seed=42)
        self.assertEqual(stats["leaked"], 2)
        self.assertEqual([r["id"] for r in out_rows], ["keep"])

    def test_alternate_unseen_reference_blocks_answer(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _write_jsonl(root / "peer" / "bench" / "unseen_100.jsonl", [{
                "id": "peer", "prompt": "new prompt", "reference": "held out answer"}])
            rows = [_export_row("r", "different question", "Held OUT answer")]
            output, stats = EXPORT.convert_records(rows, root_index=EXPORT.HoldoutIndex.from_root(root))
            self.assertEqual((output, stats["leaked"]), ([], 1))

    def test_global_dedup_across_packs(self):
        rows = [
            _export_row("a1", "Explain semaphore queues for harbor cranes.", "Shared answer body.", pack="alpha-pack"),
            _export_row("z1", "  explain   SEMAPHORE queues for harbor cranes. ", "shared answer body.", pack="zeta-pack"),
            _export_row("z2", "Describe lunar greenhouse irrigation cycles.", "Distinct answer body.", pack="zeta-pack"),
        ]
        out_rows, stats = EXPORT.convert_records(rows, [], seed=42)
        self.assertEqual(stats, {"in": 3, "dropped": 0, "leaked": 0, "deduped": 1, "out": 2})
        self.assertEqual(len(out_rows), 2)

    def test_contradictory_provenance_dropped(self):
        rows = [
            _export_row("keep", "Harbor cranes queue semaphore lifts at dawn.", "Kept answer body."),
            _export_row("bad1", "First contradictory instruction about canals.", "Body one.", oracle_verdict="failed"),
            _export_row("bad2", "Second contradictory instruction about violins.", "Body two.", passed=False),
            _export_row("bad3", "Third contradictory instruction about telescopes.", "Body three.", split="unseen"),
            _export_row("bad4", "Fourth contradictory instruction about gardens.", "Body four.", split="train", trajectory_hash="0" * 64),
            _export_row("bad5", "Fifth contradictory instruction about markets.", "Body five.", eligible_for_training=False),
            _export_row("bad6", "Sixth contradictory instruction about signals.", "Body six.", infra_error=True),
        ]
        out_rows, stats = EXPORT.convert_records(rows, [], seed=42)
        self.assertEqual(stats["dropped"], 6)
        self.assertEqual([r["id"] for r in out_rows], ["keep"])

    def test_malformed_provenance_hash_fails_export(self):
        rows = [_export_row("bad", "Harbor cranes queue semaphore lifts at dawn.", "Body.", source_hash="not-a-hash")]
        with self.assertRaises(ValueError):
            EXPORT.convert_records(rows, [], seed=42)
        rows2 = [_export_row("bad2", "Harbor cranes queue semaphore lifts at dawn.", "Body.", trajectory_hash="xyz")]
        with self.assertRaises(ValueError):
            EXPORT.convert_records(rows2, [], seed=42)

    def test_non_dev_and_missing_evidence_rows_dropped(self):
        rows = [
            _export_row("keep", "Harbor cranes queue semaphore lifts at dawn.", "Kept answer body."),
            _export_row("bad", "Quantum lanterns orbit violet engines slowly.", "Body.", split="unseen"),
            {"id": "bare", "prompt": "No verdict instruction about harbors.", "response": "Body."},
        ]
        out_rows, stats = EXPORT.convert_records(rows, [], seed=42)
        self.assertEqual(stats["dropped"], 2)
        self.assertEqual([r["id"] for r in out_rows], ["keep"])

    def test_malformed_unseen_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            bad = base / "unseen.jsonl"
            bad.write_text('{"id": "u1", "prompt": "broken"\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                EXPORT.load_unseen_prompts([bad])
            empty_prompt = base / "unseen2.jsonl"
            empty_prompt.write_text('{"id": "u1"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                EXPORT.load_unseen_prompts([empty_prompt])

    def test_cli_paired_export_fail_closed_no_partial_output(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            corpus = _write_jsonl(base / "teacher.jsonl", [
                _export_row("keep", "Harbor cranes queue semaphore lifts at dawn.", "Kept answer body."),
                _export_row("leak", f"Embedded note {UNSEEN_13} inside.", "Leaked body."),
            ])
            unseen = _write_jsonl(base / "unseen.jsonl", [{"id": "u1", "prompt": UNSEEN_13}])
            out = base / "sft.jsonl"
            proc = subprocess.run(
                [sys.executable, str(EXPORTER), "--input", str(corpus), "--out", str(out), "--unseen", str(unseen), "--seed", "42"],
                capture_output=True, text=True, timeout=120, cwd=str(base),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            manifest = json.loads(pathlib.Path(str(out) + ".stats.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["leaked"], 1)
            self.assertEqual(manifest["out"], 1)
            self.assertEqual(manifest["in"], manifest["dropped"] + manifest["leaked"] + manifest["deduped"] + manifest["out"])
            # Malformed provenance must fail without touching outputs.
            bad_corpus = _write_jsonl(base / "bad.jsonl", [
                _export_row("bad", "Harbor cranes queue semaphore lifts at dawn.", "Body.", source_hash="short"),
            ])
            bad_out = base / "bad_sft.jsonl"
            bad_out.write_text("sentinel\n", encoding="utf-8")
            proc2 = subprocess.run(
                [sys.executable, str(EXPORTER), "--input", str(bad_corpus), "--out", str(bad_out)],
                capture_output=True, text=True, timeout=120, cwd=str(base),
            )
            self.assertNotEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)
            self.assertEqual(bad_out.read_text(encoding="utf-8"), "sentinel\n")



class RootLocalDataTests(unittest.TestCase):
    def test_exporter_cli_on_real_local_files(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            corpus = _write_jsonl(base / "teacher.jsonl", [
                _export_row("keep", "Harbor cranes queue semaphore lifts at dawn.", "Kept answer body."),
                _export_row("fail", "Quantum lanterns orbit violet engines slowly.", "Bad body.", oracle_outcome="failed"),
            ])
            unseen = _write_jsonl(base / "unseen.jsonl", [{"id": "u1", "prompt": "Velvet telescopes photograph amber fossils."}])
            out = base / "sft.jsonl"
            proc = subprocess.run(
                [sys.executable, str(EXPORTER), "--input", str(corpus), "--out", str(out), "--unseen", str(unseen), "--seed", "42"],
                capture_output=True, text=True, timeout=120, cwd=str(base),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual([r["id"] for r in rows], ["keep"])
            manifest = json.loads(pathlib.Path(str(out) + ".stats.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["in"], 2)
            self.assertEqual(manifest["dropped"], 1)
            self.assertEqual(manifest["out"], 1)

    def test_malformed_provenance_failure_case(self):
        rows = [_export_row("bad", "Harbor cranes queue semaphore lifts at dawn.", "Body.", source_hash="short")]
        with self.assertRaises(ValueError):
            EXPORT.convert_records(rows, [], seed=42)


if __name__ == "__main__":
    unittest.main()
