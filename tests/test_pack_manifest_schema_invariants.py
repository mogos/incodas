"""Pack manifest schema invariant tests (dynamic discovery).

Validates every top-level pack manifest.json under the repo root:
required fields present and correctly typed, manifest slug equals
its directory name, the five layer files exist, INCODA.md exists,
bench files referenced by a manifest exist when declared, and no
orphan pack lacks layers (or vice versa). Synthetic broken packs
are built only in tempfile trees. Live packs are read only.

The audit helper returns deterministic sorted, repo-relative issue
strings: no absolute host paths and no U+2014 em dash characters
in any report line, even when the offending manifest value itself
contains one of those things (values are never echoed verbatim
for path or em-dash findings).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import re
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "incodafab.py"
EM_DASH = chr(0x2014)
EM_DASH_UTF8 = EM_DASH.encode("utf-8")
HEX64_RE = re.compile(r"[0-9a-f]{64}")
HOME_USER_RE = re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+/")
WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")

SKIP_DIRS_CASEFOLD = frozenset(
    name.casefold()
    for name in {".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals"}
)
ALLOWED_SCHEMAS = frozenset({"mogos.incoda/1", "mogos.incoda/2", "mogos.incoda/2.1"})
ALLOWED_TIERS = frozenset({"micro", "standard", "full"})
ALLOWED_LICENSES = frozenset({"Apache-2.0", "MIT"})
REQUIRED_5_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)
# Fields present in every live manifest at inspection time. The live
# test re-derives the intersection from disk and requires it to cover
# this set, so this table cannot silently over-claim.
REQUIRED_STR_FIELDS = (
    "slug",
    "schema",
    "tier",
    "version",
    "visibility",
    "license",
    "status",
    "domain",
    "byte0_sha256",
    "layers_sha256",
)
REQUIRED_INT_FIELDS = ("actual_tokens_est",)
REQUIRED_FIELDS = REQUIRED_STR_FIELDS + REQUIRED_INT_FIELDS
HASH_FIELDS = ("byte0_sha256", "layers_sha256")
# Optional fields: when present they must have the declared type.
OPTIONAL_STR_FIELDS = (
    "title",
    "oracle_kind",
    "primary_oracle",
    "grader_path",
    "name",
    "id",
    "author",
    "description",
    "mcp_tool",
    "incoda_sha256",
)
OPTIONAL_LIST_STR_FIELDS = ("layers", "used_by", "target_models")
OPTIONAL_DICT_FIELDS = ("metrics",)
BENCH_SPLITS = ("dev", "unseen")


def _load_tool():
    spec = importlib.util.spec_from_file_location(
        "incodafab_manifest_schema_under_test", TOOL
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TOOL_MODULE = _load_tool()


def order_key(name):
    return (name.casefold(), name)


def top_level_dirs(root):
    root_p = pathlib.Path(root)
    try:
        children = sorted(root_p.iterdir(), key=lambda p: order_key(p.name))
    except OSError:
        return []
    out = []
    for child in children:
        try:
            if not child.is_dir():
                continue
        except OSError:
            continue
        if child.name.casefold() in SKIP_DIRS_CASEFOLD:
            continue
        if child.name.startswith("."):
            continue
        out.append(child)
    return out


def discover_manifest_packs(root):
    return [d for d in top_level_dirs(root) if (d / "manifest.json").is_file()]


def contains_absolute_host_path(value, root_resolved):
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
    if HOME_USER_RE.search(value):
        return True
    if "/root/" in value:
        return True
    for token in text.split():
        if WINDOWS_DRIVE_RE.match(token):
            return True
    return False


def iter_strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key in sorted(node.keys(), key=lambda k: str(k)):
            yield from iter_strings(node[key])
    elif isinstance(node, list):
        for item in node:
            yield from iter_strings(item)


def declared_bench_refs(manifest):
    refs = []
    for value in iter_strings(manifest):
        text = value.strip()
        if text.endswith(".jsonl") or "bench/" in text:
            refs.append(text)
    return sorted(set(refs))


def audit_manifest_tree(root):
    """Return sorted relative issue strings for a pack tree (pure)."""
    root_p = pathlib.Path(root)
    try:
        root_resolved = str(root_p.resolve())
    except (OSError, RuntimeError, ValueError):
        root_resolved = str(root_p)
    issues = []
    for pack in top_level_dirs(root_p):
        slug_dir = pack.name
        manifest_p = pack / "manifest.json"
        layers_dir = pack / "layers"
        incoda_p = pack / "INCODA.md"
        has_manifest = manifest_p.is_file()
        has_layers = layers_dir.is_dir()
        has_incoda = incoda_p.is_file()
        if has_layers and not has_manifest:
            issues.append(f"orphan layers without manifest: {slug_dir}")
        if has_incoda and not has_manifest:
            issues.append(f"orphan INCODA.md without manifest: {slug_dir}")
        if not has_manifest:
            continue
        if not has_layers:
            issues.append(f"{slug_dir}: manifest without layers directory")
        else:
            for layer_name in REQUIRED_5_LAYERS:
                if not (layers_dir / layer_name).is_file():
                    issues.append(f"{slug_dir}: missing layers/{layer_name}")
        if not has_incoda:
            issues.append(f"{slug_dir}: missing INCODA.md")
        try:
            raw = manifest_p.read_bytes()
        except OSError:
            issues.append(f"{slug_dir}: manifest.json unreadable")
            continue
        if EM_DASH_UTF8 in raw:
            issues.append(f"{slug_dir}: em dash in manifest.json")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            issues.append(f"{slug_dir}: manifest.json is not valid UTF-8")
            continue
        if EM_DASH in text and EM_DASH_UTF8 not in raw:
            issues.append(f"{slug_dir}: em dash in manifest.json")
        try:
            manifest = json.loads(text)
        except json.JSONDecodeError:
            issues.append(f"{slug_dir}: manifest.json is not valid JSON")
            continue
        if not isinstance(manifest, dict):
            issues.append(f"{slug_dir}: manifest.json must be a JSON object")
            continue
        # Required fields: presence and exact types (bool is not int).
        for field in REQUIRED_FIELDS:
            if field not in manifest:
                issues.append(f"{slug_dir}: missing field {field}")
        for field in REQUIRED_STR_FIELDS:
            if field in manifest and not isinstance(manifest[field], str):
                issues.append(f"{slug_dir}: field {field} must be a string")
        for field in REQUIRED_INT_FIELDS:
            if field in manifest and type(manifest[field]) is not int:
                issues.append(f"{slug_dir}: field {field} must be an integer")
        # Value constraints, only when the type is usable.
        slug_value = manifest.get("slug")
        if isinstance(slug_value, str):
            if not slug_value.strip():
                issues.append(f"{slug_dir}: field slug must be non-empty")
            elif slug_value != slug_dir:
                issues.append(f"{slug_dir}: manifest slug does not match directory")
        schema_value = manifest.get("schema")
        if isinstance(schema_value, str) and schema_value not in ALLOWED_SCHEMAS:
            issues.append(f"{slug_dir}: field schema has unsupported value")
        tier_value = manifest.get("tier")
        if isinstance(tier_value, str) and tier_value not in ALLOWED_TIERS:
            issues.append(f"{slug_dir}: field tier has unsupported value")
        if manifest.get("visibility") is not None and isinstance(manifest.get("visibility"), str):
            if manifest["visibility"] != "open_cleanroom":
                issues.append(f"{slug_dir}: field visibility must be open_cleanroom")
        license_value = manifest.get("license")
        if isinstance(license_value, str) and license_value not in ALLOWED_LICENSES:
            issues.append(f"{slug_dir}: field license has unsupported value")
        for field in ("version", "status", "domain"):
            value = manifest.get(field)
            if isinstance(value, str) and not value.strip():
                issues.append(f"{slug_dir}: field {field} must be non-empty")
        for field in HASH_FIELDS:
            value = manifest.get(field)
            if isinstance(value, str) and HEX64_RE.fullmatch(value) is None:
                issues.append(f"{slug_dir}: field {field} must be 64 lowercase hex chars")
        tokens_value = manifest.get("actual_tokens_est")
        if type(tokens_value) is int and tokens_value <= 0:
            issues.append(f"{slug_dir}: field actual_tokens_est must be positive")
        # Optional field types.
        for field in OPTIONAL_STR_FIELDS:
            if field in manifest and not isinstance(manifest[field], str):
                issues.append(f"{slug_dir}: field {field} must be a string")
        if "token_budget" in manifest and manifest["token_budget"] is not None:
            budget = manifest["token_budget"]
            if type(budget) is not int or budget <= 0:
                issues.append(f"{slug_dir}: field token_budget must be a positive integer")
        for field in OPTIONAL_LIST_STR_FIELDS:
            if field in manifest:
                value = manifest[field]
                if not isinstance(value, list) or not all(
                    isinstance(item, str) for item in value
                ):
                    issues.append(f"{slug_dir}: field {field} must be a list of strings")
        for field in OPTIONAL_DICT_FIELDS:
            if field in manifest and not isinstance(manifest[field], dict):
                issues.append(f"{slug_dir}: field {field} must be an object")
        # Absolute host paths anywhere in string values. The offending
        # value is never echoed, so the report cannot leak it.
        for value in iter_strings(manifest):
            if contains_absolute_host_path(value, root_resolved):
                issues.append(f"{slug_dir}: manifest contains an absolute host path")
                break
        # Declared layer entries, when the manifest lists them.
        layers_declared = manifest.get("layers")
        if isinstance(layers_declared, list):
            for entry in layers_declared:
                if not isinstance(entry, str):
                    continue
                rel = entry[len("layers/"):] if entry.startswith("layers/") else entry
                if "/" in rel or rel.startswith("."):
                    issues.append(f"{slug_dir}: declared layer entry is not a plain file name")
                elif not (layers_dir / rel).is_file():
                    issues.append(f"{slug_dir}: declared layer file missing layers/{rel}")
        # Bench files referenced (declared) by the manifest must exist.
        for ref in declared_bench_refs(manifest):
            if contains_absolute_host_path(ref, root_resolved) or ref.startswith("/"):
                issues.append(f"{slug_dir}: declared bench file is an absolute path")
                continue
            ref_path = pathlib.PurePosixPath(ref)
            if ref_path.is_absolute() or ".." in ref_path.parts:
                issues.append(f"{slug_dir}: declared bench file escapes the pack")
                continue
            if not (pack / ref).is_file():
                issues.append(f"{slug_dir}: declared bench file missing {ref}")
    return sorted(issues)


def load_manifest(pack):
    return json.loads((pack / "manifest.json").read_text(encoding="utf-8"))


class TestLivePackManifestSchema(unittest.TestCase):
    def setUp(self):
        self.packs = discover_manifest_packs(ROOT)
        self.slugs = [p.name for p in self.packs]

    def test_dynamic_discovery_nonempty_sorted_and_mirrors_tool(self):
        self.assertTrue(self.packs, "dynamic discovery found no packs")
        self.assertEqual(self.slugs, sorted(self.slugs, key=order_key))
        self.assertEqual(self.slugs, sorted(self.slugs))
        real = [p.name for p in TOOL_MODULE.discover_packs(ROOT)]
        self.assertEqual(self.slugs, real)

    def test_required_field_set_is_covered_by_live_intersection(self):
        manifests = [load_manifest(p) for p in self.packs]
        intersection = set(manifests[0].keys())
        for manifest in manifests[1:]:
            intersection &= set(manifest.keys())
        missing = sorted(set(REQUIRED_FIELDS) - intersection)
        self.assertEqual(missing, [], "required fields absent from some live manifest")

    def test_every_live_manifest_required_fields_typed(self):
        for pack in self.packs:
            manifest = load_manifest(pack)
            with self.subTest(pack=pack.name):
                for field in REQUIRED_FIELDS:
                    self.assertIn(field, manifest, f"missing field {field}")
                for field in REQUIRED_STR_FIELDS:
                    self.assertIsInstance(manifest[field], str, field)
                    self.assertTrue(manifest[field].strip(), field)
                self.assertIs(type(manifest["actual_tokens_est"]), int)
                self.assertGreater(manifest["actual_tokens_est"], 0)
                self.assertIn(manifest["schema"], ALLOWED_SCHEMAS)
                self.assertIn(manifest["tier"], ALLOWED_TIERS)
                self.assertEqual(manifest["visibility"], "open_cleanroom")
                self.assertIn(manifest["license"], ALLOWED_LICENSES)
                for field in HASH_FIELDS:
                    self.assertRegex(manifest[field], r"^[0-9a-f]{64}$")

    def test_every_live_manifest_optional_fields_typed_when_present(self):
        for pack in self.packs:
            manifest = load_manifest(pack)
            with self.subTest(pack=pack.name):
                for field in OPTIONAL_STR_FIELDS:
                    if field in manifest:
                        self.assertIsInstance(manifest[field], str, field)
                if "token_budget" in manifest and manifest["token_budget"] is not None:
                    self.assertIs(type(manifest["token_budget"]), int)
                    self.assertGreater(manifest["token_budget"], 0)
                for field in OPTIONAL_LIST_STR_FIELDS:
                    if field in manifest:
                        self.assertIsInstance(manifest[field], list, field)
                        self.assertTrue(
                            all(isinstance(x, str) for x in manifest[field]), field
                        )
                for field in OPTIONAL_DICT_FIELDS:
                    if field in manifest:
                        self.assertIsInstance(manifest[field], dict, field)

    def test_slug_matches_directory_for_every_live_pack(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                self.assertEqual(load_manifest(pack)["slug"], pack.name)

    def test_five_layers_and_incoda_exist_for_every_live_pack(self):
        for pack in self.packs:
            with self.subTest(pack=pack.name):
                self.assertTrue((pack / "layers").is_dir(), "missing layers directory")
                on_disk = sorted(
                    p.name for p in (pack / "layers").glob("*.md") if p.is_file()
                )
                self.assertEqual(tuple(on_disk), REQUIRED_5_LAYERS)
                for layer_name in REQUIRED_5_LAYERS:
                    self.assertTrue((pack / "layers" / layer_name).is_file(), layer_name)
                incoda = pack / "INCODA.md"
                self.assertTrue(incoda.is_file(), "missing INCODA.md")
                self.assertGreater(incoda.stat().st_size, 0, "empty INCODA.md")
                self.assertNotIn(EM_DASH_UTF8, incoda.read_bytes())
                self.assertNotIn(EM_DASH_UTF8, (pack / "manifest.json").read_bytes())

    def test_live_bench_files_exist_and_declared_refs_resolve(self):
        for pack in self.packs:
            manifest = load_manifest(pack)
            with self.subTest(pack=pack.name):
                for split in BENCH_SPLITS:
                    bench_path = pack / "bench" / f"{split}.jsonl"
                    self.assertTrue(bench_path.is_file(), f"missing bench/{split}.jsonl")
                    self.assertGreater(bench_path.stat().st_size, 0)
                for ref in declared_bench_refs(manifest):
                    self.assertFalse(pathlib.PurePosixPath(ref).is_absolute(), ref)
                    self.assertTrue((pack / ref).is_file(), f"declared bench missing: {ref}")

    def test_no_orphans_in_live_tree_either_direction(self):
        manifest_slugs = set(self.slugs)
        layers_slugs = set()
        incoda_slugs = set()
        for directory in top_level_dirs(ROOT):
            if (directory / "layers").is_dir():
                layers_slugs.add(directory.name)
            if (directory / "INCODA.md").is_file():
                incoda_slugs.add(directory.name)
        self.assertEqual(layers_slugs - manifest_slugs, set())
        self.assertEqual(manifest_slugs - layers_slugs, set())
        self.assertEqual(incoda_slugs - manifest_slugs, set())
        self.assertEqual(manifest_slugs - incoda_slugs, set())

    def test_live_audit_is_clean_sorted_deterministic_and_relative(self):
        first = audit_manifest_tree(ROOT)
        second = audit_manifest_tree(ROOT)
        self.assertEqual(first, [], "live audit issues: %r" % first[:10])
        self.assertEqual(first, second)
        self.assertEqual(first, sorted(first))
        report = "\n".join(first)
        self.assertNotIn(EM_DASH, report)
        self.assertNotIn(str(ROOT.resolve()), report)


def valid_manifest(slug):
    return {
        "schema": "mogos.incoda/2.1",
        "slug": slug,
        "title": "Synthetic Fixture Pack",
        "version": "1.0.0",
        "tier": "micro",
        "domain": "synthetic_fixture",
        "token_budget": 2500,
        "actual_tokens_est": 42,
        "byte0_sha256": hashlib.sha256(b"synthetic-incoda").hexdigest(),
        "layers_sha256": hashlib.sha256(b"synthetic-incoda").hexdigest(),
        "visibility": "open_cleanroom",
        "license": "Apache-2.0",
        "status": "candidate",
    }


def build_synthetic_pack(
    root,
    slug="synthetic-pack",
    manifest_mutator=None,
    drop_layers=(),
    make_layers=True,
    make_incoda=True,
    declared_bench=(),
    write_bench=(),
):
    pack = pathlib.Path(root) / slug
    pack.mkdir(parents=True)
    if make_layers:
        layers_dir = pack / "layers"
        layers_dir.mkdir()
        for layer_name in REQUIRED_5_LAYERS:
            if layer_name not in drop_layers:
                (layers_dir / layer_name).write_text(
                    f"Synthetic layer {layer_name} for {slug}.\n", encoding="utf-8"
                )
    if make_incoda:
        (pack / "INCODA.md").write_text(
            f"[INCODA-PREFIX: {slug} | v1.0.0 | tier=micro]\n"
            "Synthetic compiled body.\n[INCODA-END]\n",
            encoding="utf-8",
        )
    if write_bench:
        bench_dir = pack / "bench"
        bench_dir.mkdir(exist_ok=True)
        for split in write_bench:
            (bench_dir / f"{split}.jsonl").write_text(
                '{"id": "synth-01", "prompt": "Synthetic task."}\n', encoding="utf-8"
            )
    manifest = valid_manifest(slug)
    if declared_bench:
        manifest["bench_files"] = list(declared_bench)
    if manifest_mutator is not None:
        manifest_mutator(manifest)
    (pack / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return pack


class TestSyntheticBrokenManifests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="pack_schema_")
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def test_valid_synthetic_pack_passes_audit(self):
        build_synthetic_pack(
            self.root,
            declared_bench=("bench/dev.jsonl", "bench/unseen.jsonl"),
            write_bench=("dev", "unseen"),
        )
        self.assertEqual(audit_manifest_tree(self.root), [])

    def test_missing_each_required_field_is_reported(self):
        for field in REQUIRED_FIELDS:
            with self.subTest(field=field):
                case_root = self.root / f"case-{field}"
                case_root.mkdir()

                def drop(manifest, field=field):
                    manifest.pop(field, None)

                build_synthetic_pack(case_root, manifest_mutator=drop)
                issues = audit_manifest_tree(case_root)
                self.assertTrue(
                    any(f"missing field {field}" in issue for issue in issues),
                    f"missing {field} not reported: {issues!r}",
                )

    def test_wrongly_typed_required_fields_are_reported(self):
        bad_values = {
            "slug": 123,
            "schema": None,
            "tier": 7,
            "actual_tokens_est": "many",
            "byte0_sha256": 9,
        }
        type_word = {
            "slug": "string",
            "schema": "string",
            "tier": "string",
            "actual_tokens_est": "integer",
            "byte0_sha256": "string",
        }
        for field, bad in bad_values.items():
            with self.subTest(field=field):
                case_root = self.root / f"type-{field}"
                case_root.mkdir()

                def corrupt(manifest, field=field, bad=bad):
                    manifest[field] = bad

                build_synthetic_pack(case_root, manifest_mutator=corrupt)
                issues = audit_manifest_tree(case_root)
                needle = f"field {field} must be a {type_word[field]}"
                # Grammar: integer fields read "must be an integer".
                if type_word[field] == "integer":
                    needle = f"field {field} must be an integer"
                self.assertTrue(
                    any(needle in issue for issue in issues),
                    f"bad type for {field} not reported: {issues!r}",
                )

    def test_bool_is_not_an_integer_field(self):
        def corrupt(manifest):
            manifest["actual_tokens_est"] = True

        build_synthetic_pack(self.root, manifest_mutator=corrupt)
        issues = audit_manifest_tree(self.root)
        self.assertTrue(
            any("field actual_tokens_est must be an integer" in i for i in issues), issues
        )

    def test_slug_mismatch_is_reported(self):
        def corrupt(manifest):
            manifest["slug"] = "someone-else"

        build_synthetic_pack(self.root, manifest_mutator=corrupt)
        issues = audit_manifest_tree(self.root)
        self.assertTrue(
            any("manifest slug does not match directory" in i for i in issues), issues
        )
        report = "\n".join(issues)
        self.assertNotIn(str(self.root.resolve()), report)
        self.assertNotIn(EM_DASH, report)

    def test_each_missing_layer_is_reported(self):
        for layer_name in REQUIRED_5_LAYERS:
            with self.subTest(layer=layer_name):
                case_root = self.root / f"layer-{layer_name[:2]}"
                case_root.mkdir()
                build_synthetic_pack(case_root, drop_layers=(layer_name,))
                issues = audit_manifest_tree(case_root)
                self.assertIn(
                    f"synthetic-pack: missing layers/{layer_name}", issues
                )

    def test_missing_layers_directory_is_reported(self):
        build_synthetic_pack(self.root, make_layers=False)
        issues = audit_manifest_tree(self.root)
        self.assertIn(
            "synthetic-pack: manifest without layers directory", issues
        )

    def test_missing_incoda_is_reported(self):
        build_synthetic_pack(self.root, make_incoda=False)
        issues = audit_manifest_tree(self.root)
        self.assertIn("synthetic-pack: missing INCODA.md", issues)

    def test_declared_bench_file_missing_is_reported(self):
        build_synthetic_pack(
            self.root,
            declared_bench=("bench/dev.jsonl", "bench/unseen.jsonl"),
            write_bench=("dev",),
        )
        issues = audit_manifest_tree(self.root)
        self.assertIn(
            "synthetic-pack: declared bench file missing bench/unseen.jsonl", issues
        )

    def test_absolute_declared_bench_path_is_reported_without_leak(self):
        leaked = str(self.root.resolve()) + "/bench/dev.jsonl"

        def corrupt(manifest):
            manifest["bench_files"] = [leaked]

        build_synthetic_pack(self.root, manifest_mutator=corrupt)
        issues = audit_manifest_tree(self.root)
        report = "\n".join(issues)
        self.assertTrue(
            any("declared bench file" in i for i in issues), issues
        )
        self.assertNotIn(str(self.root.resolve()), report)
        self.assertNotIn(EM_DASH, report)

    def test_orphan_layers_without_manifest_is_reported(self):
        orphan = self.root / "orphan-pack"
        layers_dir = orphan / "layers"
        layers_dir.mkdir(parents=True)
        for layer_name in REQUIRED_5_LAYERS:
            (layers_dir / layer_name).write_text("Orphan layer.\n", encoding="utf-8")
        issues = audit_manifest_tree(self.root)
        self.assertIn("orphan layers without manifest: orphan-pack", issues)

    def test_orphan_incoda_without_manifest_is_reported(self):
        orphan = self.root / "orphan-pack"
        orphan.mkdir(parents=True)
        (orphan / "INCODA.md").write_text(
            "[INCODA-PREFIX: orphan-pack]\nBody.\n[INCODA-END]\n", encoding="utf-8"
        )
        issues = audit_manifest_tree(self.root)
        self.assertIn("orphan INCODA.md without manifest: orphan-pack", issues)

    def test_invalid_and_nonobject_manifests_are_reported(self):
        bad_json = self.root / "bad-json"
        bad_json.mkdir()
        (bad_json / "manifest.json").write_text("{not json\n", encoding="utf-8")
        nonobject = self.root / "nonobject-pack"
        nonobject.mkdir()
        (nonobject / "manifest.json").write_text('["not", "an", "object"]\n', encoding="utf-8")
        issues = audit_manifest_tree(self.root)
        self.assertTrue(any("not valid JSON" in i for i in issues), issues)
        self.assertTrue(any("must be a JSON object" in i for i in issues), issues)
        report = "\n".join(issues)
        self.assertNotIn(str(self.root.resolve()), report)
        self.assertNotIn(EM_DASH, report)

    def test_em_dash_manifest_is_reported_without_em_dash_in_report(self):
        def corrupt(manifest):
            manifest["title"] = "Bad" + EM_DASH + "Title"

        build_synthetic_pack(self.root, manifest_mutator=corrupt)
        issues = audit_manifest_tree(self.root)
        self.assertTrue(any("em dash in manifest.json" in i for i in issues), issues)
        report = "\n".join(issues)
        self.assertNotIn(EM_DASH, report)
        self.assertNotIn(str(self.root.resolve()), report)

    def test_absolute_host_path_in_manifest_is_reported_without_leak(self):
        def corrupt(manifest):
            manifest["title"] = str(self.root.resolve()) + "/secret-place"

        build_synthetic_pack(self.root, manifest_mutator=corrupt)
        issues = audit_manifest_tree(self.root)
        self.assertTrue(
            any("absolute host path" in i for i in issues), issues
        )
        report = "\n".join(issues)
        self.assertNotIn(str(self.root.resolve()), report)
        self.assertNotIn(EM_DASH, report)

    def test_report_is_sorted_and_deterministic_across_broken_packs(self):
        def drop_slug(manifest):
            manifest.pop("slug", None)

        # Create broken packs in reverse alphabetical order on purpose.
        build_synthetic_pack(
            self.root, slug="zeta-pack", drop_layers=("02-skills.md",)
        )
        build_synthetic_pack(self.root, slug="alpha-pack", manifest_mutator=drop_slug)
        build_synthetic_pack(self.root, slug="mid-pack", make_incoda=False)
        first = audit_manifest_tree(self.root)
        second = audit_manifest_tree(self.root)
        self.assertEqual(first, second)
        self.assertEqual(first, sorted(first))
        self.assertGreaterEqual(len(first), 3)
        report = "\n".join(first)
        self.assertNotIn(EM_DASH, report)
        self.assertNotIn(str(self.root.resolve()), report)
        self.assertNotIn("/" + str(self.root.resolve()).lstrip("/"), report)

    def test_many_missing_fields_report_count_is_stable(self):
        def drop_three(manifest):
            for field in ("slug", "schema", "tier"):
                manifest.pop(field, None)

        build_synthetic_pack(self.root, manifest_mutator=drop_three)
        issues = audit_manifest_tree(self.root)
        missing = [i for i in issues if "missing field" in i]
        self.assertEqual(len(missing), 3)
        self.assertEqual(missing, sorted(missing))

    def test_this_test_file_has_no_em_dash(self):
        self.assertNotIn(EM_DASH_UTF8, pathlib.Path(__file__).read_bytes())


if __name__ == "__main__":
    unittest.main()
