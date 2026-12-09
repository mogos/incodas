"""Hermetic contract tests for the star-gateway-resilience pack.

Stdlib only. Repo root is resolved from this file location via
``Path(__file__).resolve().parents[1]``, so the suite runs from any
working directory. No hardcoded global or total pack count is assumed:
pack discovery and the CATALOG.json comparison are derived dynamically
from the manifest-bearing directories present under ROOT at run time,
and the detailed content checks target the single pack named by
PACK_SLUG.

Validator parity mirrors tools/incodafab.py: ``compile_layers_bytes``
(header built from slug/version/tier, layers sorted by name, NFC
normalized, CRLF stripped, joined and terminated with exactly one LF),
``est_tokens`` (``max(1, (len(utf8) + 3) // 4)``), sha256 of the raw
INCODA.md bytes for ``byte0_sha256`` and of the recompiled bytes for
``layers_sha256``, tier ceilings, and bench rules (>=2 tasks per
split, supported oracle_kind, unseen 48-char leakage scan).
"""

import hashlib
import json
import pathlib
import re
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACK_SLUG = "star-gateway-resilience"
PACK_DIR = ROOT / PACK_SLUG

REQUIRED_LAYERS = (
    "00-persona.md",
    "01-rules.md",
    "02-skills.md",
    "03-tools-scripts.md",
    "04-exemplars.md",
)

BENCH_FILES = ("dev.jsonl", "unseen.jsonl")

EM_DASH = chr(0x2014)
EM_DASH_BYTES = EM_DASH.encode("utf-8")

HOST_PATHS = ("/data/", "/home/", "/root/", "/Users/")

TEXT_SUFFIXES = {".md", ".json", ".jsonl", ".txt"}

TIER_CEILINGS = {"micro": 2500, "standard": 8000, "full": 15000}
TOKEN_CEILING = 15000

EXPECTED_SCHEMA = "mogos.incoda/2.1"
EXPECTED_TIER = "standard"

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

HEX64_RE = re.compile(r"[0-9a-f]{64}")

CATALOG_PATH = ROOT / "CATALOG.json"

# Mirrors SKIP_DIRS in tools/incodafab.py discover_packs: these top-level
# children are never counted as packs even if they held a manifest.
SKIP_DIRS_CASEFOLD = frozenset(
    d.casefold()
    for d in (".git", "tools", "__pycache__", ".github", "docs", "_star", "sidora", "evals")
)


def discover_pack_slugs():
    """Mirror discover_packs filtering in tools/incodafab.py.

    Returns the sorted slugs of top-level directories under ROOT that
    contain manifest.json, excluding dot directories, skip-listed
    names (case-insensitive), and symlinks resolving outside ROOT or
    to a different name. The total is derived at run time, never pinned.
    """
    if not ROOT.is_dir():
        return []
    root_resolved = ROOT.resolve()
    slugs = []
    for child in sorted(ROOT.iterdir(), key=lambda p: (p.name.casefold(), p.name)):
        if not child.is_dir():
            continue
        if child.name.casefold() in SKIP_DIRS_CASEFOLD or child.name.startswith("."):
            continue
        if child.is_symlink():
            try:
                resolved = child.resolve()
            except (OSError, RuntimeError, ValueError):
                continue
            if resolved.parent != root_resolved or resolved.name != child.name:
                continue
        if (child / "manifest.json").is_file():
            slugs.append(child.name)
    return sorted(slugs)


def load_manifest():
    path = PACK_DIR / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))


def est_tokens(text):
    """Mirror est_tokens in tools/incodafab.py exactly."""
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


def compile_layers_bytes(manifest):
    """Mirror compile_layers_bytes in tools/incodafab.py exactly."""
    layers_dir = PACK_DIR / "layers"
    layer_files = sorted(
        (p for p in layers_dir.glob("*.md") if p.is_file()),
        key=lambda p: (p.name, str(p)),
    )
    ver = str(manifest.get("version") or "2.0.0")
    tier = str(manifest.get("tier") or "full")
    parts = [
        f"[INCODA-PREFIX: {PACK_SLUG} | v{ver} | tier={tier} | "
        "IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
    ]
    for lf in layer_files:
        txt = unicodedata.normalize(
            "NFC", lf.read_text(encoding="utf-8").replace("\r\n", "\n")
        ).strip()
        parts.append(f"\n<!-- LAYER: {lf.name} -->\n{txt}")
    parts.append("\n[INCODA-END]")
    compiled = ("\n".join(parts).rstrip("\n") + "\n").encode("utf-8")
    return compiled, [p.name for p in layer_files]


def pack_text_files():
    if not PACK_DIR.is_dir():
        return []
    return sorted(
        p
        for p in PACK_DIR.rglob("*")
        if p.is_file() and p.suffix in TEXT_SUFFIXES
    )


class TestStarGatewayResiliencePack(unittest.TestCase):
    def test_pack_directory_and_core_artifacts_exist(self):
        self.assertTrue(PACK_DIR.is_dir(), f"pack directory missing: {PACK_DIR}")
        self.assertEqual(PACK_DIR.name, PACK_SLUG)
        for name in ("manifest.json", "INCODA.md"):
            with self.subTest(artifact=name):
                self.assertTrue((PACK_DIR / name).is_file(), f"missing {name}")
        self.assertTrue((PACK_DIR / "layers").is_dir(), "missing layers/")
        self.assertTrue((PACK_DIR / "bench").is_dir(), "missing bench/")

    def test_manifest_parses_and_matches_pack_directory(self):
        path = PACK_DIR / "manifest.json"
        self.assertTrue(path.is_file(), "missing manifest.json")
        raw = path.read_bytes()
        self.assertGreater(len(raw), 0, "manifest.json is empty")
        self.assertNotIn(EM_DASH_BYTES, raw, "manifest.json contains U+2014")
        try:
            manifest = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.fail(f"manifest.json does not parse: {exc}")
        self.assertIsInstance(manifest, dict, "manifest.json is not a JSON object")

        # Keys verified against the actual compiled manifest.
        for key in (
            "schema",
            "id",
            "slug",
            "title",
            "version",
            "tier",
            "domain",
            "oracle_kind",
            "target_models",
            "token_budget",
            "actual_tokens_est",
            "byte0_sha256",
            "visibility",
            "license",
            "status",
            "metrics",
            "used_by",
            "layers_sha256",
        ):
            self.assertIn(key, manifest, f"manifest missing key {key!r}")

        self.assertEqual(manifest["slug"], PACK_SLUG)
        self.assertEqual(manifest["slug"], PACK_DIR.name)
        self.assertEqual(manifest["schema"], EXPECTED_SCHEMA)
        for key in ("id", "title", "version", "domain", "oracle_kind"):
            with self.subTest(key=key):
                self.assertIsInstance(manifest[key], str, f"{key} is not a string")
                self.assertTrue(manifest[key].strip(), f"{key} is empty")
        self.assertIn(manifest["tier"], TIER_CEILINGS)
        self.assertEqual(manifest["tier"], EXPECTED_TIER)
        self.assertIn(manifest["oracle_kind"], SUPPORTED_ORACLES)
        self.assertEqual(manifest["visibility"], "open_cleanroom")
        self.assertIn(manifest["license"], ("Apache-2.0", "MIT"))
        self.assertIsInstance(manifest["metrics"], dict)
        self.assertIsInstance(manifest["used_by"], list)
        self.assertIsInstance(manifest["target_models"], list)
        self.assertTrue(manifest["target_models"], "target_models is empty")
        self.assertTrue(
            all(
                isinstance(item, str) and item.strip()
                for item in manifest["target_models"]
            ),
            "target_models entries must be non-empty strings",
        )

        # bool is never an int (validator uses ``type(x) is int``).
        token_budget = manifest["token_budget"]
        self.assertIs(type(token_budget), int, "token_budget is not an int")
        self.assertGreater(token_budget, 0)
        self.assertLessEqual(token_budget, TIER_CEILINGS[manifest["tier"]])

        actual = manifest["actual_tokens_est"]
        self.assertIs(type(actual), int, "actual_tokens_est is not an int")
        self.assertGreater(actual, 0)
        self.assertLessEqual(actual, token_budget)
        self.assertLessEqual(actual, TIER_CEILINGS[manifest["tier"]])
        self.assertLessEqual(actual, TOKEN_CEILING)

    def test_token_estimate_matches_validator_and_ceiling(self):
        manifest = load_manifest()
        text = (PACK_DIR / "INCODA.md").read_text(encoding="utf-8")
        tok_est = est_tokens(text)
        # Validator: actual_tokens_est, when present, must equal est exactly.
        self.assertEqual(manifest["actual_tokens_est"], tok_est)
        tier = manifest["tier"]
        cap = min(manifest["token_budget"], TIER_CEILINGS[tier])
        self.assertLessEqual(tok_est, cap)
        self.assertLessEqual(tok_est, TIER_CEILINGS[tier])
        self.assertLessEqual(tok_est, TOKEN_CEILING)

    def test_manifest_hashes_match_incoda_and_recompiled_bytes(self):
        manifest = load_manifest()
        incoda_path = PACK_DIR / "INCODA.md"
        self.assertTrue(incoda_path.is_file(), "missing INCODA.md")
        raw = incoda_path.read_bytes()
        actual_sha = hashlib.sha256(raw).hexdigest()

        compiled, layer_names = compile_layers_bytes(manifest)
        self.assertEqual(layer_names, list(REQUIRED_LAYERS))
        # Validator parity: INCODA.md must equal the canonical recompile.
        self.assertEqual(compiled, raw, "INCODA.md out of sync with layers/")
        compiled_sha = hashlib.sha256(compiled).hexdigest()

        for key, expected in (
            ("byte0_sha256", actual_sha),
            ("layers_sha256", compiled_sha),
        ):
            value = manifest.get(key)
            self.assertIsInstance(value, str, f"{key} is not a string")
            self.assertIsNotNone(
                HEX64_RE.fullmatch(value), f"{key} is not a sha256 hex digest"
            )
            self.assertEqual(value, expected, f"{key} does not match expected sha256")
        self.assertEqual(manifest["byte0_sha256"], manifest["layers_sha256"])

    def test_layers_exist_and_are_non_empty(self):
        layers_dir = PACK_DIR / "layers"
        self.assertTrue(layers_dir.is_dir(), "missing layers/")
        present = sorted(p.name for p in layers_dir.glob("*.md") if p.is_file())
        self.assertEqual(present, sorted(REQUIRED_LAYERS))
        for name in REQUIRED_LAYERS:
            with self.subTest(layer=name):
                layer = layers_dir / name
                self.assertTrue(layer.is_file(), f"missing layers/{name}")
                raw = layer.read_bytes()
                self.assertGreater(len(raw), 0, f"layers/{name} is empty")
                self.assertNotIn(EM_DASH_BYTES, raw, f"layers/{name} contains U+2014")
                text = raw.decode("utf-8")
                self.assertTrue(text.strip(), f"layers/{name} has no content")

    def test_incoda_exists_non_empty_and_contains_layers_in_order(self):
        incoda_path = PACK_DIR / "INCODA.md"
        self.assertTrue(incoda_path.is_file(), "missing INCODA.md")
        raw = incoda_path.read_bytes()
        self.assertGreater(len(raw), 0, "INCODA.md is empty")
        # Validator byte-level rules: no BOM, LF only, exactly one trailing LF, NFC.
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "INCODA.md has a UTF-8 BOM")
        self.assertNotIn(b"\r", raw, "INCODA.md contains CR (LF only)")
        self.assertTrue(raw.endswith(b"\n"), "INCODA.md must end with LF")
        self.assertFalse(raw.endswith(b"\n\n"), "INCODA.md must end with exactly one LF")
        text = raw.decode("utf-8")
        self.assertTrue(text.strip(), "INCODA.md has no non-whitespace content")
        self.assertEqual(
            unicodedata.normalize("NFC", text), text, "INCODA.md is not NFC normalized"
        )

        manifest = load_manifest()
        expected_header = (
            f"[INCODA-PREFIX: {PACK_SLUG} | v{manifest.get('version')} | "
            f"tier={manifest.get('tier')} | IMMUTABLE | PINNED_BYTE_0 | NEVER_COMPACT]"
        )
        lines = text.splitlines()
        self.assertTrue(lines, "INCODA.md has no lines")
        self.assertEqual(lines[0], expected_header)
        self.assertEqual(lines[-1].strip(), "[INCODA-END]")

        marker_positions = []
        for name in REQUIRED_LAYERS:
            marker = f"<!-- LAYER: {name} -->"
            idx = text.find(marker)
            self.assertNotEqual(idx, -1, f"INCODA.md missing marker for {name}")
            marker_positions.append(idx)
        self.assertEqual(marker_positions, sorted(marker_positions))

        cursor = 0
        for name in REQUIRED_LAYERS:
            layer_text = (PACK_DIR / "layers" / name).read_text(
                encoding="utf-8"
            ).strip()
            self.assertTrue(layer_text, f"layers/{name} empty after strip")
            idx = text.find(layer_text, cursor)
            self.assertNotEqual(
                idx,
                -1,
                f"INCODA.md does not contain layers/{name} in order",
            )
            if idx != -1:
                cursor = idx + len(layer_text)

    def test_bench_files_are_non_empty_valid_jsonl(self):
        manifest = load_manifest()
        manifest_oracle = manifest.get("oracle_kind")
        incoda_text = (PACK_DIR / "INCODA.md").read_text(encoding="utf-8")
        low_incoda = incoda_text.lower()
        all_ids = {}
        for bench_name in BENCH_FILES:
            with self.subTest(bench=bench_name):
                bench_path = PACK_DIR / "bench" / bench_name
                self.assertTrue(bench_path.is_file(), f"missing bench/{bench_name}")
                raw = bench_path.read_bytes()
                self.assertGreater(len(raw), 0, f"bench/{bench_name} is empty")
                self.assertNotIn(
                    EM_DASH_BYTES, raw, f"bench/{bench_name} contains U+2014 bytes"
                )
                text = raw.decode("utf-8")
                is_unseen = bench_name.startswith("unseen")
                tasks = []
                for lineno, line in enumerate(text.splitlines(), start=1):
                    if not line.strip():
                        continue
                    try:
                        task = json.loads(line)
                    except json.JSONDecodeError as exc:
                        self.fail(
                            f"bench/{bench_name} line {lineno} invalid JSON: {exc}"
                        )
                    self.assertIsInstance(
                        task, dict, f"bench/{bench_name} line {lineno} not an object"
                    )
                    task_id = task.get("id")
                    self.assertIsInstance(
                        task_id, str, f"bench/{bench_name} line {lineno} missing string id"
                    )
                    self.assertTrue(str(task_id).strip(), "task id is empty")
                    prompt = task.get("prompt")
                    self.assertIsInstance(
                        prompt,
                        str,
                        f"bench/{bench_name} line {lineno} missing string prompt",
                    )
                    self.assertTrue(str(prompt).strip(), "prompt is empty")
                    oracle_kind = task.get("oracle_kind")
                    self.assertIsInstance(
                        oracle_kind,
                        str,
                        f"bench/{bench_name} line {lineno} missing string oracle_kind",
                    )
                    self.assertTrue(oracle_kind.strip(), "oracle_kind is empty")
                    self.assertIn(oracle_kind, SUPPORTED_ORACLES)
                    if manifest_oracle is not None:
                        self.assertEqual(oracle_kind, manifest_oracle)
                    if "oracle_spec" in task:
                        self.assertIsInstance(task["oracle_spec"], dict)
                    # Validator unseen holdout leakage scan.
                    if is_unseen:
                        p_low = prompt.strip().lower()
                        if len(p_low) >= 48:
                            self.assertNotIn(
                                p_low[:48],
                                low_incoda,
                                f"unseen prompt leaked into INCODA.md ({task_id})",
                            )
                    tasks.append(task)
                # Validator requires >=2 tasks per split.
                self.assertGreaterEqual(
                    len(tasks), 2, f"bench/{bench_name} needs >=2 tasks"
                )
                ids = [str(t["id"]) for t in tasks]
                self.assertEqual(len(ids), len(set(ids)), "duplicate ids in bench file")
                for task_id in ids:
                    self.assertNotIn(
                        task_id,
                        all_ids,
                        f"task id {task_id!r} appears in both bench files",
                    )
                    all_ids[task_id] = bench_name

    def test_dynamic_pack_discovery_includes_this_pack(self):
        # Dynamic discovery: mirror tools/incodafab.py discover_packs
        # (manifest-bearing top-level dirs, skip list, dot dirs, symlink
        # containment) without pinning any total pack count.
        slugs = discover_pack_slugs()
        self.assertIn(PACK_SLUG, slugs, "pack not found by dynamic discovery under ROOT")
        self.assertEqual(slugs, sorted(slugs), "discovered slugs must be sorted")
        self.assertEqual(len(slugs), len(set(slugs)), "discovered slugs must be unique")
        self.assertTrue(slugs, "dynamic discovery found no packs")
        # Every discovered slug has a readable manifest whose slug field
        # matches its directory name (discovery is not a bare dir listing).
        for slug in slugs:
            with self.subTest(discovered_slug=slug):
                disc_manifest = json.loads(
                    (ROOT / slug / "manifest.json").read_text(encoding="utf-8")
                )
                self.assertIsInstance(disc_manifest, dict)
                self.assertEqual(disc_manifest.get("slug"), slug)

    def test_catalog_entry_matches_manifest_and_discovery(self):
        self.assertTrue(CATALOG_PATH.is_file(), f"missing CATALOG.json at {CATALOG_PATH}")
        raw = CATALOG_PATH.read_bytes()
        self.assertGreater(len(raw), 0, "CATALOG.json is empty")
        self.assertNotIn(EM_DASH_BYTES, raw, "CATALOG.json contains U+2014")
        try:
            catalog = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.fail(f"CATALOG.json does not parse: {exc}")
        self.assertIsInstance(catalog, dict, "CATALOG.json is not a JSON object")
        packs = catalog.get("packs")
        self.assertIsInstance(packs, list, "CATALOG.json packs is not a list")
        self.assertTrue(packs, "CATALOG.json packs is empty")

        catalog_slugs = []
        for entry in packs:
            self.assertIsInstance(entry, dict, "CATALOG.json pack entry is not an object")
            entry_slug = entry.get("slug")
            self.assertIsInstance(entry_slug, str, "CATALOG.json entry missing slug")
            self.assertTrue(entry_slug.strip(), "CATALOG.json entry slug is empty")
            catalog_slugs.append(entry_slug)
        self.assertEqual(len(catalog_slugs), len(set(catalog_slugs)), "duplicate slugs in CATALOG.json")
        self.assertIn(PACK_SLUG, catalog_slugs, "CATALOG.json missing this pack")

        # pack_count, when present, must agree with the actual entries and
        # with dynamic discovery; no total is hardcoded in either place.
        discovered = discover_pack_slugs()
        if "pack_count" in catalog:
            self.assertIs(type(catalog["pack_count"]), int, "CATALOG pack_count is not an int")
            self.assertEqual(catalog["pack_count"], len(packs), "CATALOG pack_count != len(packs)")
            self.assertEqual(catalog["pack_count"], len(discovered), "CATALOG pack_count != discovered packs")
        self.assertEqual(sorted(catalog_slugs), discovered, "CATALOG slugs != dynamically discovered packs")

        manifest = load_manifest()
        entry = next(e for e in packs if e.get("slug") == PACK_SLUG)
        for key in ("slug", "title", "version", "schema", "tier", "domain", "oracle_kind", "status"):
            with self.subTest(catalog_key=key):
                self.assertEqual(entry.get(key), manifest.get(key), f"CATALOG {key} != manifest {key}")
        self.assertEqual(entry.get("byte0_sha256"), manifest.get("byte0_sha256"), "CATALOG byte0_sha256 != manifest")
        self.assertIs(entry.get("has_layers"), True, "CATALOG has_layers must be true for a layered pack")
        self.assertEqual(entry.get("tokens_est"), manifest.get("actual_tokens_est"), "CATALOG tokens_est != manifest actual_tokens_est")
        # Bench task counts in CATALOG must match the live JSONL files.
        for bench_name, catalog_key in (("dev.jsonl", "dev_tasks"), ("unseen.jsonl", "unseen_tasks")):
            with self.subTest(catalog_bench=catalog_key):
                bench_path = PACK_DIR / "bench" / bench_name
                self.assertTrue(bench_path.is_file(), f"missing bench/{bench_name}")
                live = sum(
                    1
                    for line in bench_path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                )
                self.assertEqual(entry.get(catalog_key), live, f"CATALOG {catalog_key} != live bench lines")

    def test_layers_incoda_manifest_nonempty_headings_no_stub_markers(self):
        # Layers 00-04, INCODA.md and manifest.json exist, are non-empty,
        # markdown files carry an H1 heading, and no stub markers remain.
        # Manifest is JSON, so the heading rule applies to markdown only.
        md_files = [(PACK_DIR / "layers" / n) for n in REQUIRED_LAYERS]
        md_files.append(PACK_DIR / "INCODA.md")
        for path in md_files:
            with self.subTest(md=path.relative_to(PACK_DIR).as_posix()):
                self.assertTrue(path.is_file(), f"missing {path}")
                raw = path.read_bytes()
                self.assertGreater(len(raw), 0, f"{path.name} is empty")
                text = raw.decode("utf-8")
                self.assertTrue(text.strip(), f"{path.name} has no content")
                headings = [ln for ln in text.splitlines() if ln.startswith("# ")]
                self.assertTrue(headings, f"{path.name} has no markdown H1 heading")
                self.assertTrue(headings[0][2:].strip(), f"{path.name} H1 is empty")
        manifest_path = PACK_DIR / "manifest.json"
        self.assertTrue(manifest_path.is_file(), "missing manifest.json")
        self.assertGreater(len(manifest_path.read_bytes()), 0, "manifest.json is empty")
        # Stub markers across pack markdown, manifest and bench text.
        # The word for a forbidden stub is allowed only inside the exact
        # prohibition phrase in layer 03 (and its compiled copy), so strip
        # that documented phrase before scanning for any other occurrence.
        stub_word = "place" + "holder"
        allowed_phrase = "no " + stub_word + " text"
        scan_paths = list(md_files) + [manifest_path]
        scan_paths += [PACK_DIR / "bench" / n for n in BENCH_FILES]
        for path in scan_paths:
            with self.subTest(stub_scan=path.relative_to(PACK_DIR).as_posix()):
                self.assertTrue(path.is_file(), f"missing {path}")
                text = path.read_text(encoding="utf-8")
                self.assertIsNone(
                    re.search(r"\bTODO\b", text), f"{path.name} contains a TODO marker"
                )
                self.assertIsNone(
                    re.search(r"\bTBD\b", text), f"{path.name} contains a TBD marker"
                )
                self.assertNotIn("lorem ipsum", text.lower(), f"{path.name} has stub filler")
                lowered = text.lower().replace(allowed_phrase, "")
                self.assertNotIn(
                    stub_word, lowered, f"{path.name} contains stub marker text"
                )

    def test_manifest_slug_under_inspected_schema_and_catalog_slug(self):
        # Inspected schema: manifest.json carries schema/slug fields and
        # CATALOG.json (schema mogos.incoda-catalog/2) lists packs[].slug.
        # No total pack count is hardcoded; discovery is dynamic.
        manifest = load_manifest()
        self.assertEqual(manifest.get("schema"), EXPECTED_SCHEMA)
        self.assertEqual(manifest.get("slug"), PACK_SLUG)
        self.assertEqual(manifest.get("slug"), PACK_DIR.name)
        self.assertIn(PACK_SLUG, discover_pack_slugs())
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        self.assertIsInstance(catalog, dict)
        packs = catalog.get("packs")
        self.assertIsInstance(packs, list)
        self.assertTrue(packs, "CATALOG.json packs is empty")
        # Only assert slug encoding because the inspected schema lists it.
        if packs and isinstance(packs[0], dict) and "slug" in packs[0]:
            catalog_slugs = [entry.get("slug") for entry in packs if isinstance(entry, dict)]
            self.assertIn(PACK_SLUG, catalog_slugs, "CATALOG.json does not encode this slug")

    def test_every_bench_line_parses_with_required_inspected_keys(self):
        # Required keys inspected from live bench rows (and siblings):
        # id, prompt, oracle_kind, oracle_spec (with required_keys inside).
        required_keys = {"id", "prompt", "oracle_kind", "oracle_spec"}
        for bench_name in BENCH_FILES:
            with self.subTest(bench=bench_name):
                bench_path = PACK_DIR / "bench" / bench_name
                self.assertTrue(bench_path.is_file(), f"missing bench/{bench_name}")
                rows = []
                for lineno, line in enumerate(
                    bench_path.read_text(encoding="utf-8").splitlines(), start=1
                ):
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError as exc:
                        self.fail(f"bench/{bench_name} line {lineno} invalid JSON: {exc}")
                    self.assertIsInstance(row, dict, f"bench/{bench_name} line {lineno} not an object")
                    missing = required_keys - set(row.keys())
                    self.assertEqual(missing, set(), f"bench/{bench_name} line {lineno} missing keys {sorted(missing)}")
                    for key in ("id", "prompt", "oracle_kind"):
                        self.assertIsInstance(row[key], str, f"{key} line {lineno} not a string")
                        self.assertTrue(row[key].strip(), f"{key} line {lineno} is empty")
                    self.assertIn(row["oracle_kind"], SUPPORTED_ORACLES)
                    self.assertIsInstance(row["oracle_spec"], dict, f"oracle_spec line {lineno} not an object")
                    spec_keys = row["oracle_spec"].get("required_keys")
                    self.assertIsInstance(spec_keys, list, f"oracle_spec.required_keys line {lineno} not a list")
                    self.assertTrue(spec_keys, f"oracle_spec.required_keys line {lineno} is empty")
                    self.assertTrue(
                        all(isinstance(k, str) and k.strip() for k in spec_keys),
                        f"oracle_spec.required_keys line {lineno} has non-string entries",
                    )
                    rows.append(row)
                self.assertGreaterEqual(len(rows), 2, f"bench/{bench_name} needs at least 2 tasks")

    def test_layer02_heading_terms_appear_in_compiled_incoda(self):
        # Derive domain terms dynamically from layer 02 markdown headings;
        # at least three of those heading phrases must appear in INCODA.md.
        layer02 = (PACK_DIR / "layers" / "02-skills.md").read_text(encoding="utf-8")
        incoda_text = (PACK_DIR / "INCODA.md").read_text(encoding="utf-8")
        headings = []
        for line in layer02.splitlines():
            if line.startswith("## "):
                cleaned = re.sub(r"^\d+\.\s*", "", line[3:].strip())
                cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", cleaned).strip()
                if cleaned:
                    headings.append(cleaned)
        self.assertGreaterEqual(len(headings), 3, "layer 02 should yield at least 3 headings")
        present = [h for h in headings if h in incoda_text]
        self.assertGreaterEqual(
            len(present), 3,
            f"fewer than 3 layer-02 heading terms in INCODA.md: present={present!r} headings={headings!r}",
        )
        # Individual significant words from those headings also appear.
        words = []
        for heading in headings:
            for token in re.findall(r"[A-Za-z][A-Za-z-]{3,}", heading):
                if token not in words:
                    words.append(token)
        present_words = [w for w in words if w in incoda_text]
        self.assertGreaterEqual(len(present_words), 3, "fewer than 3 layer-02 heading words in INCODA.md")

    def test_chr8212_nowhere_in_pack_bench_manifest_or_this_file(self):
        em_dash = chr(8212)
        self.assertEqual(em_dash.encode("utf-8"), EM_DASH_BYTES)
        paths = pack_text_files()
        self.assertGreater(len(paths), 0, "no pack text files found")
        # Explicitly include bench files even if suffix filtering changes.
        for name in BENCH_FILES:
            bench_path = PACK_DIR / "bench" / name
            self.assertTrue(bench_path.is_file(), f"missing bench/{name}")
            if bench_path not in paths:
                paths.append(bench_path)
        for path in paths:
            with self.subTest(file=path.relative_to(PACK_DIR).as_posix()):
                raw = path.read_bytes()
                self.assertNotIn(em_dash.encode("utf-8"), raw, f"{path} contains chr(8212) bytes")
                self.assertNotIn(em_dash, raw.decode("utf-8"), f"{path} contains chr(8212)")
        # This test file itself must also be free of chr(8212).
        this_file = pathlib.Path(__file__).resolve()
        self_raw = this_file.read_bytes()
        self.assertNotIn(em_dash.encode("utf-8"), self_raw, "this test file contains chr(8212) bytes")
        self.assertNotIn(em_dash, self_raw.decode("utf-8"), "this test file contains chr(8212)")

    def test_no_em_dash_or_host_paths_in_any_pack_text_file(self):
        self.assertEqual(EM_DASH, chr(0x2014))
        files = pack_text_files()
        self.assertGreater(len(files), 0, "no files found under pack directory")
        # Named artifacts must be among the checked files (non-vacuous sweep).
        names = {p.relative_to(PACK_DIR).as_posix() for p in files}
        for expected in (
            "manifest.json",
            "INCODA.md",
            "bench/dev.jsonl",
            "bench/unseen.jsonl",
            "layers/00-persona.md",
            "layers/01-rules.md",
            "layers/02-skills.md",
            "layers/03-tools-scripts.md",
            "layers/04-exemplars.md",
        ):
            self.assertIn(expected, names, f"expected pack file not found: {expected}")
        for path in files:
            rel = path.relative_to(PACK_DIR).as_posix()
            with self.subTest(file=rel):
                raw = path.read_bytes()
                self.assertNotIn(
                    EM_DASH_BYTES, raw, f"{rel} contains U+2014 bytes"
                )
                text = raw.decode("utf-8")
                self.assertNotIn(EM_DASH, text, f"{rel} contains U+2014")
                for host in HOST_PATHS:
                    self.assertNotIn(host, text, f"{rel} contains host path {host}")


if __name__ == "__main__":
    unittest.main()
