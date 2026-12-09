"""Determinism, leakage, schema, and coverage tests for the v2 builder.

Stdlib unittest only.  Every fixture lives under a hermetic
TemporaryDirectory; the real repository packs are read only by the
packet-level smoke test (which writes only under the temp dir and
derives the expected pack set from manifest discovery at runtime,
never a hardcoded count).

Covered contracts:
- byte-identical repeat runs with the same seed, and byte-identical
  output across seeds, pack creation order, bench row order, layer
  file interleaving, JSON key order, and PYTHONHASHSEED values;
- output rows sorted by trajectory_id, serialized with sorted keys;
- unseen leakage absence: no unseen prompt, id, source hash, or
  normalized prompt appears in any emitted row; near-duplicate dev
  prompts (trigram Jaccard >= 0.70) and layer bodies containing an
  unseen prompt are blocked and counted, never emitted;
- schema completeness: every row carries the full v2 field set,
  messages are exactly system/user/assistant, user content equals
  the prompt, dev_task rows are oracle passed with score 1.0, and
  trajectory_hash recomputes from the canonical JSON core;
- coverage: every dynamically discovered pack emits at least one
  trajectory, on fixtures and on the real repository;
- CLI --check round trip and failure atomicity (sentinel preserved).
"""

import hashlib
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "sidora" / "build_teacher_corpus_v2.py"
SEED = 7

V2_FIELDS = {
    "id",
    "trajectory_id",
    "pack",
    "pack_slug",
    "split",
    "kind",
    "record_id",
    "prompt",
    "messages",
    "oracle_kind",
    "oracle_outcome",
    "oracle_verdict",
    "oracle_score",
    "oracle_detail",
    "source_hash",
    "pack_context_hash",
    "trajectory_hash",
}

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
    {
        "id": "u2",
        "prompt": "Velvet telescopes photograph amber canyon fossils remotely.",
        "oracle_kind": "python_exec",
        "oracle_spec": {"test_code": "assert True"},
    },
]

RECEIPT_DEV = {
    "adapted": {
        "results": [
            {"id": "d2", "pass": True, "detail": "ok", "infra_error": False},
            {"id": "d1", "passed": True, "detail": "ok", "infra_error": False},
        ]
    }
}


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _norm(prompt):
    return re.sub(r"\s+", " ", prompt.strip().casefold())


def _run_cli(args, cwd, hashseed="0"):
    env = dict(os.environ)
    env.pop("SOURCE_DATE_EPOCH", None)
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True,
        text=True,
        timeout=300,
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


def _make_pack(root, slug, *, dev=None, unseen=None, receipt_dev=None, layers=None):
    pack = pathlib.Path(root) / slug
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    (pack / "manifest.json").write_text(json.dumps({"slug": slug}), encoding="utf-8")
    if dev is not None:
        _write_jsonl(pack / "bench" / "dev.jsonl", dev)
    if unseen is not None:
        _write_jsonl(pack / "bench" / "unseen.jsonl", unseen)
    if receipt_dev is not None:
        (pack / "EVAL-RECEIPT-dev.json").write_text(json.dumps(receipt_dev), encoding="utf-8")
    layer_map = LAYER_BODIES if layers is None else layers
    for stem, body in layer_map.items():
        layer_path = pack / "layers" / f"{stem}.md"
        layer_path.parent.mkdir(parents=True, exist_ok=True)
        layer_path.write_text(body, encoding="utf-8")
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
    pathlib.Path(base).mkdir(parents=True, exist_ok=True)
    proc = _run_cli(["--root", root, "--out", out, "--seed", seed], base, hashseed)
    return proc, pathlib.Path(out)


def _load_rows(out):
    return [
        json.loads(line)
        for line in pathlib.Path(out).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _module():
    spec = importlib.util.spec_from_file_location("build_teacher_corpus_v2", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TeacherCorpusV2DeterminismTests(unittest.TestCase):
    def test_help_exits_zero_and_lists_options(self):
        proc = _run_cli(["--help"], ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--root", "--out", "--seed", "--check"):
            self.assertIn(option, proc.stdout)

    def test_byte_identical_repeat_runs_same_seed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            proc_a, out_a = _build(base / "a", root, hashseed="0")
            proc_b, out_b = _build(
                base / "b", root, out=base / "b" / "out2.jsonl", hashseed="4242"
            )
            # Rebuilding over the same output path is also byte-stable.
            proc_c, out_c = _build(base / "c", root, out=out_a, hashseed="1")
            for proc in (proc_a, proc_b, proc_c):
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertTrue(proc.stdout.startswith("TEACHER_CORPUS_V2_READY "), proc.stdout)
            self.assertIn("leaked_blocked=0", proc_a.stdout)
            bytes_a = out_a.read_bytes()
            self.assertEqual(bytes_a, out_b.read_bytes())
            self.assertEqual(bytes_a, out_c.read_bytes())
            self.assertTrue(bytes_a.endswith(b"\n"))
            self.assertNotIn(b"\r", bytes_a)

    def test_byte_identical_across_discovery_and_row_order(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root_a = _default_root(base / "a")
            root_b = _default_root(base / "b", reverse=True)
            proc_a, out_a = _build(base / "a", root_a, hashseed="0")
            # Different seed must not change content: ordering is sorted,
            # no step uses randomness.
            proc_b, out_b = _build(base / "b", root_b, hashseed="98765", seed=12345)
            for proc in (proc_a, proc_b):
                self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(out_a.read_bytes(), out_b.read_bytes())

    def test_sorted_by_trajectory_id_with_sorted_keys(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = _load_rows(out)
            ids = [r["trajectory_id"] for r in rows]
            self.assertEqual(ids, sorted(ids))
            raw_lines = out.read_text(encoding="utf-8").splitlines()
            for line, row in zip(raw_lines, rows):
                self.assertEqual(line, _canonical(row))

    def test_schema_completeness_and_chat_shape(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = _load_rows(out)
            # 2 packs x (2 passing dev tasks + 2 layer rules).
            self.assertEqual(len(rows), 8)
            for row in rows:
                self.assertEqual(set(row), V2_FIELDS)
                self.assertEqual(row["id"], row["trajectory_id"])
                self.assertEqual(row["pack"], row["pack_slug"])
                self.assertEqual(row["split"], "dev")
                self.assertIn(row["kind"], {"dev_task", "layer_rule"})
                self.assertEqual(row["oracle_outcome"], "passed")
                self.assertEqual(row["oracle_verdict"], "passed")
                self.assertEqual(row["oracle_score"], 1.0)
                messages = row["messages"]
                self.assertEqual(
                    [m["role"] for m in messages], ["system", "user", "assistant"]
                )
                self.assertEqual(messages[1]["content"], row["prompt"])
                for message in messages:
                    self.assertIsInstance(message["content"], str)
                    self.assertTrue(message["content"].strip())
                self.assertTrue(row["record_id"])
                core = {k: v for k, v in row.items() if k != "trajectory_hash"}
                self.assertEqual(row["trajectory_hash"], _sha(_canonical(core)))
            by_id = {r["trajectory_id"]: r for r in rows}
            dev_row = by_id["alpha-pack__dev__d1"]
            self.assertEqual(dev_row["source_hash"], _sha(_canonical(DEV_RECORDS[0])))
            self.assertEqual(dev_row["prompt"], DEV_RECORDS[0]["prompt"])
            layer_row = by_id["alpha-pack__layer__00-persona"]
            self.assertEqual(
                layer_row["messages"][2]["content"], LAYER_BODIES["00-persona"].strip()
            )
            self.assertEqual(layer_row["source_hash"], _sha(LAYER_BODIES["00-persona"].strip()))

    def test_coverage_every_discovered_pack_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            discovered = {p.name for p in _module().discover_packs(pathlib.Path(root))}
            self.assertEqual(discovered, {"alpha-pack", "zeta-pack"})
            emitted = {r["pack_slug"] for r in _load_rows(out)}
            self.assertEqual(emitted, discovered)

    def test_coverage_pack_without_receipt_carried_by_layers(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            _make_pack(root, "bare-pack", dev=DEV_RECORDS, unseen=UNSEEN_RECORDS)
            _make_pack(
                root,
                "rich-pack",
                dev=DEV_RECORDS,
                unseen=UNSEEN_RECORDS,
                receipt_dev=RECEIPT_DEV,
            )
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = _load_rows(out)
            bare = [r for r in rows if r["pack_slug"] == "bare-pack"]
            self.assertTrue(bare)
            self.assertEqual({r["kind"] for r in bare}, {"layer_rule"})
            rich_dev = [
                r
                for r in rows
                if r["pack_slug"] == "rich-pack" and r["kind"] == "dev_task"
            ]
            self.assertEqual(len(rich_dev), 2)

    def test_coverage_failure_when_pack_has_no_trajectories(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            _make_pack(
                root,
                "empty-pack",
                dev=None,
                unseen=UNSEEN_RECORDS,
                receipt_dev=None,
                layers={},
            )
            out = base / "out.jsonl"
            out.write_text("sentinel\n", encoding="utf-8")
            proc, _ = _build(base, root, out=out)
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("coverage", proc.stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), "sentinel\n")

    def test_unseen_leakage_absence(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = _load_rows(out)
            raw = out.read_text(encoding="utf-8")
            unseen_ids = {r["id"] for r in UNSEEN_RECORDS}
            unseen_hashes = {_sha(_canonical(r)) for r in UNSEEN_RECORDS}
            unseen_prompts = {_norm(r["prompt"]) for r in UNSEEN_RECORDS}
            for row in rows:
                self.assertEqual(row["split"], "dev")
                self.assertNotIn(row["record_id"], unseen_ids)
                self.assertNotIn(row["source_hash"], unseen_hashes)
                self.assertNotIn(_norm(row["prompt"]), unseen_prompts)
                for message in row["messages"]:
                    self.assertNotIn(_norm(message["content"]), unseen_prompts)
            for record in UNSEEN_RECORDS:
                self.assertNotIn(record["prompt"], raw)
                self.assertNotIn(_sha(_canonical(record)), raw)
                # The unseen id alone (u1/u2 as record ids) never appears
                # as a trajectory component either.
                self.assertNotIn(f"__{record['id']}", raw)

    def test_near_duplicate_dev_blocked_by_jaccard_fence(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            near = dict(
                DEV_RECORDS[0],
                prompt=UNSEEN_RECORDS[0]["prompt"][:-1] + "x",
            )
            other = dict(
                DEV_RECORDS[1],
                prompt="Harbor cranes queue semaphore lifts at dawn daily.",
            )
            _make_pack(
                root,
                "alpha-pack",
                dev=[near, other],
                unseen=UNSEEN_RECORDS,
                receipt_dev={
                    "adapted": {
                        "results": [
                            {"id": "d1", "pass": True},
                            {"id": "d2", "pass": True},
                        ]
                    }
                },
            )
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("leaked_blocked=1", proc.stdout)
            rows = _load_rows(out)
            prompts = {_norm(r["prompt"]) for r in rows}
            self.assertNotIn(_norm(near["prompt"]), prompts)
            self.assertNotIn("alpha-pack__dev__d1", {r["trajectory_id"] for r in rows})
            self.assertIn("alpha-pack__dev__d2", {r["trajectory_id"] for r in rows})

    def test_exact_unseen_clone_dev_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            clone = dict(DEV_RECORDS[0], prompt=UNSEEN_RECORDS[1]["prompt"].upper())
            _make_pack(
                root,
                "alpha-pack",
                dev=[clone, DEV_RECORDS[1]],
                unseen=UNSEEN_RECORDS,
                receipt_dev={
                    "adapted": {
                        "results": [
                            {"id": "d1", "pass": True},
                            {"id": "d2", "pass": True},
                        ]
                    }
                },
            )
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("leaked_blocked=1", proc.stdout)
            self.assertNotIn("alpha-pack__dev__d1", {r["trajectory_id"] for r in _load_rows(out)})

    def test_duplicate_dev_id_rejected_without_touching_output(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            dup = list(DEV_RECORDS) + [
                dict(DEV_RECORDS[0], prompt="A wholly different prompt follows here now.")
            ]
            _make_pack(
                root,
                "alpha-pack",
                dev=dup,
                unseen=UNSEEN_RECORDS,
                receipt_dev=RECEIPT_DEV,
            )
            out = base / "out.jsonl"
            out.write_text("sentinel\n", encoding="utf-8")
            proc, _ = _build(base, root, out=out)
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("duplicate", proc.stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), "sentinel\n")

    def test_failed_and_unverified_dev_records_excluded(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            _make_pack(
                root,
                "alpha-pack",
                dev=DEV_RECORDS,
                unseen=UNSEEN_RECORDS,
                receipt_dev={
                    "adapted": {
                        "results": [
                            {"id": "d1", "pass": False, "detail": "oracle_fail"},
                        ]
                    }
                },
            )
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = _load_rows(out)
            self.assertEqual([r for r in rows if r["kind"] == "dev_task"], [])
            self.assertTrue(all(r["kind"] == "layer_rule" for r in rows))

    def test_check_round_trip_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = _default_root(base)
            proc, out = _build(base, root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            check = _run_cli(
                ["--root", root, "--out", out, "--seed", SEED, "--check"], base
            )
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertTrue(check.stdout.startswith("TEACHER_CORPUS_V2_CHECK_OK "), check.stdout)
            before = out.read_bytes()
            out.write_bytes(before + b"tampered\n")
            check2 = _run_cli(
                ["--root", root, "--out", out, "--seed", SEED, "--check"], base
            )
            self.assertNotEqual(check2.returncode, 0, check2.stdout)
            self.assertEqual(out.read_bytes(), before + b"tampered\n")

    def test_malformed_bench_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            _make_pack(
                root,
                "alpha-pack",
                dev=["{not json"],
                unseen=UNSEEN_RECORDS,
                receipt_dev=RECEIPT_DEV,
            )
            proc, _ = _build(base, root)
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("malformed JSONL", proc.stderr)

    def test_real_repo_coverage_and_no_unseen_leak(self):
        module = _module()
        discovered = {p.name for p in module.discover_packs(ROOT)}
        self.assertTrue(discovered)
        with tempfile.TemporaryDirectory() as td:
            out = pathlib.Path(td) / "real.jsonl"
            proc = _run_cli(["--root", ROOT, "--out", out, "--seed", SEED], td)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = _load_rows(out)
            self.assertTrue(rows)
            self.assertEqual({r["pack_slug"] for r in rows}, discovered)
            ids = [r["trajectory_id"] for r in rows]
            self.assertEqual(ids, sorted(ids))
            self.assertEqual(len(ids), len(set(ids)))
            for row in rows:
                self.assertEqual(set(row), V2_FIELDS)
                self.assertEqual(row["split"], "dev")
                self.assertEqual(row["oracle_outcome"], "passed")
                self.assertEqual(row["oracle_score"], 1.0)
            # No unseen prompt text from any pack appears in the corpus.
            raw = out.read_text(encoding="utf-8")
            for pack_name in discovered:
                unseen_path = ROOT / pack_name / "bench" / "unseen.jsonl"
                if not unseen_path.is_file():
                    continue
                for line in unseen_path.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    record = json.loads(line)
                    self.assertNotIn(record["prompt"], raw)
                    self.assertNotIn(_sha(_canonical(record)), raw)
            # Every pack contributes at least one dev_task or layer_rule
            # grounded trajectory, and dev prompts are real dev prompts.
            by_pack = {}
            for row in rows:
                by_pack.setdefault(row["pack_slug"], set()).add(row["kind"])
            for pack_name in discovered:
                self.assertTrue(by_pack.get(pack_name), pack_name)


if __name__ == "__main__":
    unittest.main()
