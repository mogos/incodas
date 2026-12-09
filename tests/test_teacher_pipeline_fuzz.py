"""Adversarial seeded fuzz tests for the teacher distillation pipeline.

Exercises sidora/build_teacher_corpus.py, sidora/eval_teacher_corpus.py and
evals/teacher_oracle_grader.py on hermetic temp fixtures only. Covers
malformed JSONL, empty files, missing fields, wrong types, unicode and
control characters, duplicate ids, negative and NaN-like scores, oversized
fields, and shuffled pack discovery order.

Contracts asserted throughout:
- malformed input either is handled deterministically with counts that
  account for every input record, or fails closed with ValueError / a
  nonzero CLI exit. No other exception type may escape.
- leakage (duplicate id, duplicate normalized prompt, duplicate source or
  trajectory hash) is never silently accepted by builder or evaluator.
- output ordering is sorted and independent of creation order, input row
  order, dict key order, file order, seed value, and PYTHONHASHSEED.
- reports contain no timestamps and no absolute temp paths.

If sorting, leakage checks, or schema validation were removed from any of
the three modules, tests here must fail. All randomness uses
random.Random with fixed seeds. Stdlib unittest only.
"""

import copy
import hashlib
import importlib.util
import json
import os
import pathlib
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / "sidora" / "build_teacher_corpus.py"
EVAL_SCRIPT = ROOT / "sidora" / "eval_teacher_corpus.py"
GRADER_SCRIPT = ROOT / "evals" / "teacher_oracle_grader.py"
SEED = 20240229


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILDER = _load_module("build_teacher_corpus_fuzz", BUILD_SCRIPT)
EVALUATOR = _load_module("eval_teacher_corpus_fuzz", EVAL_SCRIPT)
GRADER = _load_module("teacher_oracle_grader_fuzz", GRADER_SCRIPT)


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _independent_trajectory_hash(row):
    payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
    return _sha_text(_canonical(payload))


def _rehash(row):
    row = dict(row)
    row.pop("trajectory_hash", None)
    row["trajectory_hash"] = _independent_trajectory_hash(row)
    return row


def make_trajectory(row_id="t-001", pack="alpha-pack", split="dev",
                    prompt="Explain semaphore queues briefly.", outcome=True,
                    source_text=None, **extra):
    row = {
        "id": row_id,
        "pack": pack,
        "split": split,
        "prompt": prompt,
        "oracle_outcome": outcome,
        "source_hash": _sha_text(source_text if source_text is not None else "source:" + str(row_id)),
    }
    row.update(extra)
    return _rehash(row)


def write_raw(path, text):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_jsonl(path, rows, reverse_keys=False):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for row in rows:
        if isinstance(row, str):
            lines.append(row)
        elif reverse_keys and isinstance(row, dict):
            items = list(row.items())
            items.reverse()
            lines.append(json.dumps(dict(items), ensure_ascii=False))
        else:
            lines.append(json.dumps(row, ensure_ascii=False))
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return path


def write_bytes(path, data):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def run_cli(script, args, hashseed="0"):
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(script)] + [str(a) for a in args],
        capture_output=True, text=True, timeout=120, cwd=str(ROOT), env=env,
    )


def make_pack(root, slug, dev=None, unseen=None, receipt_dev=None,
              receipt_unseen=None, manifest=None, raw_dev=None, raw_unseen=None):
    pack = pathlib.Path(root) / slug
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    if manifest is None:
        manifest = {"slug": slug}
    if isinstance(manifest, str):
        (pack / "manifest.json").write_text(manifest, encoding="utf-8")
    else:
        (pack / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    if raw_dev is not None:
        write_raw(pack / "bench" / "dev.jsonl", raw_dev)
    elif dev is not None:
        write_jsonl(pack / "bench" / "dev.jsonl", dev)
    if raw_unseen is not None:
        write_raw(pack / "bench" / "unseen.jsonl", raw_unseen)
    elif unseen is not None:
        write_jsonl(pack / "bench" / "unseen.jsonl", unseen)
    if receipt_dev is not None:
        text = receipt_dev if isinstance(receipt_dev, str) else json.dumps(receipt_dev, ensure_ascii=False)
        (pack / "EVAL-RECEIPT-dev.json").write_text(text, encoding="utf-8")
    if receipt_unseen is not None:
        text = receipt_unseen if isinstance(receipt_unseen, str) else json.dumps(receipt_unseen, ensure_ascii=False)
        (pack / "EVAL-RECEIPT-unseen.json").write_text(text, encoding="utf-8")
    return pack


def bench_row(row_id, prompt, **extra):
    row = {"id": row_id, "prompt": prompt, "oracle_kind": "python_exec", "oracle_spec": {}}
    row.update(extra)
    return row


def load_output_rows(path):
    return [json.loads(line) for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def assert_no_abs_path(case, text, td):
    case.assertNotIn(str(td), text)
    case.assertNotIn(str(ROOT), text)


class BuilderFuzzTests(unittest.TestCase):
    def _expect_value_error(self, fn):
        with self.assertRaises(ValueError) as ctx:
            fn()
        return ctx.exception

    def test_shuffled_discovery_row_and_key_order_byte_identical(self):
        rng = random.Random(SEED)
        packs = ["zeta-pack", "Alpha-pack", "beta-pack"]
        originals = {}
        for slug in packs:
            dev = [bench_row(slug[:2] + "-d%d" % i, "Prompt %s dev %d about cranes %d." % (slug, i, i)) for i in range(3)]
            unseen = [bench_row(slug[:2] + "-u%d" % i, "Prompt %s unseen %d about violins %d." % (slug, i, i)) for i in range(2)]
            originals[slug] = (dev, unseen)
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            outputs = []
            for variant in range(3):
                root = base / ("root%d" % variant)
                order = list(packs)
                rng.shuffle(order)
                for slug in order:
                    dev, unseen = originals[slug]
                    dev2 = list(dev)
                    unseen2 = list(unseen)
                    if variant:
                        rng.shuffle(dev2)
                        rng.shuffle(unseen2)
                    # variant 2 writes JSON keys in reverse insertion order.
                    pack = make_pack(root, slug, dev=dev2, unseen=unseen2)
                    if variant == 2:
                        write_jsonl(pack / "bench" / "dev.jsonl", dev2, reverse_keys=True)
                        write_jsonl(pack / "bench" / "unseen.jsonl", unseen2, reverse_keys=True)
                discovered = BUILDER.discover_packs(root)
                self.assertEqual([p.name for p in discovered], sorted(packs, key=lambda s: (s.casefold(), s)))
                self.assertEqual(discovered, BUILDER.discover_packs(root))
                trajectories = BUILDER.build_trajectories(root)
                self.assertEqual(len(trajectories), 15)
                keys = [(t["pack"], t["split"], t["id"]) for t in trajectories]
                self.assertEqual(keys, sorted(keys))
                outputs.append(BUILDER.render_jsonl(trajectories))
                # A different (valid) seed never changes bytes.
                again = BUILDER.build_trajectories(root, seed=-99)
                self.assertEqual(BUILDER.render_jsonl(again), outputs[-1])
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(outputs[0], outputs[2])

    def test_discovery_skips_dot_skipdir_manifestless_and_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "root"
            root.mkdir(parents=True)
            make_pack(root, "real-pack", dev=[bench_row("a1", "A real prompt about harbors.")])
            # Dot directory with a manifest must be skipped.
            dot = root / ".hidden-pack"
            (dot / "bench").mkdir(parents=True)
            (dot / "manifest.json").write_text('{"slug": ".hidden-pack"}', encoding="utf-8")
            # Skip-listed names, case-insensitively.
            for name in ("sidora", "EVALS", "Tools"):
                d = root / name
                d.mkdir()
                (d / "manifest.json").write_text("{}", encoding="utf-8")
            # Directory without manifest, and a plain file.
            (root / "manifestless").mkdir()
            (root / "a-file.txt").write_text("x", encoding="utf-8")
            names = [p.name for p in BUILDER.discover_packs(root)]
            self.assertEqual(names, ["real-pack"])
            rows = BUILDER.build_trajectories(root)
            self.assertEqual([(r["pack"], r["id"]) for r in rows], [("real-pack", "a1")])

    def test_malformed_bench_lines_fail_closed(self):
        good = bench_row("g1", "A perfectly valid prompt about canyons.")
        bad_lines = [
            "{not json",
            "[1, 2, 3]",
            '"just a string"',
            "42",
            "null",
            "true",
            json.dumps({"prompt": "Missing the id field entirely here."}),
            json.dumps({"id": "x1"}),
            json.dumps({"id": "   ", "prompt": "Blank id prompt text here."}),
            json.dumps({"id": "x2", "prompt": "   "}),
            json.dumps({"id": 7, "prompt": "Integer id prompt text here."}),
            json.dumps({"id": True, "prompt": "Boolean id prompt text here."}),
            json.dumps({"id": "x3", "prompt": 123}),
            json.dumps({"id": "x4", "prompt": None}),
            json.dumps({"id": "x5", "prompt": "Valid prompt text here ok.", "oracle_kind": 9}),
            json.dumps({"id": "x6", "prompt": "Valid prompt text here ok.", "oracle_kind": "  "}),
            json.dumps({"id": "x7", "prompt": "Valid prompt text here ok.", "oracle_spec": [1, 2]}),
            json.dumps({"id": "x8", "prompt": "Valid prompt text here ok.", "oracle_spec": None}),
            json.dumps({"id": "x9", "prompt": "Valid prompt text here ok.", "oracle_spec": "nope"}),
            '{"id": "x10", "prompt": "Trailing comma",}',
        ]
        for bad in bad_lines:
            with self.subTest(bad=bad[:60]):
                with tempfile.TemporaryDirectory() as td:
                    root = pathlib.Path(td) / "root"
                    make_pack(root, "alpha-pack", raw_dev=bad + "\n", dev=None,
                              unseen=[good])
                    exc = self._expect_value_error(lambda: BUILDER.build_trajectories(root))
                    self.assertIs(type(exc), ValueError)
                    self.assertTrue(str(exc))

    def test_malformed_cli_leaves_sentinel_output_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "root"
            make_pack(root, "alpha-pack", raw_dev="{broken json\n",
                      unseen=[bench_row("u1", "Unseen prompt about amber fossils.")])
            out = base / "out" / "corpus.jsonl"
            out.parent.mkdir(parents=True)
            out.write_text("sentinel\n", encoding="utf-8")
            proc = run_cli(BUILD_SCRIPT, ["--root", root, "--out", out, "--seed", 3])
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("error:", proc.stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), "sentinel\n")
            leftovers = sorted(p.name for p in out.parent.iterdir())
            self.assertEqual(leftovers, ["corpus.jsonl"])

    def test_empty_and_blank_bench_handling(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            # All bench files empty or blank: fail closed, no empty corpus.
            root = base / "empty"
            make_pack(root, "alpha-pack", raw_dev="", raw_unseen="\n\n   \n")
            exc = self._expect_value_error(lambda: BUILDER.build_trajectories(root))
            self.assertIn("no bench records", str(exc))
            # Blank lines around real records are skipped, counts exact.
            root2 = base / "mixed"
            make_pack(root2, "alpha-pack",
                      raw_dev="\n" + json.dumps(bench_row("d1", "First real prompt about telescopes.")) + "\n\n",
                      raw_unseen="")
            rows = BUILDER.build_trajectories(root2)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["id"], "d1")
            # Missing root and root with no packs fail closed.
            self._expect_value_error(lambda: BUILDER.build_trajectories(base / "nope"))
            bare = base / "bare"
            bare.mkdir()
            self._expect_value_error(lambda: BUILDER.build_trajectories(bare))
            self.assertEqual(BUILDER.discover_packs(base / "nope"), [])

    def test_invalid_utf8_fails_closed_everywhere(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "root"
            pack = make_pack(root, "alpha-pack", dev=[bench_row("d1", "Prompt about violet lanterns.")])
            write_bytes(pack / "bench" / "dev.jsonl", b'{"id": "d1", "prompt": "\xff\xfe bad"}\n')
            exc = self._expect_value_error(lambda: BUILDER.build_trajectories(root))
            self.assertIs(type(exc), ValueError)
            self.assertIn("not valid UTF-8", str(exc))
            # Bad UTF-8 in manifest.
            root2 = base / "root2"
            pack2 = make_pack(root2, "alpha-pack", dev=[bench_row("d1", "Prompt about violet lanterns.")])
            write_bytes(pack2 / "manifest.json", b"\xff{}")
            exc2 = self._expect_value_error(lambda: BUILDER.build_trajectories(root2))
            self.assertIn("not valid UTF-8", str(exc2))
            # Bad UTF-8 in receipt.
            root3 = base / "root3"
            pack3 = make_pack(root3, "alpha-pack", dev=[bench_row("d1", "Prompt about violet lanterns.")])
            write_bytes(pack3 / "EVAL-RECEIPT-dev.json", b"\xff")
            exc3 = self._expect_value_error(lambda: BUILDER.build_trajectories(root3))
            self.assertIn("not valid UTF-8", str(exc3))

    def test_leakage_fences_and_pack_scoping(self):
        base_rows_dev = [bench_row("d1", "Explain semaphore queues for cranes."),
                         bench_row("d2", "Describe lunar greenhouse cycles.")]
        base_rows_unseen = [bench_row("u1", "Quantum lanterns orbit violet harbors.")]
        cases = []
        cases.append(("dup id within split",
                      base_rows_dev + [bench_row("d1", "A different prompt about violins.")],
                      base_rows_unseen))
        cases.append(("dup id across splits",
                      base_rows_dev,
                      [bench_row("d1", "A different unseen prompt about violins.")]))
        cases.append(("dup prompt across splits",
                      base_rows_dev,
                      [bench_row("u1", "Explain semaphore queues for cranes.")]))
        cases.append(("dup prompt normalized case and space",
                      base_rows_dev,
                      [bench_row("u1", "  EXPLAIN   semaphore\tqueues for cranes.  ")]))
        cases.append(("dup prompt within split",
                      base_rows_dev + [bench_row("d9", "describe   LUNAR greenhouse cycles.")],
                      base_rows_unseen))
        for name, dev, unseen in cases:
            with self.subTest(name=name):
                with tempfile.TemporaryDirectory() as td:
                    root = pathlib.Path(td) / "root"
                    make_pack(root, "alpha-pack", dev=dev, unseen=unseen)
                    exc = self._expect_value_error(lambda: BUILDER.build_trajectories(root))
                    self.assertIn("leakage", str(exc))
        # Same ids and even same prompts shape in different packs is allowed
        # only when prompts differ per pack scope check is per pack: ids may
        # repeat across packs, prompts here are per-pack distinct records
        # with reused ids (the documented legitimate reuse).
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "root"
            make_pack(root, "alpha-pack", dev=base_rows_dev, unseen=base_rows_unseen)
            make_pack(root, "zeta-pack",
                      dev=[bench_row("d1", "Zeta pack unique prompt about canyons."),
                           bench_row("d2", "Zeta pack unique prompt about fossils.")],
                      unseen=[bench_row("u1", "Zeta unseen unique prompt about telescopes.")])
            rows = BUILDER.build_trajectories(root)
            self.assertEqual(len(rows), 6)
            self.assertEqual({r["pack"] for r in rows}, {"alpha-pack", "zeta-pack"})

    def test_manifest_validation_fuzz(self):
        good_dev = [bench_row("d1", "Prompt about amber canyon fossils.")]
        manifests = [
            "{not json",
            "[1, 2]",
            '"text"',
            json.dumps({"slug": ""}),
            json.dumps({"slug": 42}),
            json.dumps({"slug": None}),
            json.dumps({"slug": "other-pack"}),
        ]
        for manifest in manifests:
            with self.subTest(manifest=manifest[:50]):
                with tempfile.TemporaryDirectory() as td:
                    root = pathlib.Path(td) / "root"
                    make_pack(root, "alpha-pack", dev=good_dev, manifest=manifest)
                    exc = self._expect_value_error(lambda: BUILDER.build_trajectories(root))
                    self.assertTrue(str(exc))
        # Missing slug is accepted; slug falls back to directory name.
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "root"
            make_pack(root, "alpha-pack", dev=good_dev, manifest={"name": "x"})
            rows = BUILDER.build_trajectories(root)
            self.assertEqual(rows[0]["pack"], "alpha-pack")

    def test_receipt_validation_and_deterministic_winner(self):
        dev = [bench_row("d1", "Prompt one about harbor cranes."),
               bench_row("d2", "Prompt two about lunar cycles.")]
        bad_receipts = [
            "{broken",
            "[1]",
            json.dumps({"adapted": [1]}),
            json.dumps({"adapted": {"results": {"id": "d1"}}}),
            json.dumps({"adapted": {"results": [{"id": "d1"}]}}),
            json.dumps({"adapted": {"results": [{"id": "d1", "passed": "yes"}]}}),
            json.dumps({"adapted": {"results": [{"id": "d1", "passed": 1}]}}),
            json.dumps({"adapted": {"results": [{"id": "d1", "infra_error": "yes", "passed": True}]}}),
            json.dumps({"adapted": {"results": [{"id": "", "passed": True}]}}),
            json.dumps({"adapted": {"results": [{"id": 5, "passed": True}]}}),
            json.dumps({"adapted": {"results": ["nope"]}}),
        ]
        for receipt in bad_receipts:
            with self.subTest(receipt=receipt[:60]):
                with tempfile.TemporaryDirectory() as td:
                    root = pathlib.Path(td) / "root"
                    make_pack(root, "alpha-pack", dev=dev, receipt_dev=receipt)
                    self._expect_value_error(lambda: BUILDER.build_trajectories(root))
        # Outcome mapping and duplicate-receipt determinism under shuffling.
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            outcomes_all = []
            for variant in range(2):
                root = base / ("root%d" % variant)
                results = [
                    {"id": "d2", "passed": False, "trial": 1},
                    {"id": "d1", "infra_error": True, "passed": True},
                    {"id": "d2", "passed": True, "trial": 0},
                ]
                if variant:
                    results = list(reversed(results))
                make_pack(root, "alpha-pack", dev=dev,
                          receipt_dev={"adapted": {"results": results}})
                rows = BUILDER.build_trajectories(root)
                by_id = {r["id"]: r["oracle_outcome"] for r in rows}
                outcomes_all.append(by_id)
            self.assertEqual(outcomes_all[0], outcomes_all[1])
            self.assertEqual(outcomes_all[0]["d1"], "infra_error")
            # First in (trial, canonical) order wins for d2: trial 0 passed.
            self.assertEqual(outcomes_all[0]["d2"], "passed")

    def test_seed_type_validation(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "root"
            make_pack(root, "alpha-pack", dev=[bench_row("d1", "Prompt about violet harbors.")])
            for bad_seed in (True, False, "0", None, 1.5, [0]):
                with self.subTest(seed=repr(bad_seed)):
                    self._expect_value_error(lambda s=bad_seed: BUILDER.build_trajectories(root, seed=s))
            for good_seed in (0, -1, 10 ** 9):
                rows = BUILDER.build_trajectories(root, seed=good_seed)
                self.assertEqual(len(rows), 1)

    def test_unicode_control_negative_nan_and_oversized_prompts(self):
        rng = random.Random(SEED + 1)
        alphabet = "abcXYZ 09\t"
        big_prompt = "".join(rng.choice(alphabet) for _ in range(20000))
        dev = [
            bench_row("u-1", "Cafe\u0301 \U0001F600 \u4e2d\u6587 prompt with\ttabs."),
            bench_row("u-2", "Controls \x01\x02\x1f inside the prompt text."),
            bench_row("u-3", "Line one\nLine two\r\nLine three prompt."),
            bench_row("u-4", big_prompt),
            {"id": "u-5", "prompt": "Negative and NaN-like scores in spec.",
             "oracle_kind": "python_exec",
             "oracle_spec": {"score": -17, "ratio": -0.5}},
        ]
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "root"
            pack = make_pack(root, "alpha-pack", dev=dev)
            # Append a raw NaN / Infinity bearing record line (Python json
            # accepts those tokens); hashing must stay deterministic.
            nan_line = '{"id": "u-6", "prompt": "NaN token prompt here.", "oracle_spec": {"score": NaN, "cap": Infinity, "neg": -Infinity}}'
            with (pack / "bench" / "dev.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(nan_line + "\n")
            rows = BUILDER.build_trajectories(root)
            self.assertEqual(len(rows), 6)
            by_id = {r["id"]: r for r in rows}
            self.assertEqual(by_id["u-4"]["prompt"], big_prompt)
            self.assertEqual(by_id["u-2"]["prompt"], "Controls \x01\x02\x1f inside the prompt text.")
            self.assertEqual(by_id["u-6"]["prompt"], "NaN token prompt here.")
            # Rebuild is byte identical, and tail mutation changes the hash.
            again = BUILDER.render_jsonl(BUILDER.build_trajectories(root))
            self.assertEqual(BUILDER.render_jsonl(rows), again)
            mutated = dict(dev[3])
            mutated["prompt"] = big_prompt[:-1] + ("Q" if big_prompt[-1] != "Q" else "Z")
            self.assertNotEqual(_sha_text(_canonical(mutated)), _sha_text(_canonical(dev[3])))
            # Source hashes match independent canonical recomputation for the
            # plain records (u-6 carries NaN tokens, checked byte-stable above).
            for rec in dev:
                expected = _sha_text(_canonical(rec))
                self.assertEqual(by_id[rec["id"]]["source_hash"], expected)

    def test_seeded_mutation_sweep_only_value_error_escapes(self):
        rng = random.Random(SEED + 2)
        good_lines = [
            json.dumps(bench_row("d1", "Mutation base prompt about cranes.")),
            json.dumps(bench_row("d2", "Mutation base prompt about violins.")),
        ]
        base = ("\n".join(good_lines) + "\n").encode("utf-8")
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "root"
            pack = make_pack(root, "alpha-pack", dev=[bench_row("d1", "Seed prompt about cranes.")])
            bench_path = pack / "bench" / "dev.jsonl"
            accepted = 0
            rejected = 0
            variants = [base[:cut] for cut in range(len(base))]
            for _ in range(120):
                buf = bytearray(base)
                for _ in range(rng.randint(1, 3)):
                    if buf:
                        buf[rng.randrange(len(buf))] ^= 1 << rng.randrange(8)
                variants.append(bytes(buf))
            for data in variants:
                write_bytes(bench_path, data)
                try:
                    records = BUILDER.load_bench_records(bench_path, root)
                except ValueError:
                    rejected += 1
                    continue
                except Exception as exc:  # noqa: BLE001 - test must catch leaks
                    self.fail("leaked %s on %r" % (type(exc).__name__, data[:80]))
                accepted += 1
                for rec in records:
                    self.assertIsInstance(rec, dict)
                    self.assertIsInstance(rec.get("id"), str)
                    self.assertIsInstance(rec.get("prompt"), str)
            self.assertGreater(accepted, 0)
            self.assertGreater(rejected, 0)

    def test_cli_surrogate_prompt_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "root"
            raw = '{"id": "s1", "prompt": "Bad \\ud800 surrogate prompt."}\n'
            make_pack(root, "alpha-pack", raw_dev=raw, raw_unseen="")
            out = base / "out.jsonl"
            out.write_text("sentinel\n", encoding="utf-8")
            proc = run_cli(BUILD_SCRIPT, ["--root", root, "--out", out])
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(out.read_text(encoding="utf-8"), "sentinel\n")


class EvaluatorFuzzTests(unittest.TestCase):
    def _codes(self, report):
        return [e["code"] for e in report["errors"]]

    def test_seeded_valid_corpus_counts_and_file_order_invariance(self):
        rng = random.Random(SEED + 3)
        rows = []
        for i in range(30):
            split = "dev" if i % 2 == 0 else "unseen"
            outcome = [True, False, "passed", "failed"][i % 4]
            prompt = "Seeded prompt %d with \u00e9 and bits %d." % (i, rng.randint(0, 10 ** 6))
            rows.append(make_trajectory("t-%03d" % i, "pack-%d" % (i % 3), split, prompt, outcome))
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            path_a = write_jsonl(base / "a.jsonl", rows[:15])
            path_b = write_jsonl(base / "b.jsonl", rows[15:])
            report = EVALUATOR.evaluate_paths([path_a, path_b])
            self.assertTrue(report["ok"], report["errors"])
            self.assertEqual(report["total_rows"], 30)
            self.assertEqual(report["counts"]["valid_rows"], 30)
            self.assertEqual(sum(b["count"] for b in report["per_pack"].values()), 30)
            self.assertEqual(sum(b["count"] for b in report["per_split"].values()), 30)
            reversed_report = EVALUATOR.evaluate_paths([path_b, path_a])
            self.assertEqual(EVALUATOR.render_report(report), EVALUATOR.render_report(reversed_report))
            shuffled = list(rows)
            rng.shuffle(shuffled)
            path_c = write_jsonl(base / "c.jsonl", shuffled)
            shuffled_report = EVALUATOR.evaluate_paths([path_c])
            # Line numbers differ after shuffling; everything else must match.
            self.assertEqual(shuffled_report["total_rows"], 30)
            self.assertEqual(shuffled_report["counts"], report["counts"])
            self.assertEqual(shuffled_report["per_pack"], report["per_pack"])
            self.assertEqual(shuffled_report["per_split"], report["per_split"])
            self.assertEqual(shuffled_report["ok"], report["ok"])
            assert_no_abs_path(self, EVALUATOR.render_report(report), td)

    def test_errors_sorted_regardless_of_file_order(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            bad1 = make_trajectory("b-1", "alpha-pack", "dev", "Prompt with bad hash one.", True)
            bad1 = dict(bad1, trajectory_hash="0" * 64)
            bad2 = make_trajectory("b-2", "alpha-pack", "dev", "Prompt with bad hash two.", True)
            bad2 = dict(bad2, trajectory_hash="1" * 64)
            missing = make_trajectory("b-3", "alpha-pack", "dev", "Prompt missing pack field.", True)
            del missing["pack"]
            missing = _rehash(missing)
            path_a = write_jsonl(base / "a.jsonl", [bad2, missing])
            path_b = write_jsonl(base / "b.jsonl", [bad1, "{broken line"])
            report = EVALUATOR.evaluate_paths([path_b, path_a])
            self.assertFalse(report["ok"])
            self.assertEqual(report["total_rows"], 3)
            self.assertEqual(report["counts"]["valid_rows"], 0)
            expected_sorted = sorted(
                report["errors"],
                key=lambda e: (e["file"], e["line"], e["code"], e.get("id", ""), e["message"]),
            )
            self.assertEqual(report["errors"], expected_sorted)
            self.assertEqual(report["inputs"], ["a.jsonl", "b.jsonl"])
            for err in report["errors"]:
                self.assertIn(err["file"], ("a.jsonl", "b.jsonl", ""))
                assert_no_abs_path(self, json.dumps(err), td)

    def test_malformed_empty_missing_and_nonobject_lines_counted(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            good = make_trajectory("g-1", "alpha-pack", "dev", "Valid prompt about canyons.", True)
            lines = [
                json.dumps(good),
                "{not json",
                "[1, 2, 3]",
                '"text"',
                "42",
                "null",
                "",
                "   ",
            ]
            path = write_raw(base / "mixed.jsonl", "\n".join(lines) + "\n")
            report = EVALUATOR.evaluate_paths([path])
            self.assertFalse(report["ok"])
            # Only object rows count as rows; malformed lines are errors,
            # never silently dropped without a trace.
            self.assertEqual(report["total_rows"], 1)
            self.assertEqual(report["counts"]["valid_rows"], 1)
            self.assertGreaterEqual(self._codes(report).count("malformed_jsonl"), 4)

    def test_empty_missing_and_bad_utf8_inputs_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            empty = write_raw(base / "empty.jsonl", "")
            blank = write_raw(base / "blank.jsonl", "\n\n  \n")
            for path in (empty, blank):
                report = EVALUATOR.evaluate_paths([path])
                self.assertFalse(report["ok"])
                self.assertTrue(report["empty"])
                self.assertEqual(report["total_rows"], 0)
                self.assertIn("empty_corpus", self._codes(report))
            report = EVALUATOR.evaluate_paths([base / "does-not-exist.jsonl"])
            self.assertFalse(report["ok"])
            self.assertIn("unreadable_input", self._codes(report))
            assert_no_abs_path(self, EVALUATOR.render_report(report), td)
            bad_utf8 = write_bytes(base / "bad.jsonl", b'{"id": "\xff"}\n')
            report = EVALUATOR.evaluate_paths([bad_utf8])
            self.assertFalse(report["ok"])
            self.assertIn("invalid_utf8", self._codes(report))
            # No inputs at all via CLI exits nonzero with a report.
            proc = run_cli(EVAL_SCRIPT, [])
            self.assertEqual(proc.returncode, 1)
            cli_report = json.loads(proc.stdout)
            self.assertFalse(cli_report["ok"])
            self.assertIn("missing_input", [e["code"] for e in cli_report["errors"]])

    def test_missing_and_null_fields_each_rejected_with_count(self):
        for field in EVALUATOR.REQUIRED_FIELDS:
            for mode in ("missing", "null"):
                with self.subTest(field=field, mode=mode):
                    row = make_trajectory("m-1", "alpha-pack", "dev", "Prompt missing a field here.", True)
                    if mode == "missing":
                        row.pop(field)
                    else:
                        row[field] = None
                    if field != "trajectory_hash":
                        row = _rehash(row)
                    with tempfile.TemporaryDirectory() as td:
                        path = write_jsonl(pathlib.Path(td) / "f.jsonl", [row])
                        report = EVALUATOR.evaluate_paths([path])
                        self.assertFalse(report["ok"])
                        self.assertEqual(report["total_rows"], 1)
                        self.assertEqual(report["counts"]["valid_rows"], 0)
                        self.assertIn("missing_field", self._codes(report))
                        msgs = " ".join(e["message"] for e in report["errors"])
                        self.assertIn(field, msgs)

    def test_wrong_types_and_blank_strings_rejected(self):
        mutations = [
            ("id", 42), ("id", True), ("id", ""), ("id", "   "), ("id", ["x"]),
            ("pack", 7), ("pack", ""), ("split", 3.5),
            ("prompt", 123), ("prompt", ""), ("prompt", "  \t "),
            ("source_hash", 99), ("source_hash", ""),
            ("trajectory_hash", 12345), ("trajectory_hash", ""),
        ]
        for field, value in mutations:
            with self.subTest(field=field, value=repr(value)):
                row = make_trajectory("w-1", "alpha-pack", "dev", "Prompt for type fuzzing here.", True)
                row[field] = value
                if field != "trajectory_hash":
                    row = _rehash(row)
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "f.jsonl", [row])
                    report = EVALUATOR.evaluate_paths([path])
                    self.assertFalse(report["ok"])
                    self.assertEqual(report["total_rows"], 1)
                    self.assertEqual(report["counts"]["valid_rows"], 0)
                    self.assertIn("invalid_field", self._codes(report))

    def test_oracle_outcome_numeric_negative_and_nan_like(self):
        # Numeric outcomes (including negative and NaN-like floats) are not
        # bool/str/dict, so the evaluator must flag invalid_field.
        for outcome in (1, 0, -1, 2, 1.5, -0.25, float("nan"), float("inf"), [True]):
            with self.subTest(outcome=repr(outcome)):
                row = make_trajectory("n-1", "alpha-pack", "dev", "Prompt with numeric outcome.", outcome)
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "f.jsonl", [row])
                    report = EVALUATOR.evaluate_paths([path])
                    self.assertFalse(report["ok"])
                    self.assertEqual(report["total_rows"], 1)
                    self.assertEqual(report["counts"]["passed_rows"], 0)
                    self.assertIn("invalid_field", self._codes(report))
        # Unrecognized word outcome: accepted non-strict (counts as not
        # passed), rejected under strict.
        row = make_trajectory("n-2", "alpha-pack", "dev", "Prompt with vague outcome word.", "maybe")
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "f.jsonl", [row])
            plain = EVALUATOR.evaluate_paths([path])
            self.assertEqual(plain["counts"]["passed_rows"], 0)
            self.assertNotIn("unrecognized_oracle_outcome", self._codes(plain))
            strict = EVALUATOR.evaluate_paths([path], strict=True)
            self.assertFalse(strict["ok"])
            self.assertIn("unrecognized_oracle_outcome", self._codes(strict))
        # Negative NaN-like extra scores are data: hashed, deterministic,
        # and a tail mutation must break the hash.
        row = make_trajectory("n-3", "alpha-pack", "dev", "Prompt with extra scores here.", True,
                              score=-42.5, ratio=float("nan"))
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            path = write_jsonl(base / "f.jsonl", [row])
            report = EVALUATOR.evaluate_paths([path])
            self.assertTrue(report["ok"], report["errors"])
            tampered = dict(row, score=-42.6)
            path2 = write_jsonl(base / "g.jsonl", [tampered])
            report2 = EVALUATOR.evaluate_paths([path2])
            self.assertFalse(report2["ok"])
            self.assertEqual(report2["counts"]["hash_mismatch_count"], 1)

    def test_strict_split_and_hash_format(self):
        row = make_trajectory("s-1", "alpha-pack", "weird-split", "Prompt with odd split name.", True)
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "f.jsonl", [row])
            plain = EVALUATOR.evaluate_paths([path])
            self.assertTrue(plain["ok"], plain["errors"])
            strict = EVALUATOR.evaluate_paths([path], strict=True)
            self.assertFalse(strict["ok"])
            self.assertIn("unknown_split", self._codes(strict))
        # Uppercase (but otherwise correct) hash: non-strict compares
        # case-insensitively, strict demands lowercase hex64.
        row2 = make_trajectory("s-2", "alpha-pack", "dev", "Prompt with upper hash here.", True)
        row2 = dict(row2, trajectory_hash=row2["trajectory_hash"].upper())
        # Guard against an all-digit hash where upper() is a no-op.
        if row2["trajectory_hash"] == make_trajectory("s-2", "alpha-pack", "dev", "Prompt with upper hash here.", True)["trajectory_hash"]:
            row2 = dict(row2, source_hash="A" * 64)
            row2 = _rehash(row2)
            row2 = dict(row2, trajectory_hash=row2["trajectory_hash"].upper())
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "f.jsonl", [row2])
            strict = EVALUATOR.evaluate_paths([path], strict=True)
            self.assertFalse(strict["ok"])
            self.assertIn("invalid_hash_format", self._codes(strict))

    def test_duplicate_and_cross_split_leakage_never_passes(self):
        scenarios = []
        # Duplicate id within one split: duplicate_ids, no cross-split leak.
        scenarios.append(("dup id same split", [
            make_trajectory("dup-1", "alpha-pack", "dev", "First dup prompt about cranes.", True),
            make_trajectory("dup-1", "alpha-pack", "dev", "Second dup prompt about violins.", True),
        ], True, False))
        # Duplicate id across splits: duplicate plus cross-split leakage.
        scenarios.append(("dup id across splits", [
            make_trajectory("dup-2", "alpha-pack", "dev", "First cross prompt about cranes.", True),
            make_trajectory("dup-2", "alpha-pack", "unseen", "Second cross prompt about violins.", True),
        ], True, True))
        # Duplicate normalized prompt across splits.
        scenarios.append(("dup prompt across splits", [
            make_trajectory("p-1", "alpha-pack", "dev", "Identical prompt about harbor cranes.", True),
            make_trajectory("p-2", "zeta-pack", "test", "identical   PROMPT about harbor cranes.", True),
        ], False, True))
        # Duplicate source_hash across splits.
        shared = _sha_text("shared source artifact")
        scenarios.append(("dup source across splits", [
            make_trajectory("h-1", "alpha-pack", "dev", "Source prompt one about cranes.", True, source_text="shared source artifact"),
            make_trajectory("h-2", "alpha-pack", "unseen", "Source prompt two about violins.", True, source_text="shared source artifact"),
        ], False, True))
        self.assertEqual(scenarios[3][1][0]["source_hash"], shared)
        for name, rows, expect_dup, expect_leak in scenarios:
            with self.subTest(name=name):
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "f.jsonl", rows)
                    report = EVALUATOR.evaluate_paths([path])
                    self.assertFalse(report["ok"])
                    self.assertEqual(report["total_rows"], len(rows))
                    if expect_dup:
                        self.assertEqual(report["duplicate_id_count"], 1)
                        self.assertEqual(report["duplicate_row_count"], 1)
                    else:
                        self.assertEqual(report["duplicate_ids"], [])
                    if expect_leak:
                        self.assertGreaterEqual(report["cross_split_leakage_count"], 1)
                        self.assertIn("cross_split_leakage", self._codes(report))
                    else:
                        self.assertEqual(report["cross_split_leakage_count"], 0)

    def test_single_char_mutations_break_hash_and_lines(self):
        rng = random.Random(SEED + 4)
        base_row = make_trajectory("mut-1", "alpha-pack", "dev", "Mutation target prompt about telescopes 0123456789.", True)
        mutations = []
        for field in ("prompt", "id", "pack", "split", "source_hash"):
            row = dict(base_row)
            value = row[field]
            pos = rng.randrange(len(value))
            replacement = "Z" if value[pos] != "Z" else "Q"
            row[field] = value[:pos] + replacement + value[pos + 1:]
            mutations.append((field, row))  # deliberately not rehashed
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            for field, row in mutations:
                with self.subTest(field=field):
                    path = write_jsonl(base / ("m-%s.jsonl" % field), [row])
                    report = EVALUATOR.evaluate_paths([path])
                    self.assertFalse(report["ok"])
                    self.assertEqual(report["counts"]["hash_mismatch_count"], 1)
                    self.assertEqual(report["counts"]["valid_rows"], 0)

    def test_unicode_control_and_oversized_rows(self):
        big = "x" * 60000 + "tail-marker"
        rows = [
            make_trajectory("u-1", "alpha-pack", "dev", "Cafe\u0301 \U0001F600 \u4e2d\u6587 prompt.", True),
            make_trajectory("u-2", "alpha-pack", "dev", "Controls \x01\x02\x1f prompt text.", True),
            make_trajectory("u-3", "alpha-pack", "unseen", big, True),
        ]
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            path = write_jsonl(base / "f.jsonl", rows)
            report = EVALUATOR.evaluate_paths([path])
            self.assertTrue(report["ok"], report["errors"])
            self.assertEqual(report["total_rows"], 3)
            # Prompts differing only by a control character are distinct:
            # no false leakage between u-2 lookalikes.
            lookalike = make_trajectory("u-4", "alpha-pack", "test", "Controls \x01\x02\x03 prompt text.", True)
            path2 = write_jsonl(base / "g.jsonl", rows + [lookalike])
            report2 = EVALUATOR.evaluate_paths([path2])
            self.assertEqual(report2["cross_split_leakage_count"], 0)
            self.assertTrue(report2["ok"], report2["errors"])
            # Tail mutation in the oversized prompt must be detected.
            tampered = _rehash(dict(rows[2], prompt=big[:-1] + "Z"))
            # Rehashing makes it valid but a different row; without rehash:
            stale = dict(rows[2], prompt=big[:-1] + "Z")
            path3 = write_jsonl(base / "h.jsonl", [stale])
            report3 = EVALUATOR.evaluate_paths([path3])
            self.assertEqual(report3["counts"]["hash_mismatch_count"], 1)
            self.assertNotEqual(tampered["trajectory_hash"], rows[2]["trajectory_hash"])

    def test_key_order_invariance_and_cli_exit_codes(self):
        rows = [
            make_trajectory("k-1", "alpha-pack", "dev", "Key order prompt one here.", True),
            make_trajectory("k-2", "alpha-pack", "unseen", "Key order prompt two here.", False),
        ]
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            plain = write_jsonl(base / "plain.jsonl", rows)
            reversed_keys = write_jsonl(base / "rev.jsonl", rows, reverse_keys=True)
            proc_a = run_cli(EVAL_SCRIPT, ["--input", plain], hashseed="0")
            proc_b = run_cli(EVAL_SCRIPT, ["--input", reversed_keys], hashseed="424242")
            self.assertEqual(proc_a.returncode, 0, proc_a.stderr)
            self.assertEqual(proc_b.returncode, 0, proc_b.stderr)
            # Filenames differ only outside the report body except inputs
            # list; normalize that one field before comparing bodies.
            report_a = json.loads(proc_a.stdout)
            report_b = json.loads(proc_b.stdout)
            report_a.pop("inputs")
            report_b.pop("inputs")
            self.assertEqual(report_a, report_b)
            assert_no_abs_path(self, proc_a.stdout, td)
            # Tampered hash via CLI exits 1.
            bad = [dict(rows[0], trajectory_hash="0" * 64)]
            bad_path = write_jsonl(base / "bad.jsonl", bad)
            proc_bad = run_cli(EVAL_SCRIPT, ["--input", bad_path])
            self.assertEqual(proc_bad.returncode, 1)
            self.assertFalse(json.loads(proc_bad.stdout)["ok"])


class GraderFuzzTests(unittest.TestCase):
    def test_oracle_numeric_negative_and_nan_classification(self):
        cases = [
            (True, "pass"), (False, "fail"), (1, "pass"), (0, "fail"),
            ("passed", "pass"), ("FAILED", "fail"), (" ok ", "pass"),
            ({"passed": True}, "pass"), ({"status": "failed"}, "fail"),
        ]
        for outcome, expected in cases:
            with self.subTest(outcome=repr(outcome)):
                verdict = GRADER.classify_record(make_trajectory("g-1", outcome=outcome))
                self.assertEqual(verdict["verdict"], expected)
        corrupt_outcomes = [-1, 2, 1.5, -0.5, float("nan"), float("inf"), "maybe", "", [1], {"weird": 1}]
        for outcome in corrupt_outcomes:
            with self.subTest(outcome=repr(outcome)):
                verdict = GRADER.classify_record(make_trajectory("g-2", outcome=outcome))
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertTrue(verdict["reasons"])
        # Negative oracle return code is a fail, zero is a pass, bool or
        # NaN return codes are corrupt type errors.
        self.assertEqual(GRADER.classify_record(make_trajectory("g-3", oracle_rc=-1))["verdict"], "fail")
        self.assertEqual(GRADER.classify_record(make_trajectory("g-3", oracle_rc=0))["verdict"], "pass")
        self.assertEqual(GRADER.classify_record(make_trajectory("g-3", oracle_rc=7))["verdict"], "fail")
        for bad_rc in (True, "zero", 1.5, float("nan")):
            with self.subTest(rc=repr(bad_rc)):
                verdict = GRADER.classify_record(make_trajectory("g-4", oracle_rc=bad_rc))
                self.assertEqual(verdict["verdict"], "corrupt")
        # Negative / NaN-like extra scores are hashed data, not verdicts.
        row = make_trajectory("g-5", score=-99.5, ratio=float("nan"))
        self.assertEqual(GRADER.classify_record(row)["verdict"], "pass")

    def test_missing_wrong_type_and_empty_fields_corrupt(self):
        for field in GRADER.REQUIRED_FIELDS:
            with self.subTest(field=field):
                row = make_trajectory("m-1")
                row.pop(field)
                if field != "trajectory_hash":
                    row = _rehash(row)
                verdict = GRADER.classify_record(row)
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertEqual(verdict["reason_code"], "missing_field")
                self.assertIn("missing_field:" + field, verdict["reasons"])
        wrong = [
            ("id", 42), ("id", True), ("id", ""), ("pack", ["alpha"]),
            ("split", 3.5), ("prompt", 123), ("prompt", ""), ("prompt", "  \t\n "),
            ("source_hash", 7), ("trajectory_hash", 9),
        ]
        for field, value in wrong:
            with self.subTest(field=field, value=repr(value)):
                row = make_trajectory("w-1")
                row[field] = value
                if field != "trajectory_hash":
                    row = _rehash(row)
                verdict = GRADER.classify_record(row)
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertTrue(verdict["reasons"])
        # Non-object rows are corrupt, never an exception.
        for row in ([1, 2], "text", 7, None, 2.5, True):
            with self.subTest(row=repr(row)):
                verdict = GRADER.classify_record(row)
                self.assertEqual(verdict["verdict"], "corrupt")
                self.assertEqual(verdict["reason_code"], "not_an_object")

    def test_hash_integrity_and_corrupt_outranks_fail(self):
        row = make_trajectory("h-1", outcome=False)
        tampered = dict(row, prompt="Tampered prompt after hashing done.")
        verdict = GRADER.classify_record(tampered)
        self.assertEqual(verdict["verdict"], "corrupt")
        self.assertIn("hash_mismatch", verdict["reasons"])
        bad_format = dict(row, trajectory_hash="XYZ")
        verdict2 = GRADER.classify_record(bad_format)
        self.assertEqual(verdict2["verdict"], "corrupt")
        self.assertIn("invalid_hash_format:trajectory_hash", verdict2["reasons"])
        # Uppercase correct hash: format regex is lowercase-only, corrupt.
        good = make_trajectory("h-2")
        upper = dict(good, trajectory_hash=good["trajectory_hash"].upper())
        if upper["trajectory_hash"] != good["trajectory_hash"]:
            self.assertEqual(GRADER.classify_record(upper)["verdict"], "corrupt")

    def test_inconsistent_oracle_fields_are_fail_not_pass(self):
        extras = [
            {"oracle_passed": False},
            {"passed": False},
            {"verdict": "fail"},
            {"expected_outcome": False},
            {"oracle_rc": 3},
        ]
        for extra in extras:
            with self.subTest(extra=extra):
                row = make_trajectory("c-1", outcome=True, **extra)
                verdict = GRADER.classify_record(row)
                self.assertEqual(verdict["verdict"], "fail")
                self.assertEqual(verdict["reason_code"], "oracle_mismatch")
        row_outcome = make_trajectory("c-1", outcome=True)
        row_outcome["outcome"] = "failed"
        row_outcome = _rehash(row_outcome)
        self.assertEqual(GRADER.classify_record(row_outcome)["verdict"], "fail")
        consistent = make_trajectory("c-2", outcome=True, oracle_rc=0, oracle_passed=True)
        self.assertEqual(GRADER.classify_record(consistent)["verdict"], "pass")

    def test_alias_fields_and_canonical_precedence(self):
        row = {
            "trajectory_id": "alias-1",
            "slug": "alpha-pack",
            "split": "dev",
            "prompt": "Alias-only prompt about harbors.",
            "oracle_outcome": True,
            "source_hash": _sha_text("source:alias-1"),
        }
        row = _rehash(row)
        verdict = GRADER.classify_record(_rehash(row))
        self.assertEqual(verdict["verdict"], "pass")
        self.assertEqual(verdict["id"], "alias-1")
        self.assertEqual(verdict["pack"], "alpha-pack")

    def test_unicode_control_and_oversized_records(self):
        big = "y" * 50000 + "end"
        rows = [
            make_trajectory("u-1", prompt="Cafe\u0301 \U0001F600 \u4e2d\u6587 prompt.", outcome=True),
            make_trajectory("u-2", prompt="Controls \x01\x02 prompt text.", outcome=True),
            make_trajectory("u-3", prompt=big, outcome=True),
            make_trajectory("u-4", prompt="\x01\x02 only controls here.", outcome=True),
        ]
        for row in rows:
            with self.subTest(row=row["id"]):
                self.assertEqual(GRADER.classify_record(row)["verdict"], "pass")
        stale = dict(rows[2], prompt=big[:-1] + "Z")
        self.assertEqual(GRADER.classify_record(stale)["verdict"], "corrupt")

    def test_evaluate_paths_counts_malformed_and_never_drops(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            good = make_trajectory("g-1", outcome=True)
            fail = make_trajectory("g-2", prompt="Failing prompt about violins.", outcome=False)
            lines = [json.dumps(good), "{broken", json.dumps(fail), "[1,2]", json.dumps(good)]
            path = write_raw(base / "rows.jsonl", "\n".join(lines) + "\n")
            report = GRADER.evaluate_paths([path])
            # 5 nonblank lines: 3 objects plus 2 malformed, all counted.
            self.assertEqual(report["total_records"], 5)
            self.assertEqual(report["counts"]["total"], 5)
            self.assertEqual(report["counts"]["pass"], 2)
            self.assertEqual(report["counts"]["fail"], 1)
            self.assertEqual(report["counts"]["corrupt"], 2)
            self.assertFalse(report["ok"])
            malformed = [r for r in report["records"] if r["reason_code"] == "malformed_jsonl"]
            self.assertEqual(len(malformed), 1)
            not_object = [r for r in report["records"] if r["reason_code"] == "not_an_object"]
            self.assertEqual(len(not_object), 1)
            assert_no_abs_path(self, GRADER.render_report(report), td)
            # Empty file: zero records, ok by grader definition, counted.
            empty = write_raw(base / "empty.jsonl", "\n\n")
            empty_report = GRADER.evaluate_paths([empty])
            self.assertEqual(empty_report["total_records"], 0)
            self.assertEqual(empty_report["counts"], {"pass": 0, "fail": 0, "corrupt": 0, "total": 0})

    def test_evaluate_paths_missing_and_utf8_raise_value_error_only(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            with self.assertRaises(ValueError) as ctx:
                GRADER.evaluate_paths([base / "missing.jsonl"])
            self.assertIs(type(ctx.exception), ValueError)
            self.assertIn("missing.jsonl", str(ctx.exception))
            self.assertNotIn(str(td), str(ctx.exception))
            bad = write_bytes(base / "bad.jsonl", b"\xff\xfe\n")
            with self.assertRaises(ValueError) as ctx2:
                GRADER.evaluate_paths([bad])
            self.assertIn("not valid UTF-8", str(ctx2.exception))
            self.assertNotIn(str(td), str(ctx2.exception))

    def test_records_sorted_and_shuffle_invariant_counts(self):
        rng = random.Random(SEED + 5)
        rows = [
            make_trajectory("z-9", pack="zeta-pack", split="unseen", prompt="Zeta prompt about fossils.", outcome=True),
            make_trajectory("a-1", pack="alpha-pack", split="dev", prompt="Alpha prompt about cranes.", outcome=True),
            make_trajectory("a-2", pack="alpha-pack", split="dev", prompt="Alpha prompt about violins.", outcome=False),
        ]
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "rows.jsonl", rows)
            report = GRADER.evaluate_paths([path])
            ids = [r["id"] for r in report["records"]]
            self.assertEqual(ids, ["a-1", "a-2", "z-9"])
            expected_sorted = sorted(report["records"], key=lambda r: (
                r.get("pack") or "", r.get("split") or "", r.get("id") or "",
                r.get("verdict") or "", tuple(r.get("reasons") or ()), r.get("line") or 0))
            self.assertEqual(report["records"], expected_sorted)
            shuffled = list(rows)
            rng.shuffle(shuffled)
            path2 = write_jsonl(pathlib.Path(td) / "rows2.jsonl", shuffled)
            report2 = GRADER.evaluate_paths([path2])
            self.assertEqual(report2["counts"], report["counts"])
            self.assertEqual(report2["by_pack"], report["by_pack"])
            self.assertEqual([r["id"] for r in report2["records"]], ids)
            # evaluate_rows with identical (file, line, row) items in a
            # different order yields byte-identical rendered reports.
            items = [("rows.jsonl", i + 1, row) for i, row in enumerate(rows)]
            shuffled_items = list(reversed(items))
            self.assertEqual(
                GRADER.render_report(GRADER.evaluate_rows(items)),
                GRADER.render_report(GRADER.evaluate_rows(shuffled_items)),
            )

    def test_cli_exit_codes_and_no_abs_paths(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = [
                make_trajectory("c-1", outcome=True),
                make_trajectory("c-2", prompt="CLI failing prompt here now.", outcome=False),
            ]
            path = write_jsonl(base / "rows.jsonl", rows)
            proc = run_cli(GRADER_SCRIPT, ["--input", path])
            self.assertEqual(proc.returncode, 0, proc.stderr)  # non-strict
            assert_no_abs_path(self, proc.stdout, td)
            proc_strict = run_cli(GRADER_SCRIPT, ["--input", path, "--strict"])
            self.assertEqual(proc_strict.returncode, 1)
            # Malformed lines are data (corrupt records), non-strict exit 0.
            bad_path = write_raw(base / "bad.jsonl", "{broken\n" + json.dumps(rows[0]) + "\n")
            proc_bad = run_cli(GRADER_SCRIPT, ["--input", bad_path])
            self.assertEqual(proc_bad.returncode, 0)
            bad_report = json.loads(proc_bad.stdout)
            self.assertEqual(bad_report["counts"]["corrupt"], 1)
            self.assertEqual(bad_report["counts"]["pass"], 1)
            proc_bad_strict = run_cli(GRADER_SCRIPT, ["--input", bad_path, "--strict"])
            self.assertEqual(proc_bad_strict.returncode, 1)
            # Missing input file is a CLI error, exit 2, no report on stdout.
            proc_missing = run_cli(GRADER_SCRIPT, ["--input", base / "nope.jsonl"])
            self.assertEqual(proc_missing.returncode, 2)
            self.assertNotIn(str(base), proc_missing.stdout)
            self.assertIn("nope.jsonl", proc_missing.stderr)

    def test_seeded_random_mutation_sweep_never_raises(self):
        rng = random.Random(SEED + 6)
        base_row = make_trajectory("fuzz-1", outcome=True, score=3, oracle_rc=0)
        wrong_values = [None, 0, -1, 2.5, True, "", "  ", [], {}, [1], {"a": 1}, 10 ** 40, "passed", "maybe"]
        verdicts_seen = set()
        for iteration in range(300):
            row = copy.deepcopy(base_row)
            op = rng.randrange(4)
            if op == 0 and row:
                row.pop(rng.choice(list(row.keys())), None)
            elif op == 1:
                row[rng.choice(list(row.keys()))] = copy.deepcopy(rng.choice(wrong_values))
            elif op == 2:
                row["extra_%d" % iteration] = copy.deepcopy(rng.choice(wrong_values))
            else:
                key = rng.choice(list(row.keys()))
                if isinstance(row.get(key), str) and row[key]:
                    pos = rng.randrange(len(row[key]))
                    row[key] = row[key][:pos] + "Z" + row[key][pos + 1:]
            snapshot = copy.deepcopy(row)
            try:
                verdict = GRADER.classify_record(row)
            except Exception as exc:  # noqa: BLE001
                self.fail("iteration %d leaked %s: %r" % (iteration, type(exc).__name__, exc))
            self.assertEqual(row, snapshot)
            self.assertIn(verdict["verdict"], ("pass", "fail", "corrupt"))
            verdicts_seen.add(verdict["verdict"])
            if verdict["verdict"] == "pass":
                self.assertEqual(verdict["reasons"], [])
                self.assertEqual(verdict["reason_code"], "ok")
            else:
                self.assertTrue(verdict["reasons"])
                self.assertEqual(verdict["reason_code"], verdict["reasons"][0].split(":", 1)[0])
            # Evaluator on the same row must also never leak an exception
            # other than through its report: route through a temp file once
            # per tenth iteration to keep the suite fast.
            if iteration % 30 == 0:
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "one.jsonl", [row])
                    report = EVALUATOR.evaluate_paths([path])
                    self.assertEqual(report["total_rows"], 1)
        self.assertIn("corrupt", verdicts_seen)


class CrossPipelineTests(unittest.TestCase):
    def _build_corpus(self, base, outcomes):
        root = pathlib.Path(base) / "root"
        dev = [bench_row("d1", "Cross prompt one about harbor cranes."),
               bench_row("d2", "Cross prompt two about lunar cycles.")]
        unseen = [bench_row("u1", "Cross prompt three about violet lanterns.")]
        results = [{"id": rid, "passed": passed} for rid, passed in outcomes]
        make_pack(root, "alpha-pack", dev=dev, unseen=unseen,
                  receipt_dev={"adapted": {"results": results}},
                  receipt_unseen={"adapted": {"results": [{"id": "u1", "passed": outcomes[0][1]}]}})
        out = pathlib.Path(base) / "corpus.jsonl"
        proc = run_cli(BUILD_SCRIPT, ["--root", root, "--out", out, "--seed", 11])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return out

    def test_builder_output_accepted_by_evaluator_and_grader(self):
        with tempfile.TemporaryDirectory() as td:
            corpus = self._build_corpus(td, [("d1", True), ("d2", True)])
            rows = load_output_rows(corpus)
            self.assertEqual(len(rows), 3)
            eval_report = EVALUATOR.evaluate_paths([corpus], strict=True)
            self.assertTrue(eval_report["ok"], eval_report["errors"])
            self.assertEqual(eval_report["total_rows"], 3)
            self.assertEqual(eval_report["counts"]["passed_rows"], 3)
            grader_report = GRADER.evaluate_paths([corpus])
            self.assertEqual(grader_report["counts"], {"pass": 3, "fail": 0, "corrupt": 0, "total": 3})
            self.assertTrue(grader_report["ok"])
            # Hash agreement across all three implementations.
            for row in rows:
                core = {k: v for k, v in row.items() if k != "trajectory_hash"}
                self.assertEqual(row["trajectory_hash"], _sha_text(_canonical(core)))
                self.assertEqual(row["trajectory_hash"], EVALUATOR.compute_trajectory_hash(row))
                self.assertEqual(row["trajectory_hash"], GRADER.compute_trajectory_hash(row))

    def test_builder_failed_outcome_flows_through_counts(self):
        with tempfile.TemporaryDirectory() as td:
            corpus = self._build_corpus(td, [("d1", True), ("d2", False)])
            rows = load_output_rows(corpus)
            self.assertEqual(len(rows), 3)
            # u1 receipt mirrors d1 (passed); d2 failed.
            eval_report = EVALUATOR.evaluate_paths([corpus])
            self.assertTrue(eval_report["ok"], eval_report["errors"])
            self.assertEqual(eval_report["total_rows"], 3)
            self.assertEqual(eval_report["counts"]["passed_rows"], 2)
            grader_report = GRADER.evaluate_paths([corpus])
            self.assertEqual(grader_report["counts"]["pass"], 2)
            self.assertEqual(grader_report["counts"]["fail"], 1)
            self.assertEqual(grader_report["counts"]["corrupt"], 0)
            proc = run_cli(GRADER_SCRIPT, ["--input", corpus, "--strict"])
            self.assertEqual(proc.returncode, 1)

    def test_handcrafted_leakage_caught_by_evaluator_even_with_valid_hashes(self):
        rows = [
            make_trajectory("leak-1", split="dev", prompt="Shared prompt about cranes everywhere.", outcome=True),
            make_trajectory("leak-2", split="unseen", prompt="Shared prompt about cranes everywhere.", outcome=True),
        ]
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "leak.jsonl", rows)
            report = EVALUATOR.evaluate_paths([path])
            self.assertFalse(report["ok"])
            self.assertEqual(report["total_rows"], 2)
            self.assertGreaterEqual(report["cross_split_leakage_count"], 1)
            proc = run_cli(EVAL_SCRIPT, ["--input", path])
            self.assertEqual(proc.returncode, 1)

    def test_reports_have_no_timestamp_or_clock_fields(self):
        with tempfile.TemporaryDirectory() as td:
            corpus = self._build_corpus(td, [("d1", True), ("d2", True)])
            for report in (EVALUATOR.evaluate_paths([corpus]), GRADER.evaluate_paths([corpus])):
                flat = json.dumps(report, ensure_ascii=False).lower()
                for needle in ("timestamp", "generated_at", "created_at", "wallclock", "wall_clock"):
                    self.assertNotIn(needle, flat)
            # Repeated evaluation is byte identical (no clock dependence).
            first = EVALUATOR.render_report(EVALUATOR.evaluate_paths([corpus]))
            second = EVALUATOR.render_report(EVALUATOR.evaluate_paths([corpus]))
            self.assertEqual(first, second)
            first_g = GRADER.render_report(GRADER.evaluate_paths([corpus]))
            second_g = GRADER.render_report(GRADER.evaluate_paths([corpus]))
            self.assertEqual(first_g, second_g)


if __name__ == "__main__":
    unittest.main()
