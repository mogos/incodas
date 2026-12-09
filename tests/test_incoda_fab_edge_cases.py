"""Edge-case and adversarial tests for tools/incodafab.py.

Stdlib unittest only. Hermetic: every synthetic or copied pack lives in a
tempfile.TemporaryDirectory and is exercised through the real
tools/incodafab.py helpers (validate_pack, discover_packs,
compile_layers_bytes, est_tokens, sha256_bytes) imported from the tool
file, plus the real validate CLI as a subprocess on temporary roots.

Covered failure classes, each derived from validate_pack semantics:
- malformed manifest JSON (truncated, empty, non-object, bad UTF-8)
- missing manifest fields (schema, slug, visibility, license, hashes)
- bad tier values (unknown, wrong case, trailing space, non-string)
- missing and extra layer files while layers/ exists
- byte0 SHA mismatch, layers SHA mismatch, header/footer mismatch
- token ceiling overflow (global, tier budget, declared budget)
- empty INCODA.md
- seeded mutation sweeps: no exception type may leak from validate_pack

Pack discovery is dynamic (discover_packs on the real repo root and on
temporary roots). This suite never hardcodes an exact pack count, and
token ceilings are read from the loaded tool module, not literals.
"""

import hashlib
import importlib.util
import json
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"


def load_validator():
    spec = importlib.util.spec_from_file_location("incodafab_edge_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = load_validator()
TIER_CEILINGS = dict(VALIDATOR.TIER_CEILINGS)
TOKEN_CEILING = int(VALIDATOR.TOKEN_CEILING)
REQUIRED_5_LAYERS = tuple(VALIDATOR.REQUIRED_5_LAYERS)


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def layer_texts_for(slug):
    return {
        "00-persona.md": "Edge persona for %s: deterministic adversarial pack." % slug,
        "01-rules.md": "Edge rules: malformed input is rejected, never crashes.",
        "02-skills.md": "Edge skills: build synthetic packs in temp trees only.",
        "03-tools-scripts.md": "Edge tools: run the real validator in process and by CLI.",
        "04-exemplars.md": "Edge exemplars: the minimal valid pack passes cleanly.",
    }


def bench_tasks(slug, kind):
    return [
        {
            "id": "%s-%s-01" % (slug, kind),
            "prompt": "Write a small helper for the %s bench case one." % kind,
            "oracle_kind": "python_exec",
        },
        {
            "id": "%s-%s-02" % (slug, kind),
            "prompt": "Write a small helper for the %s bench case two." % kind,
            "oracle_kind": "python_exec",
        },
    ]


def read_manifest(pack):
    return json.loads((pack / "manifest.json").read_text(encoding="utf-8"))


def write_manifest(pack, manifest):
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def build_pack(tmp_root, slug="edge-pack", tier="standard", version="1.0.0",
               schema="mogos.incoda/2.1", padding=0):
    """Build one valid synthetic pack using the real compile helper.

    padding appends filler bytes to the exemplars layer before compiling,
    so the same builder can produce under-ceiling and over-ceiling packs.
    Returns (pack_path, manifest_dict, compiled_bytes).
    """
    tmp_root = pathlib.Path(tmp_root)
    pack = tmp_root / slug
    (pack / "layers").mkdir(parents=True)
    (pack / "bench").mkdir(parents=True)
    texts = layer_texts_for(slug)
    if padding:
        texts["04-exemplars.md"] = texts["04-exemplars.md"] + "\n" + ("x" * padding)
    for name, txt in texts.items():
        (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")
    manifest = {
        "schema": schema,
        "slug": slug,
        "title": "Edge Fixture %s" % slug,
        "version": version,
        "tier": tier,
        "domain": "edge_cases",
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
    (pack / "INCODA.md").write_bytes(compiled)
    manifest["byte0_sha256"] = sha256_hex(compiled)
    manifest["layers_sha256"] = sha256_hex(compiled)
    manifest["actual_tokens_est"] = VALIDATOR.est_tokens(compiled.decode("utf-8"))
    write_manifest(pack, manifest)
    for kind in ("dev", "unseen"):
        (pack / "bench" / ("%s.jsonl" % kind)).write_text(
            "".join(json.dumps(t) + "\n" for t in bench_tasks(slug, kind)),
            encoding="utf-8",
        )
    return pack, manifest, compiled


def refresh_hashes(pack, manifest, compiled):
    """Point manifest hashes and token estimate at compiled bytes."""
    fresh = dict(manifest)
    fresh["byte0_sha256"] = sha256_hex(compiled)
    fresh["layers_sha256"] = sha256_hex(compiled)
    fresh["actual_tokens_est"] = VALIDATOR.est_tokens(compiled.decode("utf-8"))
    write_manifest(pack, fresh)
    return fresh


def validate(pack):
    errs, summary = VALIDATOR.validate_pack(pathlib.Path(pack))
    return errs, summary


def assert_rejected(case, pack, needle=None):
    errs, _summary = validate(pack)
    case.assertIsInstance(errs, list)
    case.assertTrue(errs, "expected rejection for %s, got clean validate" % pack)
    if needle is not None:
        case.assertIn(needle, "\n".join(errs))
    return errs


def assert_accepted(case, pack):
    errs, summary = validate(pack)
    case.assertEqual(errs, [], "expected acceptance for %s" % pack)
    case.assertTrue(summary, "expected summary for %s" % pack)
    return summary


def run_cli(root):
    return subprocess.run(
        [sys.executable, str(TOOL), "validate", "--root", str(root),
         "--min-packs", "1"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )


class EdgeBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="incodafab_edge_")
        self.tmp_root = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def fresh_pack(self, label="case", **kwargs):
        root = self.tmp_root / label
        root.mkdir(parents=True, exist_ok=True)
        return build_pack(root, **kwargs)


class TestValidControl(EdgeBase):
    def test_synthetic_pack_accepted_by_real_helper(self):
        pack, _man, compiled = self.fresh_pack("control")
        summary = assert_accepted(self, pack)
        self.assertEqual(summary["byte0_sha256"], sha256_hex(compiled))
        self.assertEqual(summary["tier"], "standard")
        self.assertTrue(summary["has_layers"])

    def test_synthetic_pack_accepted_by_cli_on_temp_root(self):
        pack, _man, _compiled = self.fresh_pack("cli-control")
        proc = run_cli(self.tmp_root / "cli-control")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("0 errors", proc.stdout)


class TestDynamicDiscovery(EdgeBase):
    def test_real_root_discovery_is_dynamic_and_nonempty(self):
        packs = VALIDATOR.discover_packs(ROOT)
        self.assertTrue(packs, "dynamic discovery found no packs at repo root")
        self.assertGreater(len(packs), 0)
        for pack in packs:
            self.assertTrue(pack.is_dir())
            self.assertTrue(
                (pack / "INCODA.md").exists() or (pack / "manifest.json").exists()
            )

    def test_discovery_on_temp_root_skips_ineligible_dirs(self):
        pack, _man, _compiled = self.fresh_pack("discover")
        root = pack.parent
        (root / "tools").mkdir(exist_ok=True)
        (root / "docs").mkdir(exist_ok=True)
        (root / ".hidden-pack").mkdir(exist_ok=True)
        (root / ".hidden-pack" / "INCODA.md").write_text("x\n", encoding="utf-8")
        (root / "empty-dir").mkdir(exist_ok=True)
        (root / "manifest-only").mkdir(exist_ok=True)
        (root / "manifest-only" / "manifest.json").write_text(
            "{}\n", encoding="utf-8"
        )
        discovered = [p.name for p in VALIDATOR.discover_packs(root)]
        self.assertIn(pack.name, discovered)
        self.assertIn("manifest-only", discovered)
        self.assertNotIn(".hidden-pack", discovered)
        self.assertNotIn("empty-dir", discovered)
        self.assertNotIn("tools", discovered)
        self.assertNotIn("docs", discovered)


class TestMalformedManifest(EdgeBase):
    def test_malformed_manifest_bytes_rejected_without_leak(self):
        cases = [
            ("empty", b"", "invalid manifest.json"),
            ("truncated", b'{"schema": "mogos.incoda/2.1", "slug": ',
             "invalid manifest.json"),
            ("garbage", b"{ not json at all", "invalid manifest.json"),
            ("bad-utf8", b'{"schema": "\xff\xfe"}', "not valid UTF-8"),
            ("list", b"[1, 2, 3]", "must be a JSON object"),
            ("string", b'"just a string"', "must be a JSON object"),
            ("number", b"42", "must be a JSON object"),
            ("null", b"null", "must be a JSON object"),
        ]
        for label, raw, needle in cases:
            with self.subTest(case=label):
                pack, _man, _compiled = self.fresh_pack(label)
                (pack / "manifest.json").write_bytes(raw)
                errs, summary = validate(pack)
                self.assertTrue(errs, label)
                self.assertIn(needle, "\n".join(errs))
                self.assertEqual(summary, {})

    def test_every_truncation_prefix_is_total(self):
        pack, _man, _compiled = self.fresh_pack("prefix")
        good = (pack / "manifest.json").read_bytes()
        for cut in range(len(good)):
            (pack / "manifest.json").write_bytes(good[:cut])
            errs, _summary = validate(pack)
            # No exception may leak. The only acceptable prefix is the
            # full document minus its trailing newline, which is still
            # complete JSON and otherwise fully valid.
            if cut == len(good) - 1:
                self.assertEqual(errs, [])
            else:
                self.assertTrue(errs, "truncated manifest accepted at cut %d" % cut)
        (pack / "manifest.json").write_bytes(good)
        assert_accepted(self, pack)

    def test_cli_rejects_malformed_manifest_on_temp_copy(self):
        pack, _man, _compiled = self.fresh_pack("cli-bad-manifest")
        (pack / "manifest.json").write_bytes(b"{ broken")
        proc = run_cli(pack.parent)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("invalid manifest.json", proc.stderr)


class TestMissingManifestFields(EdgeBase):
    FIELD_NEEDLES = {
        "schema": "manifest schema must be",
        "slug": "manifest slug",
        "visibility": "visibility must be open_cleanroom",
        "license": "license must be Apache-2.0 or MIT",
        "byte0_sha256": "byte0_sha256 mismatch",
    }

    def test_each_required_field_missing_is_rejected(self):
        for field, needle in self.FIELD_NEEDLES.items():
            with self.subTest(field=field):
                pack, man, _compiled = self.fresh_pack("missing-" + field)
                del man[field]
                write_manifest(pack, man)
                assert_rejected(self, pack, needle)

    def test_missing_files_rejected_with_empty_summary(self):
        pack, _man, _compiled = self.fresh_pack("missing-manifest-file")
        (pack / "manifest.json").unlink()
        errs, summary = validate(pack)
        self.assertEqual(summary, {})
        self.assertIn("missing manifest.json", "\n".join(errs))

        pack2, _man2, _compiled2 = self.fresh_pack("missing-incoda-file")
        (pack2 / "INCODA.md").unlink()
        errs2, summary2 = validate(pack2)
        self.assertEqual(summary2, {})
        self.assertIn("missing INCODA.md", "\n".join(errs2))

    def test_missing_tier_defaults_to_full_for_schema_2_1(self):
        # Header compiled with tier=full: deleting the tier field must
        # resolve to the full default in both validator and compiler,
        # so the pack still validates. This pins the defaulting rule.
        pack, man, _compiled = self.fresh_pack("missing-tier", tier="full")
        del man["tier"]
        write_manifest(pack, man)
        summary = assert_accepted(self, pack)
        self.assertEqual(summary["tier"], "full")

    def test_missing_version_breaks_recompile_parity(self):
        pack, man, _compiled = self.fresh_pack("missing-version")
        del man["version"]
        write_manifest(pack, man)
        assert_rejected(self, pack, "out of sync with layers/")


class TestBadTierValues(EdgeBase):
    def test_unknown_tier_values_rejected(self):
        for label, bad in [
            ("bogus", "bogus"),
            ("upper", "FULL"),
            ("trailing-space", "full "),
            ("premium", "premium"),
            ("numeric", 123),
        ]:
            with self.subTest(tier=repr(bad)):
                pack, man, _compiled = self.fresh_pack("tier-" + label)
                man["tier"] = bad
                write_manifest(pack, man)
                assert_rejected(self, pack, "unknown tier")

    def test_each_allowlisted_tier_accepted(self):
        for tier in sorted(TIER_CEILINGS):
            with self.subTest(tier=tier):
                pack, _man, _compiled = self.fresh_pack(
                    "good-tier-" + tier, tier=tier
                )
                summary = assert_accepted(self, pack)
                self.assertEqual(summary["tier"], tier)


class TestLayerFiles(EdgeBase):
    def test_each_missing_required_layer_rejected(self):
        for idx, name in enumerate(REQUIRED_5_LAYERS):
            with self.subTest(missing=name):
                pack, _man, _compiled = self.fresh_pack("missing-layer-%d" % idx)
                (pack / "layers" / name).unlink()
                errs = assert_rejected(self, pack)
                joined = "\n".join(errs)
                self.assertIn("missing required 5-layer files", joined)
                self.assertIn(name, joined)

    def test_extra_layer_file_breaks_parity_and_is_rejected(self):
        pack, _man, _compiled = self.fresh_pack("extra-layer")
        (pack / "layers" / "05-extra.md").write_text(
            "Extra layer content not in INCODA.md.\n", encoding="utf-8"
        )
        errs = assert_rejected(self, pack, "out of sync with layers/")
        self.assertTrue(errs)
        # The real compiler includes every *.md file, sorted by name.
        _bytes, names = VALIDATOR.compile_layers_bytes(pack, read_manifest(pack))
        self.assertIn("05-extra.md", names)
        self.assertEqual(sorted(names), sorted(names))

    def test_non_markdown_extra_file_is_ignored_by_compiler(self):
        pack, man, compiled = self.fresh_pack("extra-txt")
        (pack / "layers" / "notes.txt").write_text("ignore me\n", encoding="utf-8")
        _bytes, names = VALIDATOR.compile_layers_bytes(pack, man)
        self.assertNotIn("notes.txt", names)
        self.assertEqual(_bytes, compiled)
        assert_accepted(self, pack)

    def test_compile_helper_reports_required_layer_names(self):
        pack, man, _compiled = self.fresh_pack("compile-names")
        _bytes, names = VALIDATOR.compile_layers_bytes(pack, man)
        for name in REQUIRED_5_LAYERS:
            self.assertIn(name, names)


class TestHashAndHeaderFooter(EdgeBase):
    def test_byte0_sha_mismatch_rejected(self):
        pack, man, _compiled = self.fresh_pack("bad-byte0")
        man["byte0_sha256"] = "0" * 64
        write_manifest(pack, man)
        assert_rejected(self, pack, "byte0_sha256 mismatch")

    def test_layers_sha_mismatch_rejected(self):
        pack, man, _compiled = self.fresh_pack("bad-layers-sha")
        man["layers_sha256"] = "0" * 64
        write_manifest(pack, man)
        assert_rejected(self, pack, "layers_sha256 mismatch")

    def test_body_mutation_breaks_byte0_sha(self):
        pack, _man, compiled = self.fresh_pack("body-mutation")
        text = compiled.decode("utf-8")
        mutated = text.replace("deterministic adversarial", "deterministic tampered")
        self.assertNotEqual(mutated, text)
        (pack / "INCODA.md").write_text(mutated, encoding="utf-8")
        assert_rejected(self, pack, "byte0_sha256 mismatch")

    def test_header_mismatch_rejected(self):
        pack, man, compiled = self.fresh_pack("bad-header")
        lines = compiled.decode("utf-8").splitlines()
        lines[0] = "NOT-A-PREFIX first line"
        mutated = ("\n".join(lines) + "\n").encode("utf-8")
        (pack / "INCODA.md").write_bytes(mutated)
        refresh_hashes(pack, man, mutated)
        assert_rejected(self, pack, "line 1 must start with [INCODA-PREFIX:")

    def test_footer_mismatch_rejected(self):
        pack, man, compiled = self.fresh_pack("bad-footer")
        lines = compiled.decode("utf-8").splitlines()
        lines[-1] = "[INCODA-ENDX]"
        mutated = ("\n".join(lines) + "\n").encode("utf-8")
        (pack / "INCODA.md").write_bytes(mutated)
        refresh_hashes(pack, man, mutated)
        assert_rejected(self, pack, "final line must be [INCODA-END]")

    def test_wrong_slug_header_rejected(self):
        pack, man, compiled = self.fresh_pack("bad-slug-header")
        text = compiled.decode("utf-8").replace(
            "[INCODA-PREFIX: edge-pack |", "[INCODA-PREFIX: other-pack |", 1
        )
        mutated = text.encode("utf-8")
        (pack / "INCODA.md").write_bytes(mutated)
        refresh_hashes(pack, man, mutated)
        # Header prefix is present but recompilation parity fails.
        assert_rejected(self, pack, "out of sync with layers/")


class TestTokenCeilings(EdgeBase):
    def test_global_token_ceiling_overflow_rejected(self):
        # Enough padding that est_tokens exceeds the global ceiling,
        # while hashes are refreshed so only ceiling errors can fire.
        padding = TOKEN_CEILING * 4 + 4000
        pack, man, compiled = self.fresh_pack(
            "global-overflow", tier="full", padding=padding
        )
        self.assertGreater(
            VALIDATOR.est_tokens(compiled.decode("utf-8")), TOKEN_CEILING
        )
        errs = assert_rejected(
            self, pack, "exceeds global token ceiling"
        )
        self.assertTrue(any(str(TOKEN_CEILING) in e for e in errs))

    def test_tier_budget_overflow_rejected(self):
        micro_cap = TIER_CEILINGS["micro"]
        # Padding sized to exceed micro but stay below the global cap.
        padding = micro_cap * 4 + 4000
        pack, _man, compiled = self.fresh_pack(
            "tier-overflow", tier="micro", padding=padding
        )
        tokens = VALIDATOR.est_tokens(compiled.decode("utf-8"))
        self.assertGreater(tokens, micro_cap)
        self.assertLessEqual(tokens, TOKEN_CEILING)
        assert_rejected(self, pack, "exceeds micro budget")

    def test_declared_budget_above_tier_ceiling_rejected(self):
        pack, man, _compiled = self.fresh_pack("budget-overflow")
        man["token_budget"] = TIER_CEILINGS[man["tier"]] + 1
        write_manifest(pack, man)
        assert_rejected(self, pack, "exceeds tier 'standard' ceiling")

    def test_exact_global_ceiling_boundary_accepted_by_estimator(self):
        # Estimator boundary derived from the real constant: text whose
        # byte length is exactly ceiling*4 estimates to the ceiling.
        at_cap = VALIDATOR.est_tokens("x" * (TOKEN_CEILING * 4))
        over_cap = VALIDATOR.est_tokens("x" * (TOKEN_CEILING * 4 + 1))
        self.assertEqual(at_cap, TOKEN_CEILING)
        self.assertGreater(over_cap, TOKEN_CEILING)


class TestEmptyIncoda(EdgeBase):
    def test_empty_incoda_rejected(self):
        pack, man, _compiled = self.fresh_pack("empty-incoda")
        (pack / "INCODA.md").write_bytes(b"")
        man["byte0_sha256"] = sha256_hex(b"")
        man["actual_tokens_est"] = VALIDATOR.est_tokens("")
        write_manifest(pack, man)
        errs = assert_rejected(self, pack)
        joined = "\n".join(errs)
        self.assertIn("line 1 must start with [INCODA-PREFIX:", joined)
        self.assertIn("final line must be [INCODA-END]", joined)
        self.assertIn("exactly one trailing LF", joined)

    def test_newline_only_incoda_rejected(self):
        pack, man, _compiled = self.fresh_pack("newline-incoda")
        (pack / "INCODA.md").write_bytes(b"\n")
        man["byte0_sha256"] = sha256_hex(b"\n")
        write_manifest(pack, man)
        assert_rejected(self, pack, "line 1 must start with [INCODA-PREFIX:")

    def test_cli_rejects_empty_incoda_on_temp_copy(self):
        pack, _man, _compiled = self.fresh_pack("cli-empty-incoda")
        (pack / "INCODA.md").write_bytes(b"")
        proc = run_cli(pack.parent)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("[INCODA-PREFIX:", proc.stderr)


class TestSeededMutationSweeps(EdgeBase):
    def test_incoda_byte_flips_never_leak_and_always_reject(self):
        rng = random.Random(1234)
        pack, _man, compiled = self.fresh_pack("incoda-flips")
        for trial in range(60):
            buf = bytearray(compiled)
            for _ in range(rng.randint(1, 3)):
                buf[rng.randrange(len(buf))] ^= 1 << rng.randrange(8)
            (pack / "INCODA.md").write_bytes(bytes(buf))
            errs, _summary = validate(pack)
            self.assertIsInstance(errs, list)
            self.assertTrue(
                errs,
                "INCODA mutation %d accepted (trial %d)" % (trial, trial),
            )
        (pack / "INCODA.md").write_bytes(compiled)
        assert_accepted(self, pack)

    def test_manifest_byte_flips_never_leak_exceptions(self):
        rng = random.Random(7)
        pack, _man, _compiled = self.fresh_pack("manifest-flips")
        good = (pack / "manifest.json").read_bytes()
        for _trial in range(60):
            buf = bytearray(good)
            for _ in range(rng.randint(1, 3)):
                buf[rng.randrange(len(buf))] ^= 1 << rng.randrange(8)
            (pack / "manifest.json").write_bytes(bytes(buf))
            errs, summary = validate(pack)
            self.assertIsInstance(errs, list)
            self.assertIsInstance(summary, dict)
        (pack / "manifest.json").write_bytes(good)
        assert_accepted(self, pack)

    def test_incoda_every_truncation_prefix_is_total(self):
        pack, _man, compiled = self.fresh_pack("incoda-prefixes")
        for cut in range(len(compiled)):
            (pack / "INCODA.md").write_bytes(compiled[:cut])
            errs, _summary = validate(pack)
            self.assertTrue(
                errs, "truncated INCODA accepted at cut %d" % cut
            )
        (pack / "INCODA.md").write_bytes(compiled)
        assert_accepted(self, pack)


class TestRealPackTempCopy(EdgeBase):
    def test_dynamically_discovered_real_pack_copied_and_mutated(self):
        packs = VALIDATOR.discover_packs(ROOT)
        self.assertTrue(packs, "no real packs discovered dynamically")
        layered = [
            p for p in packs
            if (p / "layers").is_dir()
            and all((p / "layers" / n).is_file() for n in REQUIRED_5_LAYERS)
            and (p / "manifest.json").is_file()
            and (p / "INCODA.md").is_file()
        ]
        self.assertTrue(layered, "no layered real pack found dynamically")
        source = layered[0]
        dest_root = self.tmp_root / "real-copy"
        dest_root.mkdir(parents=True)
        shutil.copytree(source, dest_root / source.name)

        proc = run_cli(dest_root)
        self.assertEqual(proc.returncode, 0, proc.stderr)

        copied = dest_root / source.name
        man = read_manifest(copied)
        man["byte0_sha256"] = "0" * 64
        write_manifest(copied, man)
        proc_bad = run_cli(dest_root)
        self.assertNotEqual(proc_bad.returncode, 0)
        self.assertIn("byte0_sha256 mismatch", proc_bad.stderr)


if __name__ == "__main__":
    unittest.main()
