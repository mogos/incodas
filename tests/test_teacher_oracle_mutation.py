"""Mutation-resistance tests for the teacher pipeline.

Hermetic, stdlib unittest only. Fixtures are tiny hand-computed rows
built in temporary directories; trajectory hashes use an independent
canonical helper written from the spec, never the implementation under
test. Each assertion pins an exact count, id list, ordering, outcome,
or exit code so that a single-operator mutant (inverted oracle pass
comparison, ignored oracle score, unsorted output, dev/unseen swap,
hardcoded pack count, off-by-one threshold, disabled dedup) flips at
least one expectation.

Targets:
- evals/teacher_oracle_grader.py
- sidora/eval_teacher_corpus.py
- sidora/build_teacher_corpus.py
"""

import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
GRADER_SCRIPT = ROOT / "evals" / "teacher_oracle_grader.py"
EVAL_SCRIPT = ROOT / "sidora" / "eval_teacher_corpus.py"
BUILDER_SCRIPT = ROOT / "sidora" / "build_teacher_corpus.py"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GRADER = _load("teacher_oracle_grader_mut", GRADER_SCRIPT)
EVAL = _load("eval_teacher_corpus_mut", EVAL_SCRIPT)
BUILDER = _load("build_teacher_corpus_mut", BUILDER_SCRIPT)


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _independent_hash(row):
    payload = {k: v for k, v in row.items() if k != "trajectory_hash"}
    return _sha(_canonical(payload))


def grader_row(row_id="t-001", pack="alpha-pack", split="dev",
               prompt="Explain semaphore queues for harbor cranes.", outcome=True, **extra):
    row = {
        "id": row_id,
        "pack": pack,
        "split": split,
        "prompt": prompt,
        "oracle_outcome": outcome,
        "source_hash": _sha("source:" + str(row_id) + ":" + prompt),
    }
    row.update(extra)
    row["trajectory_hash"] = _independent_hash(row)
    return row


def ret_hash(row):
    row = dict(row)
    row.pop("trajectory_hash", None)
    row["trajectory_hash"] = _independent_hash(row)
    return row


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
        encoding="utf-8",
    )
    return path


def run_script(script, args):
    return subprocess.run(
        [sys.executable, str(script)] + [str(a) for a in args],
        capture_output=True, text=True, timeout=60, cwd=str(ROOT),
    )


# ---------------------------------------------------------------------------
# Grader: inverted oracle comparison and ignored oracle score mutants
# ---------------------------------------------------------------------------

class GraderOracleMutationTests(unittest.TestCase):
    def test_pass_words_and_fail_words_exact_verdicts(self):
        # Inverted comparison (outcome_norm != "pass") flips every line.
        cases = [
            (True, "pass"), ("passed", "pass"), ("PASS", "pass"),
            (1, "pass"), ({"passed": True}, "pass"), ({"outcome": "ok"}, "pass"),
            ("ok", "pass"), ("yes", "pass"),
            (False, "fail"), ("failed", "fail"), ("FAIL", "fail"),
            (0, "fail"), ({"passed": False}, "fail"), ({"status": "failed"}, "fail"),
            ("error", "fail"), ("no", "fail"),
        ]
        for outcome, expected in cases:
            with self.subTest(outcome=outcome):
                verdict = GRADER.classify_record(grader_row(outcome=outcome))
                self.assertEqual(verdict["verdict"], expected)
        # Two distinct outcomes in one table kill constant-return mutants.
        self.assertEqual(GRADER.classify_record(grader_row(outcome=True))["reason_code"], "ok")
        self.assertEqual(GRADER.classify_record(grader_row(outcome=False))["reason_code"], "oracle_mismatch")

    def test_oracle_rc_boundary_zero_vs_one_vs_negative(self):
        # rc == 0 is the pass boundary; off-by-one mutants (rc <= 1, rc < 0,
        # rc != 1) each flip at least one exact verdict below.
        self.assertEqual(GRADER.classify_record(grader_row(outcome=True, oracle_rc=0))["verdict"], "pass")
        v1 = GRADER.classify_record(grader_row(outcome=True, oracle_rc=1))
        self.assertEqual(v1["verdict"], "fail")
        self.assertIn("oracle_mismatch:inconsistent_field:oracle_rc", v1["reasons"])
        self.assertEqual(GRADER.classify_record(grader_row(outcome=True, oracle_rc=-1))["verdict"], "fail")
        self.assertEqual(GRADER.classify_record(grader_row(outcome=True, oracle_rc=7))["verdict"], "fail")
        # Failing outcome agreeing with a nonzero rc stays fail via outcome.
        self.assertEqual(GRADER.classify_record(grader_row(outcome=False, oracle_rc=3))["verdict"], "fail")

    def test_ignored_oracle_score_fields_flip_verdict(self):
        # Each subordinate field alone must be able to turn pass into fail.
        rows = [
            grader_row(outcome=True, oracle_rc=3),
            grader_row(outcome=True, oracle_passed=False),
            grader_row(outcome=True, passed=False),
            grader_row(outcome=True, expected_outcome=False),
            ret_hash(dict(grader_row(outcome=True), outcome="failed")),
            grader_row(outcome=False, expected_outcome=True),
            grader_row(outcome=False, oracle_passed=True),
        ]
        for row in rows:
            with self.subTest(row={k: row[k] for k in ("oracle_outcome",) if k in row},
                              extra={k: v for k, v in row.items() if k not in grader_row()}):
                self.assertEqual(GRADER.classify_record(row)["verdict"], "fail")
        # Agreeing subordinate fields keep the pass.
        agree = ret_hash(dict(grader_row(outcome=True, oracle_rc=0, oracle_passed=True,
                                         expected_outcome=True), outcome="passed"))
        self.assertEqual(GRADER.classify_record(agree)["verdict"], "pass")
        self.assertEqual(GRADER.classify_record(agree)["reasons"], [])

    def test_corrupt_outranks_fail_and_hash_exact(self):
        row = grader_row(outcome=False)
        tampered = dict(row, trajectory_hash="f" * 64)
        verdict = GRADER.classify_record(tampered)
        self.assertEqual(verdict["verdict"], "corrupt")
        self.assertEqual(verdict["reason_code"], "hash_mismatch")
        self.assertEqual(verdict["expected_trajectory_hash"], _independent_hash(row))
        self.assertEqual(verdict["actual_trajectory_hash"], "f" * 64)


class GraderSortingAndSplitMutationTests(unittest.TestCase):
    def _scrambled_items(self):
        rows = [
            grader_row("t-9", "zeta-pack", "unseen", "Zeta unseen prompt here.", True),
            grader_row("t-2", "alpha-pack", "dev", "Alpha dev failing prompt.", False),
            grader_row("t-1", "alpha-pack", "dev", "Alpha dev passing prompt.", True),
            dict(grader_row("t-3", "alpha-pack", "unseen", "Alpha unseen corrupt row.", True),
                 trajectory_hash="0" * 64),
        ]
        return [(rows[i],) for i in range(4)], rows

    def test_records_sorted_exact_order_and_counts(self):
        wrapped, rows = self._scrambled_items()
        items = [("f.jsonl", i + 1, r[0]) for i, r in enumerate(wrapped)]
        report = GRADER.evaluate_rows(items)
        keys = [(r["pack"], r["split"], r["id"]) for r in report["records"]]
        # Exact sorted order; an unsorted-output mutant preserves input
        # order (zeta first) and fails here.
        self.assertEqual(keys, [
            ("alpha-pack", "dev", "t-1"),
            ("alpha-pack", "dev", "t-2"),
            ("alpha-pack", "unseen", "t-3"),
            ("zeta-pack", "unseen", "t-9"),
        ])
        self.assertEqual([r["verdict"] for r in report["records"]],
                         ["pass", "fail", "corrupt", "pass"])
        self.assertEqual(report["counts"], {"pass": 2, "fail": 1, "corrupt": 1, "total": 4})
        self.assertEqual(report["total_records"], 4)
        self.assertIs(report["ok"], False)

    def test_dev_unseen_swap_killed_by_exact_split_buckets(self):
        rows = [
            grader_row("d-1", "alpha-pack", "dev", "Dev prompt one about cranes.", True),
            grader_row("d-2", "alpha-pack", "dev", "Dev prompt two about violins.", False),
            grader_row("d-3", "alpha-pack", "dev", "Dev prompt three about lanterns.", True),
            grader_row("u-1", "alpha-pack", "unseen", "Unseen prompt about harbors.", True),
        ]
        report = GRADER.evaluate_rows([("f.jsonl", i + 1, r) for i, r in enumerate(rows)])
        # dev: 2 pass / 1 fail / 3 total; unseen: 1 / 0 / 1. A split-swap
        # mutant exchanges every number below.
        self.assertEqual(report["by_split"]["dev"], {"pass": 2, "fail": 1, "corrupt": 0, "total": 3})
        self.assertEqual(report["by_split"]["unseen"], {"pass": 1, "fail": 0, "corrupt": 0, "total": 1})
        self.assertEqual(report["by_pack"]["alpha-pack"], {"pass": 3, "fail": 1, "corrupt": 0, "total": 4})
        self.assertEqual(list(report["by_split"].keys()), ["dev", "unseen"])
        self.assertEqual(list(report["by_pack"].keys()), ["alpha-pack"])

    def test_ok_flag_boundary_all_pass_vs_one_fail_vs_one_corrupt(self):
        passes = [grader_row("a-1", prompt="Pass prompt alpha here."), grader_row("a-2", prompt="Pass prompt beta here.")]
        report = GRADER.evaluate_rows([("f.jsonl", 1, passes[0]), ("f.jsonl", 2, passes[1])])
        self.assertIs(report["ok"], True)
        self.assertEqual(report["counts"], {"pass": 2, "fail": 0, "corrupt": 0, "total": 2})
        with_fail = GRADER.evaluate_rows([("f.jsonl", 1, passes[0]),
                                          ("f.jsonl", 2, grader_row("a-3", outcome=False))])
        self.assertIs(with_fail["ok"], False)  # fail==0 and corrupt==0 mutant to "or" would pass here only if both checks flipped; single-fail pins the AND
        with_corrupt = GRADER.evaluate_rows([("f.jsonl", 1, dict(passes[0], trajectory_hash="1" * 64))])
        self.assertIs(with_corrupt["ok"], False)

    def test_strict_exit_codes_exact(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            good = write_jsonl(base / "good.jsonl", [grader_row("s-1", prompt="Strict passing prompt.")])
            bad = write_jsonl(base / "bad.jsonl", [grader_row("s-2", outcome=False, prompt="Strict failing prompt.")])
            self.assertEqual(run_script(GRADER_SCRIPT, ["--input", good, "--strict"]).returncode, 0)
            self.assertEqual(run_script(GRADER_SCRIPT, ["--input", bad, "--strict"]).returncode, 1)
            self.assertEqual(run_script(GRADER_SCRIPT, ["--input", bad]).returncode, 0)


# ---------------------------------------------------------------------------
# Eval corpus: oracle score, leakage threshold, dedup, sorting, splits
# ---------------------------------------------------------------------------

def eval_row(row_id, pack, split, prompt, outcome, source_text=None):
    row = {
        "id": row_id,
        "pack": pack,
        "split": split,
        "prompt": prompt,
        "oracle_outcome": outcome,
        "source_hash": _sha(source_text if source_text is not None else "src:" + row_id),
    }
    row["trajectory_hash"] = _independent_hash(row)
    return row


class EvalOracleMutationTests(unittest.TestCase):
    def _report(self, rows, strict=False):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        path = write_jsonl(pathlib.Path(td.name) / "rows.jsonl", rows)
        return EVAL.evaluate_paths([path], strict=strict)

    def test_passed_counts_and_rates_exact_asymmetric(self):
        rows = [
            eval_row("a-1", "alpha-pack", "dev", "Alpha prompt one cranes.", True),
            eval_row("a-2", "alpha-pack", "dev", "Alpha prompt two violins.", "passed"),
            eval_row("a-3", "alpha-pack", "dev", "Alpha prompt three lanterns.", False),
            eval_row("z-1", "zeta-pack", "unseen", "Zeta prompt one harbors.", {"passed": True}),
            eval_row("z-2", "zeta-pack", "unseen", "Zeta prompt two canyons.", "failed"),
            eval_row("z-3", "zeta-pack", "unseen", "Zeta prompt three fossils.", False),
            eval_row("z-4", "zeta-pack", "unseen", "Zeta prompt four telescopes.", False),
        ]
        report = self._report(rows)
        # Ignored/inverted oracle: passed_rows would be 0 or 7, not 3.
        self.assertEqual(report["counts"]["passed_rows"], 3)
        self.assertEqual(report["counts"]["total_rows"], 7)
        self.assertEqual(report["counts"]["valid_rows"], 7)
        self.assertEqual(report["per_pack"]["alpha-pack"], {"count": 3, "passed": 2, "pass_rate": 0.666667})
        self.assertEqual(report["per_pack"]["zeta-pack"], {"count": 4, "passed": 1, "pass_rate": 0.25})
        # dev/unseen swap exchanges these two buckets exactly.
        self.assertEqual(report["per_split"]["dev"], {"count": 3, "passed": 2, "pass_rate": 0.666667})
        self.assertEqual(report["per_split"]["unseen"], {"count": 4, "passed": 1, "pass_rate": 0.25})
        self.assertIs(report["ok"], True)


class EvalLeakageAndDedupMutationTests(unittest.TestCase):
    def _report(self, rows, strict=False):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        path = write_jsonl(pathlib.Path(td.name) / "rows.jsonl", rows)
        return EVAL.evaluate_paths([path], strict=strict)

    def test_same_split_shared_source_is_not_leakage(self):
        # Threshold boundary: 1 split <==> no leak. A ">= 1" mutant flags it.
        shared = _sha("shared source same split")
        rows = [
            ret_hash(dict(eval_row("a-1", "alpha-pack", "dev", "Prompt one about cranes.", True), source_hash=shared)),
            ret_hash(dict(eval_row("a-2", "alpha-pack", "dev", "Prompt two about violins.", True), source_hash=shared)),
        ]
        report = self._report(rows)
        self.assertEqual(report["cross_split_leakage_count"], 0)
        self.assertEqual(report["cross_split_leakage"]["source_hashes"], [])
        self.assertEqual(report["duplicate_ids"], [])
        self.assertIs(report["ok"], True)

    def test_two_splits_shared_source_is_exactly_one_leak(self):
        # Threshold boundary: 2 splits == leak. A "> 2" mutant misses it.
        shared = _sha("shared source across splits")
        rows = [
            ret_hash(dict(eval_row("a-1", "alpha-pack", "dev", "Prompt one about cranes.", True), source_hash=shared)),
            ret_hash(dict(eval_row("a-2", "alpha-pack", "unseen", "Prompt two about violins.", True), source_hash=shared)),
        ]
        report = self._report(rows)
        self.assertEqual(report["cross_split_leakage_count"], 1)
        self.assertEqual(report["cross_split_leakage"]["source_hashes"], [shared])
        self.assertEqual(report["cross_split_leakage"]["ids"], [])
        self.assertEqual(report["cross_split_leakage"]["prompt_hashes"], [])
        self.assertIs(report["ok"], False)

    def test_three_splits_one_key_still_one_leak_sorted(self):
        shared = _sha("shared source three splits")
        rows = [
            ret_hash(dict(eval_row("a-1", "alpha-pack", "dev", "Prompt one about cranes.", True), source_hash=shared)),
            ret_hash(dict(eval_row("a-2", "alpha-pack", "unseen", "Prompt two about violins.", True), source_hash=shared)),
            ret_hash(dict(eval_row("a-3", "alpha-pack", "test", "Prompt three about lanterns.", True), source_hash=shared)),
        ]
        report = self._report(rows)
        # One leakage KEY spanning 3 splits: count is 1, not 3.
        self.assertEqual(report["cross_split_leakage_count"], 1)
        self.assertEqual(report["cross_split_leakage"]["source_hashes"], [shared])

    def test_prompt_leakage_normalized_and_id_leakage_exact(self):
        rows = [
            eval_row("x-1", "alpha-pack", "dev", "Same Prompt Reused Across Splits.", True),
            eval_row("x-2", "alpha-pack", "unseen", "same prompt reused across splits.", True),
            eval_row("dup-id", "alpha-pack", "dev", "Unique prompt alpha here now.", True, source_text="alpha-src"),
            eval_row("dup-id", "alpha-pack", "unseen", "Unique prompt beta here now.", True, source_text="beta-src"),
        ]
        report = self._report(rows)
        self.assertEqual(report["cross_split_leakage"]["prompt_hashes"],
                         [EVAL.prompt_hash("Same Prompt Reused Across Splits.")])
        self.assertEqual(report["cross_split_leakage"]["ids"], ["dup-id"])
        self.assertEqual(report["cross_split_leakage_count"], 2)
        self.assertEqual(report["duplicate_ids"], ["dup-id"])

    def test_duplicate_ids_sorted_with_exact_row_counts(self):
        rows = [
            eval_row("b-dup", "alpha-pack", "dev", "B prompt one about cranes.", True),
            eval_row("a-dup", "alpha-pack", "dev", "A prompt one about violins.", True),
            eval_row("solo", "alpha-pack", "dev", "Solo prompt about lanterns.", True),
            eval_row("b-dup", "alpha-pack", "dev", "B prompt two about harbors.", False),
            eval_row("a-dup", "alpha-pack", "dev", "A prompt two about canyons.", True),
            eval_row("a-dup", "alpha-pack", "dev", "A prompt three about fossils.", True),
        ]
        report = self._report(rows)
        # Disabled dedup mutant: both lists empty. Unsorted mutant keeps
        # insertion order ["b-dup", "a-dup"]. Off-by-one (count-1): 3.
        self.assertEqual(report["duplicate_ids"], ["a-dup", "b-dup"])
        self.assertEqual(report["duplicate_id_count"], 2)
        self.assertEqual(report["duplicate_row_count"], 3)
        self.assertEqual(report["counts"]["duplicate_row_count"], 3)
        self.assertEqual(report["counts"]["duplicate_id_count"], 2)
        self.assertEqual(report["cross_split_leakage_count"], 0)
        self.assertIs(report["ok"], False)

    def test_hash_mismatches_sorted_by_line_exact(self):
        good = eval_row("g-1", "alpha-pack", "dev", "Good prompt about cranes here.", True)
        bad2 = dict(eval_row("b-2", "alpha-pack", "dev", "Bad prompt two about violins.", True), trajectory_hash="2" * 64)
        bad1 = dict(eval_row("b-1", "alpha-pack", "dev", "Bad prompt one about lanterns.", True), trajectory_hash="1" * 64)
        # File order: bad2 (line 1), good (line 2), bad1 (line 3).
        report = self._report([bad2, good, bad1])
        self.assertEqual(report["counts"]["hash_mismatch_count"], 2)
        self.assertEqual([m["id"] for m in report["hash_mismatches"]], ["b-2", "b-1"])
        self.assertEqual([m["line"] for m in report["hash_mismatches"]], [1, 3])
        self.assertEqual(report["counts"]["valid_rows"], 1)
        self.assertEqual(report["counts"]["total_rows"], 3)


class EvalStrictMutationTests(unittest.TestCase):
    def _report(self, rows, strict=False):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        path = write_jsonl(pathlib.Path(td.name) / "rows.jsonl", rows)
        return EVAL.evaluate_paths([path], strict=strict)

    def test_unknown_split_only_rejected_in_strict(self):
        rows = [eval_row("u-1", "alpha-pack", "bogus-split", "Prompt about cranes here.", True)]
        relaxed = self._report(rows, strict=False)
        self.assertIs(relaxed["ok"], True)
        self.assertEqual(relaxed["per_split"]["bogus-split"]["count"], 1)
        strict = self._report(rows, strict=True)
        self.assertIs(strict["ok"], False)
        self.assertEqual([e["code"] for e in strict["errors"]], ["unknown_split"])
        self.assertEqual(strict["counts"]["valid_rows"], 0)

    def test_unrecognized_oracle_only_rejected_in_strict(self):
        rows = [eval_row("u-2", "alpha-pack", "dev", "Prompt about violins here.", "maybe")]
        relaxed = self._report(rows, strict=False)
        self.assertEqual(relaxed["counts"]["passed_rows"], 0)
        self.assertIs(relaxed["ok"], True)
        strict = self._report(rows, strict=True)
        self.assertIs(strict["ok"], False)
        self.assertEqual([e["code"] for e in strict["errors"]], ["unrecognized_oracle_outcome"])


# ---------------------------------------------------------------------------
# Builder: pack counts, sorting, dev/unseen, oracle receipts, dedup
# ---------------------------------------------------------------------------

def make_pack(root, slug, dev=None, unseen=None, receipt_dev=None, receipt_unseen=None):
    pack = pathlib.Path(root) / slug
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    (pack / "manifest.json").write_text(json.dumps({"slug": slug}), encoding="utf-8")
    if dev is not None:
        write_jsonl(pack / "bench" / "dev.jsonl", dev)
    if unseen is not None:
        write_jsonl(pack / "bench" / "unseen.jsonl", unseen)
    if receipt_dev is not None:
        (pack / "EVAL-RECEIPT-dev.json").write_text(json.dumps(receipt_dev), encoding="utf-8")
    if receipt_unseen is not None:
        (pack / "EVAL-RECEIPT-unseen.json").write_text(json.dumps(receipt_unseen), encoding="utf-8")
    return pack


def bench(rid, prompt):
    return {"id": rid, "prompt": prompt, "oracle_kind": "python_exec", "oracle_spec": {}}


class BuilderPackDiscoveryMutationTests(unittest.TestCase):
    def test_discover_packs_sorted_exact_and_skips_non_packs(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            for slug in ("zeta-pack", "alpha-pack", "mid-pack"):
                make_pack(root, slug, dev=[bench("d-1", "Prompt for " + slug + " here.")])
            # Non-packs that a hardcoded/glob mutant might include:
            (root / "no-manifest").mkdir(parents=True)
            write_jsonl(root / "no-manifest" / "bench" / "dev.jsonl", [bench("x-1", "Should be ignored entirely.")])
            hidden = root / ".hidden-pack"
            (hidden / "bench").mkdir(parents=True)
            (hidden / "manifest.json").write_text(json.dumps({"slug": ".hidden-pack"}), encoding="utf-8")
            write_jsonl(hidden / "bench" / "dev.jsonl", [bench("h-1", "Hidden prompt should be ignored.")])
            skipped = root / "sidora"
            (skipped / "bench").mkdir(parents=True)
            (skipped / "manifest.json").write_text(json.dumps({"slug": "sidora"}), encoding="utf-8")
            write_jsonl(skipped / "bench" / "dev.jsonl", [bench("s-1", "Skipped prompt should be ignored.")])
            names = [p.name for p in BUILDER.discover_packs(root)]
            self.assertEqual(names, ["alpha-pack", "mid-pack", "zeta-pack"])

    def test_one_pack_vs_three_packs_exact_counts_no_hardcoding(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root1 = base / "one"
            make_pack(root1, "only-pack",
                      dev=[bench("d-2", "Second dev prompt about violins."), bench("d-1", "First dev prompt about cranes.")],
                      unseen=[bench("u-1", "Unseen prompt about lanterns.")])
            rows1 = BUILDER.build_trajectories(root1)
            self.assertEqual(len(rows1), 3)
            self.assertEqual([(r["pack"], r["split"], r["id"]) for r in rows1],
                             [("only-pack", "dev", "d-1"), ("only-pack", "dev", "d-2"), ("only-pack", "unseen", "u-1")])
            root3 = base / "three"
            for slug in ("zeta-pack", "alpha-pack", "mid-pack"):
                make_pack(root3, slug,
                          dev=[bench("d-1", "Dev prompt for " + slug + " pack.")],
                          unseen=[bench("u-1", "Unseen prompt for " + slug + " pack.")])
            rows3 = BUILDER.build_trajectories(root3)
            self.assertEqual(len(rows3), 6)
            self.assertEqual(sorted({r["pack"] for r in rows3}), ["alpha-pack", "mid-pack", "zeta-pack"])
            self.assertEqual([(r["pack"], r["split"], r["id"]) for r in rows3][:2],
                             [("alpha-pack", "dev", "d-1"), ("alpha-pack", "unseen", "u-1")])


class BuilderSortingAndSplitMutationTests(unittest.TestCase):
    def test_output_sorted_exact_despite_reversed_input(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            make_pack(root, "zeta-pack",
                      dev=[bench("d-9", "Zeta dev prompt nine here.")],
                      unseen=[bench("u-9", "Zeta unseen prompt nine here.")])
            make_pack(root, "alpha-pack",
                      dev=[bench("d-2", "Alpha dev prompt two here."), bench("d-1", "Alpha dev prompt one here.")],
                      unseen=[bench("u-2", "Alpha unseen prompt two here."), bench("u-1", "Alpha unseen prompt one here.")])
            rows = BUILDER.build_trajectories(root)
            self.assertEqual([(r["pack"], r["split"], r["id"]) for r in rows], [
                ("alpha-pack", "dev", "d-1"),
                ("alpha-pack", "dev", "d-2"),
                ("alpha-pack", "unseen", "u-1"),
                ("alpha-pack", "unseen", "u-2"),
                ("zeta-pack", "dev", "d-9"),
                ("zeta-pack", "unseen", "u-9"),
            ])
            rendered = BUILDER.render_jsonl(rows).decode("utf-8")
            lines = rendered.splitlines()
            self.assertEqual(len(lines), 6)
            self.assertEqual([json.loads(x)["id"] for x in lines],
                             ["d-1", "d-2", "u-1", "u-2", "d-9", "u-9"])
            self.assertTrue(rendered.endswith("\n"))
            self.assertNotIn("\r", rendered)

    def test_dev_unseen_labels_and_receipts_not_swapped(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            make_pack(root, "alpha-pack",
                      dev=[bench("d-1", "Dev prompt about harbor cranes.")],
                      unseen=[bench("u-1", "Unseen prompt about violet lanterns.")],
                      receipt_dev={"adapted": {"results": [{"id": "d-1", "passed": True}]}},
                      receipt_unseen={"adapted": {"results": [{"id": "u-1", "passed": False}]}})
            rows = BUILDER.build_trajectories(root)
            by_id = {r["id"]: r for r in rows}
            self.assertEqual(by_id["d-1"]["split"], "dev")
            self.assertEqual(by_id["d-1"]["oracle_outcome"], "passed")
            self.assertEqual(by_id["u-1"]["split"], "unseen")
            self.assertEqual(by_id["u-1"]["oracle_outcome"], "failed")


class BuilderOracleMutationTests(unittest.TestCase):
    def test_receipt_outcomes_exact_including_infra_precedence(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            dev = [
                bench("d-1", "Dev prompt one about cranes."),
                bench("d-2", "Dev prompt two about violins."),
                bench("d-3", "Dev prompt three about lanterns."),
                bench("d-4", "Dev prompt four about harbors."),
            ]
            receipt = {"adapted": {"results": [
                {"id": "d-3", "passed": True, "infra_error": True},
                {"id": "d-1", "pass": True},
                {"id": "d-2", "passed": False},
            ]}}
            make_pack(root, "alpha-pack", dev=dev, receipt_dev=receipt)
            rows = BUILDER.build_trajectories(root)
            outcomes = {r["id"]: r["oracle_outcome"] for r in rows}
            # Ignored-oracle mutant (all "unverified") and inverted-verdict
            # mutant (passed/failed exchanged) both fail this exact dict.
            self.assertEqual(outcomes, {
                "d-1": "passed",
                "d-2": "failed",
                "d-3": "infra_error",
                "d-4": "unverified",
            })

    def test_receipt_first_by_trial_wins_not_file_order(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            # File order puts the trial-7 failure first; sorted by
            # (id, trial, canonical) the trial-2 pass must win.
            receipt = {"adapted": {"results": [
                {"id": "d-1", "passed": False, "trial": 7},
                {"id": "d-1", "passed": True, "trial": 2},
            ]}}
            make_pack(root, "alpha-pack",
                      dev=[bench("d-1", "Dev prompt about canyon fossils.")],
                      receipt_dev=receipt)
            rows = BUILDER.build_trajectories(root)
            self.assertEqual(rows[0]["oracle_outcome"], "passed")

    def test_hashes_recomputed_independently_exact(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            record = {"id": "d-1", "prompt": "Exact hash prompt about cranes.", "oracle_kind": "python_exec", "oracle_spec": {"k": 3}}
            make_pack(root, "alpha-pack", dev=[record],
                      receipt_dev={"adapted": {"results": [{"id": "d-1", "passed": True}]}})
            rows = BUILDER.build_trajectories(root)
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(set(row), {"id", "pack", "split", "prompt", "oracle_outcome", "source_hash", "trajectory_hash"})
            self.assertEqual(row["source_hash"], _sha(_canonical(record)))
            core = {k: v for k, v in row.items() if k != "trajectory_hash"}
            self.assertEqual(row["trajectory_hash"], _sha(_canonical(core)))
            self.assertEqual(row["oracle_outcome"], "passed")


class BuilderDedupMutationTests(unittest.TestCase):
    def _build_expecting_error(self, root, needle):
        with self.assertRaises(ValueError) as ctx:
            BUILDER.build_trajectories(root)
        self.assertIn(needle, str(ctx.exception))

    def test_duplicate_id_within_and_across_splits_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            dup_within = [bench("d-1", "First prompt about cranes."), bench("d-1", "Different prompt about violins.")]
            make_pack(root, "alpha-pack", dev=dup_within)
            self._build_expecting_error(root, "duplicate id")
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            make_pack(root, "alpha-pack",
                      dev=[bench("d-1", "Dev prompt about cranes here.")],
                      unseen=[bench("d-1", "Unseen prompt about violins here.")])
            self._build_expecting_error(root, "duplicate id")

    def test_duplicate_prompt_normalized_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            make_pack(root, "alpha-pack",
                      dev=[bench("d-1", "Explain Semaphore Queues Briefly.")],
                      unseen=[bench("u-1", "  explain   semaphore queues briefly.  ")])
            self._build_expecting_error(root, "duplicate prompt")

    def test_same_id_and_prompt_across_packs_allowed(self):
        # Dedup scope is per pack: a global-dedup mutant rejects this.
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "incodas"
            for slug in ("alpha-pack", "zeta-pack"):
                make_pack(root, slug, dev=[bench("d-1", "Shared prompt text for both packs.")])
            rows = BUILDER.build_trajectories(root)
            self.assertEqual(len(rows), 2)
            self.assertEqual([r["pack"] for r in rows], ["alpha-pack", "zeta-pack"])
            self.assertNotEqual(rows[0]["trajectory_hash"], rows[1]["trajectory_hash"])

    def test_duplicate_trajectory_hash_fence_direct(self):
        base = {
            "id": "d-1", "pack": "alpha-pack", "split": "dev",
            "prompt": "Prompt one about cranes.", "oracle_outcome": "passed",
            "source_hash": "0" * 64, "trajectory_hash": "a" * 64,
        }
        other = dict(base, id="d-2", prompt="Prompt two about violins.")
        with self.assertRaises(ValueError) as ctx:
            BUILDER._check_leakage([base, other])
        self.assertIn("duplicate trajectory_hash", str(ctx.exception))
        # Distinct hashes with distinct ids/prompts pass the fence.
        BUILDER._check_leakage([base, dict(other, trajectory_hash="b" * 64)])

    def test_cli_leakage_exit_nonzero_and_output_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "incodas"
            make_pack(root, "alpha-pack",
                      dev=[bench("d-1", "Prompt one about cranes here."), bench("d-1", "Prompt two about violins here.")])
            out = base / "out.jsonl"
            out.write_text("sentinel\n", encoding="utf-8")
            proc = run_script(BUILDER_SCRIPT, ["--root", root, "--out", out])
            self.assertEqual(proc.returncode, 1)
            self.assertIn("duplicate id", proc.stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), "sentinel\n")

    def test_empty_and_packless_roots_refused_exact(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            empty_root = base / "empty"
            empty_root.mkdir(parents=True)
            with self.assertRaises(ValueError) as ctx:
                BUILDER.build_trajectories(empty_root)
            self.assertIn("no pack manifests", str(ctx.exception))
            bare_root = base / "bare"
            make_pack(bare_root, "alpha-pack")  # manifest only, no bench records
            with self.assertRaises(ValueError) as ctx2:
                BUILDER.build_trajectories(bare_root)
            self.assertIn("no bench records", str(ctx2.exception))


if __name__ == "__main__":
    unittest.main()
