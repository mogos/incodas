"""Tests for holdout_index.HoldoutIndex. Synthetic fixtures only."""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

try:
    from sidora.holdout_index import HoldoutIndex
except ImportError:
    from holdout_index import HoldoutIndex

# 20 distinct words; a 13-word slice shared with a query is an overlap.
WORDS = [f"w{i}" for i in range(20)]
PROMPT = " ".join(WORDS)
SEALED_TEXT = " ".join(f"s{i}" for i in range(20))


def _write(path: Path, rows: list[object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


def _basic_root(root: Path) -> None:
    _write(
        root / "pack-a" / "bench" / "unseen.jsonl",
        [{"prompt": PROMPT, "answer": "ref alpha beta gamma delta"}],
    )
    _write(
        root / "pack-b" / "bench" / "unseen_extra.jsonl",
        [{"prompt": SEALED_TEXT.replace("s", "t")}],
    )


class HoldoutIndexTests(unittest.TestCase):
    def _index(self, build) -> HoldoutIndex:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            build(root)
            return HoldoutIndex.from_root(root)

    def test_exact_prompt_and_casefold_whitespace(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _basic_root(root)
            index = HoldoutIndex.from_root(root)
            self.assertTrue(index.overlaps(PROMPT))
            loud = "  " + PROMPT.upper().replace(" ", "  ") + " "
            self.assertTrue(index.overlaps(loud))
            loud_sealed_style = SEALED_TEXT.upper()
            self.assertFalse(index.overlaps(loud_sealed_style))

    def test_13_word_window_at_any_offset(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _basic_root(root)
            index = HoldoutIndex.from_root(root)
            for start in range(len(WORDS) - 13 + 1):
                query = " ".join(WORDS[start : start + 13])
                self.assertTrue(index.overlaps(query), f"start={start}")
            padded = "lead " + " ".join(WORDS[3:16]) + " trail"
            self.assertTrue(index.overlaps(padded))

    def test_12_words_and_unrelated_text_do_not_overlap(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _basic_root(root)
            index = HoldoutIndex.from_root(root)
            self.assertFalse(index.overlaps(" ".join(WORDS[:12])))
            self.assertFalse(index.overlaps(" ".join(f"x{i}" for i in range(20))))
            self.assertFalse(index.overlaps("short prompt here"))

    def test_reference_answer_field_is_indexed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _basic_root(root)
            index = HoldoutIndex.from_root(root)
            self.assertTrue(index.has_prompt("ref alpha beta gamma delta"))
            self.assertTrue(index.overlaps("REF  ALPHA beta gamma delta"))
            long_answer = " ".join(f"a{i}" for i in range(20))
            _write(
                root / "pack-c" / "bench" / "unseen.jsonl",
                [{"prompt": "unique short prompt", "references": [long_answer]}],
            )
            index2 = HoldoutIndex.from_root(root)
            self.assertTrue(index2.overlaps(" ".join(f"a{i}" for i in range(5, 18))))
            _write(
                root / "pack-d" / "bench" / "unseen.jsonl",
                [{"prompt": "another unique prompt", "expected_answer": long_answer}],
            )
            self.assertTrue(HoldoutIndex.from_root(root).has_prompt(long_answer))

    def test_direct_constructor_and_empty_corpus(self):
        index = HoldoutIndex([PROMPT])
        self.assertTrue(index.overlaps(" ".join(WORDS[2:15])))
        self.assertFalse(index.overlaps(" ".join(WORDS[:12])))
        with self.assertRaises(ValueError):
            HoldoutIndex([])
        with self.assertRaises(TypeError):
            HoldoutIndex(PROMPT)  # type: ignore[arg-type]

    def test_punctuation_separates_words(self):
        index = self._index(_basic_root)
        query = ", ".join(WORDS[4:17])
        self.assertTrue(index.overlaps(query))

    def test_cross_pack_window(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(
                root / "one" / "bench" / "unseen.jsonl",
                [{"prompt": " ".join(f"a{i}" for i in range(20))}],
            )
            _write(
                root / "two" / "bench" / "unseen.jsonl",
                [{"prompt": " ".join(f"b{i}" for i in range(20))}],
            )
            _write(
                root / "two" / "bench" / "unseen_2.jsonl",
                [{"prompt": " ".join(f"c{i}" for i in range(20))}],
            )
            index = HoldoutIndex.from_root(root)
            self.assertTrue(index.overlaps("c3 c4 c5 c6 c7 c8 c9 c10 c11 c12 c13 c14 c15"))
            self.assertTrue(index.overlaps("a0 a1 a2 a3 a4 a5 a6 a7 a8 a9 a10 a11 a12"))

    def test_sealed_file_with_valid_sha256(self):
        for text, digest_text in ((SEALED_TEXT, SEALED_TEXT),):
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                _basic_root(root)
                digest = hashlib.sha256(digest_text.encode()).hexdigest()
                _write(root / "sealed_holdouts_text.jsonl", [{"text": text, "sha256": digest}])
                index = HoldoutIndex.from_root(root)
                self.assertTrue(index.overlaps(SEALED_TEXT))
                self.assertTrue(
                    index.overlaps(" ".join(f"s{i}" for i in range(2, 15)))
                )
                self.assertTrue(index.overlaps(SEALED_TEXT.upper()))

    def test_sealed_sha256_of_normalized_text_accepted(self):
        noisy = "  " + SEALED_TEXT.upper().replace(" ", "  ") + " "
        digest = hashlib.sha256((" ".join(SEALED_TEXT.split())).encode()).hexdigest()
        index = self._index(
            lambda root: (
                _basic_root(root),
                _write(
                    root / "sealed_holdouts_text.jsonl",
                    [{"text": noisy, "sha256": digest}],
                ),
            )
        )
        self.assertTrue(index.overlaps(SEALED_TEXT))

    def test_sealed_only_root_is_valid(self):
        index = self._index(
            lambda root: _write(
                root / "sealed_holdouts_text.jsonl", [{"text": SEALED_TEXT}]
            )
        )
        self.assertTrue(index.overlaps(SEALED_TEXT))

    def test_bad_sha256_rejected(self):
        with self.assertRaisesRegex(ValueError, "sha256"):
            self._index(
                lambda root: (
                    _basic_root(root),
                    _write(
                        root / "sealed_holdouts_text.jsonl",
                        [{"text": SEALED_TEXT, "sha256": "0" * 64}],
                    ),
                )
            )

    def test_malformed_sha256_rejected(self):
        for bad in ("nothex", 123):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, "sha256"):
                    self._index(
                        lambda root: (
                            _basic_root(root),
                            _write(
                                root / "sealed_holdouts_text.jsonl",
                                [{"text": SEALED_TEXT, "sha256": bad}],
                            ),
                        )
                    )

    def test_missing_or_empty_root(self):
        with self.assertRaises(ValueError):
            HoldoutIndex.from_root(Path("/nonexistent-holdout-root-zzz"))
        with self.assertRaises(ValueError):
            self._index(lambda root: None)
        with self.assertRaises(TypeError):
            HoldoutIndex.from_root("not-a-path")  # type: ignore[arg-type]

    def test_file_as_root_rejected(self):
        with TemporaryDirectory() as tmp:
            file_root = Path(tmp) / "file.jsonl"
            file_root.write_text("{}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                HoldoutIndex.from_root(file_root)

    def test_bad_prompts_rejected(self):
        cases = [
            [{"answer": "no prompt here"}],
            [{"prompt": ""}],
            [{"prompt": "   "}],
            [{"prompt": 42}],
            [{"prompt": None}],
            [{"prompt": ["a", "b"]}],
        ]
        for rows in cases:
            with self.subTest(rows=rows):
                with self.assertRaises(ValueError):
                    self._index(
                        lambda root, rows=rows: _write(
                            root / "p" / "bench" / "unseen.jsonl", rows
                        )
                    )

    def test_bad_reference_field_rejected(self):
        with self.assertRaises(ValueError):
            self._index(
                lambda root: _write(
                    root / "p" / "bench" / "unseen.jsonl",
                    [{"prompt": PROMPT, "answer": 42}],
                )
            )

    def test_bad_sealed_text_rejected(self):
        cases = [
            [{"prompt": PROMPT}],
            [{"text": ""}],
            [{"text": "  "}],
            [{"text": 7}],
        ]
        for rows in cases:
            with self.subTest(rows=rows):
                with self.assertRaises(ValueError):
                    self._index(
                        lambda root, rows=rows: (
                            _basic_root(root),
                            _write(root / "sealed_holdouts_text.jsonl", rows),
                        )
                    )

    def test_invalid_json_and_non_object_lines_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "p" / "bench" / "unseen.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text('{"prompt": "ok one"}\nnot json\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid JSON"):
                HoldoutIndex.from_root(root)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "p" / "bench" / "unseen.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text('["not", "an", "object"]\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "JSON object"):
                HoldoutIndex.from_root(root)

    def test_blank_lines_skipped_and_empty_file_alone_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "p" / "bench" / "unseen.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text("\n" + json.dumps({"prompt": PROMPT}) + "\n\n", encoding="utf-8")
            self.assertTrue(HoldoutIndex.from_root(root).overlaps(PROMPT))
        with self.assertRaises(ValueError):
            self._index(
                lambda root: (root / "p" / "bench").mkdir(parents=True)
                or (root / "p" / "bench" / "unseen.jsonl").write_text("", encoding="utf-8")
            )

    def test_no_truncation_long_text(self):
        long_words = [f"v{i}" for i in range(5000)]
        index = self._index(
            lambda root: _write(
                root / "p" / "bench" / "unseen.jsonl",
                [{"prompt": " ".join(long_words)}],
            )
        )
        tail = " ".join(long_words[-13:])
        self.assertTrue(index.overlaps(tail))
        self.assertTrue(index.overlaps(" ".join(long_words[2500:2513])))

    def test_unicode_normalization(self):
        full_width = "Ｗ０ Ｗ１ Ｗ２ Ｗ３ Ｗ４ Ｗ５ Ｗ６ Ｗ７ Ｗ８ Ｗ９ Ｗ１０ Ｗ１１ Ｗ１２"
        index = self._index(
            lambda root: _write(
                root / "p" / "bench" / "unseen.jsonl", [{"prompt": PROMPT}]
            )
        )
        # Full-width forms normalize away; exact prompt still matches.
        index2 = self._index(
            lambda root: _write(
                root / "p" / "bench" / "unseen.jsonl", [{"prompt": full_width}]
            )
        )
        self.assertTrue(index2.overlaps(PROMPT))
        self.assertTrue(index.overlaps("W0 W1 W2 W3 W4 W5 W6 W7 W8 W9 W10 W11 W12"))

    def test_size_reflects_windows(self):
        index = self._index(_basic_root)
        self.assertGreaterEqual(index.size, 8)

    def test_non_string_query_rejected(self):
        index = self._index(_basic_root)
        with self.assertRaises(TypeError):
            index.overlaps(42)  # type: ignore[arg-type]

    def test_unsafe_symlink_rejected(self):
        for kind in ("unseen", "sealed"):
            with self.subTest(kind=kind), TemporaryDirectory() as outside, TemporaryDirectory() as tmp:
                root = Path(tmp)
                outside_file = Path(outside) / "evil.jsonl"
                outside_file.write_text(
                    json.dumps({"prompt": PROMPT}) + "\n", encoding="utf-8"
                )
                if kind == "unseen":
                    bench = root / "p" / "bench"
                    bench.mkdir(parents=True)
                    try:
                        (bench / "unseen.jsonl").symlink_to(outside_file)
                    except (OSError, NotImplementedError):
                        self.skipTest("symlinks unavailable")
                    with self.assertRaisesRegex(ValueError, "symlink|escapes"):
                        HoldoutIndex.from_root(root)
                else:
                    _basic_root(root)
                    try:
                        (root / "sealed_holdouts_text.jsonl").symlink_to(outside_file)
                    except (OSError, NotImplementedError):
                        self.skipTest("symlinks unavailable")
                    with self.assertRaisesRegex(ValueError, "symlink|escapes"):
                        HoldoutIndex.from_root(root)


if __name__ == "__main__":
    unittest.main()
