"""Discriminative boundary tests for prose_ai_check_oracle.

Extends tests/test_prose_ai_check_oracle.py without editing it. The
oracle under test is run_oracle with oracle_kind
"prose_ai_check_oracle" from tools/incodafab.py, loaded here through
importlib exactly as the sibling suite does.

Coverage added here, beyond the sibling headline cases:
- empty, whitespace-only (including unicode spaces), digits/punct
  only, CJK/emoji only, and single-very-long-word inputs, all pinned
  against an independent word-count oracle for the first gates;
- em/en dash at start, middle, end, inside fences, and in precedence
  over too_short / markdown / too_long, contrasted with hyphen-minus
  and U+2212 minus sign at the same positions;
- exact threshold pass on both sides for min_words, max_words,
  min_paragraphs, sentences (7 vs 8 under a relaxed spec),
  min_sent_span (37 vs 38), min_burstiness_cv (1.119 vs 1.12),
  max_abstraction (0.0 vs negative), max_ai_lexicon and max_mirrors
  caps, plus short-before-long ordering when min exceeds max;
- absolute host paths (unix home, /tmp, windows, repo root, live
  tempfile directory) as whole inputs and embedded mid-sentence,
  asserting receipts never echo them;
- seeded determinism: paragraph permutations, repeated runs, and a
  seeded differential sweep for the dash/word-count first gates.

Hermetic by construction: stdlib only, in-memory strings, one
tempfile.TemporaryDirectory fixture, fixed seeds, no clock, no
network. This file contains no literal U+2014 or U+2013 character;
both are built with chr() so repo byte scans stay clean.
"""

import copy
import importlib.util
import itertools
import pathlib
import random
import re
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "incodafab.py"

_spec = importlib.util.spec_from_file_location("incodafab_under_test", TOOL)
INCODAFAB = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(INCODAFAB)

EM_DASH = chr(0x2014)
EN_DASH = chr(0x2013)
MINUS_SIGN = chr(0x2212)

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

# Independent tokenizer oracle, written from the pinned shape rather
# than imported from the oracle implementation.
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")


def independent_word_count(text):
    return len(WORD_RE.findall(text))


CLEAN_WORD_COUNT = independent_word_count(CLEAN_PROSE)
CLEAN_PASS_DETAIL = (
    "PROSE_AI_CHECK_PASS(w=161,cv=1.12,span=37,spec=22.4,abs=0.00,aph=0.00)"
)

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

# Relaxed prose gates so sentence-count and small-paragraph boundaries
# are reachable without tripping burstiness or density gates first.
RELAXED_SPEC = {
    "min_words": 60,
    "max_words": 2500,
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


def _eight_sentences():
    openers = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel"]
    fillers = "hammer rain coffee copper wrench diesel brass gravel timber".split()
    sents = [" ".join([op] + fillers) + "." for op in openers]
    return "\n\n".join(
        [" ".join(sents[:3]), " ".join(sents[3:6]), " ".join(sents[6:])]
    )


EIGHT_SENTENCE_PROSE = _eight_sentences()


def run_prose(text, base=None, **overrides):
    spec = dict(BASE_SPEC if base is None else base)
    spec.update(overrides)
    task = {"oracle_kind": "prose_ai_check_oracle", "oracle_spec": spec}
    return INCODAFAB.run_oracle(task, text)


def first_gate_oracle(text, spec):
    """Independent oracle for the first three gates only.

    Mirrors the pinned ordering from the spec: dash refusal first,
    then markdown chrome, then too_short before too_long. Returns the
    expected failure detail, or None when the word gates pass.
    """
    body = text.strip()
    if EM_DASH in body or EN_DASH in body:
        return "em_or_en_dash_present"
    if spec.get("forbid_markdown_chrome", True):
        for line in body.splitlines():
            s = line.strip()
            if s.startswith("#") or re.match(r"^[-*+]\s+", s) or re.match(r"^\d+\.\s+", s):
                return "markdown_chrome_in_narrative:" + s[:40]
    n = independent_word_count(body)
    if n < int(spec.get("min_words", 200)):
        return "too_short:%d<%d" % (n, int(spec.get("min_words", 200)))
    if n > int(spec.get("max_words", 2500)):
        return "too_long:%d>%d" % (n, int(spec.get("max_words", 2500)))
    return None


class ReceiptHygieneMixin:
    def assert_receipt_clean(self, detail, planted=()):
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


class EmptyAndWordlessBoundaryTests(ReceiptHygieneMixin, unittest.TestCase):
    def test_empty_and_whitespace_variants_all_too_short_zero(self):
        variants = [
            "",
            " ",
            "   \t  ",
            "\n\n  \n",
            "\r\n\r\n",
            chr(0x00A0) + chr(0x2003) + chr(0x3000),
            chr(0x202F) + "\n" + chr(0x2009),
            " " + chr(0xFEFF) + " ",
        ]
        for text in variants:
            with self.subTest(text=repr(text)):
                ok, detail = run_prose(text)
                self.assertFalse(ok)
                self.assertEqual(detail, "too_short:0<60")
                self.assertEqual(independent_word_count(text), 0)
                self.assert_receipt_clean(detail)

    def test_wordless_nonempty_inputs_count_zero_words(self):
        cases = [
            "123 456 7890 " * 20,
            "!!! ??? ... " * 30,
            chr(0x4F60) + chr(0x597D) + chr(0x4E16) + chr(0x754C) + " ",
            chr(0x1F600) + " " + chr(0x2603) + " ",
        ]
        for text in cases:
            with self.subTest(text=text[:16]):
                ok, detail = run_prose(text * 10)
                self.assertFalse(ok)
                self.assertEqual(detail, "too_short:0<60")
                self.assert_receipt_clean(detail)

    def test_single_very_long_word_is_one_word_not_many(self):
        text = "a" * 5000
        self.assertEqual(independent_word_count(text), 1)
        ok, detail = run_prose(text)
        self.assertFalse(ok)
        self.assertEqual(detail, "too_short:1<60")
        self.assert_receipt_clean(detail)

    def test_accented_fragments_count_by_ascii_tokenizer(self):
        text = "caf" + chr(0x00E9) + " " + chr(0x00E9) + "t" + chr(0x00E9) + " na" + chr(0x00EF) + "ve robe"
        self.assertEqual(independent_word_count(text), 5)
        ok, detail = run_prose(text)
        self.assertFalse(ok)
        self.assertEqual(detail, "too_short:5<60")
        self.assert_receipt_clean(detail)


class DashBoundaryTests(ReceiptHygieneMixin, unittest.TestCase):
    def test_dash_only_inputs_fail_dash_before_word_gate(self):
        for text in (EM_DASH, EN_DASH, "  " + EM_DASH + "  ", EM_DASH * 5, "hi " + EN_DASH + " there"):
            with self.subTest(text=repr(text)):
                ok, detail = run_prose(text)
                self.assertFalse(ok)
                self.assertEqual(detail, "em_or_en_dash_present")
                self.assert_receipt_clean(detail)

    def test_dash_at_start_middle_end_of_clean_prose(self):
        placements = [
            EM_DASH + CLEAN_PROSE,
            CLEAN_PROSE.replace("Rain hammered hard.", "Rain hammered hard" + EM_DASH + "then stopped."),
            CLEAN_PROSE + " " + EM_DASH + "fin",
            CLEAN_PROSE.replace("tin roof", "tin" + EN_DASH + "roof"),
        ]
        for text in placements:
            with self.subTest(text=text[:20]):
                ok, detail = run_prose(text, require_substrings=["Halifax"])
                self.assertFalse(ok)
                self.assertEqual(detail, "em_or_en_dash_present")
                self.assert_receipt_clean(detail)

    def test_dash_precedes_markdown_and_too_long_gates(self):
        heading_em = "# Title " + EM_DASH + "\n\n" + CLEAN_PROSE
        ok, detail = run_prose(heading_em, require_substrings=["Halifax"])
        self.assertFalse(ok)
        self.assertEqual(detail, "em_or_en_dash_present")

        long_em = CLEAN_PROSE.replace("tin roof", "tin" + EM_DASH + "roof") + ("\n\n" + CLEAN_PROSE) * 20
        ok2, detail2 = run_prose(long_em, require_substrings=["Halifax"])
        self.assertFalse(ok2)
        self.assertEqual(detail2, "em_or_en_dash_present")
        self.assert_receipt_clean(detail2)

    def test_fenced_dash_still_refused(self):
        for dash in (EM_DASH, EN_DASH):
            fenced = "```text\n" + CLEAN_PROSE.replace("tin roof", "tin" + dash + "roof") + "\n```"
            with self.subTest(dash=repr(dash)):
                ok, detail = run_prose(fenced, require_substrings=["Halifax"])
                self.assertFalse(ok)
                self.assertEqual(detail, "em_or_en_dash_present")

    def test_hyphen_and_minus_sign_pass_at_same_position(self):
        hyphen_text = CLEAN_PROSE.replace("tin roof", "tin-roof")
        ok, detail = run_prose(hyphen_text, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assert_receipt_clean(detail)

        minus_text = CLEAN_PROSE.replace("tin roof", "tin" + MINUS_SIGN + "roof")
        ok2, detail2 = run_prose(minus_text, require_substrings=["Halifax"])
        self.assertTrue(ok2, detail2)
        self.assertEqual(detail2, CLEAN_PASS_DETAIL)
        self.assert_receipt_clean(detail2)


class WordCountThresholdTests(ReceiptHygieneMixin, unittest.TestCase):
    def test_min_words_both_sides_exact(self):
        n = CLEAN_WORD_COUNT
        self.assertEqual(n, 161)
        for floor, want_ok in ((n - 1, True), (n, True), (n + 1, False), (n + 100, False)):
            with self.subTest(floor=floor):
                ok, detail = run_prose(CLEAN_PROSE, min_words=floor, require_substrings=["Halifax"])
                self.assertEqual(ok, want_ok, detail)
                if want_ok:
                    self.assertEqual(detail, CLEAN_PASS_DETAIL)
                else:
                    self.assertEqual(detail, "too_short:%d<%d" % (n, floor))
                self.assert_receipt_clean(detail)

    def test_max_words_both_sides_exact(self):
        n = CLEAN_WORD_COUNT
        for cap, want_ok in ((n + 1, True), (n, True), (n - 1, False), (n - 100, False)):
            with self.subTest(cap=cap):
                ok, detail = run_prose(CLEAN_PROSE, max_words=cap, require_substrings=["Halifax"])
                self.assertEqual(ok, want_ok, detail)
                if want_ok:
                    self.assertEqual(detail, CLEAN_PASS_DETAIL)
                else:
                    self.assertEqual(detail, "too_long:%d>%d" % (n, cap))
                self.assert_receipt_clean(detail)

    def test_word_gate_boundary_with_repeated_token(self):
        at_cap = "word " * 2500
        ok, detail = run_prose(at_cap)
        self.assertFalse(ok)
        self.assertEqual(detail, "too_few_paragraphs:1<3")

        one_over = "word " * 2501
        ok2, detail2 = run_prose(one_over)
        self.assertFalse(ok2)
        self.assertEqual(detail2, "too_long:2501>2500")

    def test_very_long_inputs_fail_too_long(self):
        cases = [
            (CLEAN_PROSE + "\n\n") * 20,
            CLEAN_PROSE + ("\n\n" + CLEAN_PROSE) * 40,
            "word " * 5000,
        ]
        for text in cases:
            with self.subTest(words=independent_word_count(text)):
                ok, detail = run_prose(text, require_substrings=["Halifax"])
                self.assertFalse(ok)
                self.assertEqual(
                    detail,
                    "too_long:%d>2500" % independent_word_count(text),
                )
                self.assert_receipt_clean(detail)

    def test_short_gate_checked_before_long_gate(self):
        ok, detail = run_prose("word " * 50, min_words=200, max_words=10)
        self.assertFalse(ok)
        self.assertEqual(detail, "too_short:50<200")
        self.assert_receipt_clean(detail)

    def test_whitespace_padding_does_not_change_verdict(self):
        ok, detail = run_prose(" \n\n  " + CLEAN_PROSE + "  \n", require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assertEqual(detail, CLEAN_PASS_DETAIL)


class ParagraphAndSentenceBoundaryTests(ReceiptHygieneMixin, unittest.TestCase):
    def test_min_paragraphs_at_and_over_cap(self):
        ok, detail = run_prose(CLEAN_PROSE, min_paragraphs=3, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assertEqual(detail, CLEAN_PASS_DETAIL)

        ok2, detail2 = run_prose(CLEAN_PROSE, min_paragraphs=4, require_substrings=["Halifax"])
        self.assertFalse(ok2)
        self.assertEqual(detail2, "too_few_paragraphs:3<4")
        self.assert_receipt_clean(detail2)

    def test_small_paragraph_below_eight_tokens_is_ignored(self):
        paras = EIGHT_SENTENCE_PROSE.split("\n\n")
        text = "\n\n".join([paras[0], paras[1], "Tiny bit."])
        self.assertEqual(independent_word_count(text), 62)
        ok, detail = run_prose(text, base=RELAXED_SPEC)
        self.assertFalse(ok)
        self.assertEqual(detail, "too_few_paragraphs:2<3")
        self.assert_receipt_clean(detail)

    def test_sentence_count_seven_fails_eight_passes_relaxed(self):
        paras = EIGHT_SENTENCE_PROSE.split("\n\n")
        seven = "\n\n".join([paras[0], paras[1], " ".join(paras[2].split(". ")[:1]) + "."])
        self.assertEqual(independent_word_count(seven), 70)
        ok, detail = run_prose(seven, base=RELAXED_SPEC)
        self.assertFalse(ok)
        self.assertEqual(detail, "too_few_sentences:7<8")
        self.assert_receipt_clean(detail)

        self.assertEqual(independent_word_count(EIGHT_SENTENCE_PROSE), 80)
        ok2, detail2 = run_prose(EIGHT_SENTENCE_PROSE, base=RELAXED_SPEC)
        self.assertTrue(ok2, detail2)
        self.assertEqual(
            detail2,
            "PROSE_AI_CHECK_PASS(w=80,cv=0.00,span=0,spec=70.0,abs=0.00,aph=0.00)",
        )

    def test_one_sentence_per_paragraph_fails_sentence_gate(self):
        filler = "hammer rain coffee copper wrench diesel brass gravel timber lantern"
        paras = [" ".join([filler] * 3) + "."] * 3
        text = "\n\n".join(paras)
        ok, detail = run_prose(text, base=RELAXED_SPEC)
        self.assertFalse(ok)
        self.assertEqual(detail, "too_few_sentences:3<8")
        self.assert_receipt_clean(detail)


class CadenceAndLexiconThresholdTests(ReceiptHygieneMixin, unittest.TestCase):
    def test_sent_span_37_passes_38_fails(self):
        ok, detail = run_prose(CLEAN_PROSE, min_sent_span=37, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assertEqual(detail, CLEAN_PASS_DETAIL)

        ok2, detail2 = run_prose(CLEAN_PROSE, min_sent_span=38, require_substrings=["Halifax"])
        self.assertFalse(ok2)
        self.assertEqual(detail2, "flat_ai_cadence:cv=1.119<0.42_or_span=37<38")
        self.assert_receipt_clean(detail2)

    def test_burstiness_cv_1119_passes_112_fails(self):
        ok, detail = run_prose(CLEAN_PROSE, min_burstiness_cv=1.119, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assertEqual(detail, CLEAN_PASS_DETAIL)

        ok2, detail2 = run_prose(CLEAN_PROSE, min_burstiness_cv=1.12, require_substrings=["Halifax"])
        self.assertFalse(ok2)
        self.assertEqual(detail2, "flat_ai_cadence:cv=1.119<1.12_or_span=37<14")
        self.assert_receipt_clean(detail2)

    def test_abstraction_zero_cap_passes_negative_fails(self):
        ok, detail = run_prose(CLEAN_PROSE, max_abstraction=0.0, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assertEqual(detail, CLEAN_PASS_DETAIL)

        ok2, detail2 = run_prose(CLEAN_PROSE, max_abstraction=-0.01, require_substrings=["Halifax"])
        self.assertFalse(ok2)
        self.assertEqual(detail2, "high_abstraction_ratio:0.000>-0.01")
        self.assert_receipt_clean(detail2)

    def test_ai_lexicon_cap_at_and_over(self):
        one_hit = CLEAN_PROSE.replace(
            "Rain hammered hard.", "Rain hammered hard and furthermore."
        )
        ok, detail = run_prose(one_hit, max_ai_lexicon=1, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assertTrue(detail.startswith("PROSE_AI_CHECK_PASS(w=163,"))

        two_hits = CLEAN_PROSE.replace(
            "Rain hammered hard.", "Rain hammered hard and furthermore tapestry."
        )
        ok2, detail2 = run_prose(two_hits, max_ai_lexicon=1, require_substrings=["Halifax"])
        self.assertFalse(ok2)
        self.assertEqual(detail2, "ai_lexicon_detected:['tapestry', 'furthermore']")
        self.assert_receipt_clean(detail2)

    def test_mirror_cap_zero_fails_one_passes(self):
        mirrored = CLEAN_PROSE.replace(
            "Rain hammered hard.", "Rain hammered hard, not rain."
        )
        ok, detail = run_prose(mirrored, max_mirrors=0, require_substrings=["Halifax"])
        self.assertFalse(ok)
        self.assertEqual(detail, "mirror_negation_pivot_tells:1>0")

        ok2, detail2 = run_prose(mirrored, max_mirrors=1, require_substrings=["Halifax"])
        self.assertTrue(ok2, detail2)
        self.assert_receipt_clean(detail2)

    def test_markdown_flag_off_allows_heading_text(self):
        headed = "# Title\n\n" + CLEAN_PROSE
        ok, detail = run_prose(headed, require_substrings=["Halifax"])
        self.assertFalse(ok)
        self.assertEqual(detail, "markdown_chrome_in_narrative:# Title")

        ok2, detail2 = run_prose(
            headed, require_substrings=["Halifax"], forbid_markdown_chrome=False
        )
        self.assertTrue(ok2, detail2)
        self.assertEqual(
            detail2,
            "PROSE_AI_CHECK_PASS(w=162,cv=1.12,span=37,spec=22.8,abs=0.00,aph=0.00)",
        )

    def test_markdown_variants_with_path_free_lines(self):
        cases = {
            "+ a bullet line here": "markdown_chrome_in_narrative:+ a bullet line here",
            "1. first item here": "markdown_chrome_in_narrative:1. first item here",
            "* starred line here": "markdown_chrome_in_narrative:* starred line here",
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                ok, detail = run_prose(CLEAN_PROSE + "\n" + line, require_substrings=["Halifax"])
                self.assertFalse(ok)
                self.assertEqual(detail, expected)
                self.assert_receipt_clean(detail)


class UnicodeBoundaryTests(ReceiptHygieneMixin, unittest.TestCase):
    def test_mixed_unicode_passes_with_exact_detail(self):
        text = CLEAN_PROSE.replace(
            "Static poured out!",
            "Static poured out, caf" + chr(0x00E9) + " steam curling " + chr(0x2603) + " quickly!",
        )
        ok, detail = run_prose(text, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assertEqual(
            detail,
            "PROSE_AI_CHECK_PASS(w=165,cv=1.08,span=37,spec=22.4,abs=0.00,aph=0.00)",
        )
        self.assert_receipt_clean(detail)

    def test_emoji_and_cjk_inserted_at_word_boundaries_pass(self):
        text = CLEAN_PROSE.replace(
            "Rain hammered hard.",
            "Rain hammered hard " + chr(0x1F600) + " " + chr(0x4F60) + chr(0x597D) + " softly.",
        )
        ok, detail = run_prose(text, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assertTrue(detail.startswith("PROSE_AI_CHECK_PASS("))
        self.assert_receipt_clean(detail)

    def test_unicode_whitespace_inserted_passes_unchanged(self):
        text = CLEAN_PROSE.replace("Rain hammered hard.", "Rain" + chr(0x00A0) + "hammered hard.")
        ok, detail = run_prose(text, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assert_receipt_clean(detail)


class HostPathLeakBoundaryTests(ReceiptHygieneMixin, unittest.TestCase):
    PLANTED = [
        "/home/tester/secret.txt",
        "/tmp/incoda_hidden/input.json",
        "C:\\Users\\tester\\secret.txt",
        "/etc/passwd",
        "/var/log/system.log",
    ]

    def test_path_only_inputs_fail_without_echo(self):
        for path in self.PLANTED + [str(ROOT / "tools" / "incodafab.py")]:
            with self.subTest(path=path):
                ok, detail = run_prose(path)
                self.assertFalse(ok)
                self.assertEqual(
                    detail, "too_short:%d<60" % independent_word_count(path)
                )
                self.assert_receipt_clean(detail, planted=[path])

    def test_embedded_paths_pass_without_echo(self):
        for path in self.PLANTED + [str(ROOT / "tools" / "incodafab.py")]:
            with self.subTest(path=path):
                text = CLEAN_PROSE.replace(
                    "Rain hammered hard.",
                    "Rain hammered hard near " + path + " today.",
                )
                ok, detail = run_prose(text, require_substrings=["Halifax"])
                self.assertTrue(ok, detail)
                self.assertTrue(detail.startswith("PROSE_AI_CHECK_PASS("))
                self.assert_receipt_clean(detail, planted=[path])

    def test_embedded_tempfile_path_passes_without_echo(self):
        with tempfile.TemporaryDirectory() as td:
            planted = td + "/hidden_input.json"
            text = CLEAN_PROSE.replace(
                "Rain hammered hard.",
                "Rain hammered hard near " + planted + " today.",
            )
            ok, detail = run_prose(text, require_substrings=["Halifax"])
            self.assertTrue(ok, detail)
            self.assert_receipt_clean(detail, planted=[planted, td])

    def test_path_in_failing_dash_and_too_long_receipts_not_echoed(self):
        path = "/home/tester/secret.txt"
        dashed = CLEAN_PROSE.replace(
            "Rain hammered hard.", "Rain hammered hard near " + path + EM_DASH + "today."
        )
        ok, detail = run_prose(dashed, require_substrings=["Halifax"])
        self.assertFalse(ok)
        self.assertEqual(detail, "em_or_en_dash_present")
        self.assert_receipt_clean(detail, planted=[path])

        long_path = CLEAN_PROSE.replace(
            "Rain hammered hard.", "Rain hammered hard near " + path + " today."
        ) + ("\n\n" + CLEAN_PROSE) * 20
        ok2, detail2 = run_prose(long_path, require_substrings=["Halifax"])
        self.assertFalse(ok2)
        self.assertTrue(detail2.startswith("too_long:"))
        self.assert_receipt_clean(detail2, planted=[path])

    def test_path_elsewhere_not_echoed_by_markdown_or_anchor_failures(self):
        path = "/home/tester/secret.txt"
        embedded = CLEAN_PROSE.replace(
            "Rain hammered hard.", "Rain hammered hard near " + path + " today."
        )
        ok, detail = run_prose(embedded + "\n- a bullet line here", require_substrings=["Halifax"])
        self.assertFalse(ok)
        self.assertEqual(detail, "markdown_chrome_in_narrative:- a bullet line here")
        self.assert_receipt_clean(detail, planted=[path])

        ok2, detail2 = run_prose(embedded, require_substrings=["Halifax", "Atlantis"])
        self.assertFalse(ok2)
        self.assertEqual(detail2, "missing_required_anchor:Atlantis")
        self.assert_receipt_clean(detail2, planted=[path])


class SeededDeterminismTests(ReceiptHygieneMixin, unittest.TestCase):
    def test_paragraph_permutations_pass_with_identical_receipt(self):
        paras = CLEAN_PROSE.split("\n\n")
        self.assertEqual(len(paras), 3)
        for perm in itertools.permutations(paras):
            text = "\n\n".join(perm)
            with self.subTest(order=[p[:8] for p in perm]):
                ok, detail = run_prose(text, require_substrings=["Halifax"])
                self.assertTrue(ok, detail)
                self.assertEqual(detail, CLEAN_PASS_DETAIL)

    def test_boundary_verdicts_stable_across_five_runs(self):
        cases = [
            ("", {}),
            (EM_DASH, {}),
            ("word " * 2501, {}),
            (CLEAN_PROSE, {"min_words": CLEAN_WORD_COUNT + 1, "require_substrings": ["Halifax"]}),
            (CLEAN_PROSE, {"min_sent_span": 38, "require_substrings": ["Halifax"]}),
            (EIGHT_SENTENCE_PROSE, {"_relaxed": True}),
        ]
        for text, overrides in cases:
            with self.subTest(text=text[:16]):
                runs = []
                for _ in range(5):
                    if "_relaxed" in overrides:
                        runs.append(run_prose(text, base=RELAXED_SPEC))
                    else:
                        runs.append(run_prose(text, **overrides))
                for result in runs[1:]:
                    self.assertEqual(result, runs[0])
                self.assert_receipt_clean(runs[0][1])

    def test_seeded_dash_insertions_always_fail_cleanly(self):
        rng = random.Random(20240229)
        for _ in range(30):
            pos = rng.randrange(1, len(CLEAN_PROSE) - 1)
            dash = EM_DASH if rng.randrange(2) == 0 else EN_DASH
            mutated = CLEAN_PROSE[:pos] + dash + CLEAN_PROSE[pos:]
            ok, detail = run_prose(mutated, require_substrings=["Halifax"])
            self.assertFalse(ok)
            self.assertEqual(detail, "em_or_en_dash_present")

    def test_seeded_first_gate_differential_against_oracle(self):
        rng = random.Random(8675309)
        tokens = ["word", "hammer", "rain", "coffee-", "-dash", "123", "caf" + chr(0x00E9), chr(0x4F60) + chr(0x597D)]
        separators = [" ", "\n\n", "  ", "\t", chr(0x00A0)]
        for _ in range(200):
            parts = []
            for _ in range(rng.randrange(0, 40)):
                parts.append(rng.choice(tokens))
                parts.append(rng.choice(separators))
            text = "".join(parts)
            if rng.randrange(5) == 0:
                text = text + EM_DASH
            if rng.randrange(9) == 0:
                text = "# Heading\n" + text
            expected = first_gate_oracle(text, BASE_SPEC)
            ok, detail = run_prose(text)
            if expected is not None:
                self.assertFalse(ok, (text, detail))
                self.assertEqual(detail, expected)
            else:
                self.assertNotIn(detail, ("em_or_en_dash_present",))
                self.assertFalse(detail.startswith("too_short:"), detail)
                self.assertFalse(detail.startswith("too_long:"), detail)
                self.assertFalse(detail.startswith("markdown_chrome"), detail)
            self.assert_receipt_clean(detail)

    def test_spec_and_input_not_mutated(self):
        spec = dict(BASE_SPEC, require_substrings=["Halifax"])
        snapshot = copy.deepcopy(spec)
        text = str(CLEAN_PROSE)
        task = {"oracle_kind": "prose_ai_check_oracle", "oracle_spec": spec}
        ok, detail = INCODAFAB.run_oracle(task, text)
        self.assertTrue(ok, detail)
        self.assertEqual(spec, snapshot)
        self.assertEqual(text, CLEAN_PROSE)


if __name__ == "__main__":
    unittest.main()
