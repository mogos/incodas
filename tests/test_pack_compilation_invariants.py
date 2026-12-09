"""5-layer pack compilation invariant tests for mogos.incoda/2.1.

Hermetic synthetic packs are built in temporary trees and checked with
the real validator logic imported from tools/incodafab.py
(compile_layers_bytes, validate_pack, discover_packs, est_tokens,
TIER_CEILINGS, TOKEN_CEILING, REQUIRED_5_LAYERS). A read-only live scan
derives the pack count dynamically from discover_packs on the repo
root; no live count is hardcoded anywhere in this file.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import tempfile
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"

_spec = importlib.util.spec_from_file_location("incodafab_under_test", TOOL)
assert _spec is not None and _spec.loader is not None
fab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fab)

EM_DASH = chr(0x2014)
EXPECTED_TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
EXPECTED_GLOBAL_CEILING = 15000
EXPECTED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)

BASE_LAYER_TEXTS = {
    "00-persona.md": "Synthetic persona: deterministic fixture pack for compilation checks.",
    "01-rules.md": "Synthetic rules: keep fixtures hermetic and byte deterministic.",
    "02-skills.md": "Synthetic skills: build packs in temporary trees only.",
    "03-tools-scripts.md": "Synthetic tools: run the real validator logic directly.",
    "04-exemplars.md": "Synthetic exemplars: a minimal valid pack validates cleanly.",
}

BENCH_TASKS = {
    "dev": [
        {"id": "synth-dev-01", "prompt": "Add two integers in python helper.", "oracle_kind": "python_exec"},
        {"id": "synth-dev-02", "prompt": "Multiply two integers in python helper.", "oracle_kind": "python_exec"},
    ],
    "unseen": [
        {"id": "synth-unseen-01", "prompt": "Reverse a short string helper task.", "oracle_kind": "python_exec"},
        {"id": "synth-unseen-02", "prompt": "Count vowels in a word helper task.", "oracle_kind": "python_exec"},
    ],
}


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_pack(
    root: pathlib.Path,
    slug: str = "synthetic-pack",
    tier: str = "micro",
    layer_overrides: dict | None = None,
    drop_layers: tuple = (),
    extra_layers: dict | None = None,
    padding_bytes: int = 0,
    token_budget=None,
    manifest_overrides: dict | None = None,
) -> pathlib.Path:
    """Build a hermetic pack whose INCODA.md is the real compilation."""
    pack_dir = root / slug
    layers_dir = pack_dir / "layers"
    bench_dir = pack_dir / "bench"
    layers_dir.mkdir(parents=True)
    bench_dir.mkdir(parents=True)

    texts = dict(BASE_LAYER_TEXTS)
    if layer_overrides:
        texts.update(layer_overrides)
    if extra_layers:
        texts.update(extra_layers)
    if padding_bytes:
        texts["02-skills.md"] = texts["02-skills.md"] + " padding" + ("x" * padding_bytes)
    for name in drop_layers:
        texts.pop(name, None)
    for name, txt in texts.items():
        (layers_dir / name).write_text(txt + "\n", encoding="utf-8")

    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Synthetic Fixture Pack",
        "version": "1.0.0",
        "tier": tier,
        "token_budget": EXPECTED_TIER_CEILINGS[tier] if token_budget is None else token_budget,
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }
    if manifest_overrides:
        manifest.update(manifest_overrides)

    compiled, _names = fab.compile_layers_bytes(pack_dir, manifest)
    manifest["byte0_sha256"] = sha256_hex(compiled)
    manifest["layers_sha256"] = sha256_hex(compiled)
    manifest["actual_tokens_est"] = fab.est_tokens(compiled.decode("utf-8"))
    # Recompile after hash fields exist (compiler only reads version/tier).
    compiled, _names = fab.compile_layers_bytes(pack_dir, manifest)
    manifest["byte0_sha256"] = sha256_hex(compiled)
    manifest["layers_sha256"] = sha256_hex(compiled)
    manifest["actual_tokens_est"] = fab.est_tokens(compiled.decode("utf-8"))

    (pack_dir / "INCODA.md").write_bytes(compiled)
    (pack_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    for split, tasks in BENCH_TASKS.items():
        (bench_dir / f"{split}.jsonl").write_text(
            "".join(json.dumps(t) + "\n" for t in tasks), encoding="utf-8"
        )
    return pack_dir


def validate(pack_dir: pathlib.Path):
    return fab.validate_pack(pack_dir)


class TestSyntheticCompilationInvariants(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="pack_invariants_")
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def test_layers_exist_in_order_and_incoda_is_real_compilation(self) -> None:
        pack = build_pack(self.root)
        layers_dir = pack / "layers"
        on_disk = sorted(p.name for p in layers_dir.glob("*.md") if p.is_file())
        self.assertEqual(tuple(on_disk), EXPECTED_LAYERS)
        self.assertEqual(tuple(fab.REQUIRED_5_LAYERS), EXPECTED_LAYERS)

        manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
        compiled, names = fab.compile_layers_bytes(pack, manifest)
        self.assertEqual(tuple(names), EXPECTED_LAYERS)
        self.assertEqual((pack / "INCODA.md").read_bytes(), compiled)

        text = compiled.decode("utf-8")
        positions = []
        for name in EXPECTED_LAYERS:
            marker = f"<!-- LAYER: {name} -->"
            self.assertEqual(text.count(marker), 1, marker)
            idx = text.index(marker)
            body = unicodedata.normalize(
                "NFC", (layers_dir / name).read_text(encoding="utf-8").replace("\r\n", "\n")
            ).strip()
            self.assertTrue(body)
            body_idx = text.index(body, idx)
            positions.append((idx, body_idx))
        for (m1, c1), (m2, _c2) in zip(positions, positions[1:]):
            self.assertLess(m1, m2)
            self.assertLess(c1, m2)
        self.assertTrue(text.startswith("[INCODA-PREFIX: synthetic-pack"))
        self.assertEqual(text.splitlines()[-1], "[INCODA-END]")

        errs, summary = validate(pack)
        self.assertEqual(errs, [], f"valid synthetic pack rejected: {errs}")
        self.assertEqual(summary.get("slug"), "synthetic-pack")
        self.assertTrue(summary.get("has_layers"))

    def test_manifest_parses_and_names_the_pack(self) -> None:
        pack = build_pack(self.root, slug="named-fixture")
        raw = (pack / "manifest.json").read_bytes()
        self.assertNotIn(EM_DASH.encode("utf-8"), raw)
        manifest = json.loads(raw.decode("utf-8"))
        self.assertIsInstance(manifest, dict)
        self.assertEqual(manifest["slug"], pack.name)
        self.assertEqual(manifest["slug"], "named-fixture")
        self.assertIn(manifest["schema"], ("mogos.incoda/1", "mogos.incoda/2", "mogos.incoda/2.1"))
        self.assertTrue(str(manifest.get("title") or "").strip())
        self.assertEqual(manifest["byte0_sha256"], sha256_hex((pack / "INCODA.md").read_bytes()))
        self.assertEqual(manifest["layers_sha256"], manifest["byte0_sha256"])
        self.assertEqual(
            manifest["actual_tokens_est"],
            fab.est_tokens((pack / "INCODA.md").read_text(encoding="utf-8")),
        )

    def test_wrong_manifest_slug_rejected(self) -> None:
        pack = build_pack(self.root, manifest_overrides={"slug": "someone-else"})
        errs, _summary = validate(pack)
        self.assertTrue(
            any("manifest slug" in e for e in errs),
            f"slug mismatch not rejected: {errs}",
        )

    def test_tier_ceilings_and_global_ceiling_constants(self) -> None:
        self.assertEqual(dict(fab.TIER_CEILINGS), EXPECTED_TIER_CEILINGS)
        self.assertEqual(fab.TOKEN_CEILING, EXPECTED_GLOBAL_CEILING)
        self.assertEqual(
            EXPECTED_TIER_CEILINGS["full"], EXPECTED_GLOBAL_CEILING
        )

    def test_tier_ceiling_enforced_by_real_validator(self) -> None:
        # Body sized above micro (2500) but below standard/full caps.
        micro_root = self.root / "micro-case"
        micro_root.mkdir()
        micro_pack = build_pack(micro_root, slug="sized-pack", tier="micro", padding_bytes=12000)
        micro_text = (micro_pack / "INCODA.md").read_text(encoding="utf-8")
        micro_tok = fab.est_tokens(micro_text)
        self.assertGreater(micro_tok, EXPECTED_TIER_CEILINGS["micro"])
        self.assertLessEqual(micro_tok, EXPECTED_TIER_CEILINGS["standard"])
        errs, _s = validate(micro_pack)
        self.assertTrue(
            any("exceeds micro budget" in e for e in errs),
            f"micro ceiling not enforced: {errs}",
        )

        full_root = self.root / "full-case"
        full_root.mkdir()
        full_pack = build_pack(full_root, slug="sized-pack", tier="full", padding_bytes=12000)
        errs_full, _sf = validate(full_pack)
        self.assertEqual(errs_full, [], f"same body must pass at full tier: {errs_full}")

        # Body above standard (8000) but below full/global: standard
        # rejected, full accepted.
        std_root = self.root / "std-case"
        std_root.mkdir()
        std_pack = build_pack(std_root, slug="sized-pack", tier="standard", padding_bytes=36000)
        std_tok = fab.est_tokens((std_pack / "INCODA.md").read_text(encoding="utf-8"))
        self.assertGreater(std_tok, EXPECTED_TIER_CEILINGS["standard"])
        self.assertLessEqual(std_tok, EXPECTED_GLOBAL_CEILING)
        errs_std, _ss = validate(std_pack)
        self.assertTrue(
            any("exceeds standard budget" in e for e in errs_std),
            f"standard ceiling not enforced: {errs_std}",
        )

    def test_declared_token_budget_above_tier_ceiling_rejected(self) -> None:
        pack = build_pack(
            self.root, tier="micro", token_budget=EXPECTED_GLOBAL_CEILING
        )
        errs, _s = validate(pack)
        self.assertTrue(
            any("exceeds tier 'micro' ceiling" in e for e in errs),
            f"oversized declared budget not rejected: {errs}",
        )

    def test_global_ceiling_enforced_above_full(self) -> None:
        pack = build_pack(self.root, tier="full", padding_bytes=70000)
        tok = fab.est_tokens((pack / "INCODA.md").read_text(encoding="utf-8"))
        self.assertGreater(tok, EXPECTED_GLOBAL_CEILING)
        errs, _s = validate(pack)
        self.assertTrue(
            any("global token ceiling" in e or "exceeds full budget" in e for e in errs),
            f"global ceiling not enforced: {errs}",
        )

    def test_missing_layer_rejected_even_when_incoda_matches_layers(self) -> None:
        pack = build_pack(self.root, drop_layers=("02-skills.md",))
        # INCODA.md is the faithful compilation of the 4 remaining
        # layers, so only the missing-layer invariant can reject it.
        manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
        compiled, names = fab.compile_layers_bytes(pack, manifest)
        self.assertEqual((pack / "INCODA.md").read_bytes(), compiled)
        self.assertNotIn("02-skills.md", names)
        errs, _s = validate(pack)
        self.assertTrue(
            any("missing required 5-layer" in e for e in errs),
            f"missing layer silently accepted: {errs}",
        )

    def test_orphan_extra_layer_rejected(self) -> None:
        pack = build_pack(
            self.root,
            extra_layers={"05-orphan.md": "Orphan layer text never in the required five."},
        )
        manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
        compiled, names = fab.compile_layers_bytes(pack, manifest)
        self.assertEqual((pack / "INCODA.md").read_bytes(), compiled)
        self.assertIn("05-orphan.md", names)
        errs, _s = validate(pack)
        self.assertTrue(
            any("unexpected extra" in e for e in errs),
            f"orphan extra layer silently accepted: {errs}",
        )

    def test_manifestless_packlike_dir_not_discovered_and_rejected(self) -> None:
        valid = build_pack(self.root, slug="real-fixture")
        ghost = self.root / "ghost-pack"
        (ghost / "layers").mkdir(parents=True)
        (ghost / "INCODA.md").write_bytes((valid / "INCODA.md").read_bytes())
        for name, txt in BASE_LAYER_TEXTS.items():
            (ghost / "layers" / name).write_text(txt + "\n", encoding="utf-8")
        # Deliberately no manifest.json in ghost-pack.

        discovered = [p.name for p in fab.discover_packs(self.root)]
        self.assertIn("real-fixture", discovered)
        self.assertNotIn("ghost-pack", discovered)

        errs, summary = validate(ghost)
        self.assertEqual(summary, {})
        self.assertTrue(
            any("missing manifest.json" in e for e in errs),
            f"manifest-less pack-like dir silently accepted: {errs}",
        )

    def test_out_of_sync_incoda_rejected(self) -> None:
        pack = build_pack(self.root)
        incoda = pack / "INCODA.md"
        text = incoda.read_text(encoding="utf-8")
        tampered = text.replace(
            BASE_LAYER_TEXTS["01-rules.md"], "Tampered rules text diverging from layers."
        )
        self.assertNotEqual(tampered, text)
        incoda.write_text(tampered, encoding="utf-8")
        errs, _s = validate(pack)
        self.assertTrue(
            any("out of sync with layers" in e for e in errs),
            f"drift from layers not rejected: {errs}",
        )

    def test_emdash_and_host_path_in_layer_rejected(self) -> None:
        em_root = self.root / "em-case"
        em_root.mkdir()
        em_pack = build_pack(
            em_root,
            layer_overrides={"01-rules.md": f"Bad rule with em dash {EM_DASH} inside."},
        )
        errs_em, _se = validate(em_pack)
        self.assertTrue(
            any(EM_DASH in e or "em dash" in e for e in errs_em),
            f"em dash layer not rejected: {errs_em}",
        )

        host_root = self.root / "host-case"
        host_root.mkdir()
        host_pack = build_pack(
            host_root,
            layer_overrides={"01-rules.md": "Bad rule referencing /home/alice/secret/file."},
        )
        errs_host, _sh = validate(host_pack)
        self.assertTrue(
            any("leaked path" in e or "cache-busting" in e for e in errs_host),
            f"host path layer not rejected: {errs_host}",
        )

    def test_synthetic_pack_has_no_host_paths_or_emdash(self) -> None:
        pack = build_pack(self.root)
        for rel in ("INCODA.md", "manifest.json"):
            data = (pack / rel).read_bytes()
            self.assertNotIn(EM_DASH.encode("utf-8"), data, rel)
            self.assertNotIn(str(self.root).encode("utf-8"), data, rel)
            self.assertNotIn(b"/home/", data, rel)
            self.assertNotIn(b"/root/", data, rel)
        for layer in sorted((pack / "layers").glob("*.md")):
            data = layer.read_bytes()
            self.assertNotIn(EM_DASH.encode("utf-8"), data, layer.name)
            self.assertEqual(
                fab._find_host_specific_leaks(data.decode("utf-8"), [self.root]), [], layer.name
            )


class TestLivePackCompilationInvariants(unittest.TestCase):
    """Read-only scan: count derived dynamically, never hardcoded."""

    def test_live_packs_layers_compile_and_manifests(self) -> None:
        packs = fab.discover_packs(ROOT)
        self.assertTrue(packs, "dynamic discovery found no live packs")
        layered = 0
        for pack in packs:
            with self.subTest(pack=pack.name):
                manifest_path = pack / "manifest.json"
                self.assertTrue(manifest_path.is_file(), pack.name)
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                self.assertIsInstance(manifest, dict)
                self.assertEqual(manifest.get("slug"), pack.name)
                self.assertTrue((pack / "INCODA.md").is_file(), pack.name)
                manifest_bytes = manifest_path.read_bytes()
                self.assertNotIn(EM_DASH.encode("utf-8"), manifest_bytes, pack.name)
                incoda_bytes = (pack / "INCODA.md").read_bytes()
                self.assertNotIn(EM_DASH.encode("utf-8"), incoda_bytes, pack.name)
                self.assertNotIn(str(ROOT).encode("utf-8") + b"/", incoda_bytes, pack.name)
                if (pack / "layers").is_dir():
                    layered += 1
                    on_disk = sorted(
                        p.name for p in (pack / "layers").glob("*.md") if p.is_file()
                    )
                    self.assertEqual(tuple(on_disk), EXPECTED_LAYERS, pack.name)
                    compiled, names = fab.compile_layers_bytes(pack, manifest)
                    self.assertEqual(tuple(names), EXPECTED_LAYERS, pack.name)
                    self.assertEqual(
                        incoda_bytes, compiled, f"{pack.name}: INCODA.md != layers compilation"
                    )
                # Tier ceilings hold for every live pack.
                tok = fab.est_tokens(incoda_bytes.decode("utf-8"))
                self.assertLessEqual(tok, fab.TOKEN_CEILING, pack.name)
        self.assertGreater(layered, 0, "no live pack carries layers/")

    def test_live_packs_pass_real_validator_readonly(self) -> None:
        packs = fab.discover_packs(ROOT)
        self.assertTrue(packs, "dynamic discovery found no live packs")
        for pack in packs:
            with self.subTest(pack=pack.name):
                errs, summary = validate_pack_live(pack)
                self.assertEqual(errs, [], f"{pack.name} failed live validation")
                self.assertEqual(summary.get("slug"), pack.name)


def validate_pack_live(pack_dir: pathlib.Path):
    # Read-only: fix_hashes defaults to False, so no file is written.
    return fab.validate_pack(pack_dir, fix_hashes=False)


if __name__ == "__main__":
    unittest.main()
