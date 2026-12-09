"""Property tests for the InCoDa pack catalog.

Stdlib unittest only. Packs are discovered dynamically from
manifest.json files, so no exact pack count is hardcoded: the
catalog is only required to hold at least a minimum number of
packs, and otherwise must agree exactly with whatever is
discovered on disk at test time.

Properties checked (for every discovered pack, catalog entry, and
bench file, not just aggregate counts):

- Discovery is deterministic and sorted: discovering twice yields
  the same order, and any seeded shuffle of the slug list sorts
  back to the discovered order.
- Slugs are unique (directory names, manifest slug fields, and
  catalog slugs are three views of one set) and well formed.
- If CATALOG.json is present, its entries match the discovered
  slugs exactly, in order, and its pack_count agrees.
- Every pack has non-empty bench/dev.jsonl and bench/unseen.jsonl
  files whose non-blank lines parse as JSON objects with unique,
  non-empty ids.

Discovery mirrors tools/incodafab.py: sorted top-level
directories, skipping SKIP_DIRS and dot directories, restricted
here to directories containing manifest.json.
"""

import json
import pathlib
import random
import re
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "CATALOG.json"

SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
MIN_PACKS = 27
SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
BENCH_SPLITS = ("dev", "unseen")


def discover_manifest_packs(root):
    """Sorted top-level dirs (minus skipped/dot dirs) with manifest.json."""
    packs = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name in SKIP_DIRS or child.name.startswith("."):
            continue
        if (child / "manifest.json").is_file():
            packs.append(child)
    return packs


def duplicate_values(values):
    """Sorted list of values occurring more than once (deterministic)."""
    seen = set()
    duplicates = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return sorted(duplicates)


def load_json_object(path):
    """Load a JSON file that must contain a single object."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise AssertionError(f"{path}: expected a JSON object")
    return data


def bench_ids(path):
    """Task ids from a bench JSONL file; each record must be an object."""
    ids = []
    for lineno, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        record = json.loads(line)
        if not isinstance(record, dict):
            raise AssertionError(f"{path}:{lineno}: bench record is not an object")
        ids.append(record.get("id"))
    return ids


class TestDiscoveryProperties(unittest.TestCase):
    def setUp(self):
        self.packs = discover_manifest_packs(ROOT)
        self.slugs = [pack.name for pack in self.packs]

    def test_at_least_minimum_packs_without_exact_count(self):
        self.assertGreaterEqual(
            len(self.packs),
            MIN_PACKS,
            f"expected at least {MIN_PACKS} packs, found: {self.slugs}",
        )

    def test_discovery_is_deterministic_and_sorted(self):
        again = [pack.name for pack in discover_manifest_packs(ROOT)]
        self.assertEqual(self.slugs, again)
        self.assertEqual(self.slugs, sorted(self.slugs))
        self.assertEqual(len(self.slugs), len(set(self.slugs)))

    def test_seeded_shuffle_sorts_back_to_discovery_order(self):
        rng = random.Random(1234)
        for _ in range(25):
            shuffled = list(self.slugs)
            rng.shuffle(shuffled)
            self.assertEqual(sorted(shuffled), self.slugs)
            self.assertEqual(duplicate_values(shuffled), [])

    def test_every_discovered_dir_has_manifest_object(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                manifest_path = pack / "manifest.json"
                self.assertTrue(manifest_path.is_file(), pack.name)
                manifest = load_json_object(manifest_path)
                self.assertIsInstance(manifest, dict)


class TestSlugProperties(unittest.TestCase):
    def setUp(self):
        self.packs = discover_manifest_packs(ROOT)

    def test_manifest_slugs_match_dir_names_and_are_unique(self):
        manifest_slugs = []
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                manifest = load_json_object(pack / "manifest.json")
                self.assertEqual(manifest.get("slug"), pack.name)
                manifest_slugs.append(manifest.get("slug"))
        self.assertEqual(duplicate_values(manifest_slugs), [])
        self.assertEqual(manifest_slugs, [pack.name for pack in self.packs])

    def test_slugs_are_well_formed(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                slug = pack.name
                self.assertIsInstance(slug, str)
                self.assertTrue(slug)
                self.assertNotIn("/", slug)
                self.assertNotIn("\\", slug)
                self.assertIsNotNone(
                    SLUG_RE.fullmatch(slug), f"malformed slug: {slug!r}"
                )
                self.assertFalse(slug.startswith("-"), slug)
                self.assertFalse(slug.endswith("-"), slug)


class TestCatalogProperties(unittest.TestCase):
    def setUp(self):
        if not CATALOG_PATH.is_file():
            self.skipTest("CATALOG.json not present; catalog checks skipped")
        self.catalog = load_json_object(CATALOG_PATH)
        self.discovered_slugs = [p.name for p in discover_manifest_packs(ROOT)]

    def test_catalog_slugs_match_discovered_slugs(self):
        self.assertIn("packs", self.catalog)
        self.assertIsInstance(self.catalog["packs"], list)
        catalog_slugs = [entry.get("slug") for entry in self.catalog["packs"]]
        self.assertEqual(catalog_slugs, self.discovered_slugs)
        self.assertEqual(set(catalog_slugs), set(self.discovered_slugs))

    def test_catalog_pack_count_agrees_with_entries_and_discovery(self):
        self.assertEqual(self.catalog.get("pack_count"), len(self.catalog["packs"]))
        self.assertEqual(self.catalog.get("pack_count"), len(self.discovered_slugs))
        self.assertGreaterEqual(self.catalog.get("pack_count"), MIN_PACKS)

    def test_catalog_slugs_unique_and_well_formed(self):
        catalog_slugs = [entry.get("slug") for entry in self.catalog["packs"]]
        self.assertEqual(duplicate_values(catalog_slugs), [])
        for slug in catalog_slugs:
            with self.subTest(slug=slug):
                self.assertIsInstance(slug, str)
                self.assertIsNotNone(SLUG_RE.fullmatch(slug), slug)
                self.assertTrue((ROOT / slug / "manifest.json").is_file(), slug)

    def test_catalog_entries_are_objects_with_slug(self):
        for entry in self.catalog["packs"]:
            with self.subTest(slug=entry.get("slug") if isinstance(entry, dict) else None):
                self.assertIsInstance(entry, dict)
                self.assertIn("slug", entry)


class TestBenchProperties(unittest.TestCase):
    def setUp(self):
        self.packs = discover_manifest_packs(ROOT)

    def test_every_pack_has_both_bench_files_nonempty(self):
        for pack in self.packs:
            for split in BENCH_SPLITS:
                path = pack / "bench" / f"{split}.jsonl"
                with self.subTest(pack=pack.name, split=split):
                    self.assertTrue(path.is_file(), f"missing {path}")
                    if path.is_file():
                        self.assertGreater(path.stat().st_size, 0, f"empty {path}")

    def test_bench_records_parse_with_unique_nonempty_ids(self):
        for pack in self.packs:
            for split in BENCH_SPLITS:
                path = pack / "bench" / f"{split}.jsonl"
                with self.subTest(pack=pack.name, split=split):
                    if not path.is_file():
                        continue
                    ids = bench_ids(path)
                    self.assertGreaterEqual(len(ids), 1, f"no records in {path}")
                    for task_id in ids:
                        self.assertIsInstance(task_id, str)
                        self.assertTrue(task_id.strip(), f"blank id in {path}")
                    self.assertEqual(
                        duplicate_values(ids), [], f"duplicate ids in {path}"
                    )


class TestSyntheticPropertyHelpers(unittest.TestCase):
    """Seeded synthetic checks: helpers behave on controlled inputs."""

    def test_duplicate_values_on_seeded_lists(self):
        rng = random.Random(7)
        for _ in range(50):
            values = [rng.choice(["a", "b", "c"]) for _ in range(rng.randint(0, 12))]
            dups = duplicate_values(values)
            self.assertEqual(dups, sorted(dups))
            for dup in dups:
                self.assertGreaterEqual(values.count(dup), 2)
            for value in set(values):
                if values.count(value) >= 2:
                    self.assertIn(value, dups)

    def test_discovery_on_synthetic_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for slug in ("beta-pack", "alpha-pack"):
                pack = root / slug
                (pack / "bench").mkdir(parents=True)
                (pack / "manifest.json").write_text(
                    json.dumps({"slug": slug}) + "\n", encoding="utf-8"
                )
                for split in BENCH_SPLITS:
                    (pack / "bench" / f"{split}.jsonl").write_text(
                        json.dumps({"id": f"{slug}-{split}-01"}) + "\n",
                        encoding="utf-8",
                    )
            # A directory without a manifest and a skipped dir are ignored.
            (root / "not-a-pack").mkdir()
            skipped = root / "tools"
            skipped.mkdir()
            (skipped / "manifest.json").write_text("{}\n", encoding="utf-8")

            found = [p.name for p in discover_manifest_packs(root)]
            self.assertEqual(found, ["alpha-pack", "beta-pack"])
            for pack in discover_manifest_packs(root):
                for split in BENCH_SPLITS:
                    ids = bench_ids(pack / "bench" / f"{split}.jsonl")
                    self.assertEqual(ids, [f"{pack.name}-{split}-01"])
                    self.assertEqual(duplicate_values(ids), [])


if __name__ == "__main__":
    unittest.main()
