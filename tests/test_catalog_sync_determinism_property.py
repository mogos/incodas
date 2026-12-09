"""CATALOG.json canonical determinism property tests (distinct suite).

This suite complements tests/test_catalog_sync_invariants.py and
tests/test_catalog_sync_host_path_leak.py by focusing only on canonical
determinism, exercised on tempfile copies. The live CATALOG.json is
read only here; every mutation, shuffle, and re-serialization happens
on a copy inside a temporary directory.

Covered laws:

- Slug set derived dynamically at test time from top-level
  manifest.json discovery (mirroring tools/incodafab.py
  discover_packs, including its skip list) equals the catalog slug
  set. No pack count and no slug list is hardcoded anywhere.
- Catalog entries are sorted by slug under the tool order key
  (casefolded name, then name), duplicate slugs are detected by a
  canonical detector, and seeded shuffles restore byte-for-byte
  after sorting.
- Re-serializing with sorted keys is byte-stable: applying the
  sorted canonical form twice, or parsing and re-serializing,
  yields identical bytes. The live file itself uses insertion
  order with two-space indent and sorted-keys canonicalization is
  the order-insensitive comparison form, so a key-order permutation
  changes preserve-order bytes but not sorted canonical bytes.
- Trailing newline and whitespace normalization match the live
  file convention: exactly one final LF, LF only, no BOM, no
  trailing whitespace on any line, even (two-space) indentation,
  and no leading or trailing whitespace inside string values.
- No entry contains an absolute host path (POSIX, Windows drive,
  UNC, or home-relative, including the resolved workspace root)
  and no entry contains U+2014 (chr(8212)).

Stdlib only, unittest only, seeded randomness only, no imports
from other test files.
"""

import copy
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
EM_DASH = chr(8212)
EM_DASH_UTF8 = EM_DASH.encode("utf-8")
SEED = 20261209

WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")


def _load_tool():
    try:
        spec = importlib.util.spec_from_file_location(
            "incodafab_catalog_determinism_under_test", TOOL_PATH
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
    SKIP_CASEFOLD = frozenset({".git", "tools", "__pycache__", "docs", "_star"})


def order_key(name):
    return (str(name).casefold(), str(name))


def discover_manifest_packs(root):
    """Dynamic discovery: top-level manifest-bearing dirs, tool order."""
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


def slugs_of(catalog):
    packs = catalog.get("packs") if isinstance(catalog, dict) else None
    if not isinstance(packs, list):
        return []
    return [
        entry.get("slug") if isinstance(entry, dict) else None for entry in packs
    ]


def duplicate_slugs(catalog):
    seen = set()
    duplicates = []
    for slug in slugs_of(catalog):
        if slug in seen and slug not in duplicates:
            duplicates.append(slug)
        seen.add(slug)
    return duplicates


def is_sorted_by_slug(catalog):
    slugs = slugs_of(catalog)
    if any(not isinstance(s, str) for s in slugs):
        return False
    return slugs == sorted(slugs, key=order_key)


def sorted_copy(catalog):
    result = copy.deepcopy(catalog)
    packs = result.get("packs") if isinstance(result, dict) else None
    if isinstance(packs, list):
        result["packs"] = sorted(
            packs,
            key=lambda e: order_key(e.get("slug", "")) if isinstance(e, dict) else ("", ""),
        )
    return result


def preserve_bytes(data):
    """Live-file convention: insertion order, indent 2, one final LF."""
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def sorted_canonical_bytes(data):
    """Order-insensitive canonical form: sorted keys, indent 2, one LF."""
    return (
        json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    ).encode("utf-8")


def canonical_catalog_bytes(data):
    """Canonical form with packs also sorted by slug before dumping."""
    return sorted_canonical_bytes(sorted_copy(data))


def whitespace_issues(raw):
    issues = []
    if raw.startswith(b"\xef\xbb\xbf"):
        issues.append("bom_present")
    if b"\r" in raw:
        issues.append("cr_present")
    if not raw.endswith(b"\n"):
        issues.append("missing_final_lf")
    elif raw.endswith(b"\n\n"):
        issues.append("multiple_final_lf")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        issues.append("not_utf8")
        return issues
    for line in text.split("\n"):
        bare = line[:-1] if line.endswith("\r") else line
        if bare != bare.rstrip(" \t"):
            issues.append("trailing_whitespace_line")
            break
    return issues


def iter_strings(node, trail="catalog"):
    if isinstance(node, str):
        yield trail, node
    elif isinstance(node, dict):
        for key in node:
            yield "%s.key" % trail, str(key)
            yield from iter_strings(node[key], "%s.%s" % (trail, key))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield from iter_strings(item, "%s[%d]" % (trail, index))


def string_is_host_path(value, root_resolved):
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


class CatalogDeterminismFixture(unittest.TestCase):
    def setUp(self):
        self.assertTrue(CATALOG_PATH.is_file(), "missing catalog: %s" % CATALOG_PATH)
        self.raw_bytes = CATALOG_PATH.read_bytes()
        self.raw_text = self.raw_bytes.decode("utf-8")
        self.catalog = json.loads(self.raw_text)
        self.assertIsInstance(self.catalog, dict, "catalog top level must be object")
        self.assertIsInstance(self.catalog.get("packs"), list, "packs must be list")
        self.pack_dirs = discover_manifest_packs(ROOT)
        self.discovered_slugs = [p.name for p in self.pack_dirs]
        self.catalog_slugs = slugs_of(self.catalog)
        try:
            self.root_resolved = str(ROOT.resolve())
        except (OSError, RuntimeError, ValueError):
            self.root_resolved = str(ROOT)

    def write_copy(self, directory, name, data_bytes):
        path = pathlib.Path(directory) / name
        path.write_bytes(data_bytes)
        return path

    def shuffled_catalog(self, seed):
        data = copy.deepcopy(self.catalog)
        random.Random(seed).shuffle(data["packs"])
        return data


class TestLiveCanonicalConvention(CatalogDeterminismFixture):
    """Live file bytes already follow the canonical conventions."""

    def test_discovery_nonempty_and_mirrors_real_tool(self):
        self.assertTrue(self.pack_dirs, "dynamic discovery found no packs")
        if TOOL is not None:
            real = [p.name for p in TOOL.discover_packs(ROOT)]
            self.assertEqual(self.discovered_slugs, real)

    def test_slug_set_dynamic_equals_catalog_with_no_hardcoded_count(self):
        self.assertEqual(set(self.catalog_slugs), set(self.discovered_slugs))
        self.assertEqual(len(self.catalog_slugs), len(self.discovered_slugs))
        self.assertEqual(self.catalog.get("pack_count"), len(self.catalog["packs"]))
        self.assertEqual(self.catalog.get("pack_count"), len(self.discovered_slugs))
        self.assertIs(type(self.catalog.get("pack_count")), int)

    def test_entries_sorted_by_slug_tool_order(self):
        self.assertTrue(
            is_sorted_by_slug(self.catalog),
            "catalog slugs not sorted by (casefold, name): %r" % (self.catalog_slugs,),
        )
        self.assertEqual(
            self.catalog_slugs, sorted(self.catalog_slugs, key=order_key)
        )

    def test_no_duplicate_slugs_live(self):
        self.assertEqual(duplicate_slugs(self.catalog), [])
        self.assertEqual(len(self.catalog_slugs), len(set(self.catalog_slugs)))

    def test_entry_key_order_uniform_across_entries(self):
        key_orders = {tuple(entry.keys()) for entry in self.catalog["packs"]}
        self.assertEqual(
            len(key_orders), 1, "entry key orders diverge: %r" % (key_orders,)
        )
        top_keys = tuple(self.catalog.keys())
        self.assertEqual(set(top_keys), {"schema", "pack_count", "packs"})

    def test_preserve_order_reserialize_byte_identical_on_tempfile_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy_path = self.write_copy(tmp, "CATALOG.json", self.raw_bytes)
            parsed = json.loads(copy_path.read_text(encoding="utf-8"))
            out_path = self.write_copy(tmp, "again.json", preserve_bytes(parsed))
            self.assertEqual(out_path.read_bytes(), copy_path.read_bytes())
            self.assertEqual(out_path.read_bytes(), self.raw_bytes)

    def test_sorted_keys_reserialize_byte_stable_double_apply(self):
        first = sorted_canonical_bytes(self.catalog)
        second = sorted_canonical_bytes(json.loads(first.decode("utf-8")))
        self.assertEqual(first, second)
        with tempfile.TemporaryDirectory() as tmp:
            p1 = self.write_copy(tmp, "sorted1.json", first)
            reparsed = json.loads(p1.read_text(encoding="utf-8"))
            p2 = self.write_copy(tmp, "sorted2.json", sorted_canonical_bytes(reparsed))
            self.assertEqual(p1.read_bytes(), p2.read_bytes())

    def test_sorted_reserialize_parse_roundtrip_structural_equality(self):
        canonical = sorted_canonical_bytes(self.catalog)
        reparsed = json.loads(canonical.decode("utf-8"))
        self.assertEqual(reparsed, self.catalog)
        self.assertEqual(sorted_canonical_bytes(reparsed), canonical)

    def test_preserve_reserialize_parse_roundtrip_byte_stable(self):
        first = preserve_bytes(self.catalog)
        reparsed = json.loads(first.decode("utf-8"))
        self.assertEqual(reparsed, self.catalog)
        self.assertEqual(list(reparsed.keys()), list(self.catalog.keys()))
        self.assertEqual(preserve_bytes(reparsed), first)

    def test_normalization_idempotent_thrice_both_forms(self):
        preserve_once = preserve_bytes(self.catalog)
        preserve_thrice = preserve_once
        sorted_thrice = sorted_canonical_bytes(self.catalog)
        for _ in range(3):
            preserve_thrice = preserve_bytes(
                json.loads(preserve_thrice.decode("utf-8"))
            )
            sorted_thrice = sorted_canonical_bytes(
                json.loads(sorted_thrice.decode("utf-8"))
            )
        self.assertEqual(preserve_thrice, preserve_once)
        self.assertEqual(preserve_thrice, self.raw_bytes)
        self.assertEqual(sorted_thrice, sorted_canonical_bytes(self.catalog))

    def test_exactly_one_trailing_lf(self):
        self.assertTrue(self.raw_bytes.endswith(b"\n"))
        self.assertFalse(self.raw_bytes.endswith(b"\n\n"))
        self.assertEqual(whitespace_issues(self.raw_bytes), [])

    def test_no_cr_no_bom_no_trailing_whitespace_lines(self):
        self.assertNotIn(b"\r", self.raw_bytes)
        self.assertFalse(self.raw_bytes.startswith(b"\xef\xbb\xbf"))
        for line in self.raw_text.split("\n"):
            self.assertEqual(line, line.rstrip(" \t"), "trailing ws in %r" % line[:60])

    def test_two_space_indent_even_levels(self):
        lines = self.raw_text.split("\n")
        self.assertTrue(lines[1].startswith('  "'), "second line must be indent 2")
        for line in lines:
            if not line.strip():
                continue
            indent = len(line) - len(line.lstrip(" "))
            self.assertEqual(indent % 2, 0, "odd indent in line: %r" % line[:60])

    def test_no_em_dash_raw_or_in_strings(self):
        self.assertNotIn(EM_DASH_UTF8, self.raw_bytes)
        self.assertNotIn(EM_DASH, self.raw_text)
        offenders = [
            trail for trail, value in iter_strings(self.catalog) if EM_DASH in value
        ]
        self.assertEqual(offenders, [])

    def test_no_absolute_host_paths_in_any_string(self):
        offenders = [
            (trail, value)
            for trail, value in iter_strings(self.catalog)
            if string_is_host_path(value, self.root_resolved)
        ]
        self.assertEqual(offenders, [])
        if TOOL is not None and hasattr(TOOL, "_find_host_specific_leaks"):
            leaks = TOOL._find_host_specific_leaks(self.raw_text, [ROOT])
            self.assertEqual(leaks, [])

    def test_no_string_value_padded_with_whitespace(self):
        padded = [
            (trail, value)
            for trail, value in iter_strings(self.catalog)
            if value != value.strip()
        ]
        self.assertEqual(padded, [])

    def test_scalar_types_survive_sorted_reserialize(self):
        reparsed = json.loads(sorted_canonical_bytes(self.catalog).decode("utf-8"))
        self.assertEqual(type(reparsed.get("pack_count")), int)
        for before, after in zip(self.catalog["packs"], reparsed["packs"]):
            self.assertEqual(type(after.get("has_layers")), type(before.get("has_layers")))
            self.assertEqual(type(after.get("tokens_est")), type(before.get("tokens_est")))
            for key in before.get("metrics", {}):
                self.assertEqual(
                    type(after["metrics"][key]),
                    type(before["metrics"][key]),
                    "metric %s type changed" % key,
                )


class TestTempfileMutationDeterminism(CatalogDeterminismFixture):
    """Mutations on tempfile copies must be detected or normalized."""

    def test_duplicate_slug_appended_detected(self):
        mutated = copy.deepcopy(self.catalog)
        mutated["packs"].append(copy.deepcopy(mutated["packs"][0]))
        dup = duplicate_slugs(mutated)
        self.assertEqual(dup, [self.catalog_slugs[0]])
        self.assertNotEqual(
            len(slugs_of(mutated)), len(set(slugs_of(mutated)))
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_copy(tmp, "CATALOG.json", preserve_bytes(mutated))
            reparsed = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(duplicate_slugs(reparsed), dup)

    def test_duplicate_slug_detected_after_seeded_shuffle(self):
        for seed in (SEED, SEED + 1, SEED + 7):
            with self.subTest(seed=seed):
                mutated = self.shuffled_catalog(seed)
                mutated["packs"].append(copy.deepcopy(mutated["packs"][0]))
                self.assertEqual(len(duplicate_slugs(mutated)), 1)

    def test_unsorted_swap_detected_and_sort_restores(self):
        self.assertGreaterEqual(len(self.catalog["packs"]), 2)
        mutated = copy.deepcopy(self.catalog)
        mutated["packs"][0], mutated["packs"][1] = (
            mutated["packs"][1],
            mutated["packs"][0],
        )
        self.assertFalse(is_sorted_by_slug(mutated))
        self.assertTrue(is_sorted_by_slug(sorted_copy(mutated)))
        self.assertEqual(
            preserve_bytes(sorted_copy(mutated)), self.raw_bytes
        )

    def test_seeded_shuffle_sorted_restore_preserve_bytes_equal_live(self):
        for seed in (SEED, SEED + 3, SEED + 11):
            with self.subTest(seed=seed):
                shuffled = self.shuffled_catalog(seed)
                with tempfile.TemporaryDirectory() as tmp:
                    path = self.write_copy(
                        tmp, "CATALOG.json", preserve_bytes(shuffled)
                    )
                    reparsed = json.loads(path.read_text(encoding="utf-8"))
                    restored = preserve_bytes(sorted_copy(reparsed))
                    self.assertEqual(restored, self.raw_bytes)

    def test_seeded_shuffle_canonical_catalog_bytes_equal_live(self):
        live_canonical = canonical_catalog_bytes(self.catalog)
        for seed in (SEED, SEED + 5):
            with self.subTest(seed=seed):
                shuffled = self.shuffled_catalog(seed)
                self.assertEqual(canonical_catalog_bytes(shuffled), live_canonical)

    def test_key_order_permutation_changes_preserve_but_not_sorted(self):
        mutated = copy.deepcopy(self.catalog)
        rebuilt = []
        for entry in mutated["packs"]:
            rebuilt.append({key: entry[key] for key in reversed(list(entry.keys()))})
        mutated["packs"] = rebuilt
        self.assertNotEqual(preserve_bytes(mutated), self.raw_bytes)
        self.assertEqual(
            sorted_canonical_bytes(mutated), sorted_canonical_bytes(self.catalog)
        )
        self.assertEqual(mutated, self.catalog)

    def test_crlf_and_trailing_ws_detected_but_canonical_equal(self):
        mutated_text = self.raw_text.replace("\n", "\r\n")
        lines = mutated_text.split("\r\n")
        lines[1] = lines[1] + "  "
        mutated_text = "\r\n".join(lines)
        issues = whitespace_issues(mutated_text.encode("utf-8"))
        self.assertIn("cr_present", issues)
        self.assertIn("trailing_whitespace_line", issues)
        reparsed = json.loads(mutated_text)
        self.assertEqual(
            sorted_canonical_bytes(reparsed), sorted_canonical_bytes(self.catalog)
        )
        self.assertEqual(preserve_bytes(reparsed), self.raw_bytes)

    def test_double_trailing_newline_detected_and_normalized(self):
        mutated = self.raw_bytes + b"\n"
        self.assertIn("multiple_final_lf", whitespace_issues(mutated))
        reparsed = json.loads(mutated.decode("utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_copy(tmp, "CATALOG.json", preserve_bytes(reparsed))
            self.assertEqual(path.read_bytes(), self.raw_bytes)

    def test_missing_final_newline_detected_and_normalized(self):
        mutated = self.raw_bytes.rstrip(b"\n")
        self.assertIn("missing_final_lf", whitespace_issues(mutated))
        reparsed = json.loads(mutated.decode("utf-8"))
        self.assertEqual(preserve_bytes(reparsed), self.raw_bytes)

    def test_compact_separators_differ_from_live_but_parse_equal(self):
        compact = (
            json.dumps(self.catalog, ensure_ascii=False, separators=(",", ":")) + "\n"
        ).encode("utf-8")
        self.assertNotEqual(compact, self.raw_bytes)
        self.assertEqual(json.loads(compact.decode("utf-8")), self.catalog)
        self.assertEqual(
            sorted_canonical_bytes(json.loads(compact.decode("utf-8"))),
            sorted_canonical_bytes(self.catalog),
        )

    def test_removed_entry_slug_set_drift_named(self):
        mutated = copy.deepcopy(self.catalog)
        removed_slug = mutated["packs"][0]["slug"]
        del mutated["packs"][0]
        self.assertEqual(
            set(self.discovered_slugs) - set(slugs_of(mutated)), {removed_slug}
        )
        self.assertNotEqual(set(slugs_of(mutated)), set(self.discovered_slugs))

    def test_extra_synthetic_entry_slug_set_drift_named(self):
        extra = "zzzz-synthetic-extra"
        suffix = 0
        while extra in set(self.discovered_slugs):
            suffix += 1
            extra = "zzzz-synthetic-extra-%d" % suffix
        mutated = copy.deepcopy(self.catalog)
        entry = copy.deepcopy(mutated["packs"][-1])
        entry["slug"] = extra
        mutated["packs"].append(entry)
        mutated["packs"] = sorted_copy(mutated)["packs"]
        self.assertEqual(set(slugs_of(mutated)) - set(self.discovered_slugs), {extra})
        self.assertTrue(is_sorted_by_slug(mutated))

    def test_host_path_injection_detected_in_tempfile_copy(self):
        for payload in (
            self.root_resolved + "/secret/token",
            "/home/someone/secret/token",
            "/root/secret/token",
            "C:\\Users\\someone\\secret",
            "~/secret/token",
        ):
            with self.subTest(payload=payload):
                mutated = copy.deepcopy(self.catalog)
                mutated["packs"][0]["title"] = "prefix " + payload + " suffix"
                offenders = [
                    value
                    for _trail, value in iter_strings(mutated)
                    if string_is_host_path(value, self.root_resolved)
                ]
                self.assertTrue(offenders, "host path not detected: %r" % payload)
                with tempfile.TemporaryDirectory() as tmp:
                    path = self.write_copy(
                        tmp, "CATALOG.json", preserve_bytes(mutated)
                    )
                    text = path.read_text(encoding="utf-8")
                    self.assertIn("secret", text)
                    if TOOL is not None and hasattr(TOOL, "_find_host_specific_leaks"):
                        if payload.startswith("/") and not payload.startswith("~/"):
                            self.assertTrue(
                                TOOL._find_host_specific_leaks(text, [ROOT])
                            )

    def test_em_dash_injection_detected_in_tempfile_copy(self):
        mutated = copy.deepcopy(self.catalog)
        mutated["packs"][0]["title"] = "bad" + EM_DASH + "title"
        blob = preserve_bytes(mutated)
        self.assertIn(EM_DASH_UTF8, blob)
        offenders = [
            trail for trail, value in iter_strings(mutated) if EM_DASH in value
        ]
        self.assertTrue(offenders)
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_copy(tmp, "CATALOG.json", blob)
            self.assertIn(EM_DASH_UTF8, path.read_bytes())
            reparsed = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                [t for t, v in iter_strings(reparsed) if EM_DASH in v], offenders
            )

    def test_synthetic_tree_discovery_sorted_and_skip_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for name in ("pack-b", "pack-a", "tools", "docs", ".hidden", "nomani"):
                directory = root / name
                directory.mkdir()
                if name != "nomani":
                    (directory / "manifest.json").write_text("{}", encoding="utf-8")
            (root / "manifest.json").write_text("{}", encoding="utf-8")
            found = [p.name for p in discover_manifest_packs(root)]
            self.assertEqual(found, ["pack-a", "pack-b"])
            if TOOL is not None:
                real = [p.name for p in TOOL.discover_packs(root)]
                self.assertEqual(found, real)

    def test_synthetic_catalog_from_discovery_reserialize_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for name in ("pack-b", "pack-a"):
                directory = root / name
                directory.mkdir()
                (directory / "manifest.json").write_text("{}", encoding="utf-8")
            slugs = [p.name for p in discover_manifest_packs(root)]
            synthetic = {
                "schema": "test/schema",
                "pack_count": len(slugs),
                "packs": [{"slug": s} for s in slugs],
            }
            first = canonical_catalog_bytes(synthetic)
            reparsed = json.loads(first.decode("utf-8"))
            self.assertEqual(canonical_catalog_bytes(reparsed), first)
            self.assertEqual(slugs_of(reparsed), slugs)
            self.assertEqual(duplicate_slugs(reparsed), [])
            self.assertTrue(is_sorted_by_slug(reparsed))
            path = self.write_copy(tmp, "CATALOG.json", first)
            self.assertEqual(path.read_bytes(), first)

    def test_non_ascii_synthetic_string_canonical_roundtrip(self):
        synthetic = {
            "schema": "test/schema",
            "pack_count": 1,
            "packs": [{"slug": "pack-a", "title": "caf\u00e9"}],
        }
        first = sorted_canonical_bytes(synthetic)
        reparsed = json.loads(first.decode("utf-8"))
        self.assertEqual(reparsed, synthetic)
        self.assertEqual(sorted_canonical_bytes(reparsed), first)
        self.assertNotIn(EM_DASH_UTF8, first)

    def test_tempfile_copy_both_forms_parse_to_same_structure(self):
        with tempfile.TemporaryDirectory() as tmp:
            live_copy = self.write_copy(tmp, "live.json", self.raw_bytes)
            sorted_copy_path = self.write_copy(
                tmp, "sorted.json", sorted_canonical_bytes(self.catalog)
            )
            live_parsed = json.loads(live_copy.read_text(encoding="utf-8"))
            sorted_parsed = json.loads(sorted_copy_path.read_text(encoding="utf-8"))
            self.assertEqual(live_parsed, sorted_parsed)
            self.assertEqual(
                canonical_catalog_bytes(live_parsed),
                canonical_catalog_bytes(sorted_parsed),
            )


if __name__ == "__main__":
    unittest.main()
