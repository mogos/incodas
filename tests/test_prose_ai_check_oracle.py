"""Discriminative oracle tests for prose_ai_check_oracle in tools/incodafab.py.

Self-contained stdlib unittest suite, hermetic fixtures only: every
input is an in-memory string built below, with no file, network, or
clock dependence. The oracle under test is run_oracle dispatching on
oracle_kind == "prose_ai_check_oracle" (and, for cap boundaries,
"structured_spec_oracle").

Three-way discrimination pinned here:
- clean prose passes with an exact, stable PASS detail string,
- the same prose with a U+2014 em dash (or U+2013 en dash) fails with
  "em_or_en_dash_present", while a hyphen-minus compound passes,
- boundary inputs (empty, hyphen-minus only, at-cap and one-over-cap
  word counts, very long input, mixed unicode, embedded absolute
  paths) produce deterministic verdicts whose detail strings contain
  no U+2014, no tempfile text, and no host absolute path.

Note on path leakage: a path embedded mid-sentence in otherwise clean
prose passes, and the PASS detail (scores only) must not echo it.
Markdown-chrome rejection echoes the offending line prefix, so the
leak assertions for that branch use path-free offending lines; the
echo behaviour itself is outside the pinned contract tested here.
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

EM_DASH = "\u2014"
EN_DASH = "\u2013"

# Sentence lengths are deliberately bursty: very short sentences mixed
# with 30-plus word sentences, diverse openers, dense concrete tokens
# (wrench, diesel, copper, brass, receipt, and numerals).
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

# Independent word count, written from the pinned tokenizer shape
# ([A-Za-z][A-Za-z'-]*) rather than imported from the oracle.
CLEAN_WORD_COUNT = len(re.findall(r"[A-Za-z][A-Za-z'-]*", CLEAN_PROSE))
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


def run_prose(text, **overrides):
    spec = dict(BASE_SPEC)
    spec.update(overrides)
    task = {"oracle_kind": "prose_ai_check_oracle", "oracle_spec": spec}
    return INCODAFAB.run_oracle(task, text)


def run_structured(raw, spec):
    task = {"oracle_kind": "structured_spec_oracle", "oracle_spec": spec}
    return INCODAFAB.run_oracle(task, raw)


class DetailHygieneMixin:
    def assert_detail_clean(self, detail):
        self.assertIsInstance(detail, str)
        self.assertNotIn(EM_DASH, detail)
        self.assertNotIn(EN_DASH, detail)
        self.assertNotIn("tempfile", detail)
        self.assertNotIn("/tmp/", detail)
        self.assertNotIn(str(ROOT), detail)
        self.assertNotRegex(detail, r"/home/[^/\s]+/")
        self.assertNotRegex(detail, r"[A-Za-z]:\\")


class CleanPassTests(DetailHygieneMixin, unittest.TestCase):
    def test_clean_prose_passes_with_exact_stable_detail(self):
        self.assertEqual(CLEAN_WORD_COUNT, 161)
        ok, detail = run_prose(CLEAN_PROSE, require_substrings=["Halifax"])
        self.assertTrue(ok)
        self.assertEqual(detail, CLEAN_PASS_DETAIL)
        self.assert_detail_clean(detail)

    def test_fenced_clean_prose_passes_identically(self):
        fenced = "```text\n" + CLEAN_PROSE + "\n```"
        ok, detail = run_prose(fenced, require_substrings=["Halifax"])
        self.assertTrue(ok)
        self.assertEqual(detail, CLEAN_PASS_DETAIL)

    def test_missing_required_anchor_fails_after_all_gates(self):
        ok, detail = run_prose(CLEAN_PROSE, require_substrings=["Halifax", "Atlantis"])
        self.assertFalse(ok)
        self.assertEqual(detail, "missing_required_anchor:Atlantis")
        self.assert_detail_clean(detail)


class DashDiscriminationTests(DetailHygieneMixin, unittest.TestCase):
    def test_em_dash_fails_but_hyphen_minus_compound_passes(self):
        em_text = CLEAN_PROSE.replace(
            "Rain hammered hard.", "Rain hammered hard" + EM_DASH + "then stopped."
        )
        ok, detail = run_prose(em_text, require_substrings=["Halifax"])
        self.assertFalse(ok)
        self.assertEqual(detail, "em_or_en_dash_present")
        self.assertNotIn(EM_DASH, detail)

        hyphen_text = CLEAN_PROSE.replace("tin roof", "tin-roof")
        ok2, detail2 = run_prose(hyphen_text, require_substrings=["Halifax"])
        self.assertTrue(ok2, detail2)
        self.assertTrue(detail2.startswith("PROSE_AI_CHECK_PASS(w=160,"))
        self.assert_detail_clean(detail2)

    def test_en_dash_fails_like_em_dash(self):
        en_text = CLEAN_PROSE.replace(
            "Rain hammered hard.", "Rain hammered hard" + EN_DASH + "then stopped."
        )
        ok, detail = run_prose(en_text, require_substrings=["Halifax"])
        self.assertFalse(ok)
        self.assertEqual(detail, "em_or_en_dash_present")

    def test_seeded_em_dash_insertion_always_fails(self):
        rng = random.Random(20240229)
        for _ in range(25):
            pos = rng.randrange(1, len(CLEAN_PROSE) - 1)
            mutated = CLEAN_PROSE[:pos] + EM_DASH + CLEAN_PROSE[pos:]
            ok, detail = run_prose(mutated, require_substrings=["Halifax"])
            self.assertFalse(ok)
            self.assertEqual(detail, "em_or_en_dash_present")


class BoundaryTests(DetailHygieneMixin, unittest.TestCase):
    def test_empty_and_whitespace_input_fail_too_short(self):
        for text in ("", "   ", "\n\n  \n"):
            with self.subTest(text=repr(text)):
                ok, detail = run_prose(text)
                self.assertFalse(ok)
                self.assertEqual(detail, "too_short:0<60")
                self.assert_detail_clean(detail)

    def test_empty_input_under_default_spec_uses_200_word_floor(self):
        task = {"oracle_kind": "prose_ai_check_oracle", "oracle_spec": {}}
        ok, detail = INCODAFAB.run_oracle(task, "")
        self.assertFalse(ok)
        self.assertEqual(detail, "too_short:0<200")

    def test_hyphen_minus_only_input_never_passes(self):
        cases = {
            "-": "too_short:0<60",
            "-----": "too_short:0<60",
            "- - -": "markdown_chrome_in_narrative:- - -",
            "- - - - -": "markdown_chrome_in_narrative:- - - - -",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                ok, detail = run_prose(text)
                self.assertFalse(ok)
                self.assertEqual(detail, expected)
                self.assert_detail_clean(detail)

    def test_min_words_at_cap_passes_and_one_over_fails(self):
        n = CLEAN_WORD_COUNT
        ok, detail = run_prose(
            CLEAN_PROSE, min_words=n, require_substrings=["Halifax"]
        )
        self.assertTrue(ok, detail)
        self.assertEqual(detail, CLEAN_PASS_DETAIL)

        ok2, detail2 = run_prose(
            CLEAN_PROSE, min_words=n + 1, require_substrings=["Halifax"]
        )
        self.assertFalse(ok2)
        self.assertEqual(detail2, f"too_short:{n}<{n + 1}")
        self.assert_detail_clean(detail2)

    def test_max_words_at_cap_passes_and_one_over_fails(self):
        n = CLEAN_WORD_COUNT
        ok, detail = run_prose(
            CLEAN_PROSE, max_words=n, require_substrings=["Halifax"]
        )
        self.assertTrue(ok, detail)
        self.assertEqual(detail, CLEAN_PASS_DETAIL)

        ok2, detail2 = run_prose(
            CLEAN_PROSE, max_words=n - 1, require_substrings=["Halifax"]
        )
        self.assertFalse(ok2)
        self.assertEqual(detail2, f"too_long:{n}>{n - 1}")
        self.assert_detail_clean(detail2)

    def test_very_long_input_fails_too_long(self):
        long_text = (CLEAN_PROSE + "\n\n") * 20
        ok, detail = run_prose(long_text, require_substrings=["Halifax"])
        self.assertFalse(ok)
        self.assertEqual(detail, "too_long:3220>2500")
        self.assert_detail_clean(detail)

        repeated = "word " * 2501
        ok2, detail2 = run_prose(repeated)
        self.assertFalse(ok2)
        self.assertEqual(detail2, "too_long:2501>2500")


class UnicodeAndLeakTests(DetailHygieneMixin, unittest.TestCase):
    def test_mixed_unicode_passes_with_stable_detail(self):
        text = CLEAN_PROSE.replace(
            "Static poured out!",
            "Static poured out, caf\u00e9 steam curling \u2603 quickly!",
        )
        ok, detail = run_prose(text, require_substrings=["Halifax"])
        self.assertTrue(ok, detail)
        self.assertEqual(
            detail,
            "PROSE_AI_CHECK_PASS(w=165,cv=1.08,span=37,spec=22.4,abs=0.00,aph=0.00)",
        )
        self.assert_detail_clean(detail)

    def test_embedded_absolute_paths_pass_without_leaking_into_detail(self):
        planted = [
            "/home/tester/secret.txt",
            "/tmp/incoda_hidden/input.json",
            "C:\\Users\\tester\\secret.txt",
            str(ROOT / "tools" / "incodafab.py"),
        ]
        for path in planted:
            with self.subTest(path=path):
                text = CLEAN_PROSE.replace(
                    "Rain hammered hard.",
                    "Rain hammered hard near " + path + " today.",
                )
                ok, detail = run_prose(text, require_substrings=["Halifax"])
                self.assertTrue(ok, detail)
                self.assertTrue(detail.startswith("PROSE_AI_CHECK_PASS("))
                self.assertNotIn(path, detail)
                self.assert_detail_clean(detail)

    def test_markdown_chrome_and_ai_slop_fail_without_leak(self):
        heading_text = "# Title\n\n" + CLEAN_PROSE
        ok, detail = run_prose(heading_text, require_substrings=["Halifax"])
        self.assertFalse(ok)
        self.assertEqual(detail, "markdown_chrome_in_narrative:# Title")
        self.assert_detail_clean(detail)

        bullet_text = CLEAN_PROSE + "\n- a bullet line here"
        ok2, detail2 = run_prose(bullet_text, require_substrings=["Halifax"])
        self.assertFalse(ok2)
        self.assertEqual(
            detail2, "markdown_chrome_in_narrative:- a bullet line here"
        )
        self.assert_detail_clean(detail2)

        slop_text = CLEAN_PROSE.replace(
            "Rain hammered hard.",
            "Rain hammered hard and furthermore the tapestry shimmered.",
        )
        ok3, detail3 = run_prose(slop_text, require_substrings=["Halifax"])
        self.assertFalse(ok3)
        self.assertEqual(
            detail3, "ai_lexicon_detected:['tapestry', 'furthermore']"
        )
        self.assert_detail_clean(detail3)


class StructuredSpecCapTests(DetailHygieneMixin, unittest.TestCase):
    def test_max_numeric_at_cap_passes_and_one_over_fails(self):
        spec = {
            "required_keys": ["schema", "n"],
            "exact_values": {"schema": "x"},
            "max_numeric": {"n": 34},
        }
        ok, detail = run_structured('{"schema":"x","n":34}', spec)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "STRUCTURED_SPEC_ORACLE_PASS")

        ok2, detail2 = run_structured('{"schema":"x","n":35}', spec)
        self.assertFalse(ok2)
        self.assertEqual(detail2, "numeric_above_max:n:got=35>max=34")
        self.assert_detail_clean(detail2)

    def test_min_list_len_at_cap_passes_and_one_under_fails(self):
        spec = {"required_keys": ["items"], "min_list_lens": {"items": 2}}
        ok, detail = run_structured('{"items":[1,2]}', spec)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, "STRUCTURED_SPEC_ORACLE_PASS")

        ok2, detail2 = run_structured('{"items":[1]}', spec)
        self.assertFalse(ok2)
        self.assertEqual(detail2, "list_too_short:items:1<2")

        exact_spec = {"required_keys": ["items"], "exact_list_lens": {"items": 3}}
        ok3, detail3 = run_structured('{"items":[1,2]}', exact_spec)
        self.assertFalse(ok3)
        self.assertEqual(detail3, "list_len_mismatch:items:2!=3")

    def test_structured_em_dash_fails_before_json_parse(self):
        raw = '{"schema":"x' + EM_DASH + 'y"}'
        ok, detail = run_structured(raw, {"required_keys": ["schema"]})
        self.assertFalse(ok)
        self.assertEqual(detail, "em_dash_present")
        self.assertNotIn(EM_DASH, detail)


class DeterminismTests(DetailHygieneMixin, unittest.TestCase):
    def test_verdicts_are_stable_across_repeated_runs(self):
        cases = [
            (CLEAN_PROSE, {"require_substrings": ["Halifax"]}),
            (CLEAN_PROSE.replace("tin roof", "tin" + EM_DASH + "roof"), {}),
            ("", {}),
            ("-", {}),
        ]
        for text, overrides in cases:
            with self.subTest(text=text[:24]):
                results = [run_prose(text, **overrides) for _ in range(5)]
                for result in results[1:]:
                    self.assertEqual(result, results[0])
                self.assert_detail_clean(results[0][1])

    def test_inputs_and_spec_are_not_mutated(self):
        spec = dict(BASE_SPEC, require_substrings=["Halifax"])
        snapshot = copy.deepcopy(spec)
        text = str(CLEAN_PROSE)
        task = {"oracle_kind": "prose_ai_check_oracle", "oracle_spec": spec}
        ok, detail = INCODAFAB.run_oracle(task, text)
        self.assertTrue(ok, detail)
        self.assertEqual(spec, snapshot)
        self.assertEqual(text, CLEAN_PROSE)

    def test_every_detail_in_sweep_is_hygienic(self):
        sweep = [
            run_prose(CLEAN_PROSE, require_substrings=["Halifax"]),
            run_prose(""),
            run_prose("- - -"),
            run_prose(CLEAN_PROSE, max_words=10),
            run_prose(CLEAN_PROSE, min_words=9999),
            run_prose("# Heading\n\n" + CLEAN_PROSE),
            run_structured('{"n":35}', {"required_keys": ["n"],
                                         "max_numeric": {"n": 34}}),
        ]
        for ok, detail in sweep:
            self.assertIsInstance(ok, bool)
            self.assert_detail_clean(detail)


if __name__ == "__main__":
    unittest.main()
