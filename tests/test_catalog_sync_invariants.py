"""Dynamic CATALOG.json sync invariants derived from live discovery.

Objective contract for this file:

- Packs are discovered at test time from top-level directories that
  contain manifest.json. No pack count is ever
  hardcoded; every count assertion compares catalog data, discovered
  data, and manifest data derived in the same run, so adding or
  removing a pack cannot silently stale this suite.
- Exactly one catalog entry per discovered pack, slug equality with
  manifest truth, no duplicate slugs, valid status values,
  deterministic ordering as in the current file, relative paths
  only, and no U+2014 em dash in catalog string values.
- CATALOG.json repair, if needed, is governed by the validator:
  ``python3 tools/incodafab.py validate`` is the ground truth. The
  tests here assert sync against manifests and discovery; they do
  not assert byte0 hashes, token estimates, or any other field that
  belongs to other suites, so a failure here names a sync drift
  rather than re-litigating compilation details.
- Discovery mirrors tools/incodafab.py discover_packs: sorted by
  (casefolded name, name), skipping SKIP_DIRS case-insensitively
  and dot directories, restricted to directories holding
  manifest.json. A cross-check against the real discover_packs
  guards against mirror drift.

Status law: the validator defaults a missing manifest status to
"candidate" and the promote path writes "verified" or
"ceiling_needs_harder_bench" (see tools/incodafab.py). One live
manifest uses "live". The valid set read from those two sources is
therefore {"candidate", "verified", "ceiling_needs_harder_bench",
"live"}; the sync test additionally requires catalog status to
equal manifest status (with the candidate default), so widening
the set cannot mask drift for an individual pack.

Relative-path law: no string value in the catalog may be an
absolute POSIX path (leading "/"), a Windows drive path, a UNC
path, a home-relative path (leading "~/" or "~\\"), or contain the
resolved workspace root. A bare "/" token inside prose such as a
title with " / " separators is not a path and is not flagged:
only a value whose stripped text starts with a path prefix, or a
whitespace-delimited token that starts with "/" and contains a
second "/" (so it names at least two segments), counts as a path.

Stdlib only, unittest only, seeded randomness only, no imports
from other test files.
"""

import importlib.util
import json
import pathlib
import random
import re
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "CATALOG.json"
TOOL_PATH = ROOT / "tools" / "incodafab.py"
EM_DASH = chr(0x2014)
SEED = 1234

# Loaded once from the real tool so SKIP_DIRS can never drift here.
def _load_tool_module():
    spec = importlib.util.spec_from_file_location(
        "incodafab_catalog_sync_invariants_under_test", TOOL_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TOOL = _load_tool_module()
SKIP_DIRS_CASEFOLD = frozenset(str(name).casefold() for name in TOOL.SKIP_DIRS)

VALID_STATUSES = frozenset(
    {"candidate", "verified", "ceiling_needs_harder_bench", "live"}
)
DEFAULT_STATUS = "candidate"

WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")
SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def order_key(name):
    return (name.casefold(), name)


def discover_manifest_packs(root):
    """Live discovery: top-level manifest-bearing dirs, tool order.

    Mirrors discover_packs in tools/incodafab.py, including the
    symlink escape rule, so the expected slug list is computed the
    same way the validator computes it.
    """
    root_p = pathlib.Path(root)
    try:
        root_resolved = root_p.resolve()
    except (OSError, RuntimeError, ValueError):
        root_resolved = root_p
    packs = []
    try:
        children = sorted(root_p.iterdir(), key=lambda p: order_key(p.name))
    except OSError:
        return packs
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


def load_json_object(case, path):
    case.assertTrue(path.is_file(), "missing file: %s" % path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        case.fail("%s does not parse as JSON: %s" % (path, exc))
    case.assertIsInstance(data, dict, "%s top level must be an object" % path)
    return data


def iter_string_values(node, trail="CATALOG.json"):
    """Yield (trail, value) for every string in a parsed JSON tree."""
    if isinstance(node, str):
        yield trail, node
    elif isinstance(node, dict):
        for key in sorted(node.keys(), key=lambda k: str(k)):
            yield from iter_string_values(node[key], "%s.%s" % (trail, key))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield from iter_string_values(item, "%s[%d]" % (trail, index))


def string_contains_absolute_path(value, root_resolved):
    """True if a catalog string value names an absolute host path."""
    text = value.strip()
    if not text:
        return False
    if root_resolved and root_resolved in value:
        return True
    if text.startswith("/") or text.startswith("\\"):
        return True
    if text.startswith("~/") or text.startswith("~\\") or text == "~":
        return True
    if WINDOWS_DRIVE_RE.match(text):
        return True
    if text.startswith("\\\\"):  # UNC path prefix
        return True
    for token in text.split():
        # A token naming at least two path segments under a leading
        # slash. A lone "/" separator in prose does not qualify.
        if token.startswith("/") and token.count("/") >= 2 and len(token) > 1:
            return True
        if WINDOWS_DRIVE_RE.match(token):
            return True
    return False


class CatalogSyncFixture(unittest.TestCase):
    def setUp(self):
        self.assertTrue(
            CATALOG_PATH.is_file(), "missing catalog: %s" % CATALOG_PATH
        )
        self.raw_bytes = CATALOG_PATH.read_bytes()
        self.raw_text = self.raw_bytes.decode("utf-8")
        self.catalog = load_json_object(self, CATALOG_PATH)
        self.assertIsInstance(
            self.catalog.get("packs"), list, "catalog packs must be a list"
        )
        self.pack_dirs = discover_manifest_packs(ROOT)
        self.discovered_slugs = [p.name for p in self.pack_dirs]
        self.catalog_slugs = [
            entry.get("slug") if isinstance(entry, dict) else None
            for entry in self.catalog["packs"]
        ]
        self.manifests = {}
        for pack_dir in self.pack_dirs:
            self.manifests[pack_dir.name] = load_json_object(
                self, pack_dir / "manifest.json"
            )
        self.entries_by_slug = {}
        for entry in self.catalog["packs"]:
            if isinstance(entry, dict) and isinstance(entry.get("slug"), str):
                self.entries_by_slug[entry["slug"]] = entry


class TestDynamicDiscoverySync(CatalogSyncFixture):
    """One catalog entry per discovered pack, derived live."""

    def test_discovery_is_nonempty_and_mirrors_real_tool(self):
        self.assertTrue(
            self.pack_dirs, "dynamic discovery found no manifest packs"
        )
        real = [p.name for p in TOOL.discover_packs(ROOT)]
        self.assertEqual(
            self.discovered_slugs,
            real,
            "local discovery mirror drifted from tools/incodafab.py "
            "discover_packs",
        )

    def test_exactly_one_entry_per_discovered_pack(self):
        self.assertEqual(
            len(self.catalog["packs"]),
            len(self.discovered_slugs),
            "catalog entry count must equal discovered pack count; "
            "catalog=%r discovered=%r"
            % (sorted(str(s) for s in self.catalog_slugs), self.discovered_slugs),
        )
        self.assertEqual(self.catalog.get("pack_count"), len(self.catalog["packs"]))
        self.assertEqual(self.catalog.get("pack_count"), len(self.discovered_slugs))
        self.assertIs(
            type(self.catalog.get("pack_count")),
            int,
            "pack_count must be a real int, not bool or float",
        )

    def test_catalog_slug_set_equals_discovered_set(self):
        self.assertEqual(set(self.catalog_slugs), set(self.discovered_slugs))
        for slug in self.discovered_slugs:
            with self.subTest(slug=slug):
                self.assertEqual(self.catalog_slugs.count(slug), 1)
        stale = sorted(set(self.catalog_slugs) - set(self.discovered_slugs))
        missing = sorted(set(self.discovered_slugs) - set(self.catalog_slugs))
        self.assertEqual(stale, [], "catalog slugs with no discovered pack")
        self.assertEqual(missing, [], "discovered packs absent from catalog")

    def test_no_duplicate_slugs(self):
        seen = set()
        duplicates = []
        for slug in self.catalog_slugs:
            if slug in seen and slug not in duplicates:
                duplicates.append(slug)
            seen.add(slug)
        self.assertEqual(duplicates, [], "duplicate catalog slugs")
        self.assertEqual(
            len(self.catalog_slugs), len(set(self.catalog_slugs))
        )
        self.assertEqual(
            len(self.discovered_slugs), len(set(self.discovered_slugs))
        )

    def test_every_entry_is_object_with_string_slug(self):
        for index, entry in enumerate(self.catalog["packs"]):
            with self.subTest(index=index):
                self.assertIsInstance(entry, dict)
                self.assertIsInstance(entry.get("slug"), str)
                self.assertTrue(entry["slug"].strip())

    def test_deterministic_ordering_matches_current_file(self):
        # Current file order is discover_packs order (casefold sort);
        # it is also plain sorted order for the present all-lowercase
        # slugs. Assert both so either ordering regression trips.
        self.assertEqual(self.catalog_slugs, self.discovered_slugs)
        self.assertEqual(
            self.discovered_slugs,
            sorted(self.discovered_slugs, key=order_key),
        )
        again = [p.name for p in discover_manifest_packs(ROOT)]
        self.assertEqual(self.discovered_slugs, again)
        # Seeded shuffle must sort back to the exact file order.
        rng = random.Random(SEED)
        for _ in range(25):
            shuffled = list(self.catalog_slugs)
            rng.shuffle(shuffled)
            self.assertEqual(sorted(shuffled, key=order_key), self.catalog_slugs)


class TestManifestTruthSync(CatalogSyncFixture):
    """Catalog slug and status values mirror manifest truth."""

    def test_manifest_slug_equals_dir_name_for_every_pack(self):
        for pack_dir in self.pack_dirs:
            with self.subTest(slug=pack_dir.name):
                manifest = self.manifests[pack_dir.name]
                self.assertEqual(manifest.get("slug"), pack_dir.name)

    def test_catalog_slug_equals_manifest_slug(self):
        for slug, manifest in sorted(self.manifests.items()):
            with self.subTest(slug=slug):
                self.assertIn(slug, self.entries_by_slug)
                self.assertEqual(self.entries_by_slug[slug].get("slug"), manifest.get("slug"))
                self.assertEqual(manifest.get("slug"), slug)

    def test_slugs_well_formed_and_relative(self):
        for slug in list(self.discovered_slugs) + list(self.catalog_slugs):
            with self.subTest(slug=slug):
                self.assertIsInstance(slug, str)
                self.assertIsNotNone(SLUG_RE.fullmatch(slug), repr(slug))
                self.assertNotIn("/", slug)
                self.assertNotIn("\\", slug)
                self.assertFalse(pathlib.PurePosixPath(slug).is_absolute(), slug)
                self.assertFalse(pathlib.PureWindowsPath(slug).is_absolute(), slug)

    def test_status_values_are_valid_and_match_manifest(self):
        for slug, manifest in sorted(self.manifests.items()):
            with self.subTest(slug=slug):
                self.assertIn(slug, self.entries_by_slug)
                entry = self.entries_by_slug[slug]
                catalog_status = entry.get("status")
                self.assertIsInstance(catalog_status, str)
                self.assertIn(
                    catalog_status,
                    VALID_STATUSES,
                    "invalid catalog status %r for %s" % (catalog_status, slug),
                )
                manifest_status = manifest.get("status", DEFAULT_STATUS)
                self.assertIsInstance(manifest_status, str)
                self.assertIn(
                    manifest_status,
                    VALID_STATUSES,
                    "invalid manifest status %r for %s" % (manifest_status, slug),
                )
                self.assertEqual(
                    catalog_status,
                    manifest_status,
                    "catalog status drifted from manifest for %s" % slug,
                )
        for entry in self.catalog["packs"]:
            with self.subTest(slug=entry.get("slug")):
                self.assertIn(entry.get("status"), VALID_STATUSES)


class TestCatalogHygieneInvariants(CatalogSyncFixture):
    """Relative paths only, no em dash, top-level shape sanity."""

    def test_top_level_shape(self):
        self.assertIsInstance(self.catalog, dict)
        self.assertEqual(self.catalog.get("schema"), "mogos.incoda-catalog/2")
        self.assertIsInstance(self.catalog.get("pack_count"), int)
        self.assertNotIsInstance(self.catalog.get("pack_count"), bool)
        self.assertIsInstance(self.catalog.get("packs"), list)
        self.assertTrue(self.catalog["packs"], "catalog packs list is empty")

    def test_no_em_dash_in_catalog_string_values(self):
        self.assertNotIn(EM_DASH, self.raw_text)
        offenders = [
            (trail, value)
            for trail, value in iter_string_values(self.catalog)
            if EM_DASH in value
        ]
        self.assertEqual(offenders, [], "U+2014 in catalog string values")

    def test_relative_paths_only_in_catalog_strings(self):
        try:
            root_resolved = str(ROOT.resolve())
        except (OSError, RuntimeError, ValueError):
            root_resolved = ""
        offenders = [
            (trail, value)
            for trail, value in iter_string_values(self.catalog)
            if string_contains_absolute_path(value, root_resolved)
        ]
        self.assertEqual(
            offenders, [], "absolute or host paths in catalog string values"
        )
        # Slug fields are the path-like fields most likely to leak a
        # host prefix; pin them explicitly as single relative names.
        for slug in self.catalog_slugs:
            with self.subTest(slug=slug):
                self.assertNotIn("/", str(slug))
                self.assertNotIn("\\", str(slug))
                self.assertFalse(str(slug).startswith("~"), str(slug))

    def test_catalog_file_ends_with_single_trailing_newline(self):
        self.assertTrue(self.raw_text.endswith("\n"), "catalog must end with LF")
        self.assertFalse(
            self.raw_text.endswith("\n\n"), "catalog must not end with blank line"
        )
        self.assertNotIn("\r", self.raw_text)


class TestDiscoveryHelperProperties(unittest.TestCase):
    """Seeded synthetic checks that the sync helpers are total."""

    def test_discovery_on_synthetic_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for slug in ("beta-pack", "alpha-pack"):
                pack = root / slug
                pack.mkdir(parents=True)
                (pack / "manifest.json").write_text(
                    json.dumps({"slug": slug, "status": "candidate"}) + "\n",
                    encoding="utf-8",
                )
            (root / "not-a-pack").mkdir()
            skipped = root / "Tools"  # casefolded skip name from the tool
            skipped.mkdir()
            (skipped / "manifest.json").write_text("{}\n", encoding="utf-8")
            hidden = root / ".hidden-pack"
            hidden.mkdir()
            (hidden / "manifest.json").write_text("{}\n", encoding="utf-8")
            found = [p.name for p in discover_manifest_packs(root)]
            self.assertEqual(found, ["alpha-pack", "beta-pack"])

    def test_absolute_path_helper_on_seeded_cases(self):
        rng = random.Random(SEED)
        cases = [
            ("plain-relative/name", False),
            ("single slug", False),
            ("title with / separators / ok", False),
            ("/absolute/path", True),
            ("~/home-relative/path", True),
            ("C:\\windows\\path", True),
            ("\\\\unc\\share", True),
            ("see /abs/path/here in prose", True),
            ("", False),
        ]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(
                    string_contains_absolute_path(value, "/no/such/root/marker"),
                    expected,
                )
        # Seeded mutations of relative slugs stay relative as slugs.
        for _ in range(25):
            slug = "".join(
                rng.choice("abcxyz-012") for _ in range(rng.randint(1, 10))
            )
            self.assertFalse(
                string_contains_absolute_path(slug, "/no/such/root/marker")
            )

    def test_iter_string_values_is_deterministic(self):
        sample = {"b": ["x", {"a": "y"}], "a": "z"}
        first = list(iter_string_values(sample))
        second = list(iter_string_values(sample))
        self.assertEqual(first, second)
        self.assertEqual([v for _, v in first], ["z", "x", "y"])


if __name__ == "__main__":
    unittest.main()
