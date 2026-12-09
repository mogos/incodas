"""Adversarial edge-case tests for the pure helpers in sidora/.

Stdlib unittest only, tempfile fixtures only, no GPU, network, or
downloads. Both sidora modules are import-safe on CPU: torch and the
transformers stack are imported lazily inside functions, so the pure
helpers (seed validation, slug resolution, JSONL loading, corpus
building) are exercised directly by loading the modules from their
file paths. The only skip in this file guards the code path that is
defined exclusively for the case where torch is absent.

Determinism contract under test: explicit seeds are validated (bool
is not an int), slug and file discovery is sorted, explicit slug
lists are stably deduplicated in first-seen order, duplicate rows are
dropped with first occurrence winning, private-path scrubbing applies
prefixes longest-first regardless of caller order, and layer files,
dev tasks, and receipt results are consumed in sorted order. Shuffling
input row order, receipt order, prefix order, or file creation order
with a seeded RNG must not change the outputs. Malformed JSONL raises
ValueError naming file and line without leaking raw line content.

No real pack count is hardcoded anywhere: every discovery assertion
runs against tempfile fixture trees built by these tests.
"""

import argparse
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import random
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SIDORA_DIR = ROOT / "sidora"
SEED = 1234


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load module from " + str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


TRAIN = _load_module("sidora_train_under_test", SIDORA_DIR / "train_and_eval_1v1.py")
BUILD = _load_module("sidora_build_under_test", SIDORA_DIR / "build_sft_corpus.py")


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.write_text(text, encoding="utf-8")
    return path


def _make_pack(base, slug, layers=None, unseen=None, dev=None, receipt=None,
               create_order=None):
    """Create a minimal pack fixture under base/slug and return its path."""
    pack = base / slug
    (pack / "layers").mkdir(parents=True, exist_ok=True)
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    (pack / "manifest.json").write_text(
        json.dumps({"slug": slug}), encoding="utf-8"
    )
    items = list((layers or {}).items())
    if create_order is not None:
        items = [items[i] for i in create_order]
    for filename, body in items:
        (pack / "layers" / filename).write_text(body, encoding="utf-8")
    if unseen is not None:
        _write_jsonl(pack / "bench" / "unseen.jsonl", unseen)
    if dev is not None:
        _write_jsonl(pack / "bench" / "dev.jsonl", dev)
    if receipt is not None:
        (pack / "EVAL-RECEIPT-dev.json").write_text(
            json.dumps(receipt), encoding="utf-8"
        )
    return pack


class SeedHandlingTests(unittest.TestCase):
    def test_train_apply_seed_rejects_non_int_and_bool(self):
        for bad in (True, False, 1.0, 0.0, "1234", None, [1], (1,)):
            with self.subTest(seed=repr(bad)):
                with self.assertRaises(ValueError):
                    TRAIN.apply_seed(bad)

    def test_train_apply_seed_is_reproducible(self):
        self.assertEqual(TRAIN.apply_seed(42), 42)
        first = [random.random() for _ in range(5)]
        self.assertEqual(TRAIN.apply_seed(42), 42)
        second = [random.random() for _ in range(5)]
        self.assertEqual(first, second)
        TRAIN.apply_seed(43)
        third = [random.random() for _ in range(5)]
        self.assertNotEqual(first, third)

    def test_train_apply_seed_accepts_negative_and_large(self):
        for good in (0, -1, -(2**63), 2**63 - 1):
            with self.subTest(seed=good):
                self.assertEqual(TRAIN.apply_seed(good), good)

    def test_seed_value_ok_predicate(self):
        self.assertTrue(TRAIN._seed_value_ok(0))
        self.assertTrue(TRAIN._seed_value_ok(-7))
        for bad in (True, False, 1.5, "0", None):
            with self.subTest(value=repr(bad)):
                self.assertFalse(TRAIN._seed_value_ok(bad))

    def test_build_validate_seed_rejects_non_int_and_bool(self):
        for bad in (True, False, 1.0, "0", None, [0]):
            with self.subTest(seed=repr(bad)):
                with self.assertRaises(ValueError):
                    BUILD._validate_seed(bad)

    def test_build_validate_seed_returns_value_unchanged(self):
        for good in (0, -5, 999, 2**63):
            with self.subTest(seed=good):
                self.assertEqual(BUILD._validate_seed(good), good)

    def test_default_seeds_agree_between_modules(self):
        self.assertEqual(TRAIN.DEFAULT_SEED, BUILD.DEFAULT_SEED)


class ResolveSlugsTests(unittest.TestCase):
    def test_all_discovers_sorted_regardless_of_creation_order(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            names = ["zeta-pack", "alpha-pack", "middle-pack", "beta-pack"]
            rng = random.Random(SEED)
            shuffled = list(names)
            rng.shuffle(shuffled)
            for name in shuffled:
                pack = root / name
                pack.mkdir(parents=True)
                (pack / "manifest.json").write_text("{}", encoding="utf-8")
            result = TRAIN.resolve_slugs(root, "all")
            self.assertEqual(result, sorted(names))
            self.assertEqual(result, TRAIN.resolve_slugs(root, "all"))

    def test_all_on_empty_root_returns_empty_list(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(TRAIN.resolve_slugs(pathlib.Path(td), "all"), [])

    def test_explicit_list_stably_deduplicates_first_seen(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            result = TRAIN.resolve_slugs(root, " beta , alpha,beta,, alpha ,gamma ")
            self.assertEqual(result, ["beta", "alpha", "gamma"])

    def test_single_explicit_slug(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(TRAIN.resolve_slugs(pathlib.Path(td), "only"), ["only"])

    def test_empty_or_blank_slugs_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            for bad in ("", "   ", ",,,", " , , "):
                with self.subTest(slugs=repr(bad)):
                    with self.assertRaises(ValueError):
                        TRAIN.resolve_slugs(pathlib.Path(td), bad)

    def test_non_string_slugs_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            for bad in (None, 7, ["alpha"]):
                with self.subTest(slugs=repr(bad)):
                    with self.assertRaises(ValueError):
                        TRAIN.resolve_slugs(pathlib.Path(td), bad)


class ValidateArgsTests(unittest.TestCase):
    def _valid_args(self, root, **overrides):
        values = {"root": str(root), "scoreboard_only": True}
        values.update(overrides)
        return argparse.Namespace(**values)

    def test_minimal_scoreboard_namespace_passes(self):
        with tempfile.TemporaryDirectory() as td:
            TRAIN.validate_args(self._valid_args(pathlib.Path(td)))

    def test_bool_seed_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                TRAIN.validate_args(self._valid_args(pathlib.Path(td), seed=True))

    def test_non_positive_rank_and_epochs_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            for overrides in ({"rank": 0}, {"rank": -1}, {"epochs": 0}, {"epochs": -2}):
                with self.subTest(overrides=overrides):
                    with self.assertRaises(ValueError):
                        TRAIN.validate_args(self._valid_args(root, **overrides))

    def test_negative_min_steps_and_non_positive_lr_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            for overrides in ({"min_steps": -1}, {"lr": 0}, {"lr": -0.1}):
                with self.subTest(overrides=overrides):
                    with self.assertRaises(ValueError):
                        TRAIN.validate_args(self._valid_args(root, **overrides))

    def test_empty_slugs_and_model_path_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            for overrides in ({"slugs": ""}, {"slugs": "  "}, {"model_path": ""}):
                with self.subTest(overrides=overrides):
                    with self.assertRaises(ValueError):
                        TRAIN.validate_args(self._valid_args(root, **overrides))

    def test_missing_root_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            missing = pathlib.Path(td) / "does-not-exist"
            with self.assertRaises(ValueError):
                TRAIN.validate_args(self._valid_args(missing))

    def test_gpu_mode_rejects_missing_corpus_dir(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            args = self._valid_args(
                root, scoreboard_only=False, corpus_dir=str(root / "nope")
            )
            with self.assertRaises(ValueError):
                TRAIN.validate_args(args)

    def test_gpu_mode_accepts_existing_corpus_dir(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            corpus = root / "corpus"
            corpus.mkdir()
            args = self._valid_args(root, scoreboard_only=False, corpus_dir=str(corpus))
            TRAIN.validate_args(args)

    def test_scoreboard_mode_skips_corpus_dir_check(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            args = self._valid_args(root, corpus_dir=str(root / "nope"))
            TRAIN.validate_args(args)


class WilsonAndDisplayTests(unittest.TestCase):
    def test_wilson_ci_no_trials_is_zero_pair(self):
        self.assertEqual(TRAIN.wilson_ci(0, 0), [0.0, 0.0])
        self.assertEqual(TRAIN.wilson_ci(5, 0), [0.0, 0.0])

    def test_wilson_ci_bounds_and_determinism(self):
        for k, n in ((0, 10), (10, 10), (5, 10), (1, 3)):
            with self.subTest(k=k, n=n):
                lo, hi = TRAIN.wilson_ci(k, n)
                self.assertTrue(0.0 <= lo <= hi <= 100.0)
                self.assertEqual(TRAIN.wilson_ci(k, n), [lo, hi])

    def test_wilson_ci_monotone_in_k(self):
        self.assertGreater(TRAIN.wilson_ci(8, 10)[0], TRAIN.wilson_ci(2, 10)[0])

    def test_display_token_hub_id_unchanged(self):
        self.assertEqual(
            TRAIN._display_token("openbmb/MiniCPM5-15B-A2.5B"),
            "openbmb/MiniCPM5-15B-A2.5B",
        )

    def test_display_token_outside_path_reduces_to_basename(self):
        with tempfile.TemporaryDirectory() as td:
            shown = TRAIN._display_token(str(pathlib.Path(td) / "secret" / "file.json"))
            self.assertEqual(shown, "file.json")

    def test_sanitize_message_strips_absolute_prefix(self):
        with tempfile.TemporaryDirectory() as td:
            shown = TRAIN._sanitize_message("failed at " + str(pathlib.Path(td) / "x.json") + "  badly\n")
            self.assertNotIn(td, shown)
            self.assertNotIn("\n", shown)


class BuildTextHelpersTests(unittest.TestCase):
    def test_canonical_keys_sorted_regardless_of_insertion(self):
        left = {"b": 1, "a": {"y": 2, "x": 3}}
        right = {"a": {"x": 3, "y": 2}, "b": 1}
        self.assertEqual(BUILD._canonical(left), BUILD._canonical(right))
        self.assertEqual(BUILD._canonical(left), '{"a":{"x":3,"y":2},"b":1}')

    def test_canonical_emits_non_ascii_raw(self):
        self.assertIn("caf\u00e9", BUILD._canonical({"text": "caf\u00e9"}))

    def test_norm_text_collapses_case_and_whitespace(self):
        self.assertEqual(BUILD.norm_text("  Hello \n\t WORLD "), "hello world")
        self.assertEqual(BUILD.norm_text(""), "")

    def test_trigrams_and_jaccard_invariants(self):
        self.assertEqual(BUILD.trigrams(""), set())
        self.assertEqual(BUILD.trigrams("ab"), {"ab"})
        self.assertEqual(BUILD.jaccard(set(), {"abc"}), 0.0)
        self.assertEqual(BUILD.jaccard({"abc"}, set()), 0.0)
        self.assertEqual(BUILD.jaccard({"aaa"}, {"zzz"}), 0.0)
        tris = BUILD.trigrams("deterministic ordering")
        self.assertEqual(BUILD.jaccard(tris, tris), 1.0)
        other = BUILD.trigrams("ordering deterministic")
        self.assertEqual(
            BUILD.jaccard(tris, other), BUILD.jaccard(other, tris)
        )

    def test_scrub_private_paths_longest_first_and_order_independent(self):
        prefixes = ("/home/exampleuser", "/home/exampleuser/project", "/home")
        text = "see /home/exampleuser/project/file.txt and /home/exampleuser/other"
        expected = BUILD._scrub_private_paths(text, prefixes)
        self.assertEqual(expected, "see ./file.txt and ./other")
        rng = random.Random(SEED)
        for _ in range(10):
            shuffled = list(prefixes)
            rng.shuffle(shuffled)
            self.assertEqual(
                BUILD._scrub_private_paths(text, tuple(shuffled)), expected
            )

    def test_scrub_private_paths_skips_tiny_prefixes(self):
        self.assertEqual(BUILD._scrub_private_paths("a/b", ("/", "x", "")), "a/b")

    def test_scrub_private_paths_rejects_non_string_prefix(self):
        with self.assertRaises(ValueError):
            BUILD._scrub_private_paths("text", ("/home/exampleuser", 7))

    def test_stable_dedupe_first_wins_and_canonical(self):
        rows = [
            {"b": 1, "a": 2},
            {"a": 2, "b": 1},
            {"a": 3},
            {"a": 2, "b": 1},
            {"a": 3},
        ]
        path = pathlib.Path("fixture.jsonl")
        result = BUILD._stable_dedupe(rows, path)
        self.assertEqual(result, [{"b": 1, "a": 2}, {"a": 3}])
        self.assertIs(result[0], rows[0])

    def test_stable_dedupe_rejects_non_string_prompt(self):
        with self.assertRaises(ValueError):
            BUILD._stable_dedupe([{"prompt": 42}], pathlib.Path("fixture.jsonl"))

    def test_resolve_generated_at_explicit_forms(self):
        self.assertEqual(
            BUILD._resolve_generated_at("2024-01-02T03:04:05Z"),
            "2024-01-02T03:04:05+00:00",
        )
        self.assertEqual(
            BUILD._resolve_generated_at("2024-01-02T03:04:05"),
            "2024-01-02T03:04:05+00:00",
        )
        with self.assertRaises(ValueError):
            BUILD._resolve_generated_at("not-a-timestamp")

    def test_resolve_generated_at_env_epoch(self):
        old = os.environ.get("SOURCE_DATE_EPOCH")
        os.environ["SOURCE_DATE_EPOCH"] = "86400"
        try:
            self.assertEqual(
                BUILD._resolve_generated_at(None), "1970-01-02T00:00:00+00:00"
            )
            os.environ["SOURCE_DATE_EPOCH"] = "not-an-int"
            with self.assertRaises(ValueError):
                BUILD._resolve_generated_at(None)
            os.environ["SOURCE_DATE_EPOCH"] = "999999999999999999999"
            with self.assertRaises(ValueError):
                BUILD._resolve_generated_at(None)
        finally:
            if old is None:
                os.environ.pop("SOURCE_DATE_EPOCH", None)
            else:
                os.environ["SOURCE_DATE_EPOCH"] = old


class LoadJsonlTests(unittest.TestCase):
    def test_missing_file_returns_empty_list(self):
        with tempfile.TemporaryDirectory() as td:
            missing = pathlib.Path(td) / "absent" / "bench.jsonl"
            self.assertEqual(BUILD.load_jsonl(missing), [])

    def test_empty_and_blank_only_files_return_empty_list(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            empty = base / "empty.jsonl"
            empty.write_text("", encoding="utf-8")
            self.assertEqual(BUILD.load_jsonl(empty), [])
            blanks = base / "blanks.jsonl"
            blanks.write_text("\n\n   \n", encoding="utf-8")
            self.assertEqual(BUILD.load_jsonl(blanks), [])

    def test_valid_rows_preserve_file_order_and_skip_blanks(self):
        rows = [{"id": "b", "prompt": "second"}, {"id": "a", "prompt": "first"}]
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "data.jsonl"
            path.write_text(
                "\n" + json.dumps(rows[0]) + "\n\n" + json.dumps(rows[1]) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(BUILD.load_jsonl(path), rows)
            self.assertEqual(BUILD.load_jsonl(path), BUILD.load_jsonl(path))

    def test_prompt_none_and_missing_prompt_allowed(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "data.jsonl"
            path.write_text(
                '{"id": "a", "prompt": null}\n{"id": "b"}\n', encoding="utf-8"
            )
            self.assertEqual(
                BUILD.load_jsonl(path), [{"id": "a", "prompt": None}, {"id": "b"}]
            )

    def test_malformed_json_line_reports_line_without_raw_content(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "data.jsonl"
            path.write_text(
                '{"id": "ok"}\n\n{"prompt": "SECRET_MARKER_TOKEN",}\n',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as caught:
                BUILD.load_jsonl(path)
            message = str(caught.exception)
            self.assertIn(":3", message)
            self.assertIn("data.jsonl", message)
            self.assertNotIn("SECRET_MARKER_TOKEN", message)
            self.assertNotIn(str(pathlib.Path(td)), message)

    def test_non_object_rows_rejected_with_line_number(self):
        for line in ('[1, 2]', '"just a string"', "42", "null", "true"):
            with self.subTest(line=line):
                with tempfile.TemporaryDirectory() as td:
                    path = pathlib.Path(td) / "data.jsonl"
                    path.write_text('{"id": "ok"}\n' + line + "\n", encoding="utf-8")
                    with self.assertRaises(ValueError) as caught:
                        BUILD.load_jsonl(path)
                    self.assertIn(":2", str(caught.exception))

    def test_non_string_prompt_rejected_with_line_number(self):
        for prompt in ("123", "true", '["x"]', '{"a": 1}'):
            with self.subTest(prompt=prompt):
                with tempfile.TemporaryDirectory() as td:
                    path = pathlib.Path(td) / "data.jsonl"
                    path.write_text('{"prompt": ' + prompt + "}\n", encoding="utf-8")
                    with self.assertRaises(ValueError) as caught:
                        BUILD.load_jsonl(path)
                    self.assertIn(":1", str(caught.exception))
                    self.assertIn("prompt", str(caught.exception))

    def test_invalid_utf8_rejected_as_value_error(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "data.jsonl"
            path.write_bytes(b'{"prompt": "\xff\xfe"}\n')
            with self.assertRaises(ValueError) as caught:
                BUILD.load_jsonl(path)
            self.assertIn("UTF-8", str(caught.exception))

    def test_directory_path_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                BUILD.load_jsonl(pathlib.Path(td))


class BuildPackCorpusTests(unittest.TestCase):
    def test_empty_layers_dir_yields_explicit_empty_corpus(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(pathlib.Path(td), "empty-pack")
            result = BUILD.build_pack_corpus(pack, seed=SEED)
            self.assertEqual(result["slug"], "empty-pack")
            self.assertEqual(result["examples"], [])
            self.assertEqual(result["train_examples"], 0)
            self.assertEqual(result["unseen_count"], 0)
            self.assertEqual(result["leaked_blocked"], 0)

    def test_pack_without_any_source_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            pack = pathlib.Path(td) / "source-less"
            pack.mkdir()
            with self.assertRaises(ValueError) as caught:
                BUILD.build_pack_corpus(pack)
            self.assertIn("no corpus source", str(caught.exception))

    def test_missing_pack_dir_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                BUILD.build_pack_corpus(pathlib.Path(td) / "ghost")

    def test_bool_seed_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(
                pathlib.Path(td), "seeded-pack", layers={"00.md": "body text here"}
            )
            with self.assertRaises(ValueError):
                BUILD.build_pack_corpus(pack, seed=True)

    def test_layer_files_consumed_in_sorted_name_order(self):
        layers = {
            "02-third.md": "third body",
            "00-first.md": "first body",
            "01-second.md": "second body",
        }
        rng = random.Random(SEED)
        order = list(range(len(layers)))
        rng.shuffle(order)
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(pathlib.Path(td), "layered-pack", layers=layers,
                              create_order=order)
            result = BUILD.build_pack_corpus(pack)
            sources = [e["source"] for e in result["examples"]]
            self.assertEqual(
                sources,
                ["layers/00-first.md", "layers/01-second.md", "layers/02-third.md"],
            )

    def test_empty_layer_file_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(
                pathlib.Path(td), "hollow-pack", layers={"00.md": "   \n"}
            )
            with self.assertRaises(ValueError):
                BUILD.build_pack_corpus(pack)

    def test_seed_does_not_change_corpus_content(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(
                pathlib.Path(td), "stable-pack",
                layers={"00.md": "stable body", "01.md": "more stable body"},
            )
            first = BUILD.build_pack_corpus(pack, seed=0)
            second = BUILD.build_pack_corpus(pack, seed=999)
            self.assertEqual(first, second)

    def test_shuffled_dev_rows_and_results_give_identical_examples(self):
        dev_rows = [
            {"id": "b-task", "prompt": "bravo prompt about sorting widgets"},
            {"id": "a-task", "prompt": "alpha prompt about counting gadgets"},
            {"id": "c-task", "prompt": "charlie prompt about tracing sprockets"},
        ]
        results = [
            {"id": "b-task", "passed": True, "response": "bravo answer"},
            {"id": "a-task", "passed": True, "response": "alpha answer"},
            {"id": "c-task", "passed": True, "response": "charlie answer"},
            {"id": "a-task", "passed": False, "response": "wrong alpha answer"},
        ]
        receipt = {"adapted": {"results": results}}
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(
                pathlib.Path(td), "shuffle-pack",
                layers={"00.md": "invariant body for shuffle pack"},
                dev=dev_rows, receipt=receipt,
            )
            first = BUILD.build_pack_corpus(pack)
            rng = random.Random(SEED)
            shuffled_dev = list(dev_rows)
            shuffled_results = list(results)
            rng.shuffle(shuffled_dev)
            rng.shuffle(shuffled_results)
            _write_jsonl(pack / "bench" / "dev.jsonl", shuffled_dev)
            (pack / "EVAL-RECEIPT-dev.json").write_text(
                json.dumps({"adapted": {"results": shuffled_results}}),
                encoding="utf-8",
            )
            second = BUILD.build_pack_corpus(pack)
            self.assertEqual(first, second)
            sources = [e["source"] for e in first["examples"]]
            self.assertEqual(
                sources,
                [
                    "layers/00.md",
                    "dev_verified:a-task",
                    "dev_verified:b-task",
                    "dev_verified:c-task",
                ],
            )

    def test_dev_prompt_matching_unseen_is_blocked(self):
        leaked_prompt = "exact unseen prompt about purple elephants dancing"
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(
                pathlib.Path(td), "fenced-pack",
                layers={"00.md": "invariant body for fenced pack"},
                unseen=[{"id": "u1", "prompt": leaked_prompt}],
                dev=[{"id": "d1", "prompt": leaked_prompt}],
                receipt={"adapted": {"results": [
                    {"id": "d1", "passed": True, "response": "leaked answer"},
                ]}},
            )
            result = BUILD.build_pack_corpus(pack)
            self.assertEqual(result["unseen_count"], 1)
            self.assertEqual(result["leaked_blocked"], 1)
            self.assertEqual(result["train_examples"], 1)
            self.assertEqual(result["examples"][0]["source"], "layers/00.md")

    def test_passed_result_without_dev_task_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(
                pathlib.Path(td), "orphan-pack",
                layers={"00.md": "invariant body"},
                dev=[{"id": "known", "prompt": "known prompt text"}],
                receipt={"adapted": {"results": [
                    {"id": "ghost", "passed": True, "response": "orphan answer"},
                ]}},
            )
            with self.assertRaises(ValueError):
                BUILD.build_pack_corpus(pack)

    def test_non_boolean_verdict_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(
                pathlib.Path(td), "verdict-pack",
                layers={"00.md": "invariant body"},
                dev=[{"id": "d1", "prompt": "some distinct dev prompt"}],
                receipt={"adapted": {"results": [
                    {"id": "d1", "passed": "yes", "response": "maybe answer"},
                ]}},
            )
            with self.assertRaises(ValueError):
                BUILD.build_pack_corpus(pack)

    def test_malformed_unseen_jsonl_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            pack = _make_pack(
                pathlib.Path(td), "broken-pack", layers={"00.md": "invariant body"}
            )
            bad = pack / "bench" / "unseen.jsonl"
            bad.parent.mkdir(parents=True, exist_ok=True)
            bad.write_text('{"id": "u1",}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                BUILD.build_pack_corpus(pack)


class BuildMainTests(unittest.TestCase):
    def setUp(self):
        self._old_epoch = os.environ.pop("SOURCE_DATE_EPOCH", None)

    def tearDown(self):
        if self._old_epoch is not None:
            os.environ["SOURCE_DATE_EPOCH"] = self._old_epoch

    def test_empty_root_refused_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "root"
            root.mkdir()
            out_dir = pathlib.Path(td) / "out"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = BUILD.main(
                    ["--root", str(root), "--out-dir", str(out_dir), "--seed", "3"]
                )
            self.assertEqual(code, 2)
            self.assertIn("no pack manifests", stderr.getvalue())
            self.assertFalse(out_dir.exists())

    def test_successful_build_is_byte_identical_across_reruns(self):
        fixture_slugs = ["zeta-fixture", "alpha-fixture"]
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "root"
            root.mkdir()
            rng = random.Random(SEED)
            creation = list(fixture_slugs)
            rng.shuffle(creation)
            for slug in creation:
                _make_pack(root, slug, layers={"00-rules.md": "body for " + slug})
            out_one = base / "out-one"
            out_two = base / "out-two"
            stdout_one = io.StringIO()
            with contextlib.redirect_stdout(stdout_one):
                code_one = BUILD.main(
                    ["--root", str(root), "--out-dir", str(out_one), "--seed", "7"]
                )
            stdout_two = io.StringIO()
            with contextlib.redirect_stdout(stdout_two):
                code_two = BUILD.main(
                    ["--root", str(root), "--out-dir", str(out_two), "--seed", "7"]
                )
            self.assertEqual(code_one, 0)
            self.assertEqual(code_two, 0)
            manifest_one = (out_one / "corpus_manifest.json").read_bytes()
            manifest_two = (out_two / "corpus_manifest.json").read_bytes()
            self.assertEqual(manifest_one, manifest_two)
            summary = json.loads(manifest_one)
            self.assertEqual(summary["seed"], 7)
            self.assertEqual(summary["total_packs"], len(fixture_slugs))
            self.assertEqual(
                [p["slug"] for p in summary["packs"]], sorted(fixture_slugs)
            )
            for slug in fixture_slugs:
                one = (out_one / (slug + ".train.jsonl")).read_bytes()
                two = (out_two / (slug + ".train.jsonl")).read_bytes()
                self.assertEqual(one, two)
                self.assertTrue(one.strip())
            self.assertNotIn(str(base), manifest_one.decode("utf-8"))

    def test_slug_mismatch_refused_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            root = base / "root"
            root.mkdir()
            pack = _make_pack(root, "real-name", layers={"00.md": "body text"})
            (pack / "manifest.json").write_text(
                json.dumps({"slug": "different-name"}), encoding="utf-8"
            )
            out_dir = base / "out"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = BUILD.main(["--root", str(root), "--out-dir", str(out_dir)])
            self.assertEqual(code, 2)
            self.assertFalse(out_dir.exists())


class OptionalDependencyTests(unittest.TestCase):
    @unittest.skipUnless(
        importlib.util.find_spec("torch") is None,
        "torch is present; the missing-dependency path is not applicable",
    )
    def test_load_base_model_without_torch_raises_runtime_error(self):
        with self.assertRaises(RuntimeError):
            TRAIN.load_base_model("some-model", use_4bit=False)


if __name__ == "__main__":
    unittest.main()
