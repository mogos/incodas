"""Scaling and boundary property tests for prose_ai_check_oracle.

Hermetic stdlib unittest suite for run_oracle dispatching on
oracle_kind == "prose_ai_check_oracle" in tools/incodafab.py, loaded
through importlib exactly as the sibling suites load it.

Distinct from tests/test_prose_ai_check_boundary.py, this file pins
scaling behaviour of the real thresholds read from source:
defaults min_words=200 and max_words=2500, custom BASE min_words=60,
paragraphs need at least 8 whitespace tokens to count, and a hard
floor of 8 sentences after the paragraph gate.

Coverage: empty and whitespace-only inputs at several scales,
single character and single word inputs, word counts one below, at,
and one above every discovered threshold (60, 200, 2500, and small
custom floors/caps plus 10x multiples), unicode/CJK/emoji text under
the ASCII tokenizer, repeated-word long inputs completing
deterministically, repeated calls returning equal results, seeded
differential checks against an independent word-count oracle, and
receipt hygiene: no absolute host paths and no U+2014 anywhere.

No literal em dash character appears in this file; chr(8212) is used.
"""

import copy
import importlib.util
import pathlib
import random
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "incodafab.py"

_spec = importlib.util.spec_from_file_location("incodafab_under_test", TOOL)
INCODAFAB = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(INCODAFAB)

EM_DASH = chr(8212)
EN_DASH = chr(8211)

WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")


def wc(text):
    return len(WORD_RE.findall(text))


BASE_SPEC = {
    "min_words": 60,
    "max_words": 2500,
    "min_paragraphs": 3,
    "max_ai_lexicon": 0,
    "max_mirrors": 0,
    "min_burstiness_cv": 0.42,
    "min_sent_span": 14,
    "max_abstraction": 0.14,
    "min_specimen_per_100": 4.0,
    "max_aphorism_ratio": 0.25,
    "forbid_markdown_chrome": True,
}

RELAXED_SPEC = {
    "min_words": 10,
    "max_words": 100000,
    "min_paragraphs": 3,
    "max_ai_lexicon": 99,
    "max_mirrors": 99,
    "min_burstiness_cv": 0.0,
    "min_sent_span": 0,
    "max_abstraction": 1.0,
    "min_specimen_per_100": 0.0,
    "max_aphorism_ratio": 1.0,
    "min_opener_diversity": 0.0,
    "forbid_markdown_chrome": True,
}

_LONG_1 = (
    "Marta carried the heavy toolbox across wet gravel past the rusted bike "
    "and the oil drum toward the shed door while rain drummed the tin roof "
    "and diesel smell hung thick in the cold November air near Halifax harbor."
)
_LONG_2 = (
    "Leo laid the copper wire and the cracked glass dial beside the chipped "
    "mug and the greasy receipt on the scarred oak table under the swinging "
    "lamp and checked each brass screw with his thumbnail before coffee."
)
_LONG_3 = (
    "She wrote 14 volts and a date on the envelope with a blunt pencil and "
    "tucked it into her coat pocket beside the ticket stub and the folded "
    "receipt while soup rattled its lid on the stove."
)
CLEAN_PROSE = "\n\n".join(
    [
        "Marta reached for her wrench. " + _LONG_1 + " Rain hammered hard. "
        "She wiped grease from thumb with rag.",
        _LONG_2 + " Cold coffee sat untouched. Leo held the iron steady. "
        "Bread crumbs littered the scarred oak bench beside the mug.",
        "Static poured out! " + _LONG_3 + " Music came through rain. "
        "Marta laughed. Evening knocked boats against wet wood.",
    ]
)
CLEAN_PASS_DETAIL = "PROSE_AI_CHECK_PASS(w=161,cv=1.12,span=37,spec=22.4,abs=0.00,aph=0.00)"

OPENERS = [
    "Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot",
    "Golf", "Hotel", "India", "Juliet", "Kilo", "Lima",
]
FILLER = "hammer rain coffee copper wrench diesel brass gravel timber"


def run_prose(text, base=None, **overrides):
    spec = dict(BASE_SPEC if base is None else base)
    spec.update(overrides)
    task = {"oracle_kind": "prose_ai_check_oracle", "oracle_spec": spec}
    return INCODAFAB.run_oracle(task, text)


def sent(i):
    return OPENERS[i % len(OPENERS)] + " " + FILLER + "."


def prose(paragraphs, sents_per_para=3):
    out = []
    idx = 0
    for _ in range(paragraphs):
        block = []
        for _ in range(sents_per_para):
            block.append(sent(idx))
            idx += 1
        out.append(" ".join(block))
    return "\n\n".join(out)


def round_robin(n):
    buckets = [[], [], []]
    for i in range(n):
        buckets[i % 3].append(sent(i))
    return "\n\n".join(" ".join(b) for b in buckets if b)


class HygieneMixin:
    def assert_clean_detail(self, detail, planted=()):
        self.assertIsInstance(detail, str)
        self.assertNotIn(EM_DASH, detail)
        self.assertNotIn(EN_DASH, detail)
        self.assertNotIn("tempfile", detail)
        self.assertNotIn("/tmp/", detail)
        self.assertNotIn(str(ROOT), detail)
        self.assertNotRegex(detail, r"/home/[^/\s]+/")
        self.assertNotRegex(detail, r"[A-Za-z]:\\")
        for p in planted:
            if p:
                self.assertNotIn(p, detail)

    def assert_result_shape(self, result):
        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 2)
        self.assertIsInstance(result[0], bool)
        self.assert_clean_detail(result[1])


class EmptyAndSingletonScalingTests(HygieneMixin, unittest.TestCase):
    def test_empty_string_scales_to_same_too_short(self):
        for text in ("", " ", "   \t\t  ", "\n\n\n", " \n \r\n "):
            with self.subTest(text=repr(text)):
                ok, detail = run_prose(text)
                self.assertFalse(ok)
                self.assertEqual(detail, "too_short:0<60")
                self.assert_clean_detail(detail)

    def test_whitespace_only_repeated_1000x_still_zero_words(self):
        for text in (" \n\t ", chr(0x00A0), chr(0x2003), chr(0x3000), chr(0x200B), chr(0xFEFF)):
            with self.subTest(codepoint=hex(ord(text.strip() or " "[:1])) if text.strip(" \n\t") else hex(ord(text[0]))):
                scaled = text * 1000
                self.assertEqual(wc(scaled), 0)
                ok, detail = run_prose(scaled)
                self.assertFalse(ok)
                self.assertEqual(detail, "too_short:0<60")
                self.assert_clean_detail(detail)

    def test_single_character_inputs_count_by_tokenizer(self):
        for ch in ("a", "Z", "0", "!", "-", ".", ",", "'", chr(0x2603)):
            with self.subTest(ch=repr(ch)):
                self.assertEqual(wc(ch), 1 if ch.isascii() and ch.isalpha() else 0)
                ok, detail = run_prose(ch)
                self.assertFalse(ok)
                self.assertEqual(detail, "too_short:%d<60" % wc(ch))
                self.assert_clean_detail(detail)

    def test_single_word_variants_are_one_word(self):
        for text in ("word", "don't", "well-known", "'tis", "caf" + chr(0x00E9), "a" * 10000):
            with self.subTest(text=text[:12]):
                self.assertEqual(wc(text), 1)
                ok, detail = run_prose(text)
                self.assertFalse(ok)
                self.assertEqual(detail, "too_short:1<60")
                self.assert_clean_detail(detail)

    def test_single_word_scaled_by_repetition_crosses_floor(self):
        for k, expected in ((1, "too_short:1<60"), (59, "too_short:59<60"),
                            (60, "too_few_paragraphs:1<3"), (61, "too_few_paragraphs:1<3")):
            with self.subTest(k=k):
                ok, detail = run_prose("word " * k)
                self.assertFalse(ok)
                self.assertEqual(detail, expected)
                self.assert_clean_detail(detail)

    def test_empty_input_straddles_min_words_zero_one_two(self):
        for floor, expected in ((0, "too_few_paragraphs:0<3"), (1, "too_short:0<1"),
                                (2, "too_short:0<2")):
            with self.subTest(floor=floor):
                ok, detail = run_prose("", min_words=floor)
                self.assertFalse(ok)
                self.assertEqual(detail, expected)

    def test_empty_input_min_zero_and_paras_zero_hits_sentence_floor(self):
        ok, detail = run_prose("", min_words=0, min_paragraphs=0)
        self.assertFalse(ok)
        self.assertEqual(detail, "too_few_sentences:0<8")
        self.assert_clean_detail(detail)


class WordThresholdScalingTests(HygieneMixin, unittest.TestCase):
    def test_base_min_words_59_60_61_ladder(self):
        cases = {59: "too_short:59<60", 60: "too_few_paragraphs:1<3", 61: "too_few_paragraphs:1<3"}
        for k, expected in cases.items():
            with self.subTest(k=k):
                self.assertEqual(wc("word " * k), k)
                ok, detail = run_prose("word " * k)
                self.assertFalse(ok)
                self.assertEqual(detail, expected)

    def test_default_min_words_199_200_201_ladder(self):
        cases = {199: "too_short:199<200", 200: "too_few_paragraphs:1<3", 201: "too_few_paragraphs:1<3"}
        for k, expected in cases.items():
            with self.subTest(k=k):
                ok, detail = run_prose("word " * k, base={})
                self.assertFalse(ok)
                self.assertEqual(detail, expected)
                self.assert_clean_detail(detail)

    def test_default_max_words_2499_2500_2501_ladder(self):
        cases = {2499: "too_few_paragraphs:1<3", 2500: "too_few_paragraphs:1<3",
                 2501: "too_long:2501>2500"}
        for k, expected in cases.items():
            with self.subTest(k=k):
                ok, detail = run_prose("word " * k, base={})
                self.assertFalse(ok)
                self.assertEqual(detail, expected)

    def test_custom_small_min_words_two_three_four(self):
        for floor, expected in ((2, "too_few_sentences:0<8"), (3, "too_few_sentences:0<8"),
                                (4, "too_short:3<4")):
            with self.subTest(floor=floor):
                ok, detail = run_prose("alpha beta gamma", min_words=floor, min_paragraphs=0)
                self.assertFalse(ok)
                self.assertEqual(detail, expected)

    def test_custom_small_max_words_two_three_four(self):
        for cap, expected in ((2, "too_long:3>2"), (3, "too_few_sentences:0<8"),
                              (4, "too_few_sentences:0<8")):
            with self.subTest(cap=cap):
                ok, detail = run_prose("alpha beta gamma", min_words=0, max_words=cap,
                                        min_paragraphs=0)
                self.assertFalse(ok)
                self.assertEqual(detail, expected)

    def test_ten_times_min_and_ten_times_max_word_inputs(self):
        ok, detail = run_prose("word " * 600)
        self.assertFalse(ok)
        self.assertEqual(detail, "too_few_paragraphs:1<3")

        ok2, detail2 = run_prose("word " * 25000)
        self.assertFalse(ok2)
        self.assertEqual(detail2, "too_long:25000>2500")
        self.assert_clean_detail(detail2)

        ok3, detail3 = run_prose("word " * 25000, base=RELAXED_SPEC, min_paragraphs=99)
        self.assertFalse(ok3)
        self.assertEqual(detail3, "too_few_paragraphs:1<99")

    def test_accented_token_ladder_59_60_61(self):
        token = "caf" + chr(0x00E9) + " "
        cases = {59: "too_short:59<60", 60: "too_few_paragraphs:1<3", 61: "too_few_paragraphs:1<3"}
        for k, expected in cases.items():
            with self.subTest(k=k):
                text = token * k
                self.assertEqual(wc(text), k)
                ok, detail = run_prose(text)
                self.assertFalse(ok)
                self.assertEqual(detail, expected)

    def test_clean_prose_repetition_scaling_crosses_max(self):
        self.assertEqual(wc(CLEAN_PROSE), 161)
        ok, detail = run_prose(CLEAN_PROSE, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assertEqual(detail, CLEAN_PASS_DETAIL)

        ok2, detail2 = run_prose(("\n\n".join([CLEAN_PROSE] * 15)), require_substrings=["Halifax"])
        self.assertFalse(ok2)
        self.assertEqual(detail2, "low_opener_diversity:0.05")

        ok3, detail3 = run_prose(("\n\n".join([CLEAN_PROSE] * 16)), require_substrings=["Halifax"])
        self.assertFalse(ok3)
        self.assertEqual(detail3, "too_long:2576>2500")
        self.assert_clean_detail(detail3)

    def test_seeded_word_count_differential_sweep(self):
        rng = random.Random(20240229)
        for _ in range(120):
            k = rng.choice([0, 1, 2, 59, 60, 61, 100, 199, 200, 201, 2499, 2500, 2501, 5000])
            text = "word " * k
            n = wc(text)
            ok, detail = run_prose(text)
            if n < 60:
                self.assertEqual((ok, detail), (False, "too_short:%d<60" % n))
            elif n > 2500:
                self.assertEqual((ok, detail), (False, "too_long:%d>2500" % n))
            else:
                self.assertFalse(detail.startswith("too_short:"), detail)
                self.assertFalse(detail.startswith("too_long:"), detail)
            self.assert_clean_detail(detail)


class ParagraphSentenceScalingTests(HygieneMixin, unittest.TestCase):
    def test_sentence_ladder_six_seven_eight_relaxed(self):
        for n, expected_ok, expected_detail in (
            (6, False, "too_few_sentences:6<8"),
            (7, False, "too_few_sentences:7<8"),
            (8, True, "PROSE_AI_CHECK_PASS(w=80,cv=0.00,span=0,spec=70.0,abs=0.00,aph=0.00)"),
        ):
            with self.subTest(n=n):
                text = round_robin(n)
                self.assertEqual(wc(text), n * 10)
                ok, detail = run_prose(text, base=RELAXED_SPEC)
                self.assertEqual(ok, expected_ok, detail)
                self.assertEqual(detail, expected_detail)

    def test_sentence_scaling_sweep_zero_to_twelve(self):
        for n in range(0, 13):
            with self.subTest(n=n):
                ok, detail = run_prose(round_robin(n), base=RELAXED_SPEC)
                self.assertEqual(ok, n >= 8, detail)
                if n == 0:
                    self.assertEqual(detail, "too_short:0<10")
                elif n in (1, 2):
                    self.assertEqual(detail, "too_few_paragraphs:%d<3" % n)
                elif n < 8:
                    self.assertEqual(detail, "too_few_sentences:%d<8" % n)
                else:
                    self.assertEqual(
                        detail,
                        "PROSE_AI_CHECK_PASS(w=%d,cv=0.00,span=0,spec=70.0,abs=0.00,aph=0.00)" % (n * 10),
                    )
                self.assert_clean_detail(detail)

    def test_paragraph_ladder_one_two_three_relaxed(self):
        for p, expected in ((1, "too_few_paragraphs:1<3"), (2, "too_few_paragraphs:2<3")):
            with self.subTest(p=p):
                ok, detail = run_prose(prose(p), base=RELAXED_SPEC)
                self.assertFalse(ok)
                self.assertEqual(detail, expected)
        ok, detail = run_prose(prose(3), base=RELAXED_SPEC)
        self.assertTrue(ok, detail)
        self.assertEqual(
            detail, "PROSE_AI_CHECK_PASS(w=90,cv=0.00,span=0,spec=70.0,abs=0.00,aph=0.00)"
        )

    def test_paragraph_token_floor_seven_eight_nine(self):
        two = "\n\n".join(
            [" ".join(sent(i) for i in range(4)), " ".join(sent(i) for i in range(4, 8))]
        )
        cases = {
            7: (False, "too_few_paragraphs:2<3"),
            8: (True, "PROSE_AI_CHECK_PASS(w=88,cv=0.06,span=2,spec=63.6,abs=0.00,aph=0.00)"),
            9: (True, "PROSE_AI_CHECK_PASS(w=89,cv=0.03,span=1,spec=62.9,abs=0.00,aph=0.00)"),
        }
        for tok, (want_ok, expected) in cases.items():
            with self.subTest(tok=tok):
                text = two + "\n\n" + " ".join(["stone"] * tok) + "."
                self.assertEqual(wc(text), 80 + tok)
                ok, detail = run_prose(text, base=RELAXED_SPEC)
                self.assertEqual(ok, want_ok, detail)
                self.assertEqual(detail, expected)
                self.assert_clean_detail(detail)

    def test_paragraph_scaling_beyond_minimum_keeps_passing_relaxed(self):
        for p in (4, 5, 6):
            with self.subTest(p=p):
                ok, detail = run_prose(prose(p), base=RELAXED_SPEC)
                self.assertTrue(ok, detail)
                self.assertEqual(
                    detail,
                    "PROSE_AI_CHECK_PASS(w=%d,cv=0.00,span=0,spec=70.0,abs=0.00,aph=0.00)" % (p * 30),
                )


class UnicodeScalingTests(HygieneMixin, unittest.TestCase):
    def test_cjk_only_scaled_1000x_counts_zero(self):
        cjk = chr(0x4F60) + chr(0x597D) + chr(0x4E16) + chr(0x754C)
        text = (cjk + " ") * 1000
        self.assertEqual(wc(text), 0)
        ok, detail = run_prose(text)
        self.assertFalse(ok)
        self.assertEqual(detail, "too_short:0<60")
        self.assert_clean_detail(detail)

    def test_emoji_and_snowman_scaled_counts_zero(self):
        for token in (chr(0x1F600) + " ", chr(0x2603) + " ", chr(0x2728) * 3 + " "):
            with self.subTest(token=repr(token)):
                text = token * 1000
                self.assertEqual(wc(text), 0)
                ok, detail = run_prose(text)
                self.assertFalse(ok)
                self.assertEqual(detail, "too_short:0<60")

    def test_nonword_unicode_inserted_into_passing_prose_keeps_word_count(self):
        base_text = prose(3)
        ok0, detail0 = run_prose(base_text, base=RELAXED_SPEC)
        self.assertTrue(ok0, detail0)
        inserted = base_text.replace(
            "Alpha hammer",
            "Alpha " + chr(0x1F600) + chr(0x4F60) + chr(0x597D) + " hammer",
            1,
        )
        self.assertEqual(wc(inserted), wc(base_text))
        ok, detail = run_prose(inserted, base=RELAXED_SPEC)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, detail0)
        self.assert_clean_detail(detail)

    def test_accented_insertion_adds_ascii_fragment_word_and_passes_relaxed(self):
        text = prose(3).replace(
            "Alpha hammer", "Alpha caf" + chr(0x00E9) + " " + chr(0x4F60) + chr(0x597D) + " hammer", 1
        )
        self.assertEqual(wc(text), 91)
        ok, detail = run_prose(text, base=RELAXED_SPEC)
        self.assertTrue(ok, detail)
        self.assertEqual(
            detail, "PROSE_AI_CHECK_PASS(w=91,cv=0.03,span=1,spec=69.2,abs=0.00,aph=0.00)"
        )
        self.assert_clean_detail(detail)

    def test_unicode_heavy_repeated_prose_scales_deterministically(self):
        chunk = prose(3).replace("hammer", "hammer " + chr(0x2603), 1)
        results = [run_prose(chunk, base=RELAXED_SPEC) for _ in range(3)]
        for r in results:
            self.assertTrue(r[0], r[1])
            self.assertEqual(r, results[0])
            self.assert_clean_detail(r[1])


class DeterminismAndHygieneScalingTests(HygieneMixin, unittest.TestCase):
    def battery(self):
        return [
            ("", BASE_SPEC, {}),
            ("word", BASE_SPEC, {}),
            ("word " * 59, BASE_SPEC, {}),
            ("word " * 60, BASE_SPEC, {}),
            ("word " * 2501, BASE_SPEC, {}),
            (CLEAN_PROSE, BASE_SPEC, {"require_substrings": ["Halifax"]}),
            (prose(3), RELAXED_SPEC, {}),
            (round_robin(7), RELAXED_SPEC, {}),
            ((chr(0x4F60) + chr(0x597D)) * 500, BASE_SPEC, {}),
        ]

    def test_repeated_calls_return_equal_results_for_battery(self):
        for text, base, overrides in self.battery():
            with self.subTest(text=text[:16], words=wc(text)):
                runs = [run_prose(text, base=base, **overrides) for _ in range(5)]
                for r in runs[1:]:
                    self.assertEqual(r, runs[0])
                self.assert_result_shape(runs[0])

    def test_long_repeated_word_input_deterministic(self):
        text = "word " * 25000
        runs = [run_prose(text) for _ in range(3)]
        self.assertEqual(runs[0], (False, "too_long:25000>2500"))
        for r in runs[1:]:
            self.assertEqual(r, runs[0])
        self.assert_clean_detail(runs[0][1])

    def test_result_representations_have_no_host_paths_or_em_dash(self):
        planted = "/home/tester/secret.txt"
        win = "C:" + chr(92) + "Users" + chr(92) + "tester" + chr(92) + "secret.txt"
        embedded = "\n\n".join([prose(3)]) .replace(
            "Alpha hammer", "Alpha near " + planted + " and " + win + " hammer", 1
        )
        cases = [embedded, planted, win, str(ROOT / "tools" / "incodafab.py")]
        for text in cases:
            with self.subTest(text=text[:24]):
                ok, detail = run_prose(text, base=RELAXED_SPEC)
                self.assert_clean_detail(detail, planted=[planted, win, str(ROOT)])
                self.assertNotIn(EM_DASH, repr((ok, detail)))

    def test_path_embedded_in_too_long_receipt_not_echoed(self):
        planted = "/tmp/incoda_hidden/input.json"
        text = (CLEAN_PROSE + "\n\n") * 16
        text = text.replace("Rain hammered hard.", "Rain hammered hard near " + planted + " today.", 1)
        ok, detail = run_prose(text, require_substrings=["Halifax"])
        self.assertFalse(ok)
        self.assertTrue(detail.startswith("too_long:"), detail)
        self.assert_clean_detail(detail, planted=[planted])

    def test_spec_and_input_not_mutated_at_scale(self):
        spec = dict(BASE_SPEC, require_substrings=["Halifax"])
        snapshot = copy.deepcopy(spec)
        text = CLEAN_PROSE + "\n\n" + CLEAN_PROSE
        task = {"oracle_kind": "prose_ai_check_oracle", "oracle_spec": spec}
        ok, detail = INCODAFAB.run_oracle(task, text)
        self.assertFalse(ok)
        self.assertEqual(spec, snapshot)
        self.assertEqual(text, CLEAN_PROSE + "\n\n" + CLEAN_PROSE)
        self.assert_clean_detail(detail)

    def test_every_battery_detail_is_em_dash_free_str(self):
        for text, base, overrides in self.battery():
            ok, detail = run_prose(text, base=base, **overrides)
            self.assertIsInstance(detail, str)
            self.assertNotIn(chr(8212), detail)
            self.assertNotIn(chr(8211), detail)


if __name__ == "__main__":
    unittest.main()
