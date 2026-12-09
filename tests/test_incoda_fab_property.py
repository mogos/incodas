"""Property and boundary tests for tools/incodafab.py.

Stdlib unittest only, hermetic tempfile trees, seeded randomness, and no
network. The real module is loaded by file location so est_tokens,
TIER_CEILINGS, TOKEN_CEILING, SKIP_DIRS, REQUIRED_5_LAYERS,
compile_layers_bytes, discover_packs and validate_pack under test are
the shipped helpers, not copies.

Coverage:
- token estimate boundaries at tier ceilings 2500, 8000, 15000 and
  just above 15000 (byte length driven, 4 bytes per token)
- empty and missing layer packs (missing files, missing INCODA.md,
  missing manifest, empty layers dir, empty layer files)
- skip-list directories (tools, docs, _star, sidora, evals, dot dirs)
- creation order independence for discovery and compilation
- byte identical validation results across two runs (library and CLI)
- no real host paths and no U+2014 character in outputs or errors
"""

import hashlib
import importlib.util
import json
import pathlib
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"
EM_DASH = "\u2014"
EM_DASH_UTF8 = b"\xe2\x80\x94"


def _load_module():
    spec = importlib.util.spec_from_file_location("incodafab_property_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = _load_module()
TIER_CEILINGS = dict(VALIDATOR.TIER_CEILINGS)
TOKEN_CEILING = int(VALIDATOR.TOKEN_CEILING)
REQUIRED_5_LAYERS = tuple(VALIDATOR.REQUIRED_5_LAYERS)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _layer_texts(slug):
    return {
        "00-persona.md": "Property persona for %s: deterministic pack builder." % slug,
        "01-rules.md": "Property rules: boundaries are checked before allocation.",
        "02-skills.md": "Property skills: seeded generation and exact recompile.",
        "03-tools-scripts.md": "Property tools: real validator helpers only.",
        "04-exemplars.md": "Property exemplars: valid packs stay byte stable.",
    }


def _bench_tasks(slug, kind):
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


def _write_manifest(pack, manifest):
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def _write_bench(pack, slug):
    (pack / "bench").mkdir(parents=True, exist_ok=True)
    for kind in ("dev", "unseen"):
        (pack / "bench" / ("%s.jsonl" % kind)).write_text(
            "".join(json.dumps(t) + "\n" for t in _bench_tasks(slug, kind)),
            encoding="utf-8",
        )


def _manifest_for(slug, tier, compiled):
    return {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Property Fixture %s" % slug,
        "version": "1.0.0",
        "tier": tier,
        "domain": "property_fuzz",
        "oracle_kind": "python_exec",
        "token_budget": TIER_CEILINGS[tier],
        "actual_tokens_est": VALIDATOR.est_tokens(compiled.decode("utf-8")),
        "byte0_sha256": _sha(compiled),
        "layers_sha256": _sha(compiled),
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }


def build_pack(root, slug, tier="standard", target_tokens=None, layer_texts=None):
    """Build a valid synthetic pack; optionally pad to an exact token count.

    Adding 4 bytes to the compiled text adds exactly 1 token under
    est_tokens, so padding is sized from the measured estimate and the
    loop re-measures until the target is hit exactly.
    """
    root = pathlib.Path(root)
    pack = root / slug
    (pack / "layers").mkdir(parents=True, exist_ok=True)
    texts = dict(layer_texts) if layer_texts is not None else _layer_texts(slug)
    for name, txt in texts.items():
        (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Property Fixture %s" % slug,
        "version": "1.0.0",
        "tier": tier,
        "domain": "property_fuzz",
        "oracle_kind": "python_exec",
        "token_budget": TIER_CEILINGS[tier],
        "actual_tokens_est": 0,
        "byte0_sha256": "",
        "layers_sha256": "",
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }
    compiled, _names = VALIDATOR.compile_layers_bytes(pack, manifest)
    if target_tokens is not None:
        for _attempt in range(4):
            current = VALIDATOR.est_tokens(compiled.decode("utf-8"))
            if current == target_tokens:
                break
            if current > target_tokens:
                raise AssertionError("base pack already exceeds target tokens")
            extra = "x" * (4 * (target_tokens - current))
            last = pack / "layers" / "04-exemplars.md"
            last.write_text(last.read_text(encoding="utf-8").rstrip("\n") + extra + "\n", encoding="utf-8")
            compiled, _names = VALIDATOR.compile_layers_bytes(pack, manifest)
        measured = VALIDATOR.est_tokens(compiled.decode("utf-8"))
        if measured != target_tokens:
            raise AssertionError("padding missed target: %r != %r" % (measured, target_tokens))
    (pack / "INCODA.md").write_bytes(compiled)
    manifest = _manifest_for(slug, tier, compiled)
    _write_manifest(pack, manifest)
    _write_bench(pack, slug)
    return pack, manifest, compiled


def refresh_pack_manifest(pack, slug, tier, compiled):
    manifest = _manifest_for(slug, tier, compiled)
    _write_manifest(pack, manifest)
    return manifest


def manual_incoda(slug, tier="full"):
    header = (
        "[INCODA-PREFIX: %s | v1.0.0 | tier=%s | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
        % (slug, tier)
    )
    return (header + "\nManual body without layers directory.\n[INCODA-END]\n").encode("utf-8")


class PropertyBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="incodafab_property_")
        self.tmp_root = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def assert_clean(self, combined):
        if isinstance(combined, bytes):
            combined = combined.decode("utf-8", errors="ignore")
        self.assertNotIn(EM_DASH, combined)
        self.assertNotIn(str(self.tmp_root), combined)
        self.assertNotIn(str(ROOT), combined)
        home = str(pathlib.Path.home())
        if home and home != "/":
            self.assertNotIn(home, combined)

    def assert_accepted(self, pack):
        errs, summary = VALIDATOR.validate_pack(pathlib.Path(pack))
        self.assertEqual(errs, [])
        self.assertTrue(summary)
        self.assert_clean("\n".join(errs) + json.dumps(summary, sort_keys=True))
        return summary

    def assert_rejected(self, pack, needle=None):
        errs, summary = VALIDATOR.validate_pack(pathlib.Path(pack))
        self.assertIsInstance(errs, list)
        self.assertTrue(errs, "expected rejection for pack")
        if needle is not None:
            self.assertTrue(
                any(needle in e for e in errs), "expected %r in errors" % needle
            )
        return errs, summary


class TestTokenEstimateBoundaries(PropertyBase):
    def test_pinned_ceiling_constants(self):
        self.assertEqual(TIER_CEILINGS, {"micro": 2500, "standard": 8000, "full": 15000})
        self.assertEqual(TOKEN_CEILING, 15000)
        self.assertEqual(VALIDATOR.est_tokens(""), 1)
        self.assertEqual(VALIDATOR.est_tokens("x" * 60000), 15000)
        self.assertEqual(VALIDATOR.est_tokens("x" * 60001), 15001)

    def test_byte_length_boundaries_at_every_ceiling(self):
        for ceiling in (2500, 8000, 15000):
            for text_len, expected in (
                (4 * ceiling - 3, ceiling),
                (4 * ceiling - 1, ceiling),
                (4 * ceiling, ceiling),
                (4 * ceiling + 1, ceiling + 1),
            ):
                with self.subTest(ceiling=ceiling, text_len=text_len):
                    self.assertEqual(VALIDATOR.est_tokens("x" * text_len), expected)

    def test_seeded_property_matches_byte_formula_and_is_monotonic(self):
        rng = random.Random(20240117)
        alphabet = "abz09 \u00e9\u4e2d\u20ac"
        for _i in range(200):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 300)))
            expected = max(1, (len(text.encode("utf-8")) + 3) // 4)
            self.assertEqual(VALIDATOR.est_tokens(text), expected)
            grown = text + rng.choice(alphabet)
            self.assertGreaterEqual(VALIDATOR.est_tokens(grown), expected)
            self.assertEqual(VALIDATOR.est_tokens(text), VALIDATOR.est_tokens(text))


class TestTierCeilingPacks(PropertyBase):
    def test_exact_tier_ceilings_are_accepted(self):
        for tier, ceiling in (("micro", 2500), ("standard", 8000), ("full", 15000)):
            with self.subTest(tier=tier, ceiling=ceiling):
                pack, _man, compiled = build_pack(
                    self.tmp_root / ("exact-%s" % tier),
                    "exact-%s-pack" % tier,
                    tier=tier,
                    target_tokens=ceiling,
                )
                self.assertEqual(VALIDATOR.est_tokens(compiled.decode("utf-8")), ceiling)
                summary = self.assert_accepted(pack)
                self.assertEqual(summary["tokens_est"], ceiling)
                self.assertEqual(summary["tier"], tier)
                self.assertNotIn(EM_DASH_UTF8, compiled)

    def test_one_token_above_each_tier_ceiling_is_rejected(self):
        for tier, ceiling in (("micro", 2500), ("standard", 8000), ("full", 15000)):
            with self.subTest(tier=tier, ceiling=ceiling):
                pack, _man, _compiled = build_pack(
                    self.tmp_root / ("above-%s" % tier),
                    "above-%s-pack" % tier,
                    tier=tier,
                    target_tokens=ceiling + 1,
                )
                errs, summary = self.assert_rejected(pack, needle="exceeds")
                self.assertEqual(summary["tokens_est"], ceiling + 1)
                self.assert_clean("\n".join(errs) + json.dumps(summary, sort_keys=True))

    def test_just_above_global_ceiling_is_rejected(self):
        self.assertEqual(TOKEN_CEILING, 15000)
        pack, _man, _compiled = build_pack(
            self.tmp_root / "global-above", "global-above-pack",
            tier="full", target_tokens=15001,
        )
        errs, summary = self.assert_rejected(pack)
        joined = "\n".join(errs)
        self.assertIn("15001", joined)
        self.assertIn("15000", joined)
        self.assertEqual(summary["tokens_est"], 15001)
        self.assert_clean(joined)


class TestEmptyAndMissingLayers(PropertyBase):
    def test_empty_incoda_and_missing_files_rejected_without_leakage(self):
        pack = self.tmp_root / "empty-pack"
        pack.mkdir(parents=True)
        (pack / "INCODA.md").write_bytes(b"")
        errs, _summary = VALIDATOR.validate_pack(pack)
        self.assertTrue(errs)
        self.assert_clean("\n".join(errs))

        no_incoda = self.tmp_root / "no-incoda-pack"
        no_incoda.mkdir(parents=True)
        (no_incoda / "manifest.json").write_text("{}\n", encoding="utf-8")
        errs, summary = VALIDATOR.validate_pack(no_incoda)
        self.assertTrue(any("missing INCODA.md" in e for e in errs))
        self.assertEqual(summary, {})

        _pack, _man, _compiled = build_pack(self.tmp_root / "no-manifest", "no-manifest-pack")
        (self.tmp_root / "no-manifest" / "no-manifest-pack" / "manifest.json").unlink()
        errs, summary = VALIDATOR.validate_pack(
            self.tmp_root / "no-manifest" / "no-manifest-pack"
        )
        self.assertTrue(any("missing manifest.json" in e for e in errs))
        self.assertEqual(summary, {})

    def test_pack_without_layers_dir_is_accepted_and_flagged(self):
        slug = "manual-pack"
        tier = "full"
        pack = self.tmp_root / slug
        pack.mkdir(parents=True)
        raw = manual_incoda(slug, tier)
        (pack / "INCODA.md").write_bytes(raw)
        manifest = _manifest_for(slug, tier, raw)
        _write_manifest(pack, manifest)
        _write_bench(pack, slug)
        summary = self.assert_accepted(pack)
        self.assertFalse(summary["has_layers"])

    def test_empty_layers_dir_partial_and_extra_layers_rejected(self):
        # Empty layers/ directory: required files missing, recompile differs.
        slug = "empty-layers-pack"
        pack = self.tmp_root / slug
        (pack / "layers").mkdir(parents=True)
        raw = manual_incoda(slug)
        (pack / "INCODA.md").write_bytes(raw)
        _write_manifest(pack, _manifest_for(slug, "full", raw))
        _write_bench(pack, slug)
        self.assert_rejected(pack, needle="missing required 5-layer files")

        # Partial layers (4 of 5), INCODA and hashes rebuilt for those 4.
        partial_pack, _man, _compiled = build_pack(
            self.tmp_root / "partial", "partial-pack", tier="standard"
        )
        (partial_pack / "layers" / "04-exemplars.md").unlink()
        probe = {"version": "1.0.0", "tier": "standard"}
        compiled, names = VALIDATOR.compile_layers_bytes(partial_pack, probe)
        self.assertNotIn("04-exemplars.md", names)
        (partial_pack / "INCODA.md").write_bytes(compiled)
        refresh_pack_manifest(partial_pack, "partial-pack", "standard", compiled)
        self.assert_rejected(partial_pack, needle="missing required 5-layer files")

        # Extra layer file beyond the required five.
        extra_pack, _man2, _compiled2 = build_pack(
            self.tmp_root / "extra", "extra-pack", tier="standard"
        )
        (extra_pack / "layers" / "05-extra.md").write_text(
            "Extra layer that must be rejected.\n", encoding="utf-8"
        )
        compiled, names = VALIDATOR.compile_layers_bytes(extra_pack, probe)
        self.assertIn("05-extra.md", names)
        (extra_pack / "INCODA.md").write_bytes(compiled)
        refresh_pack_manifest(extra_pack, "extra-pack", "standard", compiled)
        self.assert_rejected(extra_pack, needle="unexpected extra files")

    def test_all_empty_layer_files_compile_and_validate_clean(self):
        texts = {name: "" for name in REQUIRED_5_LAYERS}
        pack, _man, compiled = build_pack(
            self.tmp_root / "blank", "blank-pack", tier="micro", layer_texts=texts
        )
        self.assertEqual(len([p for p in (pack / "layers").glob("*.md")]), 5)
        for layer_file in (pack / "layers").glob("*.md"):
            self.assertEqual(layer_file.read_text(encoding="utf-8").strip(), "")
        summary = self.assert_accepted(pack)
        self.assertTrue(summary["has_layers"])
        self.assertNotIn(EM_DASH_UTF8, compiled)


class TestSkipListDiscovery(PropertyBase):
    def test_skip_list_and_dot_dirs_are_never_discovered(self):
        required_skip = {"tools", "docs", "_star", "sidora", "evals"}
        self.assertTrue(required_skip.issubset(set(VALIDATOR.SKIP_DIRS)))
        root = self.tmp_root / "skip-root"
        root.mkdir(parents=True)
        build_pack(root, "real-pack", tier="standard")
        rng = random.Random(99)
        skip_names = [
            "tools", "docs", "_star", "sidora", "evals", "__pycache__",
            ".git", ".github", ".hidden-pack", "TOOLS", "Docs",
        ]
        shuffled = list(skip_names)
        rng.shuffle(shuffled)
        for name in shuffled:
            skipped = root / name
            skipped.mkdir(parents=True, exist_ok=True)
            (skipped / "manifest.json").write_text("{}\n", encoding="utf-8")
            (skipped / "INCODA.md").write_text("placeholder\n", encoding="utf-8")
        discovered = [p.name for p in VALIDATOR.discover_packs(root)]
        self.assertEqual(discovered, ["real-pack"])
        for name in skip_names:
            self.assertNotIn(name, discovered)


class TestCreationOrderIndependence(PropertyBase):
    def test_discovery_and_compile_ignore_creation_order(self):
        slugs = ["gamma-pack", "alpha-pack", "beta-pack"]
        roots = []
        for label, order in (("forward", list(slugs)), ("reverse", list(reversed(slugs)))):
            root = self.tmp_root / label
            root.mkdir(parents=True)
            for slug in order:
                build_pack(root, slug, tier="standard")
            roots.append(root)
        first = [p.name for p in VALIDATOR.discover_packs(roots[0])]
        second = [p.name for p in VALIDATOR.discover_packs(roots[1])]
        self.assertEqual(first, ["alpha-pack", "beta-pack", "gamma-pack"])
        self.assertEqual(first, second)

        # Layer files created in different physical orders compile identically.
        rng = random.Random(4242)
        orders = [list(REQUIRED_5_LAYERS), list(REQUIRED_5_LAYERS)]
        rng.shuffle(orders[1])
        compiled_pair = []
        for idx, order in enumerate(orders):
            pack = self.tmp_root / ("compile-order-%d" % idx) / "order-pack"
            (pack / "layers").mkdir(parents=True)
            texts = _layer_texts("order-pack")
            for name in order:
                (pack / "layers" / name).write_text(texts[name] + "\n", encoding="utf-8")
            compiled, names = VALIDATOR.compile_layers_bytes(
                pack, {"version": "1.0.0", "tier": "standard"}
            )
            self.assertEqual(names, list(REQUIRED_5_LAYERS))
            compiled_pair.append(compiled)
        self.assertEqual(compiled_pair[0], compiled_pair[1])


class TestDeterministicValidationRuns(PropertyBase):
    def test_two_library_validation_runs_are_byte_identical(self):
        pack, _man, _compiled = build_pack(self.tmp_root / "twice", "twice-pack", tier="standard")
        errs1, summary1 = VALIDATOR.validate_pack(pack)
        errs2, summary2 = VALIDATOR.validate_pack(pack)
        self.assertEqual(errs1, [])
        self.assertEqual(errs1, errs2)
        self.assertEqual(summary1, summary2)
        blob1 = json.dumps({"errs": errs1, "summary": summary1}, sort_keys=True).encode("utf-8")
        blob2 = json.dumps({"errs": errs2, "summary": summary2}, sort_keys=True).encode("utf-8")
        self.assertEqual(blob1, blob2)
        self.assert_clean(blob1)

    def test_two_cli_validation_runs_are_byte_identical(self):
        root = self.tmp_root / "cli-root"
        root.mkdir(parents=True)
        build_pack(root, "zeta-pack", tier="standard")
        build_pack(root, "alpha-pack", tier="micro")
        outputs = []
        catalog_blobs = []
        for _run in range(2):
            proc = subprocess.run(
                [sys.executable, str(TOOL), "validate", "--root", str(root), "--min-packs", "2"],
                cwd=str(ROOT), capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            outputs.append((proc.stdout, proc.stderr, proc.returncode))
            catalog_blobs.append((root / "CATALOG.json").read_bytes())
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(catalog_blobs[0], catalog_blobs[1])
        self.assertIn("VALIDATED 2 Incoda packs", outputs[0][0])
        self.assert_clean(outputs[0][0] + outputs[0][1])
        self.assert_clean(catalog_blobs[0])


class TestSeededMutationsAndLeakage(PropertyBase):
    def test_truncations_and_bitflips_only_produce_documented_errors(self):
        pack, _man, compiled = build_pack(
            self.tmp_root / "mutate", "mutate-pack", tier="standard"
        )
        incoda = pack / "INCODA.md"
        rng = random.Random(777)
        cuts = sorted(rng.sample(range(len(compiled)), k=min(40, len(compiled))))
        cases = [compiled[:cut] for cut in cuts]
        for _i in range(40):
            buf = bytearray(compiled)
            for _flip in range(rng.randint(1, 3)):
                if buf:
                    buf[rng.randrange(len(buf))] ^= 1 << rng.randrange(8)
            cases.append(bytes(buf))
        cases.append(compiled + b"\x00")
        try:
            for mutated in cases:
                incoda.write_bytes(mutated)
                try:
                    errs, _summary = VALIDATOR.validate_pack(pack)
                except Exception as exc:
                    self.fail("validate_pack leaked %s on mutated input" % type(exc).__name__)
                self.assertIsInstance(errs, list)
                self.assertTrue(errs, "mutated INCODA.md must not validate clean")
                self.assert_clean("\n".join(errs))
        finally:
            incoda.write_bytes(compiled)
        self.assert_accepted(pack)

    def test_em_dash_is_reported_without_emitting_the_character(self):
        texts = _layer_texts("dash-pack")
        texts["01-rules.md"] = "Dash rule with a forbidden separator " + EM_DASH + " inside."
        pack, _man, compiled = build_pack(
            self.tmp_root / "dash", "dash-pack", tier="standard", layer_texts=texts
        )
        self.assertIn(EM_DASH_UTF8, compiled)
        errs, _summary = VALIDATOR.validate_pack(pack)
        self.assertTrue(any("U+2014" in e for e in errs))
        self.assertNotIn(EM_DASH, "\n".join(errs))
        self.assertNotIn(str(self.tmp_root), "\n".join(errs))

    def test_seeded_layer_text_roundtrip_property(self):
        rng = random.Random(31337)
        alphabet = "abz09 \u00e9\u4e2d"
        for case_idx in range(12):
            slug = "prop-%02d-pack" % case_idx
            texts = {}
            for name in REQUIRED_5_LAYERS:
                body = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
                texts[name] = "Seeded layer text %d %s" % (case_idx, body)
            pack, _man, compiled = build_pack(
                self.tmp_root / ("prop-%02d" % case_idx), slug,
                tier="standard", layer_texts=texts,
            )
            again, _names = VALIDATOR.compile_layers_bytes(
                pack, {"version": "1.0.0", "tier": "standard"}
            )
            self.assertEqual(compiled, again)
            summary = self.assert_accepted(pack)
            self.assertEqual(summary["byte0_sha256"], _sha(compiled))
            self.assert_clean(compiled)


if __name__ == "__main__":
    unittest.main()
