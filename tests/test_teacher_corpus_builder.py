"""Determinism, leakage, and CLI tests for sidora/build_teacher_corpus.py.

Stdlib unittest only. Every fixture lives under a hermetic
TemporaryDirectory; the real repository packs are never built over,
written to, or counted with a hardcoded pack count. Expectations are
derived from the tiny fixtures defined here.

Covered contracts:
- byte-identical repeat runs, including reordered packs, rows, and
  JSON keys, under different PYTHONHASHSEED values;
- hash stability: trajectory_hash recomputed from the canonical JSON
  core (sorted keys, compact separators, no trajectory_hash field),
  source_hash recomputed from the canonical original record;
- leakage rejection: duplicate id, duplicate prompt, and duplicate
  trajectory_hash within a pack (within a split and across splits)
  fail nonzero, leaving any existing output untouched;
- malformed record rejection: bad JSON, non-object rows, missing or
  mistyped id/prompt/oracle_kind/oracle_spec, malformed receipts;
- CLI --check: round trip succeeds after a build and fails nonzero
  after tampering, without modifying the output file.
"""

import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "sidora" / "build_teacher_corpus.py"
SEED = 7
FIELDS = {
    "id",
    "pack",
    "split",
    "prompt",
    "oracle_outcome",
    "source_hash",
    "trajectory_hash",
}

DEV_RECORDS = [
    {"id": "d1", "prompt": "Explain semaphore queues for harbor cranes briefly.", "oracle_kind": "python_exec", "oracle_spec": {}},
    {"id": "d2", "prompt": "Describe lunar greenhouse irrigation cycles clearly.", "oracle_kind": "python_exec", "oracle_spec": {}},
]
UNSEEN_RECORDS = [
    {"id": "u1", "prompt": "Quantum lanterns orbit violet harbor surveillance engines.", "oracle_kind": "python_exec", "oracle_spec": {}},
    {"id": "u2", "prompt": "Velvet telescopes photograph amber canyon fossils remotely.", "oracle_kind": "python_exec", "oracle_spec": {}},
]
RECEIPT_DEV = {
    "adapted": {
        "results": [
            {"id": "d2", "passed": True},
            {"id": "d1", "pass": True},
        ]
    }
}


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _run_cli(args, cwd, hashseed="0"):
    env = dict(os.environ)
    env.pop("SOURCE_DATE_EPOCH", None)
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(cwd),
        env=env,
    )


def _write_jsonl(path, rows, reverse_keys=False):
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


def _make_pack(root, slug, *, dev=None, unseen=None, receipt_dev=None, receipt_unseen=None):
    pack = pathlib.Path(root) / slug
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    (pack / "manifest.json").write_text(json.dumps({"slug": slug}), encoding="utf-8")
    if dev is not None:
        _write_jsonl(pack / "bench" / "dev.jsonl", dev)
    if unseen is not None:
        _write_jsonl(pack / "bench" / "unseen.jsonl", unseen)
    if receipt_dev is not None:
        (pack / "EVAL-RECEIPT-dev.json").write_text(json.dumps(receipt_dev), encoding="utf-8")
    if receipt_unseen is not None:
        (pack / "EVAL-RECEIPT-unseen.json").write_text(json.dumps(receipt_unseen), encoding="utf-8")
    return pack


def _default_root(base, name="incodas", reverse=False):
    root = pathlib.Path(base) / name
    slugs = ["zeta-pack", "alpha-pack"] if reverse else ["alpha-pack", "zeta-pack"]
    for slug in slugs:
        _make_pack(
            root,
            slug,
            dev=list(reversed(DEV_RECORDS)) if reverse else DEV_RECORDS,
            unseen=list(reversed(UNSEEN_RECORDS)) if reverse else UNSEEN_RECORDS,
            receipt_dev=RECEIPT_DEV,
        )
    return root


def _build(base, root, out=None, hashseed="0", seed=SEED):
    out = out or (pathlib.Path(base) / "out.jsonl")
    proc = _run_cli(["--root", root, "--out", out, "--seed", seed], base, hashseed)
    return proc, pathlib.Path(out)


def _load_rows(out):
    return [json.loads(line) for line in pathlib.Path(out).read_text(encoding="utf-8").splitlines() if line.strip()]


class TeacherCorpusBuilderTests(unittest.TestCase):
    def test_help_exits_zero_and_lists_options(self):
        proc = _run_cli(["--help"], ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--root", "--out", "--seed", "--check"):
            self.assertIn(option, proc.stdout)

    def test_byte_identical_repeat_and_reordered_runs(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root_a = _default_root(base / "a")
            root_b = _default_root(base / "b", reverse=True)
            proc_a, out_a = _build(base / "a", root_a, hashseed="0")
            proc_b, out_b = _build(base / "b", root_b, hashseed="12345")
            proc_a2, out_a2 = _build(base / "a", root_a, out=base / "a" / "out2.jsonl", hashseed="987")
            # Rebuilding over the same output path is also byte-identical.
            proc_a3, out_a3 = _build(base / "a", root_a, out=out_a, hashseed="1")
            for proc in (proc_a, proc_b, proc_a2, proc_a3):
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertTrue(proc.stdout.startswith("TEACHER_CORPUS_READY "), proc.stdout)
            bytes_a = out_a.read_bytes()
            self.assertEqual(bytes_a, out_b.read_bytes())
            self.assertEqual(bytes_a, out_a2.read_bytes())
            self.assertEqual(bytes_a, out_a3.read_bytes())
            self.assertTrue(bytes_a.endswith(b"\n"))
            self.assertNotIn(b"\r", bytes_a)

    def test_fields_sorting_and_hash_stability(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = _load_rows(out)
            self.assertEqual(len(rows), 8)
            for row in rows:
                self.assertEqual(set(row), FIELDS)
            keys = [(r["pack"], r["split"], r["id"]) for r in rows]
            self.assertEqual(keys, sorted(keys))
            self.assertEqual(json.loads('[["alpha-pack","dev","d1"],["alpha-pack","dev","d2"],["alpha-pack","unseen","u1"],["alpha-pack","unseen","u2"],["zeta-pack","dev","d1"],["zeta-pack","dev","d2"],["zeta-pack","unseen","u1"],["zeta-pack","unseen","u2"]]', ), [list(k) for k in keys])
            for row in rows:
                core = {k: row[k] for k in row if k != "trajectory_hash"}
                self.assertEqual(row["trajectory_hash"], _sha(_canonical(core)))
            by_key = {(r["pack"], r["split"], r["id"]): r for r in rows}
            self.assertEqual(by_key[("alpha-pack", "dev", "d1")]["source_hash"], _sha(_canonical(DEV_RECORDS[0])))
            self.assertEqual(by_key[("alpha-pack", "unseen", "u2")]["source_hash"], _sha(_canonical(UNSEEN_RECORDS[1])))
            self.assertEqual(by_key[("alpha-pack", "dev", "d1")]["oracle_outcome"], "passed")
            self.assertEqual(by_key[("alpha-pack", "dev", "d2")]["oracle_outcome"], "passed")
            self.assertEqual(by_key[("alpha-pack", "unseen", "u1")]["oracle_outcome"], "unverified")

    def test_id_reuse_across_packs_is_allowed(self):
        # Both fixture packs reuse ids d1/d2/u1/u2; the build above already
        # proves this, asserted here explicitly against the fence scope.
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            packs = {r["pack"] for r in _load_rows(out)}
            self.assertEqual(packs, {"alpha-pack", "zeta-pack"})

    def _assert_rejected(self, *, dev=None, unseen=None, receipt_dev=None, needle):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            _make_pack(
                root,
                "alpha-pack",
                dev=DEV_RECORDS if dev is None else dev,
                unseen=UNSEEN_RECORDS if unseen is None else unseen,
                receipt_dev=receipt_dev,
            )
            out = base / "out.jsonl"
            out.write_text("sentinel\n", encoding="utf-8")
            proc, _ = _build(base, root, out=out)
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn(needle, proc.stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), "sentinel\n")

    def test_leakage_duplicate_id_within_split_rejected(self):
        dup = list(DEV_RECORDS) + [dict(DEV_RECORDS[0], prompt="A wholly different prompt follows here now.")]
        self._assert_rejected(dev=dup, needle="duplicate id")

    def test_leakage_duplicate_id_across_splits_rejected(self):
        unseen = [dict(UNSEEN_RECORDS[0], id="d1")] + list(UNSEEN_RECORDS[1:])
        self._assert_rejected(unseen=unseen, needle="duplicate id")

    def test_leakage_duplicate_prompt_across_splits_rejected(self):
        unseen = [dict(UNSEEN_RECORDS[0], prompt=DEV_RECORDS[0]["prompt"])] + list(UNSEEN_RECORDS[1:])
        self._assert_rejected(unseen=unseen, needle="duplicate prompt")

    def test_leakage_duplicate_prompt_normalized_rejected(self):
        unseen = [dict(UNSEEN_RECORDS[0], prompt="  " + DEV_RECORDS[0]["prompt"].upper() + "  ")] + list(UNSEEN_RECORDS[1:])
        self._assert_rejected(unseen=unseen, needle="duplicate prompt")

    def test_leakage_duplicate_trajectory_hash_rejected(self):
        # Identical records in dev and unseen (different ids would change the
        # hash, so reuse the full record with its own id in both splits):
        # the prompt fence trips first in this fixture, so instead craft a
        # direct unit check of the hash fence via the module function.
        import importlib.util

        spec = importlib.util.spec_from_file_location("build_teacher_corpus", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        core = {
            "id": "d1",
            "pack": "alpha-pack",
            "split": "dev",
            "prompt": "Same prompt body.",
            "oracle_outcome": "passed",
            "source_hash": "0" * 64,
        }
        other = dict(
            core,
            id="d2",
            split="unseen",
            prompt="A different prompt body entirely.",
            source_hash="1" * 64,
        )
        # Distinct ids and prompts, one shared hash, so only the
        # trajectory_hash fence can trip.
        shared = module.trajectory_hash_for(core)
        traj = dict(core, trajectory_hash=shared)
        twin = dict(other, trajectory_hash=shared)
        with self.assertRaises(ValueError) as caught:
            module._check_leakage([traj, twin])
        self.assertIn("duplicate trajectory_hash", str(caught.exception))

    def test_malformed_records_rejected(self):
        cases = [
            (["not json"], "malformed JSONL"),
            (["[1, 2, 3]"], "expected a JSON object"),
            ([{"prompt": "Prompt without an identifier here."}], "string id"),
            ([{"id": "d1"}], "string prompt"),
            ([{"id": 7, "prompt": "Numeric identifier prompt body."}], "string id"),
            ([{"id": "d1", "prompt": 42}], "string prompt"),
            ([{"id": "d1", "prompt": "   "}], "string prompt"),
            ([{"id": "d1", "prompt": "Valid prompt with a bad kind.", "oracle_kind": 3}], "oracle_kind"),
            ([{"id": "d1", "prompt": "Valid prompt with a bad spec.", "oracle_spec": []}], "oracle_spec"),
        ]
        for rows, needle in cases:
            with self.subTest(needle=needle, rows=rows):
                self._assert_rejected(dev=rows, needle=needle)

    def test_malformed_receipt_rejected(self):
        self._assert_rejected(
            receipt_dev={"adapted": {"results": [{"id": "d1", "passed": "yes"}]}},
            needle="boolean",
        )

    def test_check_round_trip_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            good = out.read_bytes()
            ok = _run_cli(["--root", root, "--out", out, "--check"], base)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertTrue(ok.stdout.startswith("TEACHER_CORPUS_CHECK_OK "), ok.stdout)
            self.assertEqual(out.read_bytes(), good)
            out.write_bytes(good.replace(b"d1", b"dX", 1))
            tampered = out.read_bytes()
            bad = _run_cli(["--root", root, "--out", out, "--check"], base)
            self.assertNotEqual(bad.returncode, 0, bad.stdout + bad.stderr)
            self.assertIn("--check failed", bad.stderr)
            self.assertEqual(out.read_bytes(), tampered)

    def test_check_missing_output_fails(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            missing = base / "never-built.jsonl"
            proc = _run_cli(["--root", root, "--out", missing, "--check"], base)
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("--check failed", proc.stderr)
            self.assertFalse(missing.exists())

    def test_skipped_dirs_and_non_packs_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            # A manifest-bearing dir under a skipped name must not be built.
            _make_pack(root, "sidora", dev=[{"id": "x1", "prompt": "Skipped pack prompt body."}])
            skipped = root / "sidora"
            (skipped / "bench" / "dev.jsonl").write_text('{"id": "x1", "prompt": "Skipped pack prompt body."}\n', encoding="utf-8")
            # A dir without manifest.json is not a pack.
            stray = root / "stray-dir" / "bench"
            stray.mkdir(parents=True, exist_ok=True)
            (stray / "dev.jsonl").write_text('{"id": "y1", "prompt": "Stray prompt body here."}\n', encoding="utf-8")
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = _load_rows(out)
            self.assertEqual(len(rows), 8)
            self.assertNotIn("sidora", {r["pack"] for r in rows})
            self.assertNotIn("stray-dir", {r["pack"] for r in rows})

    def test_missing_root_fails_without_creating_output(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            out = base / "out.jsonl"
            proc = _run_cli(["--root", base / "absent-root", "--out", out], base)
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertFalse(out.exists())

    def test_seed_is_validated(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            proc = _run_cli(["--root", root, "--out", base / "out.jsonl", "--seed", "not-an-int"], base)
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
