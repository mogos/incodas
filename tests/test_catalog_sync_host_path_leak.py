"""CATALOG.json sync and host path leak invariants (distinct suite).

This suite complements tests/test_catalog_sync_invariants.py by focusing
on the detector itself: a pure ``catalog_sync_errors(root, catalog)``
function that returns human readable error strings and is exercised
against (a) the live repository and (b) synthetic tempfile trees with
deliberate mutations. The live discovery is dynamic (top level
directories holding manifest.json, sorted by casefolded name), so no
pack count, slug list, or hash value is ever hardcoded here.

Covered laws:

- Slug and directory agreement: catalog slug, manifest slug, and the
  directory name are one and the same for every discovered pack.
- Stable ordering: catalog packs are sorted by (casefold, name), and
  every entry shares one identical key sequence (the summary order
  used by tools/incodafab.py), as does the top level mapping.
- Live field truth where present: byte0_sha256 (catalog and manifest)
  equals the sha256 of INCODA.md, non empty layers_sha256 and
  incoda_sha256 equal the same digest, tokens_est equals the
  (bytes + 3) // 4 estimate of INCODA.md and the manifest token
  field when present, dev/unseen task counts equal non blank bench
  lines, and any size like field equals the live file size it names.
- No host path leaks and no U+2014 em dash: CATALOG.json, every live
  manifest.json, INCODA.md, layers markdown, and bench jsonl are
  scanned with the real tool leak finder plus a workspace root check;
  structured catalog and manifest string values additionally reject
  absolute POSIX, Windows drive, UNC, and home relative paths.
- Mutations in tempfile copies must be detected: stale slug, missing
  pack, extra pack on disk, extra catalog entry, manifest slug
  drift, unsorted packs, corrupted sha, corrupted size, injected
  absolute host path, and injected em dash.

CATALOG.json is read only here. Stdlib only, unittest only, no
imports from other test files.
"""

import copy
import hashlib
import importlib.util
import json
import pathlib
import re
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "CATALOG.json"
TOOL_PATH = ROOT / "tools" / "incodafab.py"
EM_DASH = chr(0x2014)
EM_DASH_UTF8 = EM_DASH.encode("utf-8")

CANONICAL_ENTRY_KEYS = (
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
)
CANONICAL_TOP_KEYS = ("schema", "pack_count", "packs")

SIZE_FILE_MAP = {
    "incoda_size": "INCODA.md",
    "incoda_bytes": "INCODA.md",
    "byte0_size": "INCODA.md",
    "byte0_bytes": "INCODA.md",
    "size_bytes": "INCODA.md",
    "manifest_size": "manifest.json",
    "manifest_bytes": "manifest.json",
}

WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")
SHA256_RE = re.compile(r"[0-9a-f]{64}")


def _load_tool():
    try:
        spec = importlib.util.spec_from_file_location(
            "incodafab_host_path_leak_under_test", TOOL_PATH
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


TOOL = _load_tool()
if TOOL is not None:
    SKIP_CASEFOLD = frozenset(str(n).casefold() for n in TOOL.SKIP_DIRS)
else:  # pragma: no cover - tool is part of the repo under test
    SKIP_CASEFOLD = frozenset({".git", "tools", "__pycache__", "docs"})


def order_key(name):
    return (str(name).casefold(), str(name))


def discover_packs(root):
    """Dynamic discovery: top level manifest bearing dirs, tool order."""
    root_p = pathlib.Path(root)
    try:
        children = sorted(root_p.iterdir(), key=lambda p: order_key(p.name))
    except OSError:
        return []
    try:
        root_resolved = root_p.resolve()
    except (OSError, RuntimeError, ValueError):
        root_resolved = root_p
    packs = []
    for child in children:
        try:
            if not child.is_dir():
                continue
            if child.name.casefold() in SKIP_CASEFOLD:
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


def sha256_of(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def est_tokens(data_bytes):
    return max(1, (len(data_bytes) + 3) // 4)


def iter_strings(node, trail="catalog"):
    if isinstance(node, str):
        yield trail, node
    elif isinstance(node, dict):
        for key in node:
            yield from iter_strings(node[key], "%s.%s" % (trail, key))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield from iter_strings(item, "%s[%d]" % (trail, index))


def string_is_host_path(value, root_resolved):
    """True if a structured string value names an absolute host path.

    A lone slash separator in prose (for example a title using " / ")
    is not a path. A token counts when it starts with a slash and
    names at least two segments, or when the value itself starts
    with a POSIX, Windows, UNC, or home relative prefix, or when it
    contains the resolved workspace root.
    """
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
    if text.startswith("\\\\"):
        return True
    for token in text.split():
        if token.startswith("/") and token.count("/") >= 2 and len(token) > 1:
            return True
        if WINDOWS_DRIVE_RE.match(token):
            return True
        if token.startswith("~/") or token.startswith("~\\"):
            return True
    return False


def _check_size_fields(errors, where, mapping, pack_dir):
    for key, value in mapping.items():
        lowered = str(key).lower()
        is_size = "size" in lowered or lowered.endswith("_bytes")
        if not is_size:
            continue
        if type(value) is not int or value < 0:
            errors.append(
                "%s: size field %s must be a non negative int (got %r)"
                % (where, key, value)
            )
            continue
        target_name = SIZE_FILE_MAP.get(lowered)
        if target_name is None:
            continue
        target = pack_dir / target_name
        if not target.is_file():
            errors.append(
                "%s: size field %s names missing file %s" % (where, key, target_name)
            )
            continue
        actual = target.stat().st_size
        if value != actual:
            errors.append(
                "%s: size field %s=%r != live %s size %d"
                % (where, key, value, target_name, actual)
            )


def _bench_count(pack_dir, label):
    path = pack_dir / "bench" / ("%s.jsonl" % label)
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return sum(1 for line in text.splitlines() if line.strip())


def catalog_sync_errors(root, catalog):
    """Return sync error strings for ``catalog`` against tree ``root``.

    An empty list means the catalog is in sync with the discovered
    packs. Every rule appends a distinct, greppable message so a
    mutation test can assert not only detection but also the class
    of drift that was detected.
    """
    errors = []
    root_p = pathlib.Path(root)
    try:
        root_resolved = str(root_p.resolve())
    except (OSError, RuntimeError, ValueError):
        root_resolved = str(root_p)

    if not isinstance(catalog, dict):
        return ["catalog: top level must be a JSON object"]
    if tuple(catalog.keys()) != CANONICAL_TOP_KEYS:
        errors.append(
            "catalog: top level key order %r != stable %r"
            % (tuple(catalog.keys()), CANONICAL_TOP_KEYS)
        )
    packs = catalog.get("packs")
    if not isinstance(packs, list):
        errors.append("catalog: packs must be a list")
        return errors
    pack_count = catalog.get("pack_count")
    if type(pack_count) is not int:
        errors.append("catalog: pack_count must be an int (got %r)" % (pack_count,))
    elif pack_count != len(packs):
        errors.append(
            "catalog: pack_count=%d != number of entries %d"
            % (pack_count, len(packs))
        )

    discovered = discover_packs(root_p)
    discovered_slugs = [p.name for p in discovered]
    if len(packs) != len(discovered_slugs):
        errors.append(
            "catalog: entry count %d != discovered pack count %d"
            % (len(packs), len(discovered_slugs))
        )

    slugs = []
    for index, entry in enumerate(packs):
        if not isinstance(entry, dict):
            errors.append("catalog packs[%d]: entry must be an object" % index)
            continue
        if tuple(entry.keys()) != CANONICAL_ENTRY_KEYS:
            errors.append(
                "catalog packs[%d]: key order %r != stable canonical order"
                % (index, tuple(entry.keys()))
            )
        slug = entry.get("slug")
        if not isinstance(slug, str) or not slug:
            errors.append("catalog packs[%d]: slug must be a non empty string" % index)
            continue
        slugs.append(slug)

    if slugs != sorted(slugs, key=order_key):
        errors.append(
            "catalog: packs are unsorted (expected %r, got %r)"
            % (sorted(slugs, key=order_key), slugs)
        )
    if len(set(slugs)) != len(slugs):
        errors.append("catalog: duplicate slugs in %r" % (slugs,))

    stale = sorted(set(slugs) - set(discovered_slugs))
    missing = sorted(set(discovered_slugs) - set(slugs))
    for slug in stale:
        errors.append("catalog: stale slug %r has no discovered pack" % slug)
    for slug in missing:
        errors.append("catalog: missing pack %r is absent from catalog" % slug)

    # Structured string hygiene over the whole catalog tree.
    for trail, value in iter_strings(catalog):
        if EM_DASH in value:
            errors.append("%s: em dash (U+2014) in string value" % trail)
        if string_is_host_path(value, root_resolved):
            errors.append("%s: absolute host path in string value %r" % (trail, value))

    entries_by_slug = {}
    for entry in packs:
        if isinstance(entry, dict) and isinstance(entry.get("slug"), str):
            entries_by_slug[entry["slug"]] = entry

    for pack_dir in discovered:
        slug = pack_dir.name
        manifest_path = pack_dir / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            errors.append("%s: manifest.json unreadable (%s)" % (slug, exc))
            continue
        if not isinstance(manifest, dict):
            errors.append("%s: manifest.json must be a JSON object" % slug)
            continue
        if manifest.get("slug") != slug:
            errors.append(
                "%s: slug mismatch manifest slug=%r dir=%r"
                % (slug, manifest.get("slug"), slug)
            )
        for trail, value in iter_strings(manifest, "%s.manifest" % slug):
            if EM_DASH in value:
                errors.append("%s: em dash (U+2014) in manifest string value" % trail)
            if string_is_host_path(value, root_resolved):
                errors.append(
                    "%s: absolute host path in manifest value %r" % (trail, value)
                )

        entry = entries_by_slug.get(slug)
        if entry is None:
            continue  # already reported as missing above

        incoda_path = pack_dir / "INCODA.md"
        live_sha = None
        live_tokens = None
        if incoda_path.is_file():
            data = incoda_path.read_bytes()
            live_sha = hashlib.sha256(data).hexdigest()
            live_tokens = est_tokens(data)
            if EM_DASH_UTF8 in data:
                errors.append("%s: em dash (U+2014) in INCODA.md raw bytes" % slug)

        for where, mapping in (("catalog", entry), ("manifest", manifest)):
            _check_size_fields(errors, "%s %s" % (slug, where), mapping, pack_dir)
            sha_val = mapping.get("byte0_sha256")
            if sha_val is not None:
                if not isinstance(sha_val, str) or not SHA256_RE.fullmatch(sha_val):
                    errors.append(
                        "%s %s: byte0_sha256 malformed %r" % (slug, where, sha_val)
                    )
                elif live_sha is not None and sha_val != live_sha:
                    errors.append(
                        "%s %s: byte0_sha256 mismatch sha=%s live=%s"
                        % (slug, where, sha_val, live_sha)
                    )
            for sha_key in ("layers_sha256", "incoda_sha256"):
                extra = mapping.get(sha_key)
                if isinstance(extra, str) and extra and live_sha is not None and extra != live_sha:
                    errors.append(
                        "%s %s: %s mismatch sha=%s live=%s"
                        % (slug, where, sha_key, extra, live_sha)
                    )

        if "byte0_sha256" in entry and "byte0_sha256" in manifest:
            if entry["byte0_sha256"] != manifest["byte0_sha256"]:
                errors.append(
                    "%s: catalog byte0_sha256 != manifest byte0_sha256" % slug
                )

        catalog_tokens = entry.get("tokens_est")
        if catalog_tokens is not None:
            if type(catalog_tokens) is not int:
                errors.append(
                    "%s catalog: tokens_est must be an int (got %r)"
                    % (slug, catalog_tokens)
                )
            elif live_tokens is not None and catalog_tokens != live_tokens:
                errors.append(
                    "%s catalog: tokens_est=%d != live estimate %d"
                    % (slug, catalog_tokens, live_tokens)
                )
            for manifest_key in ("actual_tokens_est", "est_tokens"):
                manifest_tokens = manifest.get(manifest_key)
                if type(manifest_tokens) is int and type(catalog_tokens) is int:
                    if catalog_tokens != manifest_tokens:
                        errors.append(
                            "%s: tokens_est=%d != manifest %s=%d"
                            % (slug, catalog_tokens, manifest_key, manifest_tokens)
                        )
                    break

        for label, field in (("dev", "dev_tasks"), ("unseen", "unseen_tasks")):
            if field not in entry:
                continue
            live_count = _bench_count(pack_dir, label)
            if live_count is not None and entry.get(field) != live_count:
                errors.append(
                    "%s catalog: %s=%r != live bench %s count %d"
                    % (slug, field, entry.get(field), label, live_count)
                )

        # Title and a few mirrored scalars, where the manifest defines
        # them, must agree with the catalog summary (tool defaults: a
        # missing manifest title falls back to the slug and a missing
        # oracle_kind falls back to the empty string).
        mirrored = {
            "title": manifest.get("title", slug),
            "version": manifest.get("version", "1.0.0"),
            "schema": manifest.get("schema", "mogos.incoda/1"),
            "domain": manifest.get("domain", ""),
            "oracle_kind": manifest.get("oracle_kind", ""),
            "status": manifest.get("status", "candidate"),
        }
        for field, expected in mirrored.items():
            if field in entry and entry.get(field) != expected:
                errors.append(
                    "%s catalog: %s=%r != manifest %r"
                    % (slug, field, entry.get(field), expected)
                )
    return errors


def make_pack(root, slug):
    """Create one synthetic pack with self consistent sha and counts."""
    pack_dir = pathlib.Path(root) / slug
    pack_dir.mkdir(parents=True)
    incoda_text = (
        "[INCODA-PREFIX: %s | synthetic]\nBody text for %s.\n[INCODA-END]\n"
        % (slug, slug)
    )
    data = incoda_text.encode("utf-8")
    (pack_dir / "INCODA.md").write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    tokens = est_tokens(data)
    bench_dir = pack_dir / "bench"
    bench_dir.mkdir()
    for label in ("dev", "unseen"):
        lines = [
            json.dumps(
                {"id": "%s-%s-%d" % (slug, label, n), "prompt": "task %d" % n,
                 "oracle_kind": "json_schema"}
            )
            for n in range(2)
        ]
        (bench_dir / ("%s.jsonl" % label)).write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
    manifest = {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Synthetic %s" % slug,
        "version": "1.0.0",
        "tier": "full",
        "domain": "synthetic",
        "oracle_kind": "json_schema",
        "status": "candidate",
        "byte0_sha256": sha,
        "layers_sha256": sha,
        "actual_tokens_est": tokens,
        "metrics": {},
        "used_by": [],
    }
    (pack_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def build_entry(pack_dir, manifest):
    data = (pack_dir / "INCODA.md").read_bytes()
    entry = {}
    values = {
        "slug": pack_dir.name,
        "title": manifest.get("title", pack_dir.name),
        "version": manifest.get("version", "1.0.0"),
        "schema": manifest.get("schema", "mogos.incoda/1"),
        "tier": manifest.get("tier", "full"),
        "has_layers": (pack_dir / "layers").is_dir(),
        "domain": manifest.get("domain", ""),
        "oracle_kind": manifest.get("oracle_kind", ""),
        "tokens_est": est_tokens(data),
        "byte0_sha256": hashlib.sha256(data).hexdigest(),
        "dev_tasks": _bench_count(pack_dir, "dev") or 0,
        "unseen_tasks": _bench_count(pack_dir, "unseen") or 0,
        "status": manifest.get("status", "candidate"),
        "metrics": manifest.get("metrics") or {},
        "used_by": manifest.get("used_by") or [],
    }
    for key in CANONICAL_ENTRY_KEYS:
        entry[key] = values[key]
    return entry


def build_catalog(root):
    entries = []
    for pack_dir in discover_packs(pathlib.Path(root)):
        manifest = json.loads(
            (pack_dir / "manifest.json").read_text(encoding="utf-8")
        )
        entries.append(build_entry(pack_dir, manifest))
    return {
        "schema": "mogos.incoda-catalog/2",
        "pack_count": len(entries),
        "packs": entries,
    }


class LiveCatalogCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assertTrue(
            CATALOG_PATH.is_file(), "missing catalog: %s" % CATALOG_PATH
        )
        cls.raw_bytes = CATALOG_PATH.read_bytes()
        cls.raw_text = cls.raw_bytes.decode("utf-8")
        cls.catalog = json.loads(cls.raw_text)
        cls.pack_dirs = discover_packs(ROOT)
        cls.entries_by_slug = {
            e["slug"]: e
            for e in cls.catalog.get("packs", [])
            if isinstance(e, dict) and isinstance(e.get("slug"), str)
        }


class TestLiveCatalogSync(LiveCatalogCase):
    def test_dynamic_discovery_nonempty_and_mirrors_tool(self):
        self.assertTrue(self.pack_dirs, "dynamic discovery found no packs")
        if TOOL is not None:
            real = [p.name for p in TOOL.discover_packs(ROOT)]
            self.assertEqual([p.name for p in self.pack_dirs], real)

    def test_no_hardcoded_count__three_way_agreement(self):
        discovered = len(self.pack_dirs)
        self.assertEqual(len(self.catalog["packs"]), discovered)
        self.assertEqual(self.catalog.get("pack_count"), discovered)
        self.assertIs(type(self.catalog.get("pack_count")), int)

    def test_slug_directory_manifest_agreement(self):
        for pack_dir in self.pack_dirs:
            with self.subTest(slug=pack_dir.name):
                manifest = json.loads(
                    (pack_dir / "manifest.json").read_text(encoding="utf-8")
                )
                self.assertEqual(manifest.get("slug"), pack_dir.name)
                self.assertIn(pack_dir.name, self.entries_by_slug)
                self.assertEqual(
                    self.entries_by_slug[pack_dir.name].get("slug"), pack_dir.name
                )

    def test_stable_sorted_slug_and_key_ordering(self):
        slugs = [e.get("slug") for e in self.catalog["packs"]]
        self.assertEqual(slugs, [p.name for p in self.pack_dirs])
        self.assertEqual(slugs, sorted(slugs, key=order_key))
        self.assertEqual(tuple(self.catalog.keys()), CANONICAL_TOP_KEYS)
        for entry in self.catalog["packs"]:
            with self.subTest(slug=entry.get("slug")):
                self.assertEqual(tuple(entry.keys()), CANONICAL_ENTRY_KEYS)

    def test_sha_tokens_and_counts_match_live_files(self):
        self.assertEqual(catalog_sync_errors(ROOT, self.catalog), [])
        for pack_dir in self.pack_dirs:
            with self.subTest(slug=pack_dir.name):
                entry = self.entries_by_slug[pack_dir.name]
                data = (pack_dir / "INCODA.md").read_bytes()
                live_sha = hashlib.sha256(data).hexdigest()
                self.assertEqual(entry.get("byte0_sha256"), live_sha)
                self.assertEqual(entry.get("tokens_est"), est_tokens(data))
                for label, field in (("dev", "dev_tasks"), ("unseen", "unseen_tasks")):
                    bench = pack_dir / "bench" / ("%s.jsonl" % label)
                    if bench.is_file():
                        live = sum(
                            1
                            for ln in bench.read_text(encoding="utf-8").splitlines()
                            if ln.strip()
                        )
                        self.assertEqual(entry.get(field), live)

    def test_no_em_dash_in_catalog_or_live_pack_files(self):
        self.assertNotIn(EM_DASH, self.raw_text)
        self.assertNotIn(EM_DASH_UTF8, self.raw_bytes)
        offenders = []
        for pack_dir in self.pack_dirs:
            targets = [pack_dir / "manifest.json", pack_dir / "INCODA.md"]
            layers_dir = pack_dir / "layers"
            if layers_dir.is_dir():
                targets.extend(sorted(layers_dir.glob("*.md")))
            bench_dir = pack_dir / "bench"
            if bench_dir.is_dir():
                targets.extend(sorted(bench_dir.glob("*.jsonl")))
            for target in targets:
                if target.is_file() and EM_DASH_UTF8 in target.read_bytes():
                    offenders.append(str(target.relative_to(ROOT)))
        self.assertEqual(offenders, [], "U+2014 raw bytes in live pack files")

    def test_no_host_path_leaks_in_catalog_or_live_pack_files(self):
        root_str = str(ROOT.resolve())
        self.assertNotIn(root_str, self.raw_text)
        if TOOL is not None:
            self.assertEqual(
                TOOL._find_host_specific_leaks(self.raw_text, [ROOT]),
                [],
                "tool leak finder flagged CATALOG.json",
            )
        structured = [
            (trail, value)
            for trail, value in iter_strings(self.catalog)
            if string_is_host_path(value, root_str)
        ]
        self.assertEqual(structured, [], "host paths in catalog string values")
        offenders = []
        for pack_dir in self.pack_dirs:
            targets = [pack_dir / "manifest.json", pack_dir / "INCODA.md"]
            layers_dir = pack_dir / "layers"
            if layers_dir.is_dir():
                targets.extend(sorted(layers_dir.glob("*.md")))
            bench_dir = pack_dir / "bench"
            if bench_dir.is_dir():
                targets.extend(sorted(bench_dir.glob("*.jsonl")))
            for target in targets:
                if not target.is_file():
                    continue
                text = target.read_text(encoding="utf-8", errors="replace")
                if root_str + "/" in text or (root_str + "\\") in text:
                    offenders.append("%s: workspace root" % target)
                if TOOL is not None:
                    leaks = TOOL._find_host_specific_leaks(text, [ROOT])
                    if leaks:
                        offenders.append(
                            "%s: %r" % (target.relative_to(ROOT), leaks[:2])
                        )
        self.assertEqual(offenders, [], "host path leaks in live pack files")


class TestSyntheticMutationDetection(unittest.TestCase):
    """Each mutation runs on a fresh tempfile tree and must be caught."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)
        for slug in ("alpha-pack", "beta-pack", "gamma-pack"):
            make_pack(self.root, slug)
        self.catalog = build_catalog(self.root)

    def errors_for(self, catalog):
        return catalog_sync_errors(self.root, catalog)

    def test_clean_synthetic_catalog_has_no_errors(self):
        self.assertEqual(self.errors_for(self.catalog), [])
        discovered = [p.name for p in discover_packs(self.root)]
        self.assertEqual(discovered, ["alpha-pack", "beta-pack", "gamma-pack"])
        self.assertEqual(self.catalog["pack_count"], len(discovered))

    def test_stale_slug_mutation_detected(self):
        mutated = copy.deepcopy(self.catalog)
        mutated["packs"][0]["slug"] = "stale-ghost-pack"
        errors = self.errors_for(mutated)
        self.assertTrue(errors, "stale slug mutation was not detected")
        joined = "\n".join(errors)
        self.assertIn("stale", joined)
        self.assertIn("missing", joined)

    def test_manifest_slug_drift_detected(self):
        manifest_path = self.root / "beta-pack" / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["slug"] = "renamed-elsewhere"
        manifest_path.write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        errors = self.errors_for(self.catalog)
        self.assertTrue(any("slug mismatch" in e for e in errors), errors)

    def test_missing_pack_mutation_detected(self):
        mutated = copy.deepcopy(self.catalog)
        mutated["packs"] = [
            e for e in mutated["packs"] if e["slug"] != "beta-pack"
        ]
        mutated["pack_count"] = len(mutated["packs"])
        errors = self.errors_for(mutated)
        self.assertTrue(errors, "missing pack mutation was not detected")
        self.assertTrue(
            any("missing" in e and "beta-pack" in e for e in errors), errors
        )

    def test_extra_pack_on_disk_detected(self):
        make_pack(self.root, "delta-pack")
        errors = self.errors_for(self.catalog)
        self.assertTrue(errors, "extra on disk pack was not detected")
        self.assertTrue(
            any("missing" in e and "delta-pack" in e for e in errors), errors
        )

    def test_extra_catalog_entry_detected(self):
        mutated = copy.deepcopy(self.catalog)
        ghost = copy.deepcopy(mutated["packs"][0])
        ghost["slug"] = "ghost-pack"
        mutated["packs"] = sorted(
            mutated["packs"] + [ghost], key=lambda e: order_key(e["slug"])
        )
        mutated["pack_count"] = len(mutated["packs"])
        errors = self.errors_for(mutated)
        self.assertTrue(errors, "extra catalog entry was not detected")
        self.assertTrue(
            any("stale" in e and "ghost-pack" in e for e in errors), errors
        )

    def test_unsorted_packs_detected(self):
        mutated = copy.deepcopy(self.catalog)
        mutated["packs"] = list(reversed(mutated["packs"]))
        errors = self.errors_for(mutated)
        self.assertTrue(any("unsorted" in e for e in errors), errors)

    def test_corrupted_byte0_sha_detected(self):
        mutated = copy.deepcopy(self.catalog)
        mutated["packs"][1]["byte0_sha256"] = "0" * 64
        errors = self.errors_for(mutated)
        self.assertTrue(any("byte0_sha256 mismatch" in e for e in errors), errors)

    def test_corrupted_tokens_est_detected(self):
        mutated = copy.deepcopy(self.catalog)
        mutated["packs"][1]["tokens_est"] = int(mutated["packs"][1]["tokens_est"]) + 7
        errors = self.errors_for(mutated)
        self.assertTrue(any("tokens_est" in e for e in errors), errors)

    def test_size_field_where_present_matches_live_file(self):
        # A correct size field is accepted and a wrong one is caught.
        pack_dir = self.root / "alpha-pack"
        live_size = (pack_dir / "INCODA.md").stat().st_size
        good = copy.deepcopy(self.catalog)
        # Insert after the canonical keys by rebuilding the entry dict
        # with the extra key appended; detector reports key order, so
        # instead verify size logic through a manifest size field.
        manifest_path = pack_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["incoda_size"] = live_size
        manifest_path.write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        self.assertEqual(self.errors_for(good), [])
        manifest["incoda_size"] = live_size + 13
        manifest_path.write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        errors = self.errors_for(good)
        self.assertTrue(any("size field" in e for e in errors), errors)

    def test_injected_absolute_host_path_detected(self):
        mutated = copy.deepcopy(self.catalog)
        mutated["packs"][0]["title"] = "Leaked %s/alpha-pack" % self.root
        errors = self.errors_for(mutated)
        self.assertTrue(any("host path" in e for e in errors), errors)
        home_leak = copy.deepcopy(self.catalog)
        home_leak["packs"][0]["title"] = "see /home/someuser/secret/file"
        errors = self.errors_for(home_leak)
        self.assertTrue(any("host path" in e for e in errors), errors)

    def test_injected_em_dash_detected(self):
        mutated = copy.deepcopy(self.catalog)
        mutated["packs"][0]["title"] = "Title with %s dash" % EM_DASH
        errors = self.errors_for(mutated)
        self.assertTrue(any("em dash" in e for e in errors), errors)

    def test_detector_is_deterministic(self):
        first = self.errors_for(self.catalog)
        second = self.errors_for(copy.deepcopy(self.catalog))
        self.assertEqual(first, second)
        self.assertEqual(first, [])


class TestHostPathHelperBoundaries(unittest.TestCase):
    def test_relative_prose_is_not_flagged(self):
        for value in ("", "alpha-pack", "docs/guides/setup.md", "a / b title"):
            with self.subTest(value=value):
                self.assertFalse(
                    string_is_host_path(value, "/definitely/not/the/root")
                )

    def test_absolute_forms_are_flagged(self):
        cases = [
            "/absolute/path/file",
            "~/home/secret",
            "C:\\Users\\someone\\file",
            "\\\\server\\share\\file",
            "prose with /abs/path/inside it",
        ]
        for value in cases:
            with self.subTest(value=value):
                self.assertTrue(
                    string_is_host_path(value, "/definitely/not/the/root")
                )

    def test_workspace_root_substring_is_flagged(self):
        self.assertTrue(
            string_is_host_path("prefix /tmp/example-workspace/file", "/tmp/example-workspace")
        )


if __name__ == "__main__":
    unittest.main()
