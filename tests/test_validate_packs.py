"""Unittest suite for incodafab pack validation.

Self-contained: standard library only, no pytest, no imports from
other test files.  Definitions mirror tools/incodafab.py verbatim:

- Tier allowlist is TIER_CEILINGS keys: micro, standard, full.
  Effective tier defaults to micro for schema mogos.incoda/1 and
  to full otherwise when the manifest tier field is absent
  (validate_pack tier resolution in the tool).
- byte0_sha256 is SHA-256 hexdigest of the raw INCODA.md bytes
  (sha256_bytes(raw_bytes) in the tool).
- 5-layer check applies when a layers/ directory exists
  (the tool only enforces REQUIRED_5_LAYERS in that case); the
  three packs named for monolithic upgrade are asserted
  unconditionally in a dedicated test.
- Pack discovery mirrors discover_packs: top level dirs, skipping
  SKIP_DIRS and dot dirs, here restricted to dirs with
  manifest.json as the objective requires.
"""

import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"

SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
REQUIRED_5_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)
NAMED_UPGRADED_PACKS = (
    "agent-tool-recovery",
    "frontier-audit-mdl",
    "libssloc-telemetry-audit",
)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def est_tokens(text):
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def effective_tier(manifest):
    return str(
        manifest.get("tier")
        or ("micro" if manifest.get("schema") == "mogos.incoda/1" else "full")
    )


def discover_manifest_packs(root):
    packs = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "manifest.json").exists():
            packs.append(child)
    return packs


def compile_layers_bytes_text(slug, version, tier, layer_texts):
    """Replicate compile_layers_bytes from tools/incodafab.py."""
    parts = [
        f"[INCODA-PREFIX: {slug} | v{version} | tier={tier} | "
        "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
    ]
    for name in sorted(layer_texts):
        txt = unicodedata.normalize(
            "NFC", layer_texts[name].replace("\r\n", "\n")
        ).strip()
        parts.append(f"\n<!-- LAYER: {name} -->\n{txt}")
    parts.append("\n[INCODA-END]")
    return ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")


def build_valid_mirror(tmp_root):
    """Create tools/incodafab.py copy plus one valid fixture pack."""
    slug = "fixture-pack"
    version = "1.0.0"
    tier = "standard"
    layer_texts = {
        "00-persona.md": "Fixture persona text for deterministic validation packs.",
        "01-rules.md": "Fixture rules text: keep validation deterministic and small.",
        "02-skills.md": "Fixture skills text: build mirrors in temporary trees only.",
        "03-tools-scripts.md": "Fixture tools text: run the validator as a subprocess.",
        "04-exemplars.md": "Fixture exemplars text: a minimal valid pack passes cleanly.",
    }
    compiled = compile_layers_bytes_text(slug, version, tier, layer_texts)
    pack = tmp_root / slug
    (pack / "layers").mkdir(parents=True)
    (pack / "bench").mkdir(parents=True)
    for name, txt in layer_texts.items():
        (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")
    (pack / "INCODA.md").write_bytes(compiled)
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Fixture Pack",
        "version": version,
        "tier": tier,
        "token_budget": TIER_CEILINGS[tier],
        "actual_tokens_est": est_tokens(compiled.decode("utf-8")),
        "byte0_sha256": sha256_bytes(compiled),
        "layers_sha256": sha256_bytes(compiled),
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    dev_tasks = [
        {
            "id": "fixture-dev-01",
            "prompt": "Write a small python function that adds two integers.",
            "oracle_kind": "python_exec",
        },
        {
            "id": "fixture-dev-02",
            "prompt": "Write a small python function that multiplies two integers.",
            "oracle_kind": "python_exec",
        },
    ]
    unseen_tasks = [
        {
            "id": "fixture-unseen-01",
            "prompt": "Implement a python helper that reverses a short string.",
            "oracle_kind": "python_exec",
        },
        {
            "id": "fixture-unseen-02",
            "prompt": "Implement a python helper that counts vowels in a word.",
            "oracle_kind": "python_exec",
        },
    ]
    (pack / "bench" / "dev.jsonl").write_text(
        "".join(json.dumps(t) + "\n" for t in dev_tasks), encoding="utf-8"
    )
    (pack / "bench" / "unseen.jsonl").write_text(
        "".join(json.dumps(t) + "\n" for t in unseen_tasks), encoding="utf-8"
    )
    tools_dir = tmp_root / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(TOOL, tools_dir / "incodafab.py")
    return pack


def run_mirror_validate(tmp_root):
    tool = tmp_root / "tools" / "incodafab.py"
    return subprocess.run(
        [sys.executable, str(tool), "validate", "--min-packs", "1"],
        cwd=str(tmp_root),
        capture_output=True,
        text=True,
        timeout=60,
    )


class TestRealPacks(unittest.TestCase):
    def setUp(self):
        self.packs = discover_manifest_packs(ROOT)

    def test_tool_exists_and_discovery_finds_at_least_27_packs(self):
        self.assertTrue(TOOL.is_file(), f"missing tool: {TOOL}")
        slugs = [p.name for p in self.packs]
        self.assertGreaterEqual(
            len(self.packs), 27, f"expected at least 27 packs, found: {slugs}"
        )

    def test_every_pack_five_layers_when_layers_dir_present(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                if (pack / "layers").is_dir():
                    for name in REQUIRED_5_LAYERS:
                        self.assertTrue(
                            (pack / "layers" / name).is_file(),
                            f"{pack.name}: missing layers/{name}",
                        )

    def test_named_upgraded_packs_have_five_layers(self):
        for slug in NAMED_UPGRADED_PACKS:
            with self.subTest(pack=slug):
                pack = ROOT / slug
                self.assertTrue((pack / "manifest.json").is_file(), slug)
                for name in REQUIRED_5_LAYERS:
                    self.assertTrue(
                        (pack / "layers" / name).is_file(),
                        f"{slug}: missing layers/{name}",
                    )

    def test_every_pack_header_and_footer(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                incoda = pack / "INCODA.md"
                self.assertTrue(incoda.is_file(), f"{pack.name}: missing INCODA.md")
                if not incoda.is_file():
                    continue
                text = incoda.read_bytes().decode("utf-8", errors="strict")
                lines = text.splitlines()
                self.assertTrue(lines, f"{pack.name}: INCODA.md is empty")
                if lines:
                    self.assertTrue(
                        lines[0].startswith("[INCODA-PREFIX:"),
                        f"{pack.name}: line 1 is {lines[0][:80]!r}",
                    )
                    self.assertEqual(
                        lines[-1].strip(),
                        "[INCODA-END]",
                        f"{pack.name}: final line is {lines[-1][:80]!r}",
                    )

    def test_every_pack_tier_is_allowlisted(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                manifest = json.loads(
                    (pack / "manifest.json").read_text(encoding="utf-8")
                )
                if manifest.get("tier") is not None:
                    self.assertIn(
                        manifest["tier"],
                        TIER_CEILINGS,
                        f"{pack.name}: tier {manifest['tier']!r} not allowlisted",
                    )
                self.assertIn(
                    effective_tier(manifest),
                    TIER_CEILINGS,
                    f"{pack.name}: effective tier not allowlisted",
                )

    def test_every_pack_byte0_sha256_matches_actual_bytes(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                incoda = pack / "INCODA.md"
                self.assertTrue(incoda.is_file(), f"{pack.name}: missing INCODA.md")
                if not incoda.is_file():
                    continue
                manifest = json.loads(
                    (pack / "manifest.json").read_text(encoding="utf-8")
                )
                actual = sha256_bytes(incoda.read_bytes())
                self.assertEqual(
                    manifest.get("byte0_sha256"),
                    actual,
                    f"{pack.name}: byte0_sha256 mismatch",
                )

    def test_every_pack_bench_files_exist(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                self.assertTrue(
                    (pack / "bench" / "dev.jsonl").is_file(),
                    f"{pack.name}: missing bench/dev.jsonl",
                )
                self.assertTrue(
                    (pack / "bench" / "unseen.jsonl").is_file(),
                    f"{pack.name}: missing bench/unseen.jsonl",
                )


class TestHermeticMirrorValidation(unittest.TestCase):
    def _run_mutated(self, mutate):
        with tempfile.TemporaryDirectory(prefix="incoda_mirror_") as td:
            tmp_root = pathlib.Path(td)
            pack = build_valid_mirror(tmp_root)
            mutate(pack)
            return run_mirror_validate(tmp_root)

    def test_valid_mirror_passes(self):
        result = self._run_mutated(lambda pack: None)
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertIn("VALIDATED", result.stdout)

    def test_bad_tier_compact_detected(self):
        def mutate(pack):
            man_p = pack / "manifest.json"
            man = json.loads(man_p.read_text(encoding="utf-8"))
            man["tier"] = "compact"
            man_p.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")

        result = self._run_mutated(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("unknown tier 'compact'", combined)

    def test_missing_layer_detected(self):
        def mutate(pack):
            (pack / "layers" / "02-skills.md").unlink()

        result = self._run_mutated(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("missing required 5-layer files", combined)

    def test_bad_header_detected(self):
        def mutate(pack):
            incoda = pack / "INCODA.md"
            text = incoda.read_text(encoding="utf-8")
            text = text.replace("[INCODA-PREFIX:", "[INCODA-BAD:", 1)
            incoda.write_text(text, encoding="utf-8")

        result = self._run_mutated(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("line 1 must start with [INCODA-PREFIX:", combined)

    def test_bad_footer_detected(self):
        def mutate(pack):
            incoda = pack / "INCODA.md"
            text = incoda.read_text(encoding="utf-8")
            text = text.replace("[INCODA-END]", "[INCODA-STOP]")
            incoda.write_text(text, encoding="utf-8")

        result = self._run_mutated(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("final line must be [INCODA-END]", combined)

    def test_corrupt_sha_detected(self):
        def mutate(pack):
            man_p = pack / "manifest.json"
            man = json.loads(man_p.read_text(encoding="utf-8"))
            man["byte0_sha256"] = "0" * 64
            man_p.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")

        result = self._run_mutated(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("byte0_sha256 mismatch", combined)

    def test_missing_bench_file_detected(self):
        def mutate(pack):
            (pack / "bench" / "unseen.jsonl").unlink()

        result = self._run_mutated(mutate)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, combined)
        self.assertIn("missing bench/unseen.jsonl", combined)


class TestGlobalValidateSubprocess(unittest.TestCase):
    def test_incoda_fab_validate_exits_zero_on_integrated_tree(self):
        result = subprocess.run(
            [sys.executable, str(TOOL), "validate"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        combined = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, combined)
        self.assertIn("VALIDATED", result.stdout)


if __name__ == "__main__":
    unittest.main()
