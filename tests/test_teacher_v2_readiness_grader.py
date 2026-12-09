"""Tests for evals/teacher_v2_readiness_grader.py.

Synthetic hermetic fixtures only: gate reports, dataset cards, e2e
receipts and corpus rows are built here in temp directories, mirroring
the real schemas of teacher_corpus_gate, build_teacher_dataset_card
and teacher_e2e_receipt. Covers each verdict (ready / revise /
reject), tampered hash rejection, count and leakage recomputation,
and byte-identical repeated grading.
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
SCRIPT = ROOT / "evals" / "teacher_v2_readiness_grader.py"


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GRADER = _load_module("teacher_v2_readiness_grader", SCRIPT)


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _traj_hash(row):
    payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
    return _sha_text(_canonical(payload))


def make_row(row_id, pack, split, prompt, passed=True):
    row = {
        "id": row_id,
        "pack": pack,
        "split": split,
        "prompt": prompt,
        "oracle_outcome": passed,
        "source_hash": _sha_text("source:" + row_id),
    }
    row["trajectory_hash"] = _traj_hash(row)
    return row


def clean_rows():
    return [
        make_row("t-001", "alpha-pack", "dev", "Explain semaphore queues briefly."),
        make_row("t-002", "alpha-pack", "dev", "Describe lunar irrigation cycles."),
        make_row("t-003", "zeta-pack", "train", "Summarize violet harbor lantern signals."),
    ]


def canonical_corpus_sha(rows):
    def identity(row):
        return row.get("trajectory_id") or row.get("id") or ""

    ordered = sorted((dict(r) for r in rows), key=lambda r: (identity(r), _canonical(r)))
    data = "".join(_canonical(r) + "\n" for r in ordered).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def make_card(rows, corpus_file="teacher_corpus_v2.jsonl", sha=None, total=None):
    per_pack = {}
    per_split = {}
    for row in rows:
        per_pack[row["pack"]] = per_pack.get(row["pack"], 0) + 1
        per_split[row["split"]] = per_split.get(row["split"], 0) + 1
    return {
        "schema_version": "mogos.teacher-dataset-card/1",
        "corpus_file": corpus_file,
        "corpus_sha256": sha if sha is not None else canonical_corpus_sha(rows),
        "total_records": len(rows) if total is None else total,
        "per_pack": {k: per_pack[k] for k in sorted(per_pack)},
        "per_split": {k: per_split[k] for k in sorted(per_split)},
        "teacher_incoda_slugs": sorted(per_pack),
        "excluded_unseen_ids": [],
        "excluded_unseen_count": 0,
        "manifest": None,
        "receipt": None,
    }


def make_gate(rows, *, ok=True, exit_code=0, pass_rate=1.0, corrupt=0,
              leakage_count=0, dup_ids=None, gates=None):
    total = len(rows)
    passed = sum(1 for r in rows if r.get("oracle_outcome") is True)
    if corrupt == 0 and ok:
        passed = total
    default_gates = {
        "schema": {"passed": corrupt == 0, "corrupt_rows": corrupt, "unknown_splits": []},
        "oracle_pass_rate": {"passed": pass_rate >= 0.9, "pass_rate": pass_rate,
                             "min_pass_rate": 0.9, "passed_rows": passed, "total_rows": total},
        "duplicate_ids": {"passed": not dup_ids, "duplicate_ids": list(dup_ids or [])},
        "determinism": {"passed": True, "errors": [], "duplicate_trajectory_hashes": []},
        "leakage": {"passed": leakage_count == 0, "count": leakage_count,
                    "entries": [] if leakage_count == 0 else [{"kind": "prompt_hash", "key": "x", "splits": ["dev", "unseen"]}]},
        "dev_unseen_leakage": {"passed": leakage_count == 0, "count": leakage_count, "entries": []},
    }
    if gates:
        default_gates.update(gates)
    return {
        "schema": "mogos.teacher-corpus-gate/1",
        "ok": ok,
        "exit_code": exit_code,
        "inputs": ["teacher_corpus_v2.jsonl"],
        "counts": {"pass": passed, "fail": total - passed - corrupt, "corrupt": corrupt, "total": total},
        "total_rows": total,
        "oracle_pass_rate": pass_rate,
        "min_pass_rate": 0.9,
        "duplicate_ids": list(dup_ids or []),
        "duplicate_trajectory_hashes": [],
        "unknown_splits": [],
        "malformed_errors": [],
        "determinism_errors": [],
        "cross_split_leakage": {"count": leakage_count, "ids": [], "prompt_hashes": [], "source_hashes": [], "entries": []},
        "dev_unseen_leakage": {"count": leakage_count, "entries": []},
        "gates": default_gates,
        "records": [],
    }


def make_e2e(rows, card=None, *, ok=True, verdict="pass", tamper=False):
    sha = canonical_corpus_sha(rows) if card is None else card["corpus_sha256"]
    receipt = {
        "schema": "mogos.teacher-e2e-receipt/1",
        "corpus_file": "teacher_corpus_v2.jsonl",
        "corpus_sha256": sha,
        "ok": ok,
        "verdict": verdict,
        "exit_code": 0 if ok else 1,
        "stages": [],
    }
    digest = _sha_text(_canonical(receipt))
    receipt["receipt_hash"] = ("0" * 64) if tamper else digest
    return receipt


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    return path


def run_cli(args, hashseed="0"):
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = str(hashseed)
    return subprocess.run(
        [sys.executable, str(SCRIPT)] + [str(a) for a in args],
        capture_output=True, text=True, timeout=60, cwd=str(ROOT), env=env,
    )


class PureGradingTests(unittest.TestCase):
    def test_ready_when_gate_card_and_e2e_agree(self):
        rows = clean_rows()
        card = make_card(rows)
        result = GRADER.grade_readiness(make_gate(rows), card, make_e2e(rows, card), corpus_rows=rows)
        self.assertEqual(result["verdict"], "ready")
        self.assertTrue(result["ok"])
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["schema"], "mogos.teacher-v2-readiness/1")
        self.assertEqual(result["counts"]["card_total_records"], 3)
        self.assertEqual(result["card"]["corpus_sha256"], card["corpus_sha256"])
        self.assertTrue(GRADER.verify_receipt(result))
        self.assertEqual(result["receipt_hash"], result["content_hash"])
        self.assertTrue(all(result["checks"].values()), result["checks"])

    def test_revise_when_e2e_missing(self):
        rows = clean_rows()
        result = GRADER.grade_readiness(make_gate(rows), make_card(rows), None, corpus_rows=rows)
        self.assertEqual(result["verdict"], "revise")
        self.assertEqual(result["exit_code"], 1)
        self.assertIn("missing_e2e_receipt", result["reason_codes"])
        self.assertFalse(result["ok"])

    def test_revise_low_pass_rate_boundary_both_sides(self):
        rows = clean_rows()
        card = make_card(rows)
        e2e = make_e2e(rows, card)
        at = GRADER.grade_readiness(make_gate(rows, pass_rate=0.9), card, e2e, corpus_rows=rows)
        self.assertEqual(at["verdict"], "ready", at["reasons"])
        below_gate = make_gate(rows, ok=False, exit_code=1, pass_rate=0.899999)
        below_gate["gates"]["oracle_pass_rate"]["passed"] = False
        below = GRADER.grade_readiness(below_gate, card, e2e, corpus_rows=rows)
        self.assertEqual(below["verdict"], "revise")
        self.assertIn("low_pass_rate", below["reason_codes"])
        self.assertNotIn("corrupt_rows_present", below["reason_codes"])

    def test_reject_leakage_and_duplicates_and_corrupt(self):
        rows = clean_rows()
        card = make_card(rows)
        gate = make_gate(rows, ok=False, exit_code=1, corrupt=1, leakage_count=2, dup_ids=["t-001"])
        result = GRADER.grade_readiness(gate, card, make_e2e(rows, card))
        self.assertEqual(result["verdict"], "reject")
        self.assertEqual(result["exit_code"], 2)
        for code in ("leakage_detected", "duplicate_ids_detected", "corrupt_rows_present"):
            self.assertIn(code, result["reason_codes"])
        self.assertEqual(result["reasons"], sorted(result["reasons"]))
        self.assertEqual(result["duplicates"]["ids"], ["t-001"])

    def test_reject_tampered_card_hash_and_tampered_e2e(self):
        rows = clean_rows()
        good_card = make_card(rows)
        bad_card = make_card(rows, sha="f" * 64)
        result = GRADER.grade_readiness(make_gate(rows), bad_card, make_e2e(rows, good_card), corpus_rows=rows)
        self.assertEqual(result["verdict"], "reject")
        self.assertIn("corpus_hash_mismatch", result["reason_codes"])
        gate = make_gate(rows)
        card = make_card(rows)
        tampered = GRADER.grade_readiness(gate, card, make_e2e(rows, card, tamper=True))
        self.assertEqual(tampered["verdict"], "reject")
        self.assertIn("tampered_e2e_receipt", tampered["reason_codes"])
        failed_e2e = GRADER.grade_readiness(gate, card, make_e2e(rows, card, ok=False, verdict="fail"))
        self.assertIn("e2e_receipt_failed", failed_e2e["reason_codes"])

    def test_reject_count_mismatch_and_missing_or_malformed(self):
        rows = clean_rows()
        card = make_card(rows, total=99)
        card["per_pack"]["alpha-pack"] = 99
        result = GRADER.grade_readiness(make_gate(rows), card, make_e2e(rows, make_card(rows)))
        self.assertEqual(result["verdict"], "reject")
        self.assertIn("card_count_mismatch", result["reason_codes"])
        missing = GRADER.grade_readiness(None, None)
        self.assertEqual(missing["verdict"], "reject")
        self.assertIn("missing_gate_report", missing["reason_codes"])
        self.assertIn("missing_dataset_card", missing["reason_codes"])
        malformed = GRADER.grade_readiness("nope", 123, 4.5)
        self.assertEqual(malformed["verdict"], "reject")
        self.assertIn("malformed_gate_report", malformed["reason_codes"])
        self.assertIn("malformed_dataset_card", malformed["reason_codes"])
        self.assertIn("malformed_e2e_receipt", malformed["reason_codes"])

    def test_corpus_leakage_recomputed_despite_clean_gate(self):
        rows = [
            make_row("t-101", "alpha-pack", "dev", "Identical prompt reused across splits."),
            make_row("t-102", "alpha-pack", "unseen", "identical   prompt reused across splits."),
            make_row("t-103", "alpha-pack", "dev", "A distinct prompt about harbor cranes."),
        ]
        result = GRADER.grade_readiness(make_gate(rows), make_card(rows), make_e2e(rows), corpus_rows=rows)
        self.assertEqual(result["verdict"], "reject")
        self.assertIn("leakage_detected", result["reason_codes"])
        self.assertEqual(len(result["leakage"]["prompt_hashes"]), 1)

    def test_inputs_not_mutated_and_receipt_tamper_detected(self):
        rows = clean_rows()
        gate, card, e2e = make_gate(rows), make_card(rows), make_e2e(rows)
        frozen = copy.deepcopy((gate, card, e2e, rows))
        result = GRADER.grade_readiness(gate, card, e2e, corpus_rows=rows)
        self.assertEqual((gate, card, e2e, rows), frozen)
        tampered = copy.deepcopy(result)
        tampered["verdict"] = "ready" if result["verdict"] != "ready" else "reject"
        self.assertFalse(GRADER.verify_receipt(tampered))
        self.assertTrue(GRADER.verify_receipt(result))

    def test_byte_identical_repeated_pure_grading(self):
        rows = clean_rows()
        args = (make_gate(rows), make_card(rows), make_e2e(rows))
        first = GRADER.render_receipt(GRADER.grade_readiness(*args, corpus_rows=rows))
        second = GRADER.render_receipt(GRADER.grade_readiness(*copy.deepcopy(args), corpus_rows=copy.deepcopy(rows)))
        self.assertEqual(first, second)
        self.assertEqual(json.loads(first)["receipt_hash"], json.loads(second)["receipt_hash"])


class CliTests(unittest.TestCase):
    def _fixture_dir(self, base):
        rows = clean_rows()
        card = make_card(rows)
        gate_p = write_json(base / "gate.json", make_gate(rows))
        card_p = write_json(base / "card.json", card)
        e2e_p = write_json(base / "e2e.json", make_e2e(rows, card))
        corpus_p = write_jsonl(base / "teacher_corpus_v2.jsonl", rows)
        return rows, gate_p, card_p, e2e_p, corpus_p

    def test_help_lists_options(self):
        proc = run_cli(["--help"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for option in ("--gate", "--card", "--e2e-receipt", "--corpus", "--out", "--min-pass-rate"):
            self.assertIn(option, proc.stdout)

    def test_cli_ready_stdout_and_out_file(self):
        with tempfile.TemporaryDirectory() as td:
            _rows, gate_p, card_p, e2e_p, corpus_p = self._fixture_dir(pathlib.Path(td))
            proc = run_cli(["--gate", gate_p, "--card", card_p, "--e2e-receipt", e2e_p, "--corpus", corpus_p])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            receipt = json.loads(proc.stdout)
            self.assertEqual(receipt["verdict"], "ready")
            self.assertEqual(receipt["inputs"]["gate_file"], "gate.json")
            self.assertNotIn(td, proc.stdout)
            out = pathlib.Path(td) / "readiness.json"
            proc2 = run_cli(["--gate", gate_p, "--dataset-card", card_p, "--e2e-receipt", e2e_p,
                             "--corpus", corpus_p, "--out", out])
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), proc.stdout)

    def test_cli_byte_identical_across_dirs_and_hashseed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            outputs = []
            for label, seed in (("a", "0"), ("b", "98765")):
                _rows, gate_p, card_p, e2e_p, corpus_p = self._fixture_dir(base / label)
                proc = run_cli(["--gate", gate_p, "--card", card_p, "--e2e-receipt", e2e_p,
                                "--corpus", corpus_p], hashseed=seed)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                outputs.append(proc.stdout.encode("utf-8"))
            self.assertEqual(outputs[0], outputs[1])

    def test_cli_missing_and_malformed_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            proc = run_cli(["--gate", base / "nope.json", "--card", base / "gone.json"])
            self.assertEqual(proc.returncode, 2, proc.stderr)
            receipt = json.loads(proc.stdout)
            self.assertEqual(receipt["verdict"], "reject")
            self.assertIn("missing_gate_report", receipt["reason_codes"])
            self.assertIn("missing_dataset_card", receipt["reason_codes"])
            self.assertTrue(GRADER.verify_receipt(receipt))
            bad = base / "bad.json"
            bad.write_text("{ not json", encoding="utf-8")
            proc2 = run_cli(["--gate", bad, "--card", bad])
            self.assertEqual(proc2.returncode, 2, proc2.stderr)
            receipt2 = json.loads(proc2.stdout)
            self.assertIn("malformed_gate_report", receipt2["reason_codes"])
            self.assertIn("malformed_dataset_card", receipt2["reason_codes"])
            self.assertNotIn(td, proc2.stdout)

    def test_cli_tampered_card_file_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            rows, gate_p, card_p, e2e_p, corpus_p = self._fixture_dir(base)
            card = json.loads(card_p.read_text(encoding="utf-8"))
            card["corpus_sha256"] = "0" * 64
            write_json(card_p, card)
            proc = run_cli(["--gate", gate_p, "--card", card_p, "--e2e-receipt", e2e_p, "--corpus", corpus_p])
            self.assertEqual(proc.returncode, 2, proc.stderr)
            receipt = json.loads(proc.stdout)
            self.assertEqual(receipt["verdict"], "reject")
            self.assertIn("corpus_hash_mismatch", receipt["reason_codes"])


ORACLE_SCRIPT = ROOT / "evals" / "teacher_oracle_grader.py"
ORACLE = _load_module("teacher_oracle_grader_for_readiness", ORACLE_SCRIPT)


def _gate_at_rate(rows, rate, threshold):
    """Clean gate whose recorded pass rate sits at ``rate`` (6dp rounding)."""
    rounded = round(float(rate), 6)
    gate = make_gate(rows, ok=True, exit_code=0, pass_rate=rounded)
    gate["gates"]["oracle_pass_rate"]["passed"] = rounded >= threshold
    gate["gates"]["oracle_pass_rate"]["pass_rate"] = rounded
    return gate


def _seeded_rows(n, label="seed"):
    rows = []
    for i in range(n):
        rows.append(make_row(
            "s-%s-%03d" % (label, i),
            "alpha-pack" if i % 2 == 0 else "zeta-pack",
            "dev" if i % 2 == 0 else "train",
            "Seeded %s prompt %d about a distinct topic." % (label, i),
        ))
    return rows


def _verdict_rank(verdict):
    return {"reject": 0, "revise": 1, "ready": 2}[verdict]


class BoundaryAndMonotonicityTests(unittest.TestCase):
    def test_pass_rate_exact_threshold_and_one_micro_below(self):
        rows = clean_rows()
        card = make_card(rows)
        e2e = make_e2e(rows, card)
        cases = [(0.9, 0.9, 0.899999), (0.95, 0.95, 0.949999),
                 (0.5, 0.5, 0.499999), (1.0, 1.0, 0.999999), (0.0, 0.0, None)]
        for threshold, at, below in cases:
            with self.subTest(threshold=threshold):
                ready = GRADER.grade_readiness(
                    _gate_at_rate(rows, at, threshold), card, e2e,
                    corpus_rows=rows, min_pass_rate=threshold)
                self.assertEqual(ready["verdict"], "ready", ready["reason_codes"])
                self.assertEqual(ready["exit_code"], 0)
                self.assertEqual(ready["gate"]["oracle_pass_rate"], round(at, 6))
                if below is not None:
                    low = GRADER.grade_readiness(
                        _gate_at_rate(rows, below, threshold), card, e2e,
                        corpus_rows=rows, min_pass_rate=threshold)
                    self.assertEqual(low["verdict"], "revise", low["reason_codes"])
                    self.assertEqual(low["exit_code"], 1)
                    self.assertIn("low_pass_rate", low["reason_codes"])
                    self.assertNotIn("empty_corpus", low["reason_codes"])

    def test_pass_rate_clearly_above_and_clearly_below_default(self):
        rows = clean_rows()
        card = make_card(rows)
        e2e = make_e2e(rows, card)
        above = GRADER.grade_readiness(_gate_at_rate(rows, 1.0, 0.9), card, e2e, corpus_rows=rows)
        self.assertEqual((above["verdict"], above["exit_code"]), ("ready", 0))
        floor = GRADER.grade_readiness(_gate_at_rate(rows, 0.0, 0.9), card, e2e, corpus_rows=rows)
        self.assertEqual((floor["verdict"], floor["exit_code"]), ("revise", 1))
        self.assertIn("low_pass_rate", floor["reason_codes"])

    def test_monotonicity_pass_rate_improvement_never_worsens_verdict(self):
        rows = clean_rows()
        card = make_card(rows)
        e2e = make_e2e(rows, card)
        ranks = []
        for rate in (0.0, 0.25, 0.499999, 0.5, 0.75, 0.899999, 0.9, 0.99, 1.0):
            gate = _gate_at_rate(rows, rate, 0.9)
            frozen = copy.deepcopy((gate, card, e2e, rows))
            result = GRADER.grade_readiness(gate, card, e2e, corpus_rows=rows)
            self.assertEqual((gate, card, e2e, rows), frozen)
            ranks.append(_verdict_rank(result["verdict"]))
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(ranks[0], 1)  # revise at floor, never reject for rate alone
        self.assertEqual(ranks[-1], 2)

    def test_min_records_boundary_exact_below_and_above(self):
        for n in (1, 2, 3, 4, 5):
            rows = _seeded_rows(n, label="n%d" % n)
            card = make_card(rows)
            result = GRADER.grade_readiness(
                make_gate(rows), card, make_e2e(rows, card),
                corpus_rows=rows, min_records=3)
            with self.subTest(n=n):
                if n < 3:
                    self.assertEqual(result["verdict"], "revise")
                    self.assertIn("small_corpus", result["reason_codes"])
                else:
                    self.assertEqual(result["verdict"], "ready", result["reason_codes"])
        rows = _seeded_rows(1, label="tiny")
        card = make_card(rows)
        zero_min = GRADER.grade_readiness(
            make_gate(rows), card, make_e2e(rows, card), corpus_rows=rows, min_records=0)
        self.assertEqual(zero_min["verdict"], "ready")

    def test_empty_inputs_fail_closed_never_ready(self):
        missing = GRADER.grade_readiness(None, None, None)
        self.assertEqual(missing["verdict"], "reject")
        for code in ("missing_gate_report", "missing_dataset_card"):
            self.assertIn(code, missing["reason_codes"])
        self.assertIn("missing_e2e_receipt", missing["reasons"])
        hollow = GRADER.grade_readiness({}, {}, {})
        self.assertEqual(hollow["verdict"], "reject")
        for code in ("malformed_gate_report", "malformed_dataset_card", "malformed_e2e_receipt"):
            self.assertIn(code, hollow["reason_codes"])
        empty_rows = []
        empty_card = make_card(empty_rows)
        empty = GRADER.grade_readiness(
            make_gate(empty_rows, pass_rate=1.0), empty_card, make_e2e(empty_rows, empty_card),
            corpus_rows=empty_rows, min_records=0)
        self.assertEqual(empty["verdict"], "reject")
        self.assertIn("empty_corpus", empty["reason_codes"])
        rows = clean_rows()
        card = make_card(rows)
        no_rows = GRADER.grade_readiness(make_gate(rows), card, make_e2e(rows, card), corpus_rows=[])
        self.assertEqual(no_rows["verdict"], "reject")
        self.assertIn("empty_corpus", no_rows["reason_codes"])

    def test_malformed_inputs_fail_closed_with_sorted_reasons(self):
        rows = clean_rows()
        card = make_card(rows)
        e2e = make_e2e(rows, card)
        for bad in ("nope", 123, 4.5, [1, 2], True):
            with self.subTest(bad=repr(bad)):
                result = GRADER.grade_readiness(bad, bad, bad, corpus_rows=bad)
                self.assertEqual(result["verdict"], "reject")
                self.assertEqual(result["reasons"], sorted(set(result["reasons"])))
                self.assertTrue(GRADER.verify_receipt(result))
        for bad_corpus in ("nope", 123, [1, 2], [{"id": "x-1"}]):
            with self.subTest(corpus=repr(bad_corpus)):
                result = GRADER.grade_readiness(make_gate(rows), card, e2e, corpus_rows=bad_corpus)
                self.assertEqual(result["verdict"], "reject")
                self.assertIn("malformed_corpus", result["reason_codes"])

    def test_invalid_threshold_parameters_raise_valueerror(self):
        rows = clean_rows()
        card = make_card(rows)
        e2e = make_e2e(rows, card)
        for kwargs in ({"min_pass_rate": -1e-9}, {"min_pass_rate": 1.000001},
                       {"min_pass_rate": True}, {"min_pass_rate": "0.9"},
                       {"min_pass_rate": None}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaisesRegex(ValueError, "min_pass_rate"):
                    GRADER.grade_readiness(make_gate(rows), card, e2e, **kwargs)
        for kwargs in ({"min_records": -1}, {"min_records": 1.5},
                       {"min_records": True}, {"min_records": "3"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaisesRegex(ValueError, "min_records"):
                    GRADER.grade_readiness(make_gate(rows), card, e2e, **kwargs)
        ok = GRADER.grade_readiness(make_gate(rows), card, e2e, corpus_rows=rows,
                                    min_pass_rate=1.0, min_records=0)
        self.assertEqual(ok["verdict"], "ready")

    def test_absolute_host_paths_stripped_and_no_emdash_in_receipts(self):
        rows = clean_rows()
        gate = make_gate(rows)
        gate["inputs"] = ["/abs/host/secret/teacher_corpus_v2.jsonl", r"C:\host\secret\other.jsonl"]
        card = make_card(rows, corpus_file="/home/alice/private/teacher_corpus_v2.jsonl")
        e2e = make_e2e(rows, card)
        e2e["corpus_file"] = "/srv/secret/teacher_corpus_v2.jsonl"
        e2e.pop("receipt_hash")
        e2e["receipt_hash"] = _sha_text(_canonical(e2e))
        result = GRADER.grade_readiness(gate, card, e2e, corpus_rows=rows)
        self.assertEqual(result["verdict"], "ready", result["reason_codes"])
        rendered = GRADER.render_receipt(result)
        self.assertNotIn("\u2014", rendered)
        self.assertNotIn("/abs/host", rendered)
        self.assertNotIn(r"C:\host", rendered)
        self.assertNotIn("alice", rendered)
        self.assertNotIn(str(ROOT), rendered)
        self.assertEqual(result["card"]["corpus_file"], "teacher_corpus_v2.jsonl")
        self.assertIn("teacher_corpus_v2.jsonl", result["gate"]["inputs"])
        for path_value in result["gate"]["inputs"]:
            self.assertNotIn("/", path_value)
            self.assertNotIn("\\", path_value)
        # Revise and reject receipts obey the same hygiene.
        for args in ((make_gate(rows), make_card(rows), None), (None, None, None)):
            text = GRADER.render_receipt(GRADER.grade_readiness(*args, corpus_rows=rows))
            self.assertNotIn("\u2014", text)
            self.assertNotIn(str(ROOT), text)

    def test_deterministic_tie_ordering_insertion_order_invariance(self):
        rows = clean_rows()
        card = make_card(rows)
        e2e = make_e2e(rows, card)
        gate_a = make_gate(rows, ok=False, exit_code=1, dup_ids=["t-003", "t-001", "t-003"])
        gate_b = make_gate(rows, ok=False, exit_code=1, dup_ids=["t-001", "t-003"])
        ra = GRADER.grade_readiness(gate_a, card, e2e, corpus_rows=rows)
        rb = GRADER.grade_readiness(gate_b, card, e2e, corpus_rows=rows)
        self.assertEqual(ra["duplicates"]["ids"], ["t-001", "t-003"])
        self.assertEqual(GRADER.render_receipt(ra), GRADER.render_receipt(rb))
        card_rev = copy.deepcopy(card)
        card_rev["per_pack"] = dict(reversed(list(card["per_pack"].items())))
        card_rev["per_split"] = dict(reversed(list(card["per_split"].items())))
        rc = GRADER.grade_readiness(make_gate(rows), card_rev, e2e, corpus_rows=rows)
        rd = GRADER.grade_readiness(make_gate(rows), card, e2e, corpus_rows=list(reversed(rows)))
        ready = GRADER.grade_readiness(make_gate(rows), card, e2e, corpus_rows=rows)
        self.assertEqual(GRADER.render_receipt(rc), GRADER.render_receipt(ready))
        self.assertEqual(GRADER.render_receipt(rd), GRADER.render_receipt(ready))

    def test_stable_repeated_grading_and_tamper_detection(self):
        rows = clean_rows()
        card = make_card(rows)
        args = (make_gate(rows), card, make_e2e(rows, card))
        renders = {GRADER.render_receipt(GRADER.grade_readiness(
            *copy.deepcopy(args), corpus_rows=copy.deepcopy(rows))) for _ in range(5)}
        self.assertEqual(len(renders), 1)
        result = json.loads(renders.pop())
        self.assertTrue(GRADER.verify_receipt(result))
        for field, value in (("verdict", "reject"), ("min_pass_rate", 0.0)):
            tampered = copy.deepcopy(result)
            tampered[field] = value
            self.assertFalse(GRADER.verify_receipt(tampered), field)

    def test_seeded_fuzz_matches_independent_oracle_and_is_stable(self):
        rng = random.Random(20240229)
        rate_choices = [0.0, 0.25, 0.499999, 0.5, 0.75, 0.899999, 0.9, 0.95, 1.0]
        for case in range(120):
            n = rng.randint(1, 6)
            threshold = rng.choice([0.0, 0.5, 0.9, 1.0])
            min_records = rng.choice([0, 1, 3])
            rate = rng.choice(rate_choices)
            rows = _seeded_rows(n, label="f%d" % case)
            card = make_card(rows)
            gate = _gate_at_rate(rows, rate, threshold)
            e2e = make_e2e(rows, card)
            # Independent spec oracle: ready iff rate meets threshold,
            # corpus non-empty and at least min_records; else revise.
            expected = "ready" if (round(rate, 6) >= threshold and n >= min_records) else "revise"
            first = GRADER.grade_readiness(gate, card, e2e, corpus_rows=rows,
                                           min_pass_rate=threshold, min_records=min_records)
            second = GRADER.grade_readiness(copy.deepcopy(gate), copy.deepcopy(card),
                                            copy.deepcopy(e2e), corpus_rows=copy.deepcopy(rows),
                                            min_pass_rate=threshold, min_records=min_records)
            self.assertEqual(first["verdict"], expected,
                             (case, n, rate, threshold, min_records, first["reason_codes"]))
            self.assertEqual(GRADER.render_receipt(first), GRADER.render_receipt(second))
            self.assertNotIn("\u2014", GRADER.render_receipt(first))


class OracleBoundaryTests(unittest.TestCase):
    def test_oracle_rc_boundary_values(self):
        cases = [(0, "pass"), (1, "fail"), (-1, "fail"), (True, "corrupt")]
        for rc, expected in cases:
            base = make_row("o-rc", "alpha-pack", "dev", "Boundary prompt for rc.", True)
            base["oracle_rc"] = rc
            base["trajectory_hash"] = _traj_hash(base)
            with self.subTest(rc=rc):
                self.assertEqual(ORACLE.classify_record(base)["verdict"], expected)

    def test_oracle_hash_length_boundary(self):
        row = make_row("o-hash", "alpha-pack", "dev", "Boundary prompt for hash.")
        for length, fragments in ((63, ("invalid_hash_format:trajectory_hash",)),
                                  (65, ("invalid_hash_format:trajectory_hash",)),
                                  (64, ("hash_mismatch",))):
            tampered = dict(row, trajectory_hash="a" * length)
            verdict = ORACLE.classify_record(tampered)
            with self.subTest(length=length):
                self.assertEqual(verdict["verdict"], "corrupt")
                for fragment in fragments:
                    self.assertIn(fragment, verdict["reasons"])
        self.assertEqual(ORACLE.classify_record(row)["verdict"], "pass")

    def test_oracle_empty_and_malformed_inputs(self):
        for bad in (None, "text", 7, [1, 2], {}):
            with self.subTest(bad=repr(bad)):
                self.assertEqual(ORACLE.classify_record(bad)["verdict"], "corrupt")
        empty = ORACLE.evaluate_rows([])
        self.assertEqual(empty["counts"], {"pass": 0, "fail": 0, "corrupt": 0, "total": 0})
        self.assertTrue(empty["ok"])
        text = ORACLE.render_report(empty)
        self.assertNotIn("\u2014", text)
        self.assertNotIn(str(ROOT), text)

    def test_oracle_deterministic_ordering_and_monotonic_improvement(self):
        rows = clean_rows()
        items = [("rows.jsonl", i + 1, r) for i, r in enumerate(rows)]
        forward = ORACLE.render_report(ORACLE.evaluate_rows(items))
        backward = ORACLE.render_report(ORACLE.evaluate_rows(list(reversed(items))))
        self.assertEqual(forward, backward)
        fail_row = make_row("o-mono", "alpha-pack", "dev", "Monotonic oracle prompt.", False)
        pass_row = make_row("o-mono", "alpha-pack", "dev", "Monotonic oracle prompt.", True)
        self.assertEqual(ORACLE.classify_record(fail_row)["verdict"], "fail")
        self.assertEqual(ORACLE.classify_record(pass_row)["verdict"], "pass")
        tampered = dict(pass_row, trajectory_hash="0" * 64)
        self.assertEqual(ORACLE.classify_record(tampered)["verdict"], "corrupt")


if __name__ == "__main__":
    unittest.main()
