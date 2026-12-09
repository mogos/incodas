"""Tests for sidora/export_teacher_sft.py.

Stdlib unittest only. Every fixture lives under a hermetic
TemporaryDirectory; the real repository corpus is never read as input
or overwritten. Covered contracts:

- chat format shape (system/user/assistant messages, provenance);
- oracle-fail records dropped (failed, unverified, missing verdict);
- dedup by SHA-256 of normalized instruction plus response;
- unseen leakage dropped (normalized exact match and trigram overlap);
- order-independent determinism with a fixed seed (default seed 42),
  including reversed rows, reversed JSON keys, and PYTHONHASHSEED;
- sidecar stats manifest count arithmetic and output SHA-256;
- CLI runs on a fixture corpus and produces stable bytes on repeat.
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
SCRIPT = ROOT / "sidora" / "export_teacher_sft.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("export_teacher_sft", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EXPORTER = _load_module()


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_row(row_id, prompt, response, outcome="passed", pack="alpha-pack", split="dev"):
    row = {
        "id": row_id,
        "pack": pack,
        "split": split,
        "prompt": prompt,
        "response": response,
        "oracle_outcome": outcome,
        "source_hash": _sha("source:" + row_id),
    }
    core = {k: row[k] for k in row}
    row["trajectory_hash"] = _sha(_canonical(core))
    return row


def fixture_rows():
    return [
        make_row("t-001", "Explain semaphore queues for harbor cranes briefly.", "A semaphore guards a queue of permits."),
        make_row("t-002", "Describe lunar greenhouse irrigation cycles clearly.", "Cycles water from condensate to roots."),
        make_row("t-003", "Summarize violet harbor lantern signals accurately.", "Lantern flashes encode harbor signals."),
        # Oracle failures: must be dropped.
        make_row("t-004", "Quantum lanterns orbit violet engines slowly.", "Bad answer despite fluent prose.", outcome="failed"),
        make_row("t-005", "Velvet telescopes photograph amber fossils remotely.", "Unverified answer text here.", outcome="unverified"),
        # Exact duplicate (instruction plus response) of t-001 modulo
        # case and whitespace: must be deduped.
        make_row("t-006", "  explain   SEMAPHORE queues for harbor cranes briefly. ", "a semaphore guards a queue of permits."),
        # Unseen leakage: normalized exact match with an unseen prompt.
        make_row("t-007", "Quantum lanterns orbit violet harbor surveillance engines.", "Leaked answer that must never ship."),
    ]


UNSEEN_ROWS = [
    {"id": "u1", "prompt": "Quantum lanterns orbit violet harbor surveillance engines.", "oracle_kind": "python_exec", "oracle_spec": {}},
    {"id": "u2", "prompt": "Velvet telescopes photograph amber canyon fossils remotely.", "oracle_kind": "python_exec", "oracle_spec": {}},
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
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(cwd),
        env=env,
    )


def load_rows(path):
    return [json.loads(line) for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


class ExportInternalsTests(unittest.TestCase):
    def test_dedup_hash_uses_normalized_instruction_and_response(self):
        self.assertEqual(
            EXPORTER.dedup_hash("  Explain   Things HERE. ", "An Answer Body."),
            EXPORTER.dedup_hash("explain things here.", "an answer body."),
        )
        self.assertNotEqual(
            EXPORTER.dedup_hash("explain things here.", "an answer body."),
            EXPORTER.dedup_hash("explain things here.", "a different body."),
        )
        expected = _sha("explain things here.\x00an answer body.")
        self.assertEqual(EXPORTER.dedup_hash("Explain things here.", "An answer body."), expected)

    def test_oracle_pass_detection(self):
        self.assertTrue(EXPORTER.is_oracle_pass({"oracle_outcome": "passed"}))
        self.assertTrue(EXPORTER.is_oracle_pass({"oracle_outcome": True}))
        self.assertTrue(EXPORTER.is_oracle_pass({"oracle_outcome": {"passed": True}}))
        self.assertFalse(EXPORTER.is_oracle_pass({"oracle_outcome": "failed"}))
        self.assertFalse(EXPORTER.is_oracle_pass({"oracle_outcome": "unverified"}))
        self.assertFalse(EXPORTER.is_oracle_pass({"oracle_outcome": "infra_error"}))
        self.assertFalse(EXPORTER.is_oracle_pass({}))

    def test_convert_records_drops_oracle_failures(self):
        rows = [
            make_row("a", "First unique instruction about canals.", "Answer one body."),
            make_row("b", "Second unique instruction about violins.", "Answer two body.", outcome="failed"),
            make_row("c", "Third unique instruction about telescopes.", "Answer three body.", outcome=False),
            {"id": "d", "prompt": "Fourth instruction has no verdict field.", "response": "Answer four body."},
            make_row("e", "Fifth instruction lacks a usable response.", ""),
        ]
        out_rows, stats = EXPORTER.convert_records(rows, [], seed=42)
        self.assertEqual(stats, {"in": 5, "dropped": 4, "leaked": 0, "deduped": 0, "out": 1})
        self.assertEqual(out_rows[0]["messages"][1]["content"], "First unique instruction about canals.")

    def test_convert_records_order_independent(self):
        rows = fixture_rows()
        unseen = [r["prompt"] for r in UNSEEN_ROWS]
        rows_fwd, stats_fwd = EXPORTER.convert_records(rows, unseen, seed=42)
        rows_rev, stats_rev = EXPORTER.convert_records(list(reversed(rows)), unseen, seed=42)
        self.assertEqual(stats_fwd, stats_rev)
        self.assertEqual(
            [EXPORTER.canonical_json(r) for r in rows_fwd],
            [EXPORTER.canonical_json(r) for r in rows_rev],
        )


class ExportCliTests(unittest.TestCase):
    def _run_fixture(self, base, rows=None, *, seed=None, hashseed="0", reverse_keys=False, out_name="sft.jsonl"):
        base = pathlib.Path(base)
        corpus = write_jsonl(base / "teacher.jsonl", fixture_rows() if rows is None else rows, reverse_keys=reverse_keys)
        unseen = write_jsonl(base / "unseen.jsonl", UNSEEN_ROWS)
        out = base / out_name
        args = ["--input", corpus, "--out", out, "--unseen", unseen]
        if seed is not None:
            args += ["--seed", seed]
        proc = run_cli(args, base, hashseed=hashseed)
        return proc, out, unseen

    def test_help_lists_cli_options_and_default_seed(self):
        proc = run_cli(["--help"], ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--input", "--out", "--unseen", "--seed", "--manifest-out"):
            self.assertIn(option, proc.stdout)
        self.assertIn("42", proc.stdout)

    def test_chat_format_shape(self):
        with tempfile.TemporaryDirectory() as td:
            proc, out, _unseen = self._run_fixture(td, seed=42)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(proc.stdout.startswith("TEACHER_SFT_READY "), proc.stdout)
            rows = load_rows(out)
            self.assertEqual(len(rows), 3)
            for row in rows:
                self.assertIn("messages", row)
                messages = row["messages"]
                self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant"])
                for message in messages:
                    self.assertEqual(set(message), {"role", "content"})
                    self.assertIsInstance(message["content"], str)
                    self.assertTrue(message["content"].strip())
                self.assertEqual(row["pack"], "alpha-pack")
                self.assertEqual(row["split"], "dev")
                self.assertIn("id", row)
                self.assertEqual(len(row["dedup_hash"]), 64)
            instructions = {r["messages"][1]["content"] for r in rows}
            self.assertEqual(
                instructions,
                {
                    "Explain semaphore queues for harbor cranes briefly.",
                    "Describe lunar greenhouse irrigation cycles clearly.",
                    "Summarize violet harbor lantern signals accurately.",
                },
            )

    def test_oracle_failures_and_unseen_and_duplicates_excluded(self):
        with tempfile.TemporaryDirectory() as td:
            proc, out, _unseen = self._run_fixture(td, seed=42)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = load_rows(out)
            ids = {r["id"] for r in rows}
            self.assertEqual(ids, {"t-001", "t-002", "t-003"})
            contents = " ".join(m["content"] for r in rows for m in r["messages"])
            self.assertNotIn("Leaked answer", contents)
            self.assertNotIn("Bad answer", contents)
            self.assertNotIn("Unverified answer", contents)

    def test_manifest_count_arithmetic_and_sha256(self):
        with tempfile.TemporaryDirectory() as td:
            proc, out, _unseen = self._run_fixture(td, seed=42)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            manifest_path = pathlib.Path(str(out) + ".stats.json")
            self.assertTrue(manifest_path.is_file(), "sidecar stats manifest must exist beside the output")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["in"], 7)
            self.assertEqual(manifest["dropped"], 2)
            self.assertEqual(manifest["leaked"], 1)
            self.assertEqual(manifest["deduped"], 1)
            self.assertEqual(manifest["out"], 3)
            self.assertEqual(
                manifest["in"],
                manifest["dropped"] + manifest["leaked"] + manifest["deduped"] + manifest["out"],
            )
            self.assertEqual(manifest["counts"], {
                "in": manifest["in"],
                "dropped": manifest["dropped"],
                "leaked": manifest["leaked"],
                "deduped": manifest["deduped"],
                "out": manifest["out"],
            })
            self.assertEqual(manifest["seed"], 42)
            self.assertEqual(manifest["output_file"], "sft.jsonl")
            self.assertEqual(manifest["output_sha256"], _sha_bytes(out.read_bytes()))
            self.assertEqual(manifest["out"], len(load_rows(out)))
            self.assertNotIn(str(out), manifest_path.read_text(encoding="utf-8"))

    def test_order_independent_determinism_with_fixed_seed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            proc_a, out_a, _u1 = self._run_fixture(base / "a", seed=42, hashseed="0", out_name="sft.jsonl")
            proc_b, out_b, _u2 = self._run_fixture(
                base / "b", rows=list(reversed(fixture_rows())), seed=42, hashseed="12345",
                reverse_keys=True, out_name="sft.jsonl",
            )
            proc_c, out_c, _u3 = self._run_fixture(base / "c", seed=42, hashseed="987", out_name="sft.jsonl")
            # Re-running over the same output path is also byte-identical.
            proc_a2, out_a2, _u4 = self._run_fixture(base / "a", seed=42, hashseed="1", out_name="sft.jsonl")
            for proc in (proc_a, proc_b, proc_c, proc_a2):
                self.assertEqual(proc.returncode, 0, proc.stderr)
            bytes_a = out_a.read_bytes()
            self.assertEqual(bytes_a, out_b.read_bytes())
            self.assertEqual(bytes_a, out_c.read_bytes())
            self.assertEqual(bytes_a, out_a2.read_bytes())
            manifest_a = pathlib.Path(str(out_a) + ".stats.json").read_bytes()
            manifest_b = pathlib.Path(str(out_b) + ".stats.json").read_bytes()
            self.assertEqual(manifest_a, manifest_b)
            self.assertTrue(bytes_a.endswith(b"\n"))
            self.assertNotIn(b"\r", bytes_a)

    def test_default_seed_matches_explicit_42(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            proc_default, out_default, _u1 = self._run_fixture(base / "dflt", seed=None, out_name="sft.jsonl")
            proc_42, out_42, _u2 = self._run_fixture(base / "explicit", seed=42, out_name="sft.jsonl")
            self.assertEqual(proc_default.returncode, 0, proc_default.stderr)
            self.assertEqual(proc_42.returncode, 0, proc_42.stderr)
            self.assertEqual(out_default.read_bytes(), out_42.read_bytes())

    def test_different_seed_changes_order_but_not_membership(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            proc_a, out_a, _u1 = self._run_fixture(base / "s42", seed=42, out_name="sft.jsonl")
            proc_b, out_b, _u2 = self._run_fixture(base / "s7", seed=7, out_name="sft.jsonl")
            self.assertEqual(proc_a.returncode, 0, proc_a.stderr)
            self.assertEqual(proc_b.returncode, 0, proc_b.stderr)
            ids_a = [r["id"] for r in load_rows(out_a)]
            ids_b = [r["id"] for r in load_rows(out_b)]
            self.assertEqual(sorted(ids_a), sorted(ids_b))
            manifest_b = json.loads(pathlib.Path(str(out_b) + ".stats.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest_b["seed"], 7)
            self.assertEqual(manifest_b["output_sha256"], _sha_bytes(out_b.read_bytes()))

    def test_trigram_near_duplicate_unseen_leakage_dropped(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows = [
                make_row("keep", "Explain semaphore queues for harbor cranes briefly.", "Kept answer body."),
                # One word changed from an unseen prompt: trigram Jaccard
                # stays at or above 0.70, so the fence must still trip.
                make_row("leak", "Quantum lanterns orbit violet harbor surveillance engines!", "Leaked near duplicate body."),
            ]
            corpus = write_jsonl(base / "teacher.jsonl", rows)
            unseen = write_jsonl(base / "unseen.jsonl", UNSEEN_ROWS)
            out = base / "sft.jsonl"
            proc = run_cli(["--input", corpus, "--out", out, "--unseen", unseen, "--seed", 42], base)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            manifest = json.loads(pathlib.Path(str(out) + ".stats.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["leaked"], 1)
            self.assertEqual(manifest["out"], 1)
            self.assertEqual(load_rows(out)[0]["id"], "keep")

    def test_malformed_input_fails_without_partial_output(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            corpus = base / "teacher.jsonl"
            corpus.write_text('{"id": "x", "prompt": "broken"\n', encoding="utf-8")
            out = base / "sft.jsonl"
            proc = run_cli(["--input", corpus, "--out", out], base)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(out.exists())
            self.assertFalse(pathlib.Path(str(out) + ".stats.json").exists())

    def test_missing_input_fails_nonzero(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            proc = run_cli(["--input", base / "nope.jsonl", "--out", base / "sft.jsonl"], base)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((base / "sft.jsonl").exists())


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


if __name__ == "__main__":
    unittest.main()
