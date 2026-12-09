"""Mutation-boundary tests for tools/incodafab.py.

Stdlib unittest only. Synthetic tempfile trees only; the real helpers
(validate_pack, discover_packs, compile_layers_bytes) are loaded from
tools/incodafab.py by file path. Expected ceilings, skip names, and
layer names below are hard-coded from the specification, not read
from the module, so a shifted constant in the tool is caught.

Boundaries targeted (each mutant flip must change an exact verdict):
- token totals at T-1, T, T+1 for every tier ceiling T
  (micro 2500, standard 8000, full 15000, the last also the global cap)
- declared token_budget at cap-1, cap, cap+1
- skip-list names (including case variants) versus pack-like siblings
- dot-directory siblings carrying a manifest
- malformed manifest JSON (empty, truncated, garbage, bad UTF-8,
  valid JSON non-objects)
- missing exactly one of layers 00 to 04, recompiled and rehashed so
  only the missing-layer check can fire
- a duplicate-prefix extra layer (02-skills-copy.md), recompiled and
  rehashed so only the extra-layer check can fire, plus exact
  compile order of the clean 00 to 04 sequence
- empty pack directory, INCODA-only pack, manifest-only pack
Repeated validate/discover/compile runs must be byte-identical, and
no error message may leak the tempfile root or contain U+2014.
"""

import hashlib
import importlib.util
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"

# Hand-specified constants (independent of the tool source).
EXPECTED_TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
EXPECTED_TOKEN_CEILING = 15000
EXPECTED_SKIP_DIRS = {
    ".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals",
}
EXPECTED_REQUIRED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)
SLUG = "fixture-pack"
BASE_LAYER_TEXTS = {
    "00-persona.md": "Boundary persona text for deterministic mutation packs.",
    "01-rules.md": "Boundary rules: exact ceilings pass, one over fails.",
    "02-skills.md": "Boundary skills: build synthetic packs in temp trees only.",
    "03-tools-scripts.md": "Boundary tools: run the real validator helpers.",
    "04-exemplars.md": "Boundary exemplars: a minimal valid pack passes cleanly.",
}


def load_tool_module():
    spec = importlib.util.spec_from_file_location("incodafab_boundary_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = load_tool_module()


def local_est_tokens(byte_len):
    # Independent replica of est_tokens: max(1, (len + 3) // 4) on bytes.
    return max(1, (byte_len + 3) // 4)


def read_manifest(pack):
    return json.loads((pack / "manifest.json").read_text(encoding="utf-8"))


def write_manifest(pack, manifest):
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def build_pack(root, slug=SLUG, tier="full", target_tokens=None, token_budget=None):
    """Build one valid pack under root/slug. Returns (pack, manifest, compiled).

    target_tokens pads the last layer so compiled length is exactly
    4 * target_tokens bytes, giving est_tokens == target_tokens
    (since (4T + 3) // 4 == T and (4T + 1) would give T + 1).
    """
    if token_budget is None:
        token_budget = EXPECTED_TIER_CEILINGS[tier]
    root = pathlib.Path(root)
    pack = root / slug
    (pack / "layers").mkdir(parents=True)
    (pack / "bench").mkdir(parents=True)
    layer_texts = dict(BASE_LAYER_TEXTS)
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Boundary Fixture Pack",
        "version": "1.0.0",
        "tier": tier,
        "token_budget": token_budget,
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
        "oracle_kind": "python_exec",
    }

    def write_layers(texts):
        for name, txt in texts.items():
            (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")

    write_layers(layer_texts)
    compiled, _names = VALIDATOR.compile_layers_bytes(pack, manifest)
    if target_tokens is not None:
        target_len = 4 * target_tokens
        filler_len = target_len - len(compiled)
        if filler_len <= 0:
            raise ValueError("target_len must exceed unpadded compiled length")
        layer_texts["04-exemplars.md"] = (
            BASE_LAYER_TEXTS["04-exemplars.md"] + "\n" + ("x" * (filler_len - 1))
        )
        write_layers(layer_texts)
        compiled, _names = VALIDATOR.compile_layers_bytes(pack, manifest)
        if len(compiled) != target_len:
            raise AssertionError(
                "padding miss: compiled %d bytes, want %d" % (len(compiled), target_len)
            )
        if local_est_tokens(len(compiled)) != target_tokens:
            raise AssertionError("est miss for target %d" % target_tokens)
    (pack / "INCODA.md").write_bytes(compiled)
    manifest["byte0_sha256"] = hashlib.sha256(compiled).hexdigest()
    manifest["layers_sha256"] = hashlib.sha256(compiled).hexdigest()
    manifest["actual_tokens_est"] = local_est_tokens(len(compiled))
    write_manifest(pack, manifest)
    dev_tasks = [
        {"id": slug + "-dev-01", "prompt": "Add two integers in python code.",
         "oracle_kind": "python_exec"},
        {"id": slug + "-dev-02", "prompt": "Multiply two integers in python code.",
         "oracle_kind": "python_exec"},
    ]
    unseen_tasks = [
        {"id": slug + "-unseen-01", "prompt": "Reverse a short string in python code.",
         "oracle_kind": "python_exec"},
        {"id": slug + "-unseen-02", "prompt": "Count vowels in a word in python code.",
         "oracle_kind": "python_exec"},
    ]
    (pack / "bench" / "dev.jsonl").write_text(
        "".join(json.dumps(t) + "\n" for t in dev_tasks), encoding="utf-8"
    )
    (pack / "bench" / "unseen.jsonl").write_text(
        "".join(json.dumps(t) + "\n" for t in unseen_tasks), encoding="utf-8"
    )
    return pack, manifest, compiled


def rebuild_incoda(pack):
    """Recompile INCODA.md from current layers/ and refresh manifest hashes.

    Used after deleting or adding a layer so every check except the
    missing/extra layer check itself stays green (isolation).
    """
    manifest = read_manifest(pack)
    compiled, names = VALIDATOR.compile_layers_bytes(pack, manifest)
    (pack / "INCODA.md").write_bytes(compiled)
    manifest["byte0_sha256"] = hashlib.sha256(compiled).hexdigest()
    manifest["layers_sha256"] = hashlib.sha256(compiled).hexdigest()
    manifest["actual_tokens_est"] = local_est_tokens(len(compiled))
    write_manifest(pack, manifest)
    return compiled, names, manifest


def assert_clean_messages(case, errs, tmp_root):
    joined = "\n".join(errs)
    case.assertNotIn("\u2014", joined)
    case.assertNotIn(str(tmp_root), joined)
    try:
        resolved = str(pathlib.Path(tmp_root).resolve())
    except OSError:
        resolved = str(tmp_root)
    case.assertNotIn(resolved, joined)
    case.assertNotIn("/home/", joined)
    case.assertNotIn("/root/", joined)
    case.assertNotIn("/data/tmp", joined)


def manifest_only_dir(root, name):
    d = pathlib.Path(root) / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text("{}\n", encoding="utf-8")
    return d


class TestConstantsExact(unittest.TestCase):
    def test_source_constants_match_spec_exactly(self):
        self.assertEqual(VALIDATOR.TIER_CEILINGS, EXPECTED_TIER_CEILINGS)
        self.assertEqual(VALIDATOR.TOKEN_CEILING, EXPECTED_TOKEN_CEILING)
        self.assertEqual(set(VALIDATOR.SKIP_DIRS), EXPECTED_SKIP_DIRS)
        self.assertEqual(tuple(VALIDATOR.REQUIRED_5_LAYERS), EXPECTED_REQUIRED_LAYERS)
        # Arithmetic witnesses that shifted constants die: ceilings differ.
        self.assertEqual(EXPECTED_TIER_CEILINGS["standard"] - EXPECTED_TIER_CEILINGS["micro"], 5500)
        self.assertEqual(EXPECTED_TIER_CEILINGS["full"] - EXPECTED_TIER_CEILINGS["standard"], 7000)


class TestTierTokenBoundaries(unittest.TestCase):
    def test_token_totals_at_and_over_each_tier_ceiling(self):
        with tempfile.TemporaryDirectory(prefix="incoda_tierbound_") as td:
            base = pathlib.Path(td)
            for tier in ("micro", "standard", "full"):
                cap = EXPECTED_TIER_CEILINGS[tier]
                for label, tokens in (("minus1", cap - 1), ("exact", cap), ("plus1", cap + 1)):
                    with self.subTest(tier=tier, label=label, tokens=tokens):
                        case_root = base / ("%s-%s" % (tier, label))
                        pack, _man, compiled = build_pack(
                            case_root, tier=tier, target_tokens=tokens
                        )
                        self.assertEqual(local_est_tokens(len(compiled)), tokens)
                        self.assertEqual(VALIDATOR.est_tokens(compiled.decode("utf-8")), tokens)
                        errs, summary = VALIDATOR.validate_pack(pack)
                        self.assertEqual(summary["tokens_est"], tokens)
                        self.assertEqual(summary["tier"], tier)
                        if tokens <= cap:
                            self.assertEqual(errs, [])
                        elif tier == "full":
                            self.assertEqual(
                                errs,
                                [
                                    "%s: INCODA.md exceeds global token ceiling (%d > 15000)"
                                    % (SLUG, tokens),
                                    "%s: INCODA.md exceeds full budget (%d > 15000)"
                                    % (SLUG, tokens),
                                ],
                            )
                        else:
                            self.assertEqual(
                                errs,
                                [
                                    "%s: INCODA.md exceeds %s budget (%d > %d)"
                                    % (SLUG, tier, tokens, cap)
                                ],
                            )
                        assert_clean_messages(self, errs, case_root)

    def test_declared_token_budget_at_and_over_tier_cap(self):
        with tempfile.TemporaryDirectory(prefix="incoda_budgetbound_") as td:
            base = pathlib.Path(td)
            for label, budget in (("minus1", 2499), ("exact", 2500), ("plus1", 2501)):
                with self.subTest(label=label, budget=budget):
                    case_root = base / ("budget-" + label)
                    pack, _man, _compiled = build_pack(
                        case_root, tier="micro", token_budget=budget
                    )
                    errs, summary = VALIDATOR.validate_pack(pack)
                    self.assertEqual(summary["tier"], "micro")
                    self.assertLess(summary["tokens_est"], 2499)
                    if budget <= 2500:
                        self.assertEqual(errs, [])
                    else:
                        self.assertEqual(
                            errs,
                            [
                                "%s: token_budget (2501) exceeds tier 'micro' ceiling (2500)"
                                % SLUG
                            ],
                        )
                    assert_clean_messages(self, errs, case_root)


class TestDiscoveryBoundaries(unittest.TestCase):
    def test_skip_list_siblings_excluded_but_pack_like_siblings_discovered(self):
        with tempfile.TemporaryDirectory(prefix="incoda_skip_") as td:
            root = pathlib.Path(td)
            # Pack-like siblings: manifest-bearing, not in the skip list.
            for name in (
                "alpha-pack", "documentation", "evals-pack", "git",
                "github", "my-tools", "toolshed", "zeta-pack",
            ):
                manifest_only_dir(root, name)
            # Exact skip-list names plus case variants (casefold matching).
            for name in (
                "tools", "TOOLS", "Docs", "docs", "evals", "sidora",
                "_star", "__pycache__", ".git", ".github",
            ):
                manifest_only_dir(root, name)
            # Non-qualifying siblings: empty dir, INCODA-only dir, file.
            (root / "empty-pack").mkdir()
            incoda_only = root / "incoda-only"
            incoda_only.mkdir()
            (incoda_only / "INCODA.md").write_text("x\n", encoding="utf-8")
            (root / "notes.txt").write_text("not a dir\n", encoding="utf-8")
            # Nested manifest must not be discovered at top level.
            nested = root / "outer" / "inner-pack"
            nested.mkdir(parents=True)
            (nested / "manifest.json").write_text("{}\n", encoding="utf-8")

            expected = [
                "alpha-pack", "documentation", "evals-pack", "git",
                "github", "my-tools", "toolshed", "zeta-pack",
            ]
            first = [p.name for p in VALIDATOR.discover_packs(root)]
            second = [p.name for p in VALIDATOR.discover_packs(root)]
            self.assertEqual(first, expected)
            self.assertEqual(second, expected)
            self.assertEqual(first, second)

    def test_dot_directories_excluded_even_with_manifest(self):
        with tempfile.TemporaryDirectory(prefix="incoda_dot_") as td:
            root = pathlib.Path(td)
            for name in (".hidden-pack", ".tools", ".pack", ".alpha-pack"):
                manifest_only_dir(root, name)
            manifest_only_dir(root, "visible-pack")
            manifest_only_dir(root, "visible2-pack")
            first = [p.name for p in VALIDATOR.discover_packs(root)]
            second = [p.name for p in VALIDATOR.discover_packs(root)]
            self.assertEqual(first, ["visible-pack", "visible2-pack"])
            self.assertEqual(second, ["visible-pack", "visible2-pack"])


class TestMalformedManifest(unittest.TestCase):
    def test_malformed_manifest_json_variants_rejected_without_leaks(self):
        cases = [
            ("empty", b"", "invalid manifest.json ("),
            ("truncated", b'{"schema": "mogos.incoda/2.1", "slug": ', "invalid manifest.json ("),
            ("garbage", b"{ not json at all", "invalid manifest.json ("),
            ("bad-utf8", b'{"slug": "\xff\xfe"}', "manifest.json is not valid UTF-8 ("),
            ("list", b"[1, 2, 3]", "must be a JSON object"),
            ("string", b'"just a string"', "must be a JSON object"),
            ("number", b"12345", "must be a JSON object"),
        ]
        with tempfile.TemporaryDirectory(prefix="incoda_badman_") as td:
            base = pathlib.Path(td)
            for label, raw, needle in cases:
                with self.subTest(label=label):
                    case_root = base / label
                    pack, _man, _compiled = build_pack(case_root, tier="standard")
                    pre_errs, _pre = VALIDATOR.validate_pack(pack)
                    self.assertEqual(pre_errs, [])
                    (pack / "manifest.json").write_bytes(raw)
                    errs1, summary1 = VALIDATOR.validate_pack(pack)
                    errs2, summary2 = VALIDATOR.validate_pack(pack)
                    self.assertEqual(errs1, errs2)
                    self.assertEqual(summary1, summary2)
                    self.assertEqual(summary1, {})
                    self.assertEqual(len(errs1), 1)
                    self.assertIn(needle, errs1[0])
                    self.assertTrue(errs1[0].startswith("%s: " % SLUG))
                    if needle.endswith("must be a JSON object"):
                        self.assertEqual(
                            errs1, ["%s: manifest.json must be a JSON object" % SLUG]
                        )
                    assert_clean_messages(self, errs1, case_root)


class TestLayerBoundaries(unittest.TestCase):
    def test_missing_single_layer_among_00_to_04_isolated(self):
        with tempfile.TemporaryDirectory(prefix="incoda_missinglayer_") as td:
            base = pathlib.Path(td)
            for idx, missing in enumerate(EXPECTED_REQUIRED_LAYERS):
                with self.subTest(missing=missing):
                    case_root = base / ("missing-%d" % idx)
                    pack, _man, _compiled = build_pack(case_root, tier="standard")
                    pre_errs, _pre = VALIDATOR.validate_pack(pack)
                    self.assertEqual(pre_errs, [])
                    (pack / "layers" / missing).unlink()
                    _compiled2, names2, _man2 = rebuild_incoda(pack)
                    self.assertEqual(
                        names2,
                        [n for n in EXPECTED_REQUIRED_LAYERS if n != missing],
                    )
                    errs, _summary = VALIDATOR.validate_pack(pack)
                    self.assertEqual(
                        errs,
                        [
                            "%s: layers/ missing required 5-layer files: ['%s']"
                            % (SLUG, missing)
                        ],
                    )
                    assert_clean_messages(self, errs, case_root)

    def test_duplicate_prefix_layer_is_extra_and_compile_order_is_exact(self):
        with tempfile.TemporaryDirectory(prefix="incoda_duplayer_") as td:
            root = pathlib.Path(td)
            pack, _man, compiled = build_pack(root, tier="standard")
            pre_errs, _pre = VALIDATOR.validate_pack(pack)
            self.assertEqual(pre_errs, [])
            # Clean compile: exact names and marker order 00 to 04.
            compiled_a, names_a = VALIDATOR.compile_layers_bytes(pack, read_manifest(pack))
            compiled_b, names_b = VALIDATOR.compile_layers_bytes(pack, read_manifest(pack))
            self.assertEqual(compiled_a, compiled_b)
            self.assertEqual(compiled_a, compiled)
            self.assertEqual(names_a, list(EXPECTED_REQUIRED_LAYERS))
            self.assertEqual(names_b, list(EXPECTED_REQUIRED_LAYERS))
            markers = [
                line
                for line in compiled_a.decode("utf-8").splitlines()
                if line.startswith("<!-- LAYER: ")
            ]
            self.assertEqual(
                markers,
                ["<!-- LAYER: %s -->" % n for n in EXPECTED_REQUIRED_LAYERS],
            )
            # Duplicate 02-prefix layer, recompiled + rehashed: only extra fires.
            (pack / "layers" / "02-skills-copy.md").write_text(
                BASE_LAYER_TEXTS["02-skills.md"] + "\n", encoding="utf-8"
            )
            _compiled2, names2, _man2 = rebuild_incoda(pack)
            self.assertEqual(
                names2,
                [
                    "00-persona.md", "01-rules.md", "02-skills-copy.md",
                    "02-skills.md", "03-tools-scripts.md", "04-exemplars.md",
                ],
            )
            errs, _summary = VALIDATOR.validate_pack(pack)
            self.assertEqual(
                errs,
                [
                    "%s: layers/ has unexpected extra files: ['02-skills-copy.md']"
                    % SLUG
                ],
            )
            assert_clean_messages(self, errs, root)


class TestEmptyPackBoundaries(unittest.TestCase):
    def test_empty_pack_directory_and_incoda_manifest_asymmetry(self):
        with tempfile.TemporaryDirectory(prefix="incoda_empty_") as td:
            root = pathlib.Path(td)
            # Empty pack directory: not discovered, exact missing-INCODA error.
            empty = root / "empty-pack"
            empty.mkdir()
            self.assertEqual(VALIDATOR.discover_packs(root), [])
            errs1, summary1 = VALIDATOR.validate_pack(empty)
            errs2, summary2 = VALIDATOR.validate_pack(empty)
            self.assertEqual(errs1, ["empty-pack: missing INCODA.md"])
            self.assertEqual(errs1, errs2)
            self.assertEqual(summary1, {})
            self.assertEqual(summary2, {})
            assert_clean_messages(self, errs1, root)

            # INCODA-only: still not discovered (discovery needs manifest),
            # and validate reports the missing manifest exactly.
            incoda_only = root / "incoda-only"
            incoda_only.mkdir()
            (incoda_only / "INCODA.md").write_text("x\n", encoding="utf-8")
            self.assertEqual(
                [p.name for p in VALIDATOR.discover_packs(root)], []
            )
            errs3, summary3 = VALIDATOR.validate_pack(incoda_only)
            self.assertEqual(errs3, ["incoda-only: missing manifest.json"])
            self.assertEqual(summary3, {})
            assert_clean_messages(self, errs3, root)

            # Manifest-only: discovered, but validate reports missing INCODA.
            manifest_only = root / "manifest-only"
            manifest_only.mkdir()
            (manifest_only / "manifest.json").write_text("{}\n", encoding="utf-8")
            self.assertEqual(
                [p.name for p in VALIDATOR.discover_packs(root)], ["manifest-only"]
            )
            errs4, summary4 = VALIDATOR.validate_pack(manifest_only)
            self.assertEqual(errs4, ["manifest-only: missing INCODA.md"])
            self.assertEqual(summary4, {})
            assert_clean_messages(self, errs4, root)


class TestDeterminism(unittest.TestCase):
    def test_repeated_validation_and_compilation_are_deterministic(self):
        with tempfile.TemporaryDirectory(prefix="incoda_determin_") as td:
            root = pathlib.Path(td)
            pack, _man, compiled = build_pack(root, tier="micro")
            results = [VALIDATOR.validate_pack(pack) for _ in range(3)]
            for errs, summary in results:
                self.assertEqual(errs, [])
            self.assertEqual(results[0][1], results[1][1])
            self.assertEqual(results[1][1], results[2][1])
            self.assertEqual(results[0][1]["slug"], SLUG)
            self.assertEqual(results[0][1]["tier"], "micro")
            self.assertEqual(
                results[0][1]["byte0_sha256"],
                hashlib.sha256(compiled).hexdigest(),
            )
            compiles = [
                VALIDATOR.compile_layers_bytes(pack, read_manifest(pack))
                for _ in range(3)
            ]
            for comp_bytes, comp_names in compiles:
                self.assertEqual(comp_bytes, compiled)
                self.assertEqual(comp_names, list(EXPECTED_REQUIRED_LAYERS))
            discoveries = [
                [p.name for p in VALIDATOR.discover_packs(root)] for _ in range(3)
            ]
            self.assertEqual(discoveries[0], [SLUG])
            self.assertEqual(discoveries[0], discoveries[1])
            self.assertEqual(discoveries[1], discoveries[2])

            # Mutated (one token over micro) verdict is also deterministic
            # and flips exactly across the boundary.
            over_root = root / "over"
            over_root.mkdir()
            over_pack, _m2, _c2 = build_pack(
                over_root, tier="micro", target_tokens=2501
            )
            over_results = [VALIDATOR.validate_pack(over_pack) for _ in range(3)]
            expected_errs = [
                "%s: INCODA.md exceeds micro budget (2501 > 2500)" % SLUG
            ]
            for errs, summary in over_results:
                self.assertEqual(errs, expected_errs)
                self.assertEqual(summary["tokens_est"], 2501)
            self.assertEqual(over_results[0][1], over_results[1][1])
            self.assertEqual(over_results[1][1], over_results[2][1])
            assert_clean_messages(self, expected_errs, over_root)


if __name__ == "__main__":
    unittest.main()
