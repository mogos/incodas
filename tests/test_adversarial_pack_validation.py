"""Adversarial pack validation against synthetic hermetic mirrors.

Stdlib unittest only. No pytest, no network, deterministic fixtures.
Every synthetic or copied pack lives in a tempfile directory and is
exercised through the real tools/incodafab.py validator, either
in process (validate_pack, discover_packs, compile_layers_bytes)
or as a subprocess CLI on a copied tool in the temporary root,
following the TestHermeticMirrorValidation pattern from
tests/test_validate_packs.py.

Covered adversarial classes:
- missing, extra, and renamed layer files
- incomplete layers/ directory rejected, while a legacy pack with
  no layers/ directory at all remains acceptable and distinguishable
  via summary["has_layers"] (False, not an error)
- byte-0 hash mismatch and layers hash mismatch, isolated
- header and footer corruption with hashes refreshed where noted
- malformed manifest JSON (truncated, empty, non-object, bad UTF-8,
  every truncation prefix) with no leaked exception type
- missing bench files (dev, unseen, and the bench directory)
- tier over ceiling: declared token_budget above the tier cap,
  INCODA.md over the tier budget, and over the global ceiling
- dynamic discovery: discovered packs are derived in code at
  runtime, never by a hardcoded exact pack count; the CLI
  --min-packs boundary is probed at the derived count and at
  derived count plus one
- seeded mutation sweeps: only the validator error list may result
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
    spec = importlib.util.spec_from_file_location(
        "incodafab_adversarial_under_test", TOOL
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


def layer_texts_for(slug):
    return {
        "00-persona.md": "Adversarial persona for %s: deterministic fixture." % slug,
        "01-rules.md": "Adversarial rules: hostile input is rejected cleanly.",
        "02-skills.md": "Adversarial skills: build mirrors in temp trees only.",
        "03-tools-scripts.md": "Adversarial tools: run the real validator by CLI.",
        "04-exemplars.md": "Adversarial exemplars: a minimal valid pack passes.",
    }


def bench_tasks(slug, kind):
    return [
        {
            "id": "%s-%s-01" % (slug, kind),
            "prompt": "Write a small helper for the %s mirror case one." % kind,
            "oracle_kind": "python_exec",
        },
        {
            "id": "%s-%s-02" % (slug, kind),
            "prompt": "Write a small helper for the %s mirror case two." % kind,
            "oracle_kind": "python_exec",
        },
    ]


def read_manifest(pack):
    return json.loads((pack / "manifest.json").read_text(encoding="utf-8"))


def write_manifest(pack, manifest):
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def build_pack(tmp_root, slug="adversarial-pack", tier="standard",
               version="1.0.0", schema="mogos.incoda/2.1", padding=0,
               with_layers=True):
    """Build one valid synthetic pack under tmp_root.

    with_layers=False builds a legacy pack: a hand-written compiled
    INCODA.md (same header and footer shape), no layers/ directory,
    and no layers_sha256 pin. The validator must treat that shape
    as valid-but-distinguishable from a broken layers/ directory.
    padding appends filler to the exemplars layer (or legacy body)
    before hashing, for tier-ceiling probes.
    Returns (pack_path, manifest_dict, compiled_bytes).
    """
    tmp_root = pathlib.Path(tmp_root)
    pack = tmp_root / slug
    (pack / "bench").mkdir(parents=True)
    manifest = {
        "schema": schema,
        "slug": slug,
        "title": "Adversarial Fixture %s" % slug,
        "version": version,
        "tier": tier,
        "domain": "adversarial_validation",
        "oracle_kind": "python_exec",
        "token_budget": TIER_CEILINGS[tier],
        "actual_tokens_est": 0,
        "byte0_sha256": "",
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }
    if with_layers:
        (pack / "layers").mkdir(parents=True)
        texts = layer_texts_for(slug)
        if padding:
            texts["04-exemplars.md"] = texts["04-exemplars.md"] + "\n" + ("x" * padding)
        for name, txt in texts.items():
            (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")
        compiled, _names = VALIDATOR.compile_layers_bytes(pack, manifest)
        manifest["layers_sha256"] = sha256_hex(compiled)
    else:
        body = "Legacy fixture body for %s: no modular layers on disk." % slug
        if padding:
            body = body + "\n" + ("x" * padding)
        compiled = (
            "[INCODA-PREFIX: %s | v%s | tier=%s | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]\n"
            "\n%s\n"
            "\n[INCODA-END]\n" % (slug, version, tier, body)
        ).encode("utf-8")
    (pack / "INCODA.md").write_bytes(compiled)
    manifest["byte0_sha256"] = sha256_hex(compiled)
    manifest["actual_tokens_est"] = VALIDATOR.est_tokens(compiled.decode("utf-8"))
    write_manifest(pack, manifest)
    for kind in ("dev", "unseen"):
        (pack / "bench" / ("%s.jsonl" % kind)).write_text(
            "".join(json.dumps(t) + "\n" for t in bench_tasks(slug, kind)),
            encoding="utf-8",
        )
    return pack, manifest, compiled


def copy_tool_mirror(tmp_root):
    """Copy the real tool into tmp_root/tools, mirroring the hermetic
    pattern: the copied tool lives beside the synthetic packs."""
    tools_dir = pathlib.Path(tmp_root) / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TOOL, tools_dir / "incodafab.py")
    return tools_dir / "incodafab.py"


def run_cli(root, min_packs=1, tool=None):
    tool_path = pathlib.Path(tool) if tool is not None else TOOL
    return subprocess.run(
        [sys.executable, str(tool_path), "validate", "--root", str(root),
         "--min-packs", str(min_packs)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )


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


class AdversarialBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="incoda_adversarial_")
        self.tmp_root = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def fresh_pack(self, label="case", **kwargs):
        root = self.tmp_root / label
        root.mkdir(parents=True, exist_ok=True)
        return build_pack(root, **kwargs)

    def mirror_cli(self, mutate, **build_kwargs):
        """Build a copied-tool mirror, mutate the pack, run the CLI."""
        copy_tool_mirror(self.tmp_root)
        root = self.tmp_root / "mirror"
        root.mkdir(parents=True, exist_ok=True)
        pack, _man, _compiled = build_pack(root, **build_kwargs)
        mutate(pack)
        return run_cli(root, min_packs=1, tool=self.tmp_root / "tools" / "incodafab.py")


class TestLayerMutationsInProcess(AdversarialBase):
    def test_valid_control_accepted(self):
        pack, _man, _compiled = self.fresh_pack("control")
        summary = assert_accepted(self, pack)
        self.assertTrue(summary["has_layers"])

    def test_each_missing_layer_rejected_in_process(self):
        for idx, name in enumerate(REQUIRED_5_LAYERS):
            with self.subTest(missing=name):
                pack, _man, _compiled = self.fresh_pack("missing-%d" % idx)
                (pack / "layers" / name).unlink()
                errs = assert_rejected(self, pack, "missing required 5-layer files")
                self.assertIn(name, "\n".join(errs))

    def test_each_renamed_layer_rejected_in_process(self):
        for idx, name in enumerate(REQUIRED_5_LAYERS):
            with self.subTest(renamed=name):
                pack, _man, _compiled = self.fresh_pack("renamed-%d" % idx)
                (pack / "layers" / name).rename(pack / "layers" / ("renamed-%s" % name))
                errs = assert_rejected(self, pack, "missing required 5-layer files")
                self.assertIn(name, "\n".join(errs))

    def test_extra_markdown_layer_rejected_in_process(self):
        pack, _man, _compiled = self.fresh_pack("extra-md")
        (pack / "layers" / "05-extra.md").write_text(
            "Extra layer content absent from INCODA.md.\n", encoding="utf-8"
        )
        assert_rejected(self, pack, "out of sync with layers/")

    def test_extra_non_markdown_file_is_not_a_layer(self):
        pack, man, compiled = self.fresh_pack("extra-txt")
        (pack / "layers" / "notes.txt").write_text("not a layer\n", encoding="utf-8")
        _bytes, names = VALIDATOR.compile_layers_bytes(pack, man)
        self.assertNotIn("notes.txt", names)
        self.assertEqual(_bytes, compiled)
        assert_accepted(self, pack)


class TestLayerMutationsViaCopiedToolCLI(AdversarialBase):
    def test_valid_mirror_passes_via_copied_tool(self):
        result = self.mirror_cli(lambda pack: None)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertIn("VALIDATED", result.stdout)

    def test_missing_layer_detected_via_copied_tool(self):
        def mutate(pack):
            (pack / "layers" / "02-skills.md").unlink()

        result = self.mirror_cli(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("missing required 5-layer files", combined)
        self.assertIn("02-skills.md", combined)

    def test_renamed_layer_detected_via_copied_tool(self):
        def mutate(pack):
            (pack / "layers" / "02-skills.md").rename(pack / "layers" / "02-skill.md")

        result = self.mirror_cli(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("missing required 5-layer files", combined)

    def test_extra_layer_detected_via_copied_tool(self):
        def mutate(pack):
            (pack / "layers" / "05-extra.md").write_text(
                "Extra layer content absent from INCODA.md.\n", encoding="utf-8"
            )

        result = self.mirror_cli(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("out of sync with layers/", combined)


class TestLegacyVsIncompleteLayers(AdversarialBase):
    def test_legacy_pack_without_layers_dir_accepted_and_distinguished(self):
        pack, _man, _compiled = self.fresh_pack(
            "legacy", slug="legacy-pack", with_layers=False
        )
        self.assertFalse((pack / "layers").exists())
        summary = assert_accepted(self, pack)
        self.assertFalse(summary["has_layers"])
        self.assertEqual(summary["slug"], "legacy-pack")

    def test_legacy_pack_passes_via_copied_tool_cli(self):
        result = self.mirror_cli(
            lambda pack: None, slug="legacy-cli-pack", with_layers=False
        )
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertIn("VALIDATED", result.stdout)
        # Zero layered packs in the VALIDATED line: derived from the
        # freshly built legacy pack alone, not a repo-wide count.
        self.assertIn("(0 5-layer compiled,", result.stdout)

    def test_empty_layers_dir_rejected_unlike_legacy(self):
        pack, _man, _compiled = self.fresh_pack(
            "empty-layers", slug="empty-layers-pack"
        )
        for name in REQUIRED_5_LAYERS:
            (pack / "layers" / name).unlink()
        self.assertTrue((pack / "layers").is_dir())
        errs, summary = validate(pack)
        self.assertTrue(errs, "empty layers/ dir must be rejected")
        self.assertTrue(summary.get("has_layers"))
        joined = "\n".join(errs)
        self.assertIn("missing required 5-layer files", joined)
        for name in REQUIRED_5_LAYERS:
            self.assertIn(name, joined)

    def test_incomplete_layers_dir_rejected_unlike_legacy(self):
        incomplete, _man, _compiled = self.fresh_pack(
            "incomplete", slug="incomplete-pack"
        )
        (incomplete / "layers" / "03-tools-scripts.md").unlink()
        (incomplete / "layers" / "04-exemplars.md").unlink()
        inc_errs = assert_rejected(self, incomplete, "missing required 5-layer files")

        legacy, _man2, _compiled2 = self.fresh_pack(
            "legacy-peer", slug="legacy-peer-pack", with_layers=False
        )
        legacy_summary = assert_accepted(self, legacy)
        # Distinguishable: same pack shape, opposite outcomes, and the
        # has_layers flag separates the two cases without any error text.
        self.assertFalse(legacy_summary["has_layers"])
        self.assertTrue(inc_errs)

    def test_layers_dir_created_empty_on_legacy_pack_breaks_it(self):
        pack, _man, _compiled = self.fresh_pack(
            "legacy-then-empty", slug="legacy-then-empty-pack", with_layers=False
        )
        assert_accepted(self, pack)
        (pack / "layers").mkdir()
        assert_rejected(self, pack, "missing required 5-layer files")


class TestHashHeaderFooterAdversarial(AdversarialBase):
    def test_byte0_hash_mismatch_isolated(self):
        pack, man, _compiled = self.fresh_pack("bad-byte0")
        man["byte0_sha256"] = "0" * 64
        write_manifest(pack, man)
        errs = assert_rejected(self, pack, "byte0_sha256 mismatch")
        self.assertNotIn("layers_sha256 mismatch", "\n".join(errs))

    def test_layers_hash_mismatch_isolated(self):
        pack, man, _compiled = self.fresh_pack("bad-layers-sha")
        man["layers_sha256"] = "0" * 64
        write_manifest(pack, man)
        errs = assert_rejected(self, pack, "layers_sha256 mismatch")
        self.assertNotIn("byte0_sha256 mismatch", "\n".join(errs))

    def test_header_corruption_with_refreshed_byte0(self):
        pack, man, compiled = self.fresh_pack("bad-header")
        lines = compiled.decode("utf-8").splitlines()
        lines[0] = "[INCODA-TAMPERED: adversarial-pack | v1.0.0]"
        mutated = ("\n".join(lines) + "\n").encode("utf-8")
        (pack / "INCODA.md").write_bytes(mutated)
        man["byte0_sha256"] = sha256_hex(mutated)
        write_manifest(pack, man)
        errs = assert_rejected(self, pack, "line 1 must start with [INCODA-PREFIX:")
        self.assertNotIn("byte0_sha256 mismatch", "\n".join(errs))

    def test_footer_corruption_with_refreshed_byte0(self):
        pack, man, compiled = self.fresh_pack("bad-footer")
        lines = compiled.decode("utf-8").splitlines()
        lines[-1] = "[INCODA-DONE]"
        mutated = ("\n".join(lines) + "\n").encode("utf-8")
        (pack / "INCODA.md").write_bytes(mutated)
        man["byte0_sha256"] = sha256_hex(mutated)
        write_manifest(pack, man)
        errs = assert_rejected(self, pack, "final line must be [INCODA-END]")
        self.assertNotIn("byte0_sha256 mismatch", "\n".join(errs))

    def test_header_corruption_via_copied_tool_cli(self):
        def mutate(pack):
            incoda = pack / "INCODA.md"
            text = incoda.read_text(encoding="utf-8")
            incoda.write_text(
                text.replace("[INCODA-PREFIX:", "[INCODA-BAD:", 1), encoding="utf-8"
            )

        result = self.mirror_cli(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("line 1 must start with [INCODA-PREFIX:", combined)

    def test_footer_corruption_via_copied_tool_cli(self):
        def mutate(pack):
            incoda = pack / "INCODA.md"
            text = incoda.read_text(encoding="utf-8")
            incoda.write_text(
                text.replace("[INCODA-END]", "[INCODA-STOP]"), encoding="utf-8"
            )

        result = self.mirror_cli(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("final line must be [INCODA-END]", combined)

    def test_byte0_mismatch_via_copied_tool_cli(self):
        def mutate(pack):
            man = read_manifest(pack)
            man["byte0_sha256"] = "0" * 64
            write_manifest(pack, man)

        result = self.mirror_cli(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("byte0_sha256 mismatch", combined)


class TestMalformedManifestAdversarial(AdversarialBase):
    CASES = (
        ("empty", b"", "invalid manifest.json"),
        ("truncated", b'{"schema": "mogos.incoda/2.1", "slug": ', "invalid manifest.json"),
        ("garbage", b"{ not json at all", "invalid manifest.json"),
        ("bad-utf8", b'{"schema": "\xff\xfe"}', "not valid UTF-8"),
        ("list", b"[1, 2, 3]", "must be a JSON object"),
        ("string", b'"just a string"', "must be a JSON object"),
        ("number", b"42", "must be a JSON object"),
        ("null", b"null", "must be a JSON object"),
    )

    def test_malformed_manifest_cases_rejected_without_leak(self):
        for label, raw, needle in self.CASES:
            with self.subTest(case=label):
                pack, _man, _compiled = self.fresh_pack("manifest-" + label)
                (pack / "manifest.json").write_bytes(raw)
                errs, summary = validate(pack)
                self.assertIsInstance(errs, list)
                self.assertTrue(errs, label)
                self.assertIn(needle, "\n".join(errs))
                self.assertEqual(summary, {})

    def test_every_manifest_truncation_prefix_is_total(self):
        pack, _man, _compiled = self.fresh_pack("manifest-prefixes")
        good = (pack / "manifest.json").read_bytes()
        for cut in range(len(good)):
            (pack / "manifest.json").write_bytes(good[:cut])
            errs, _summary = validate(pack)
            if cut == len(good) - 1:
                # Only the trailing newline is gone: still complete JSON.
                self.assertEqual(errs, [])
            else:
                self.assertTrue(
                    errs, "truncated manifest accepted at cut %d" % cut
                )
        (pack / "manifest.json").write_bytes(good)
        assert_accepted(self, pack)

    def test_malformed_manifest_via_copied_tool_cli(self):
        def mutate(pack):
            (pack / "manifest.json").write_bytes(b"{ broken")

        result = self.mirror_cli(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("invalid manifest.json", combined)


class TestMissingBenchAdversarial(AdversarialBase):
    def test_missing_dev_bench_rejected(self):
        pack, _man, _compiled = self.fresh_pack("missing-dev")
        (pack / "bench" / "dev.jsonl").unlink()
        assert_rejected(self, pack, "missing bench/dev.jsonl")

    def test_missing_unseen_bench_rejected(self):
        pack, _man, _compiled = self.fresh_pack("missing-unseen")
        (pack / "bench" / "unseen.jsonl").unlink()
        assert_rejected(self, pack, "missing bench/unseen.jsonl")

    def test_missing_bench_dir_rejected_for_both_splits(self):
        pack, _man, _compiled = self.fresh_pack("missing-bench-dir")
        shutil.rmtree(pack / "bench")
        errs = assert_rejected(self, pack, "missing bench/dev.jsonl")
        self.assertIn("missing bench/unseen.jsonl", "\n".join(errs))

    def test_missing_unseen_via_copied_tool_cli(self):
        def mutate(pack):
            (pack / "bench" / "unseen.jsonl").unlink()

        result = self.mirror_cli(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("missing bench/unseen.jsonl", combined)

    def test_bench_with_too_few_tasks_rejected(self):
        pack, _man, _compiled = self.fresh_pack("thin-bench")
        only = bench_tasks(pack.name, "dev")[:1]
        (pack / "bench" / "dev.jsonl").write_text(
            "".join(json.dumps(t) + "\n" for t in only), encoding="utf-8"
        )
        assert_rejected(self, pack, "bench/dev.jsonl needs >=2 tasks")


class TestTierOverCeilingAdversarial(AdversarialBase):
    def test_declared_budget_one_over_tier_cap_rejected(self):
        for tier in sorted(TIER_CEILINGS):
            with self.subTest(tier=tier):
                pack, man, _compiled = self.fresh_pack("budget-" + tier, tier=tier)
                cap = TIER_CEILINGS[tier]
                man["token_budget"] = cap + 1
                write_manifest(pack, man)
                assert_rejected(
                    self, pack, "exceeds tier '%s' ceiling (%d)" % (tier, cap)
                )

    def test_declared_budget_exactly_at_tier_cap_accepted(self):
        pack, man, _compiled = self.fresh_pack("budget-at-cap", tier="micro")
        man["token_budget"] = TIER_CEILINGS["micro"]
        write_manifest(pack, man)
        assert_accepted(self, pack)

    def test_incoda_over_tier_budget_rejected_below_global(self):
        micro_cap = TIER_CEILINGS["micro"]
        padding = micro_cap * 4 + 4000
        pack, _man, compiled = self.fresh_pack(
            "tier-overflow", tier="micro", padding=padding
        )
        tokens = VALIDATOR.est_tokens(compiled.decode("utf-8"))
        self.assertGreater(tokens, micro_cap)
        self.assertLessEqual(tokens, TOKEN_CEILING)
        assert_rejected(self, pack, "exceeds micro budget")

    def test_incoda_over_global_ceiling_rejected(self):
        padding = TOKEN_CEILING * 4 + 4000
        pack, _man, compiled = self.fresh_pack(
            "global-overflow", tier="full", padding=padding
        )
        tokens = VALIDATOR.est_tokens(compiled.decode("utf-8"))
        self.assertGreater(tokens, TOKEN_CEILING)
        errs = assert_rejected(self, pack, "exceeds global token ceiling")
        self.assertTrue(any(str(TOKEN_CEILING) in e for e in errs))

    def test_unknown_tier_is_not_a_ceiling_escape(self):
        pack, man, _compiled = self.fresh_pack("unknown-tier")
        man["tier"] = "compact"
        write_manifest(pack, man)
        assert_rejected(self, pack, "unknown tier 'compact'")


class TestDynamicDiscoveryNoExactCount(AdversarialBase):
    def test_real_root_discovery_derived_at_runtime(self):
        packs = VALIDATOR.discover_packs(ROOT)
        self.assertTrue(packs, "dynamic discovery found no packs at repo root")
        self.assertGreater(len(packs), 0)
        # Order and eligibility are derived from the tool contract,
        # not from any expected count.
        self.assertEqual(packs, sorted(packs, key=lambda p: p.name))
        for pack in packs:
            self.assertTrue(pack.is_dir())
            self.assertTrue(
                (pack / "INCODA.md").exists()
                or (pack / "manifest.json").exists()
            )

    def test_temp_root_discovery_matches_derived_expected_set(self):
        expected = []
        for suffix in ("alpha", "beta", "gamma"):
            slug = "derived-" + suffix
            build_pack(self.tmp_root, slug=slug)
            expected.append(slug)
        found_root = self.tmp_root
        # Ineligible neighbours must not be discovered.
        (found_root / "tools").mkdir(exist_ok=True)
        (found_root / "docs").mkdir(exist_ok=True)
        hidden = found_root / ".hidden-pack"
        hidden.mkdir(exist_ok=True)
        (hidden / "INCODA.md").write_text("x\n", encoding="utf-8")
        empty = found_root / "empty-dir"
        empty.mkdir(exist_ok=True)
        discovered = VALIDATOR.discover_packs(found_root)
        names = [p.name for p in discovered]
        for slug in expected:
            self.assertIn(slug, names)
        self.assertNotIn(".hidden-pack", names)
        self.assertNotIn("empty-dir", names)
        self.assertNotIn("tools", names)
        self.assertNotIn("docs", names)
        # Derived cardinality: exactly the packs built above.
        eligible = [
            p for p in discovered
            if p.name in expected
        ]
        self.assertEqual(len(eligible), len(expected))

    def test_cli_min_packs_boundary_uses_derived_count(self):
        root = self.tmp_root / "minpacks"
        root.mkdir(parents=True)
        slugs = []
        for suffix in ("one", "two"):
            slug = "minpacks-" + suffix
            build_pack(root, slug=slug)
            slugs.append(slug)
        derived = len(VALIDATOR.discover_packs(root))
        self.assertEqual(derived, len(slugs))

        ok = run_cli(root, min_packs=derived)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        too_many = run_cli(root, min_packs=derived + 1)
        combined = too_many.stdout + too_many.stderr
        self.assertNotEqual(too_many.returncode, 0, combined)
        self.assertIn(
            "Found only %d Incoda packs (< min %d)" % (derived, derived + 1),
            combined,
        )

    def test_copied_real_pack_from_dynamic_discovery(self):
        packs = VALIDATOR.discover_packs(ROOT)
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

        proc = run_cli(dest_root, min_packs=1)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

        copied = dest_root / source.name
        man = read_manifest(copied)
        man["byte0_sha256"] = "0" * 64
        write_manifest(copied, man)
        bad = run_cli(dest_root, min_packs=1)
        combined = bad.stdout + bad.stderr
        self.assertNotEqual(bad.returncode, 0, combined)
        self.assertIn("byte0_sha256 mismatch", combined)


class TestSeededMutationTotality(AdversarialBase):
    def test_incoda_every_truncation_prefix_rejected(self):
        pack, _man, compiled = self.fresh_pack("incoda-prefixes")
        for cut in range(len(compiled)):
            (pack / "INCODA.md").write_bytes(compiled[:cut])
            errs, _summary = validate(pack)
            self.assertIsInstance(errs, list)
            self.assertTrue(errs, "truncated INCODA accepted at cut %d" % cut)
        (pack / "INCODA.md").write_bytes(compiled)
        assert_accepted(self, pack)

    def test_seeded_incoda_byte_flips_always_reject(self):
        rng = random.Random(1234)
        pack, _man, compiled = self.fresh_pack("incoda-flips")
        for trial in range(40):
            buf = bytearray(compiled)
            for _ in range(rng.randint(1, 3)):
                buf[rng.randrange(len(buf))] ^= 1 << rng.randrange(8)
            (pack / "INCODA.md").write_bytes(bytes(buf))
            errs, _summary = validate(pack)
            self.assertIsInstance(errs, list)
            self.assertTrue(
                errs, "INCODA mutation %d accepted (trial %d)" % (trial, trial)
            )
        (pack / "INCODA.md").write_bytes(compiled)
        assert_accepted(self, pack)

    def test_seeded_manifest_byte_flips_never_leak(self):
        rng = random.Random(7)
        pack, _man, _compiled = self.fresh_pack("manifest-flips")
        good = (pack / "manifest.json").read_bytes()
        for _trial in range(40):
            buf = bytearray(good)
            for _ in range(rng.randint(1, 3)):
                buf[rng.randrange(len(buf))] ^= 1 << rng.randrange(8)
            (pack / "manifest.json").write_bytes(bytes(buf))
            errs, summary = validate(pack)
            self.assertIsInstance(errs, list)
            self.assertIsInstance(summary, dict)
        (pack / "manifest.json").write_bytes(good)
        assert_accepted(self, pack)

    def test_seeded_replay_is_deterministic(self):
        def replay():
            rng = random.Random(99)
            pack, _man, compiled = self.fresh_pack("replay", slug="replay-pack")
            outcomes = []
            for _trial in range(10):
                buf = bytearray(compiled)
                buf[rng.randrange(len(buf))] ^= 1 << rng.randrange(8)
                (pack / "INCODA.md").write_bytes(bytes(buf))
                errs, _summary = validate(pack)
                outcomes.append(tuple(errs))
            (pack / "INCODA.md").write_bytes(compiled)
            return outcomes

        first = replay()
        # Second replay uses a fresh pack under a fresh label but the
        # same seed and the same slug, so error text must match exactly.
        pack2_root = self.tmp_root / "replay-again"
        pack2_root.mkdir(parents=True)
        pack2, _man2, compiled2 = build_pack(pack2_root, slug="replay-pack")
        rng = random.Random(99)
        second = []
        for _trial in range(10):
            buf = bytearray(compiled2)
            buf[rng.randrange(len(buf))] ^= 1 << rng.randrange(8)
            (pack2 / "INCODA.md").write_bytes(bytes(buf))
            errs, _summary = validate(pack2)
            second.append(tuple(errs))
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
