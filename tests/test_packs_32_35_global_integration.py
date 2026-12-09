"""Hermetic cross-pack global integration tests for the four newest packs.

Contract for this file:

- Repo root is resolved hermetically from this file location via
  ``pathlib.Path(__file__).resolve().parents[1]`` (stdlib only, no
  network, no process spawning, read-only).
- Packs are discovered dynamically from top-level manifest.json
  directories using logic equivalent to discover_packs in
  tools/incodafab.py: direct children only, sorted by (casefolded
  name, name), dot directories and the validator skip list excluded
  case-insensitively, symlinks resolving outside the root or to a
  different name excluded. No total pack count is hardcoded anywhere;
  counts are derived in the same run and compared across sources.
- The discovered slug set is asserted to include each of the four
  target slugs: star-gateway-resilience, postgres-clickhouse-ops,
  systems-performance-profiling, zero-trust-security-hardening.
- Each target pack has exactly the five required layers plus
  INCODA.md and manifest.json, all non-empty, and INCODA.md is
  byte-identical to the canonical recompilation of its layers.
- Every bench JSONL line parses as a JSON object carrying the
  inspected required keys (id, prompt, oracle_kind, oracle_spec)
  present in all rows of the inspected format, with a supported
  oracle_kind. Dev and unseen rows are disjoint on each identifier
  field (id, prompt) actually present in all rows.
- CATALOG.json is asserted to encode each target slug when its
  inspected schema lists slugs (packs entries carrying a slug key).
- chr(8212) appears in no .md, .json or .jsonl file under the four
  pack directories and in none of the five pack test files (the four
  per-pack test files plus this file).
"""

import hashlib
import json
import pathlib
import re
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "CATALOG.json"
TESTS_DIR = ROOT / "tests"

NEW_PACK_SLUGS = (
    "star-gateway-resilience",
    "postgres-clickhouse-ops",
    "systems-performance-profiling",
    "zero-trust-security-hardening",
)

# The four per-pack test files; this file itself is the fifth.
PER_PACK_TEST_FILES = (
    "test_star_gateway_resilience_pack.py",
    "test_postgres_clickhouse_ops_pack.py",
    "test_systems_performance_profiling_pack.py",
    "test_zero_trust_security_hardening_pack.py",
)

REQUIRED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)

BENCH_FILES = ("dev.jsonl", "unseen.jsonl")

# Required keys present in every inspected bench row of all four packs.
REQUIRED_BENCH_KEYS = frozenset(("id", "prompt", "oracle_kind", "oracle_spec"))

# Identifier fields whose dev/unseen disjointness is asserted when the
# field is present in all rows of the inspected format.
BENCH_IDENTIFIER_FIELDS = ("id", "prompt")

EM_DASH = chr(8212)
EM_DASH_BYTES = EM_DASH.encode("utf-8")

TEXT_SUFFIXES = {".md", ".json", ".jsonl"}

TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}

EXPECTED_SCHEMA = "mogos.incoda/2.1"

HEX64_RE = re.compile(r"[0-9a-f]{64}")

# Mirrors SKIP_DIRS in tools/incodafab.py (discover_packs skip logic).
SKIP_DIRS = {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
_SKIP_DIRS_CASEFOLD = frozenset(d.casefold() for d in SKIP_DIRS)

SUPPORTED_ORACLES = {
    "unic_parity",
    "unic_check",
    "om_check",
    "python_exec",
    "bun_exec",
    "html_design_guard",
    "interface_ux_oracle",
    "repo_tree_hygiene",
    "doc_adr_oracle",
    "structured_spec_oracle",
    "json_schema",
    "grader_discriminative",
    "prose_ai_check_oracle",
}


def discover_packs(root):
    """Dynamic discovery equivalent to discover_packs in incodafab.py.

    Only manifest-bearing top-level directories count as packs.
    Dot directories and skip-listed names (case-insensitive) are
    excluded, children are visited in deterministic sorted order, and
    symlinked children resolving outside root or to a different name
    are excluded. Missing or non-directory roots yield an empty list.
    """
    packs = []
    try:
        root_p = pathlib.Path(root)
    except (TypeError, ValueError):
        return packs
    try:
        children = sorted(root_p.iterdir(), key=lambda p: (p.name.casefold(), p.name))
    except OSError:
        return packs
    try:
        root_resolved = root_p.resolve()
    except (OSError, RuntimeError, ValueError):
        root_resolved = root_p
    for child in children:
        try:
            if not child.is_dir() or child.name.casefold() in _SKIP_DIRS_CASEFOLD or child.name.startswith("."):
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
    raw = path.read_bytes()
    case.assertGreater(len(raw), 0, "empty file: %s" % path)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        case.fail("%s does not parse as JSON: %s" % (path, exc))
    case.assertIsInstance(data, dict, "%s top level must be an object" % path)
    return data


def est_tokens(text):
    """Mirror the validator token estimate: max(1, (utf8_len + 3) // 4)."""
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def compile_layers_bytes(pack_dir, slug, manifest):
    """Mirror compile_layers_bytes in tools/incodafab.py exactly."""
    layers_dir = pack_dir / "layers"
    layer_files = sorted(
        (p for p in layers_dir.glob("*.md") if p.is_file()),
        key=lambda p: (p.name, str(p)),
    )
    ver = str(manifest.get("version") or "2.0.0")
    tier = str(manifest.get("tier") or "full")
    parts = [
        f"[INCODA-PREFIX: {slug} | v{ver} | tier={tier} | "
        "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
    ]
    for layer_file in layer_files:
        txt = unicodedata.normalize(
            "NFC", layer_file.read_text(encoding="utf-8").replace("\r\n", "\n")
        ).strip()
        parts.append(f"\n<!-- LAYER: {layer_file.name} -->\n{txt}")
    parts.append("\n[INCODA-END]")
    compiled = ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")
    return compiled, [p.name for p in layer_files]


def load_bench_tasks(case, slug, bench_name):
    """Load one bench file, asserting the inspected required keys per row."""
    bench_path = ROOT / slug / "bench" / bench_name
    case.assertTrue(
        bench_path.is_file(), "%s: missing bench/%s" % (slug, bench_name)
    )
    raw = bench_path.read_bytes()
    case.assertGreater(
        len(raw), 0, "%s: bench/%s is empty (0 bytes)" % (slug, bench_name)
    )
    case.assertNotIn(
        EM_DASH_BYTES, raw, "%s: bench/%s contains chr(8212)" % (slug, bench_name)
    )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        case.fail("%s: bench/%s is not valid UTF-8: %s" % (slug, bench_name, exc))
    tasks = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            task = json.loads(line)
        except json.JSONDecodeError as exc:
            case.fail(
                "%s: bench/%s line %d is not valid JSON: %s"
                % (slug, bench_name, lineno, exc)
            )
        case.assertIsInstance(
            task,
            dict,
            "%s: bench/%s line %d is not a JSON object" % (slug, bench_name, lineno),
        )
        missing = sorted(REQUIRED_BENCH_KEYS - set(task.keys()))
        case.assertEqual(
            missing,
            [],
            "%s: bench/%s line %d missing required keys %r"
            % (slug, bench_name, lineno, missing),
        )
        for key in ("id", "prompt", "oracle_kind"):
            value = task.get(key)
            case.assertIsInstance(
                value,
                str,
                "%s: bench/%s line %d %s is not a string"
                % (slug, bench_name, lineno, key),
            )
            case.assertTrue(
                value.strip(),
                "%s: bench/%s line %d has empty %s" % (slug, bench_name, lineno, key),
            )
        case.assertIn(
            task["oracle_kind"],
            SUPPORTED_ORACLES,
            "%s: bench/%s line %d unsupported oracle_kind %r"
            % (slug, bench_name, lineno, task["oracle_kind"]),
        )
        case.assertIsInstance(
            task["oracle_spec"],
            dict,
            "%s: bench/%s line %d oracle_spec is not an object"
            % (slug, bench_name, lineno),
        )
        case.assertTrue(
            task["oracle_spec"],
            "%s: bench/%s line %d oracle_spec is empty" % (slug, bench_name, lineno),
        )
        tasks.append(task)
    # Validator bench rule: at least two tasks per split.
    case.assertGreaterEqual(
        len(tasks), 2, "%s: bench/%s contains fewer than two tasks" % (slug, bench_name)
    )
    for field in BENCH_IDENTIFIER_FIELDS:
        if all(field in task for task in tasks):
            values = [str(task.get(field)) for task in tasks]
            case.assertEqual(
                len(values),
                len(set(values)),
                "%s: bench/%s has duplicate %s values" % (slug, bench_name, field),
            )
    return tasks


def pack_test_files():
    """The five pack test files: four per-pack files plus this file."""
    paths = [TESTS_DIR / name for name in PER_PACK_TEST_FILES]
    paths.append(pathlib.Path(__file__).resolve())
    return paths


class GlobalIntegrationFixture(unittest.TestCase):
    def setUp(self):
        self.pack_dirs = discover_packs(ROOT)
        self.discovered_slugs = [p.name for p in self.pack_dirs]
        self.catalog = load_json_object(self, CATALOG_PATH)
        self.assertIsInstance(
            self.catalog.get("packs"), list, "catalog packs must be a list"
        )
        self.catalog_entries = [
            entry for entry in self.catalog["packs"] if isinstance(entry, dict)
        ]
        self.catalog_slugs = [entry.get("slug") for entry in self.catalog_entries]
        self.entries_by_slug = {}
        for entry in self.catalog_entries:
            slug = entry.get("slug")
            if isinstance(slug, str) and slug not in self.entries_by_slug:
                self.entries_by_slug[slug] = entry
        self.manifests = {}
        for slug in NEW_PACK_SLUGS:
            manifest_path = ROOT / slug / "manifest.json"
            if manifest_path.is_file():
                self.manifests[slug] = load_json_object(self, manifest_path)


class TestGlobalDiscovery(GlobalIntegrationFixture):
    def test_hermetic_root_derived_from_this_file(self):
        self.assertEqual(ROOT, pathlib.Path(__file__).resolve().parents[1])
        self.assertTrue(ROOT.is_dir(), "repo root missing: %s" % ROOT)

    def test_discovered_packs_nonempty_unique_and_include_new_slugs(self):
        self.assertTrue(
            self.discovered_slugs, "dynamic manifest discovery found no packs"
        )
        self.assertEqual(
            len(self.discovered_slugs),
            len(set(self.discovered_slugs)),
            "discovered slugs contain duplicates",
        )
        for slug in NEW_PACK_SLUGS:
            with self.subTest(slug=slug):
                self.assertIn(
                    slug,
                    set(self.discovered_slugs),
                    "%s not in dynamically discovered slug set" % slug,
                )

    def test_catalog_count_consistent_with_discovered_set(self):
        pack_count = self.catalog.get("pack_count")
        self.assertIs(type(pack_count), int, "pack_count must be a real int")
        self.assertEqual(pack_count, len(self.catalog["packs"]))
        self.assertEqual(
            len(self.catalog_slugs),
            len(set(self.catalog_slugs)),
            "catalog slugs contain duplicates: %r" % (self.catalog_slugs,),
        )
        self.assertEqual(set(self.catalog_slugs), set(self.discovered_slugs))
        stale = sorted(set(self.catalog_slugs) - set(self.discovered_slugs))
        missing = sorted(set(self.discovered_slugs) - set(self.catalog_slugs))
        self.assertEqual(stale, [], "catalog slugs with no discovered pack")
        self.assertEqual(missing, [], "discovered packs absent from catalog")

    def test_catalog_encodes_each_new_slug_when_schema_lists_slugs(self):
        # Inspected CATALOG.json schema: packs entries carry a slug key.
        listed = [
            entry.get("slug")
            for entry in self.catalog_entries
            if isinstance(entry.get("slug"), str)
        ]
        if listed:
            for slug in NEW_PACK_SLUGS:
                with self.subTest(slug=slug):
                    self.assertEqual(
                        listed.count(slug),
                        1,
                        "%s must be encoded exactly once in CATALOG.json" % slug,
                    )
                    self.assertIn(slug, self.catalog_slugs)

    def test_new_packs_are_discovered_and_cataloged(self):
        for slug in NEW_PACK_SLUGS:
            with self.subTest(slug=slug):
                self.assertIn(slug, self.discovered_slugs)
                self.assertEqual(self.catalog_slugs.count(slug), 1)
                self.assertTrue((ROOT / slug).is_dir(), "missing pack dir: %s" % slug)


class TestNewPacksCatalogAndManifest(GlobalIntegrationFixture):
    def test_each_new_pack_has_valid_manifest_matching_catalog(self):
        for slug in NEW_PACK_SLUGS:
            with self.subTest(slug=slug):
                pack_dir = ROOT / slug
                self.assertTrue(pack_dir.is_dir(), "%s: pack directory missing" % slug)
                manifest_path = pack_dir / "manifest.json"
                self.assertTrue(
                    manifest_path.is_file(), "%s: missing manifest.json" % slug
                )
                if not manifest_path.is_file():
                    continue
                raw = manifest_path.read_bytes()
                self.assertGreater(len(raw), 0, "%s: manifest.json is empty" % slug)
                self.assertNotIn(
                    EM_DASH_BYTES, raw, "%s: manifest.json contains chr(8212)" % slug
                )
                manifest = self.manifests.get(slug)
                self.assertIsNotNone(manifest, "%s: manifest did not load" % slug)
                if manifest is None:
                    continue

                self.assertEqual(manifest.get("slug"), slug)
                self.assertEqual(manifest.get("slug"), pack_dir.name)
                self.assertEqual(manifest.get("schema"), EXPECTED_SCHEMA)
                for key in ("title", "version"):
                    self.assertIsInstance(
                        manifest.get(key), str, "%s: manifest %s not a string" % (slug, key)
                    )
                    self.assertTrue(
                        manifest[key].strip(),
                        "%s: manifest %s is empty" % (slug, key),
                    )
                tier = manifest.get("tier")
                self.assertIn(tier, TIER_CEILINGS, "%s: tier %r not allowed" % (slug, tier))
                budget = manifest.get("token_budget")
                self.assertIs(type(budget), int, "%s: token_budget is not an int" % slug)
                self.assertGreater(budget, 0, "%s: token_budget must be positive" % slug)
                self.assertLessEqual(
                    budget,
                    TIER_CEILINGS[tier],
                    "%s: token_budget exceeds tier ceiling" % slug,
                )

                entry = self.entries_by_slug.get(slug)
                self.assertIsNotNone(entry, "%s: absent from CATALOG.json" % slug)
                if entry is None:
                    continue
                self.assertEqual(entry.get("slug"), slug)
                for key in ("title", "version", "schema", "tier"):
                    self.assertEqual(
                        entry.get(key),
                        manifest.get(key),
                        "%s: catalog %s does not match manifest" % (slug, key),
                    )
                self.assertIs(entry.get("has_layers"), True)
                recorded = manifest.get("byte0_sha256")
                self.assertIsInstance(
                    recorded, str, "%s: byte0_sha256 is not a string" % slug
                )
                self.assertIsNotNone(
                    HEX64_RE.fullmatch(recorded or ""),
                    "%s: byte0_sha256 is not a sha256 hex digest" % slug,
                )
                self.assertEqual(entry.get("byte0_sha256"), recorded)
                if manifest.get("layers_sha256") is not None:
                    self.assertEqual(manifest["layers_sha256"], recorded)
                    self.assertEqual(entry.get("byte0_sha256"), manifest["layers_sha256"])

    def test_manifest_hashes_and_token_estimate_match_incoda(self):
        for slug in NEW_PACK_SLUGS:
            with self.subTest(slug=slug):
                manifest = self.manifests.get(slug)
                self.assertIsNotNone(manifest, "%s: manifest did not load" % slug)
                if manifest is None:
                    continue
                incoda_path = ROOT / slug / "INCODA.md"
                self.assertTrue(incoda_path.is_file(), "%s: missing INCODA.md" % slug)
                if not incoda_path.is_file():
                    continue
                raw = incoda_path.read_bytes()
                self.assertGreater(len(raw), 0, "%s: INCODA.md is empty" % slug)
                actual_sha = hashlib.sha256(raw).hexdigest()
                self.assertEqual(
                    manifest.get("byte0_sha256"),
                    actual_sha,
                    "%s: byte0_sha256 does not match INCODA.md" % slug,
                )
                compiled, layer_names = compile_layers_bytes(ROOT / slug, slug, manifest)
                self.assertEqual(
                    manifest.get("layers_sha256"),
                    hashlib.sha256(compiled).hexdigest(),
                    "%s: layers_sha256 does not match recompilation" % slug,
                )
                self.assertEqual(compiled, raw, "%s: INCODA.md out of sync" % slug)
                actual_est = manifest.get("actual_tokens_est")
                if actual_est is not None:
                    self.assertIs(
                        type(actual_est), int, "%s: actual_tokens_est not int" % slug
                    )
                    self.assertEqual(
                        actual_est,
                        est_tokens(raw.decode("utf-8")),
                        "%s: actual_tokens_est does not match validator estimate" % slug,
                    )
                    entry = self.entries_by_slug.get(slug)
                    if entry is not None and entry.get("tokens_est") is not None:
                        self.assertEqual(entry.get("tokens_est"), actual_est)


class TestNewPacksLayersAndCompiledIncoda(GlobalIntegrationFixture):
    def test_five_layers_plus_incoda_and_manifest_non_empty(self):
        for slug in NEW_PACK_SLUGS:
            with self.subTest(slug=slug):
                pack_dir = ROOT / slug
                for name in ("manifest.json", "INCODA.md"):
                    with self.subTest(slug=slug, artifact=name):
                        artifact = pack_dir / name
                        self.assertTrue(
                            artifact.is_file(), "%s: missing %s" % (slug, name)
                        )
                        if artifact.is_file():
                            raw = artifact.read_bytes()
                            self.assertGreater(
                                len(raw), 0, "%s: %s is empty" % (slug, name)
                            )
                            self.assertTrue(
                                raw.decode("utf-8").strip(),
                                "%s: %s has no content" % (slug, name),
                            )
                layers_dir = pack_dir / "layers"
                self.assertTrue(
                    layers_dir.is_dir(), "%s: missing layers/ directory" % slug
                )
                if not layers_dir.is_dir():
                    continue
                present = sorted(
                    p.name for p in layers_dir.glob("*.md") if p.is_file()
                )
                self.assertEqual(
                    present,
                    sorted(REQUIRED_LAYERS),
                    "%s: layers must be exactly the five required layers" % slug,
                )
                for name in REQUIRED_LAYERS:
                    with self.subTest(slug=slug, layer=name):
                        layer = layers_dir / name
                        self.assertTrue(
                            layer.is_file(), "%s: missing layers/%s" % (slug, name)
                        )
                        if not layer.is_file():
                            continue
                        raw = layer.read_bytes()
                        self.assertGreater(
                            len(raw), 0, "%s: layers/%s is empty" % (slug, name)
                        )
                        self.assertNotIn(
                            EM_DASH_BYTES,
                            raw,
                            "%s: layers/%s contains chr(8212)" % (slug, name),
                        )
                        self.assertTrue(
                            raw.decode("utf-8").strip(),
                            "%s: layers/%s has no content" % (slug, name),
                        )

    def test_incoda_is_compiled_pack_with_layers_in_order(self):
        for slug in NEW_PACK_SLUGS:
            with self.subTest(slug=slug):
                manifest = self.manifests.get(slug)
                self.assertIsNotNone(manifest, "%s: manifest did not load" % slug)
                if manifest is None:
                    continue
                incoda_path = ROOT / slug / "INCODA.md"
                self.assertTrue(incoda_path.is_file(), "%s: missing INCODA.md" % slug)
                if not incoda_path.is_file():
                    continue
                raw = incoda_path.read_bytes()
                self.assertGreater(len(raw), 0, "%s: INCODA.md is empty" % slug)
                text = raw.decode("utf-8")
                self.assertTrue(
                    text.strip(), "%s: INCODA.md has no non-whitespace content" % slug
                )
                lines = text.splitlines()
                self.assertTrue(
                    lines and lines[0].startswith(f"[INCODA-PREFIX: {slug} |"),
                    "%s: first line must start with INCODA-PREFIX for slug" % slug,
                )
                self.assertEqual(
                    lines[-1].strip(),
                    "[INCODA-END]",
                    "%s: final line must be [INCODA-END]" % slug,
                )
                compiled, layer_names = compile_layers_bytes(ROOT / slug, slug, manifest)
                self.assertEqual(layer_names, list(REQUIRED_LAYERS))
                self.assertEqual(
                    compiled,
                    raw,
                    "%s: INCODA.md is not the canonical recompilation of layers/" % slug,
                )
                cursor = 0
                for name in REQUIRED_LAYERS:
                    marker = f"<!-- LAYER: {name} -->"
                    idx = text.find(marker, cursor)
                    self.assertNotEqual(
                        idx, -1, "%s: INCODA.md missing marker for %s" % (slug, name)
                    )
                    if idx != -1:
                        cursor = idx + len(marker)


class TestNewPacksBench(GlobalIntegrationFixture):
    def test_bench_dev_and_unseen_are_non_empty_valid_jsonl(self):
        catalog_counts = {
            "dev.jsonl": "dev_tasks",
            "unseen.jsonl": "unseen_tasks",
        }
        for slug in NEW_PACK_SLUGS:
            with self.subTest(slug=slug):
                entry = self.entries_by_slug.get(slug)
                self.assertIsNotNone(entry, "%s: absent from CATALOG.json" % slug)
                tasks_by_file = {}
                for bench_name in BENCH_FILES:
                    with self.subTest(slug=slug, bench=bench_name):
                        tasks = load_bench_tasks(self, slug, bench_name)
                        tasks_by_file[bench_name] = tasks
                        if entry is not None:
                            expected = entry.get(catalog_counts[bench_name])
                            self.assertIs(
                                type(expected),
                                int,
                                "%s: catalog %s is not an int"
                                % (slug, catalog_counts[bench_name]),
                            )
                            self.assertEqual(
                                len(tasks),
                                expected,
                                "%s: bench/%s task count does not match catalog"
                                % (slug, bench_name),
                            )

    def test_bench_dev_and_unseen_disjoint_on_present_identifier_fields(self):
        for slug in NEW_PACK_SLUGS:
            with self.subTest(slug=slug):
                dev_tasks = load_bench_tasks(self, slug, "dev.jsonl")
                unseen_tasks = load_bench_tasks(self, slug, "unseen.jsonl")
                all_rows = dev_tasks + unseen_tasks
                present_fields = [
                    field
                    for field in BENCH_IDENTIFIER_FIELDS
                    if all(field in task for task in all_rows)
                ]
                self.assertTrue(
                    present_fields,
                    "%s: no identifier field present in all bench rows" % slug,
                )
                for field in present_fields:
                    with self.subTest(slug=slug, field=field):
                        dev_values = {str(task[field]) for task in dev_tasks}
                        unseen_values = {str(task[field]) for task in unseen_tasks}
                        self.assertEqual(
                            dev_values & unseen_values,
                            set(),
                            "%s: dev and unseen share %s values (leakage)"
                            % (slug, field),
                        )


class TestNewPacksNoEmDash(GlobalIntegrationFixture):
    def test_zero_em_dash_across_md_json_jsonl_in_new_packs(self):
        checked = 0
        for slug in NEW_PACK_SLUGS:
            with self.subTest(slug=slug):
                pack_dir = ROOT / slug
                self.assertTrue(pack_dir.is_dir(), "%s: pack directory missing" % slug)
                if not pack_dir.is_dir():
                    continue
                pack_checked = 0
                for path in sorted(pack_dir.rglob("*")):
                    if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
                        continue
                    pack_checked += 1
                    checked += 1
                    raw = path.read_bytes()
                    rel = path.relative_to(pack_dir)
                    self.assertNotIn(
                        EM_DASH_BYTES,
                        raw,
                        "%s: %s contains chr(8212) bytes" % (slug, rel),
                    )
                    try:
                        text = raw.decode("utf-8")
                    except UnicodeDecodeError as exc:
                        self.fail("%s: %s is not valid UTF-8: %s" % (slug, rel, exc))
                    self.assertNotIn(
                        EM_DASH, text, "%s: %s contains chr(8212)" % (slug, rel)
                    )
                # manifest.json, INCODA.md, five layers, two bench files.
                self.assertGreaterEqual(
                    pack_checked,
                    9,
                    "%s: expected at least 9 text files, checked %d"
                    % (slug, pack_checked),
                )
                for expected in (
                    pack_dir / "manifest.json",
                    pack_dir / "INCODA.md",
                    pack_dir / "layers" / "00-persona.md",
                    pack_dir / "layers" / "01-rules.md",
                    pack_dir / "layers" / "02-skills.md",
                    pack_dir / "layers" / "03-tools-scripts.md",
                    pack_dir / "layers" / "04-exemplars.md",
                    pack_dir / "bench" / "dev.jsonl",
                    pack_dir / "bench" / "unseen.jsonl",
                ):
                    self.assertTrue(
                        expected.is_file(),
                        "%s: missing expected text file %s" % (slug, expected.name),
                    )
        self.assertGreaterEqual(checked, len(NEW_PACK_SLUGS) * 9)

    def test_zero_em_dash_in_five_pack_test_files(self):
        files = pack_test_files()
        self.assertEqual(
            len(files),
            len(PER_PACK_TEST_FILES) + 1,
            "expected the four per-pack test files plus this file",
        )
        for path in files:
            with self.subTest(test_file=path.name):
                self.assertTrue(path.is_file(), "missing pack test file: %s" % path)
                if not path.is_file():
                    continue
                raw = path.read_bytes()
                self.assertGreater(len(raw), 0, "%s is empty" % path.name)
                self.assertNotIn(
                    EM_DASH_BYTES,
                    raw,
                    "%s contains chr(8212) bytes" % path.name,
                )
                self.assertNotIn(
                    EM_DASH,
                    raw.decode("utf-8"),
                    "%s contains chr(8212)" % path.name,
                )


if __name__ == "__main__":
    unittest.main()
