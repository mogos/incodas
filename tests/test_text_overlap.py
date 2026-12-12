import random
import re
import time
import unicodedata
import unittest

from sidora.text_overlap import OverlapIndex, normalize_prompt


def ref_normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def ref_tokens(text):
    return re.findall(r"[a-z0-9]+", ref_normalized(text))


def ref_window_set(texts):
    windows = set()
    for text in texts:
        tokens = ref_tokens(text)
        for start in range(len(tokens) - 12):
            windows.add(tuple(tokens[start : start + 13]))
    return windows


def ref_overlaps(windows, text):
    tokens = ref_tokens(text)
    return any(
        tuple(tokens[start : start + 13]) in windows
        for start in range(len(tokens) - 12)
    )


def raw_from_tokens(tokens, rng):
    separator = rng.choice([" ", "  ", "\t", ", ", " - ", "_"])
    text = separator.join(tokens)
    if rng.random() < 0.3:
        text = text.upper()
    return text


class TestNormalizePrompt(unittest.TestCase):
    def test_nfkc_casefold_and_whitespace(self):
        self.assertEqual(
            normalize_prompt("  ＡＢＣ\tStraße\nﬁle  "), "abc strasse file"
        )
        self.assertEqual(normalize_prompt("Café   NAÏVE"), "café naïve")
        self.assertEqual(normalize_prompt("a b c\r\nd"), "a b c d")
        self.assertEqual(normalize_prompt("Hello,  WORLD!"), "hello, world!")
        self.assertEqual(normalize_prompt("Kelvin"), "kelvin")

    def test_blank_strings(self):
        self.assertEqual(normalize_prompt(""), "")
        self.assertEqual(normalize_prompt(" \t\n"), "")

    def test_type_errors(self):
        for value in (None, 123, b"text", ["text"]):
            with self.subTest(value=repr(value)):
                with self.assertRaises(TypeError):
                    normalize_prompt(value)


class TestOverlapIndexBasics(unittest.TestCase):
    def setUp(self):
        self.doc1 = (
            "The quick brown fox jumps over the lazy dog "
            "near the river bank today"
        )
        self.doc2 = "Short prompt"
        self.doc3 = (
            "Pack my box with five dozen liquor jugs "
            "and then check the result carefully"
        )
        self.index = OverlapIndex([self.doc1, self.doc2, self.doc3])

    def test_size_counts_distinct_windows(self):
        self.assertEqual(self.index.size, 4)
        self.assertGreater(self.index.size, 0)
        duplicate = OverlapIndex([self.doc1, "  " + self.doc1.upper() + "\n"])
        self.assertEqual(duplicate.size, 2)
        repeated = OverlapIndex([" ".join(["same"] * 20)])
        self.assertEqual(repeated.size, 1)

    def test_has_prompt_is_exact_after_normalization(self):
        self.assertTrue(self.index.has_prompt("  SHORT\tprompt "))
        self.assertTrue(self.index.has_prompt(self.doc1.upper()))
        self.assertFalse(self.index.has_prompt(self.doc1 + "."))
        self.assertFalse(self.index.has_prompt("not indexed"))
        self.assertFalse(self.index.has_prompt("   "))

    def test_overlaps_uses_tokens_rather_than_punctuation(self):
        self.assertTrue(self.index.overlaps(self.doc1))
        self.assertTrue(self.index.overlaps(self.doc1 + "."))
        self.assertTrue(
            self.index.overlaps(
                "prefix: the quick brown fox jumps over "
                "the lazy dog near the river bank"
            )
        )
        self.assertFalse(
            self.index.overlaps(
                "the quick brown fox jumps over the lazy dog near the river"
            )
        )
        self.assertTrue(
            self.index.overlaps(
                "THE QUICK BROWN FOX JUMPS OVER THE LAZY DOG NEAR THE RIVER BANK"
            )
        )

    def test_twelve_shared_words_do_not_overlap(self):
        query = (
            "the quick brown fox jumps over the lazy dog "
            "near the river elsewhere"
        )
        self.assertFalse(self.index.overlaps(query))

    def test_short_only_index_has_no_windows(self):
        index = OverlapIndex(["only three words"])
        self.assertEqual(index.size, 0)
        self.assertTrue(index.has_prompt("ONLY   THREE WORDS"))
        self.assertFalse(index.overlaps("only three words"))

    def test_empty_pool_and_type_failure_cases(self):
        for texts in ([], ["", " \t\n"], iter(())):
            with self.subTest(texts=repr(texts)):
                with self.assertRaises(ValueError):
                    OverlapIndex(texts)
        with self.assertRaises(TypeError):
            OverlapIndex(None)
        with self.assertRaises(TypeError):
            OverlapIndex("one single string")
        with self.assertRaises(TypeError):
            OverlapIndex(["valid prompt text", 42])
        with self.assertRaises(TypeError):
            self.index.has_prompt(None)
        with self.assertRaises(TypeError):
            self.index.overlaps(123)


class TestOffsetsAndAnchorFalsePositives(unittest.TestCase):
    def test_every_start_length_and_prefix_offset(self):
        tokens = [f"w{i:02d}" for i in range(45)]
        index = OverlapIndex([" ".join(tokens)])
        self.assertEqual(index.size, len(tokens) - 12)
        for start in range(len(tokens)):
            for length in (1, 7, 12, 13, 14, 20):
                piece = tokens[start : start + length]
                if not piece:
                    continue
                expected = len(piece) >= 13
                with self.subTest(start=start, length=length):
                    self.assertEqual(index.overlaps(" ".join(piece)), expected)
                    prefixed = [f"p{i}" for i in range(6)] + piece
                    self.assertEqual(
                        index.overlaps(" ".join(prefixed)), expected
                    )

    def test_mutating_any_word_in_a_window_breaks_overlap(self):
        tokens = [f"w{i:02d}" for i in range(30)]
        index = OverlapIndex([" ".join(tokens)])
        for start in range(len(tokens) - 12):
            for position in range(13):
                query = tokens[start : start + 13]
                query[position] = "mutant999"
                with self.subTest(start=start, position=position):
                    self.assertFalse(index.overlaps(" ".join(query)))


class TestRandomizedReference(unittest.TestCase):
    def test_random_corpus_queries_match_exhaustive_reference(self):
        rng = random.Random(12345)
        vocab = [f"v{i}" for i in range(36)] + ["alpha", "beta", "gamma", "delta"]

        corpus_tokens = []
        corpus = []
        for _ in range(40):
            length = rng.choice([0, 1, 6, 12, 13, 18, 25, 40])
            tokens = [rng.choice(vocab) for _ in range(length)]
            corpus_tokens.append(tokens)
            corpus.append(raw_from_tokens(tokens, rng))

        windows = ref_window_set(corpus)
        ref_prompts = {
            ref_normalized(text) for text in corpus if ref_normalized(text)
        }
        index = OverlapIndex(corpus)
        self.assertEqual(index.size, len(windows))

        queries = []
        for tokens in corpus_tokens:
            for start in range(len(tokens)):
                for length in (12, 13, 17):
                    piece = tokens[start : start + length]
                    if not piece:
                        continue
                    prefix = [rng.choice(vocab) for _ in range(rng.randrange(4))]
                    suffix = [rng.choice(vocab) for _ in range(rng.randrange(4))]
                    queries.append(raw_from_tokens(prefix + piece + suffix, rng))
                    if len(piece) >= 13:
                        mutated = list(piece)
                        mutated[rng.randrange(len(mutated))] = "zzmutant"
                        queries.append(raw_from_tokens(mutated, rng))

        for _ in range(200):
            length = rng.choice([0, 1, 12, 13, 20, 30])
            tokens = [rng.choice(vocab) for _ in range(length)]
            queries.append(raw_from_tokens(tokens, rng))

        self.assertGreater(len(queries), 500)
        for query in queries:
            with self.subTest(query=query):
                self.assertEqual(
                    index.overlaps(query), ref_overlaps(windows, query)
                )

        prompt_checks = []
        for text in corpus:
            prompt_checks.append(text)
            prompt_checks.append("  " + text.upper() + " \n")
            prompt_checks.append(text + ".")
        for text in prompt_checks:
            with self.subTest(text=text):
                self.assertEqual(
                    index.has_prompt(text), ref_normalized(text) in ref_prompts
                )


class TestUnicodeAndLongTails(unittest.TestCase):
    def test_fullwidth_text_matches_after_nfkc(self):
        ascii_text = (
            "alpha beta gamma delta epsilon zeta eta theta "
            "iota kappa lambda mu nu"
        )
        fullwidth = "".join(
            chr(ord(char) + 0xFEE0) if "a" <= char <= "z" else char
            for char in ascii_text
        )
        index = OverlapIndex([fullwidth])
        self.assertTrue(index.has_prompt(ascii_text))
        self.assertTrue(index.overlaps(ascii_text))

    def test_unicode_separators_and_accents(self):
        index = OverlapIndex(
            [
                "alpha beta gamma delta epsilon zeta eta theta "
                "iota kappa lambda café omega"
            ]
        )
        self.assertTrue(
            index.overlaps(
                "alpha、beta_gamma/delta epsilon zeta eta theta "
                "iota kappa lambda caf omega"
            )
        )
        self.assertFalse(
            index.overlaps(
                "alpha beta gamma delta epsilon zeta eta theta "
                "iota kappa lambda cafe omega"
            )
        )
        self.assertTrue(index.has_prompt("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda café omega".replace("café", "café")))

    def test_long_tail_positive_and_negative_queries(self):
        tokens = [f"t{i}" for i in range(6000)]
        index = OverlapIndex([" ".join(tokens)])
        self.assertEqual(index.size, len(tokens) - 12)

        tail = tokens[-13:]
        self.assertTrue(index.overlaps(" ".join(tail)))

        prefix = [f"p{i}" for i in range(100)]
        self.assertTrue(index.overlaps(" ".join(prefix + tail)))

        long_prefix = [f"p{i}" for i in range(5000)]
        self.assertTrue(index.overlaps(" ".join(long_prefix + tail)))

        for position in (0, 6, 12):
            mutated_tail = list(tail)
            mutated_tail[position] = "mutant999"
            with self.subTest(position=position):
                self.assertFalse(index.overlaps(" ".join(mutated_tail)))
                self.assertFalse(
                    index.overlaps(" ".join(long_prefix + mutated_tail))
                )


class TestScaleAndSpeed(unittest.TestCase):
    def test_large_random_workload_matches_reference_within_budget(self):
        rng = random.Random(98765)
        vocab = [f"word{i}" for i in range(600)]
        corpus_tokens = [
            [rng.choice(vocab) for _ in range(45)] for _ in range(5000)
        ]
        corpus = [" ".join(tokens) for tokens in corpus_tokens]

        query_tokens = []
        for _ in range(1000):
            tokens = rng.choice(corpus_tokens)
            start = rng.randrange(0, len(tokens) - 19)
            prefix = [rng.choice(vocab) for _ in range(rng.randrange(4))]
            query_tokens.append(prefix + tokens[start : start + 20])
        for _ in range(1000):
            query_tokens.append([rng.choice(vocab) for _ in range(25)])
        queries = [" ".join(tokens) for tokens in query_tokens]

        windows = ref_window_set(corpus)
        expected = [ref_overlaps(windows, query) for query in queries]

        started = time.perf_counter()
        index = OverlapIndex(corpus)
        results = [index.overlaps(query) for query in queries]
        elapsed = time.perf_counter() - started

        self.assertEqual(results, expected)
        self.assertEqual(index.size, len(windows))
        self.assertLess(elapsed, 10.0)
        print(
            f"scale workload: build plus {len(queries)} queries "
            f"in {elapsed:.3f}s, size={index.size}"
        )


if __name__ == "__main__":
    unittest.main()
