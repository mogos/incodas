"""Catalog freshness and gate invariant tests for the two upgraded packs.

Stdlib unittest only. Scope is deliberately narrower than neighbouring
suites so this file does not duplicate them:

- test_catalog_sync.py already proves byte exact catalog reconstruction
  for every pack and runs the tool without --check-catalog.
- test_catalog_property.py already proves seeded slug and bench
  properties over every discovered pack.
- test_sql_star_5layer_adversarial.py already proves deep compile
  parity, mutations, and CLI behaviour for the two target packs.

This file instead pins three contracts that only bite together:

1. Discovery parity: a local scanner mirroring the skip rules in
   tools/incodafab.py (casefolded skip set read from the loaded tool,
   dot directories skipped, manifest.json required, symlinks that
   escape the root or change name excluded) returns exactly the same
   slugs, in the same order, as the real discover_packs.
2. Catalog freshness for sql-clickhouse-telemetry and
   star-unified-design: each catalog entry equals both an independent
   manual derivation from manifest, INCODA.md bytes, and bench files,
   and the summary returned by the real validate_pack. Any mismatch
   is reported as a test failure here; this file never rewrites the
   catalog, the tool, or any pack.
3. Gate contract: gate.sh invokes the validator with --check-catalog
   and runs unittest discovery, embeds no literal em dash character,
   and the real validator with --check-catalog passes with counts
   that agree with the catalog and with dynamic discovery.

No total pack count is hardcoded anywhere in this file. The gate
minimum is read out of gate.sh at test time, and every count
assertion compares two quantities derived at runtime.
"""

import hashlib
import importlib.util
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"
CATALOG_PATH = ROOT / "CATALOG.json"
GATE_PATH = ROOT / "gate.sh"

TARGET_SLUGS = ("sql-clickhouse-telemetry", "star-unified-design")

EM_DASH = chr(0x2014)


def load_validator():
    spec = importlib.util.spec_from_file_location(
        "incodafab_catalog_gate_under_test", TOOL
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = load_validator()
SKIP_DIRS_CASEFOLD = frozenset(
    str(name).casefold() for name in VALIDATOR.SKIP_DIRS
)
REQUIRED_5_LAYERS = tuple(VALIDATOR.REQUIRED_5_LAYERS)
TOKEN_CEILING = VALIDATOR.TOKEN_CEILING


def discover_like_tool(root):
    """Scanner mirroring discover_packs skip and symlink rules."""
    root_p = pathlib.Path(root)
    try:
        root_resolved = root_p.resolve()
    except (OSError, RuntimeError, ValueError):
        root_resolved = root_p
    packs = []
    children = sorted(
        root_p.iterdir(), key=lambda p: (p.name.casefold(), p.name)
    )
    for child in children:
        try:
            if not child.is_dir():
                continue
            if child.name.casefold() in SKIP_DIRS_CASEFOLD:
                continue
            if child.name.startswith("."):
                continue
            if child.is_symlink():
                try:
                    resolved = child.resolve()
                except (OSError, RuntimeError, ValueError):
                    continue
                if resolved.parent != root_resolved or resolved.name != child.name:
                    continue
            if (child / "manifest.json").is_file():
                packs.append(child)
        except OSError:
            continue
    return packs


def effective_tier(manifest):
    """Mirror the tier resolution block in validate_pack."""
    raw = manifest.get("tier")
    if type(raw) is str and raw:
        return raw
    if raw in (None, ""):
        return "micro" if manifest.get("schema") == "mogos.incoda/1" else "full"
    return ""


def bench_distinct_count(pack, split):
    path = pathlib.Path(pack) / "bench" / (split + ".jsonl")
    seen = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        seen.add(str(record.get("id") or ""))
    return len(seen)


def manual_expected_entry(pack):
    """Independent derivation of one validate_pack catalog summary."""
    pack = pathlib.Path(pack)
    manifest = json.loads(
        (pack / "manifest.json").read_text(encoding="utf-8")
    )
    raw = (pack / "INCODA.md").read_bytes()
    text = raw.decode("utf-8", errors="strict")
    return {
        "slug": pack.name,
        "title": manifest.get("title", pack.name),
        "version": manifest.get("version", "1.0.0"),
        "schema": manifest.get("schema", "mogos.incoda/1"),
        "tier": effective_tier(manifest),
        "has_layers": (pack / "layers").is_dir(),
        "domain": manifest.get("domain", ""),
        "oracle_kind": manifest.get("oracle_kind", ""),
        "tokens_est": VALIDATOR.est_tokens(text),
        "byte0_sha256": hashlib.sha256(raw).hexdigest(),
        "dev_tasks": bench_distinct_count(pack, "dev"),
        "unseen_tasks": bench_distinct_count(pack, "unseen"),
        "status": manifest.get("status", "candidate"),
        "metrics": manifest.get("metrics") or {},
        "used_by": manifest.get("used_by") or [],
    }


def load_catalog(case):
    case.assertTrue(CATALOG_PATH.is_file(), "missing catalog: %s" % CATALOG_PATH)
    raw_text = CATALOG_PATH.read_text(encoding="utf-8")
    case.assertNotIn(EM_DASH, raw_text, "em dash literal in CATALOG.json")
    try:
        catalog = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        case.fail("CATALOG.json does not parse: %s" % exc)
    case.assertIsInstance(catalog, dict, "CATALOG.json top level must be an object")
    return catalog


class TestDynamicDiscoveryParity(unittest.TestCase):
    def test_scanner_matches_real_tool_discovery(self):
        self.assertTrue(TOOL.is_file(), "missing tool: %s" % TOOL)
        mine = [p.name for p in discover_like_tool(ROOT)]
        real = [p.name for p in VALIDATOR.discover_packs(ROOT)]
        self.assertTrue(mine, "dynamic discovery found no packs")
        self.assertEqual(mine, real)
        self.assertEqual(mine, sorted(mine, key=lambda s: (s.casefold(), s)))

    def test_gate_minimum_read_from_gate_sh_is_satisfied(self):
        gate_text = GATE_PATH.read_text(encoding="utf-8")
        match = re.search(r"--min-packs\s+(\d+)", gate_text)
        self.assertIsNotNone(match, "gate.sh must pass an explicit --min-packs")
        gate_minimum = int(match.group(1))
        discovered = discover_like_tool(ROOT)
        self.assertGreaterEqual(
            len(discovered),
            gate_minimum,
            "discovered packs below the minimum declared in gate.sh",
        )

    def test_scanner_skip_rules_on_synthetic_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for slug in ("beta-pack", "alpha-pack"):
                pack = root / slug
                pack.mkdir(parents=True)
                (pack / "manifest.json").write_text(
                    json.dumps({"slug": slug}) + "\n", encoding="utf-8"
                )
            # Casefolded skip names, dot dirs, and manifest-less dirs
            # must all be ignored even though they look pack-like.
            for decoy in ("Tools", "DOCS", ".hidden-pack", "no-manifest"):
                decoy_dir = root / decoy
                decoy_dir.mkdir(parents=True)
                if decoy != "no-manifest":
                    (decoy_dir / "manifest.json").write_text(
                        "{}\n", encoding="utf-8"
                    )
            found = [p.name for p in discover_like_tool(root)]
            self.assertEqual(found, ["alpha-pack", "beta-pack"])

    def test_scanner_excludes_escaping_symlink_on_synthetic_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root = base / "root"
            outside = base / "outside"
            root.mkdir()
            outside.mkdir()
            (outside / "manifest.json").write_text("{}\n", encoding="utf-8")
            (root / "real-pack").mkdir()
            (root / "real-pack" / "manifest.json").write_text(
                "{}\n", encoding="utf-8"
            )
            try:
                (root / "escape-pack").symlink_to(
                    outside, target_is_directory=True
                )
            except (OSError, NotImplementedError) as exc:
                self.skipTest("symlink creation unavailable: %s" % exc)
            found = [p.name for p in discover_like_tool(root)]
            self.assertEqual(found, ["real-pack"])


class TestCatalogForUpgradedPacks(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog(self)
        self.discovered = discover_like_tool(ROOT)
        self.discovered_slugs = [p.name for p in self.discovered]

    def test_catalog_parses_unique_and_matches_discovery(self):
        self.assertEqual(
            self.catalog.get("schema"), "mogos.incoda-catalog/2"
        )
        packs = self.catalog.get("packs")
        self.assertIsInstance(packs, list)
        self.assertTrue(packs, "catalog packs list is empty")
        slugs = []
        for entry in packs:
            self.assertIsInstance(entry, dict, "catalog entry must be an object")
            slugs.append(entry.get("slug"))
        self.assertEqual(
            len(slugs),
            len(set(slugs)),
            "duplicate slugs in catalog: %s" % slugs,
        )
        self.assertEqual(self.catalog.get("pack_count"), len(packs))
        self.assertEqual(
            self.catalog.get("pack_count"), len(self.discovered_slugs)
        )
        self.assertEqual(slugs, self.discovered_slugs)
        self.assertEqual(set(slugs), set(self.discovered_slugs))

    def test_targets_discovered_and_present_exactly_once(self):
        catalog_slugs = [e.get("slug") for e in self.catalog["packs"]]
        for slug in TARGET_SLUGS:
            with self.subTest(slug=slug):
                self.assertIn(slug, self.discovered_slugs)
                self.assertEqual(catalog_slugs.count(slug), 1)

    def test_target_entries_match_manual_and_tool_derivation(self):
        by_slug = {e["slug"]: e for e in self.catalog["packs"]}
        for slug in TARGET_SLUGS:
            with self.subTest(slug=slug):
                self.assertIn(slug, by_slug)
                entry = by_slug[slug]
                pack = ROOT / slug
                manual = manual_expected_entry(pack)
                errs, summary = VALIDATOR.validate_pack(pack)
                self.assertEqual(
                    errs,
                    [],
                    "validate_pack rejects %s: %s" % (slug, errs),
                )
                self.assertTrue(summary, "empty validate_pack summary for %s" % slug)
                self.assertEqual(manual, summary)
                for field in sorted(manual):
                    self.assertEqual(
                        entry.get(field),
                        manual[field],
                        "stale catalog field %s for %s: catalog=%r derived=%r"
                        " (run the tool validate --fix-hashes sync)"
                        % (field, slug, entry.get(field), manual[field]),
                    )
                self.assertEqual(entry, manual)
                self.assertEqual(entry, summary)
                self.assertEqual(set(entry.keys()), set(manual.keys()))

    def test_target_layers_and_incoda_present_nonempty(self):
        for slug in TARGET_SLUGS:
            pack = ROOT / slug
            with self.subTest(slug=slug):
                incoda = pack / "INCODA.md"
                self.assertTrue(incoda.is_file(), "%s missing INCODA.md" % slug)
                if incoda.is_file():
                    raw = incoda.read_bytes()
                    self.assertGreater(len(raw), 0, "%s INCODA.md is empty" % slug)
                    self.assertTrue(
                        raw.decode("utf-8", errors="strict").strip(),
                        "%s INCODA.md is whitespace only" % slug,
                    )
                for layer_name in REQUIRED_5_LAYERS:
                    layer = pack / "layers" / layer_name
                    self.assertTrue(
                        layer.is_file(),
                        "%s missing layers/%s" % (slug, layer_name),
                    )
                    if layer.is_file():
                        content = layer.read_text(encoding="utf-8")
                        self.assertGreater(
                            layer.stat().st_size,
                            0,
                            "%s layers/%s is empty" % (slug, layer_name),
                        )
                        self.assertTrue(
                            content.strip(),
                            "%s layers/%s is whitespace only" % (slug, layer_name),
                        )
                entries = [
                    e for e in self.catalog["packs"] if e.get("slug") == slug
                ]
                self.assertEqual(len(entries), 1)
                self.assertIs(
                    entries[0].get("has_layers"),
                    True,
                    "%s catalog has_layers must be true for a layered pack" % slug,
                )


class TestGateInvariants(unittest.TestCase):
    def test_gate_sh_contract(self):
        self.assertTrue(GATE_PATH.is_file(), "missing gate: %s" % GATE_PATH)
        gate_text = GATE_PATH.read_text(encoding="utf-8")
        self.assertTrue(gate_text.strip(), "gate.sh is empty")
        self.assertTrue(
            gate_text.startswith("#!"),
            "gate.sh must start with a shebang line",
        )
        self.assertIn("tools/incodafab.py", gate_text)
        self.assertIn("validate", gate_text)
        self.assertIn(
            "--check-catalog",
            gate_text,
            "gate.sh must require a fresh catalog via --check-catalog",
        )
        self.assertIn(
            "unittest discover",
            gate_text,
            "gate.sh must run unittest discovery over tests/",
        )
        self.assertNotIn(
            EM_DASH,
            gate_text,
            "gate.sh must build the em dash needle, not embed it literally",
        )

    def test_tool_check_catalog_passes_and_counts_agree(self):
        catalog = load_catalog(self)
        discovered = discover_like_tool(ROOT)
        result = subprocess.run(
            [
                sys.executable,
                str(TOOL),
                "validate",
                "--root",
                str(ROOT),
                "--check-catalog",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(
            result.returncode,
            0,
            "validate --check-catalog failed rc=%s stdout=%r stderr=%r"
            % (result.returncode, result.stdout, result.stderr),
        )
        self.assertEqual(result.stderr, "")
        pattern = re.compile(
            r"^VALIDATED (\d+) Incoda packs cleanly "
            r"\((\d+) 5-layer compiled, 0 errors, all <= (\d+) tok\)$"
        )
        match = pattern.match(result.stdout.strip())
        self.assertIsNotNone(
            match, "unexpected validate stdout: %r" % result.stdout
        )
        reported = int(match.group(1))
        reported_layered = int(match.group(2))
        self.assertEqual(int(match.group(3)), TOKEN_CEILING)
        self.assertEqual(reported, len(discovered))
        self.assertEqual(reported, catalog.get("pack_count"))
        self.assertEqual(reported, len(catalog.get("packs", [])))
        layered = sum(
            1 for e in catalog["packs"] if e.get("has_layers")
        )
        self.assertEqual(reported_layered, layered)
        for slug in TARGET_SLUGS:
            entry = [
                e for e in catalog["packs"] if e.get("slug") == slug
            ]
            self.assertEqual(len(entry), 1, slug)
            self.assertIs(entry[0].get("has_layers"), True, slug)


if __name__ == "__main__":
    unittest.main()
