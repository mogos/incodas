"""Permutation determinism property tests for SiDoRA v2 corpora.

Distinct from tests/test_teacher_corpus_gate_property.py (gate schema
and pass-rate boundaries) and tests/test_sidora_v2_distillation_boundaries.py
(single-record boundaries): these tests pin input-permutation invariance
of the real pipelines in sidora/build_teacher_corpus_v2.py,
sidora/export_teacher_sft.py, and evals/teacher_corpus_gate.py.

Behaviours pinned here are read from the real code:

* Builder: dev rows are consumed sorted by (id, canonical JSON), receipt
  results sorted by (id, trial, canonical JSON) with first-wins on a
  repeated id, layers sorted by file name, packs discovered in sorted
  order, trajectories sorted by trajectory_id, seed validated but never
  affecting content. Duplicate trajectory ids, duplicate normalized
  prompts, or duplicate trajectory hashes within a pack are rejected
  with ValueError, never silently dropped. Empty inputs fail closed
  (no packs, or a pack with no emitted trajectories), while
  render_jsonl([]) is exactly b"".
* Exporter: dedup survivors are chosen by sorting on
  (dedup_hash, canonical JSON of the source row), so the winner never
  depends on input order; exact and normalized duplicates are deduped
  (counted, not rejected); a fixed seed shuffle of the hash-sorted
  survivors makes output bytes input-order invariant. Empty input
  exports an empty file with a zeroed manifest.
* Gate: counts, sorted duplicate lists, and hash sets are permutation
  invariant; rows are never deduped (total counts every row); the
  per-record line field is positional metadata and is normalized away
  when comparing permuted reports. Empty corpora exit 2.

Stdlib unittest only. Tempfile trees only. No absolute host paths and
no U+2014 in any output asserted here.
"""

import hashlib
import importlib.util
import json
import pathlib
import random
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / "sidora" / "build_teacher_corpus_v2.py"
EXPORT_SCRIPT = ROOT / "sidora" / "export_teacher_sft.py"
GATE_SCRIPT = ROOT / "evals" / "teacher_corpus_gate.py"
EM_DASH = chr(8212)
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILD = _load_module("sidora_v2_perm_builder", BUILD_SCRIPT)
EXPORT = _load_module("sidora_v2_perm_exporter", EXPORT_SCRIPT)
GATE = _load_module("sidora_v2_perm_gate", GATE_SCRIPT)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _permutations(rows, seeds=(0, 1, 2, 3, 7, 42)):
    """Yield the original, the reverse, and seeded shuffles of rows."""
    yield list(rows)
    yield list(reversed(rows))
    for seed in seeds:
        shuffled = list(rows)
        random.Random(seed).shuffle(shuffled)
        yield shuffled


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


LAYER_A = "# Alpha invariants\n\nKeep the ledger balanced.\n"
LAYER_B = "# Beta invariants\n\nRecord every tide reading.\n"


def dev_row(rid, prompt):
    return {"id": rid, "prompt": prompt, "oracle_kind": "exact",
            "oracle_spec": {"expected": rid}}


def passed_receipt(rid, trial=0, detail="ok"):
    return {"id": rid, "trial": trial, "passed": True,
            "detail": detail, "infra_error": False}


def write_pack(root, slug, dev_rows, receipt_results, layers,
               unseen_rows=(), reverse_keys=False):
    pack = pathlib.Path(root) / slug
    pack.mkdir(parents=True, exist_ok=True)
    (pack / "manifest.json").write_text(
        json.dumps({"slug": slug}), encoding="utf-8")
    _write_jsonl(pack / "bench" / "dev.jsonl", dev_rows,
                 reverse_keys=reverse_keys)
    _write_jsonl(pack / "bench" / "unseen.jsonl", list(unseen_rows),
                 reverse_keys=reverse_keys)
    (pack / "EVAL-RECEIPT-dev.json").write_text(
        json.dumps({"adapted": {"results": receipt_results}},
                   ensure_ascii=False), encoding="utf-8")
    for stem, body in layers:
        layer_path = pack / "layers" / (stem + ".md")
        layer_path.parent.mkdir(parents=True, exist_ok=True)
        layer_path.write_text(body, encoding="utf-8")
    return pack


def default_dev_rows():
    return [
        dev_row("p-001", "Describe how harbor bells guide fog traffic."),
        dev_row("p-002", "Explain why quartz clocks drift in cold rooms."),
        dev_row("p-003", "Summarize the ferry timetable for winter storms."),
        dev_row("p-004", "List the songs sung when the net mending ends."),
        dev_row("p-005", "Tell how orchard ladders are stored each autumn."),
    ]


def default_unseen_rows():
    return [
        dev_row("u-001", "Quantum orchids pollinate violet semaphore towers."),
        dev_row("u-002", "Basalt choirs rehearse beneath glacier lagoons."),
    ]


def default_layers():
    return [("00-alpha", LAYER_A), ("01-beta", LAYER_B)]


def build_bytes(root, seed=0):
    trajectories, stats = BUILD.build_corpus(root, seed=seed)
    data = BUILD.render_jsonl(trajectories)
    return trajectories, stats, data


class CleanAssertions:
    def assert_clean(self, case, text, *host_paths):
        if isinstance(text, bytes):
            text = text.decode("utf-8")
        case.assertNotIn(EM_DASH, text)
        case.assertNotIn(str(ROOT), text)
        for host_path in host_paths:
            if host_path:
                case.assertNotIn(str(host_path), text)


class CanonicalJsonDeterminismTests(CleanAssertions, unittest.TestCase):
    def test_canonical_json_invariant_to_key_order_nested(self):
        forward = {"b": {"y": 1, "x": [3, 2, 1]}, "a": "text", "c": None}
        backward = {"c": None, "a": "text", "b": {"x": [3, 2, 1], "y": 1}}
        for module in (BUILD, EXPORT, GATE):
            self.assertEqual(module.canonical_json(forward),
                             module.canonical_json(backward))
        # All three modules agree byte for byte on the canonical form.
        rendered = {m.canonical_json(forward) for m in (BUILD, EXPORT, GATE)}
        self.assertEqual(len(rendered), 1)

    def test_canonical_json_is_compact_sorted_and_unicode_raw(self):
        text = BUILD.canonical_json({"zeta": "cafe\u0301", "alpha": 1})
        self.assertEqual(text, '{"alpha":1,"zeta":"cafe\u0301"}'.replace(
            "\\u0301", "\u0301"))
        self.assertNotIn(", ", text)
        self.assertNotIn(": ", text)
        self.assertNotIn("\\u00e9", text)
        # List order is data, not key order: permutations stay distinct.
        self.assertNotEqual(BUILD.canonical_json([1, 2, 3]),
                            BUILD.canonical_json([3, 2, 1]))

    def test_trajectory_hash_invariant_to_key_order_and_stale_hash(self):
        row = {"id": "x-1", "prompt": "A prompt.", "oracle_score": 1.0}
        flipped = {"oracle_score": 1.0, "prompt": "A prompt.", "id": "x-1"}
        expected = BUILD.compute_trajectory_hash(row)
        self.assertEqual(expected, BUILD.compute_trajectory_hash(flipped))
        self.assertEqual(expected, GATE.compute_trajectory_hash(flipped))
        # An existing trajectory_hash key is excluded from its own hash.
        stamped = dict(row, trajectory_hash="0" * 64)
        self.assertEqual(expected, BUILD.compute_trajectory_hash(stamped))

    def test_source_hash_invariant_to_bench_key_order(self):
        record = dev_row("p-009", "Permuted keys must not change source.")
        flipped = {k: record[k] for k in reversed(list(record.keys()))}
        self.assertEqual(BUILD.source_hash(record),
                         BUILD.source_hash(flipped))
        self.assertEqual(BUILD.source_hash(record), _sha(_canon(record)))

    def test_empty_containers_canonicalize_stably(self):
        self.assertEqual(BUILD.canonical_json({}), "{}")
        self.assertEqual(BUILD.canonical_json([]), "[]")
        self.assertEqual(BUILD.canonical_json({}), BUILD.canonical_json({}))


class BuilderPermutationTests(CleanAssertions, unittest.TestCase):
    def test_row_receipt_and_unseen_permutations_identical_bytes(self):
        dev = default_dev_rows()
        unseen = default_unseen_rows()
        receipts = [passed_receipt(r["id"]) for r in dev]
        with tempfile.TemporaryDirectory() as td:
            reference = None
            for index, perm in enumerate(_permutations(dev)):
                root = pathlib.Path(td) / ("tree%d" % index) / "incodas"
                root.mkdir(parents=True)
                perm_receipts = list(receipts)
                random.Random(100 + index).shuffle(perm_receipts)
                perm_unseen = list(unseen)
                random.Random(200 + index).shuffle(perm_unseen)
                write_pack(root, "perm-pack", perm, perm_receipts,
                           default_layers(), unseen_rows=perm_unseen)
                trajectories, stats, data = build_bytes(root)
                self.assert_clean(self, data, td)
                if reference is None:
                    reference = (data, stats,
                                 [t["trajectory_hash"] for t in trajectories])
                else:
                    self.assertEqual(data, reference[0])
                    self.assertEqual(stats, reference[1])
                    self.assertEqual(
                        [t["trajectory_hash"] for t in trajectories],
                        reference[2])
            last_rows, _last_stats = BUILD.build_corpus(root)
            ids = [t["trajectory_id"] for t in last_rows]
            self.assertEqual(len(ids), 7)  # 5 dev tasks + 2 layer rules

    def test_layer_creation_order_permutation_identical(self):
        dev = default_dev_rows()[:2]
        receipts = [passed_receipt(r["id"]) for r in dev]
        with tempfile.TemporaryDirectory() as td:
            datas = []
            for index, layers in enumerate(
                    _permutations(default_layers(), seeds=(1,))):
                root = pathlib.Path(td) / ("tree%d" % index) / "incodas"
                root.mkdir(parents=True)
                write_pack(root, "perm-pack", dev, receipts, layers,
                           unseen_rows=default_unseen_rows())
                _traj, _stats, data = build_bytes(root)
                datas.append(data)
            self.assertGreater(len(set(datas)), 0)
            self.assertEqual(len(set(datas)), 1)

    def test_builder_seed_never_changes_output(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            root.mkdir(parents=True)
            write_pack(root, "perm-pack", default_dev_rows(),
                       [passed_receipt(r["id"]) for r in default_dev_rows()],
                       default_layers(), unseen_rows=default_unseen_rows())
            datas = {build_bytes(root, seed=s)[2] for s in (0, 1, 42, -7, 10 ** 6)}
            self.assertEqual(len(datas), 1)

    def test_builder_rejects_non_integer_seed(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            root.mkdir(parents=True)
            write_pack(root, "perm-pack", default_dev_rows()[:1],
                       [passed_receipt("p-001")], default_layers())
            for bad_seed in (True, False, "0", 1.5, None):
                with self.assertRaises(ValueError):
                    BUILD.build_corpus(root, seed=bad_seed)

    def test_reversed_bench_json_keys_identical_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            datas = []
            for index, flip in enumerate((False, True)):
                root = pathlib.Path(td) / ("tree%d" % index) / "incodas"
                root.mkdir(parents=True)
                write_pack(root, "perm-pack", default_dev_rows(),
                           [passed_receipt(r["id"]) for r in default_dev_rows()],
                           default_layers(),
                           unseen_rows=default_unseen_rows(),
                           reverse_keys=flip)
                datas.append(build_bytes(root)[2])
            self.assertEqual(datas[0], datas[1])

    def test_multi_pack_creation_order_permutation_identical(self):
        def tree(base, order):
            root = pathlib.Path(base) / "incodas"
            root.mkdir(parents=True)
            for slug in order:
                row = dev_row(slug + "-001",
                              "A distinct prompt about " + slug + " harbors.")
                write_pack(root, slug, [row], [passed_receipt(row["id"])],
                           [("00-core", "# Core for " + slug + "\n")],
                           unseen_rows=default_unseen_rows())
            return root

        with tempfile.TemporaryDirectory() as td:
            forward = build_bytes(tree(pathlib.Path(td) / "fwd",
                                       ["alpha-pack", "zeta-pack"]))[2]
            backward = build_bytes(tree(pathlib.Path(td) / "bwd",
                                        ["zeta-pack", "alpha-pack"]))[2]
            self.assertEqual(forward, backward)
            self.assert_clean(self, forward, td)


class BuilderDuplicateAndEmptyTests(CleanAssertions, unittest.TestCase):
    def _root(self, td, dev, receipts, layers=None):
        root = pathlib.Path(td) / "incodas"
        root.mkdir(parents=True, exist_ok=True)
        write_pack(root, "perm-pack", dev, receipts,
                   default_layers() if layers is None else layers,
                   unseen_rows=default_unseen_rows())
        return root

    def test_duplicate_dev_id_rejected_under_permutation(self):
        one = dev_row("dup-001", "First wording of the duplicated task.")
        two = dev_row("dup-001", "Second wording of the duplicated task.")
        with tempfile.TemporaryDirectory() as td:
            for index, perm in enumerate(_permutations([one, two])):
                root = self._root(pathlib.Path(td) / ("t%d" % index), perm,
                                  [passed_receipt("dup-001")])
                with self.assertRaises(ValueError) as ctx:
                    BUILD.build_corpus(root)
                message = str(ctx.exception)
                self.assertIn("duplicate trajectory_id", message)
                self.assertIn("perm-pack__dev__dup-001", message)
                self.assert_clean(self, message, td)

    def test_exact_duplicate_dev_record_rejected(self):
        row = dev_row("dup-002", "The exact same record appears twice here.")
        with tempfile.TemporaryDirectory() as td:
            root = self._root(td, [row, dict(row)], [passed_receipt("dup-002")])
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(root)
            self.assertIn("duplicate", str(ctx.exception))
            self.assert_clean(self, str(ctx.exception), td)

    def test_duplicate_normalized_prompt_rejected(self):
        one = dev_row("dup-003", "Shared prompt wording for the fence test.")
        two = dev_row("dup-004", "shared  prompt wording for the fence test.")
        with tempfile.TemporaryDirectory() as td:
            for index, perm in enumerate(_permutations([one, two], seeds=(5,))):
                root = self._root(pathlib.Path(td) / ("t%d" % index), perm,
                                  [passed_receipt("dup-003"),
                                   passed_receipt("dup-004")])
                with self.assertRaises(ValueError) as ctx:
                    BUILD.build_corpus(root)
                self.assertIn("duplicate prompt", str(ctx.exception))

    def test_duplicate_receipt_id_first_trial_wins_failed(self):
        row = dev_row("r-001", "Receipt trial ordering decides admission here.")
        failed_first = {"id": "r-001", "trial": 0, "passed": False,
                        "detail": "oracle mismatch", "infra_error": False}
        passed_later = {"id": "r-001", "trial": 1, "passed": True,
                        "detail": "ok", "infra_error": False}
        with tempfile.TemporaryDirectory() as td:
            for index, perm in enumerate(
                    _permutations([failed_first, passed_later], seeds=(3,))):
                root = self._root(pathlib.Path(td) / ("t%d" % index), [row], perm)
                trajectories, _stats = BUILD.build_corpus(root)
                kinds = [t["kind"] for t in trajectories]
                self.assertEqual(kinds, ["layer_rule", "layer_rule"])

    def test_duplicate_receipt_id_first_trial_wins_passed(self):
        row = dev_row("r-002", "Receipt trial ordering decides admission here.")
        passed_first = {"id": "r-002", "trial": 0, "passed": True,
                        "detail": "ok", "infra_error": False}
        failed_later = {"id": "r-002", "trial": 1, "passed": False,
                        "detail": "oracle mismatch", "infra_error": False}
        with tempfile.TemporaryDirectory() as td:
            for index, perm in enumerate(
                    _permutations([passed_first, failed_later], seeds=(3,))):
                root = self._root(pathlib.Path(td) / ("t%d" % index), [row], perm)
                trajectories, _stats = BUILD.build_corpus(root)
                dev_ids = [t["trajectory_id"] for t in trajectories
                           if t["kind"] == "dev_task"]
                self.assertEqual(dev_ids, ["perm-pack__dev__r-002"])

    def test_no_packs_fails_closed_cleanly(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "bare"
            root.mkdir()
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(root)
            self.assertIn("no pack manifests", str(ctx.exception))
            self.assert_clean(self, str(ctx.exception), td)

    def test_pack_without_layers_or_passing_dev_fails_coverage(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            root.mkdir(parents=True)
            write_pack(root, "perm-pack", [], [], [], unseen_rows=[])
            with self.assertRaises(ValueError) as ctx:
                BUILD.build_corpus(root)
            self.assertIn("coverage", str(ctx.exception))
            self.assert_clean(self, str(ctx.exception), td)

    def test_render_jsonl_empty_is_empty_bytes(self):
        self.assertEqual(BUILD.render_jsonl([]), b"")
        self.assertEqual(EXPORT.render_sft_jsonl([]), b"")

    def test_host_paths_in_prompts_and_layers_are_scrubbed(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            root.mkdir(parents=True)
            root_resolved = root.resolve()
            pack_resolved = (root_resolved / "perm-pack")
            row = dev_row("p-001",
                          "Explain wiring near %s and %s today."
                          % (root_resolved.as_posix(),
                             pack_resolved.as_posix()))
            layer = "# Rules\n\nNever store files under %s directly.\n" % (
                root_resolved.as_posix())
            write_pack(root, "perm-pack", [row], [passed_receipt("p-001")],
                       [("00-core", layer)],
                       unseen_rows=default_unseen_rows())
            _traj, _stats, data = build_bytes(root)
            self.assert_clean(self, data, td, root_resolved)
            self.assertIn(b"Explain wiring near . and . today.", data)


def export_row(row_id, prompt, response, **extra):
    row = {"id": row_id, "pack": "perm-pack", "split": "dev",
           "prompt": prompt, "response": response,
           "oracle_outcome": "passed"}
    row.update(extra)
    return row


def default_export_rows():
    rows = []
    for i in range(6):
        rows.append(export_row(
            "e-%03d" % i,
            "Instruction number %d about topic %d." % (i, i),
            "Response number %d about topic %d." % (i, i)))
    return rows


class ExporterPermutationTests(CleanAssertions, unittest.TestCase):
    def test_convert_records_permutations_identical_bytes(self):
        rows = default_export_rows()
        reference = None
        for perm in _permutations(rows):
            out, stats = EXPORT.convert_records(perm, seed=42)
            data = EXPORT.render_sft_jsonl(out)
            if reference is None:
                reference = (data, stats)
            else:
                self.assertEqual(data, reference[0])
                self.assertEqual(stats, reference[1])
        self.assertEqual(reference[1],
                         {"in": 6, "dropped": 0, "leaked": 0,
                          "deduped": 0, "out": 6})
        self.assert_clean(self, reference[0])

    def test_unseen_permutation_and_leakage_counts_invariant(self):
        rows = default_export_rows()
        rows.append(export_row("e-leak", "Harbor bells guide fog traffic tonight.",
                               "A leaked answer that must be fenced out."))
        unseen = ["Unrelated unseen prompt about basalt lagoons.",
                  "Harbor bells guide fog traffic tonight."]
        reference = None
        for perm in _permutations(rows, seeds=(2, 9)):
            for perm_unseen in (unseen, list(reversed(unseen))):
                out, stats = EXPORT.convert_records(perm, perm_unseen, seed=7)
                data = EXPORT.render_sft_jsonl(out)
                if reference is None:
                    reference = (data, stats)
                else:
                    self.assertEqual(data, reference[0])
                    self.assertEqual(stats, reference[1])
        self.assertEqual(reference[1]["leaked"], 1)
        self.assertNotIn(b"leaked answer", reference[0])

    def test_exact_duplicate_rows_deduped_not_rejected(self):
        dupe = export_row("e-dup", "Duplicate me please now.", "One answer.")
        rows = default_export_rows()[:3] + [dupe, dict(dupe), dict(dupe)]
        reference = None
        for perm in _permutations(rows, seeds=(4,)):
            out, stats = EXPORT.convert_records(perm, seed=42)
            data = EXPORT.render_sft_jsonl(out)
            if reference is None:
                reference = (data, stats)
            else:
                self.assertEqual(data, reference[0])
                self.assertEqual(stats, reference[1])
        self.assertEqual(reference[1]["deduped"], 2)
        self.assertEqual(reference[1]["out"], 4)
        self.assertEqual(reference[0].count(b"e-dup"), 1)

    def test_normalized_duplicate_rows_deduped(self):
        loud = export_row("e-loud", "Same   QUESTION here please.",
                          "Same   ANSWER here.")
        quiet = export_row("e-quiet", "same question here please.",
                           "same answer here.")
        self.assertEqual(EXPORT.dedup_hash(loud["prompt"], loud["response"]),
                         EXPORT.dedup_hash(quiet["prompt"], quiet["response"]))
        for perm in _permutations([loud, quiet], seeds=(1,)):
            out, stats = EXPORT.convert_records(perm, seed=42)
            self.assertEqual(len(out), 1)
            self.assertEqual(stats["deduped"], 1)
            self.assertEqual(stats["in"], 2)

    def test_dedup_winner_is_canonical_minimum_under_permutation(self):
        first = export_row("b-row", "Tiebreak question here.", "Tiebreak answer.",
                           extra="zzz")
        second = export_row("a-row", "Tiebreak question here.", "Tiebreak answer.",
                            extra="aaa")
        expected_winner = min((first, second),
                              key=lambda r: EXPORT.canonical_json(r))
        for perm in _permutations([first, second], seeds=(8,)):
            out, stats = EXPORT.convert_records(perm, seed=42)
            self.assertEqual(stats["deduped"], 1)
            self.assertEqual(out[0]["id"], expected_winner["id"])

    def test_empty_convert_records_zeroed_stats(self):
        out, stats = EXPORT.convert_records([])
        self.assertEqual(out, [])
        self.assertEqual(stats, {"in": 0, "dropped": 0, "leaked": 0,
                                 "deduped": 0, "out": 0})
        self.assertEqual(EXPORT.render_sft_jsonl(out), b"")

    def test_exporter_rejects_non_integer_seed(self):
        for bad_seed in (True, False, "42", 1.25, None):
            with self.assertRaises(ValueError):
                EXPORT.convert_records(default_export_rows(), seed=bad_seed)

    def test_export_empty_file_writes_empty_output_and_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            source = base / "empty.jsonl"
            source.write_text("\n\n   \n", encoding="utf-8")
            out_path = base / "nested" / "sft.jsonl"
            manifest = EXPORT.export_teacher_sft(source, out_path)
            self.assertEqual(out_path.read_bytes(), b"")
            self.assertEqual(manifest["in"], 0)
            self.assertEqual(manifest["out"], 0)
            self.assertEqual(manifest["output_sha256"], EMPTY_SHA256)
            manifest_text = (base / "nested" / "sft.jsonl.stats.json").read_text(
                encoding="utf-8")
            self.assert_clean(self, manifest_text, td)
            self.assertEqual(json.loads(manifest_text)["input_file"],
                             "empty.jsonl")
            self.assertEqual(json.loads(manifest_text)["output_file"],
                             "sft.jsonl")

    def test_repeat_export_byte_identical_mangled_input_order(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            outputs = []
            manifests = []
            for index, perm in enumerate(_permutations(default_export_rows())):
                source = base / ("in%d.jsonl" % index)
                _write_jsonl(source, perm)
                out_path = base / ("out%d.jsonl" % index)
                manifests.append(EXPORT.export_teacher_sft(source, out_path))
                outputs.append(out_path.read_bytes())
            self.assertEqual(len(set(outputs)), 1)
            self.assert_clean(self, outputs[0], td)
            for manifest in manifests:
                self.assertEqual(manifest["output_sha256"],
                                 _sha(outputs[0].decode("utf-8")))
            self.assertEqual([m["output_file"] for m in manifests],
                             ["out%d.jsonl" % i for i in range(len(manifests))])


def gate_row(row_id, prompt, source_text=None):
    row = {"id": row_id, "pack": "alpha-pack", "split": "dev",
           "prompt": prompt, "oracle_outcome": True,
           "source_hash": _sha(source_text or ("source:" + row_id))}
    row["trajectory_hash"] = GATE.compute_trajectory_hash(row)
    return row


def normalized_records(report):
    """Report records with positional line numbers removed, sorted by id."""
    cleaned = []
    for record in report["records"]:
        item = dict(record)
        item.pop("line", None)
        item.pop("file", None)
        cleaned.append(item)
    return sorted(cleaned, key=lambda r: (r.get("id") or "", r.get("verdict") or ""))


class GatePermutationTests(CleanAssertions, unittest.TestCase):
    def test_clean_corpus_permutation_invariant_gate_summary(self):
        rows = [gate_row("g-%03d" % i, "Gate prompt number %d." % i)
                for i in range(5)]
        reference = None
        with tempfile.TemporaryDirectory() as td:
            for index, perm in enumerate(_permutations(rows)):
                path = pathlib.Path(td) / ("gate%d.jsonl" % index)
                _write_jsonl(path, perm)
                report = GATE.evaluate_corpus([path])
                self.assertEqual(report["exit_code"], 0, GATE.render_report(report))
                summary = (report["counts"], report["oracle_pass_rate"],
                           report["duplicate_ids"],
                           report["duplicate_trajectory_hashes"],
                           normalized_records(report), report["gates"])
                if reference is None:
                    reference = summary
                else:
                    self.assertEqual(summary, reference)
                self.assert_clean(self, GATE.render_report(report), td)

    def test_duplicate_ids_not_deduped_and_permutation_invariant(self):
        dupe = gate_row("g-dup", "Duplicated gate prompt here.",
                        source_text="only-once")
        rows = [gate_row("g-001", "A unique gate prompt here."), dupe, dict(dupe)]
        reference = None
        with tempfile.TemporaryDirectory() as td:
            for index, perm in enumerate(_permutations(rows, seeds=(6,))):
                path = pathlib.Path(td) / ("gate%d.jsonl" % index)
                _write_jsonl(path, perm)
                report = GATE.evaluate_corpus([path])
                self.assertEqual(report["exit_code"], 1)
                self.assertEqual(report["counts"]["total"], 3)
                self.assertEqual(report["duplicate_ids"], ["g-dup"])
                self.assertEqual(report["duplicate_trajectory_hashes"],
                                 [dupe["trajectory_hash"]])
                summary = normalized_records(report)
                if reference is None:
                    reference = summary
                else:
                    self.assertEqual(summary, reference)

    def test_gate_empty_corpus_variants_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            cases = []
            empty = pathlib.Path(td) / "empty.jsonl"
            empty.write_text("", encoding="utf-8")
            blank = pathlib.Path(td) / "blank.jsonl"
            blank.write_text("\n  \n\n", encoding="utf-8")
            cases.append(GATE.evaluate_corpus([empty]))
            cases.append(GATE.evaluate_corpus([blank]))
            cases.append(GATE.evaluate_corpus([]))
            for report in cases:
                self.assertEqual(report["exit_code"], 2)
                self.assertFalse(report["ok"])
                self.assertEqual(report["total_rows"], 0)
                self.assertEqual(report["oracle_pass_rate"], 0.0)
                codes = [e["code"] for e in report["malformed_errors"]]
                self.assertIn("empty_corpus", codes)
                self.assert_clean(self, GATE.render_report(report), td)

    def test_gate_missing_file_and_empty_report_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            missing = pathlib.Path(td) / "absent.jsonl"
            first = GATE.evaluate_corpus([missing])
            second = GATE.evaluate_corpus([missing])
            self.assertEqual(first["exit_code"], 2)
            self.assertEqual(GATE.render_report(first), GATE.render_report(second))
            self.assertEqual(first["malformed_errors"][0]["code"],
                             "unreadable_input")
            self.assertEqual(first["malformed_errors"][0]["file"], "absent.jsonl")
            self.assert_clean(self, GATE.render_report(first), td)

    def test_gate_render_report_sorted_keys_byte_stable(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "clean.jsonl"
            _write_jsonl(path, [gate_row("g-001", "Render stability prompt.")])
            report = GATE.evaluate_corpus([path])
            rendered = GATE.render_report(report)
            reparsed = json.loads(rendered)
            self.assertEqual(
                rendered,
                json.dumps(reparsed, ensure_ascii=False, sort_keys=True,
                           indent=2) + "\n")
            self.assertTrue(rendered.endswith("\n"))
            self.assert_clean(self, rendered, td)


if __name__ == "__main__":
    unittest.main()
