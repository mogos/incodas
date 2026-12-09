"""Deterministic property and boundary tests for IncodaFab token ceilings.

Stdlib unittest only, hermetic tempfile trees, seeded randomness, no
network. The real module is loaded by file location so est_tokens,
TIER_CEILINGS, TOKEN_CEILING, compile_layers_bytes and validate_pack
under test are the shipped helpers, not copies.

Estimator contract under test (tools/incodafab.py):

    est_tokens(text) == max(1, (len(text.encode("utf-8")) + 3) // 4)

So a token count of T is produced exactly by byte lengths in the
interval [4*T - 3, 4*T] (for T >= 1). Every tier ceiling is probed at
ceiling minus 1, ceiling, and ceiling plus 1 tokens, at unit level
(est_tokens on ASCII and on 2, 3 and 4 byte characters) and at pack
level (synthetic packs built in tempfile trees whose compiled size
hits the exact token count). Empty input, unicode padding and large
synthetic inputs are covered, repeat runs must be byte identical, and
all error output must contain no absolute host paths and no U+2014
em dash character. A final meta test proves every module level
helper in this file is actually called (zero orphan helpers).
"""

import ast
import hashlib
import importlib.util
import json
import pathlib
import random
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"
EM_DASH = "\u2014"
EM_DASH_UTF8 = b"\xe2\x80\x94"
EXPECTED_TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
GLOBAL_CEILING = 15000
HOME_OR_ROOT_RE = re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+/|/root/")


def load_validator():
    spec = importlib.util.spec_from_file_location(
        "incodafab_token_boundaries_under_test", TOOL
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = load_validator()
TIER_CEILINGS = dict(VALIDATOR.TIER_CEILINGS)
TOKEN_CEILING = int(VALIDATOR.TOKEN_CEILING)
REQUIRED_5_LAYERS = tuple(VALIDATOR.REQUIRED_5_LAYERS)


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def layer_texts(slug):
    return {
        "00-persona.md": "Token boundary persona for %s: exact sizes only." % slug,
        "01-rules.md": "Token rules: ceilings are checked before acceptance.",
        "02-skills.md": "Token skills: seeded strings and exact byte counts.",
        "03-tools-scripts.md": "Token tools: real validator helpers only.",
        "04-exemplars.md": "Token exemplars: boundary packs stay byte stable.",
    }


def bench_tasks(slug, kind):
    return [
        {
            "id": "%s-%s-01" % (slug, kind),
            "prompt": "Write a tiny helper for the %s fixture case one." % kind,
            "oracle_kind": "python_exec",
        },
        {
            "id": "%s-%s-02" % (slug, kind),
            "prompt": "Write a tiny helper for the %s fixture case two." % kind,
            "oracle_kind": "python_exec",
        },
    ]


def write_manifest(pack, manifest):
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def write_bench(pack, slug):
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    for kind in ("dev", "unseen"):
        (pack / "bench" / ("%s.jsonl" % kind)).write_text(
            "".join(json.dumps(t) + "\n" for t in bench_tasks(slug, kind)),
            encoding="utf-8",
        )


def manifest_for(slug, tier, compiled, overrides=None):
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Token Boundary Fixture %s" % slug,
        "version": "1.0.0",
        "tier": tier,
        "domain": "property_fuzz",
        "oracle_kind": "python_exec",
        "token_budget": TIER_CEILINGS[tier],
        "actual_tokens_est": VALIDATOR.est_tokens(compiled.decode("utf-8")),
        "byte0_sha256": sha256_hex(compiled),
        "layers_sha256": sha256_hex(compiled),
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }
    if overrides:
        for key, value in overrides.items():
            if value is _DELETE_KEY:
                manifest.pop(key, None)
            else:
                manifest[key] = value
    return manifest


_DELETE_KEY = object()


def pad_text_for_deficit(deficit, pad_char):
    """Return text whose UTF-8 length is exactly deficit bytes."""
    if deficit < 0:
        raise AssertionError("deficit must be nonnegative")
    width = len(pad_char.encode("utf-8"))
    repeats, remainder = divmod(deficit, width)
    return pad_char * repeats + "x" * remainder


def text_with_exact_bytes(byte_len, char="x"):
    """Return a string of exactly byte_len UTF-8 bytes built from char."""
    if byte_len < 0:
        raise AssertionError("byte_len must be nonnegative")
    return pad_text_for_deficit(byte_len, char)


def token_boundary_byte_lengths(token_count):
    """Byte lengths probing token_count minus 1, token_count, plus 1.

    Returns a tuple of (byte_length, expected_tokens) pairs covering
    both edges of the interval that yields the target token count and
    the first byte length that spills into the next token count.
    """
    t = token_count
    return (
        (4 * t - 7, t - 1),
        (4 * t - 4, t - 1),
        (4 * t - 3, t),
        (4 * t, t),
        (4 * t + 1, t + 1),
        (4 * t + 4, t + 1),
    )


def build_pack(root, slug, tier="standard", target_tokens=None, pad_char="x",
               texts=None):
    """Build a valid synthetic pack, optionally padded to exact tokens.

    Padding targets byte length 4 * target_tokens, the upper edge of
    the interval that estimates to exactly target_tokens, so the
    measured estimate is rechecked exactly after every recompile.
    """
    root = pathlib.Path(root)
    pack = root / slug
    (pack / "layers").mkdir(parents=True, exist_ok=True)
    chosen = dict(texts) if texts is not None else layer_texts(slug)
    for name, txt in chosen.items():
        (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")
    probe = {"version": "1.0.0", "tier": tier}
    compiled, _names = VALIDATOR.compile_layers_bytes(pack, probe)
    if target_tokens is not None:
        for _attempt in range(6):
            measured = VALIDATOR.est_tokens(compiled.decode("utf-8"))
            if measured == target_tokens:
                break
            if measured > target_tokens:
                raise AssertionError(
                    "base pack exceeds target tokens: %r > %r"
                    % (measured, target_tokens)
                )
            deficit = 4 * target_tokens - len(compiled)
            pad = pad_text_for_deficit(deficit, pad_char)
            last = pack / "layers" / "04-exemplars.md"
            last.write_text(
                last.read_text(encoding="utf-8").rstrip("\n") + pad + "\n",
                encoding="utf-8",
            )
            compiled, _names = VALIDATOR.compile_layers_bytes(pack, probe)
        measured = VALIDATOR.est_tokens(compiled.decode("utf-8"))
        if measured != target_tokens:
            raise AssertionError(
                "padding missed target: %r != %r" % (measured, target_tokens)
            )
        if len(compiled) != 4 * target_tokens:
            raise AssertionError("compiled byte length missed 4 * target")
    (pack / "INCODA.md").write_bytes(compiled)
    manifest = manifest_for(slug, tier, compiled)
    write_manifest(pack, manifest)
    write_bench(pack, slug)
    return pack, manifest, compiled


def refresh_manifest(pack, slug, tier, compiled, overrides=None):
    manifest = manifest_for(slug, tier, compiled, overrides=overrides)
    write_manifest(pack, manifest)
    return manifest


def run_cli_validate(root, min_packs):
    return subprocess.run(
        [sys.executable, str(TOOL), "validate", "--root", str(root),
         "--min-packs", str(min_packs)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=60,
    )


def serialized_result(errs, summary):
    blob = json.dumps(
        {"errs": list(errs), "summary": summary}, sort_keys=True
    ).encode("utf-8")
    return blob


def mutate_manifest(pack, changes):
    path = pack / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for key, value in changes.items():
        if value is _DELETE_KEY:
            manifest.pop(key, None)
        else:
            manifest[key] = value
    write_manifest(pack, manifest)
    return manifest


class TokenBoundaryBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="incodafab_tokens_")
        self.tmp_root = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def assert_clean(self, combined):
        if isinstance(combined, bytes):
            self.assertNotIn(EM_DASH_UTF8, combined)
            combined = combined.decode("utf-8", errors="ignore")
        self.assertNotIn(EM_DASH, combined)
        self.assertNotIn(str(self.tmp_root), combined)
        self.assertNotIn(str(ROOT), combined)
        home = str(pathlib.Path.home())
        if home and home != "/":
            self.assertNotIn(home, combined)
        self.assertIsNone(
            HOME_OR_ROOT_RE.search(combined),
            "host path leak in output: %r" % combined[:200],
        )

    def assert_accepted(self, pack, expected_tokens=None):
        errs, summary = VALIDATOR.validate_pack(pathlib.Path(pack))
        self.assertEqual(errs, [])
        self.assertTrue(summary)
        if expected_tokens is not None:
            self.assertEqual(summary["tokens_est"], expected_tokens)
        self.assert_clean(serialized_result(errs, summary))
        return summary

    def assert_rejected(self, pack, needles=()):
        errs, summary = VALIDATOR.validate_pack(pathlib.Path(pack))
        self.assertIsInstance(errs, list)
        self.assertTrue(errs, "expected rejection for pack")
        joined = "\n".join(errs)
        for needle in needles:
            self.assertIn(needle, joined)
        self.assert_clean(serialized_result(errs, summary))
        return errs, summary


class TestPinnedConstantsAndEmpty(TokenBoundaryBase):
    def test_pinned_ceiling_constants(self):
        self.assertEqual(TIER_CEILINGS, EXPECTED_TIER_CEILINGS)
        self.assertEqual(TIER_CEILINGS["micro"], 2500)
        self.assertEqual(TIER_CEILINGS["standard"], 8000)
        self.assertEqual(TIER_CEILINGS["full"], 15000)
        self.assertEqual(TOKEN_CEILING, GLOBAL_CEILING)
        self.assertEqual(TOKEN_CEILING, TIER_CEILINGS["full"])
        self.assertLess(TIER_CEILINGS["micro"], TIER_CEILINGS["standard"])
        self.assertLess(TIER_CEILINGS["standard"], TIER_CEILINGS["full"])

    def test_empty_and_tiny_inputs(self):
        self.assertEqual(VALIDATOR.est_tokens(""), 1)
        self.assertEqual(VALIDATOR.est_tokens(""), TOKEN_CEILING - 14999)
        for text, expected in (
            ("x", 1), ("xx", 1), ("xxx", 1), ("xxxx", 1),
            ("xxxxx", 2), ("xxxxxxxx", 2), ("xxxxxxxxx", 3),
        ):
            with self.subTest(text=text):
                self.assertEqual(VALIDATOR.est_tokens(text), expected)
                self.assertEqual(VALIDATOR.est_tokens(text),
                                 VALIDATOR.est_tokens(text))

    def test_all_empty_layers_pack_is_accepted(self):
        texts = {name: "" for name in REQUIRED_5_LAYERS}
        pack, _man, compiled = build_pack(
            self.tmp_root / "empty-layers", "empty-layers-pack",
            tier="micro", texts=texts,
        )
        summary = self.assert_accepted(pack)
        self.assertLess(summary["tokens_est"], TIER_CEILINGS["micro"])
        self.assertEqual(
            summary["tokens_est"],
            VALIDATOR.est_tokens(compiled.decode("utf-8")),
        )
        self.assertNotIn(EM_DASH_UTF8, compiled)


class TestAsciiTokenBoundaries(TokenBoundaryBase):
    def test_ceiling_minus1_ceiling_plus1_byte_intervals(self):
        for tier, ceiling in sorted(EXPECTED_TIER_CEILINGS.items()):
            for byte_len, expected in token_boundary_byte_lengths(ceiling):
                text = text_with_exact_bytes(byte_len, "x")
                with self.subTest(tier=tier, byte_len=byte_len):
                    self.assertEqual(len(text.encode("utf-8")), byte_len)
                    self.assertEqual(VALIDATOR.est_tokens(text), expected)

    def test_plus_one_token_is_exactly_one_over(self):
        for ceiling in (2500, 8000, 15000):
            at = text_with_exact_bytes(4 * ceiling, "x")
            over = text_with_exact_bytes(4 * ceiling + 4, "x")
            self.assertEqual(VALIDATOR.est_tokens(at), ceiling)
            self.assertEqual(VALIDATOR.est_tokens(over), ceiling + 1)
            self.assertEqual(
                VALIDATOR.est_tokens(over) - VALIDATOR.est_tokens(at), 1
            )

    def test_seeded_ascii_property_and_repeat(self):
        rng = random.Random(20240229)
        alphabet = "abz09 XYZ"
        for _i in range(200):
            text = "".join(
                rng.choice(alphabet) for _ in range(rng.randint(0, 400))
            )
            expected = max(1, (len(text.encode("utf-8")) + 3) // 4)
            self.assertEqual(VALIDATOR.est_tokens(text), expected)
            self.assertEqual(VALIDATOR.est_tokens(text),
                             VALIDATOR.est_tokens(text))
            grown = text + "xxxx"
            if text and len(text.encode("utf-8")) % 4 == 0:
                self.assertEqual(VALIDATOR.est_tokens(grown), expected + 1)


class TestUnicodeTokenBoundaries(TokenBoundaryBase):
    def test_multibyte_characters_at_every_ceiling(self):
        probes = (("\u00e9", 2), ("\u20ac", 3), ("\U0001F600", 4))
        for char, width in probes:
            self.assertEqual(len(char.encode("utf-8")), width)
            for ceiling in (2500, 8000, 15000):
                for token_count in (ceiling - 1, ceiling, ceiling + 1):
                    for byte_len, expected in (
                        (4 * token_count - 3, token_count),
                        (4 * token_count, token_count),
                        (4 * token_count + 1, token_count + 1),
                    ):
                        text = text_with_exact_bytes(byte_len, char)
                        with self.subTest(width=width, byte_len=byte_len):
                            self.assertEqual(
                                len(text.encode("utf-8")), byte_len
                            )
                            self.assertEqual(
                                VALIDATOR.est_tokens(text), expected
                            )

    def test_unicode_counts_bytes_not_characters(self):
        self.assertEqual(VALIDATOR.est_tokens("\u00e9" * 2), 1)
        self.assertEqual(VALIDATOR.est_tokens("\u00e9" * 4), 2)
        self.assertEqual(VALIDATOR.est_tokens("\u20ac" * 4), 3)
        self.assertEqual(VALIDATOR.est_tokens("\U0001F600" * 1), 1)
        self.assertEqual(VALIDATOR.est_tokens("\U0001F600" * 4), 4)
        self.assertEqual(VALIDATOR.est_tokens("\U0001F600" * 5), 5)
        mixed = "ab" + "\u00e9" + "\u20ac" + "\U0001F600"
        self.assertEqual(len(mixed.encode("utf-8")), 2 + 2 + 3 + 4)
        self.assertEqual(
            VALIDATOR.est_tokens(mixed),
            max(1, (len(mixed.encode("utf-8")) + 3) // 4),
        )

    def test_seeded_unicode_property_monotonic_and_repeat(self):
        rng = random.Random(987654321)
        alphabet = "abz09 \u00e9\u4e2d\u20ac\U0001F600"
        for _i in range(200):
            text = "".join(
                rng.choice(alphabet) for _ in range(rng.randint(0, 300))
            )
            expected = max(1, (len(text.encode("utf-8")) + 3) // 4)
            self.assertEqual(VALIDATOR.est_tokens(text), expected)
            self.assertEqual(VALIDATOR.est_tokens(text),
                             VALIDATOR.est_tokens(text))
            for extra in ("x", "\u00e9", "\U0001F600"):
                self.assertGreaterEqual(
                    VALIDATOR.est_tokens(text + extra), expected
                )


class TestPackTierBoundaries(TokenBoundaryBase):
    def test_ceiling_minus1_and_ceiling_accepted_per_tier(self):
        for tier, ceiling in sorted(EXPECTED_TIER_CEILINGS.items()):
            for target in (ceiling - 1, ceiling):
                with self.subTest(tier=tier, target=target):
                    slug = "bound-%s-%d-pack" % (tier, target)
                    pack, _man, compiled = build_pack(
                        self.tmp_root / slug, slug,
                        tier=tier, target_tokens=target,
                    )
                    self.assertEqual(len(compiled), 4 * target)
                    summary = self.assert_accepted(pack, target)
                    self.assertEqual(summary["tier"], tier)
                    self.assertNotIn(EM_DASH_UTF8, compiled)

    def test_ceiling_plus1_rejected_per_tier_with_budget_message(self):
        for tier, ceiling in sorted(EXPECTED_TIER_CEILINGS.items()):
            with self.subTest(tier=tier):
                slug = "over-%s-pack" % tier
                pack, _man, _compiled = build_pack(
                    self.tmp_root / slug, slug,
                    tier=tier, target_tokens=ceiling + 1,
                )
                errs, summary = self.assert_rejected(
                    pack,
                    needles=(
                        "exceeds %s budget" % tier,
                        "%d > %d" % (ceiling + 1, ceiling),
                    ),
                )
                self.assertEqual(summary["tokens_est"], ceiling + 1)
                joined = "\n".join(errs)
                if tier == "full":
                    self.assertIn("exceeds global token ceiling", joined)
                else:
                    self.assertNotIn("exceeds global token ceiling", joined)

    def test_global_ceiling_boundary_messages_at_15000(self):
        slug = "global-bound-pack"
        pack, _man, _compiled = build_pack(
            self.tmp_root / slug, slug, tier="full", target_tokens=15001,
        )
        errs, summary = self.assert_rejected(
            pack,
            needles=(
                "exceeds global token ceiling (15001 > 15000)",
                "exceeds full budget (15001 > 15000)",
            ),
        )
        self.assertEqual(summary["tokens_est"], 15001)
        self.assert_clean("\n".join(errs))


class TestUnicodeAndLargePacks(TokenBoundaryBase):
    def test_unicode_padded_pack_at_micro_ceiling(self):
        pack, _man, compiled = build_pack(
            self.tmp_root / "uni-micro", "uni-micro-pack",
            tier="micro", target_tokens=2500, pad_char="\u00e9",
        )
        self.assertEqual(len(compiled), 4 * 2500)
        summary = self.assert_accepted(pack, 2500)
        self.assertEqual(summary["tier"], "micro")

    def test_unicode_padded_pack_one_over_micro_ceiling(self):
        pack, _man, _compiled = build_pack(
            self.tmp_root / "uni-over", "uni-over-pack",
            tier="micro", target_tokens=2501, pad_char="\u20ac",
        )
        _errs, summary = self.assert_rejected(
            pack, needles=("exceeds micro budget (2501 > 2500)",)
        )
        self.assertEqual(summary["tokens_est"], 2501)

    def test_emoji_padded_pack_at_standard_ceiling(self):
        pack, _man, compiled = build_pack(
            self.tmp_root / "emoji-std", "emoji-std-pack",
            tier="standard", target_tokens=8000, pad_char="\U0001F600",
        )
        self.assertEqual(len(compiled), 4 * 8000)
        self.assert_accepted(pack, 8000)

    def test_large_synthetic_estimates(self):
        self.assertEqual(VALIDATOR.est_tokens("x" * 1000003), 250001)
        self.assertEqual(VALIDATOR.est_tokens("\u00e9" * 500000), 250000)
        self.assertEqual(
            VALIDATOR.est_tokens("x" * 1000003),
            VALIDATOR.est_tokens("x" * 1000003),
        )
        rng = random.Random(1234)
        alphabet = "ab\u00e9\u20ac\U0001F600"
        big = "".join(rng.choice(alphabet) for _ in range(50000))
        expected = max(1, (len(big.encode("utf-8")) + 3) // 4)
        self.assertEqual(VALIDATOR.est_tokens(big), expected)
        self.assertGreater(expected, GLOBAL_CEILING)

    def test_large_pack_well_over_global_ceiling(self):
        pack, _man, _compiled = build_pack(
            self.tmp_root / "huge", "huge-pack",
            tier="full", target_tokens=16500,
        )
        _errs, summary = self.assert_rejected(
            pack,
            needles=(
                "exceeds global token ceiling (16500 > 15000)",
                "16500 > 15000",
            ),
        )
        self.assertEqual(summary["tokens_est"], 16500)


class TestManifestBudgetBoundaries(TokenBoundaryBase):
    def _small_pack(self, label):
        slug = "%s-pack" % label
        pack, _man, _compiled = build_pack(self.tmp_root / label, slug,
                                           tier="micro")
        return pack, slug

    def test_token_budget_at_ceiling_accepted_over_ceiling_rejected(self):
        pack, _slug = self._small_pack("budget")
        mutate_manifest(pack, {"token_budget": 2500})
        self.assert_accepted(pack)
        mutate_manifest(pack, {"token_budget": 2501})
        self.assert_rejected(
            pack,
            needles=("token_budget (2501) exceeds tier 'micro' "
                     "ceiling (2500)",),
        )
        mutate_manifest(pack, {"token_budget": 15000})
        self.assert_rejected(
            pack,
            needles=("token_budget (15000) exceeds tier 'micro' "
                     "ceiling (2500)",),
        )

    def test_token_budget_missing_or_zero_defaults_to_tier_cap(self):
        pack, _slug = self._small_pack("budget-default")
        mutate_manifest(pack, {"token_budget": _DELETE_KEY})
        self.assert_accepted(pack)
        mutate_manifest(pack, {"token_budget": 0})
        self.assert_accepted(pack)

    def test_actual_tokens_est_off_by_one_at_ceiling(self):
        slug = "actual-bound-pack"
        pack, _man, compiled = build_pack(
            self.tmp_root / slug, slug, tier="micro", target_tokens=2500,
        )
        refresh_manifest(pack, slug, "micro", compiled,
                         overrides={"actual_tokens_est": 2501})
        self.assert_rejected(pack, needles=("actual_tokens_est mismatch",))
        refresh_manifest(pack, slug, "micro", compiled,
                         overrides={"actual_tokens_est": 2499})
        self.assert_rejected(pack, needles=("actual_tokens_est mismatch",))
        refresh_manifest(pack, slug, "micro", compiled)
        self.assert_accepted(pack, 2500)


class TestDeterministicRepeatRuns(TokenBoundaryBase):
    def test_library_repeat_runs_identical_for_accept_and_reject(self):
        good, _m1, _c1 = build_pack(
            self.tmp_root / "rep-good", "rep-good-pack",
            tier="standard", target_tokens=8000,
        )
        bad, _m2, _c2 = build_pack(
            self.tmp_root / "rep-bad", "rep-bad-pack",
            tier="standard", target_tokens=8001,
        )
        for pack in (good, bad):
            first = serialized_result(*VALIDATOR.validate_pack(pack))
            second = serialized_result(*VALIDATOR.validate_pack(pack))
            third = serialized_result(*VALIDATOR.validate_pack(pack))
            self.assertEqual(first, second)
            self.assertEqual(second, third)
            self.assert_clean(first)

    def test_cli_repeat_runs_identical_and_clean_when_valid(self):
        root = self.tmp_root / "cli-valid"
        root.mkdir(parents=True)
        build_pack(root, "cli-minus-pack", tier="micro", target_tokens=2499)
        build_pack(root, "cli-exact-pack", tier="full", target_tokens=15000)
        outputs = []
        for _run in range(2):
            proc = run_cli_validate(root, 2)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            outputs.append((proc.stdout, proc.stderr, proc.returncode))
            self.assert_clean((root / "CATALOG.json").read_bytes())
        self.assertEqual(outputs[0], outputs[1])
        self.assertIn("VALIDATED 2 Incoda packs", outputs[0][0])
        self.assert_clean(outputs[0][0] + outputs[0][1])

    def test_cli_repeat_runs_identical_and_clean_when_over_ceiling(self):
        root = self.tmp_root / "cli-over"
        root.mkdir(parents=True)
        build_pack(root, "cli-over-pack", tier="micro", target_tokens=2501)
        outputs = []
        for _run in range(2):
            proc = run_cli_validate(root, 1)
            self.assertEqual(proc.returncode, 1)
            outputs.append((proc.stdout, proc.stderr, proc.returncode))
        self.assertEqual(outputs[0], outputs[1])
        self.assertIn("exceeds micro budget (2501 > 2500)", outputs[0][1])
        self.assert_clean(outputs[0][0] + outputs[0][1])

    def test_cli_no_packs_error_is_clean_and_repeatable(self):
        root = self.tmp_root / "cli-empty"
        root.mkdir(parents=True)
        outputs = []
        for _run in range(2):
            proc = run_cli_validate(root, 1)
            self.assertEqual(proc.returncode, 1)
            outputs.append((proc.stdout, proc.stderr, proc.returncode))
        self.assertEqual(outputs[0], outputs[1])
        self.assertIn("Found only 0 Incoda packs", outputs[0][1])
        self.assert_clean(outputs[0][0] + outputs[0][1])


class TestZeroOrphanHelpers(TokenBoundaryBase):
    def test_every_module_level_helper_is_called(self):
        source = pathlib.Path(__file__).read_text(encoding="utf-8")
        self.assertNotIn(EM_DASH, source)
        tree = ast.parse(source)
        helper_names = [
            node.name for node in tree.body
            if isinstance(node, ast.FunctionDef)
        ]
        referenced = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                referenced.add(node.id)
            elif isinstance(node, ast.Attribute):
                referenced.add(node.attr)
        self.assertTrue(helper_names)
        orphans = [n for n in helper_names if n not in referenced]
        self.assertEqual(orphans, [], "orphan helpers: %r" % orphans)
        for name in helper_names:
            self.assertIn(name, referenced)


if __name__ == "__main__":
    unittest.main()
