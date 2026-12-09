"""Property and boundary tests for evals/teacher_corpus_gate.py.

Hermetic, stdlib-only suite. Every fixture is a tempfile JSONL corpus
built here and hashed with the gate's own re-exported canonical helper
(the oracle grader helper), so a clean fixture is valid by construction
against the SiDoRA v2 teacher corpus schema (see
docs/TEACHER-CORPUS-SCHEMA-V2.md). Adversarial fixtures mutate exactly
one property at a time and re-hash unless the mutation is the hash
itself.

Covered properties:
  * valid minimal records and full 17-field v2 records pass all gates
  * deleting or nulling any required field is an explicit corrupt reject
  * duplicate ids, duplicate trajectory hashes and cross-split leakage
    are explicit gate failures on the named gate only where expected
  * wrong-typed fields, bad hash shapes and stale hashes are rejects
  * empty, blank, malformed, non-object and non-UTF-8 corpora exit 2
  * pass-rate boundary counts (0.9 exactly, 0.0 and 1.0 thresholds)
  * repeat gating is byte-stable (key order, hash seed, input order)
  * gate output never contains an absolute host path or an em dash
"""

import copy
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
SCRIPT = ROOT / "evals" / "teacher_corpus_gate.py"
EM_DASH = chr(0x2014)

REQUIRED_FIELDS = (
    "id",
    "pack",
    "split",
    "prompt",
    "oracle_outcome",
    "source_hash",
    "trajectory_hash",
)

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


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "teacher_corpus_gate_property_target", SCRIPT
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GATE = _load_module()


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def rehash(row):
    """Return a copy of row with a freshly recomputed trajectory_hash."""
    out = dict(row)
    out.pop("trajectory_hash", None)
    out["trajectory_hash"] = GATE.compute_trajectory_hash(out)
    return out


def make_minimal(row_id="t-001", pack="alpha-pack", split="dev",
                 prompt="Explain semaphore queues briefly.", passed=True,
                 source_text=None):
    """Smallest record the grader accepts: the 7 canonical fields."""
    row = {
        "id": row_id,
        "pack": pack,
        "split": split,
        "prompt": prompt,
        "oracle_outcome": passed,
        "source_hash": _sha(source_text if source_text is not None else "source:" + str(row_id)),
    }
    row["trajectory_hash"] = GATE.compute_trajectory_hash(row)
    return row


def make_v2(row_id="example-pack__dev__t-001", kind="dev_task",
            prompt="Add two numbers.", slug="example-pack"):
    """Full SiDoRA v2 trajectory record with exactly the 17 schema fields."""
    if kind == "layer_rule":
        record_id = "00-invariants"
        oracle_kind = "incoda_layer"
        oracle_detail = "layer_rule"
        assistant = "# Invariant: return only the artifact"
    else:
        record_id = "t-001"
        oracle_kind = "exact"
        oracle_detail = "passed"
        assistant = "Oracle kind: exact. Oracle verdict: passed (score 1.0, detail: passed)."
    system = (
        "You are Ember+InCoDa, an oracle-verified teacher for the "
        + slug
        + " pack in the mogos/incodas repository. Follow the pack layers "
        "exactly, satisfy the mechanical oracle, and return only the "
        "requested artifact."
    )
    row = {
        "id": row_id,
        "trajectory_id": row_id,
        "pack": slug,
        "pack_slug": slug,
        "split": "dev",
        "kind": kind,
        "record_id": record_id,
        "prompt": prompt,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": assistant},
        ],
        "oracle_kind": oracle_kind,
        "oracle_outcome": "passed",
        "oracle_verdict": "passed",
        "oracle_score": 1.0,
        "oracle_detail": oracle_detail,
        "source_hash": _sha("source:" + row_id),
        "pack_context_hash": _sha("pack-context:" + slug),
    }
    row["trajectory_hash"] = GATE.compute_trajectory_hash(row)
    return row


def make_rows(count, passes=None):
    """Deterministic distinct rows; first ``passes`` rows pass the oracle."""
    if passes is None:
        passes = count
    rows = []
    for i in range(count):
        rows.append(make_minimal(
            row_id="t-%04d" % i,
            prompt="Prompt number %d about topic %d." % (i, i),
            passed=i < passes,
        ))
    return rows


def write_jsonl(path, rows, *, sort_keys=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(
        json.dumps(r, ensure_ascii=False, sort_keys=sort_keys) + "\n" for r in rows
    )
    path.write_text(text, encoding="utf-8")
    return path


def run_cli(args, hashseed="0"):
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True, text=True, timeout=120,
        cwd=str(ROOT), env=env,
    )


class GatePropertyBase(unittest.TestCase):
    def gate(self, path, **kwargs):
        return GATE.evaluate_corpus([path], **kwargs)

    def render(self, report):
        return GATE.render_report(report)

    def assert_clean_output(self, text, *host_dirs):
        """No em dash and no absolute host path anywhere in gate output."""
        self.assertNotIn(EM_DASH, text)
        for host_dir in host_dirs:
            if host_dir:
                self.assertNotIn(str(host_dir), text)
        self.assertNotIn(str(ROOT), text)

    def assert_only_basename(self, report, name):
        self.assertEqual(report["inputs"], [name])
        for record in report["records"]:
            self.assertEqual(record["file"], name)
        for error in report["malformed_errors"] + report["determinism_errors"]:
            self.assertEqual(error["file"], name)


class ValidRecordPropertyTests(GatePropertyBase):
    def test_minimal_single_record_passes_all_gates(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "clean.jsonl", [make_minimal()])
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 0)
            self.assertTrue(report["ok"])
            self.assertEqual(report["counts"],
                             {"pass": 1, "fail": 0, "corrupt": 0, "total": 1})
            self.assertEqual(report["schema"], "mogos.teacher-corpus-gate/1")
            self.assertEqual(report["oracle_pass_rate"], 1.0)
            self.assertEqual(report["duplicate_ids"], [])
            self.assertEqual(report["malformed_errors"], [])
            for name, gate in report["gates"].items():
                self.assertTrue(gate["passed"], name)
            self.assert_clean_output(self.render(report), td)

    def test_full_v2_dev_task_record_passes(self):
        row = make_v2()
        self.assertEqual(set(row), V2_FIELDS)
        self.assertEqual(len(row), 17)
        self.assertEqual([m["role"] for m in row["messages"]],
                         ["system", "user", "assistant"])
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "v2.jsonl", [row])
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 0, self.render(report))
            self.assertEqual(report["counts"]["pass"], 1)

    def test_full_v2_layer_rule_record_passes(self):
        row = make_v2(row_id="example-pack__layer__00-invariants",
                      kind="layer_rule",
                      prompt="Apply the MOGOS example-pack specification cleanly.")
        self.assertEqual(set(row), V2_FIELDS)
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "v2.jsonl", [row])
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 0, self.render(report))
            self.assertTrue(report["ok"])

    def test_recognized_pass_outcome_spellings_all_pass(self):
        # Every spelling the grader normalizes to pass, re-hashed each time.
        for outcome in (True, 1, "pass", "passed", "PASS", " ok ", {"passed": True}):
            with self.subTest(outcome=repr(outcome)):
                row = rehash(make_minimal(passed=outcome))
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "o.jsonl", [row])
                    report = self.gate(path)
                    self.assertEqual(report["counts"]["pass"], 1)
                    self.assertEqual(report["exit_code"], 0)

    def test_recognized_fail_outcome_is_fail_not_corrupt(self):
        for outcome in (False, 0, "failed", "error"):
            with self.subTest(outcome=repr(outcome)):
                row = rehash(make_minimal(passed=outcome))
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "o.jsonl", [row])
                    report = self.gate(path)
                    self.assertEqual(report["counts"]["fail"], 1)
                    self.assertEqual(report["counts"]["corrupt"], 0)
                    self.assertTrue(report["gates"]["schema"]["passed"])

    def test_alias_identity_fields_still_pass(self):
        variants = []
        row = make_minimal()
        row["trajectory_id"] = row.pop("id")
        variants.append(("trajectory_id alias", row))
        row = make_minimal()
        row["pack_slug"] = row.pop("pack")
        variants.append(("pack_slug alias", row))
        row = make_minimal()
        row["oracle_verdict"] = row.pop("oracle_outcome")
        variants.append(("oracle_verdict alias", row))
        for label, variant in variants:
            with self.subTest(label=label):
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "alias.jsonl",
                                       [rehash(variant)])
                    report = self.gate(path)
                    self.assertEqual(report["exit_code"], 0, self.render(report))

    def test_extra_fields_allowed_and_participate_in_hash(self):
        row = rehash(dict(make_minimal(), extra_note="hello", rank=3))
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "extra.jsonl", [row])
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 0)
        # Changing the extra field without re-hashing breaks integrity.
        stale = dict(row, extra_note="tampered")
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "extra.jsonl", [stale])
            report = self.gate(path)
            self.assertEqual(report["counts"]["corrupt"], 1)
            self.assertIn("hash_mismatch", report["records"][0]["reasons"])

    def test_trajectory_hash_key_order_independent_and_field_sensitive(self):
        row = make_minimal()
        reordered = {k: row[k] for k in reversed(list(row))}
        self.assertEqual(GATE.compute_trajectory_hash(reordered),
                         row["trajectory_hash"])
        for field, value in (("prompt", "Completely different prompt."),
                             ("pack", "other-pack"),
                             ("oracle_outcome", False),
                             ("source_hash", _sha("other"))):
            with self.subTest(field=field):
                mutated = dict(row, **{field: value})
                self.assertNotEqual(GATE.compute_trajectory_hash(mutated),
                                    row["trajectory_hash"])

    def test_classify_record_does_not_mutate_row(self):
        row = make_v2()
        snapshot = copy.deepcopy(row)
        GATE.classify_record(row, line=1, filename="x.jsonl")
        self.assertEqual(row, snapshot)

    def test_split_case_and_whitespace_normalized(self):
        row = rehash(make_minimal(split=" DEV "))
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "s.jsonl", [row])
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 0, self.render(report))
            self.assertEqual(report["unknown_splits"], [])

    def test_unknown_split_is_explicit_schema_reject(self):
        row = rehash(make_minimal(split="staging-area"))
        good = make_minimal(row_id="t-good", prompt="A good distinct prompt.")
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "s.jsonl", [row, good])
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 1)
            self.assertEqual(report["malformed_errors"], [])
            self.assertFalse(report["gates"]["schema"]["passed"])
            self.assertEqual(report["unknown_splits"], ["staging-area"])
            self.assertEqual(report["gates"]["schema"]["unknown_splits"],
                             ["staging-area"])
            # Rejection is explicit and isolated: the good row still passes.
            self.assertEqual(report["counts"]["pass"], 2)

    def test_variable_corpus_sizes_all_pass_when_clean(self):
        for count in (1, 2, 3, 7, 16, 64, 120):
            with self.subTest(count=count):
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "n.jsonl",
                                       make_rows(count))
                    report = self.gate(path)
                    self.assertEqual(report["exit_code"], 0)
                    self.assertEqual(report["total_rows"], count)
                    self.assertEqual(report["counts"]["pass"], count)
                    self.assertEqual(report["duplicate_ids"], [])
                    self.assertEqual(report["duplicate_trajectory_hashes"], [])


class MissingFieldPropertyTests(GatePropertyBase):
    def test_each_missing_required_field_is_explicit_corrupt(self):
        for field in REQUIRED_FIELDS:
            with self.subTest(field=field):
                row = make_minimal()
                del row[field]
                if field != "trajectory_hash":
                    row = rehash(row)
                good = make_minimal(row_id="t-good",
                                    prompt="Distinct good prompt here.")
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "m.jsonl", [row, good])
                    report = self.gate(path)
                    # Schema rejects exit 1 (gate failure), never exit 2.
                    self.assertEqual(report["exit_code"], 1)
                    self.assertEqual(report["malformed_errors"], [])
                    self.assertFalse(report["gates"]["schema"]["passed"])
                    self.assertEqual(report["counts"]["corrupt"], 1)
                    self.assertEqual(report["counts"]["pass"], 1)
                    corrupt = [r for r in report["records"]
                               if r["verdict"] == "corrupt"]
                    self.assertEqual(len(corrupt), 1)
                    reasons = corrupt[0]["reasons"]
                    self.assertTrue(
                        any(r.startswith("missing_field") for r in reasons),
                        reasons)
                    if field != "trajectory_hash":
                        self.assertIn("missing_field:" + field, reasons)
                    self.assert_clean_output(self.render(report), td)

    def test_each_null_required_field_is_explicit_corrupt(self):
        for field in REQUIRED_FIELDS:
            with self.subTest(field=field):
                row = make_minimal()
                row[field] = None
                if field != "trajectory_hash":
                    row = rehash(row)
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "m.jsonl", [row])
                    report = self.gate(path)
                    self.assertEqual(report["exit_code"], 1)
                    self.assertEqual(report["counts"]["corrupt"], 1)
                    reasons = report["records"][0]["reasons"]
                    self.assertTrue(
                        any(r.startswith("missing_field") for r in reasons),
                        reasons)

    def test_empty_and_whitespace_string_fields_are_corrupt(self):
        cases = (
            ("prompt", "", "empty_prompt"),
            ("prompt", "   ", "empty_prompt"),
            ("id", "", "empty_field:id"),
            ("pack", "  ", "empty_field:pack"),
            ("split", "", "empty_field:split"),
            ("source_hash", "", "empty_field:source_hash"),
        )
        for field, value, expected in cases:
            with self.subTest(field=field, value=repr(value)):
                row = make_minimal()
                row[field] = value
                row = rehash(row)
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "e.jsonl", [row])
                    report = self.gate(path)
                    self.assertEqual(report["exit_code"], 1)
                    self.assertEqual(report["counts"]["corrupt"], 1)
                    self.assertIn(expected, report["records"][0]["reasons"])


class WrongTypePropertyTests(GatePropertyBase):
    def test_wrong_typed_fields_are_explicit_corrupt(self):
        cases = (
            ("id", 123, "invalid_type:id"),
            ("id", ["t-1"], "invalid_type:id"),
            ("id", True, "invalid_type:id"),
            ("pack", 42, "invalid_type:pack"),
            ("pack", {"slug": "x"}, "invalid_type:pack"),
            ("split", ["dev"], "invalid_type:split"),
            ("split", 0, "invalid_type:split"),
            ("prompt", 123, "invalid_type:prompt"),
            ("prompt", ["text"], "invalid_type:prompt"),
            ("prompt", {"text": "x"}, "invalid_type:prompt"),
            ("oracle_outcome", ["passed"], "invalid_type:oracle_outcome"),
            ("oracle_outcome", 1.5, "invalid_type:oracle_outcome"),
            ("source_hash", 123, "invalid_type:source_hash"),
            ("source_hash", ["abc"], "invalid_type:source_hash"),
        )
        for field, value, expected in cases:
            with self.subTest(field=field, value=repr(value)):
                row = make_minimal()
                row[field] = value
                row = rehash(row)
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "w.jsonl", [row])
                    report = self.gate(path)
                    self.assertEqual(report["exit_code"], 1)
                    self.assertEqual(report["malformed_errors"], [])
                    self.assertEqual(report["counts"]["corrupt"], 1)
                    self.assertIn(expected, report["records"][0]["reasons"])

    def test_unrecognized_oracle_outcome_is_corrupt(self):
        for value in ("maybe", "pending", 2, -1, {}, {"unknown": 1}):
            with self.subTest(value=repr(value)):
                row = rehash(make_minimal(passed=value))
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "w.jsonl", [row])
                    report = self.gate(path)
                    self.assertEqual(report["exit_code"], 1)
                    self.assertEqual(report["counts"]["corrupt"], 1)
                    self.assertIn("unrecognized_oracle_outcome",
                                  report["records"][0]["reasons"])

    def test_wrong_typed_trajectory_hash_is_corrupt(self):
        for value in (123, ["abc"], True):
            with self.subTest(value=repr(value)):
                row = make_minimal()
                row["trajectory_hash"] = value
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "w.jsonl", [row])
                    report = self.gate(path)
                    self.assertEqual(report["exit_code"], 1)
                    self.assertEqual(report["counts"]["corrupt"], 1)
                    self.assertIn("invalid_type:trajectory_hash",
                                  report["records"][0]["reasons"])
                    self.assertFalse(report["gates"]["determinism"]["passed"])

    def test_bad_source_hash_shapes_fail_determinism_gate(self):
        good_hash = _sha("seed")
        bad_values = (
            good_hash.upper(),
            good_hash[:63],
            good_hash + "a",
            "g" * 64,
            "not-a-hash",
            "",
            123,
        )
        for value in bad_values:
            with self.subTest(value=repr(value)):
                row = make_minimal()
                row["source_hash"] = value
                row = rehash(row)
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "h.jsonl", [row])
                    report = self.gate(path)
                    self.assertEqual(report["exit_code"], 1)
                    self.assertFalse(report["gates"]["determinism"]["passed"])
                    errors = [e for e in report["determinism_errors"]
                              if e["field"] == "source_hash"]
                    self.assertEqual(len(errors), 1)
                    self.assertEqual(errors[0]["code"],
                                     "invalid_determinism_field")
                    self.assertEqual(errors[0]["id"], "t-001")

    def test_bad_trajectory_hash_shapes_fail_schema_and_determinism(self):
        row = make_minimal()
        bad_values = (
            row["trajectory_hash"].upper(),
            row["trajectory_hash"][:63],
            "z" * 64,
            "short",
        )
        for value in bad_values:
            with self.subTest(value=value[:12] + "..."):
                bad = dict(row, trajectory_hash=value)
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "h.jsonl", [bad])
                    report = self.gate(path)
                    self.assertEqual(report["exit_code"], 1)
                    self.assertEqual(report["counts"]["corrupt"], 1)
                    self.assertFalse(report["gates"]["schema"]["passed"])
                    self.assertFalse(report["gates"]["determinism"]["passed"])

    def test_stale_trajectory_hash_after_tamper_is_hash_mismatch(self):
        row = make_minimal()
        row["prompt"] = "Tampered after hashing."
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "h.jsonl", [row])
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 1)
            self.assertEqual(report["counts"]["corrupt"], 1)
            self.assertIn("hash_mismatch", report["records"][0]["reasons"])
            codes = [e["code"] for e in report["determinism_errors"]]
            self.assertIn("hash_mismatch", codes)

    def test_zero_hash_is_wellformed_but_mismatched(self):
        row = dict(make_minimal(), trajectory_hash="0" * 64)
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "h.jsonl", [row])
            report = self.gate(path)
            self.assertEqual(report["counts"]["corrupt"], 1)
            self.assertIn("hash_mismatch", report["records"][0]["reasons"])
            self.assertNotIn("invalid_hash_format:trajectory_hash",
                             report["records"][0]["reasons"])


class DuplicateAndLeakagePropertyTests(GatePropertyBase):
    def test_duplicate_id_same_split_fails_duplicate_gate_only(self):
        rows = [
            make_minimal(row_id="t-dup", prompt="First dup prompt here."),
            make_minimal(row_id="t-dup", prompt="Second dup prompt here."),
            make_minimal(row_id="t-ok", prompt="An unrelated fine prompt."),
        ]
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "d.jsonl", rows)
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 1)
            self.assertEqual(report["duplicate_ids"], ["t-dup"])
            self.assertFalse(report["gates"]["duplicate_ids"]["passed"])
            self.assertTrue(report["gates"]["schema"]["passed"])
            self.assertTrue(report["gates"]["leakage"]["passed"])
            self.assertTrue(report["gates"]["determinism"]["passed"])

    def test_triplicate_id_listed_once(self):
        rows = [make_minimal(row_id="t-dup",
                             prompt="Dup prompt variant %d." % i)
                for i in range(3)]
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "d.jsonl", rows)
            report = self.gate(path)
            self.assertEqual(report["duplicate_ids"], ["t-dup"])
            self.assertEqual(report["total_rows"], 3)

    def test_multiple_duplicate_ids_sorted(self):
        rows = [
            make_minimal(row_id="b-dup", prompt="B prompt one here."),
            make_minimal(row_id="a-dup", prompt="A prompt one here."),
            make_minimal(row_id="b-dup", prompt="B prompt two here."),
            make_minimal(row_id="a-dup", prompt="A prompt two here."),
        ]
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "d.jsonl", rows)
            report = self.gate(path)
            self.assertEqual(report["duplicate_ids"], ["a-dup", "b-dup"])

    def test_duplicate_id_via_alias_detected(self):
        first = make_minimal(row_id="t-alias", prompt="Alias prompt one.")
        second = make_minimal(row_id="t-alias", prompt="Alias prompt two here.")
        second["trajectory_id"] = second.pop("id")
        second = rehash(second)
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "d.jsonl", [first, second])
            report = self.gate(path)
            self.assertEqual(report["duplicate_ids"], ["t-alias"])
            self.assertFalse(report["gates"]["duplicate_ids"]["passed"])

    def test_case_distinct_ids_are_not_duplicates(self):
        rows = [
            make_minimal(row_id="T-001", prompt="Uppercase id prompt."),
            make_minimal(row_id="t-001", prompt="Lowercase id prompt."),
        ]
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "d.jsonl", rows)
            report = self.gate(path)
            self.assertEqual(report["duplicate_ids"], [])
            self.assertEqual(report["exit_code"], 0)

    def test_identical_rows_duplicate_hash_and_id(self):
        row = make_minimal()
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "d.jsonl", [row, dict(row)])
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 1)
            self.assertEqual(report["duplicate_ids"], ["t-001"])
            self.assertEqual(report["duplicate_trajectory_hashes"],
                             [row["trajectory_hash"]])
            self.assertFalse(report["gates"]["determinism"]["passed"])

    def test_same_id_across_dev_and_unseen_is_leakage(self):
        rows = [
            make_minimal(row_id="t-x", split="dev", prompt="Dev prompt here."),
            make_minimal(row_id="t-x", split="unseen",
                         prompt="Unseen prompt here."),
        ]
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "l.jsonl", rows)
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 1)
            self.assertFalse(report["gates"]["leakage"]["passed"])
            self.assertFalse(report["gates"]["dev_unseen_leakage"]["passed"])
            self.assertIn("t-x", report["cross_split_leakage"]["ids"])
            kinds = {e["kind"] for e in report["cross_split_leakage"]["entries"]}
            self.assertIn("id", kinds)

    def test_normalized_prompt_leakage_dev_unseen(self):
        rows = [
            make_minimal(row_id="t-1", split="dev",
                         prompt="Identical prompt reused."),
            make_minimal(row_id="t-2", split="unseen",
                         prompt="  identical   PROMPT reused. "),
        ]
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "l.jsonl", rows)
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 1)
            self.assertIn(GATE.prompt_hash(rows[0]["prompt"]),
                          report["cross_split_leakage"]["prompt_hashes"])
            self.assertGreaterEqual(report["dev_unseen_leakage"]["count"], 1)
            self.assertTrue(report["gates"]["schema"]["passed"])
            self.assertTrue(report["gates"]["duplicate_ids"]["passed"])

    def test_same_prompt_same_split_is_not_leakage(self):
        rows = [
            make_minimal(row_id="t-1", split="dev", prompt="Repeated dev prompt."),
            make_minimal(row_id="t-2", split="dev", prompt="Repeated dev prompt."),
        ]
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "l.jsonl", rows)
            report = self.gate(path)
            self.assertEqual(report["cross_split_leakage"]["count"], 0)
            self.assertEqual(report["exit_code"], 0)

    def test_shared_source_hash_across_splits_is_leakage(self):
        shared = _sha("shared source")
        rows = [
            make_minimal(row_id="t-1", split="dev", prompt="Unique prompt one.",
                         source_text="shared source"),
            make_minimal(row_id="t-2", split="train", prompt="Unique prompt two.",
                         source_text="shared source"),
        ]
        self.assertEqual(rows[0]["source_hash"], shared)
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "l.jsonl", rows)
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 1)
            self.assertIn(shared, report["cross_split_leakage"]["source_hashes"])
            # dev/train overlap is leakage but not the dev/unseen subset.
            self.assertEqual(report["dev_unseen_leakage"]["count"], 0)
            self.assertTrue(report["gates"]["dev_unseen_leakage"]["passed"])


class EmptyMalformedBoundaryTests(GatePropertyBase):
    def test_empty_file_is_explicit_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "empty.jsonl"
            path.write_text("", encoding="utf-8")
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 2)
            self.assertFalse(report["ok"])
            self.assertEqual(report["total_rows"], 0)
            self.assertEqual(report["oracle_pass_rate"], 0.0)
            codes = [e["code"] for e in report["malformed_errors"]]
            self.assertEqual(codes, ["empty_corpus"])
            self.assertFalse(report["gates"]["oracle_pass_rate"]["passed"])
            self.assert_clean_output(self.render(report), td)

    def test_blank_lines_only_is_empty_corpus(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "blank.jsonl"
            path.write_text("\n\n   \n\t\n", encoding="utf-8")
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 2)
            self.assertIn("empty_corpus",
                          [e["code"] for e in report["malformed_errors"]])

    def test_no_input_paths_is_empty_corpus_exit_2(self):
        report = GATE.evaluate_corpus([])
        self.assertEqual(report["exit_code"], 2)
        self.assertEqual(report["inputs"], [])
        self.assertIn("empty_corpus",
                      [e["code"] for e in report["malformed_errors"]])

    def test_missing_file_is_explicit_exit_2_without_host_path(self):
        with tempfile.TemporaryDirectory() as td:
            missing = pathlib.Path(td) / "nope.jsonl"
            report = self.gate(missing)
            self.assertEqual(report["exit_code"], 2)
            self.assertEqual(
                [e["code"] for e in report["malformed_errors"]],
                ["unreadable_input"])
            self.assertEqual(report["malformed_errors"][0]["file"], "nope.jsonl")
            self.assert_clean_output(self.render(report), td)

    def test_non_object_lines_are_malformed_exit_2(self):
        for line in ("[]", "[1, 2]", "42", "3.14", '"a string"', "null", "true"):
            with self.subTest(line=line):
                with tempfile.TemporaryDirectory() as td:
                    path = pathlib.Path(td) / "bad.jsonl"
                    path.write_text(line + "\n", encoding="utf-8")
                    report = self.gate(path)
                    self.assertEqual(report["exit_code"], 2)
                    self.assertEqual(report["total_rows"], 0)
                    self.assertEqual(
                        [e["code"] for e in report["malformed_errors"]],
                        ["malformed_jsonl"])

    def test_malformed_line_alongside_good_row_exits_2_counts_good(self):
        good = make_minimal()
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "mix.jsonl"
            path.write_text(
                json.dumps(good, sort_keys=True) + "\n{not json\n",
                encoding="utf-8")
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 2)
            self.assertEqual(report["total_rows"], 1)
            self.assertEqual(report["counts"]["pass"], 1)
            errors = report["malformed_errors"]
            self.assertEqual(len(errors), 1)
            self.assertEqual(errors[0]["line"], 2)
            self.assert_clean_output(self.render(report), td)

    def test_invalid_utf8_is_explicit_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "bytes.jsonl"
            path.write_bytes(b"\xff\xfe not utf8 \x80\n")
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 2)
            self.assertIn("invalid_utf8",
                          [e["code"] for e in report["malformed_errors"]])
            self.assert_clean_output(self.render(report), td)

    def test_blank_lines_skipped_and_line_numbers_preserved(self):
        row = make_minimal()
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "lines.jsonl"
            path.write_text(
                "\n\n" + json.dumps(row, sort_keys=True) + "\n\n",
                encoding="utf-8")
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 0)
            self.assertEqual(report["records"][0]["line"], 3)

    def test_missing_trailing_newline_still_parses(self):
        row = make_minimal()
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "nonl.jsonl"
            path.write_text(json.dumps(row, sort_keys=True), encoding="utf-8")
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 0)
            self.assertEqual(report["total_rows"], 1)

    def test_min_pass_rate_out_of_range_raises_value_error(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "c.jsonl", [make_minimal()])
            for bad in (-1.0, -0.001, 1.001, 2.0, float("nan"), float("inf")):
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        GATE.evaluate_corpus([path], min_pass_rate=bad)
            for good in (0.0, 0.5, 1.0):
                with self.subTest(good=good):
                    report = GATE.evaluate_corpus([path], min_pass_rate=good)
                    self.assertEqual(report["min_pass_rate"], good)


class PassRateBoundaryTests(GatePropertyBase):
    def test_exactly_default_threshold_passes(self):
        # 9 of 10 passing is exactly DEFAULT_MIN_PASS_RATE (0.9).
        self.assertEqual(GATE.DEFAULT_MIN_PASS_RATE, 0.9)
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "b.jsonl",
                               make_rows(10, passes=9))
            report = self.gate(path)
            self.assertEqual(report["oracle_pass_rate"], 0.9)
            self.assertTrue(report["gates"]["oracle_pass_rate"]["passed"])
            self.assertEqual(report["exit_code"], 0)

    def test_just_below_default_threshold_fails(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "b.jsonl",
                               make_rows(10, passes=8))
            report = self.gate(path)
            self.assertEqual(report["oracle_pass_rate"], 0.8)
            self.assertFalse(report["gates"]["oracle_pass_rate"]["passed"])
            self.assertEqual(report["exit_code"], 1)
            self.assertTrue(report["gates"]["schema"]["passed"])

    def test_boundary_thresholds_zero_and_one(self):
        failing = make_rows(4, passes=0)
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "b.jsonl", failing)
            relaxed = GATE.evaluate_corpus([path], min_pass_rate=0.0)
            self.assertEqual(relaxed["oracle_pass_rate"], 0.0)
            self.assertTrue(relaxed["gates"]["oracle_pass_rate"]["passed"])
            self.assertEqual(relaxed["exit_code"], 0)
            strict = GATE.evaluate_corpus([path], min_pass_rate=1.0)
            self.assertFalse(strict["gates"]["oracle_pass_rate"]["passed"])
            self.assertEqual(strict["exit_code"], 1)

    def test_single_row_boundaries(self):
        cases = ((make_minimal(passed=True), 1.0, 0),
                 (make_minimal(passed=False), 0.0, 1))
        for row, rate, exit_code in cases:
            with self.subTest(rate=rate):
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "one.jsonl", [row])
                    report = self.gate(path)
                    self.assertEqual(report["oracle_pass_rate"], rate)
                    self.assertEqual(report["exit_code"], exit_code)

    def test_pass_rate_arithmetic_property(self):
        combos = ((1, 1), (2, 1), (3, 1), (3, 2), (7, 3), (10, 9), (10, 0),
                  (16, 15), (16, 16))
        for total, passes in combos:
            with self.subTest(total=total, passes=passes):
                with tempfile.TemporaryDirectory() as td:
                    path = write_jsonl(pathlib.Path(td) / "b.jsonl",
                                       make_rows(total, passes=passes))
                    report = GATE.evaluate_corpus(
                        [path], min_pass_rate=0.0)
                    self.assertEqual(report["oracle_pass_rate"],
                                     round(passes / total, 6))
                    self.assertEqual(
                        report["gates"]["oracle_pass_rate"]["passed_rows"],
                        passes)
                    self.assertEqual(
                        report["gates"]["oracle_pass_rate"]["total_rows"],
                        total)

    def test_custom_threshold_flips_only_pass_rate_gate(self):
        rows = make_rows(2, passes=1)
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "half.jsonl", rows)
            strict = self.gate(path)
            self.assertEqual(strict["exit_code"], 1)
            relaxed = GATE.evaluate_corpus([path], min_pass_rate=0.5)
            self.assertEqual(relaxed["exit_code"], 0)
            self.assertEqual(relaxed["min_pass_rate"], 0.5)
            for name, gate in relaxed["gates"].items():
                self.assertTrue(gate["passed"], name)


class ByteStabilityPropertyTests(GatePropertyBase):
    def test_repeat_in_process_gating_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "c.jsonl", make_rows(12))
            renders = [self.render(self.gate(path)).encode("utf-8")
                       for _ in range(3)]
            self.assertEqual(renders[0], renders[1])
            self.assertEqual(renders[1], renders[2])
            self.assertTrue(renders[0].endswith(b"\n"))
            self.assertNotIn(b"\r", renders[0])

    def test_repeat_gating_of_failing_corpus_is_byte_identical(self):
        rows = [
            make_minimal(row_id="t-dup", prompt="First failing prompt."),
            make_minimal(row_id="t-dup", split="unseen",
                         prompt="First failing prompt."),
        ]
        rows[1]["trajectory_hash"] = "0" * 64
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "f.jsonl", rows)
            first = self.render(self.gate(path))
            second = self.render(self.gate(path))
            self.assertEqual(first, second)
            report = json.loads(first)
            self.assertEqual(report["exit_code"], 1)

    def test_json_key_order_in_input_lines_does_not_change_report(self):
        rows = make_rows(5)
        with tempfile.TemporaryDirectory() as td:
            sorted_path = write_jsonl(pathlib.Path(td) / "sorted.jsonl", rows,
                                      sort_keys=True)
            unsorted_path = write_jsonl(pathlib.Path(td) / "sorted.jsonl", rows,
                                        sort_keys=False)
            # Same filename in both runs: basenames match by construction.
            unsorted_path = write_jsonl(
                pathlib.Path(td) / "sorted.jsonl",
                [{k: r[k] for k in reversed(list(r))} for r in rows],
                sort_keys=False)
            self.assertEqual(self.render(self.gate(sorted_path)),
                             self.render(self.gate(unsorted_path)))

    def test_input_argument_order_does_not_change_clean_report(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            path_a = write_jsonl(base / "a.jsonl", make_rows(3))
            rows_b = [make_minimal(row_id="u-%d" % i, split="unseen",
                                   prompt="Unseen prompt %d here." % i)
                      for i in range(3)]
            path_b = write_jsonl(base / "b.jsonl", rows_b)
            forward = GATE.render_report(GATE.evaluate_corpus([path_a, path_b]))
            reverse = GATE.render_report(GATE.evaluate_corpus([path_b, path_a]))
            self.assertEqual(forward, reverse)
            report = json.loads(forward)
            self.assertEqual(report["inputs"], ["a.jsonl", "b.jsonl"])
            self.assertEqual(report["exit_code"], 0)

    def test_cli_repeat_runs_byte_identical_across_hash_seeds(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "clean.jsonl", make_rows(6))
            first = run_cli(["--input", path], hashseed="0")
            second = run_cli(["--input", path], hashseed="98765")
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(first.stdout, second.stdout)
            self.assert_clean_output(first.stdout, td)

    def test_cli_matches_in_process_render(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "clean.jsonl", make_rows(4))
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, self.render(self.gate(path)))

    def test_render_round_trips_through_json(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "c.jsonl", make_rows(3))
            report = self.gate(path)
            self.assertEqual(json.loads(self.render(report)), report)


class NoHostPathOrEmDashPropertyTests(GatePropertyBase):
    def test_nested_input_path_never_leaks(self):
        with tempfile.TemporaryDirectory() as td:
            deep = pathlib.Path(td) / "sub" / "deeper" / "corpus.jsonl"
            write_jsonl(deep, make_rows(3))
            report = self.gate(deep)
            self.assertEqual(report["exit_code"], 0)
            self.assert_only_basename(report, "corpus.jsonl")
            self.assert_clean_output(self.render(report), td,
                                     str(pathlib.Path(td) / "sub"))

    def test_every_failure_mode_output_is_clean(self):
        scenarios = []
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            scenarios.append(write_jsonl(base / "clean.jsonl", make_rows(2)))
            dup = make_rows(2)
            dup[1] = make_minimal(row_id=dup[0]["id"],
                                  prompt="A different dup prompt.")
            scenarios.append(write_jsonl(base / "dup.jsonl", dup))
            bad = make_minimal()
            bad["prompt"] = 123
            scenarios.append(write_jsonl(base / "bad.jsonl", [rehash(bad)]))
            missing_field = make_minimal()
            del missing_field["pack"]
            scenarios.append(write_jsonl(base / "miss.jsonl",
                                         [rehash(missing_field)]))
            empty = base / "empty.jsonl"
            empty.write_text("", encoding="utf-8")
            scenarios.append(empty)
            scenarios.append(base / "absent.jsonl")
            for path in scenarios:
                with self.subTest(name=path.name):
                    report = self.gate(path)
                    text = self.render(report)
                    self.assert_clean_output(text, td)
                    for record in report["records"]:
                        self.assertEqual(record["file"], path.name)
                    for error in (report["malformed_errors"]
                                  + report["determinism_errors"]):
                        # The synthetic empty_corpus error carries file "".
                        expected_file = ("" if error["code"] == "empty_corpus"
                                         else path.name)
                        self.assertEqual(error["file"], expected_file)

    def test_prompt_containing_host_path_is_not_echoed(self):
        with tempfile.TemporaryDirectory() as td:
            sneaky = make_minimal(
                prompt="Read the file at %s inside the corpus now." % td)
            path = write_jsonl(pathlib.Path(td) / "sneaky.jsonl", [sneaky])
            report = self.gate(path)
            self.assertEqual(report["exit_code"], 0)
            text = self.render(report)
            self.assertNotIn(str(td), text)
            self.assertNotIn("sneaky.jsonl" + str(td), text)
            self.assert_clean_output(text, td)

    def test_cli_outputs_are_clean_for_pass_and_reject(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            good = write_jsonl(base / "good.jsonl", make_rows(2))
            proc_good = run_cli(["--input", good])
            self.assertEqual(proc_good.returncode, 0, proc_good.stderr)
            self.assert_clean_output(proc_good.stdout, td)
            proc_bad = run_cli(["--input", base / "missing.jsonl"])
            self.assertEqual(proc_bad.returncode, 2)
            self.assert_clean_output(proc_bad.stdout, td)


class CliExplicitRejectTests(GatePropertyBase):
    def test_cli_without_input_is_rejected(self):
        proc = run_cli([])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--input", proc.stderr)

    def test_cli_out_of_range_min_pass_rate_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = write_jsonl(pathlib.Path(td) / "c.jsonl", make_rows(1))
            for bad in ("-0.1", "1.5", "2"):
                with self.subTest(bad=bad):
                    proc = run_cli(["--input", path, "--min-pass-rate", bad])
                    self.assertEqual(proc.returncode, 2)
                    self.assertIn("min-pass-rate", proc.stderr)
                    self.assert_clean_output(proc.stderr, td)

    def test_cli_empty_corpus_report_on_stdout_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "empty.jsonl"
            path.write_text("", encoding="utf-8")
            proc = run_cli(["--input", path])
            self.assertEqual(proc.returncode, 2)
            report = json.loads(proc.stdout)
            self.assertEqual(report["exit_code"], 2)
            self.assertIn("empty_corpus",
                          [e["code"] for e in report["malformed_errors"]])
            self.assert_clean_output(proc.stdout, td)

    def test_cli_report_file_matches_stdout_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            path = write_jsonl(base / "c.jsonl", make_rows(3))
            out = base / "report.json"
            proc = run_cli(["--input", path, "--report", out])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, "")
            self.assertEqual(out.read_text(encoding="utf-8"),
                             self.render(self.gate(path)))
            self.assert_clean_output(out.read_text(encoding="utf-8"), td)


if __name__ == "__main__":
    unittest.main()
