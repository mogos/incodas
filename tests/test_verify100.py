import hashlib
import json
import tempfile
import unicodedata
import unittest
from pathlib import Path

from tools.verify100 import validate_verify100


def _jsonl(rows):
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)


def _tasks(count=100, prefix="task"):
    return [
        {"id": f"{prefix}-{i:03d}", "prompt": f"Prompt number {i} for evaluation"}
        for i in range(count)
    ]


def _results(tasks, passed_count=73):
    return [
        {"id": task["id"], "passed": i < passed_count}
        for i, task in enumerate(tasks)
    ]


def _receipt(pack, slug, passed=73, failed=27, **overrides):
    receipt = {
        "slug": slug,
        "total_tested": 100,
        "passed": passed,
        "failed": failed,
        "pass_rate": passed / 100,
        "pass_rate_pct": float(passed),
        "pack_sha256": hashlib.sha256((pack / "INCODA.md").read_bytes()).hexdigest(),
        "tasks_sha256": hashlib.sha256(
            (pack / "bench/unseen_100.jsonl").read_bytes()
        ).hexdigest(),
        "results_sha256": hashlib.sha256(
            (pack / "bench/verify100_results.jsonl").read_bytes()
        ).hexdigest(),
    }
    receipt.update(overrides)
    return receipt


class ValidateVerify100Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pack = self.root / "mypack"
        (self.pack / "bench").mkdir(parents=True)
        (self.pack / "INCODA.md").write_text("# Pack\nSynthetic fixture.\n", encoding="utf-8")
        self.tasks = _tasks()
        self.results = _results(self.tasks)
        self._write_tasks_results()
        self._write_receipt(_receipt(self.pack, "mypack"))

    def _write_tasks_results(self, tasks=None, results=None):
        tasks = self.tasks if tasks is None else tasks
        results = self.results if results is None else results
        (self.pack / "bench/unseen_100.jsonl").write_text(
            _jsonl(tasks), encoding="utf-8"
        )
        (self.pack / "bench/verify100_results.jsonl").write_text(
            _jsonl(results), encoding="utf-8"
        )

    def _write_receipt(self, receipt):
        (self.pack / "bench/verify100_receipt.json").write_text(
            json.dumps(receipt) + "\n", encoding="utf-8"
        )

    def assert_error_contains(self, text):
        errors = validate_verify100(self.pack)
        self.assertTrue(
            any(text in error for error in errors),
            f"expected {text!r} in {errors!r}",
        )
        return errors

    def test_valid_pack_returns_no_errors_and_str_path(self):
        self.assertEqual(validate_verify100(self.pack), [])
        self.assertEqual(validate_verify100(str(self.pack)), [])

    def test_absent_receipt_is_optional(self):
        (self.pack / "bench/verify100_receipt.json").unlink()
        self.assertEqual(validate_verify100(self.pack), [])

    def test_all_pass_and_no_pass_rates(self):
        self._write_tasks_results(results=_results(self.tasks, 100))
        self._write_receipt(_receipt(self.pack, "mypack", passed=100, failed=0))
        self.assertEqual(validate_verify100(self.pack), [])
        self._write_tasks_results(results=_results(self.tasks, 0))
        self._write_receipt(_receipt(self.pack, "mypack", passed=0, failed=100))
        self.assertEqual(validate_verify100(self.pack), [])

    def test_extra_fields_are_allowed(self):
        receipt = _receipt(self.pack, "mypack", extra="allowed", nested={"x": 1})
        self._write_receipt(receipt)
        self.assertEqual(validate_verify100(self.pack), [])

    def test_missing_pack_dir_and_symlink_pack_dir(self):
        self.assertEqual(
            validate_verify100(self.root / "missing"), ["pack_dir: does not exist"]
        )
        link = self.root / "linkedpack"
        link.symlink_to(self.pack, target_is_directory=True)
        self.assertEqual(
            validate_verify100(link), ["pack_dir: must not be a symlink"]
        )

    def test_bad_slug_total_and_booleans_as_ints(self):
        self._write_receipt(_receipt(self.pack, "other"))
        self.assert_error_contains("slug must match")
        self._write_receipt(_receipt(self.pack, "mypack", total_tested=99))
        self.assert_error_contains("total_tested must equal 100")
        self._write_receipt(_receipt(self.pack, "mypack", passed=True))
        self.assert_error_contains("passed must be an integer")
        # bool passed also must not silently satisfy rate checks
        errors = validate_verify100(self.pack)
        self.assertFalse(any("bool" in e for e in errors))

    def test_wrong_counts_and_rates(self):
        self._write_receipt(_receipt(self.pack, "mypack", passed=74, failed=26))
        self.assert_error_contains("passed must match")
        self._write_receipt(
            _receipt(self.pack, "mypack", pass_rate=0.99, pass_rate_pct=99.0)
        )
        self.assert_error_contains("pass_rate must equal passed")
        self.assert_error_contains("pass_rate_pct must equal")
        self._write_receipt(_receipt(self.pack, "mypack", pass_rate=1.5))
        self.assert_error_contains("pass_rate must be between 0 and 1")
        self._write_receipt(_receipt(self.pack, "mypack", pass_rate_pct="73"))
        self.assert_error_contains("pass_rate_pct must be a finite number")

    def test_wrong_or_uppercase_or_short_hashes(self):
        self._write_receipt(_receipt(self.pack, "mypack", pack_sha256="0" * 64))
        self.assert_error_contains("pack_sha256 must match")
        digest = _receipt(self.pack, "mypack")["tasks_sha256"].upper()
        self._write_receipt(_receipt(self.pack, "mypack", tasks_sha256=digest))
        self.assert_error_contains("tasks_sha256 must be a 64-character lowercase")
        self._write_receipt(_receipt(self.pack, "mypack", results_sha256="abc"))
        self.assert_error_contains("results_sha256 must be a 64-character lowercase")

    def test_missing_receipt_key(self):
        receipt = _receipt(self.pack, "mypack")
        del receipt["pack_sha256"]
        self._write_receipt(receipt)
        self.assert_error_contains("missing required key 'pack_sha256'")

    def test_non_bool_passed_in_results(self):
        results = _results(self.tasks)
        results[0] = {"id": results[0]["id"], "passed": 1}
        self._write_tasks_results(results=results)
        self._write_receipt(_receipt(self.pack, "mypack", passed=73, failed=27))
        self.assert_error_contains("passed must be a boolean")

    def test_task_and_result_count_and_mismatch(self):
        self._write_tasks_results(tasks=_tasks(99), results=_results(_tasks(99)))
        self._write_receipt(
            _receipt(self.pack, "mypack", passed=73, failed=27)
        )
        self.assert_error_contains("exactly 100 tasks")
        self.assert_error_contains("exactly 100 results")

        results = _results(self.tasks)
        results[0] = {"id": "unknown-id", "passed": True}
        self._write_tasks_results(results=results)
        self._write_receipt(_receipt(self.pack, "mypack"))
        self.assert_error_contains("have no matching task")
        self.assert_error_contains("missing result for")

    def test_duplicate_ids_prompts_and_normalization(self):
        tasks = _tasks()
        tasks[1] = {"id": tasks[0]["id"], "prompt": "unique other prompt"}
        self._write_tasks_results(tasks=tasks)
        self._write_receipt(_receipt(self.pack, "mypack"))
        self.assert_error_contains("duplicate id")

        tasks = _tasks()
        # NFKC + casefold + whitespace collapse should collide.
        tasks[1] = {"id": tasks[1]["id"], "prompt": "  PROMPT\u00a0NUMBER 0\nfor EVALUATION "}
        self._write_tasks_results(tasks=tasks)
        self._write_receipt(_receipt(self.pack, "mypack"))
        self.assert_error_contains("duplicate prompt")

        tasks = _tasks()
        tasks[1] = {"id": tasks[1]["id"], "prompt": "ﬁnd this prompt"}
        tasks[2] = {"id": tasks[2]["id"], "prompt": "find this prompt"}
        self._write_tasks_results(tasks=tasks)
        self._write_receipt(_receipt(self.pack, "mypack"))
        self.assert_error_contains("duplicate prompt")

    def test_empty_id_and_prompt(self):
        tasks = _tasks()
        tasks[0] = {"id": "   ", "prompt": ""}
        self._write_tasks_results(tasks=tasks)
        self._write_receipt(_receipt(self.pack, "mypack"))
        self.assert_error_contains("id must be a nonempty string")
        self.assert_error_contains("prompt must be a nonempty string")

    def test_malformed_duplicate_key_nonfinite_and_blank_rows(self):
        (self.pack / "bench/unseen_100.jsonl").write_text(
            '{"id": "x", "id": "y", "prompt": "p"}\n', encoding="utf-8"
        )
        self._write_receipt(_receipt(self.pack, "mypack"))
        self.assert_error_contains("duplicate JSON key")

        (self.pack / "bench/unseen_100.jsonl").write_text(
            '{"id": "x", "prompt": "p", "score": Infinity}\n', encoding="utf-8"
        )
        self._write_receipt(_receipt(self.pack, "mypack"))
        self.assert_error_contains("nonfinite number")

        (self.pack / "bench/unseen_100.jsonl").write_text(
            _jsonl(self.tasks[:2]) + "\n", encoding="utf-8"
        )
        self._write_receipt(_receipt(self.pack, "mypack"))
        self.assert_error_contains("blank row")

        (self.pack / "bench/unseen_100.jsonl").write_text("{not json\n", encoding="utf-8")
        self._write_receipt(_receipt(self.pack, "mypack"))
        self.assert_error_contains("malformed JSON")

    def test_receipt_duplicate_key_and_nonfinite(self):
        (self.pack / "bench/verify100_receipt.json").write_text(
            '{"slug": "mypack", "slug": "mypack"}\n', encoding="utf-8"
        )
        self.assert_error_contains("duplicate JSON key")
        (self.pack / "bench/verify100_receipt.json").write_text(
            '{"slug": "mypack", "pass_rate": NaN}\n', encoding="utf-8"
        )
        self.assert_error_contains("nonfinite number")
        (self.pack / "bench/verify100_receipt.json").write_text(
            '["not", "object"]\n', encoding="utf-8"
        )
        self.assert_error_contains("top-level value must be a JSON object")

    def test_symlinked_files_rejected(self):
        target = self.root / "real_tasks.jsonl"
        target.write_text(_jsonl(self.tasks), encoding="utf-8")
        tasks_path = self.pack / "bench/unseen_100.jsonl"
        tasks_path.unlink()
        tasks_path.symlink_to(target)
        self._write_receipt(_receipt(self.pack, "mypack"))
        self.assert_error_contains("must not be a symlink")

    def test_mutation_of_pack_changes_digest(self):
        with (self.pack / "INCODA.md").open("a", encoding="utf-8") as handle:
            handle.write("changed\n")
        self.assert_error_contains("pack_sha256 must match")

    def test_errors_do_not_leak_file_contents_or_path(self):
        secret_prompt = "SECRET-PROMPT-DO-NOT-LEAK"
        tasks = _tasks()
        tasks[0] = {"id": tasks[0]["id"], "prompt": secret_prompt}
        tasks[1] = {"id": tasks[1]["id"], "prompt": secret_prompt}
        self._write_tasks_results(tasks=tasks)
        self._write_receipt(_receipt(self.pack, "mypack"))
        errors = validate_verify100(self.pack)
        joined = "\n".join(errors)
        self.assertNotIn(secret_prompt, joined)
        self.assertNotIn(str(self.pack), joined)
        self.assertNotIn(str(self.root), joined)

    def test_does_not_touch_files(self):
        before = {
            path.relative_to(self.pack).as_posix(): path.read_bytes()
            for path in sorted(self.pack.rglob("*"))
            if path.is_file()
        }
        validate_verify100(self.pack)
        after = {
            path.relative_to(self.pack).as_posix(): path.read_bytes()
            for path in sorted(self.pack.rglob("*"))
            if path.is_file()
        }
        self.assertEqual(before, after)

    def test_none_and_wrong_type_pack_dir(self):
        self.assertEqual(validate_verify100(None), ["pack_dir: must be a Path"])  # type: ignore[arg-type]
        self.assertEqual(validate_verify100(123), ["pack_dir: must be a Path"])  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
