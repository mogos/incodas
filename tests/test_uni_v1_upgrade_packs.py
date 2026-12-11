"""Regression suite for the Uni v1 upgrade of the 4 core packs.

Covers unistruct-starscript, rust-compiler-hardening,
c17-freestanding-diet, elite-swe-systems-architect: minor version
bumps, the new laws from the upgrade brief, catalog sync, and zero
em dashes (checked via chr(0x2014), never a literal byte).
"""

import hashlib
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
EM = chr(0x2014)

VERSIONS = {
    "unistruct-starscript": "2.1.0",
    "rust-compiler-hardening": "2.2.0",
    "c17-freestanding-diet": "2.2.0",
    "elite-swe-systems-architect": "1.2.0",
}

UNI_TOKENS = [
    "SSC7010", "SSC7005", "SSC7007", "SSC7101", "SSC7211", "SSC1103",
    "SSC4009", "SSC4010", "SSC4348", "SSC3001", "SSC3003",
    ".unicache/", "unispace", "Uniland", "Unizero", "unikv", "unibus",
    "unidb", "uni_val", "uni_ctx", "#[...]", "trait", "uses",
    "type once", "machine", "soa", "where", "<<bitstring>>",
    "< 1,500 LOC", "0 new global hard keywords",
    "1:2 Verification", "UNI_FEEDBACK=0 STARC_FEEDBACK=0 unic check",
    "om check", "SAFE=`0`", "BROKEN=`2`",
]

RUST_TOKENS = [
    "NS-05", "D20", "uni_app_steps", "worst_case",
    "fast unbranched loop", "step-by-step metered fallback",
    "insufficient", "early-exit", "uni_direct_",
    "uni_text_cell", "uni_byval_tag_view", ".tag == K",
    "UniHir", "assert_equiv", "crates/uni-hir/src/interp.rs",
    "cargo:rustc-env", "kache", "forge", "sccache",
]

C17_TOKENS = [
    "uni_direct_", "open_memstream", "nm", "400 KB", "ASan/UBSan",
]

ELITE_TOKENS = [
    "more than 3 times", "write-first", "ATOMIC CHECKPOINT",
    "git push", "credential-jailed", "host lander", "lane branch",
]

REQUIRED = {
    "unistruct-starscript": UNI_TOKENS,
    "rust-compiler-hardening": RUST_TOKENS,
    "c17-freestanding-diet": C17_TOKENS,
    "elite-swe-systems-architect": ELITE_TOKENS,
}


def pack_text(slug):
    base = ROOT / slug
    parts = []
    for name in ("00-persona.md", "01-rules.md", "02-skills.md",
                 "03-tools-scripts.md", "04-exemplars.md"):
        parts.append((base / "layers" / name).read_text(encoding="utf-8"))
    parts.append((base / "INCODA.md").read_text(encoding="utf-8"))
    return "\n".join(parts)


class TestUniV1UpgradePacks(unittest.TestCase):
    def test_versions_bumped_in_manifest_and_catalog(self):
        catalog = json.loads((ROOT / "CATALOG.json").read_text(encoding="utf-8"))
        by_slug = {p["slug"]: p for p in catalog["packs"]}
        for slug, version in VERSIONS.items():
            with self.subTest(pack=slug):
                manifest = json.loads(
                    (ROOT / slug / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["version"], version)
                self.assertEqual(by_slug[slug]["version"], version)
                sha = hashlib.sha256(
                    (ROOT / slug / "INCODA.md").read_bytes()).hexdigest()
                self.assertEqual(manifest["byte0_sha256"], sha)
                self.assertEqual(by_slug[slug]["byte0_sha256"], sha)

    def test_required_laws_present(self):
        for slug, tokens in REQUIRED.items():
            text = pack_text(slug)
            for token in tokens:
                with self.subTest(pack=slug, token=token):
                    self.assertIn(token, text)

    def test_no_legacy_spellings_in_uni_pack(self):
        text = pack_text("unistruct-starscript")
        self.assertNotIn("ss_", text)
        self.assertNotIn("starscript_", text.lower().replace(
            "starscript (", "x(").replace("starscript)", "x)"))
        self.assertNotIn(".uni-cache", text)
        self.assertNotIn("Unizero S0", text)

    def test_no_em_dash_anywhere(self):
        self.assertNotIn(EM.encode("utf-8"), pathlib.Path(__file__).read_bytes())
        for slug in VERSIONS:
            for path in sorted((ROOT / slug).rglob("*")):
                if path.is_file():
                    with self.subTest(path=str(path.relative_to(ROOT))):
                        self.assertNotIn(EM.encode("utf-8"), path.read_bytes())
        self.assertNotIn(EM.encode("utf-8"),
                         (ROOT / "CATALOG.json").read_bytes())

    def test_layers_compile_in_sync(self):
        for slug in VERSIONS:
            with self.subTest(pack=slug):
                incoda = (ROOT / slug / "INCODA.md").read_text(encoding="utf-8")
                self.assertTrue(incoda.startswith(f"[INCODA-PREFIX: {slug} |"))
                self.assertTrue(incoda.rstrip("\n").endswith("[INCODA-END]"))
                for name in ("00-persona.md", "01-rules.md", "02-skills.md",
                             "03-tools-scripts.md", "04-exemplars.md"):
                    layer = (ROOT / slug / "layers" / name).read_text(
                        encoding="utf-8").strip()
                    self.assertIn(layer, incoda)


if __name__ == "__main__":
    unittest.main()
