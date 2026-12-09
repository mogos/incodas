"""Unittest suite for CATALOG.json sync with discovered packs.

The catalog format is learned from CATALOG.json itself and from the
generator in tools/incodafab.py (cmd_validate / validate_pack summary),
not invented here:

- Top level keys, in generator order: schema, pack_count, packs.
  schema is "mogos.incoda-catalog/2" and pack_count is the number of
  catalog_entries cmd_validate builds from discover_packs(root).
- Each pack entry has exactly these keys, in generator order:
  slug, title, version, schema, tier, has_layers, domain,
  oracle_kind, tokens_est, byte0_sha256, dev_tasks, unseen_tasks,
  status, metrics, used_by.
- Entry values mirror validate_pack summary derivation:
  title falls back to slug, version to "1.0.0", schema to
  "mogos.incoda/1", tier resolves from manifest tier or defaults to
  "micro" for schema mogos.incoda/1 and "full" otherwise,
  has_layers is whether layers/ is a directory, oracle_kind reads
  only the manifest "oracle_kind" key (empty string when absent,
  even if the manifest carries a differently named oracle field),
  tokens_est is est_tokens(INCODA.md text), byte0_sha256 is the
  SHA-256 of the raw INCODA.md bytes, dev_tasks / unseen_tasks are
  the counts of distinct task ids in bench/dev.jsonl and
  bench/unseen.jsonl, status defaults to "candidate", metrics
  defaults to {} and used_by defaults to [].
- cmd_validate writes the catalog as json.dumps(catalog, indent=2)
  plus a single trailing newline, in discover_packs order (sorted
  top-level directory order). A byte-exact reconstruction here is
  therefore the stale-catalog detector, matching the tool's own
  --check-catalog comparison.
- Pack discovery mirrors discover_packs: sorted top-level dirs,
  skipping SKIP_DIRS and dot dirs, restricted here to dirs that
  contain manifest.json as the objective requires. A second test
  also checks the tool's own discovery rule (INCODA.md or
  manifest.json) yields the same slug set.

Stdlib only, no pytest, no imports from other test files.
"""

import hashlib
import json
import pathlib
import re
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "CATALOG.json"
TOOL_PATH = ROOT / "tools" / "incodafab.py"

SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
EXPECTED_PACK_COUNT = 27
EXPECTED_TOP_KEYS = ["schema", "pack_count", "packs"]
EXPECTED_ENTRY_KEYS = [
    "slug",
    "title",
    "version",
    "schema",
    "tier",
    "has_layers",
    "domain",
    "oracle_kind",
    "tokens_est",
    "byte0_sha256",
    "dev_tasks",
    "unseen_tasks",
    "status",
    "metrics",
    "used_by",
]
VALIDATED_RE = re.compile(
    r"^VALIDATED (\d+) Incoda packs cleanly \((\d+) 5-layer compiled, 0 errors, all <= (\d+) tok\)$"
)


def est_tokens(text):
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def discover_manifest_packs(root):
    packs = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "manifest.json").exists():
            packs.append(child)
    return packs


def discover_tool_packs(root):
    """Mirror discover_packs exactly: INCODA.md or manifest.json."""
    packs = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "INCODA.md").exists() or (child / "manifest.json").exists():
            packs.append(child)
    return packs


def bench_task_count(bench_path):
    """Distinct task id count, mirroring validate_pack seen_ids logic."""
    seen_ids = set()
    for line in bench_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        task = json.loads(line)
        seen_ids.add(str(task.get("id") or ""))
    return len(seen_ids)


def expected_entry(pack_dir):
    """Rebuild one catalog entry exactly as validate_pack summary does."""
    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
    raw_bytes = (pack_dir / "INCODA.md").read_bytes()
    text = raw_bytes.decode("utf-8", errors="strict")
    tier = str(
        manifest.get("tier")
        or ("micro" if manifest.get("schema") == "mogos.incoda/1" else "full")
    )
    return {
        "slug": pack_dir.name,
        "title": manifest.get("title", pack_dir.name),
        "version": manifest.get("version", "1.0.0"),
        "schema": manifest.get("schema", "mogos.incoda/1"),
        "tier": tier,
        "has_layers": (pack_dir / "layers").is_dir(),
        "domain": manifest.get("domain", ""),
        "oracle_kind": manifest.get("oracle_kind", ""),
        "tokens_est": est_tokens(text),
        "byte0_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "dev_tasks": bench_task_count(pack_dir / "bench" / "dev.jsonl"),
        "unseen_tasks": bench_task_count(pack_dir / "bench" / "unseen.jsonl"),
        "status": manifest.get("status", "candidate"),
        "metrics": manifest.get("metrics") or {},
        "used_by": manifest.get("used_by") or [],
    }


def expected_catalog(pack_dirs):
    entries = [expected_entry(p) for p in pack_dirs]
    return {
        "schema": "mogos.incoda-catalog/2",
        "pack_count": len(entries),
        "packs": entries,
    }


def run_validate(extra_args=()):
    return subprocess.run(
        [sys.executable, str(TOOL_PATH), "validate", *extra_args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )


class TestCatalogSync(unittest.TestCase):
    def setUp(self):
        self.assertTrue(CATALOG_PATH.is_file(), f"missing catalog: {CATALOG_PATH}")
        self.raw_text = CATALOG_PATH.read_text(encoding="utf-8")
        self.catalog = json.loads(self.raw_text)
        self.manifest_packs = discover_manifest_packs(ROOT)

    def test_top_level_format_learned_from_generator(self):
        self.assertEqual(list(self.catalog.keys()), EXPECTED_TOP_KEYS)
        self.assertEqual(set(self.catalog.keys()), {"schema", "pack_count", "packs"})
        self.assertEqual(self.catalog["schema"], "mogos.incoda-catalog/2")
        self.assertIsInstance(self.catalog["pack_count"], int)
        self.assertIsInstance(self.catalog["packs"], list)

    def test_entry_keys_exactly_match_generator(self):
        self.assertTrue(self.catalog["packs"], "catalog packs list is empty")
        for entry in self.catalog["packs"]:
            with self.subTest(slug=entry.get("slug")):
                self.assertEqual(list(entry.keys()), EXPECTED_ENTRY_KEYS)
                self.assertEqual(set(entry.keys()), set(EXPECTED_ENTRY_KEYS))

    def test_entry_counts_match_pack_count_and_discovered_packs(self):
        slugs = [e["slug"] for e in self.catalog["packs"]]
        self.assertEqual(self.catalog["pack_count"], len(self.catalog["packs"]))
        self.assertGreaterEqual(len(self.catalog["packs"]), EXPECTED_PACK_COUNT)
        self.assertGreaterEqual(len(self.manifest_packs), EXPECTED_PACK_COUNT)
        self.assertEqual(self.catalog["pack_count"], len(self.manifest_packs))

    def test_catalog_slugs_exactly_match_manifest_pack_dirs(self):
        catalog_slugs = [e["slug"] for e in self.catalog["packs"]]
        manifest_slugs = [p.name for p in self.manifest_packs]
        self.assertEqual(catalog_slugs, manifest_slugs)
        self.assertEqual(set(catalog_slugs), set(manifest_slugs))

    def test_catalog_slugs_exactly_match_tool_discovery(self):
        catalog_slugs = [e["slug"] for e in self.catalog["packs"]]
        tool_slugs = [p.name for p in discover_tool_packs(ROOT)]
        self.assertEqual(catalog_slugs, tool_slugs)

    def test_no_duplicate_or_stale_slugs(self):
        slugs = [e["slug"] for e in self.catalog["packs"]]
        self.assertEqual(len(slugs), len(set(slugs)), f"duplicate slugs in: {slugs}")
        manifest_slugs = {p.name for p in self.manifest_packs}
        stale = [s for s in slugs if s not in manifest_slugs]
        missing = [s for s in manifest_slugs if s not in slugs]
        self.assertEqual(stale, [], f"stale catalog slugs with no pack dir: {stale}")
        self.assertEqual(missing, [], f"pack dirs absent from catalog: {missing}")
        for slug in slugs:
            with self.subTest(slug=slug):
                self.assertTrue((ROOT / slug / "manifest.json").is_file(), slug)
                self.assertTrue((ROOT / slug / "INCODA.md").is_file(), slug)

    def test_catalog_order_is_discovery_order(self):
        slugs = [e["slug"] for e in self.catalog["packs"]]
        self.assertEqual(slugs, sorted(slugs))
        self.assertEqual(slugs, [p.name for p in self.manifest_packs])

    def test_every_entry_matches_manifest_incoda_and_bench(self):
        expected = {e["slug"]: e for e in expected_catalog(self.manifest_packs)["packs"]}
        self.assertEqual(len(expected), len(self.catalog["packs"]))
        for entry in self.catalog["packs"]:
            with self.subTest(slug=entry["slug"]):
                self.assertEqual(entry, expected[entry["slug"]])

    def test_manifest_slug_agrees_with_catalog_slug_and_dir(self):
        for entry in self.catalog["packs"]:
            with self.subTest(slug=entry["slug"]):
                manifest = json.loads(
                    (ROOT / entry["slug"] / "manifest.json").read_text(encoding="utf-8")
                )
                self.assertEqual(manifest.get("slug"), entry["slug"])

    def test_catalog_file_is_byte_exact_generator_output(self):
        expected_text = json.dumps(expected_catalog(self.manifest_packs), indent=2) + "\n"
        self.assertEqual(self.raw_text, expected_text)

    def test_validate_reports_same_count_as_catalog(self):
        result = run_validate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        match = VALIDATED_RE.match(result.stdout.strip())
        self.assertIsNotNone(match, f"unexpected validate stdout: {result.stdout!r}")
        reported_count = int(match.group(1))
        reported_layered = int(match.group(2))
        self.assertGreaterEqual(reported_count, EXPECTED_PACK_COUNT)
        self.assertEqual(reported_count, self.catalog["pack_count"])
        self.assertEqual(reported_count, len(self.catalog["packs"]))
        self.assertEqual(reported_count, len(self.manifest_packs))
        layered = sum(1 for e in self.catalog["packs"] if e["has_layers"])
        self.assertEqual(reported_layered, layered)

    def test_validate_check_catalog_passes_and_is_deterministic(self):
        first = run_validate(("--check-catalog",))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stderr, "")
        second = run_validate(("--check-catalog",))
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(self.raw_text, CATALOG_PATH.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
