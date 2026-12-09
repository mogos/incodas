"""Boundary and property tests for evals/teacher_v2_readiness_grader.py.

Complements tests/test_teacher_v2_readiness_grader.py without repeating
its assertions. Focus: exact Fraction pass-rate borders on the derived
(counts-only) code path, 6-decimal rounding borders, missing and extra
field handling exactly as the real grader behaves, monotonicity when
passing records are appended, determinism under seeded permutation,
empty-bench inputs, and host-path / em-dash hygiene of every rendering.
Hermetic, stdlib only, fixed seeds, no network, no wall clock.
"""

import copy
import hashlib
import importlib.util
import json
import pathlib
import random
import unittest
from fractions import Fraction

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "evals" / "teacher_v2_readiness_grader.py"
EM_DASH = chr(8212)


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GRADER = _load_module("teacher_v2_readiness_grader_property", SCRIPT)


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rehash_e2e(e2e):
    e2e.pop("receipt_hash", None)
    e2e.pop("content_hash", None)
    e2e["receipt_hash"] = _sha(_canon(e2e))
    return e2e


# ---- counts-only fixtures (no corpus rows; gate rate may be derived) ----

def counts_gate(total, passed):
    rate = float(Fraction(passed, total)) if total else 1.0
    return {
        "schema": GRADER.GATE_SCHEMA,
        "ok": True,
        "exit_code": 0,
        "inputs": ["teacher_corpus_v2.jsonl"],
        "counts": {"pass": passed, "fail": total - passed, "corrupt": 0, "total": total},
        "total_rows": total,
        "oracle_pass_rate": rate,
        "gates": {
            "schema": {"passed": True},
            "oracle_pass_rate": {"passed": True, "pass_rate": rate, "min_pass_rate": 0.9},
            "duplicate_ids": {"passed": True, "duplicate_ids": []},
            "determinism": {"passed": True},
            "leakage": {"passed": True, "count": 0},
            "dev_unseen_leakage": {"passed": True, "count": 0},
        },
        "duplicate_ids": [],
        "duplicate_trajectory_hashes": [],
        "unknown_splits": [],
        "malformed_errors": [],
        "determinism_errors": [],
        "cross_split_leakage": {"count": 0, "ids": [], "prompt_hashes": [], "source_hashes": []},
        "dev_unseen_leakage": {"count": 0, "entries": []},
    }


def counts_card(total, sha="a" * 64):
    return {
        "schema_version": GRADER.CARD_SCHEMA,
        "corpus_file": "teacher_corpus_v2.jsonl",
        "corpus_sha256": sha,
        "total_records": total,
        "per_pack": {"alpha-pack": total} if total else {},
        "per_split": {"dev": total} if total else {},
        "teacher_incoda_slugs": ["alpha-pack"] if total else [],
    }


def counts_e2e(sha="a" * 64):
    return _rehash_e2e({
        "schema": GRADER.E2E_SCHEMA,
        "corpus_file": "teacher_corpus_v2.jsonl",
        "corpus_sha256": sha,
        "ok": True,
        "verdict": "pass",
        "exit_code": 0,
        "stages": [],
    })


def grade_counts(total, passed, *, threshold=0.9, min_records=1, derived=False):
    gate = counts_gate(total, passed)
    if derived:
        gate.pop("oracle_pass_rate")
    return GRADER.grade_readiness(
        gate, counts_card(total), counts_e2e(),
        min_pass_rate=threshold, min_records=min_records)


def derived_rate(total, passed):
    # Independent Fraction oracle for the counts-derived path: the grader
    # rounds the exact ratio to 6 decimals before comparing.
    return round(float(Fraction(passed, total)), 6)


# ---- real corpus-row fixtures (for corpus_rows code paths) --------------

def _traj_hash(row):
    payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
    return _sha(_canon(payload))


def make_row(row_id, prompt, split="dev", pack="alpha-pack"):
    row = {
        "id": row_id,
        "pack": pack,
        "split": split,
        "prompt": prompt,
        "oracle_outcome": True,
        "source_hash": _sha("source:" + row_id),
    }
    row["trajectory_hash"] = _traj_hash(row)
    return row


def make_rows(n, prefix="p"):
    return [make_row("%s-%03d" % (prefix, i),
                     "Distinct property prompt %s %d." % (prefix, i))
            for i in range(n)]


def corpus_card(rows):
    sha = GRADER.compute_corpus_sha256(rows)
    return {
        "schema_version": GRADER.CARD_SCHEMA,
        "corpus_file": "teacher_corpus_v2.jsonl",
        "corpus_sha256": sha,
        "total_records": len(rows),
        "per_pack": {"alpha-pack": len(rows)},
        "per_split": {"dev": len(rows)},
        "teacher_incoda_slugs": ["alpha-pack"],
    }


def corpus_e2e(card):
    return _rehash_e2e({
        "schema": GRADER.E2E_SCHEMA,
        "corpus_file": "teacher_corpus_v2.jsonl",
        "corpus_sha256": card["corpus_sha256"],
        "ok": True,
        "verdict": "pass",
        "exit_code": 0,
        "stages": [],
    })


def corpus_gate(rows):
    gate = counts_gate(len(rows), len(rows))
    gate["oracle_pass_rate"] = 1.0
    return gate


def rank(verdict):
    return {"reject": 0, "revise": 1, "ready": 2}[verdict]


class FractionDerivedRateBoundaryTests(unittest.TestCase):
    def test_derived_rate_exactly_at_nine_tenths_ready(self):
        result = grade_counts(10, 9, derived=True)
        self.assertEqual(result["gate"]["oracle_pass_rate"], 0.9)
        self.assertEqual(result["gate"]["oracle_pass_rate"], derived_rate(10, 9))
        self.assertEqual(result["verdict"], "ready", result["reason_codes"])
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["checks"]["pass_rate_ok"])

    def test_derived_rate_just_below_nine_tenths_revise(self):
        for total, passed in ((1000, 899), (9, 8), (100, 89)):
            with self.subTest(passed=passed, total=total):
                result = grade_counts(total, passed, derived=True)
                self.assertEqual(result["gate"]["oracle_pass_rate"],
                                 derived_rate(total, passed))
                self.assertLess(Fraction(passed, total), Fraction(9, 10))
                self.assertEqual(result["verdict"], "revise")
                self.assertEqual(result["exit_code"], 1)
                self.assertIn("low_pass_rate", result["reason_codes"])
                self.assertFalse(result["checks"]["pass_rate_ok"])

    def test_derived_rate_just_above_nine_tenths_ready(self):
        for total, passed in ((1000, 901), (11, 10)):
            with self.subTest(passed=passed, total=total):
                result = grade_counts(total, passed, derived=True)
                self.assertGreater(Fraction(passed, total), Fraction(9, 10))
                self.assertEqual(result["verdict"], "ready", result["reason_codes"])

    def test_derived_rate_three_quarters_exact_and_neighbours(self):
        at = grade_counts(4, 3, threshold=0.75, derived=True)
        self.assertEqual(at["gate"]["oracle_pass_rate"], 0.75)
        self.assertEqual(at["verdict"], "ready", at["reason_codes"])
        below = grade_counts(1000, 749, threshold=0.75, derived=True)
        self.assertEqual(below["gate"]["oracle_pass_rate"], 0.749)
        self.assertEqual(below["verdict"], "revise")
        self.assertIn("low_pass_rate", below["reason_codes"])
        above = grade_counts(1000, 751, threshold=0.75, derived=True)
        self.assertEqual(above["verdict"], "ready", above["reason_codes"])

    def test_derived_rate_perfect_threshold_one_both_sides(self):
        perfect = grade_counts(1000, 1000, threshold=1.0, derived=True)
        self.assertEqual(perfect["verdict"], "ready", perfect["reason_codes"])
        near = grade_counts(1000, 999, threshold=1.0, derived=True)
        self.assertEqual(near["gate"]["oracle_pass_rate"], 0.999)
        self.assertEqual(near["verdict"], "revise")
        self.assertIn("low_pass_rate", near["reason_codes"])

    def test_derived_rate_zero_threshold_floor(self):
        zero = grade_counts(10, 0, threshold=0.0, derived=True)
        self.assertEqual(zero["gate"]["oracle_pass_rate"], 0.0)
        self.assertEqual(zero["verdict"], "ready", zero["reason_codes"])
        default_thr = grade_counts(10, 0, derived=True)
        self.assertEqual(default_thr["verdict"], "revise")
        self.assertIn("low_pass_rate", default_thr["reason_codes"])

    def test_explicit_rate_rounding_up_to_threshold_at_6dp(self):
        gate = counts_gate(10, 10)
        gate["oracle_pass_rate"] = 0.8999999
        result = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
        self.assertEqual(result["gate"]["oracle_pass_rate"], 0.9)
        self.assertEqual(result["verdict"], "ready", result["reason_codes"])

    def test_explicit_rate_just_below_after_6dp_rounding(self):
        gate = counts_gate(10, 10)
        gate["oracle_pass_rate"] = 0.8999994
        result = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
        self.assertEqual(result["gate"]["oracle_pass_rate"], 0.899999)
        self.assertEqual(result["verdict"], "revise")
        self.assertIn("low_pass_rate", result["reason_codes"])

    def test_fraction_one_third_threshold_rounding_quirk(self):
        # Derived 1/3 rounds to 0.333333, which is below float(1/3), so the
        # real grader revises; 334/1000 clears the same threshold.
        third = grade_counts(3, 1, threshold=float(Fraction(1, 3)), derived=True)
        self.assertEqual(third["gate"]["oracle_pass_rate"], 0.333333)
        self.assertLess(third["gate"]["oracle_pass_rate"], float(Fraction(1, 3)))
        self.assertEqual(third["verdict"], "revise")
        self.assertIn("low_pass_rate", third["reason_codes"])
        cleared = grade_counts(1000, 334, threshold=float(Fraction(1, 3)), derived=True)
        self.assertEqual(cleared["verdict"], "ready", cleared["reason_codes"])

    def test_bool_and_string_rates_fall_back_to_derived_counts(self):
        for bad_rate in (True, "0.9"):
            with self.subTest(rate=repr(bad_rate)):
                gate = counts_gate(10, 0)
                gate["oracle_pass_rate"] = bad_rate
                result = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
                self.assertEqual(result["gate"]["oracle_pass_rate"], 0.0)
                self.assertEqual(result["verdict"], "revise")
                self.assertIn("low_pass_rate", result["reason_codes"])
        gate = counts_gate(10, 10)
        gate["oracle_pass_rate"] = 1
        as_int = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
        self.assertEqual(as_int["gate"]["oracle_pass_rate"], 1.0)
        self.assertEqual(as_int["verdict"], "ready", as_int["reason_codes"])

    def test_bool_count_value_is_malformed_gate_report(self):
        gate = counts_gate(10, 10)
        gate["counts"]["pass"] = True
        result = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
        self.assertEqual(result["verdict"], "reject")
        self.assertIn("malformed_gate_report", result["reason_codes"])

    def test_rate_gate_false_alone_revises_despite_perfect_rate(self):
        gate = counts_gate(10, 10)
        gate["gates"]["oracle_pass_rate"]["passed"] = False
        result = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
        self.assertEqual(result["gate"]["oracle_pass_rate"], 1.0)
        self.assertEqual(result["verdict"], "revise")
        self.assertEqual(result["reason_codes"], ["low_pass_rate"])

    def test_numeric_rate_below_alone_revises_despite_gate_passed_true(self):
        gate = counts_gate(10, 0)
        gate["gates"]["oracle_pass_rate"]["passed"] = True
        result = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
        self.assertEqual(result["verdict"], "revise")
        self.assertIn("low_pass_rate", result["reason_codes"])
        self.assertTrue(result["checks"]["gate_ok"])

    def test_int_thresholds_zero_and_one_accepted(self):
        for threshold in (0, 1, 0.0, 1.0):
            with self.subTest(threshold=repr(threshold)):
                result = grade_counts(10, 10, threshold=threshold, derived=True)
                self.assertEqual(result["verdict"], "ready", result["reason_codes"])
                self.assertEqual(result["min_pass_rate"], float(threshold))


class MonotonicityDeterminismTests(unittest.TestCase):
    def test_adding_passing_records_never_lowers_rate_or_verdict(self):
        passed, total = 5, 10
        rates = []
        ranks = []
        for _ in range(41):
            result = grade_counts(total, passed, derived=True)
            exact = Fraction(passed, total)
            expected = "ready" if derived_rate(total, passed) >= 0.9 else "revise"
            self.assertEqual(result["verdict"], expected, (passed, total))
            rates.append(Fraction(str(result["gate"]["oracle_pass_rate"])))
            ranks.append(rank(result["verdict"]))
            passed += 1
            total += 1
            self.assertGreaterEqual(Fraction(passed, total), exact)
        self.assertEqual(rates, sorted(rates))
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(ranks[0], 1)
        self.assertEqual(ranks[-1], 2)

    def test_adding_passing_records_crosses_threshold_exactly_once(self):
        verdicts = []
        for extra in range(11):
            passed, total = 8 + extra, 10 + extra
            result = grade_counts(total, passed, derived=True)
            verdicts.append(result["verdict"])
        self.assertEqual(verdicts.count("ready"), 1)
        self.assertEqual(verdicts[-1], "ready")
        self.assertEqual(verdicts.index("ready"), 10)
        crossing = grade_counts(20, 18, derived=True)
        self.assertEqual(Fraction(18, 20), Fraction(9, 10))
        self.assertEqual(crossing["verdict"], "ready", crossing["reason_codes"])

    def test_seeded_corpus_permutation_byte_identical(self):
        rows = make_rows(6, prefix="perm")
        card = corpus_card(rows)
        gate = corpus_gate(rows)
        e2e = corpus_e2e(card)
        baseline = GRADER.render_receipt(
            GRADER.grade_readiness(gate, card, e2e, corpus_rows=rows))
        self.assertEqual(json.loads(baseline)["verdict"], "ready")
        rng = random.Random(20240229)
        for _ in range(5):
            shuffled = list(rows)
            rng.shuffle(shuffled)
            frozen = copy.deepcopy(shuffled)
            rendered = GRADER.render_receipt(GRADER.grade_readiness(
                copy.deepcopy(gate), copy.deepcopy(card), copy.deepcopy(e2e),
                corpus_rows=shuffled))
            self.assertEqual(rendered, baseline)
            self.assertEqual(shuffled, frozen)

    def test_gate_inputs_and_leakage_order_invariance(self):
        def leaky_gate(inputs, leak_ids):
            gate = counts_gate(10, 10)
            gate["ok"] = False
            gate["exit_code"] = 1
            gate["inputs"] = list(inputs)
            gate["cross_split_leakage"] = {
                "count": 2, "ids": list(leak_ids),
                "prompt_hashes": [], "source_hashes": []}
            gate["gates"]["leakage"] = {"passed": False, "count": 2}
            return gate

        inputs_a = ["teacher_corpus_v2.jsonl", "extra_file.jsonl", "teacher_corpus_v2.jsonl"]
        inputs_b = ["extra_file.jsonl", "teacher_corpus_v2.jsonl"]
        ra = GRADER.grade_readiness(leaky_gate(inputs_a, ["z-9", "a-1"]),
                                    counts_card(10), counts_e2e())
        rb = GRADER.grade_readiness(leaky_gate(inputs_b, ["a-1", "z-9"]),
                                    counts_card(10), counts_e2e())
        self.assertEqual(ra["verdict"], "reject")
        self.assertEqual(ra["leakage"]["ids"], ["a-1", "z-9"])
        self.assertEqual(GRADER.render_receipt(ra), GRADER.render_receipt(rb))

    def test_repeated_counts_only_grading_idempotent(self):
        renders = set()
        for _ in range(5):
            renders.add(GRADER.render_receipt(grade_counts(1000, 899, derived=True)))
        self.assertEqual(len(renders), 1)
        parsed = json.loads(renders.pop())
        self.assertEqual(parsed["verdict"], "revise")
        self.assertTrue(GRADER.verify_receipt(parsed))


class MissingFieldTests(unittest.TestCase):
    def test_missing_gate_schema_malformed_vs_unsupported(self):
        gate = counts_gate(10, 10)
        gate.pop("schema")
        missing = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
        self.assertEqual(missing["verdict"], "reject")
        self.assertIn("malformed_gate_report", missing["reason_codes"])
        self.assertNotIn("unsupported_gate_schema", missing["reason_codes"])
        gate2 = counts_gate(10, 10)
        gate2["schema"] = "mogos.other/9"
        wrong = GRADER.grade_readiness(gate2, counts_card(10), counts_e2e())
        self.assertEqual(wrong["verdict"], "reject")
        self.assertIn("unsupported_gate_schema", wrong["reason_codes"])
        self.assertNotIn("malformed_gate_report", wrong["reason_codes"])

    def test_missing_gate_counts_total_and_rate_tolerated(self):
        for field in ("counts", "total_rows", "oracle_pass_rate"):
            with self.subTest(field=field):
                gate = counts_gate(10, 10)
                gate.pop(field)
                result = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
                self.assertEqual(result["verdict"], "ready", result["reason_codes"])

    def test_missing_gate_ok_revises_gate_not_ok(self):
        gate = counts_gate(10, 10)
        gate.pop("ok")
        result = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
        self.assertEqual(result["verdict"], "revise")
        self.assertEqual(result["exit_code"], 1)
        self.assertIn("gate_not_ok", result["reason_codes"])
        self.assertFalse(result["checks"]["gate_ok"])

    def test_missing_gate_gates_inputs_and_leakage_fields_tolerated(self):
        for field in ("gates", "inputs", "cross_split_leakage", "dev_unseen_leakage",
                      "duplicate_ids", "duplicate_trajectory_hashes", "exit_code"):
            with self.subTest(field=field):
                gate = counts_gate(10, 10)
                gate.pop(field)
                result = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
                self.assertEqual(result["verdict"], "ready", result["reason_codes"])

    def test_missing_card_schema_malformed_vs_unsupported(self):
        card = counts_card(10)
        card.pop("schema_version")
        missing = GRADER.grade_readiness(counts_gate(10, 10), card, counts_e2e())
        self.assertEqual(missing["verdict"], "reject")
        self.assertIn("malformed_dataset_card", missing["reason_codes"])
        self.assertNotIn("unsupported_card_schema", missing["reason_codes"])
        card2 = counts_card(10)
        card2["schema_version"] = "mogos.other/9"
        wrong = GRADER.grade_readiness(counts_gate(10, 10), card2, counts_e2e())
        self.assertEqual(wrong["verdict"], "reject")
        self.assertIn("unsupported_card_schema", wrong["reason_codes"])

    def test_missing_card_total_records_rejected_malformed(self):
        card = counts_card(10)
        card.pop("total_records")
        result = GRADER.grade_readiness(counts_gate(10, 10), card, counts_e2e())
        self.assertEqual(result["verdict"], "reject")
        self.assertIn("malformed_dataset_card", result["reason_codes"])
        self.assertIsNone(result["card"]["total_records"])

    def test_missing_card_per_pack_or_per_split_tolerated(self):
        for field in ("per_pack", "per_split"):
            with self.subTest(field=field):
                card = counts_card(10)
                card.pop(field)
                result = GRADER.grade_readiness(counts_gate(10, 10), card, counts_e2e())
                self.assertEqual(result["verdict"], "ready", result["reason_codes"])
                self.assertFalse(result["checks"]["card_counts_ok"])

    def test_missing_card_slugs_rejected_count_mismatch(self):
        card = counts_card(10)
        card.pop("teacher_incoda_slugs")
        result = GRADER.grade_readiness(counts_gate(10, 10), card, counts_e2e())
        self.assertEqual(result["verdict"], "reject")
        self.assertIn("card_count_mismatch", result["reason_codes"])
        self.assertEqual(result["card"]["teacher_incoda_slugs"], [])

    def test_missing_card_sha_rejected_but_corpus_file_tolerated(self):
        card = counts_card(10)
        card.pop("corpus_sha256")
        no_sha = GRADER.grade_readiness(counts_gate(10, 10), card, counts_e2e())
        self.assertEqual(no_sha["verdict"], "reject")
        self.assertIn("malformed_dataset_card", no_sha["reason_codes"])
        self.assertIsNone(no_sha["card"]["corpus_sha256"])
        card2 = counts_card(10)
        card2.pop("corpus_file")
        no_file = GRADER.grade_readiness(counts_gate(10, 10), card2, counts_e2e())
        self.assertEqual(no_file["verdict"], "ready", no_file["reason_codes"])
        self.assertIsNone(no_file["card"]["corpus_file"])

    def test_missing_e2e_schema_sha_and_file_tolerated_when_rehashed(self):
        for field in ("schema", "corpus_sha256", "corpus_file"):
            with self.subTest(field=field):
                e2e = counts_e2e()
                e2e.pop(field)
                _rehash_e2e(e2e)
                result = GRADER.grade_readiness(counts_gate(10, 10), counts_card(10), e2e)
                self.assertEqual(result["verdict"], "ready", result["reason_codes"])

    def test_missing_e2e_receipt_hash_rejected_malformed(self):
        e2e = counts_e2e()
        e2e.pop("receipt_hash")
        result = GRADER.grade_readiness(counts_gate(10, 10), counts_card(10), e2e)
        self.assertEqual(result["verdict"], "reject")
        self.assertIn("malformed_e2e_receipt", result["reason_codes"])

    def test_missing_e2e_ok_and_verdict_rejected_malformed(self):
        e2e = counts_e2e()
        e2e.pop("ok")
        e2e.pop("verdict")
        _rehash_e2e(e2e)
        result = GRADER.grade_readiness(counts_gate(10, 10), counts_card(10), e2e)
        self.assertEqual(result["verdict"], "reject")
        self.assertIn("malformed_e2e_receipt", result["reason_codes"])


class ExtraFieldTests(unittest.TestCase):
    def test_unknown_gate_and_card_fields_tolerated_identical_receipt(self):
        baseline = GRADER.render_receipt(grade_counts(10, 10, derived=True))
        gate = counts_gate(10, 10)
        gate.pop("oracle_pass_rate")
        gate["brand_new_gate_field"] = {"nested": [1, 2, 3]}
        gate["future_counter"] = 42
        card = counts_card(10)
        card["brand_new_card_field"] = "anything"
        card["future_flag"] = True
        rendered = GRADER.render_receipt(
            GRADER.grade_readiness(gate, card, counts_e2e()))
        self.assertEqual(rendered, baseline)

    def test_unknown_e2e_field_tolerated_only_when_rehashed(self):
        e2e = counts_e2e()
        e2e["future_e2e_field"] = {"stage": "new"}
        _rehash_e2e(e2e)
        result = GRADER.grade_readiness(counts_gate(10, 10), counts_card(10), e2e)
        self.assertEqual(result["verdict"], "ready", result["reason_codes"])

    def test_unknown_e2e_field_with_stale_hash_rejected_tampered(self):
        e2e = counts_e2e()
        e2e["future_e2e_field"] = "added after signing"
        result = GRADER.grade_readiness(counts_gate(10, 10), counts_card(10), e2e)
        self.assertEqual(result["verdict"], "reject")
        self.assertIn("tampered_e2e_receipt", result["reason_codes"])

    def test_unknown_subgate_failure_is_ignored(self):
        gate = counts_gate(10, 10)
        gate["gates"]["mystery_future_gate"] = {"passed": False, "detail": "whatever"}
        result = GRADER.grade_readiness(gate, counts_card(10), counts_e2e())
        self.assertEqual(result["verdict"], "ready", result["reason_codes"])


class EmptyBenchTests(unittest.TestCase):
    def test_zero_total_counts_reject_empty_despite_perfect_rate(self):
        result = grade_counts(0, 0, min_records=0)
        self.assertEqual(result["verdict"], "reject")
        self.assertEqual(result["exit_code"], 2)
        self.assertIn("empty_corpus", result["reason_codes"])
        self.assertNotIn("small_corpus", result["reason_codes"])
        self.assertNotIn("low_pass_rate", result["reason_codes"])

    def test_empty_corpus_rows_list_rejects_with_counts_ready(self):
        result = GRADER.grade_readiness(
            counts_gate(10, 10), counts_card(10), counts_e2e(), corpus_rows=[])
        self.assertEqual(result["verdict"], "reject")
        self.assertIn("empty_corpus", result["reason_codes"])
        self.assertIn("card_count_mismatch", result["reason_codes"])
        self.assertEqual(result["corpus"]["records"], 0)

    def test_all_none_exact_reason_set(self):
        result = GRADER.grade_readiness(None, None, None)
        self.assertEqual(result["verdict"], "reject")
        self.assertEqual(result["reason_codes"], [
            "missing_dataset_card", "missing_e2e_receipt", "missing_gate_report"])
        self.assertEqual(result["reasons"], result["reason_codes"])
        self.assertIsNone(result["gate"]["oracle_pass_rate"])
        self.assertTrue(GRADER.verify_receipt(result))

    def test_empty_dicts_exact_reason_set(self):
        result = GRADER.grade_readiness({}, {}, {})
        self.assertEqual(result["verdict"], "reject")
        self.assertEqual(result["reason_codes"], [
            "gate_not_ok", "malformed_dataset_card",
            "malformed_e2e_receipt", "malformed_gate_report"])
        self.assertTrue(GRADER.verify_receipt(result))

    def test_singleton_counts_min_records_boundary(self):
        at = grade_counts(1, 1, min_records=1, derived=True)
        self.assertEqual(at["verdict"], "ready", at["reason_codes"])
        below = grade_counts(1, 1, min_records=2, derived=True)
        self.assertEqual(below["verdict"], "revise")
        self.assertIn("small_corpus", below["reason_codes"])
        zero_min = grade_counts(1, 1, min_records=0, derived=True)
        self.assertEqual(zero_min["verdict"], "ready", zero_min["reason_codes"])


class HygieneTests(unittest.TestCase):
    def assert_hygienic(self, rendered, secrets):
        self.assertNotIn(EM_DASH, rendered)
        for secret in secrets:
            self.assertNotIn(secret, rendered)
        self.assertNotIn(str(ROOT), rendered)
        parsed = json.loads(rendered)

        def walk(value):
            if isinstance(value, str):
                self.assertNotIn(EM_DASH, value)
                self.assertFalse(value.startswith("/"), value)
                self.assertNotIn(":\\", value)
            elif isinstance(value, dict):
                for item in value.values():
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk(parsed)

    def test_no_host_paths_or_emdash_in_any_verdict_rendering(self):
        gate = counts_gate(10, 10)
        gate["inputs"] = ["/home/alice/secret/teacher_corpus_v2.jsonl",
                          "C:\\Users\\alice\\teacher_corpus_v2.jsonl"]
        card = counts_card(10)
        card["corpus_file"] = "/srv/private/teacher_corpus_v2.jsonl"
        e2e = counts_e2e()
        e2e["corpus_file"] = "\\\\host\\share\\teacher_corpus_v2.jsonl"
        _rehash_e2e(e2e)
        ready = GRADER.grade_readiness(gate, card, e2e)
        self.assertEqual(ready["verdict"], "ready", ready["reason_codes"])
        self.assert_hygienic(GRADER.render_receipt(ready), ("alice", "/srv/private", "Users"))
        revise = GRADER.grade_readiness(gate, card, None)
        self.assertEqual(revise["verdict"], "revise")
        self.assert_hygienic(GRADER.render_receipt(revise), ("alice", "/srv/private"))
        reject = GRADER.grade_readiness(None, None, None)
        self.assertEqual(reject["verdict"], "reject")
        self.assert_hygienic(GRADER.render_receipt(reject), ("alice",))

    def test_emdash_in_prompt_and_paths_not_echoed(self):
        rows = [make_row("em-001", "Prompt containing %s a dash." % EM_DASH)]
        card = corpus_card(rows)
        gate = corpus_gate(rows)
        gate["inputs"] = ["/tmp/" + EM_DASH + "secret/teacher_corpus_v2.jsonl"]
        gate["extra_secret_path"] = "/home/alice/" + EM_DASH + ".jsonl"
        result = GRADER.grade_readiness(gate, card, corpus_e2e(card), corpus_rows=rows)
        self.assertEqual(result["verdict"], "ready", result["reason_codes"])
        rendered = GRADER.render_receipt(result)
        self.assert_hygienic(rendered, ("alice", "secret"))
        self.assertEqual(result["gate"]["inputs"], ["teacher_corpus_v2.jsonl"])

    def test_basename_extraction_for_dotdot_and_windows_corpus_file(self):
        for corpus_file in ("../secret/teacher_corpus_v2.jsonl",
                            "..\\secret\\teacher_corpus_v2.jsonl",
                            "./nested/dir/teacher_corpus_v2.jsonl"):
            with self.subTest(corpus_file=corpus_file):
                card = counts_card(10)
                card["corpus_file"] = corpus_file
                result = GRADER.grade_readiness(counts_gate(10, 10), card, counts_e2e())
                self.assertEqual(result["card"]["corpus_file"], "teacher_corpus_v2.jsonl")
                self.assertEqual(result["verdict"], "ready", result["reason_codes"])
                rendered = GRADER.render_receipt(result)
                self.assertNotIn("secret", rendered)
                self.assertNotIn("/", result["card"]["corpus_file"])


if __name__ == "__main__":
    unittest.main()
