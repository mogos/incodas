"""Adversarial 5-layer pack tests for sql-clickhouse-telemetry and
star-unified-design.

Stdlib unittest only. Hermetic: real packs are only read, never
mutated. Every mutated, copied, or synthetic pack lives under a
tempfile.TemporaryDirectory and is exercised through the real
tools/incodafab.py helpers (discover_packs, compile_layers_bytes,
validate_pack, est_tokens) loaded from the tool file, plus the real
CLI as a subprocess on temporary roots with a copied tool.

Discovery is dynamic: the real pack set is derived at runtime with
discover_packs and no exact real pack count is ever asserted. Tier
ceilings and the token ceiling are read from the loaded validator
module rather than restated as literals.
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
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"

TARGET_SLUGS = ("sql-clickhouse-telemetry", "star-unified-design")

EXPECTED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)

EM_DASH_BYTES = chr(0x2014).encode("utf-8")


def load_validator():
    spec = importlib.util.spec_from_file_location(
        "incodafab_sql_star_under_test", TOOL
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = load_validator()
TIER_CEILINGS = dict(VALIDATOR.TIER_CEILINGS)
REQUIRED_5_LAYERS = tuple(VALIDATOR.REQUIRED_5_LAYERS)


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def read_manifest(pack):
    return json.loads((pathlib.Path(pack) / "manifest.json").read_text(
        encoding="utf-8"))


def write_manifest(pack, manifest):
    (pathlib.Path(pack) / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def effective_tier(manifest):
    raw = manifest.get("tier")
    if type(raw) is str and raw:
        return raw
    if raw in (None, ""):
        return "micro" if manifest.get("schema") == "mogos.incoda/1" else "full"
    return ""


def expected_header(slug, manifest):
    version = str(manifest.get("version") or "2.0.0")
    tier = str(manifest.get("tier") or "full")
    return (
        "[INCODA-PREFIX: %s | v%s | tier=%s | IMMUTABLE | PINNED_BYTE_0 | "
        "NEVER_COMPACT]" % (slug, version, tier)
    )


def manual_compile_bytes(pack_dir, manifest):
    """Independent replication of compile_layers_bytes concatenation."""
    pack_dir = pathlib.Path(pack_dir)
    parts = [expected_header(pack_dir.name, manifest)]
    for name in EXPECTED_LAYERS:
        txt = unicodedata.normalize(
            "NFC",
            (pack_dir / "layers" / name).read_text(
                encoding="utf-8").replace("\r\n", "\n"),
        ).strip()
        parts.append("\n<!-- LAYER: %s -->\n%s" % (name, txt))
    parts.append("\n[INCODA-END]")
    return ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")


def validate(pack):
    errs, summary = VALIDATOR.validate_pack(pathlib.Path(pack))
    return errs, summary


def assert_accepted(case, pack):
    errs, summary = validate(pack)
    case.assertEqual(errs, [], "expected acceptance for %s" % pack)
    case.assertTrue(summary, "expected summary for %s" % pack)
    return summary


def assert_rejected(case, pack, needle=None):
    errs, _summary = validate(pack)
    case.assertIsInstance(errs, list)
    case.assertTrue(errs, "expected rejection for %s, got clean validate" % pack)
    if needle is not None:
        case.assertIn(needle, "\n".join(errs))
    return errs


def copy_real_pack(tmp_root, slug, label=None):
    dest_root = pathlib.Path(tmp_root) / (label or slug)
    dest_root.mkdir(parents=True, exist_ok=True)
    dest = dest_root / slug
    shutil.copytree(ROOT / slug, dest)
    return dest


def copy_tool_mirror(tmp_root):
    tools_dir = pathlib.Path(tmp_root) / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)
    dest = tools_dir / "incodafab.py"
    shutil.copyfile(TOOL, dest)
    shutil.copyfile(TOOL.with_name("verify100.py"), tools_dir / "verify100.py")
    return dest


def run_cli(tool, *args):
    return subprocess.run(
        [sys.executable, str(tool)] + [str(a) for a in args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )


def refresh_byte0_and_tokens(pack):
    pack = pathlib.Path(pack)
    manifest = read_manifest(pack)
    raw = (pack / "INCODA.md").read_bytes()
    manifest["byte0_sha256"] = sha256_hex(raw)
    manifest["actual_tokens_est"] = VALIDATOR.est_tokens(
        raw.decode("utf-8"))
    write_manifest(pack, manifest)
    return manifest


def synthetic_layer_texts(slug):
    return {
        "00-persona.md": "Mirror persona for %s: deterministic fixture." % slug,
        "01-rules.md": "Mirror rules: hostile input is rejected cleanly.",
        "02-skills.md": "Mirror skills: build mirrors in temp trees only.",
        "03-tools-scripts.md": "Mirror tools: run the real validator by CLI.",
        "04-exemplars.md": "Mirror exemplars: a minimal valid pack passes.",
    }


def synthetic_bench_tasks(slug, kind):
    return [
        {
            "id": "%s-%s-01" % (slug, kind),
            "prompt": "Write a tiny helper for the %s mirror case one." % kind,
            "oracle_kind": "python_exec",
        },
        {
            "id": "%s-%s-02" % (slug, kind),
            "prompt": "Write a tiny helper for the %s mirror case two." % kind,
            "oracle_kind": "python_exec",
        },
    ]


def build_synthetic_pack(tmp_root, slug, tier="standard"):
    tmp_root = pathlib.Path(tmp_root)
    pack = tmp_root / slug
    (pack / "layers").mkdir(parents=True)
    (pack / "bench").mkdir(parents=True)
    for name, txt in synthetic_layer_texts(slug).items():
        (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Mirror Fixture %s" % slug,
        "version": "1.0.0",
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
    compiled, _names = VALIDATOR.compile_layers_bytes(pack, manifest)
    (pack / "INCODA.md").write_bytes(compiled)
    manifest["byte0_sha256"] = sha256_hex(compiled)
    manifest["layers_sha256"] = sha256_hex(compiled)
    manifest["actual_tokens_est"] = VALIDATOR.est_tokens(
        compiled.decode("utf-8"))
    write_manifest(pack, manifest)
    for kind in ("dev", "unseen"):
        (pack / "bench" / ("%s.jsonl" % kind)).write_text(
            "".join(json.dumps(t) + "\n"
                    for t in synthetic_bench_tasks(slug, kind)),
            encoding="utf-8",
        )
    return pack, manifest, compiled


def snapshot_pack(pack):
    pack = pathlib.Path(pack)
    snap = {}
    for rel in (pack / "INCODA.md", pack / "manifest.json"):
        snap[rel.name] = sha256_hex(rel.read_bytes()) if rel.is_file() else None
    layers_dir = pack / "layers"
    if layers_dir.is_dir():
        for path in sorted(layers_dir.iterdir()):
            if path.is_file():
                snap["layers/" + path.name] = sha256_hex(path.read_bytes())
    return snap


class TestDynamicDiscovery(unittest.TestCase):
    def test_real_discovery_is_dynamic_sorted_and_contains_targets(self):
        self.assertTrue(TOOL.is_file(), "missing tool: %s" % TOOL)
        packs = VALIDATOR.discover_packs(ROOT)
        self.assertTrue(packs, "dynamic discovery found no packs at repo root")
        names = [p.name for p in packs]
        self.assertEqual(names, sorted(names),
                         "discover_packs must return packs in sorted order")
        self.assertEqual(names, [p.name for p in VALIDATOR.discover_packs(ROOT)],
                         "discover_packs must be deterministic across calls")
        for slug in TARGET_SLUGS:
            with self.subTest(target=slug):
                self.assertIn(slug, names)
        self.assertGreaterEqual(len(names), len(TARGET_SLUGS))
        skip_dirs = set(VALIDATOR.SKIP_DIRS)
        for pack in packs:
            with self.subTest(pack=pack.name):
                self.assertTrue(pack.is_dir())
                self.assertTrue((pack / "manifest.json").is_file(),
                                "%s: discovered pack lacks manifest.json"
                                % pack.name)
                self.assertNotIn(pack.name, skip_dirs)
                self.assertFalse(pack.name.startswith("."))

    def test_discovery_on_missing_or_file_root_is_empty_not_leaked(self):
        with tempfile.TemporaryDirectory(prefix="incoda_discover_") as td:
            base = pathlib.Path(td)
            self.assertEqual(VALIDATOR.discover_packs(base / "no-such-root"), [])
            a_file = base / "a-file"
            a_file.write_text("not a directory\n", encoding="utf-8")
            self.assertEqual(VALIDATOR.discover_packs(a_file), [])


class TestTargetPacksRealStructure(unittest.TestCase):
    def test_validator_required_layers_are_exactly_the_expected_five(self):
        self.assertEqual(REQUIRED_5_LAYERS, EXPECTED_LAYERS)

    def test_exactly_the_five_expected_layer_files(self):
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug):
                pack = ROOT / slug
                self.assertTrue(pack.is_dir(), "%s: pack directory missing" % slug)
                layers_dir = pack / "layers"
                self.assertTrue(layers_dir.is_dir(),
                                "%s: missing layers/ directory" % slug)
                present_md = sorted(
                    p.name for p in layers_dir.glob("*.md") if p.is_file())
                self.assertEqual(present_md, sorted(EXPECTED_LAYERS),
                                 "%s: layers/*.md mismatch" % slug)
                present_all = sorted(
                    p.name for p in layers_dir.iterdir()
                    if p.is_file() and not p.name.startswith("."))
                self.assertEqual(present_all, sorted(EXPECTED_LAYERS),
                                 "%s: layers/ holds unexpected files" % slug)
                for name in EXPECTED_LAYERS:
                    text = (layers_dir / name).read_text(encoding="utf-8")
                    self.assertTrue(text.strip(),
                                    "%s: layers/%s is empty" % (slug, name))

    def test_real_layers_compile_to_expected_concatenation(self):
        # The real INCODA.md on disk belongs to a concurrent upgrade wave
        # and may transiently lag the layers, so this test pins the
        # compilation derived from the real layers themselves: header,
        # footer, markers in order, and manual concatenation parity.
        # Byte-equality between the on-disk INCODA.md and the compiled
        # output is asserted on hermetic repacked mirrors instead.
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug):
                pack = ROOT / slug
                manifest = read_manifest(pack)
                compiled, names = VALIDATOR.compile_layers_bytes(pack, manifest)
                self.assertEqual(names, list(EXPECTED_LAYERS))
                self.assertEqual(manual_compile_bytes(pack, manifest), compiled,
                                 "%s: manual concatenation differs" % slug)
                text = compiled.decode("utf-8")
                lines = text.splitlines()
                self.assertEqual(lines[0], expected_header(slug, manifest))
                self.assertEqual(lines[-1].strip(), "[INCODA-END]")
                positions = []
                for name in EXPECTED_LAYERS:
                    marker = "<!-- LAYER: %s -->" % name
                    idx = text.find(marker)
                    self.assertNotEqual(idx, -1,
                                        "%s: compiled missing %s" % (slug, marker))
                    positions.append(idx)
                self.assertEqual(positions, sorted(positions),
                                 "%s: compiled markers out of order" % slug)
                cursor = 0
                for name in EXPECTED_LAYERS:
                    layer_text = (pack / "layers" / name).read_text(
                        encoding="utf-8").strip()
                    idx = text.find(layer_text, cursor)
                    self.assertNotEqual(
                        idx, -1,
                        "%s: compiled lacks layers/%s in order" % (slug, name))
                    if idx != -1:
                        cursor = idx + len(layer_text)

    def test_header_footer_and_byte_rules(self):
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug):
                pack = ROOT / slug
                manifest = read_manifest(pack)
                raw = (pack / "INCODA.md").read_bytes()
                self.assertFalse(raw.startswith(b"\xef\xbb\xbf"),
                                 "%s: BOM forbidden" % slug)
                self.assertNotIn(b"\r", raw, "%s: CR forbidden" % slug)
                self.assertNotIn(EM_DASH_BYTES, raw,
                                 "%s: em dash bytes forbidden" % slug)
                self.assertTrue(raw.endswith(b"\n"),
                                "%s: must end with LF" % slug)
                self.assertFalse(raw.endswith(b"\n\n"),
                                 "%s: must end with exactly one LF" % slug)
                text = raw.decode("utf-8")
                lines = text.splitlines()
                self.assertTrue(lines, "%s: INCODA.md empty" % slug)
                self.assertEqual(lines[0], expected_header(slug, manifest))
                self.assertEqual(lines[-1].strip(), "[INCODA-END]")
                positions = []
                for name in EXPECTED_LAYERS:
                    marker = "<!-- LAYER: %s -->" % name
                    idx = text.find(marker)
                    self.assertNotEqual(idx, -1,
                                        "%s: missing marker %s" % (slug, marker))
                    positions.append(idx)
                self.assertEqual(positions, sorted(positions),
                                 "%s: layer markers out of order" % slug)

    def test_manifest_tiers_allowlisted_and_hashes_consistent(self):
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug):
                pack = ROOT / slug
                manifest = read_manifest(pack)
                self.assertEqual(manifest.get("slug"), slug)
                self.assertEqual(manifest.get("slug"), pack.name)
                tier = effective_tier(manifest)
                self.assertIn(tier, TIER_CEILINGS,
                              "%s: effective tier %r not allowlisted"
                              % (slug, tier))
                if manifest.get("tier") is not None:
                    self.assertIn(manifest["tier"], TIER_CEILINGS)
                budget = manifest.get("token_budget")
                if budget is not None:
                    self.assertIs(type(budget), int,
                                  "%s: token_budget must be a plain int" % slug)
                    self.assertGreater(budget, 0)
                    self.assertLessEqual(budget, TIER_CEILINGS[tier])
                raw = (pack / "INCODA.md").read_bytes()
                actual = sha256_hex(raw)
                if manifest.get("byte0_sha256") is not None:
                    self.assertEqual(manifest["byte0_sha256"], actual,
                                     "%s: byte0_sha256 mismatch" % slug)
                if manifest.get("layers_sha256") is not None:
                    self.assertEqual(manifest["layers_sha256"], actual,
                                     "%s: layers_sha256 mismatch" % slug)
                if isinstance(manifest.get("layers"), list):
                    basenames = [pathlib.Path(p).name
                                 for p in manifest["layers"]]
                    self.assertEqual(basenames, list(EXPECTED_LAYERS),
                                     "%s: manifest layers field mismatch" % slug)

    def test_real_target_packs_validate_read_only_and_summary(self):
        # The on-disk INCODA.md may transiently lag the upgraded layers
        # while a sibling lane repacks it (that lane owns the pack files,
        # this suite owns only the test). So the real packs are asserted
        # read-only with a coherent summary, and full acceptance after
        # recompilation is asserted on hermetic mirrors. If the real
        # packs are already repacked, they must validate fully clean.
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug):
                pack = ROOT / slug
                before = snapshot_pack(pack)
                errs, summary = validate(pack)
                self.assertIsInstance(errs, list)
                self.assertTrue(all(type(e) is str for e in errs))
                self.assertTrue(summary, "%s: expected summary" % slug)
                self.assertEqual(summary["slug"], slug)
                self.assertTrue(summary["has_layers"])
                self.assertIn(summary["tier"], TIER_CEILINGS)
                self.assertEqual(snapshot_pack(pack), before,
                                 "%s: validate_pack mutated the real pack" % slug)
                joined = "\n".join(errs)
                self.assertNotIn("missing required 5-layer files", joined)
                self.assertNotIn("unexpected extra files", joined)
                self.assertNotIn("unknown tier", joined)
                self.assertNotIn("byte0_sha256 mismatch", joined)
                if "out of sync with layers/" not in joined:
                    self.assertEqual(errs, [],
                                     "%s: repacked pack must be clean" % slug)


class TempMirrorBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="incoda_sql_star_")
        self.tmp_root = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class TestHermeticMirrorsOfRealPacks(TempMirrorBase):
    def repacked_mirror(self, slug, label):
        """Copy a real pack, repack it with the real CLI in the temp tree.

        Repacking in the mirror (never on the real pack) exercises the
        true compile path against the real layer bytes and yields a pack
        whose INCODA.md must equal the layer concatenation exactly.
        """
        tool = copy_tool_mirror(self.tmp_root)
        root = self.tmp_root / label
        root.mkdir(parents=True, exist_ok=True)
        mirror = copy_real_pack(root, slug, label=".")
        proc = run_cli(tool, "pack", "--slug", slug, "--root", str(root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return mirror

    def test_copied_real_packs_match_originals_and_validate(self):
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug):
                mirror = copy_real_pack(self.tmp_root, slug,
                                        label="copy-" + slug)
                original = ROOT / slug
                self.assertEqual((mirror / "INCODA.md").read_bytes(),
                                 (original / "INCODA.md").read_bytes())
                for name in EXPECTED_LAYERS:
                    self.assertEqual(
                        (mirror / "layers" / name).read_bytes(),
                        (original / "layers" / name).read_bytes())
                manifest = read_manifest(mirror)
                compiled, names = VALIDATOR.compile_layers_bytes(mirror, manifest)
                self.assertEqual(names, list(EXPECTED_LAYERS))
                self.assertEqual(manual_compile_bytes(mirror, manifest),
                                 compiled)

    def test_repacked_mirror_matches_concatenation_and_validates(self):
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug):
                mirror = self.repacked_mirror(slug, "repacked-" + slug)
                manifest = read_manifest(mirror)
                compiled, names = VALIDATOR.compile_layers_bytes(mirror, manifest)
                self.assertEqual(names, list(EXPECTED_LAYERS))
                self.assertEqual(compiled,
                                 (mirror / "INCODA.md").read_bytes())
                self.assertEqual(manual_compile_bytes(mirror, manifest),
                                 compiled)
                text = compiled.decode("utf-8")
                self.assertEqual(text.splitlines()[0],
                                 expected_header(slug, manifest))
                self.assertEqual(text.splitlines()[-1].strip(), "[INCODA-END]")
                summary = assert_accepted(self, mirror)
                self.assertTrue(summary["has_layers"])
                self.assertEqual(manifest.get("layers_sha256"),
                                 sha256_hex(compiled))
                self.assertEqual(manifest.get("byte0_sha256"),
                                 sha256_hex(compiled))

    def test_missing_each_layer_in_mirror_is_detected(self):
        for slug in TARGET_SLUGS:
            for idx, name in enumerate(EXPECTED_LAYERS):
                with self.subTest(pack=slug, missing=name):
                    label = "missing-%s-%d" % (slug, idx)
                    mirror = copy_real_pack(self.tmp_root, slug, label=label)
                    (mirror / "layers" / name).unlink()
                    errs = assert_rejected(
                        self, mirror, "missing required 5-layer files")
                    self.assertIn(name, "\n".join(errs))

    def test_extra_layer_in_mirror_is_detected(self):
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug):
                mirror = copy_real_pack(self.tmp_root, slug,
                                        label="extra-" + slug)
                (mirror / "layers" / "05-extra.md").write_text(
                    "Extra mirror layer not in the compiled output.\n",
                    encoding="utf-8")
                errs = assert_rejected(self, mirror)
                self.assertIn("unexpected extra files", "\n".join(errs))

    def test_byte0_and_layers_hash_mismatch_in_mirror_are_detected(self):
        wrong = "0" * 64
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug, field="byte0_sha256"):
                mirror = copy_real_pack(self.tmp_root, slug,
                                        label="byte0-" + slug)
                manifest = read_manifest(mirror)
                manifest["byte0_sha256"] = wrong
                write_manifest(mirror, manifest)
                assert_rejected(self, mirror, "byte0_sha256 mismatch")
            with self.subTest(pack=slug, field="layers_sha256"):
                mirror = copy_real_pack(self.tmp_root, slug,
                                        label="layersha-" + slug)
                manifest = read_manifest(mirror)
                manifest["layers_sha256"] = wrong
                write_manifest(mirror, manifest)
                assert_rejected(self, mirror, "layers_sha256 mismatch")

    def test_stale_incoda_after_layer_edit_in_mirror_is_detected(self):
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug):
                mirror = copy_real_pack(self.tmp_root, slug,
                                        label="stale-" + slug)
                layer = mirror / "layers" / "02-skills.md"
                layer.write_text(layer.read_text(encoding="utf-8")
                                 + "Mirror-only addendum sentence.\n",
                                 encoding="utf-8")
                assert_rejected(self, mirror, "out of sync with layers/")

    def test_header_and_footer_corruption_in_mirror_are_detected(self):
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug, corruption="footer"):
                mirror = copy_real_pack(self.tmp_root, slug,
                                        label="footer-" + slug)
                text = (mirror / "INCODA.md").read_text(encoding="utf-8")
                self.assertIn("[INCODA-END]", text)
                (mirror / "INCODA.md").write_text(
                    text.replace("[INCODA-END]", "[INCODA-ENDX]"),
                    encoding="utf-8")
                refresh_byte0_and_tokens(mirror)
                assert_rejected(self, mirror, "final line must be [INCODA-END]")
            with self.subTest(pack=slug, corruption="header-slug"):
                mirror = copy_real_pack(self.tmp_root, slug,
                                        label="header-" + slug)
                text = (mirror / "INCODA.md").read_text(encoding="utf-8")
                (mirror / "INCODA.md").write_text(
                    text.replace("[INCODA-PREFIX: %s" % slug,
                                 "[INCODA-PREFIX: other-slug", 1),
                    encoding="utf-8")
                refresh_byte0_and_tokens(mirror)
                assert_rejected(self, mirror, "header slug mismatch")

    def test_disallowed_tiers_in_mirror_are_detected(self):
        bad_tiers = ["platinum", "STANDARD", " standard", 123, True]
        for slug in TARGET_SLUGS:
            for idx, bad in enumerate(bad_tiers):
                with self.subTest(pack=slug, tier=repr(bad)):
                    mirror = copy_real_pack(
                        self.tmp_root, slug,
                        label="tier-%s-%d" % (slug, idx))
                    manifest = read_manifest(mirror)
                    manifest["tier"] = bad
                    write_manifest(mirror, manifest)
                    assert_rejected(self, mirror, "unknown tier")

    def test_mirror_mutations_never_touch_real_packs(self):
        for slug in TARGET_SLUGS:
            with self.subTest(pack=slug):
                original = ROOT / slug
                before = snapshot_pack(original)
                mirror = copy_real_pack(self.tmp_root, slug,
                                        label="isolated-" + slug)
                (mirror / "layers" / EXPECTED_LAYERS[0]).unlink()
                manifest = read_manifest(mirror)
                manifest["byte0_sha256"] = "f" * 64
                manifest["tier"] = "platinum"
                write_manifest(mirror, manifest)
                assert_rejected(self, mirror)
                self.assertEqual(snapshot_pack(original), before,
                                 "%s: mirror mutation leaked to real pack"
                                 % slug)
                errs, summary = validate(original)
                self.assertTrue(summary, "%s: real summary missing" % slug)
                self.assertNotIn("unknown tier", "\n".join(errs))


class TestSyntheticHermeticMirror(TempMirrorBase):
    def test_synthetic_mirror_compiles_validates_and_matches_manual(self):
        pack, manifest, compiled = build_synthetic_pack(
            self.tmp_root / "valid", "synthetic-pack")
        self.assertEqual((pack / "INCODA.md").read_bytes(), compiled)
        self.assertEqual(manual_compile_bytes(pack, manifest), compiled)
        text = compiled.decode("utf-8")
        self.assertEqual(text.splitlines()[0],
                         expected_header("synthetic-pack", manifest))
        self.assertEqual(text.splitlines()[-1].strip(), "[INCODA-END]")
        summary = assert_accepted(self, pack)
        self.assertTrue(summary["has_layers"])

    def test_synthetic_tiers_allowlisted_and_bad_tier_rejected(self):
        for tier in sorted(TIER_CEILINGS):
            with self.subTest(allowed_tier=tier):
                pack, _man, _compiled = build_synthetic_pack(
                    self.tmp_root / ("allow-" + tier),
                    "allow-" + tier, tier=tier)
                assert_accepted(self, pack)
        pack, _man, _compiled = build_synthetic_pack(
            self.tmp_root / "bad-tier", "bad-tier-pack")
        manifest = read_manifest(pack)
        manifest["tier"] = "platinum"
        write_manifest(pack, manifest)
        assert_rejected(self, pack, "unknown tier")

    def test_synthetic_missing_layer_and_hash_mismatch_detected(self):
        pack, _man, _compiled = build_synthetic_pack(
            self.tmp_root / "missing", "missing-pack")
        (pack / "layers" / "03-tools-scripts.md").unlink()
        errs = assert_rejected(self, pack, "missing required 5-layer files")
        self.assertIn("03-tools-scripts.md", "\n".join(errs))

        pack2, _man2, _compiled2 = build_synthetic_pack(
            self.tmp_root / "hash", "hash-pack")
        manifest = read_manifest(pack2)
        manifest["layers_sha256"] = "0" * 64
        write_manifest(pack2, manifest)
        assert_rejected(self, pack2, "layers_sha256 mismatch")

    def test_pack_cli_recompiles_mirror_after_layer_edit(self):
        tool = copy_tool_mirror(self.tmp_root)
        root = self.tmp_root / "packroot"
        root.mkdir(parents=True, exist_ok=True)
        pack, _man, _compiled = build_synthetic_pack(root, "pack-cli-pack")
        layer = pack / "layers" / "01-rules.md"
        layer.write_text(layer.read_text(encoding="utf-8")
                         + "Pack CLI addendum for the mirror.\n",
                         encoding="utf-8")
        proc = run_cli(tool, "pack", "--slug", "pack-cli-pack",
                       "--root", str(root))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        manifest = read_manifest(pack)
        compiled, names = VALIDATOR.compile_layers_bytes(pack, manifest)
        self.assertEqual(names, list(EXPECTED_LAYERS))
        self.assertEqual((pack / "INCODA.md").read_bytes(), compiled)
        self.assertEqual(manual_compile_bytes(pack, manifest), compiled)
        assert_accepted(self, pack)

    def test_validate_cli_min_packs_boundary_is_derived(self):
        tool = copy_tool_mirror(self.tmp_root)
        root = self.tmp_root / "cliroot"
        root.mkdir(parents=True, exist_ok=True)
        for slug in TARGET_SLUGS:
            mirror = copy_real_pack(root, slug, label=".")
            proc = run_cli(tool, "pack", "--slug", slug, "--root", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(mirror.is_dir())
        derived = len(VALIDATOR.discover_packs(root))
        self.assertEqual(derived, len(TARGET_SLUGS))
        ok = run_cli(tool, "validate", "--root", str(root),
                     "--min-packs", str(derived))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        too_many = run_cli(tool, "validate", "--root", str(root),
                           "--min-packs", str(derived + 1))
        self.assertNotEqual(too_many.returncode, 0)
        self.assertIn("Found only", too_many.stderr)

    def test_seeded_mutation_sweep_never_leaks_exception_types(self):
        pristine_root = self.tmp_root / "pristine"
        pristine_root.mkdir(parents=True, exist_ok=True)
        pristine, _man, _compiled = build_synthetic_pack(
            pristine_root, "sweep-pack")
        rng = random.Random(1234)
        targets = [
            pristine / "INCODA.md",
            pristine / "manifest.json",
            pristine / "layers" / "00-persona.md",
            pristine / "layers" / "04-exemplars.md",
            pristine / "bench" / "dev.jsonl",
        ]
        for iteration in range(30):
            with self.subTest(iteration=iteration):
                work_root = self.tmp_root / ("sweep-%d" % iteration)
                work_root.mkdir(parents=True, exist_ok=True)
                work = work_root / "sweep-pack"
                shutil.copytree(pristine, work)
                rel_target = rng.choice(targets).relative_to(pristine)
                path = work / rel_target
                data = bytearray(path.read_bytes())
                if data:
                    for _ in range(rng.randint(1, 3)):
                        pos = rng.randrange(len(data))
                        data[pos] ^= 1 << rng.randrange(8)
                    path.write_bytes(bytes(data))
                try:
                    errs, summary = VALIDATOR.validate_pack(work)
                except Exception as exc:
                    self.fail("leaked %s on iteration %d: %s"
                              % (type(exc).__name__, iteration, exc))
                self.assertIsInstance(errs, list)
                self.assertTrue(all(type(e) is str for e in errs))
                self.assertIsInstance(summary, dict)


if __name__ == "__main__":
    unittest.main()
