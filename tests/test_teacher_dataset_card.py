"""Tests for sidora/build_teacher_dataset_card.py.

Stdlib unittest only. Every fixture lives under a hermetic
TemporaryDirectory; the real repository corpus is never read as input
or overwritten. Covered contracts:

- determinism: byte-identical cards across repeat runs, reversed row
  order, reversed JSON key order, reversed enumeration of unseen
  files, different temporary directories, and PYTHONHASHSEED values;
- hash mismatch rejection: tampered trajectory_hash, mismatched
  manifest output_sha256, mismatched manifest count, and a manifest
  describing a different output file all fail closed with no output
  written (and a pre-existing output preserved);
- split accounting: per_split and per_pack counts each sum to
  total_records, and card corpus_sha256 recomputes from the rows;
- no absolute path leakage: cards contain only basenames, never the
  temporary directory path, and carry no timestamp-like fields;
- excluded unseen bench ids from --unseen, --root discovery, and
  unseen-split corpus rows are listed sorted;
- missing, corrupt, empty, and duplicate-identity inputs fail closed;
- CLI --help, --check round trip, and --check mismatch.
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
SCRIPT = ROOT / "sidora" / "build_teacher_dataset_card.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("build_teacher_dataset_card", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CARD = _load_module()


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def make_row(row_id, pack, split, prompt, *, with_hash=True, extra=None):
    row = {
        "id": row_id,
        "trajectory_id": row_id,
        "pack": pack,
        "pack_slug": pack,
        "split": split,
        "kind": "dev_task",
        "record_id": row_id,
        "prompt": prompt,
        "oracle_outcome": "passed",
        "source_hash": hashlib.sha256(("source:" + row_id).encode("utf-8")).hexdigest(),
    }
    if extra:
        row.update(extra)
    if with_hash:
        row["trajectory_hash"] = CARD.compute_trajectory_hash(row)
    return row


def fixture_rows():
    return [
        make_row("alpha-pack__dev__d1", "alpha-pack", "dev", "Explain semaphore queues briefly."),
        make_row("alpha-pack__dev__d2", "alpha-pack", "dev", "Describe lunar irrigation cycles."),
        make_row("alpha-pack__layer__00-persona", "alpha-pack", "dev", "State the persona invariants.", extra={"kind": "layer_rule"}),
        make_row("zeta-pack__dev__d1", "zeta-pack", "train", "Summarize violet harbor lantern signals."),
    ]


def write_jsonl(path, rows, reverse_keys=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for row in rows:
        if reverse_keys and isinstance(row, dict):
            items = list(row.items())
            items.reverse()
            lines.append(json.dumps(dict(items), ensure_ascii=False))
        else:
            lines.append(json.dumps(row, ensure_ascii=False, sort_keys=True))
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return path


def run_cli(args, cwd, hashseed="0"):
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


def write_manifest(path, corpus_path, rows, *, count=None, sha=None, output_file=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    total = len(rows) if count is None else count
    manifest = {
        "counts": {"in": total, "dropped": 0, "leaked": 0, "deduped": 0, "out": total},
        "in": total,
        "out": total,
        "output_file": output_file or corpus_path.name,
        "output_sha256": sha if sha is not None else _sha_bytes(corpus_path.read_bytes()),
        "seed": 42,
    }
    path.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


UNSEEN_ROWS = [
    {"id": "u2", "prompt": "Velvet telescopes photograph amber canyon fossils remotely."},
    {"id": "u1", "prompt": "Quantum lanterns orbit violet harbor surveillance engines."},
]


class CardInternalsTests(unittest.TestCase):
    def test_canonical_corpus_bytes_order_independent(self):
        rows = fixture_rows()
        forward = CARD.canonical_corpus_bytes(rows)
        backward = CARD.canonical_corpus_bytes(list(reversed(rows)))
        self.assertEqual(forward, backward)
        self.assertEqual(CARD.corpus_sha256(rows), _sha_bytes(forward))
        lines = forward.decode("utf-8").splitlines()
        identities = [json.loads(line)["trajectory_id"] for line in lines]
        self.assertEqual(identities, sorted(identities))

    def test_trajectory_hash_excludes_itself(self):
        row = make_row("t-1", "alpha-pack", "dev", "A prompt worth hashing exactly.")
        self.assertEqual(CARD.compute_trajectory_hash(row), row["trajectory_hash"])
        shuffled = dict(reversed(list(row.items())))
        self.assertEqual(CARD.compute_trajectory_hash(shuffled), row["trajectory_hash"])


class CardBuildTests(unittest.TestCase):
    def _build(self, base, rows=None, *, reverse_keys=False, extra_args=(), hashseed="0", out_name="card.json"):
        base = pathlib.Path(base)
        corpus = write_jsonl(base / "teacher_corpus_v2.jsonl", fixture_rows() if rows is None else rows, reverse_keys=reverse_keys)
        out = base / out_name
        proc = run_cli(["--input", corpus, "--out", out, *extra_args], base, hashseed=hashseed)
        return proc, corpus, out

    def test_help_lists_cli_options(self):
        proc = run_cli(["--help"], ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--input", "--out", "--manifest", "--receipt", "--unseen", "--root", "--check"):
            self.assertIn(option, proc.stdout)

    def test_card_contents_and_split_accounting(self):
        with tempfile.TemporaryDirectory() as td:
            proc, corpus, out = self._build(td)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(proc.stdout.startswith("TEACHER_DATASET_CARD_READY "), proc.stdout)
            card = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(card["schema_version"], "mogos.teacher-dataset-card/1")
            self.assertEqual(card["corpus_file"], "teacher_corpus_v2.jsonl")
            self.assertEqual(card["total_records"], 4)
            self.assertEqual(card["per_pack"], {"alpha-pack": 3, "zeta-pack": 1})
            self.assertEqual(card["per_split"], {"dev": 3, "train": 1})
            self.assertEqual(sum(card["per_split"].values()), card["total_records"])
            self.assertEqual(sum(card["per_pack"].values()), card["total_records"])
            self.assertEqual(card["teacher_incoda_slugs"], ["alpha-pack", "zeta-pack"])
            self.assertEqual(card["excluded_unseen_ids"], [])
            self.assertEqual(card["excluded_unseen_count"], 0)
            self.assertIsNone(card["manifest"])
            self.assertIsNone(card["receipt"])
            self.assertEqual(card["corpus_sha256"], CARD.corpus_sha256(fixture_rows()))
            self.assertEqual(len(card["corpus_sha256"]), 64)

    def test_determinism_across_order_keys_and_hashseed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            proc_a, _corpus_a, out_a = self._build(base / "a", hashseed="0")
            reversed_rows = list(reversed(fixture_rows()))
            proc_b, _corpus_b, out_b = self._build(
                base / "b", rows=reversed_rows, reverse_keys=True, hashseed="98765"
            )
            # Rebuilding over the same output path is also byte-stable.
            proc_c, _corpus_c, out_c = self._build(base / "a", hashseed="1", out_name="card.json")
            for proc in (proc_a, proc_b, proc_c):
                self.assertEqual(proc.returncode, 0, proc.stderr)
            bytes_a = out_a.read_bytes()
            self.assertEqual(bytes_a, out_b.read_bytes())
            self.assertEqual(bytes_a, out_c.read_bytes())
            self.assertTrue(bytes_a.endswith(b"\n"))
            self.assertNotIn(b"\r", bytes_a)

    def test_no_absolute_paths_or_timestamps(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td) / "deep" / "nested"
            proc, corpus, out = self._build(base)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            text = out.read_text(encoding="utf-8")
            self.assertNotIn(str(base), text)
            self.assertNotIn(str(pathlib.Path(td)), text)
            self.assertNotIn(str(corpus), text)
            card = json.loads(text)
            self.assertNotIn("/", card["corpus_file"])
            for key in card:
                self.assertNotIn("time", key.casefold())
                self.assertNotIn("date", key.casefold())

    def test_excluded_unseen_ids_from_unseen_file(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            unseen = write_jsonl(base / "unseen.jsonl", UNSEEN_ROWS)
            proc, _corpus, out = self._build(base, extra_args=["--unseen", unseen])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            card = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(card["excluded_unseen_ids"], ["u1", "u2"])
            self.assertEqual(card["excluded_unseen_count"], 2)

    def test_excluded_unseen_ids_from_root_and_unseen_split_row(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            for slug in ("zeta-pack", "alpha-pack"):
                write_jsonl(root / slug / "bench" / "unseen.jsonl", UNSEEN_ROWS)
            rows = fixture_rows() + [
                make_row("hidden-9", "alpha-pack", "unseen", "A sealed prompt that must stay excluded.")
            ]
            proc, _corpus, out = self._build(base, rows=rows, extra_args=["--root", root])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            card = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(card["excluded_unseen_ids"], ["hidden-9", "u1", "u2"])
            self.assertEqual(card["per_split"]["unseen"], 1)
            self.assertEqual(sum(card["per_split"].values()), card["total_records"])

    def test_sft_rows_without_trajectory_hash_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = [
                make_row("sft-1", "alpha-pack", "dev", "First chat prompt.", with_hash=False),
                make_row("sft-2", "alpha-pack", "dev", "Second chat prompt.", with_hash=False),
            ]
            proc, _corpus, out = self._build(base, rows=rows)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            card = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(card["total_records"], 2)
            self.assertEqual(card["per_pack"], {"alpha-pack": 2})

    def test_manifest_validated_and_recorded(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = fixture_rows()
            corpus = write_jsonl(base / "teacher_sft.jsonl", rows)
            manifest = write_manifest(base / "teacher_sft.jsonl.stats.json", corpus, rows)
            out = base / "card.json"
            proc = run_cli(["--input", corpus, "--out", out, "--manifest", manifest], base)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            card = json.loads(out.read_text(encoding="utf-8"))
            self.assertTrue(card["manifest"]["present"])
            self.assertEqual(card["manifest"]["file"], "teacher_sft.jsonl.stats.json")
            self.assertEqual(card["manifest"]["output_file"], "teacher_sft.jsonl")
            self.assertEqual(card["manifest"]["sha256"], _sha_bytes(corpus.read_bytes()))
            self.assertNotIn(str(base), out.read_text(encoding="utf-8"))

    def test_sibling_stats_manifest_auto_discovered(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = fixture_rows()
            corpus = write_jsonl(base / "teacher_sft.jsonl", rows)
            write_manifest(base / "teacher_sft.jsonl.stats.json", corpus, rows)
            out = base / "card.json"
            proc = run_cli(["--input", corpus, "--out", out], base)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            card = json.loads(out.read_text(encoding="utf-8"))
            self.assertIsNotNone(card["manifest"])
            self.assertEqual(card["manifest"]["file"], "teacher_sft.jsonl.stats.json")

    def test_manifest_canonical_hash_accepts_reordered_rows(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = fixture_rows()
            corpus = write_jsonl(base / "teacher_sft.jsonl", list(reversed(rows)))
            manifest = write_manifest(
                base / "stats.json", corpus, rows,
                sha=CARD.corpus_sha256(rows), output_file="teacher_sft.jsonl",
            )
            out = base / "card.json"
            proc = run_cli(["--input", corpus, "--out", out, "--manifest", manifest], base)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_receipt_with_corpus_hash_validated(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = fixture_rows()
            corpus = write_jsonl(base / "teacher_corpus_v2.jsonl", rows)
            receipt = base / "receipt.json"
            receipt.write_text(json.dumps({"corpus_sha256": CARD.corpus_sha256(rows)}), encoding="utf-8")
            out = base / "card.json"
            proc = run_cli(["--input", corpus, "--out", out, "--receipt", receipt], base)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            card = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(card["receipt"]["file"], "receipt.json")
            self.assertEqual(card["receipt"]["sha256"], CARD.corpus_sha256(rows))


class CardRejectionTests(unittest.TestCase):
    def _expect_failure(self, base, rows, *, extra_args=(), out_name="card.json", prepare=None):
        base = pathlib.Path(base)
        corpus = write_jsonl(base / "teacher_corpus_v2.jsonl", rows) if rows is not None else base / "teacher_corpus_v2.jsonl"
        if prepare is not None:
            prepare(base, corpus)
        out = base / out_name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("sentinel\n", encoding="utf-8")
        proc = run_cli(["--input", corpus, "--out", out, *extra_args], base)
        self.assertNotEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(out.read_text(encoding="utf-8"), "sentinel\n")
        self.assertNotIn(str(base), proc.stdout + proc.stderr)
        return proc

    def test_tampered_trajectory_hash_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            rows = fixture_rows()
            rows[1] = dict(rows[1], trajectory_hash="0" * 64)
            proc = self._expect_failure(td, rows)
            self.assertIn("trajectory_hash mismatch", proc.stderr)

    def test_malformed_trajectory_hash_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            rows = fixture_rows()
            rows[0] = dict(rows[0], trajectory_hash="not-a-hash")
            proc = self._expect_failure(td, rows)
            self.assertIn("trajectory_hash", proc.stderr)

    def test_missing_corpus_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            out = base / "card.json"
            out.write_text("sentinel\n", encoding="utf-8")
            proc = run_cli(["--input", base / "missing.jsonl", "--out", out], base)
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(out.read_text(encoding="utf-8"), "sentinel\n")

    def test_missing_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            proc = self._expect_failure(
                td, fixture_rows(),
                extra_args=["--manifest", pathlib.Path(td) / "nope.stats.json"],
            )
            self.assertIn("nope.stats.json", proc.stderr)

    def test_manifest_hash_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = fixture_rows()
            def prepare(b, corpus):
                write_manifest(b / "stats.json", corpus, rows, sha="f" * 64)
            proc = self._expect_failure(td, rows, extra_args=["--manifest", base / "stats.json"], prepare=prepare)
            self.assertIn("hash mismatch", proc.stderr)

    def test_manifest_count_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = fixture_rows()
            def prepare(b, corpus):
                write_manifest(b / "stats.json", corpus, rows, count=len(rows) + 1)
            proc = self._expect_failure(td, rows, extra_args=["--manifest", base / "stats.json"], prepare=prepare)
            self.assertIn("count mismatch", proc.stderr)

    def test_manifest_wrong_output_file_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = fixture_rows()
            def prepare(b, corpus):
                write_manifest(b / "stats.json", corpus, rows, output_file="other.jsonl")
            proc = self._expect_failure(td, rows, extra_args=["--manifest", base / "stats.json"], prepare=prepare)
            self.assertIn("other.jsonl", proc.stderr)

    def test_corrupt_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            def prepare(b, corpus):
                (b / "stats.json").write_text("{broken", encoding="utf-8")
            proc = self._expect_failure(td, fixture_rows(), extra_args=["--manifest", base / "stats.json"], prepare=prepare)
            self.assertIn("malformed JSON", proc.stderr)

    def test_receipt_hash_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            def prepare(b, corpus):
                (b / "receipt.json").write_text(json.dumps({"corpus_sha256": "a" * 64}), encoding="utf-8")
            proc = self._expect_failure(td, fixture_rows(), extra_args=["--receipt", base / "receipt.json"], prepare=prepare)
            self.assertIn("hash mismatch", proc.stderr)

    def test_malformed_jsonl_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            def prepare(b, corpus):
                corpus.write_text('{"id": "x"}\n{broken\n', encoding="utf-8")
            proc = self._expect_failure(td, fixture_rows(), prepare=prepare)
            self.assertIn("malformed JSONL", proc.stderr)

    def test_empty_corpus_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            def prepare(b, corpus):
                corpus.write_text("", encoding="utf-8")
            proc = self._expect_failure(td, fixture_rows(), prepare=prepare)
            self.assertIn("empty corpus", proc.stderr)

    def test_duplicate_identity_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            rows = fixture_rows()
            rows.append(dict(rows[0]))
            proc = self._expect_failure(td, rows)
            self.assertIn("duplicate", proc.stderr)

    def test_missing_pack_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            row = make_row("lonely-1", "alpha-pack", "dev", "A prompt without a pack slug.", with_hash=False)
            del row["pack"]
            del row["pack_slug"]
            proc = self._expect_failure(td, [row])
            self.assertIn("pack", proc.stderr)

    def test_non_object_row_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            def prepare(b, corpus):
                corpus.write_text("[1, 2, 3]\n", encoding="utf-8")
            proc = self._expect_failure(td, fixture_rows(), prepare=prepare)
            self.assertIn("JSON object", proc.stderr)

    def test_unseen_missing_id_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            def prepare(b, corpus):
                write_jsonl(b / "unseen.jsonl", [{"prompt": "No identifier on this bench row."}])
            proc = self._expect_failure(td, fixture_rows(), extra_args=["--unseen", base / "unseen.jsonl"], prepare=prepare)
            self.assertIn("bench id", proc.stderr)


class CardCheckTests(unittest.TestCase):
    def test_check_round_trip_and_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            corpus = write_jsonl(base / "teacher_corpus_v2.jsonl", fixture_rows())
            out = base / "card.json"
            proc = run_cli(["--input", corpus, "--out", out], base)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            before = out.read_bytes()
            proc_ok = run_cli(["--input", corpus, "--out", out, "--check"], base, hashseed="777")
            self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr)
            self.assertTrue(proc_ok.stdout.startswith("TEACHER_DATASET_CARD_CHECK_OK "), proc_ok.stdout)
            self.assertEqual(out.read_bytes(), before)
            out.write_text("tampered\n", encoding="utf-8")
            proc_bad = run_cli(["--input", corpus, "--out", out, "--check"], base)
            self.assertNotEqual(proc_bad.returncode, 0)
            self.assertEqual(out.read_text(encoding="utf-8"), "tampered\n")

    def test_check_missing_output_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            corpus = write_jsonl(base / "teacher_corpus_v2.jsonl", fixture_rows())
            proc = run_cli(["--input", corpus, "--out", base / "absent.json", "--check"], base)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((base / "absent.json").exists())


if __name__ == "__main__":
    unittest.main()
