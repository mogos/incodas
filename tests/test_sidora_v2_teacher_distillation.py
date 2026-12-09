"""Hermetic SiDoRA v2 teacher-distillation corpus gate tests.

Fixtures are synthetic 17-field v2 trajectory rows (see
docs/TEACHER-CORPUS-SCHEMA-V2.md) written to tempfile JSONL files and
gated through evals/teacher_corpus_gate.py, both via its API and CLI.
No network, no repository corpus reads, no writes outside temp dirs.

Covered contracts:
- a schema-valid v2 corpus (dev_task and layer_rule kinds) passes;
- removing any grader-required field (including its aliases) fails
  the schema gate instead of passing silently;
- duplicate record ids fail the duplicate_ids gate;
- the empty corpus boundary is a deterministic exit 2;
- train/eval and dev/unseen overlap by normalized prompt or by
  source_hash is rejected as cross-split leakage;
- repeated gated runs under a fixed PYTHONHASHSEED produce
  byte-identical reports with identical verdicts and ordering;
- error output never contains absolute host paths or U+2014.
"""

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
SCRIPT = ROOT / "evals" / "teacher_corpus_gate.py"
EM_DASH = chr(0x2014)
FIXED_SEED = 42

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

# Grader-required fields and every alias spelling the grader accepts
# for them. A missing-field fixture must strip the whole alias group,
# or the alias silently satisfies the requirement.
REQUIRED_ALIAS_GROUPS = {
    "id": ("id", "trajectory_id", "record_id", "task_id"),
    "pack": ("pack", "pack_slug", "slug"),
    "split": ("split",),
    "prompt": ("prompt",),
    "oracle_outcome": ("oracle_outcome", "oracle_result", "oracle_verdict"),
    "source_hash": ("source_hash",),
    "trajectory_hash": ("trajectory_hash",),
}

LAYER_BODIES = {
    "00-invariants": "# Invariant: return only the artifact.\n",
    "01-rules": "# Rules\n\n- Keep ferry timetables deterministic.\n",
}


def _load_module():
    spec = importlib.util.spec_from_file_location("teacher_corpus_gate_v2distill", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GATE = _load_module()


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _pack_context_hash(pack):
    pairs = [
        [stem, _sha_text(LAYER_BODIES[stem].strip())]
        for stem in sorted(LAYER_BODIES)
    ]
    return _sha_text(_canonical(pairs))


def _system(pack):
    return (
        "You are Ember+InCoDa, an oracle-verified teacher for the "
        + pack
        + " pack in the mogos/incodas repository. Follow the pack layers "
        "exactly, satisfy the mechanical oracle, and return only the "
        "requested artifact."
    )


def make_dev_row(row_id, pack, split, prompt, record_id=None):
    record_id = record_id or row_id
    bench = {
        "id": record_id,
        "prompt": prompt,
        "oracle_kind": "exact",
        "oracle_spec": {"expected": "3"},
    }
    assistant = (
        "Oracle kind: exact. Oracle verdict: passed (score 1.0, detail: passed).\n"
        "Satisfy this mechanical oracle spec exactly:\n"
        + _canonical(bench["oracle_spec"])
        + "\n3"
    )
    row = {
        "id": row_id,
        "trajectory_id": row_id,
        "pack": pack,
        "pack_slug": pack,
        "split": split,
        "kind": "dev_task",
        "record_id": record_id,
        "prompt": prompt,
        "messages": [
            {"role": "system", "content": _system(pack)},
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": assistant},
        ],
        "oracle_kind": "exact",
        "oracle_outcome": "passed",
        "oracle_verdict": "passed",
        "oracle_score": 1.0,
        "oracle_detail": "passed",
        "source_hash": _sha_text(_canonical(bench)),
        "pack_context_hash": _pack_context_hash(pack),
    }
    row["trajectory_hash"] = GATE.compute_trajectory_hash(row)
    return row


def make_layer_row(pack, stem):
    body = LAYER_BODIES[stem].strip()
    row_id = pack + "__layer__" + stem
    prompt = (
        "Apply the MOGOS " + pack + " specification (" + stem + ") cleanly "
        "and state its non-negotiable engineering invariants: " + body
    )
    row = {
        "id": row_id,
        "trajectory_id": row_id,
        "pack": pack,
        "pack_slug": pack,
        "split": "dev",
        "kind": "layer_rule",
        "record_id": stem,
        "prompt": prompt,
        "messages": [
            {"role": "system", "content": _system(pack)},
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": body},
        ],
        "oracle_kind": "incoda_layer",
        "oracle_outcome": "passed",
        "oracle_verdict": "passed",
        "oracle_score": 1.0,
        "oracle_detail": "layer_rule",
        "source_hash": _sha_text(body),
        "pack_context_hash": _pack_context_hash(pack),
    }
    row["trajectory_hash"] = GATE.compute_trajectory_hash(row)
    return row


def valid_v2_rows():
    return [
        make_dev_row(
            "ferry-pack__dev__f-001",
            "ferry-pack",
            "dev",
            "List the crimson ferry departures in timetable order.",
            record_id="f-001",
        ),
        make_layer_row("ferry-pack", "00-invariants"),
        make_dev_row(
            "harbor-pack__dev__h-001",
            "harbor-pack",
            "dev",
            "Explain how harbor cranes queue lifts without deadlock.",
            record_id="h-001",
        ),
    ]


def rehash(row):
    row = dict(row)
    row.pop("trajectory_hash", None)
    row["trajectory_hash"] = GATE.compute_trajectory_hash(row)
    return row


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(_canonical(r) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")
    return path


def run_cli(args):
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = str(FIXED_SEED)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(ROOT),
        env=env,
    )


class SidoraV2TeacherDistillationTests(unittest.TestCase):
    def assert_clean(self, text, *host_paths):
        self.assertNotIn(EM_DASH, text)
        self.assertNotIn(str(ROOT), text)
        for host_path in host_paths:
            if host_path:
                self.assertNotIn(str(host_path), text)
                self.assertNotIn(str(pathlib.Path(host_path).parent), text)

    def test_schema_valid_v2_corpus_passes_gate(self):
        rows = valid_v2_rows()
        for row in rows:
            self.assertEqual(set(row), V2_FIELDS)
            self.assertEqual(
                [m["role"] for m in row["messages"]],
                ["system", "user", "assistant"],
            )
            self.assertEqual(row["messages"][1]["content"], row["prompt"])
            self.assertEqual(row["id"], row["trajectory_id"])
            self.assertEqual(row["oracle_outcome"], "passed")
            self.assertEqual(
                row["trajectory_hash"], GATE.compute_trajectory_hash(row)
            )
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "teacher_corpus_v2.jsonl", rows)
            proc = run_cli(["--input", path])
            self.assert_clean(proc.stdout + proc.stderr, td)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stderr, "")
            report = json.loads(proc.stdout)
            self.assertTrue(report["ok"])
            self.assertEqual(report["exit_code"], 0)
            self.assertEqual(report["schema"], "mogos.teacher-corpus-gate/1")
            self.assertEqual(report["total_rows"], 3)
            self.assertEqual(
                report["counts"], {"pass": 3, "fail": 0, "corrupt": 0, "total": 3}
            )
            self.assertEqual(report["oracle_pass_rate"], 1.0)
            self.assertEqual(report["inputs"], ["teacher_corpus_v2.jsonl"])
            for name, gate in report["gates"].items():
                self.assertTrue(gate["passed"], name)

    def test_missing_each_required_field_fails_schema_gate(self):
        base_row = valid_v2_rows()[0]
        with tempfile.TemporaryDirectory() as td:
            for field, aliases in REQUIRED_ALIAS_GROUPS.items():
                with self.subTest(missing=field):
                    row = dict(base_row)
                    for alias in aliases:
                        row.pop(alias, None)
                    if field != "trajectory_hash":
                        # Rehash so only the missing field is wrong;
                        # the failure cannot be a stale-hash artifact.
                        row = rehash(row)
                    path = write_jsonl(pathlib.Path(td) / "missing.jsonl", [row])
                    report = GATE.evaluate_corpus([str(path)])
                    rendered = GATE.render_report(report)
                    self.assert_clean(rendered, td)
                    self.assertFalse(report["ok"])
                    self.assertEqual(report["exit_code"], 1)
                    self.assertFalse(report["gates"]["schema"]["passed"])
                    self.assertGreaterEqual(report["counts"]["corrupt"], 1)
                    self.assertEqual(report["counts"]["pass"], 0)

    def test_empty_prompt_and_unknown_split_fail_schema_gate(self):
        with tempfile.TemporaryDirectory() as td:
            empty_prompt = dict(valid_v2_rows()[0])
            empty_prompt["prompt"] = "   "
            empty_prompt["messages"] = [
                {"role": "system", "content": "sys"},
                {"role": "user", "content": "   "},
                {"role": "assistant", "content": "ans"},
            ]
            empty_prompt = rehash(empty_prompt)
            path = write_jsonl(pathlib.Path(td) / "empty_prompt.jsonl", [empty_prompt])
            report = GATE.evaluate_corpus([str(path)])
            self.assert_clean(GATE.render_report(report), td)
            self.assertEqual(report["exit_code"], 1)
            self.assertFalse(report["gates"]["schema"]["passed"])
            self.assertGreaterEqual(report["counts"]["corrupt"], 1)

            bad_split = dict(valid_v2_rows()[0])
            bad_split["split"] = "staging"
            bad_split = rehash(bad_split)
            path2 = write_jsonl(pathlib.Path(td) / "bad_split.jsonl", [bad_split])
            report2 = GATE.evaluate_corpus([str(path2)])
            self.assert_clean(GATE.render_report(report2), td)
            self.assertEqual(report2["exit_code"], 1)
            self.assertEqual(report2["unknown_splits"], ["staging"])
            self.assertFalse(report2["gates"]["schema"]["passed"])

    def test_duplicate_record_ids_fail_gate(self):
        rows = [
            make_dev_row(
                "ferry-pack__dev__f-dup",
                "ferry-pack",
                "dev",
                "First prompt about crimson ferry timetables.",
                record_id="f-dup",
            ),
            make_dev_row(
                "ferry-pack__dev__f-dup",
                "ferry-pack",
                "dev",
                "Second prompt about violet ferry timetables.",
                record_id="f-dup",
            ),
            make_dev_row(
                "ferry-pack__dev__f-002",
                "ferry-pack",
                "dev",
                "Third prompt about amber ferry timetables.",
                record_id="f-002",
            ),
        ]
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "dup.jsonl", rows)
            proc = run_cli(["--input", path])
            self.assert_clean(proc.stdout + proc.stderr, td)
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertEqual(report["duplicate_ids"], ["ferry-pack__dev__f-dup"])
            self.assertFalse(report["gates"]["duplicate_ids"]["passed"])
            self.assertEqual(report["cross_split_leakage"]["count"], 0)
            self.assertTrue(report["gates"]["schema"]["passed"])

    def test_empty_corpus_boundary_is_deterministic_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            for name, content in (("empty.jsonl", ""), ("blank.jsonl", "\n  \n\n")):
                with self.subTest(file=name):
                    path = pathlib.Path(td) / name
                    path.write_text(content, encoding="utf-8")
                    outputs = []
                    for _ in range(2):
                        proc = run_cli(["--input", path])
                        self.assert_clean(proc.stdout + proc.stderr, td)
                        self.assertEqual(proc.returncode, 2, proc.stderr)
                        outputs.append(proc.stdout)
                    self.assertEqual(outputs[0], outputs[1])
                    report = json.loads(outputs[0])
                    self.assertFalse(report["ok"])
                    self.assertEqual(report["exit_code"], 2)
                    self.assertEqual(report["total_rows"], 0)
                    self.assertEqual(report["oracle_pass_rate"], 0.0)
                    codes = [e["code"] for e in report["malformed_errors"]]
                    self.assertIn("empty_corpus", codes)

    def test_dev_unseen_prompt_overlap_is_rejected(self):
        rows = [
            make_dev_row(
                "ferry-pack__dev__f-010",
                "ferry-pack",
                "dev",
                "List the crimson ferry departures in timetable order.",
                record_id="f-010",
            ),
            make_dev_row(
                "ferry-pack__unseen__u-010",
                "ferry-pack",
                "unseen",
                "  list   the CRIMSON ferry departures in timetable order. ",
                record_id="u-010",
            ),
        ]
        # The unseen row differs only by case/whitespace after
        # normalization, so this is overlap, not a distinct task.
        rows[1]["prompt"] = "list the crimson ferry departures in timetable order."
        rows[1] = rehash(rows[1])
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "overlap.jsonl", rows)
            report = GATE.evaluate_corpus([str(path)])
            self.assert_clean(GATE.render_report(report), td)
            self.assertFalse(report["ok"])
            self.assertEqual(report["exit_code"], 1)
            self.assertFalse(report["gates"]["leakage"]["passed"])
            self.assertFalse(report["gates"]["dev_unseen_leakage"]["passed"])
            self.assertGreaterEqual(report["dev_unseen_leakage"]["count"], 1)
            self.assertIn(
                GATE.prompt_hash(rows[0]["prompt"]),
                report["cross_split_leakage"]["prompt_hashes"],
            )

    def test_train_eval_source_hash_overlap_is_rejected(self):
        shared_source = _sha_text("shared bench record for overlap test")
        train_row = make_dev_row(
            "ferry-pack__train__f-020",
            "ferry-pack",
            "train",
            "Describe the morning ferry manifest checks.",
            record_id="f-020",
        )
        train_row["split"] = "train"
        train_row["source_hash"] = shared_source
        train_row = rehash(train_row)
        eval_row = make_dev_row(
            "ferry-pack__unseen__u-020",
            "ferry-pack",
            "unseen",
            "Summarize the evening ferry manifest checks.",
            record_id="u-020",
        )
        eval_row["source_hash"] = shared_source
        eval_row = rehash(eval_row)
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "train_eval.jsonl", [train_row, eval_row])
            proc = run_cli(["--input", path])
            self.assert_clean(proc.stdout + proc.stderr, td)
            self.assertEqual(proc.returncode, 1, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertFalse(report["ok"])
            self.assertFalse(report["gates"]["leakage"]["passed"])
            self.assertIn(
                shared_source, report["cross_split_leakage"]["source_hashes"]
            )
            kinds = {e["kind"] for e in report["cross_split_leakage"]["entries"]}
            self.assertEqual(kinds, {"source_hash"})

    def test_tampered_and_duplicated_trajectory_hashes_fail(self):
        with tempfile.TemporaryDirectory() as td:
            tampered = dict(valid_v2_rows()[0])
            tampered["trajectory_hash"] = "0" * 64
            path = write_jsonl(pathlib.Path(td) / "tampered.jsonl", [tampered])
            report = GATE.evaluate_corpus([str(path)])
            self.assert_clean(GATE.render_report(report), td)
            self.assertEqual(report["exit_code"], 1)
            self.assertFalse(report["gates"]["determinism"]["passed"])
            self.assertIn(
                "hash_mismatch",
                [e["code"] for e in report["determinism_errors"]],
            )

            first, second = valid_v2_rows()[:2]
            second = dict(second)
            # Force a repeated trajectory hash while keeping ids and
            # prompts distinct, so only the determinism gate trips.
            second["trajectory_hash"] = first["trajectory_hash"]
            path2 = write_jsonl(pathlib.Path(td) / "duphash.jsonl", [first, second])
            report2 = GATE.evaluate_corpus([str(path2)])
            self.assert_clean(GATE.render_report(report2), td)
            self.assertEqual(report2["exit_code"], 1)
            self.assertEqual(
                report2["duplicate_trajectory_hashes"], [first["trajectory_hash"]]
            )
            self.assertFalse(report2["gates"]["determinism"]["passed"])

    def test_repeated_gated_runs_fixed_seed_identical(self):
        rows = valid_v2_rows()
        # Deterministic shuffle under the fixed seed: input order is
        # scrambled the same way every run, verdicts must not drift.
        shuffled = list(rows)
        random.Random(FIXED_SEED).shuffle(shuffled)
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "seeded.jsonl", shuffled)
            first = run_cli(["--input", path])
            second = run_cli(["--input", path])
            self.assert_clean(first.stdout + first.stderr, td)
            self.assert_clean(second.stdout + second.stderr, td)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(first.stdout, second.stdout)
            report_a = json.loads(first.stdout)
            report_b = json.loads(second.stdout)
            self.assertEqual(report_a, report_b)
            ids_a = [r["id"] for r in report_a["records"]]
            ids_b = [r["id"] for r in report_b["records"]]
            self.assertEqual(ids_a, ids_b)
            self.assertEqual(ids_a, [r["trajectory_id"] for r in shuffled])
            self.assertEqual(
                [r["verdict"] for r in report_a["records"]], ["pass"] * len(rows)
            )
            api_a = GATE.render_report(GATE.evaluate_corpus([str(path)]))
            api_b = GATE.render_report(GATE.evaluate_corpus([str(path)]))
            self.assertEqual(api_a, api_b)
            self.assertEqual(api_a, first.stdout)

    def test_error_outputs_have_no_host_paths_or_em_dashes(self):
        with tempfile.TemporaryDirectory() as td:
            missing = pathlib.Path(td) / "definitely_absent.jsonl"
            proc = run_cli(["--input", missing])
            self.assert_clean(proc.stdout + proc.stderr, td)
            self.assertEqual(proc.returncode, 2, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report["inputs"], ["definitely_absent.jsonl"])
            codes = [e["code"] for e in report["malformed_errors"]]
            self.assertIn("unreadable_input", codes)
            for entry in report["malformed_errors"]:
                self.assertEqual(entry["file"], "definitely_absent.jsonl")

            broken = pathlib.Path(td) / "broken.jsonl"
            broken.write_text("{not json\n", encoding="utf-8")
            proc2 = run_cli(["--input", broken])
            self.assert_clean(proc2.stdout + proc2.stderr, td)
            self.assertEqual(proc2.returncode, 2, proc2.stderr)
            report2 = json.loads(proc2.stdout)
            self.assertIn(
                "malformed_jsonl",
                [e["code"] for e in report2["malformed_errors"]],
            )


if __name__ == "__main__":
    unittest.main()
