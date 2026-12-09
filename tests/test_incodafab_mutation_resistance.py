"""Subprocess mutation-resistance tests for tools/incodafab.py validate.

Self-contained stdlib unittest suite. Each test builds minimal hermetic
fixture pack trees in a TemporaryDirectory (never the real repo) and
invokes the real validator via subprocess:

    python3 tools/incodafab.py validate --root <temp-tree> --min-packs 1

Catalog decision (from inspecting cmd_validate): CATALOG.json sync is
NOT required for these fixtures. Without --check-catalog or
--fix-hashes the validator simply writes CATALOG.json into --root
when it is absent (here: the temp tree) and ignores a stale one.
So no fixture CATALOG.json is built and neither flag is passed.

Mutants proven killed (clean fixture passes first, mutated fixture
exits nonzero with the exact expected error substring):

- missing manifest slug field (slug key deleted from manifest.json)
- duplicate slug across two packs (second pack claims first slug)
- missing layer file (each of the five layers in turn)
- oversized layer content beyond the tier ceiling (tier=micro,
  correctly recompiled and hashed, so only the tier budget fires)
- tier ceiling boundary pair: exactly at the micro ceiling passes,
  ceiling plus one token fails (kills a ">=" flip of the check)

Extra control: a missing manifest.json file is excluded by
discover_packs, so with --min-packs 1 the run fails on pack count.
"""

import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"

TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
REQUIRED_5_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)
BASE_LAYER_TEXTS = {
    "00-persona.md": "Fixture persona text for deterministic validation packs.",
    "01-rules.md": "Fixture rules text: keep validation deterministic and small.",
    "02-skills.md": "Fixture skills text: build mirrors in temporary trees only.",
    "03-tools-scripts.md": "Fixture tools text: run the real validator as a subprocess.",
    "04-exemplars.md": "Fixture exemplars text: a minimal valid pack passes cleanly.",
}


def load_tool_module():
    spec = importlib.util.spec_from_file_location("incodafab_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


INCODA = load_tool_module()


def read_manifest(pack):
    return json.loads((pack / "manifest.json").read_text(encoding="utf-8"))


def write_manifest(pack, manifest):
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def build_pack(tmp_root, slug="fixture-pack", tier="standard", target_len=None):
    """Build one valid fixture pack under tmp_root. Returns pack dir.

    target_len, when given, pads the last layer so the compiled
    INCODA.md is exactly target_len bytes (tier-ceiling boundary).
    """
    version = "1.0.0"
    pack = pathlib.Path(tmp_root) / slug
    (pack / "layers").mkdir(parents=True)
    (pack / "bench").mkdir(parents=True)
    layer_texts = dict(BASE_LAYER_TEXTS)
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Fixture Pack",
        "version": version,
        "tier": tier,
        "token_budget": TIER_CEILINGS[tier],
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
        "oracle_kind": "python_exec",
    }

    def write_layers(texts):
        for name, txt in texts.items():
            (pack / "layers" / name).write_text(txt + "\n", encoding="utf-8")

    write_layers(layer_texts)
    compiled, _names = INCODA.compile_layers_bytes(pack, manifest)
    if target_len is not None:
        filler_len = target_len - len(compiled)
        if filler_len <= 0:
            raise ValueError("target_len must exceed the unpadded compiled length")
        # The "\n" separator inside the layer contributes one byte.
        layer_texts["04-exemplars.md"] = (
            BASE_LAYER_TEXTS["04-exemplars.md"] + "\n" + ("x" * (filler_len - 1))
        )
        write_layers(layer_texts)
        compiled, _names = INCODA.compile_layers_bytes(pack, manifest)
        if len(compiled) != target_len:
            raise AssertionError(
                f"padding miss: compiled {len(compiled)} bytes, want {target_len}"
            )
    (pack / "INCODA.md").write_bytes(compiled)
    manifest["byte0_sha256"] = INCODA.sha256_bytes(compiled)
    manifest["layers_sha256"] = INCODA.sha256_bytes(compiled)
    manifest["actual_tokens_est"] = INCODA.est_tokens(compiled.decode("utf-8"))
    write_manifest(pack, manifest)
    # Independent hashlib check on the fixture hashes (not tool helper).
    if manifest["byte0_sha256"] != hashlib.sha256(compiled).hexdigest():
        raise AssertionError("fixture byte0_sha256 mismatch")
    dev_tasks = [
        {
            "id": f"{slug}-dev-01",
            "prompt": "Write a small python function that adds two integers.",
            "oracle_kind": "python_exec",
        },
        {
            "id": f"{slug}-dev-02",
            "prompt": "Write a small python function that multiplies two integers.",
            "oracle_kind": "python_exec",
        },
    ]
    unseen_tasks = [
        {
            "id": f"{slug}-unseen-01",
            "prompt": "Implement a python helper that reverses a short string.",
            "oracle_kind": "python_exec",
        },
        {
            "id": f"{slug}-unseen-02",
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
    return pack


class MutationResistanceBase(unittest.TestCase):
    def run_validate(self, tmp_root):
        return subprocess.run(
            [
                sys.executable,
                str(TOOL),
                "validate",
                "--root",
                str(tmp_root),
                "--min-packs",
                "1",
            ],
            cwd=str(tmp_root),
            capture_output=True,
            text=True,
            timeout=60,
        )

    def assert_clean(self, tmp_root, pack_count=1):
        proc = self.run_validate(tmp_root)
        combined = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, combined)
        self.assertIn(
            f"VALIDATED {pack_count} Incoda packs cleanly "
            f"({pack_count} 5-layer compiled, 0 errors, all <= 15000 tok)",
            proc.stdout,
        )
        # Validator wrote CATALOG.json only inside the temp tree.
        self.assertTrue((pathlib.Path(tmp_root) / "CATALOG.json").is_file())
        return proc

    def assert_killed(self, tmp_root, *expected_substrings):
        proc = self.run_validate(tmp_root)
        combined = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 1, combined)
        for needle in expected_substrings:
            self.assertIn(needle, combined)
        return combined


class TestCleanFixture(MutationResistanceBase):
    def test_clean_minimal_fixture_passes_subprocess_validate(self):
        with tempfile.TemporaryDirectory(prefix="incoda_clean_") as td:
            pack = build_pack(pathlib.Path(td))
            raw = (pack / "INCODA.md").read_bytes()
            # Exact hand-computed header, footer, and hash.
            text = raw.decode("utf-8")
            lines = text.splitlines()
            self.assertEqual(
                lines[0],
                "[INCODA-PREFIX: fixture-pack | v1.0.0 | tier=standard | "
                "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]",
            )
            self.assertEqual(lines[-1], "[INCODA-END]")
            self.assertEqual(
                read_manifest(pack)["byte0_sha256"],
                hashlib.sha256(raw).hexdigest(),
            )
            self.assert_clean(td, pack_count=1)
            # Real repo untouched: no fixture pack leaked into ROOT.
            self.assertFalse((ROOT / "fixture-pack").exists())


class TestMissingManifestSlug(MutationResistanceBase):
    def test_missing_manifest_slug_field_is_killed(self):
        with tempfile.TemporaryDirectory(prefix="incoda_noslug_") as td:
            pack = build_pack(pathlib.Path(td))
            self.assert_clean(td, pack_count=1)
            manifest = read_manifest(pack)
            del manifest["slug"]
            write_manifest(pack, manifest)
            self.assertNotIn("slug", read_manifest(pack))
            self.assert_killed(
                td, "manifest slug 'None' != dir 'fixture-pack'"
            )

    def test_missing_manifest_file_is_killed_via_pack_count(self):
        # discover_packs only counts manifest-bearing dirs, so deleting
        # the only manifest drops the count below --min-packs 1.
        with tempfile.TemporaryDirectory(prefix="incoda_noman_") as td:
            pack = build_pack(pathlib.Path(td))
            self.assert_clean(td, pack_count=1)
            (pack / "manifest.json").unlink()
            self.assert_killed(td, "Found only 0 Incoda packs (< min 1)")


class TestDuplicateSlug(MutationResistanceBase):
    def test_duplicate_slug_across_two_packs_is_killed(self):
        with tempfile.TemporaryDirectory(prefix="incoda_dup_") as td:
            build_pack(pathlib.Path(td), slug="fixture-pack")
            second = build_pack(pathlib.Path(td), slug="second-pack")
            # Control: both distinct packs together pass cleanly.
            self.assert_clean(td, pack_count=2)
            # Mutant: second pack now claims the first pack's slug.
            manifest = read_manifest(second)
            self.assertEqual(manifest["slug"], "second-pack")
            manifest["slug"] = "fixture-pack"
            write_manifest(second, manifest)
            combined = self.assert_killed(
                td, "manifest slug 'fixture-pack' != dir 'second-pack'"
            )
            # The first pack is itself still valid: exactly one FAIL line.
            self.assertEqual(combined.count("FAIL:"), 1, combined)


class TestMissingLayerFile(MutationResistanceBase):
    def test_missing_layer_file_is_killed_for_each_layer(self):
        for name in REQUIRED_5_LAYERS:
            with self.subTest(removed_layer=name):
                with tempfile.TemporaryDirectory(prefix="incoda_nolayer_") as td:
                    pack = build_pack(pathlib.Path(td))
                    (pack / "layers" / name).unlink()
                    self.assertFalse((pack / "layers" / name).exists())
                    self.assert_killed(
                        td,
                        "missing required 5-layer files",
                        name,
                    )


class TestOversizedLayerBeyondTierCeiling(MutationResistanceBase):
    def test_oversized_layer_beyond_micro_tier_ceiling_is_killed(self):
        # Micro ceiling is 2500 tokens. Target 10004 compiled bytes:
        # est_tokens = (10004 + 3) // 4 = 2501 > 2500, well under the
        # 15000 global ceiling, so only the tier-budget check fires.
        with tempfile.TemporaryDirectory(prefix="incoda_big_") as td:
            pack = build_pack(pathlib.Path(td), tier="micro")
            raw = (pack / "INCODA.md").read_bytes()
            self.assertLessEqual(INCODA.est_tokens(raw.decode("utf-8")), 2500)
            self.assert_clean(td, pack_count=1)
            # Inflate one layer (the oversized mutant), then recompile
            # and re-hash correctly so no other check can fire first.
            manifest = read_manifest(pack)
            target_len = TIER_CEILINGS["micro"] * 4 + 4
            filler_len = target_len - len(raw)
            self.assertGreater(filler_len, 0)
            layer_path = pack / "layers" / "04-exemplars.md"
            layer_path.write_text(
                BASE_LAYER_TEXTS["04-exemplars.md"] + "\n" + ("x" * (filler_len - 1)) + "\n",
                encoding="utf-8",
            )
            compiled, _names = INCODA.compile_layers_bytes(pack, manifest)
            self.assertEqual(len(compiled), target_len)
            self.assertEqual(INCODA.est_tokens(compiled.decode("utf-8")), 2501)
            (pack / "INCODA.md").write_bytes(compiled)
            manifest["byte0_sha256"] = hashlib.sha256(compiled).hexdigest()
            manifest["layers_sha256"] = hashlib.sha256(compiled).hexdigest()
            manifest["actual_tokens_est"] = 2501
            write_manifest(pack, manifest)
            combined = self.assert_killed(
                td, "exceeds micro budget (2501 > 2500)"
            )
            # Single-fault isolation: global ceiling must not fire at 2501.
            self.assertNotIn("exceeds global token ceiling", combined)

    def test_exactly_at_micro_tier_ceiling_passes_boundary(self):
        # Boundary pair killer for a ">=" flip: exactly 2500 tokens
        # (10000 bytes: (10000 + 3) // 4 == 2500) must pass cleanly,
        # one token over (tested above) must fail.
        with tempfile.TemporaryDirectory(prefix="incoda_edge_") as td:
            pack = build_pack(
                pathlib.Path(td),
                tier="micro",
                target_len=TIER_CEILINGS["micro"] * 4,
            )
            raw = (pack / "INCODA.md").read_bytes()
            self.assertEqual(len(raw), TIER_CEILINGS["micro"] * 4)
            self.assertEqual(INCODA.est_tokens(raw.decode("utf-8")), 2500)
            self.assertEqual(read_manifest(pack)["actual_tokens_est"], 2500)
            self.assert_clean(td, pack_count=1)


if __name__ == "__main__":
    unittest.main()
